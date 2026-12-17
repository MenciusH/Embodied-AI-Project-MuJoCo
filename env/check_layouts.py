"""Offline 15-seed geometry checks with debug truth. NOT course evaluation."""
import argparse
import csv
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image
from env import TabletopEnv
from env.judge import judge


def measure(e, seed, out):
    e.reset(seed, layout="random")
    d = e.data
    start = d.qpos.copy()
    params = e.physics_params
    assert judge(e.get_state(), e.config)["stage_score"] == 0
    e.reset(seed, layout="random")
    assert np.allclose(start,d.qpos)
    assert params == e.physics_params
    record = dict(seed=seed, debug_truth=True, mass_scale=params["mass_scale"],
                  friction=params["friction"]["table_collision"])
    for name in ("red_cube","green_cube"):
        q = d.joint(name+"_free").qpos
        record.update({name+"_"+k:float(v) for k,v in zip(("x","y","yaw"),
                       (q[0],q[1],2*np.arctan2(q[6],q[3])))})
    for _ in range(10):
        e.step([0]*6+[-1])
    for name in ("red_cube","green_cube"):
        p = d.body(name).xpos
        assert abs(p[2]-.92)<.001
        assert np.linalg.norm(p[:2]-[record[name+"_x"],record[name+"_y"]])<.001
        assert any({e.model.geom(c.geom1).name,e.model.geom(c.geom2).name}
                   == {name, "table_collision"} for c in d.contact)
    for cam in e.cameras:
        rgb = e.render(cam)
        depth = e.render(cam, True)
        Image.fromarray(rgb).save(out / f"{seed:02}_{cam}.png")
        assert np.isfinite(depth).all() and depth.min()>0
        r,g,b = rgb.astype(float).transpose(2,0,1)
        for key,mask in [
            ("red", (r>80)&(r>2*g)&(r>2*b)),
            ("green", (g>65)&(g>1.5*r)&(g>1.4*b)),
            ("blue", (b>70)&(b>1.5*r)&(b>1.35*g))]:
            record[cam+"_"+key+"_pixels"] = int(mask.sum())
    tcp = d.site("gripper0_grip_site")
    cube = d.body("red_cube")
    red = cube.xpos.copy()
    box = d.body("blue_box").xpos.copy()

    def move(target, grip):
        for _ in range(150):
            delta = target-tcp.xpos
            if np.linalg.norm(delta)<.005:
                break
            e.step([*np.clip(delta/.05,-.42,.42),0,0,0,grip])
        return float(np.linalg.norm(target-tcp.xpos))

    move(red+[0,0,.1],-1)
    record["red_error_m"] = move(red+[0,0,.005],-1)
    for _ in range(24):
        e.step([0]*6+[1])
    move(red+[0,0,.125],1)
    record["lift_m"] = float(cube.xpos[2]-red[2])
    record["lift_score"] = judge(e.get_state(), e.config)["stage_score"]
    record["box_error_m"] = move(box+[0,0,.105],1)
    for _ in range(24):
        e.step([0]*6+[-1])
    record["final_score"] = judge(e.get_state(), e.config)["stage_score"]
    record["placed"] = bool(np.all(abs(cube.xpos-box)<[.035,.035,.01]))
    record["visible"] = min(v for k,v in record.items() if k.endswith("_pixels"))>40
    record["reachable"] = max(record["red_error_m"],record["box_error_m"])<.005
    return record


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--physics", action="store_true")
    args = parser.parse_args()
    out = Path("runs") / datetime.now().strftime("layout-%Y%m%d-%H%M%S-%f")
    out.mkdir(parents=True)
    print(out, "debug_truth=true", flush=True)
    config = "configs/experiments/physics.json" if args.physics else "configs/scene.json"
    e = TabletopEnv(config, controller="OSC_POSE")
    try:
        assert e.config["randomization"].get("physics_enabled", False) == args.physics
        rows = []
        with (out/"checks.csv").open("w", encoding="utf-8", newline="") as f:
            for seed in range(15):
                row = measure(e,seed,out)
                if seed == 0:
                    writer = csv.DictWriter(f,fieldnames=list(row))
                    writer.writeheader()
                writer.writerow(row)
                f.flush()
                rows.append(row)
                print(seed,row["visible"],row["reachable"],row["placed"],flush=True)
        print("lifted / placed:", sum(r["lift_score"] == 50 for r in rows),
              sum(r["final_score"] == 100 for r in rows))
        assert len({(r["red_cube_x"],r["red_cube_y"]) for r in rows})==15
        assert all(r["lift_score"] == 50 and r["final_score"] == 100 for r in rows)
        assert all(r["visible"] and r["reachable"] for r in rows)
    finally:
        e.close()
