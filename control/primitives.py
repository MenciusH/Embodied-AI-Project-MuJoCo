"""底层动作原语与动作校验（乙）。

基于甲 TabletopEnv 的 OSC_POSE（7 维末端操作空间控制）实现四个契约原语：
move_to、close_gripper、lift、open_gripper。
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional, Tuple

import numpy as np

from .vision import SUPPORTED_COLORS, VisionEstimate, estimate_color_target

VALID_ACTIONS = frozenset({"move_to", "close_gripper", "lift", "open_gripper"})
TCP_SITE_NAME = "gripper0_grip_site"

# Panda 桌面可达工作空间边界（世界坐标系，桌面 z=0.90 m，机械臂底座约 [-0.66, 0, 0.912]）
WORKSPACE_X = (-0.55, 0.35)
WORKSPACE_Y = (-0.45, 0.45)
WORKSPACE_Z = (0.895, 1.48)
ROBOT_SHOULDER_POS = np.array([-0.66, 0.0, 1.245], dtype=np.float64)
MAX_REACH_RADIUS_M = 0.96

DEFAULT_APPROACH_HEIGHT_M = 0.10
SAFE_TRANSIT_Z_M = 1.045
OSC_POS_SCALE_M = 0.05
OSC_MAX_CMD = 0.45


@dataclass
class PrimitiveOutcome:
    """单个原语的执行结果。"""

    error_code: str  # "ok" | "no_solution" | "timeout"
    message: str
    grip_cmd: float
    grasp_offset_applied_m: Optional[Tuple[float, float, float]] = None
    vision_camera: Optional[str] = None
    target_position_m: Optional[Tuple[float, float, float]] = None


def _is_finite_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def validate_action(action: Any) -> Tuple[str, Dict[str, Any]]:
    """严格校验动作字典；非法参数统一抛 ValueError（契约 §2.3）。"""
    if not isinstance(action, Mapping):
        raise ValueError("action 必须是字典对象")
    action_type = action.get("type")
    if not isinstance(action_type, str) or action_type not in VALID_ACTIONS:
        raise ValueError(
            f"action.type 必须是 {sorted(VALID_ACTIONS)} 之一，得到 {action_type!r}"
        )

    raw_params = action.get("params", {})
    if raw_params is None:
        raw_params = {}
    if not isinstance(raw_params, Mapping):
        raise ValueError("action.params 必须是字典对象")
    params: Dict[str, Any] = dict(raw_params)

    if action_type == "move_to":
        target = params.get("target")
        if not isinstance(target, Mapping):
            raise ValueError("move_to.params.target 必须是字典对象")
        mode = target.get("mode")
        if mode == "pose":
            pos = target.get("position_m")
            if (
                not isinstance(pos, (list, tuple, np.ndarray))
                or len(pos) != 3
                or not all(_is_finite_number(v) for v in pos)
            ):
                raise ValueError("pose 模式需要 3 个有限数值的 position_m")
            quat = target.get("quaternion_wxyz")
            if quat is not None:
                if (
                    not isinstance(quat, (list, tuple, np.ndarray))
                    or len(quat) != 4
                    or not all(_is_finite_number(v) for v in quat)
                ):
                    raise ValueError("quaternion_wxyz 必须是 4 个有限数值")
                if float(np.linalg.norm([float(v) for v in quat])) < 1e-6:
                    raise ValueError("quaternion_wxyz 范数不能为 0")
        elif mode == "color":
            color = target.get("color")
            if not isinstance(color, str) or color.lower() not in SUPPORTED_COLORS:
                raise ValueError(
                    f"color 模式颜色必须是 {sorted(SUPPORTED_COLORS)} 之一，得到 {color!r}"
                )
        else:
            raise ValueError(f"move_to.params.target.mode 必须是 'pose' 或 'color'，得到 {mode!r}")

        if "approach_height_m" in params and params["approach_height_m"] is not None:
            ah = params["approach_height_m"]
            if not _is_finite_number(ah) or float(ah) < 0.0 or float(ah) > 0.5:
                raise ValueError("approach_height_m 必须在 [0, 0.5] 米内")

    elif action_type == "lift":
        height = params.get("height_m")
        if not _is_finite_number(height) or float(height) <= 0.0 or float(height) > 0.5:
            raise ValueError("lift.params.height_m 必须是 (0, 0.5] 米内的有限数")

    return action_type, params


def is_pose_reachable(position_m: np.ndarray) -> Tuple[bool, str]:
    """检查目标世界坐标是否落在 Panda 桌面安全工作空间内。"""
    p = np.asarray(position_m, dtype=np.float64).reshape(3)
    if not np.all(np.isfinite(p)):
        return False, "目标坐标含非有限值"
    if not (WORKSPACE_X[0] <= p[0] <= WORKSPACE_X[1]):
        return False, f"目标 X={p[0]:.3f} 超出工作空间 {WORKSPACE_X}"
    if not (WORKSPACE_Y[0] <= p[1] <= WORKSPACE_Y[1]):
        return False, f"目标 Y={p[1]:.3f} 超出工作空间 {WORKSPACE_Y}"
    if not (WORKSPACE_Z[0] <= p[2] <= WORKSPACE_Z[1]):
        return False, f"目标 Z={p[2]:.3f} 超出安全高度 {WORKSPACE_Z}"
    dist = float(np.linalg.norm(p - ROBOT_SHOULDER_POS))
    if dist > MAX_REACH_RADIUS_M:
        return False, f"目标距机械臂肩部 {dist:.3f} m，超过可达半径 {MAX_REACH_RADIUS_M} m"
    return True, ""


def _tcp_pos(env: Any) -> np.ndarray:
    return env.data.site(TCP_SITE_NAME).xpos.copy()


def _move_tcp_segment(
    env: Any,
    target_pos: np.ndarray,
    grip_cmd: float,
    deadline: float,
    *,
    pos_tol_m: float = 0.006,
    max_substeps: int = 120,
    max_cmd: float = OSC_MAX_CMD,
) -> Tuple[str, str]:
    """沿直线闭环移动 TCP 到目标点，返回 (error_code, message)。"""
    target = np.asarray(target_pos, dtype=np.float64).reshape(3)
    best_err = float("inf")
    stale_steps = 0

    for _ in range(max_substeps):
        if time.monotonic() > deadline:
            return "timeout", "move_to 超出单步时间预算"
        cur = _tcp_pos(env)
        err = target - cur
        dist = float(np.linalg.norm(err))
        if dist <= pos_tol_m:
            return "ok", ""
        if dist < best_err - 5e-4:
            best_err = dist
            stale_steps = 0
        else:
            stale_steps += 1
            if stale_steps >= 22 and dist > 0.025:
                return "no_solution", f"末端受阻无法继续接近目标（残差 {dist:.3f} m）"
            if stale_steps >= 28 and dist <= 0.025:
                return "ok", f"末端稳定在目标附近（残差 {dist:.3f} m）"

        vel_cmd = np.clip(err / OSC_POS_SCALE_M, -max_cmd, max_cmd)
        vec = np.array(
            [vel_cmd[0], vel_cmd[1], vel_cmd[2], 0.0, 0.0, 0.0, grip_cmd],
            dtype=np.float64,
        )
        env.step(vec)

    final_dist = float(np.linalg.norm(target - _tcp_pos(env)))
    if final_dist <= 0.015:
        return "ok", f"末端到位（残差 {final_dist:.3f} m）"
    return "no_solution", f"在最大子步数内未能收敛到目标（残差 {final_dist:.3f} m）"


def _ensure_gripper_open(env: Any, deadline: float, min_width_m: float = 0.068) -> Tuple[str, str]:
    """下探抓取前确保夹爪完全张开，避免复位半开状态碰歪旋转方块。"""
    if float(env.gripper_width_m) >= min_width_m:
        return "ok", ""
    for _ in range(24):
        if time.monotonic() > deadline:
            return "timeout", "预张开夹爪超时"
        env.step(np.array([0.0, 0.0, 0.0, 0.0, 0.0, 0.0, -1.0], dtype=np.float64))
        if float(env.gripper_width_m) >= min_width_m:
            break
    return "ok", ""


def execute_move_to(
    env: Any,
    params: Mapping[str, Any],
    config: Mapping[str, Any],
    *,
    grip_cmd: float,
    deadline: float,
    apply_grasp_offset: bool,
    grasp_offset_m: float,
) -> PrimitiveOutcome:
    """执行 move_to 原语（支持 pose / color 及顶部逼近避障）。"""
    target_spec = params["target"]
    mode = target_spec["mode"]
    vision_est: Optional[VisionEstimate] = None
    applied_offset: Optional[Tuple[float, float, float]] = None

    if mode == "pose":
        target_pos = np.array([float(v) for v in target_spec["position_m"]], dtype=np.float64)
        default_approach = 0.0
    else:
        color = str(target_spec["color"]).lower()
        vision_est = estimate_color_target(env, color, config)
        if vision_est is None:
            return PrimitiveOutcome(
                error_code="no_solution",
                message=f"在当前双相机 RGB-D 画面中无法定位 {color} 目标",
                grip_cmd=grip_cmd,
            )
        target_pos = vision_est.position_m.copy()
        if apply_grasp_offset and grasp_offset_m != 0.0 and not vision_est.is_container:
            # 实测 Panda 夹爪沿世界 Y 轴开合：+Y 2 cm 可 5/5 稳定触发抓空，而 +X 2 cm 仍会夹起
            target_pos[1] += float(grasp_offset_m)
            applied_offset = (0.0, float(grasp_offset_m), 0.0)
        default_approach = 0.0 if vision_est.is_container else DEFAULT_APPROACH_HEIGHT_M

    reachable, reason = is_pose_reachable(target_pos)
    if not reachable:
        return PrimitiveOutcome(
            error_code="no_solution",
            message=reason,
            grip_cmd=grip_cmd,
            grasp_offset_applied_m=applied_offset,
            vision_camera=vision_est.camera if vision_est else None,
        )

    approach_h = (
        float(params["approach_height_m"])
        if params.get("approach_height_m") is not None
        else default_approach
    )

    if mode == "color" and vision_est is not None and not vision_est.is_container and grip_cmd <= 0.0:
        code, msg = _ensure_gripper_open(env, deadline)
        if code != "ok":
            return PrimitiveOutcome(error_code=code, message=msg, grip_cmd=-1.0)
        grip_cmd = -1.0

    cur = _tcp_pos(env)
    horiz_dist = float(np.linalg.norm(target_pos[:2] - cur[:2]))
    transit_z = min(
        WORKSPACE_Z[1] - 0.02,
        max(float(target_pos[2]) + approach_h, float(cur[2]), SAFE_TRANSIT_Z_M),
    )

    if horiz_dist > 0.03 and cur[2] < transit_z - 0.015:
        code, msg = _move_tcp_segment(
            env, np.array([cur[0], cur[1], transit_z]), grip_cmd, deadline
        )
        if code != "ok":
            return PrimitiveOutcome(
                error_code=code,
                message=msg,
                grip_cmd=grip_cmd,
                grasp_offset_applied_m=applied_offset,
                vision_camera=vision_est.camera if vision_est else None,
            )

    if approach_h > 1e-3 or (horiz_dist > 0.03 and abs(transit_z - target_pos[2]) > 0.015):
        above_target = np.array([target_pos[0], target_pos[1], transit_z], dtype=np.float64)
        code, msg = _move_tcp_segment(env, above_target, grip_cmd, deadline)
        if code != "ok":
            return PrimitiveOutcome(
                error_code=code,
                message=msg,
                grip_cmd=grip_cmd,
                grasp_offset_applied_m=applied_offset,
                vision_camera=vision_est.camera if vision_est else None,
            )

    code, msg = _move_tcp_segment(env, target_pos, grip_cmd, deadline)
    return PrimitiveOutcome(
        error_code=code,
        message=msg,
        grip_cmd=grip_cmd,
        grasp_offset_applied_m=applied_offset,
        vision_camera=vision_est.camera if vision_est else None,
        target_position_m=(float(target_pos[0]), float(target_pos[1]), float(target_pos[2])),
    )


def execute_close_gripper(env: Any, *, deadline: float) -> PrimitiveOutcome:
    """闭合夹爪，直到夹紧稳定或到达子步上限。"""
    prev_w = float(env.gripper_width_m)
    stable = 0
    for step_i in range(30):
        if time.monotonic() > deadline:
            return PrimitiveOutcome(
                error_code="timeout", message="close_gripper 超出单步时间预算", grip_cmd=1.0
            )
        env.step(np.array([0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0], dtype=np.float64))
        cur_w = float(env.gripper_width_m)
        if step_i >= 12 and abs(cur_w - prev_w) < 3e-4:
            stable += 1
            if stable >= 4:
                break
        else:
            stable = 0
        prev_w = cur_w
    return PrimitiveOutcome(error_code="ok", message="", grip_cmd=1.0)


def execute_lift(
    env: Any, params: Mapping[str, Any], *, grip_cmd: float, deadline: float
) -> PrimitiveOutcome:
    """保持当前夹爪状态竖直抬升 height_m 米。"""
    height_m = float(params["height_m"])
    cur = _tcp_pos(env)
    target = cur + np.array([0.0, 0.0, height_m], dtype=np.float64)
    reachable, reason = is_pose_reachable(target)
    if not reachable:
        return PrimitiveOutcome(error_code="no_solution", message=reason, grip_cmd=grip_cmd)
    code, msg = _move_tcp_segment(env, target, grip_cmd, deadline)
    return PrimitiveOutcome(
        error_code=code,
        message=msg,
        grip_cmd=grip_cmd,
        target_position_m=(float(target[0]), float(target[1]), float(target[2])),
    )


def execute_open_gripper(env: Any, *, deadline: float) -> PrimitiveOutcome:
    """张开夹爪并步进若干帧等待释放物体落稳。"""
    prev_w = float(env.gripper_width_m)
    stable = 0
    for step_i in range(32):
        if time.monotonic() > deadline:
            return PrimitiveOutcome(
                error_code="timeout", message="open_gripper 超出单步时间预算", grip_cmd=-1.0
            )
        env.step(np.array([0.0, 0.0, 0.0, 0.0, 0.0, 0.0, -1.0], dtype=np.float64))
        cur_w = float(env.gripper_width_m)
        if step_i >= 18 and cur_w >= 0.068 and abs(cur_w - prev_w) < 3e-4:
            stable += 1
            if stable >= 4:
                break
        else:
            stable = 0
        prev_w = cur_w

    for _ in range(6):
        if time.monotonic() > deadline:
            return PrimitiveOutcome(
                error_code="timeout", message="open_gripper 静置超时", grip_cmd=-1.0
            )
        env.step(np.array([0.0, 0.0, 0.0, 0.0, 0.0, 0.0, -1.0], dtype=np.float64))
    return PrimitiveOutcome(error_code="ok", message="", grip_cmd=-1.0)
