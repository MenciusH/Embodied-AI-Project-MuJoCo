"""Configuration contract tests for the evaluation entry point."""

import copy
import json
import re
import tempfile
import unittest
from pathlib import Path

from eval.config import (
    ConfigError,
    effective_config,
    load_config,
    sha256_bytes,
    snapshot_bytes,
    validate_config,
)


ROOT = Path(__file__).resolve().parents[1]
BASE_PATH = ROOT / "configs" / "scene.json"


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.base = json.loads(BASE_PATH.read_text(encoding="utf-8"))

    def test_base_config_is_valid_and_loadable(self):
        config = load_config(BASE_PATH)
        validate_config(config)
        self.assertEqual(config["schema_version"], "1.0")
        self.assertGreaterEqual(len(config["objects"]), 3)

    def test_optional_environment_fields_are_accepted(self):
        config = copy.deepcopy(self.base)
        for obj in config["objects"]:
            if obj["role"] != "container":
                obj["fixed_xy_m"] = [-0.1, 0.0]
        config["cameras"]["global"]["modalities"].append("depth")
        config["randomization"].update(
            {
                "layout": "random",
                "physics_enabled": False,
                "physics_only": "mass",
                "grasp_offset_m": 0.02,
                "global_mask_rows": [266, 282],
            }
        )
        validate_config(config)

    def test_effective_seed_is_applied_to_a_copy(self):
        original = copy.deepcopy(self.base)
        effective = effective_config(original, 7)
        self.assertEqual(effective["seed"], 7)
        self.assertEqual(original["seed"], 0)
        self.assertEqual(effective_config(original, 7), effective)

    def test_snapshot_is_stable_and_hashable(self):
        config = effective_config(self.base, 0)
        first = snapshot_bytes(config)
        second = snapshot_bytes(config)
        self.assertEqual(first, second)
        self.assertEqual(sha256_bytes(first), sha256_bytes(second))
        self.assertEqual(json.loads(first), config)

    def test_rejects_contract_violations(self):
        cases = []

        def add(name, mutate, fragment):
            cases.append((name, mutate, fragment))

        add("schema", lambda c: c.update(schema_version="2.0"), r"schema_version")
        add(
            "too-few-objects",
            lambda c: c["objects"].pop(),
            re.escape("至少需要 3 个物体"),
        )
        add(
            "no-distractor",
            lambda c: c["objects"][1].update(role="container", inner_size_m=[0.01, 0.01, 0.01], position_m=[0, 0, 0.9]),
            re.escape("缺少角色") + r".*distractor",
        )
        add(
            "target-role",
            lambda c: c["task"].update(target_id="green_cube"),
            re.escape("target_id"),
        )
        add(
            "min-steps",
            lambda c: c["task"].update(min_steps=2),
            re.escape("min_steps"),
        )
        add(
            "missing-wrist-depth",
            lambda c: c["cameras"]["wrist"].update(
                modalities=[m for m in c["cameras"]["wrist"]["modalities"] if m != "depth"]
            ),
            re.escape("腕部相机必须包含 depth"),
        )
        add(
            "lift-threshold",
            lambda c: c["judge"].update(lift_height_m=0),
            re.escape("lift_height_m"),
        )
        add(
            "step-limit",
            lambda c: c["limits"].update(max_total_steps=0),
            re.escape("max_total_steps"),
        )
        add(
            "duplicate-id",
            lambda c: c["objects"][1].update(id=c["objects"][0]["id"]),
            re.escape("重复的物体 id"),
        )
        add(
            "missing-region",
            lambda c: c["objects"][0].pop("initial_region"),
            re.escape("initial_region"),
        )
        add(
            "invalid-friction",
            lambda c: c["objects"][0].update(friction=-0.1),
            re.escape("friction"),
        )
        add(
            "physics-conflict",
            lambda c: c["randomization"].update(
                physics_enabled=True, physics_only="mass"
            ),
            re.escape("physics_enabled"),
        )
        add(
            "mask-range",
            lambda c: c["randomization"].update(
                global_mask_rows=[0, 1000]
            ),
            re.escape("global_mask_rows"),
        )
        add(
            "mass-zero",
            lambda c: c["randomization"].update(mass_scale=[0, 1]),
            re.escape("mass_scale"),
        )

        for name, mutate, fragment in cases:
            with self.subTest(name=name):
                config = copy.deepcopy(self.base)
                mutate(config)
                with self.assertRaisesRegex(ConfigError, fragment):
                    validate_config(config)

    def test_rejects_non_json_input(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "bad.json"
            path.write_text("{", encoding="utf-8")
            with self.assertRaisesRegex(ConfigError, "JSON"):
                load_config(path)


if __name__ == "__main__":
    unittest.main()
