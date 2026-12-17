"""Each variant must change only its stated variable and preserve paired layouts."""
import json
from pathlib import Path

import numpy as np
import pytest

from env import TabletopEnv
from env.judge import judge

ROOT = Path(__file__).parents[1] / "configs"
BASE = json.loads((ROOT / "scene.json").read_text(encoding="utf-8-sig"))


def positions(env):
    return np.array([env.data.joint(k + "_free").qpos.copy()
                     for k in ("red_cube", "green_cube")])


@pytest.fixture(scope="module")
def reference():
    print("debug_truth=true | offline variant regression")
    env = TabletopEnv(BASE)
    try:
        paired = []
        for seed in range(15):
            env.reset(seed)
            paired.append(positions(env))
        env.reset(0, layout="fixed")
        return paired, positions(env), env.physics_params
    finally:
        env.close()


@pytest.mark.parametrize("name,field", [
    ("mass", "physics_only"), ("friction", "physics_only"),
    ("physics", "physics_enabled"), ("fixed", "layout"),
    ("distractor", "objects"), ("occlusion", "global_mask_rows"),
    ("grasp_offset", "grasp_offset_m"),
])
def test_variant(name, field, reference):
    path = ROOT / "experiments" / f"{name}.json"
    cfg = json.loads(path.read_text(encoding="utf-8-sig"))
    if field == "objects":
        assert cfg["objects"].pop()["id"] == "yellow_cube"
    else:
        cfg["randomization"].pop(field)
        if field in BASE["randomization"]:
            cfg["randomization"][field] = BASE["randomization"][field]
    assert cfg == BASE
    paired, fixed, nominal = reference
    env = TabletopEnv(path)
    try:
        for seed in range(15):
            env.reset(seed)
            np.testing.assert_allclose(positions(env), fixed if name == "fixed" else paired[seed])
            assert judge(env.get_state(), env.config)["stage_score"] == 0
            params = env.physics_params
            if name == "mass":
                assert params["friction"] == nominal["friction"]
                assert .8 <= params["mass_scale"] <= 1.2 and params["mass_scale"] != 1
            if name == "friction":
                assert params["mass_kg"] == nominal["mass_kg"]
                assert .4 <= params["friction"]["table_collision"] <= 1
                assert params["friction"] != nominal["friction"]
            if name == "grasp_offset":
                assert env.config["randomization"]["grasp_offset_m"] == .02
    finally:
        env.close()
