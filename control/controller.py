"""控制模块入口（乙）。

遵循 docs/附录-共享契约.md 第 2 节与 GitHub Issue #2 联调口径：
- 对外提供 reset(seed, frame_dir=None)、step(action)、get_state()、close()
- 动作原语：move_to、close_gripper、lift、open_gripper
- 执行错误码：ok、no_solution、timeout；非法参数统一抛 ValueError
- 每步渲染并落盘新的全局/腕部画面，不复用旧文件
- 处于丁的 episode_context 时通过 eval.logwriter.log_event 追加 control_result
"""

from __future__ import annotations

import importlib
import json
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, Mapping, Optional

import numpy as np
from PIL import Image

from .primitives import (
    PrimitiveOutcome,
    execute_close_gripper,
    execute_lift,
    execute_move_to,
    execute_open_gripper,
    validate_action,
)


def _load_config(config: Any) -> Dict[str, Any]:
    if isinstance(config, (str, Path)):
        return json.loads(Path(config).read_text(encoding="utf-8-sig"))
    if isinstance(config, Mapping):
        return json.loads(json.dumps(dict(config)))
    raise ValueError("config 必须是配置字典或 JSON 文件路径")


def _emit_control_result_log(result: Mapping[str, Any], extras: Mapping[str, Any]) -> None:
    """处于丁的评测上下文中时，通过共享日志写入器记录 control_result。"""
    try:
        logwriter = importlib.import_module("eval.logwriter")
    except ImportError:
        return
    log_event = getattr(logwriter, "log_event", None)
    if not callable(log_event):
        return
    fields: Dict[str, Any] = {
        "step": int(result["step_index"]),
        "actor": "control",
        "status": result["status"],
        "error_code": result["error_code"],
        "elapsed_ms": result["elapsed_ms"],
        "frames": result["frames"],
        "step_index": int(result["step_index"]),
        "gripper_width_m": result["gripper_width_m"],
    }
    for k, v in extras.items():
        if v is not None:
            fields[k] = v
    try:
        log_event("control_result", **fields)
    except (RuntimeError, NotImplementedError):
        return


