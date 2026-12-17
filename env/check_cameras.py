"""Offline checks for the course cameras and TCP. Never used by the policy."""
from itertools import product

import mujoco
import numpy as np

from env import TabletopEnv
from env.layout import in_frame


def check(env):
    print("debug_truth=true | offline camera geometry")
    model, data = env.model, env.data
    site = model.site("gripper0_grip_site")
    assert model.body(site.bodyid[0]).name == "gripper0_eef"
    np.testing.assert_allclose(site.pos, 0)
    np.testing.assert_allclose(site.quat, [1, 0, 0, 0])
    cubes = [obj for obj in env.config["objects"] if obj["kind"] == "cube"]
    top = data.site("table_top").xpos[2]
    for obj in cubes:
        region = obj["initial_region"]
        radius = np.linalg.norm(obj["size_m"][:2])/2
        half_z = obj["size_m"][2]/2
        for x, y in product(region["x"], region["y"]):
            assert in_frame(env, np.array([x,y,top+half_z]), [radius,radius,half_z])
    for key, name in env.cameras.items():
        spec = env.config["cameras"][key]
        k = spec["intrinsics"]
        cam = data.camera(name)
        errors = []
        for seed in range(15):
            env.reset(seed, layout="random")
            depth = env.render(key, depth=True)
            for obj in cubes:
                # Project the top face center and intersect the sampled pixel ray
                # with its horizontal plane, accounting for pixel-center rounding.
                p = data.body(obj["id"]).xpos.copy()
                p[2] += obj["size_m"][2]/2
                rot = cam.xmat.reshape(3,3)
                x,y,z = rot.T @ (p-cam.xpos)
                u = int(k["cx"] - k["fx"]*x/z)
                v = int(k["cy"] + k["fy"]*y/z)
                ray = rot @ [(u+.5-k["cx"])/k["fx"], (k["cy"]-v-.5)/k["fy"], -1]
                expected = (p[2]-cam.xpos[2])/ray[2]
                errors.append(abs(float(depth[v,u])-expected))
        print(key, len(errors), "samples, max depth error (mm)", max(errors)*1000)
        assert np.isfinite(errors).all() and max(errors) < .002
    env.step([1]+[0]*(env.action_dim-1))
    tcp = data.site(site.id).xpos.copy()
    wrist = data.camera(env.cameras["wrist"]).xpos.copy()
    mujoco.mj_forward(model,data)
    np.testing.assert_allclose(tcp,data.site(site.id).xpos,rtol=0,atol=1e-9)
    np.testing.assert_allclose(wrist,data.camera(env.cameras["wrist"]).xpos,rtol=0,atol=1e-9)


if __name__ == "__main__":
    env = TabletopEnv("configs/scene.json")
    try:
        check(env)
    finally:
        env.close()
