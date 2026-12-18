"""Terminal scoring only. Never expose evaluation snapshots to the policy."""
from typing import NamedTuple

import numpy as np


class Terminal(NamedTuple):
    # Target center relative to the box body, in world axes (box is fixed).
    x: float
    y: float
    z: float
    clearance: float
    width: float
    left: bool
    right: bool


# Mark the suffix so a legacy raw state cannot silently produce a score.
_TAG = 20261217.0


def snapshot(env, raw):
    m, d, task = env.model, env.data, env.config["task"]
    target = task["target_id"]
    cube = d.geom(target)
    rel = cube.xpos - d.body(task["place_id"]).xpos
    half_height = np.abs(cube.xmat.reshape(3, 3)[2]) @ m.geom(target).size
    top = d.geom("table_collision").xpos[2] + m.geom("table_collision").size[2]
    contacts = set()
    for c in d.contact:
        if c.efc_address >= 0 and cube.id in (c.geom1, c.geom2):
            contacts.add(m.geom(c.geom2 if c.geom1 == cube.id else c.geom1).name)
    fingers = [any(f"gripper0_finger{i}_{part}" in contacts
                   for part in ("collision", "pad_collision")) for i in (1, 2)]
    end = Terminal(*rel, cube.xpos[2] - half_height - top, env.gripper_width_m, *fingers)
    return np.concatenate((raw, [_TAG, *end]))


def judge(state, config):
    """Pure final-state judge. Pass the complete course get_state() vector."""
    a = np.asarray(state, dtype=float)
    n = len(Terminal._fields)
    if (a.ndim != 1 or a.size < n+1 or a[-n-1] != _TAG or not np.isfinite(a).all()):
        raise ValueError("Expected a finite course snapshot from env.get_state()")
    s = Terminal(*a[-n:])
    task, rules = config["task"], config["judge"]
    box = next(o for o in config["objects"] if o["id"] == task["place_id"])
    w, depth, height = box["inner_size_m"]
    top = box["size_m"][2] / 2
    tol, lift = rules["place_tolerance_m"], rules["lift_height_m"]
    if not (np.isfinite([tol, lift]).all() and tol >= 0 and lift > 0):
        raise ValueError("Invalid scoring thresholds")
    inside = bool(abs(s.x) <= w/2 + tol and abs(s.y) <= depth/2 + tol
                  and top-height-tol <= s.z <= top+tol)
    grasped = bool(s.left and s.right)
    if inside and s.width >= .06 and not grasped:
        stage, score = "placed", 100
    elif not inside and grasped and s.clearance > lift + 1e-12:
        stage, score = "lifted", 50
    else:
        stage, score = "none", 0
    return dict(verdict="success" if stage == "placed" else "fail", stage=stage,
                stage_score=score, target_id=task["target_id"], in_container=inside,
                grasped=grasped, judge_version="1.0")
