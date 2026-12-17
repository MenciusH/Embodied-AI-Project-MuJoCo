"""Tests for controlled-experiment validation and comparison reports."""

import copy
import csv
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from eval import test_eval_pipeline as pipeline
from eval.compare import (
    ComparisonError,
    compare_runs,
    diff_configs,
    write_comparison,
)
from eval.harness import run_evaluation


ROOT = Path(__file__).resolve().parents[1]
BASE_CONFIG = ROOT / "configs" / "scene.json"


class CompareTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.logs_root = self.root / "logs"
        self.now = datetime(
            2026, 12, 18, 2, 0, 0, tzinfo=timezone(timedelta(hours=8))
        )

    def tearDown(self):
        self.temporary.cleanup()

    def _variant(self, name, mutate):
        config = json.loads(BASE_CONFIG.read_text(encoding="utf-8"))
        mutate(config)
        path = self.root / f"{name}.json"
        path.write_text(
            json.dumps(config, ensure_ascii=False), encoding="utf-8"
        )
        return path

    def _run(self, config_path, tag, git_commit="abc123"):
        return run_evaluation(
            config_path,
            episodes=3,
            seed=100,
            tag=tag,
            logs_root=self.logs_root,
            controller_factory=pipeline.FakeController,
            run_episode_fn=pipeline.fake_run_episode,
            judge_fn=pipeline.fake_judge,
            git_commit=git_commit,
            git_dirty=False,
            clock=lambda: self.now,
        )

    def test_diff_is_atomic_for_lists_and_detects_multiple_fields(self):
        base = json.loads(BASE_CONFIG.read_text(encoding="utf-8"))
        variant = copy.deepcopy(base)
        variant["randomization"]["friction"] = [0.2, 0.9]
        differences = diff_configs(base, variant)
        self.assertEqual(
            [difference.path for difference in differences],
            ["$.randomization.friction"],
        )

        variant = copy.deepcopy(base)
        variant["randomization"]["friction"] = [0.2, 0.9]
        variant["randomization"]["mass_scale"] = [0.5, 1.5]
        self.assertEqual(len(diff_configs(base, variant)), 2)

    def test_same_config_but_different_declared_seed_is_ignored_by_diff(self):
        base = json.loads(BASE_CONFIG.read_text(encoding="utf-8"))
        variant = copy.deepcopy(base)
        variant["seed"] = 99
        self.assertEqual(diff_configs(base, variant), [])

    def test_valid_config_experiment_produces_comparison(self):
        variant_path = self._variant(
            "grasp_offset",
            lambda config: config["randomization"].update(grasp_offset_m=0.02),
        )
        baseline = self._run(BASE_CONFIG, "base")
        variant = self._run(variant_path, "variant")
        comparison = compare_runs(baseline, variant)

        self.assertEqual(comparison["experiment_variable"]["type"], "config")
        self.assertEqual(
            comparison["experiment_variable"]["path"],
            "$.randomization.grasp_offset_m",
        )
        self.assertEqual(comparison["checks"]["config_differences"], 1)
        self.assertEqual(
            comparison["metrics"]["delta"],
            {
                "success_rate": 0.0,
                "average_stage_score": 0.0,
                "average_steps": 0.0,
            },
        )
        self.assertEqual(
            comparison["paired"],
            {
                "both_success": 2,
                "baseline_only": 0,
                "variant_only": 0,
                "both_fail": 1,
            },
        )
        self.assertEqual(len(comparison["episodes"]), 3)
        self.assertTrue(any("3 局" in warning for warning in comparison["warnings"]))
        self.assertTrue(
            any("完全相同" in warning for warning in comparison["warnings"])
        )
        self.assertEqual(comparison["baseline"]["model_id"], "fake-model")
        self.assertEqual(comparison["baseline"]["prompt_version"], "p1")

        out = self.root / "comparison"
        write_comparison(comparison, out)
        self.assertEqual(
            sorted(path.name for path in out.iterdir()),
            ["comparison.csv", "comparison.json", "comparison.md"],
        )
        with (out / "comparison.csv").open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[2]["baseline_judge_verdict"], "fail")
        markdown = (out / "comparison.md").read_text(encoding="utf-8")
        self.assertIn("对照实验比较", markdown)
        self.assertIn("$.randomization.grasp_offset_m", markdown)
        self.assertIn("both_fail", markdown)

    def test_multiple_config_fields_are_rejected(self):
        variant_path = self._variant(
            "multi",
            lambda config: (
                config["randomization"].update(grasp_offset_m=0.02),
                config["judge"].update(place_tolerance_m=0.03),
            ),
        )
        baseline = self._run(BASE_CONFIG, "base")
        variant = self._run(variant_path, "variant")
        with self.assertRaisesRegex(ComparisonError, "多个字段"):
            compare_runs(baseline, variant)

    def test_two_runs_with_no_variable_are_rejected(self):
        baseline = self._run(BASE_CONFIG, "base")
        variant = self._run(BASE_CONFIG, "variant")
        with self.assertRaisesRegex(ComparisonError, "没有任何实验变量"):
            compare_runs(baseline, variant)

    def test_git_commit_difference_is_rejected_even_for_prompt_run(self):
        baseline = self._run(BASE_CONFIG, "base", git_commit="abc123")
        variant = self._run(BASE_CONFIG, "variant", git_commit="def456")
        with self.assertRaisesRegex(ComparisonError, "git_commit"):
            compare_runs(baseline, variant)

    def test_prompt_version_change_is_an_allowed_experiment_variable(self):
        baseline = self._run(BASE_CONFIG, "base")
        original = pipeline.log_event

        def p2_log_event(event, **fields):
            if event == "state_check":
                fields["prompt_version"] = "p2"
            return original(event, **fields)

        with mock.patch.object(
            pipeline, "log_event", side_effect=p2_log_event
        ):
            variant = self._run(BASE_CONFIG, "variant")
        comparison = compare_runs(baseline, variant)
        self.assertEqual(
            comparison["experiment_variable"],
            {
                "type": "prompt_version",
                "baseline": "p1",
                "variant": "p2",
            },
        )
        self.assertEqual(comparison["checks"]["config_differences"], 0)
        self.assertTrue(comparison["checks"]["prompt_changed"])


if __name__ == "__main__":
    unittest.main()
