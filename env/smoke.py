"""Run LIBERO controller checks separately, with optional RGB-D checks."""
import argparse
import numpy as np

from env import TabletopEnv

MODES = ("JOINT_POSITION", "OSC_POSE")


def check(mode, cameras):
    env = (TabletopEnv("configs/scene.json") if mode == "OSC_POSE"
           else TabletopEnv("configs/scene.json", controller=mode))
    try:
        env.reset(1)
        assert env.controller == mode
        m, d = env.model, env.data
        print(mode, "action_dim =", env.action_dim)
        assert env.action_dim == (8 if mode == "JOINT_POSITION" else 7)
        for kind, n in [("joint", m.njnt), ("actuator", m.nu), ("camera", m.ncam)]:
            print(kind, [getattr(m, kind)(i).name for i in range(n)])
        tcp = d.site("gripper0_grip_site")
        joint = d.joint("robot0_joint1")
        move = np.zeros(env.action_dim)
        move[-1] = -1
        for _ in range(12):
            env.step(move)
        initial = tcp.xpos.copy()
        q0 = joint.qpos[0]
        if mode == "JOINT_POSITION":
            move[0] = 0.2  # Increase joint 1
        else:
            move[2] = 0.2  # Raise the TCP in world Z
        for _ in range(8):
            env.step(move)
        delta = tcp.xpos - initial
        dq = joint.qpos[0] - q0
        print("TCP displacement (m)", delta, "joint1 change (rad)", dq)
        assert (dq if mode == "JOINT_POSITION" else delta[2]) > 0.001
        widths = [env.gripper_width_m]
        for grip in (1, -1):
            action = np.zeros(env.action_dim)
            action[-1] = grip
            for _ in range(18):
                env.step(action)
            widths.append(env.gripper_width_m)
        print("open / closed / reopened (m)", widths)
        assert min(widths[0], widths[2]) - widths[1] > 0.01
        env.reset(1)
        assert env.model is m and env.data is d and np.isfinite(env.get_state()).all()
        if cameras:
            for name in env.cameras:
                rgb = env.render(name)
                depth = env.render(name, depth=True)
                w,h = env.config["cameras"][name]["resolution"]
                assert rgb.shape == (h,w,3) and depth.shape == (h,w)
                assert np.isfinite(depth).all() and depth.min() > 0
                print(name, rgb.shape, depth.shape)
        print(mode, "PASS")
    finally:
        env.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--controller", choices=(*MODES, "both"), default="both")
    parser.add_argument("--no-camera", action="store_true")
    args = parser.parse_args()
    for mode in MODES if args.controller == "both" else (args.controller,):
        check(mode, not args.no_camera)
