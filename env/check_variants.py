"""Offline paired initial-view checks, never used by a policy."""
from pathlib import Path

import numpy as np

from env import TabletopEnv


def frames(name):
    env = TabletopEnv(Path("configs/experiments") / (name + ".json")
                      if name else "configs/scene.json")
    try:
        for seed in range(15):
            env.reset(seed)
            yield tuple(env.render(cam, depth) for cam in env.cameras for depth in (False, True))
    finally:
        env.close()


def main():
    print("debug_truth=true | paired reset checks only")
    reference = list(frames(None))
    affected = []
    for seed, (rgb, depth, wrist, wrist_depth) in enumerate(frames("occlusion")):
        base, z, hand, hand_z = reference[seed]
        mask = np.zeros(z.shape[0], dtype=bool)
        mask[266:282] = True
        assert not rgb[mask].any() and not depth[mask].any()
        np.testing.assert_array_equal(rgb[~mask], base[~mask])
        np.testing.assert_allclose(depth[~mask], z[~mask])
        np.testing.assert_array_equal(wrist, hand)
        np.testing.assert_allclose(wrist_depth, hand_z)
        r, g, b = base.astype(float).transpose(2, 0, 1)
        red = (r > 80) & (r > 2*g) & (r > 2*b)
        assert red[~mask].any()
        if red[mask].any():
            affected.append(seed)
    assert affected
    print("Partial red-pixel occlusion at seeds", affected)
    for rgb, depth, wrist, wrist_depth in frames("distractor"):
        for frame in (rgb, wrist):
            r, g, b = frame.astype(float).transpose(2, 0, 1)
            assert ((r > 100) & (g > 90) & (b < 60)).sum() > 40
    print("Yellow visible in both views for 15 seeds")


if __name__ == "__main__":
    main()
