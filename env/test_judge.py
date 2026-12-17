"""Unit tests and simulator regression checks; never use truth for policy input."""
import json
from pathlib import Path

import numpy as np
import pytest

from env import TabletopEnv
from env.judge import Terminal, _TAG, judge

ROOT = Path(__file__).parents[1] / "configs"
CONFIG = json.loads((ROOT / "scene.json").read_text(encoding="utf-8-sig"))
HELD = Terminal(.2, 0, .1, .1, .04, True, True)
PLACED = Terminal(0, 0, 0, .01, .078, False, False)


def score(end):
    return judge(np.array([_TAG, *end]), CONFIG)


@pytest.mark.parametrize("end", [
    HELD._replace(left=False), HELD._replace(right=False),
    HELD._replace(clearance=.05), HELD._replace(left=False, right=False),
    PLACED._replace(x=.08), PLACED._replace(y=-.08),
    PLACED._replace(z=.051), PLACED._replace(z=-.041),
    PLACED._replace(width=.04), HELD._replace(x=0, z=0),
])
def test_none(end):
    result = score(end)
    assert (result["stage"], result["stage_score"], result["verdict"]) == ("none", 0, "fail")


def test_lifted():
    assert score(HELD) == dict(stage="lifted", stage_score=50, verdict="fail",
                               target_id="red_cube", in_container=False,
                               grasped=True, judge_version="1.0")


def test_placed():
    assert score(PLACED) == dict(stage="placed", stage_score=100, verdict="success",
                                 target_id="red_cube", in_container=True,
                                 grasped=False, judge_version="1.0")


def test_no_stacking_or_credit_for_dropped_cube():
    dropped = PLACED._replace(x=.3, clearance=0)
    assert [score(s)["stage_score"] for s in (HELD, PLACED, dropped)] == [50, 100, 0]


def test_old_snapshot_rejected():
    with pytest.raises(ValueError):
        judge(np.zeros(45), CONFIG)


def test_physics_reset_and_snapshot():
    print("debug_truth=true | offline dynamics regression")
    cfg = json.loads((ROOT / "experiments/physics.json").read_text(encoding="utf-8-sig"))
    settings = cfg["randomization"]
    settings["physics_enabled"] = False
    assert cfg == CONFIG
    env = TabletopEnv(cfg)
    try:
        env.reset(4)
        m = env.model
        pose = env.data.qpos.copy()
        base = [a.copy() for a in (m.body_mass, m.body_inertia, m.geom_friction)]
        initial = env.get_state()
        settings["physics_enabled"] = True
        env.reset(4)
        np.testing.assert_allclose(pose, env.data.qpos)
        params = env.physics_params
        factor = params["mass_scale"]
        mu = params["friction"]["table_collision"]
        assert .8 <= factor <= 1.2 and .4 <= mu <= 1
        for name in ("red_cube", "green_cube"):
            i = m.body(name).id
            assert m.body_mass[i] == pytest.approx(base[0][i]*factor)
            np.testing.assert_allclose(m.body_inertia[i], base[1][i]*factor)
            assert m.geom(name).friction[0] == mu
        for _ in range(5):
            env.step([0]*6 + [-1])
        assert any(m.geom("red_cube").id in (c.geom1, c.geom2)
                   and c.friction[0] == pytest.approx(mu) for c in env.data.contact)
        env.reset(7)
        assert params != env.physics_params
        env.reset(4)
        assert params == env.physics_params
        assert judge(initial, cfg)["stage_score"] == 0
        settings["physics_enabled"] = False
        env.reset(4)
        for orig, actual in zip(base, (m.body_mass, m.body_inertia, m.geom_friction)):
            np.testing.assert_allclose(orig, actual)
        settings.update(physics_enabled=True, mass_scale=[1.2, .8])
        with pytest.raises(ValueError, match="mass_scale"):
            env.reset(0)
    finally:
        env.close()
