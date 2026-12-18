"""Offline reset regression tests. No rendering or controller policy needed."""
import json
from pathlib import Path

import numpy as np
import pytest

from env import TabletopEnv


@pytest.mark.parametrize("omit_optional", [False, True])
def test_reset_modes(omit_optional):
    config = json.loads((Path(__file__).parents[1]/"configs/scene.json").read_text(encoding="utf-8-sig"))
    if omit_optional:
        config["randomization"].pop("layout", None)
        for obj in config["objects"]:
            obj.pop("fixed_xy_m", None)
    print("debug_truth=true | reset regression test")
    env = TabletopEnv(config)
    try:
        def poses():
            return np.array([env.data.body(k).xpos[:2].copy()
                             for k in ("red_cube", "green_cube")])

        expected = ([[-.1, 0], [.04, 0]] if omit_optional else
                    [[-.11, -.075], [.035, .025]])
        layouts = []
        for seed in range(15):
            env.reset(seed, layout="fixed")
            np.testing.assert_allclose(poses(), expected)
            env.reset(seed)
            layouts.append(poses().flatten())
            env.reset(seed, layout="random")
            np.testing.assert_allclose(poses().flatten(), layouts[-1])
        assert len(np.unique(layouts, axis=0)) == 15
    finally:
        env.close()
