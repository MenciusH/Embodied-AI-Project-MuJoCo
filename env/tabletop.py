"""LIBERO course environment with terminal evaluation snapshots."""
import json
import os
from pathlib import Path
import random
import numpy as np


class TabletopEnv:
    cameras = {"global": "agentview", "wrist": "robot0_eye_in_hand"}

    def __init__(self, config, *, controller="OSC_POSE", bddl=None):
        import sys
        os.environ.setdefault("LIBERO_CONFIG_PATH", str(Path(sys.prefix) / "libero_config"))
        # Avoid robosuite forcing EGL on a Linux desktop with an X display.
        if sys.platform.startswith("linux") and os.environ.get("DISPLAY"):
            os.environ.setdefault("MUJOCO_GL", "glx")
        from libero.libero.envs.env_wrapper import ControlEnv
        from .scene import calibrate
        if isinstance(config, (str, Path)):
            config = json.loads(Path(config).read_text(encoding="utf-8-sig"))
        self.config = config
        self.controller = controller
        self._mask = None
        rows = config.get("randomization", {}).get("global_mask_rows")
        if rows is not None:
            height = config["cameras"]["global"]["resolution"][1]
            if (not isinstance(rows, list) or len(rows) != 2
                    or not all(type(i) is int for i in rows)
                    or not 0 <= rows[0] < rows[1] <= height):
                raise ValueError("global_mask_rows must be [start, stop] within image height")
            self._mask = slice(*rows)
        course = self.course = bddl is None
        if course:
            bddl = Path(__file__).with_name("cube.bddl")
        self.backend = ControlEnv(
            bddl_file_name=str(bddl), controller=controller, hard_reset=False,
            use_camera_obs=False, has_offscreen_renderer=False,
            initialization_noise=None, control_freq=20,
            **({"course_config": config} if course else {}),
        )
        if course:
            from .physics import Physics
            calibrate(self.model, config, self.cameras)
            self._physics = Physics(self.model, config["objects"])
        self._renderers = {}
        self.reset(config.get("seed", 0))

    @property
    def model(self):
        return self.backend.env.sim.model._model

    @property
    def data(self):
        return self.backend.env.sim.data._data

    @property
    def action_dim(self):
        return self.backend.env.action_spec[0].size

    @property
    def gripper_width_m(self):
        left, right = (self.data.joint(f"gripper0_finger_joint{i}").qpos[0]
                       for i in (1, 2))
        return float(abs(left - right))

    def reset(self, seed, *, layout=None):
        np.random.seed(seed)
        random.seed(seed)
        if self.course:
            self.physics_params = self._physics.apply(
                self.model, seed, self.config.get("randomization", {}))
        self.backend.reset()
        self.backend.env.robots[0].gripper.current_action[:] = 0
        if self.course:
            from .layout import place
            default = self.config.get("randomization", {}).get("layout", "random")
            place(self, seed, default if layout is None else layout)

    def step(self, action):
        """Apply one low-level robosuite action, never the agent's dict."""
        action = np.asarray(action, dtype=float)
        low, high = self.backend.env.action_spec
        if action.shape != low.shape or not np.all((action >= low) & (action <= high)):
            raise ValueError(f"Expected normalized action with shape {low.shape}")
        self.backend.step(action)
        # Refresh TCP and wrist pose at the final qpos without advancing time.
        self.backend.env.sim.forward()

    def render(self, camera, depth=False):
        import mujoco
        spec = self.config["cameras"][camera]
        w,h = spec["resolution"]
        if camera not in self._renderers:
            self._renderers[camera] = mujoco.Renderer(self.model, height=h, width=w)
        r = self._renderers[camera]
        option = mujoco.MjvOption()
        option.geomgroup[0] = 0  # hide robot collision proxies
        r.update_scene(self.data, camera=self.cameras[camera], scene_option=option)
        if depth:
            r.enable_depth_rendering()
        else:
            r.disable_depth_rendering()
        frame = r.render().copy()
        if camera == "global" and self._mask is not None:
            # 0 m denotes invalid depth. Never infer coordinates from masked pixels.
            frame[self._mask] = 0
        return frame

    def get_state(self):
        """Simulator snapshot for evaluation only."""
        from .judge import snapshot
        raw = self.backend.env.sim.get_state().flatten()
        return snapshot(self, raw) if self.course else raw.copy()

    def close(self):
        for r in self._renderers.values():
            r.close()
        self._renderers.clear()
        self.backend.close()
