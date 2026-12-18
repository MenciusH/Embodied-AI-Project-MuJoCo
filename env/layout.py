"""Seeded placement in the actual LIBERO table frame (meters)."""
from itertools import product
import mujoco as mj
import numpy as np


def fixed_xy(obj):
    """Use the configured center or the midpoint of the allowed XY region."""
    if "fixed_xy_m" in obj:
        return obj["fixed_xy_m"]
    return [np.mean(obj["initial_region"][axis]) for axis in ("x", "y")]


def in_frame(env, center, half):
    # Enclose any yaw in a square. Reject even partially cropped cubes.
    points = center + np.array(list(product((-1,1), repeat=3))) * half
    for key, name in env.cameras.items():
        cam = env.data.camera(name)
        xyz = (points - cam.xpos) @ cam.xmat.reshape(3,3)
        w,h = env.config["cameras"][key]["resolution"]
        f = env.config["cameras"][key]["intrinsics"]["fy"]
        if np.any(-xyz[:,2] <= 0) or np.any(
                abs(xyz[:,:2])*f >= -xyz[:,2:]*(np.array([w,h])/2-3)):
            return False
    return True


def place(env, seed, layout):
    if layout not in ("fixed", "random"):
        raise ValueError("layout must be fixed or random")
    rng = np.random.default_rng(seed)
    m,d = env.model,env.data
    mj.mj_forward(m,d)
    table = d.geom("table_collision").xpos
    half = m.geom("table_collision").size
    top = table[2]+half[2]
    objects = env.config["objects"]
    box = next(o for o in objects if o["id"] == env.config["task"]["place_id"])
    center = np.array(box["position_m"])
    size = np.array(box["size_m"])/2
    if (np.any(abs(center[:2]-table[:2])+size[:2] >= half[:2])
            or not np.isclose(center[2]-size[2],top)):
        raise ValueError("Box must rest on tabletop")
    cubes = [o for o in objects if o["kind"] == "cube"]
    for _ in range(256 if layout == "random" else 1):
        poses = []
        for o in cubes:
            if layout == "random":
                region = o["initial_region"]
                x,y,yaw = (rng.uniform(*region[k]) for k in ("x","y","yaw"))
            else:
                x,y = fixed_xy(o)
                yaw = 0.
            xy = np.array([x,y])
            radius = np.linalg.norm(o["size_m"][:2])/2
            z = o["size_m"][2]/2
            pos = np.array([x,y,top+z])
            if np.any(abs(xy-table[:2])+radius+.01 >= half[:2]):
                break
            # Reserve 7 cm from cube center for the open fingers and approach error.
            clearance = max(radius + .01, .07 if o["role"] == "target" else 0.)
            if np.all(abs(xy-center[:2]) < size[:2]+clearance):
                break
            if any(np.linalg.norm(xy-p[:2]) < radius+r+.045 for _,p,r,_ in poses):
                break
            if not in_frame(env,pos,[radius,radius,z]):
                break
            poses.append((o["id"],pos,radius,yaw))
        else:
            for name,pos,_,yaw in poses:
                joint = d.joint(name+"_free")
                joint.qpos[:] = [*pos,np.cos(yaw/2),0,0,np.sin(yaw/2)]
                joint.qvel[:] = 0
            mj.mj_forward(m,d)
            return
    raise ValueError(f"No valid {layout} layout for seed {seed}, check bounds and camera poses")
