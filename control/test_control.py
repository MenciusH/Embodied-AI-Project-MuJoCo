"""乙（底层控制）契约单测、视觉几何验证与真实物理抓放回归测试。"""

from __future__ import annotations

import ast
import inspect
import json
import sys
import time
import types
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pytest

from control import Controller
from control.primitives import validate_action
from control.vision import backproject_pixels, detect_color_in_camera, estimate_color_target

REPO_ROOT = Path(__file__).resolve().parents[1]
SCENE_CONFIG = REPO_ROOT / "configs" / "scene.json"


def _load_scene_cfg() -> Dict[str, Any]:
    return json.loads(SCENE_CONFIG.read_text(encoding="utf-8-sig"))


def _quat_wxyz_to_rot(q: np.ndarray) -> np.ndarray:
    w, x, y, z = q / np.linalg.norm(q)
    return np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ],
        dtype=np.float64,
    )


def _render_synthetic_box(
    cam_spec: Dict[str, Any],
    center_w: np.ndarray,
    size_m: np.ndarray,
    rgb_val: tuple[int, int, int],
    *,
    mask_rows: Optional[tuple[int, int]] = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """用与 MuJoCo 相机一致的精确针孔几何合成带深度图的方块/盒子视图。"""
    w, h = cam_spec["resolution"]
    k = cam_spec["intrinsics"]
    fx, fy, cx, cy = k["fx"], k["fy"], k["cx"], k["cy"]
    cam_pos = np.array(cam_spec["extrinsics"]["position_m"], dtype=np.float64)
    rot = _quat_wxyz_to_rot(np.array(cam_spec["extrinsics"]["quaternion_wxyz"], dtype=np.float64))

    rgb = np.full((h, w, 3), 210, dtype=np.uint8)
    depth = np.full((h, w), 1.5, dtype=np.float32)

    # 网格采样顶面和四个侧面，模拟真实斜视角前景点云
    hx, hy, hz = np.asarray(size_m, dtype=np.float64) / 2.0
    xs = np.linspace(-hx, hx, 100)
    ys = np.linspace(-hy, hy, 100)
    zs = np.linspace(-hz, hz, 40)

    gx, gy = np.meshgrid(xs, ys)
    top_pts = np.stack([gx.ravel(), gy.ravel(), np.full(gx.size, hz)], axis=-1)
    sx, sz = np.meshgrid(xs, zs)
    front_pts = np.stack([sx.ravel(), np.full(sx.size, -hy), sz.ravel()], axis=-1)
    pts_w = np.vstack([top_pts, front_pts]) + np.asarray(center_w, dtype=np.float64)

    pts_c = (pts_w - cam_pos[None, :]) @ rot
    z_opt = -pts_c[:, 2]
    valid = z_opt > 0.05
    pts_c = pts_c[valid]
    z_opt = z_opt[valid]

    us = np.floor(cx + fx * (pts_c[:, 0] / z_opt)).astype(int)
    vs = np.floor(cy - fy * (pts_c[:, 1] / z_opt)).astype(int)
    inside = (us >= 0) & (us < w) & (vs >= 0) & (vs < h)
    for u, v, d in zip(us[inside], vs[inside], z_opt[inside]):
        if d < depth[v, u]:
            depth[v, u] = float(d)
            rgb[v, u] = rgb_val

    if mask_rows is not None:
        rgb[mask_rows[0] : mask_rows[1], :] = 0
        depth[mask_rows[0] : mask_rows[1], :] = 0.0

    return rgb, depth, cam_pos, rot


class _FakeCam:
    def __init__(self, xpos: np.ndarray, xmat: np.ndarray) -> None:
        self.xpos = np.asarray(xpos, dtype=np.float64)
        self.xmat = np.asarray(xmat, dtype=np.float64).reshape(9)


class _FakeSite:
    def __init__(self, xpos: np.ndarray) -> None:
        self.xpos = xpos


class _FakeData:
    def __init__(self, tcp: np.ndarray, cams: Dict[str, _FakeCam]) -> None:
        self._tcp = tcp
        self._cams = cams

    def site(self, name: str) -> _FakeSite:
        assert name == "gripper0_grip_site"
        return _FakeSite(self._tcp)

    def camera(self, name: str) -> _FakeCam:
        return self._cams[name]


class FakeTabletopEnv:
    """无 OpenGL 依赖的轻量仿真替身，用于快速检验契约、超时与偏移逻辑。"""

    cameras = {"global": "agentview", "wrist": "robot0_eye_in_hand"}

    def __init__(
        self,
        config: Dict[str, Any],
        *,
        step_sleep_s: float = 0.0,
        hide_red: bool = False,
        occlude_global: bool = False,
    ) -> None:
        self.config = config
        self._step_sleep_s = step_sleep_s
        self._hide_red = hide_red
        self._occlude_global = occlude_global
        self._tcp = np.array([-0.20, 0.0, 1.17], dtype=np.float64)
        self._grip_w = 0.042
        self.step_calls = 0
        self.closed = False
        self.last_seed: Optional[int] = None
        self._build_frames()

    def _build_frames(self) -> None:
        red_center = np.array([-0.10, -0.05, 0.92])
        # 让合成腕部相机也位于世界系固定俯视点，便于单元测试反投影闭环
        wrist_spec = json.loads(json.dumps(self.config["cameras"]["wrist"]))
        wrist_spec["extrinsics"]["position_m"] = [-0.10, -0.05, 1.35]
        wrist_spec["extrinsics"]["quaternion_wxyz"] = [1.0, 0.0, 0.0, 0.0]

        g_mask = (260, 290) if self._occlude_global else None
        if self._hide_red:
            g_rgb = np.full((480, 640, 3), 210, dtype=np.uint8)
            g_d = np.full((480, 640), 1.5, dtype=np.float32)
            g_pos = np.array(self.config["cameras"]["global"]["extrinsics"]["position_m"])
            g_rot = _quat_wxyz_to_rot(
                np.array(self.config["cameras"]["global"]["extrinsics"]["quaternion_wxyz"])
            )
            w_rgb = np.full((240, 320, 3), 210, dtype=np.uint8)
            w_d = np.full((240, 320), 1.5, dtype=np.float32)
            w_pos = np.array(wrist_spec["extrinsics"]["position_m"])
            w_rot = _quat_wxyz_to_rot(np.array(wrist_spec["extrinsics"]["quaternion_wxyz"]))
        else:
            g_rgb, g_d, g_pos, g_rot = _render_synthetic_box(
                self.config["cameras"]["global"],
                red_center,
                np.array([0.04, 0.04, 0.04]),
                (235, 20, 20),
                mask_rows=g_mask,
            )
            w_rgb, w_d, w_pos, w_rot = _render_synthetic_box(
                wrist_spec,
                red_center,
                np.array([0.04, 0.04, 0.04]),
                (235, 20, 20),
            )
        self._rgb = {"global": g_rgb, "wrist": w_rgb}
        self._depth = {"global": g_d, "wrist": w_d}
        self.data = _FakeData(
            self._tcp,
            {
                "agentview": _FakeCam(g_pos, g_rot),
                "robot0_eye_in_hand": _FakeCam(w_pos, w_rot),
            },
        )

    @property
    def gripper_width_m(self) -> float:
        return self._grip_w

    def reset(self, seed: int, *, layout: Optional[str] = None) -> None:
        self.last_seed = seed
        self._tcp[:] = [-0.20, 0.0, 1.17]
        self._grip_w = 0.042
        self.step_calls = 0

    def step(self, vec: np.ndarray) -> None:
        self.step_calls += 1
        if self._step_sleep_s > 0:
            time.sleep(self._step_sleep_s)
        self._tcp += np.asarray(vec[:3], dtype=np.float64) * 0.05
        if vec[6] > 0:
            self._grip_w = max(0.039, self._grip_w - 0.005)
        elif vec[6] < 0:
            self._grip_w = min(0.078, self._grip_w + 0.006)

    def render(self, camera: str, depth: bool = False) -> np.ndarray:
        return (self._depth[camera] if depth else self._rgb[camera]).copy()

    def get_state(self) -> np.ndarray:
        return np.array([self.step_calls, *self._tcp], dtype=np.float64)

    def close(self) -> None:
        self.closed = True


def test_backproject_exact_roundtrip():
    cfg = _load_scene_cfg()
    cam = cfg["cameras"]["global"]
    k = cam["intrinsics"]
    cam_pos = np.array(cam["extrinsics"]["position_m"], dtype=np.float64)
    rot = _quat_wxyz_to_rot(np.array(cam["extrinsics"]["quaternion_wxyz"], dtype=np.float64))

    p_true = np.array([-0.11, -0.075, 0.94], dtype=np.float64)
    p_c = rot.T @ (p_true - cam_pos)
    d = -p_c[2]
    u = k["cx"] + k["fx"] * p_c[0] / d - 0.5
    v = k["cy"] - k["fy"] * p_c[1] / d - 0.5

    p_rec = backproject_pixels(np.array([u]), np.array([v]), np.array([d]), k, cam_pos, rot)[0]
    np.testing.assert_allclose(p_rec, p_true, atol=1e-9)


def test_vision_synthetic_cube_and_container_accuracy():
    cfg = _load_scene_cfg()
    red_true = np.array([-0.11, -0.075, 0.92])
    rgb, depth, pos, rot = _render_synthetic_box(
        cfg["cameras"]["global"], red_true, np.array([0.04, 0.04, 0.04]), (235, 20, 20)
    )
    est = detect_color_in_camera(
        rgb, depth, "red", cfg["cameras"]["global"]["intrinsics"], pos, rot,
        camera_name="global", is_container=False, nominal_height_m=0.04,
    )
    assert est is not None
    # 水平中心误差 < 4 mm，抓取高度接近 0.925 m
    assert np.linalg.norm(est.position_m[:2] - red_true[:2]) < 0.005
    assert abs(est.position_m[2] - 0.925) < 0.004

    box_true = np.array([-0.085, 0.205, 0.93])
    b_rgb, b_depth, b_pos, b_rot = _render_synthetic_box(
        cfg["cameras"]["global"], box_true, np.array([0.14, 0.14, 0.06]), (25, 110, 240)
    )
    b_est = detect_color_in_camera(
        b_rgb, b_depth, "blue", cfg["cameras"]["global"]["intrinsics"], b_pos, b_rot,
        camera_name="global", is_container=True, nominal_height_m=0.06,
    )
    assert b_est is not None
    assert np.linalg.norm(b_est.position_m[:2] - box_true[:2]) < 0.008
    assert b_est.position_m[2] > 1.01


def test_vision_occlusion_fallback_to_wrist():
    cfg = _load_scene_cfg()
    env = FakeTabletopEnv(cfg, occlude_global=True)
    est = estimate_color_target(env, "red", cfg)
    assert est is not None
    assert est.camera == "wrist"
    assert np.linalg.norm(est.position_m[:2] - np.array([-0.10, -0.05])) < 0.004


def test_controller_signature_and_contract_flow(tmp_path: Path):
    sig = inspect.signature(Controller.reset)
    assert "frame_dir" in sig.parameters

    cfg = _load_scene_cfg()
    env = FakeTabletopEnv(cfg)
    ctrl = Controller(cfg, env=env)

    # 未 reset 调 step 报错
    with pytest.raises(RuntimeError):
        ctrl.step({"type": "open_gripper", "params": {}})

    fdir = tmp_path / "ep000" / "frames"
    init = ctrl.reset(0, frame_dir=fdir)
    assert init["step_index"] == 0
    assert Path(init["frames"]["global"]).is_file()
    assert Path(init["frames"]["wrist"]).is_file()
    assert Path(init["frames"]["global"]).name == "step000_global.png"

    # 四原语逐个执行且帧文件不复用
    seen_frames = {init["frames"]["global"], init["frames"]["wrist"]}
    actions = [
        {"type": "move_to", "params": {"target": {"mode": "color", "color": "red"}}},
        {"type": "close_gripper", "params": {}},
        {"type": "lift", "params": {"height_m": 0.10}},
        {
            "type": "move_to",
            "params": {
                "target": {
                    "mode": "pose",
                    "position_m": [-0.085, 0.205, 1.03],
                    "quaternion_wxyz": [1, 0, 0, 0],
                }
            },
        },
        {"type": "open_gripper", "params": {}},
    ]
    for i, act in enumerate(actions, start=1):
        res = ctrl.step(act)
        assert res["status"] == "ok"
        assert res["error_code"] == "ok"
        assert res["step_index"] == i
        assert res["elapsed_ms"] >= 0
        assert res["gripper_width_m"] > 0
        for cam in ("global", "wrist"):
            p = res["frames"][cam]
            assert p not in seen_frames
            assert Path(p).is_file()
            seen_frames.add(p)

    # get_state 不推进物理
    before_steps = env.step_calls
    st = ctrl.get_state()
    assert env.step_calls == before_steps
    assert st.shape == (4,)


@pytest.mark.parametrize(
    "bad_action",
    [
        "not_a_dict",
        {"type": "unknown", "params": {}},
        {"type": "move_to", "params": {}},
        {"type": "move_to", "params": {"target": {"mode": "invalid"}}},
        {"type": "move_to", "params": {"target": {"mode": "pose", "position_m": [0, 0]}}},
        {"type": "move_to", "params": {"target": {"mode": "pose", "position_m": [0, float("nan"), 1]}}},
        {
            "type": "move_to",
            "params": {
                "target": {"mode": "pose", "position_m": [0, 0, 1], "quaternion_wxyz": [0, 0, 0, 0]}
            },
        },
        {"type": "move_to", "params": {"target": {"mode": "color", "color": "purple"}}},
        {"type": "lift", "params": {"height_m": 0.0}},
        {"type": "lift", "params": {"height_m": -0.05}},
    ],
)
def test_invalid_actions_raise_value_error_without_advancing_step(tmp_path: Path, bad_action: Any):
    with pytest.raises(ValueError):
        validate_action(bad_action)

    cfg = _load_scene_cfg()
    ctrl = Controller(cfg, env=FakeTabletopEnv(cfg))
    ctrl.reset(0, frame_dir=tmp_path)
    with pytest.raises(ValueError):
        ctrl.step(bad_action)
    assert ctrl.step_index == 0


def test_no_solution_and_timeout_error_codes(tmp_path: Path):
    cfg = _load_scene_cfg()
    ctrl = Controller(cfg, env=FakeTabletopEnv(cfg, hide_red=True))
    ctrl.reset(0, frame_dir=tmp_path)

    # 目标不可见 -> no_solution
    r1 = ctrl.step({"type": "move_to", "params": {"target": {"mode": "color", "color": "red"}}})
    assert r1["status"] == "error" and r1["error_code"] == "no_solution"

    # 工作空间外 -> no_solution
    r2 = ctrl.step({"type": "move_to", "params": {"target": {"mode": "pose", "position_m": [5.0, 0.0, 1.0]}}})
    assert r2["status"] == "error" and r2["error_code"] == "no_solution"

    # 单步超时 -> timeout
    cfg_t = _load_scene_cfg()
    cfg_t["limits"]["step_timeout_s"] = 0.02
    ctrl_t = Controller(cfg_t, env=FakeTabletopEnv(cfg_t, step_sleep_s=0.01))
    ctrl_t.reset(0, frame_dir=tmp_path / "t")
    r3 = ctrl_t.step({"type": "move_to", "params": {"target": {"mode": "pose", "position_m": [0.1, 0.1, 1.1]}}})
    assert r3["status"] == "error" and r3["error_code"] == "timeout"


def test_grasp_offset_applied_once_per_episode_and_logged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    cfg = _load_scene_cfg()
    cfg["randomization"]["grasp_offset_m"] = 0.02
    env = FakeTabletopEnv(cfg)
    ctrl = Controller(cfg, env=env)

    recorded: List[Dict[str, Any]] = []
    fake_lw = types.ModuleType("eval.logwriter")
    fake_lw.log_event = lambda event, **fields: recorded.append({"event": event, **fields})
    monkeypatch.setitem(sys.modules, "eval.logwriter", fake_lw)

    ctrl.reset(0, frame_dir=tmp_path / "ep0")
    # 第一次抓红块：应沿 +Y 施加 0.02 m 偏移
    r1 = ctrl.step({"type": "move_to", "params": {"target": {"mode": "color", "color": "red"}}})
    assert r1["error_code"] == "ok"
    assert abs(env._tcp[1] - (-0.05 + 0.02)) < 0.008
    assert recorded[-1]["event"] == "control_result"
    assert recorded[-1]["grasp_offset_applied_m"] == [0.0, 0.02, 0.0]

    # 同局第二次重试抓红块：不再施加人为偏移，回到真实估计中心
    r2 = ctrl.step({"type": "move_to", "params": {"target": {"mode": "color", "color": "red"}}})
    assert r2["error_code"] == "ok"
    assert abs(env._tcp[1] - (-0.05)) < 0.008
    assert "grasp_offset_applied_m" not in recorded[-1]

    # 新一局 reset 后重新生效一次
    ctrl.reset(1, frame_dir=tmp_path / "ep1")
    r3 = ctrl.step({"type": "move_to", "params": {"target": {"mode": "color", "color": "red"}}})
    assert r3["error_code"] == "ok"
    assert abs(env._tcp[1] - (-0.05 + 0.02)) < 0.008
    assert recorded[-1]["grasp_offset_applied_m"] == [0.0, 0.02, 0.0]


def test_static_boundary_no_judge_or_ground_truth_in_control():
    """静态检查：control 核心文件不得 import env.judge 或读取物体真值位姿。"""
    for rel in ("control/vision.py", "control/primitives.py", "control/controller.py"):
        src = (REPO_ROOT / rel).read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module and "judge" in node.module:
                raise AssertionError(f"{rel} 不得导入 judge")
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if "judge" in alias.name:
                        raise AssertionError(f"{rel} 不得导入 judge")
        assert "fixed_xy_m" not in src, f"{rel} 不得读取 fixed_xy_m"
        assert ".body(" not in src, f"{rel} 不得读取 data.body(...) 物体真值"


def test_real_mujoco_physics_pick_and_place_reaches_score_100(tmp_path: Path):
    """用真实 LIBERO TabletopEnv（跳过 OpenGL 渲染）验证四原语闭环物理抓放得 100 分。"""
    from env import TabletopEnv
    from env.judge import judge

    env = TabletopEnv(SCENE_CONFIG, controller="OSC_POSE")
    # 在无桌面会话的 SSH 环境下用占位像素代替 OpenGL 渲染，仅测试真实物理与四原语
    orig_render = env.render
    env.render = lambda cam, depth=False: (
        np.zeros((240, 320), dtype=np.float32)
        if depth
        else np.zeros((480, 640, 3) if cam == "global" else (240, 320, 3), dtype=np.uint8)
    )
    ctrl = Controller(SCENE_CONFIG, env=env)
    try:
        ctrl.reset(0, frame_dir=tmp_path, layout="fixed")
        # 仅在单元测试里用固定坐标验证真实物理原语（不代表视觉定位成绩）
        r1 = ctrl.step(
            {
                "type": "move_to",
                "params": {
                    "target": {"mode": "pose", "position_m": [-0.11, -0.075, 0.925]},
                    "approach_height_m": 0.10,
                },
            }
        )
        assert r1["error_code"] == "ok"
        r2 = ctrl.step({"type": "close_gripper", "params": {}})
        assert r2["error_code"] == "ok"
        assert 0.030 <= r2["gripper_width_m"] <= 0.050

        r3 = ctrl.step({"type": "lift", "params": {"height_m": 0.12}})
        assert r3["error_code"] == "ok"
        mid = judge(ctrl.get_state(), env.config)
        assert mid["stage"] == "lifted" and mid["stage_score"] == 50

        r4 = ctrl.step(
            {
                "type": "move_to",
                "params": {
                    "target": {"mode": "pose", "position_m": [-0.085, 0.205, 1.035]},
                    "approach_height_m": 0.0,
                },
            }
        )
        assert r4["error_code"] == "ok"
        r5 = ctrl.step({"type": "open_gripper", "params": {}})
        assert r5["error_code"] == "ok"

        end = judge(ctrl.get_state(), env.config)
        assert end["stage"] == "placed"
        assert end["stage_score"] == 100
        assert end["verdict"] == "success"
    finally:
        env.render = orig_render
        ctrl.close()
