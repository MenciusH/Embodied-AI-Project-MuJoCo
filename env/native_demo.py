"""Native MuJoCo Run/Pause/Reset demo. Launch with python -m env.native_demo."""
from contextlib import contextmanager

import mujoco as mj
import mujoco.viewer
import numpy as np

from env import TabletopEnv


def trajectory(data):
    """Fixed fixture demo only. One action per 50 ms of simulation time."""
    tcp = data.site("gripper0_grip_site")
    for target, grip, steps in [
        (None, -1, 22),
        ((-.11, -.075, 1.02), -1, 150),
        ((-.11, -.075, .925), -1, 150),
        (None, 1, 24),
        ((-.11, -.075, 1.045), 1, 150),
        ((-.085, .205, 1.035), 1, 150),
        (None, -1, 24),
        ((-.085, .205, 1.15), -1, 150),
    ]:
        for _ in range(steps):
            error = target - tcp.xpos if target else np.zeros(3)
            if target and np.linalg.norm(error) < .005:
                break
            yield np.array([*np.clip(error/.05, -.42, .42), 0, 0, 0, grip])
    print("Motion complete. Reset to repeat.", flush=True)
    while True:
        yield np.array([0., 0., 0., 0., 0., 0., -1.])


@contextmanager
def controlled_scene():
    env = TabletopEnv("configs/scene.json", controller="OSC_POSE")
    previous = mj.get_mjcb_control()
    try:
        env.reset(0, layout="fixed")
        model = env.model
        initial = env.data.qpos.copy()
        model.geom_rgba[model.geom_group == 0, 3] = 0
        model.stat.center[:] = [-.22, .05, 1.12]
        model.stat.extent = 1.18
        model.vis.global_.azimuth = 105
        model.vis.global_.elevation = -34
        view = mj.MjData(model)
        view.qpos[:] = initial
        mj.mj_forward(model, view)
        robot = env.backend.env.robots[0]
        period = round(.05 / model.opt.timestep)
        last = -1
        actions = trajectory(view)
        action = np.zeros(7)

        def control(m, d):
            nonlocal actions, action, last
            # The controller uses its own MjData for forward kinematics.
            # Only the native viewer advances physics.
            if d is not view:
                return
            tick = round(d.time / m.opt.timestep)
            if tick == last:
                d.ctrl[:] = env.data.ctrl
                return
            if tick < last:
                actions = trajectory(view)
                robot.gripper.current_action[:] = 0
                robot.controller.new_update = True
            last = tick
            if tick == 0:
                d.qpos[:] = initial
                mj.mj_forward(m, d)
            env.data.qpos[:] = d.qpos
            env.data.qvel[:] = d.qvel
            env.data.time = d.time
            update = tick % period == 0
            if update:
                action = next(actions)
            robot.control(action, policy_step=update)
            d.ctrl[:] = env.data.ctrl

        mj.set_mjcb_control(control)
        yield model, view
    finally:
        mj.set_mjcb_control(previous)
        env.close()


if __name__ == "__main__":
    with controlled_scene() as (model, data):
        # A nonempty scene path makes the native viewer align its free camera on load.
        mj.viewer.launch(loader=lambda: (model, data, "configs/scene.json"),
                         show_left_ui=True, show_right_ui=True)