class Controller:
    """四原语与执行错误码的载体；config 由丁在构造时传入。"""

    tcp_site_name = "gripper0_grip_site"

    def __init__(
        self,
        config: Any,
        *,
        env: Any = None,
        controller_mode: str = "OSC_POSE",
    ) -> None:
        self.config: Dict[str, Any] = _load_config(config)
        self._controller_mode = controller_mode
        self._owns_env = env is None
        self.env: Any = env
        self.step_index: int = 0
        self._grip_cmd: float = -1.0
        self._frame_dir: Optional[Path] = None
        self._temp_dir: Optional[tempfile.TemporaryDirectory] = None
        self._is_reset: bool = False
        self._offset_applied_this_episode: bool = False
        self._rng: Optional[np.random.Generator] = None
        self._target_color: str = self._resolve_target_color()

    def _resolve_target_color(self) -> str:
        target_id = self.config.get("task", {}).get("target_id")
        for obj in self.config.get("objects", ()):
            if obj.get("id") == target_id and obj.get("color"):
                return str(obj["color"]).lower()
        return "red"

    def _ensure_env(self) -> Any:
        if self.env is None:
            from env import TabletopEnv

            self.env = TabletopEnv(self.config, controller=self._controller_mode)
        return self.env

    def _prepare_frame_dir(self, frame_dir: Optional[Any]) -> Path:
        if frame_dir is not None:
            path = Path(frame_dir)
            path.mkdir(parents=True, exist_ok=True)
            return path
        if self._temp_dir is None:
            self._temp_dir = tempfile.TemporaryDirectory(prefix="embodied_frames_")
        path = Path(self._temp_dir.name)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _capture_frames(self, step_idx: int) -> Dict[str, str]:
        env = self._ensure_env()
        assert self._frame_dir is not None
        frames: Dict[str, str] = {}
        for cam in ("global", "wrist"):
            rgb = np.asarray(env.render(cam, depth=False), dtype=np.uint8)
            out_path = self._frame_dir / f"step{step_idx:03d}_{cam}.png"
            Image.fromarray(rgb).save(out_path)
            frames[cam] = str(out_path)
        return frames

    def reset(
        self,
        seed: int,
        frame_dir: Optional[Any] = None,
        *,
        layout: Optional[str] = None,
    ) -> Dict[str, Any]:
        """恢复场景并返回初始两台相机画面（step_index=0）。"""
        if not isinstance(seed, int) or isinstance(seed, bool) or seed < 0:
            raise ValueError(f"seed 必须是非负整数，得到 {seed!r}")
        env = self._ensure_env()
        self._frame_dir = self._prepare_frame_dir(frame_dir)

        if layout is None:
            env.reset(seed)
        else:
            env.reset(seed, layout=layout)

        self.step_index = 0
        self._grip_cmd = -1.0
        self._offset_applied_this_episode = False
        self._rng = np.random.default_rng(seed)
        self._is_reset = True

        frames = self._capture_frames(0)
        return {"frames": frames, "step_index": 0}

    def step(self, action: Mapping[str, Any]) -> Dict[str, Any]:
        """执行一个动作原语，返回 status / error_code / frames / gripper_width_m 等字段。"""
        action_type, params = validate_action(action)
        if not self._is_reset:
            raise RuntimeError("调用 step() 前必须先调用 reset(seed)")

        env = self._ensure_env()
        timeout_s = float(self.config.get("limits", {}).get("step_timeout_s", 5.0))
        t0 = time.perf_counter()
        deadline = time.monotonic() + timeout_s

        if action_type == "move_to":
            grasp_offset_m = float(
                self.config.get("randomization", {}).get("grasp_offset_m", 0.0)
            )
            target = params["target"]
            is_target_color_grasp = (
                target["mode"] == "color"
                and str(target["color"]).lower() == self._target_color
                and not self._offset_applied_this_episode
                and grasp_offset_m != 0.0
            )
            outcome: PrimitiveOutcome = execute_move_to(
                env,
                params,
                self.config,
                grip_cmd=self._grip_cmd,
                deadline=deadline,
                apply_grasp_offset=is_target_color_grasp,
                grasp_offset_m=grasp_offset_m,
            )
            if outcome.grasp_offset_applied_m is not None:
                self._offset_applied_this_episode = True
        elif action_type == "close_gripper":
            outcome = execute_close_gripper(env, deadline=deadline)
        elif action_type == "lift":
            outcome = execute_lift(
                env, params, grip_cmd=self._grip_cmd, deadline=deadline
            )
        else:
            outcome = execute_open_gripper(env, deadline=deadline)

        self._grip_cmd = outcome.grip_cmd
        self.step_index += 1
        frames = self._capture_frames(self.step_index)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        error_code = outcome.error_code
        if error_code not in ("ok", "no_solution", "timeout"):
            raise RuntimeError(f"非法执行错误码: {error_code!r}")
        status = "ok" if error_code == "ok" else "error"

        result: Dict[str, Any] = {
            "status": status,
            "error_code": error_code,
            "message": outcome.message,
            "frames": frames,
            "elapsed_ms": elapsed_ms,
            "step_index": self.step_index,
            "gripper_width_m": float(env.gripper_width_m),
        }

        extras: Dict[str, Any] = {}
        if outcome.grasp_offset_applied_m is not None:
            extras["grasp_offset_applied_m"] = list(outcome.grasp_offset_applied_m)
        if outcome.vision_camera is not None:
            extras["vision_camera"] = outcome.vision_camera
        _emit_control_result_log(result, extras)
        return result

    def get_state(self) -> Any:
        """只读代理：向丁透出本局同一环境实例的终态快照，不推进物理仿真。"""
        if self.env is None:
            raise RuntimeError("环境尚未初始化，请先调用 reset(seed)")
        return self.env.get_state()

    def close(self) -> None:
        """释放底层环境与临时目录资源。"""
        if self.env is not None and self._owns_env:
            close_fn = getattr(self.env, "close", None)
            if callable(close_fn):
                close_fn()
            self.env = None
        if self._temp_dir is not None:
            self._temp_dir.cleanup()
            self._temp_dir = None
        self._is_reset = False

    def __enter__(self) -> "Controller":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()
