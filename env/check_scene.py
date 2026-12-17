"""Offline fixture test only. Uses known coordinates, never for evaluation."""
from pathlib import Path

import numpy as np
from PIL import Image

from env import TabletopEnv


def check():
    env = TabletopEnv("configs/scene.json", controller="OSC_POSE")
    out = Path("runs/course")
    out.mkdir(parents=True, exist_ok=True)
    try:
        env.reset(seed=0, layout="fixed")
        tcp = env.data.site("gripper0_grip_site")
        print("debug_truth=true | fixed layout unit test only")
        cube = env.data.body("red_cube")
        start = cube.xpos.copy()
        box = env.data.body("blue_box").xpos.copy()

        def move(target, grip):
            for _ in range(150):
                delta = target - tcp.xpos
                if np.linalg.norm(delta) < .005:
                    return
                env.step([*np.clip(delta/.05, -.42, .42), 0, 0, 0, grip])
            raise RuntimeError(f"TCP failed to reach {target}")

        def hold(grip):
            for _ in range(24):
                env.step([0]*6 + [grip])

        def shot(name):
            Image.fromarray(env.render("global")).save(out / f"{name}.png")

        move(start + [0,0,.1], -1)
        move(start + [0,0,.005], -1)
        hold(1)
        move(start + [0,0,.125], 1)
        shot("lift")
        print("lift (m)", cube.xpos[2] - start[2])
        assert cube.xpos[2] - start[2] > .05
        move(box + [0,0,.105], 1)
        hold(-1)
        move(box + [0,0,.22], -1)
        shot("placed")
        print("final offset from box center (m)", cube.xpos - box)
        assert np.all(np.abs(cube.xpos - box) < [.035,.035,.01])
        assert env.gripper_width_m > .06
    finally:
        env.close()


if __name__ == "__main__":
    check()
