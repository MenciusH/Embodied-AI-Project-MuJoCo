"""End-to-end fake-component tests for the evaluation harness."""

import csv
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from eval.harness import EvaluationError, run_evaluation
from eval.logwriter import load_episode_events, log_event
from eval.metrics import MetricsError, load_episode_record


ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "configs" / "scene.json"


class FakeController:
    """A contract-compatible fake of 乙's Controller. No MuJoCo required."""

    def __init__(self, config):
        self.config = config
        self.current_seed = None
        self.step_index = 0
        self.frame_dir = None
        self.final_outcome = None

    def _frame_paths(self, index):
        global_path = self.frame_dir / f"step{index:03d}_global.png"
        wrist_path = self.frame_dir / f"step{index:03d}_wrist.png"
        global_path.write_bytes(b"fake-global")
        wrist_path.write_bytes(b"fake-wrist")
        return {"global": str(global_path), "wrist": str(wrist_path)}

    def reset(self, seed, frame_dir=None):
        self.current_seed = seed
        self.step_index = 0
        self.final_outcome = None
        self.frame_dir = Path(frame_dir)
        return {"frames": self._frame_paths(0), "step_index": 0}

    def step(self, action):
        self.step_index += 1
        frames = self._frame_paths(self.step_index)
        log_event(
            "control_result",
            step=self.step_index,
            actor="control",
            status="ok",
            error_code="ok",
            elapsed_ms=12,
            frames=frames,
            step_index=self.step_index,
        )
        return {
            "status": "ok",
            "error_code": "ok",
            "frames": frames,
            "step_index": self.step_index,
        }

    def get_state(self):
        return {"seed": self.current_seed, "outcome": self.final_outcome}


def fake_judge(state, config):
    if state["outcome"] == "placed":
        return {
            "verdict": "success",
            "stage": "placed",
            "stage_score": 100,
            "target_id": "red_cube",
            "in_container": True,
            "grasped": False,
            "judge_version": "1.0",
        }
    if state["outcome"] == "lifted":
        return {
            "verdict": "fail",
            "stage": "lifted",
            "stage_score": 50,
            "target_id": "red_cube",
            "in_container": False,
            "grasped": True,
            "judge_version": "1.0",
        }
    return {
        "verdict": "fail",
        "stage": "none",
        "stage_score": 0,
        "target_id": "red_cube",
        "in_container": False,
        "grasped": False,
        "judge_version": "1.0",
    }


def fake_run_episode(task, limits, initial_frames, control):
    seed = control.current_seed
    if seed == 100:
        plan = [("success", False), ("success", False)]
        termination, claimed, outcome = "completed", True, "placed"
    elif seed == 101:
        plan = [("empty_grasp", True), ("success", False)]
        termination, claimed, outcome = "completed", True, "placed"
    elif seed == 102:
        plan = [("empty_grasp", True), ("empty_grasp", False)]
        # Deliberately claim success while judge sees none: this is data for
        # the agent_judge_agreement metric, not a harness error.
        termination, claimed, outcome = "retry_limit", True, "none"
    else:
        raise AssertionError(f"unexpected seed {seed}")

    log_event(
        "subgoal",
        step=0,
        actor="agent",
        subgoal_id="grasp_red",
        instruction="抓住红色方块",
        attempt=1,
    )
    for label, needs_recovery in plan:
        next_step = control.step_index + 1
        log_event(
            "action",
            step=next_step,
            actor="agent",
            action={"type": "move_to", "params": {"target": {"mode": "color", "color": "red"}}},
        )
        result = control.step({})
        log_event(
            "state_check",
            step=result["step_index"],
            actor="agent",
            label=label,
            confidence=0.9,
            reason="fake",
            frames=result["frames"],
            model_id="fake-model",
            prompt_version="p1",
        )
        if needs_recovery:
            log_event(
                "recovery",
                step=result["step_index"],
                actor="agent",
                label=label,
                attempt=1,
                next_action={"type": "open_gripper"},
            )
    control.final_outcome = outcome
    return {"termination": termination, "agent_claimed_success": claimed}


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.logs_root = Path(self.temporary.name) / "logs"
        self.now = datetime(
            2026, 12, 20, 15, 0, 0, tzinfo=timezone(timedelta(hours=8))
        )

    def tearDown(self):
        self.temporary.cleanup()

    def run_fake(self, **overrides):
        options = dict(
            config_path=CONFIG_PATH,
            episodes=3,
            seed=100,
            tag="demo",
            logs_root=self.logs_root,
            controller_factory=FakeController,
            run_episode_fn=fake_run_episode,
            judge_fn=fake_judge,
            git_commit="abc123",
            git_dirty=False,
            clock=lambda: self.now,
        )
        options.update(overrides)
        return run_evaluation(**options)

    def test_three_fake_episodes_produce_all_artifacts(self):
        run_dir = self.run_fake()
        self.assertEqual(run_dir.name, "run_20261220_150000_demo")
        self.assertEqual(
            sorted(path.name for path in run_dir.iterdir()),
            [
                "config.json",
                "episodes",
                "failure_breakdown.csv",
                "metrics.csv",
                "run.json",
                "summary.json",
            ],
        )

        config = json.loads((run_dir / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(config["seed"], 100)
        run_doc = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
        self.assertEqual(run_doc["status"], "completed")
        self.assertEqual(run_doc["episodes"], 3)
        self.assertEqual(run_doc["episodes_completed"], 3)
        self.assertEqual(run_doc["seed"], 100)
        self.assertEqual(run_doc["model_id"], "fake-model")
        self.assertEqual(run_doc["prompt_version"], "p1")
        self.assertEqual(run_doc["judge_version"], "1.0")
        self.assertEqual(run_doc["git_commit"], "abc123")

        summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual(summary["episodes"], 3)
        self.assertEqual(summary["successes"], 2)
        self.assertAlmostEqual(summary["success_rate"], 2 / 3)
        self.assertAlmostEqual(summary["average_stage_score"], 200 / 3)
        self.assertAlmostEqual(summary["average_steps"], 2.0)
        self.assertAlmostEqual(summary["agent_judge_agreement_rate"], 2 / 3)
        self.assertEqual(summary["recovery_episodes"], 2)
        self.assertEqual(summary["recovery_successes"], 1)
        self.assertEqual(summary["failure_labels"], {"empty_grasp": 1})
        self.assertEqual(
            summary["terminations"], {"completed": 2, "retry_limit": 1}
        )
        self.assertEqual(summary["model_id"], "fake-model")
        self.assertEqual(summary["prompt_version"], "p1")
        self.assertEqual(summary["judge_version"], "1.0")

        with (run_dir / "metrics.csv").open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["judge_verdict"], "success")
        self.assertEqual(rows[0]["stage_score"], "100")
        self.assertEqual(rows[2]["judge_verdict"], "fail")
        self.assertEqual(rows[2]["steps"], "2")
        self.assertEqual(rows[2]["termination"], "retry_limit")
        self.assertEqual(rows[2]["agent_claimed_success"], "true")

        with (run_dir / "failure_breakdown.csv").open(
            encoding="utf-8", newline=""
        ) as handle:
            failures = list(csv.DictReader(handle))
        self.assertEqual(
            failures,
            [
                {
                    "failure_label": "empty_grasp",
                    "episodes": "1",
                    "share_of_failed_episodes": "1.000000",
                }
            ],
        )

        events = load_episode_events(run_dir, 2)
        self.assertEqual(events[0]["event"], "episode_start")
        self.assertEqual(events[-1]["event"], "episode_end")
        self.assertEqual(
            sum(1 for event in events if event["event"] == "control_result"), 2
        )
        state_checks = [event for event in events if event["event"] == "state_check"]
        control_results = [
            event for event in events if event["event"] == "control_result"
        ]
        self.assertEqual(state_checks[0]["frames"], control_results[0]["frames"])
        self.assertEqual(state_checks[1]["frames"], control_results[1]["frames"])
        self.assertEqual(
            json.loads((run_dir / "run.json").read_text(encoding="utf-8"))[
                "episodes_completed"
            ],
            3,
        )
        first_events = load_episode_events(run_dir, 0)
        self.assertEqual(first_events[0]["frames"], {
            "global": "episodes/ep000/frames/step000_global.png",
            "wrist": "episodes/ep000/frames/step000_wrist.png",
        })
        self.assertEqual(first_events[0]["task"]["target_color"], "red")
        self.assertEqual(first_events[0]["task"]["place_color"], "blue")

    def test_agent_error_reason_is_preserved_in_log(self):
        def broken_agent(task, limits, initial_frames, control):
            control.final_outcome = "none"
            return {
                "termination": "agent_error",
                "agent_claimed_success": False,
                "agent_error": "状态检查输出无法解析",
            }

        run_dir = self.run_fake(episodes=1, run_episode_fn=broken_agent)
        events = load_episode_events(run_dir, 0)
        self.assertEqual(events[-1]["termination"], "agent_error")
        self.assertEqual(events[-1]["agent_error"], "状态检查输出无法解析")
        record = load_episode_record(
            run_dir, 0, 100, run_dir.name,
            json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))[
                "config_sha256"
            ],
        )
        self.assertEqual(record.termination, "agent_error")

    def test_relative_logs_root_does_not_duplicate_frame_paths(self):
        previous = os.getcwd()
        os.chdir(self.temporary.name)
        try:
            run_dir = self.run_fake(
                logs_root=Path("logs"),
                tag="relative",
            )
        finally:
            os.chdir(previous)

        self.assertTrue(run_dir.is_absolute())
        for episode in range(3):
            events = load_episode_events(run_dir, episode)
            initial = events[0]["frames"]
            for camera in ("global", "wrist"):
                self.assertFalse(Path(initial[camera]).is_absolute())
                self.assertTrue((run_dir / initial[camera]).is_file())
            controls = [
                event["frames"]
                for event in events
                if event["event"] == "control_result"
            ]
            self.assertTrue(all(not Path(p).is_absolute() for frames in controls for p in frames.values()))

    def test_reused_control_frames_are_rejected(self):
        run_dir = self.run_fake()
        summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))

        def reuse(events):
            controls = [e for e in events if e["event"] == "control_result"]
            checks = [e for e in events if e["event"] == "state_check"]
            controls[1]["frames"] = dict(controls[0]["frames"])
            checks[1]["frames"] = dict(controls[1]["frames"])
            return events

        self._rewrite_events(run_dir, 1, reuse)
        with self.assertRaisesRegex(MetricsError, "复用"):
            load_episode_record(
                run_dir, 1, 101, run_dir.name, summary["config_sha256"]
            )

    def test_completed_episode_without_state_check_is_rejected(self):
        run_dir = self.run_fake()
        summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
        self._rewrite_events(
            run_dir,
            0,
            lambda events: [e for e in events if e["event"] != "state_check"],
        )
        with self.assertRaisesRegex(MetricsError, "state_check"):
            load_episode_record(
                run_dir, 0, 100, run_dir.name, summary["config_sha256"]
            )

    def test_completed_episode_requires_state_check_after_last_control(self):
        run_dir = self.run_fake()
        summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))

        def drop_final_check(events):
            last_check = max(
                i for i, e in enumerate(events) if e["event"] == "state_check"
            )
            return [e for i, e in enumerate(events) if i != last_check]

        self._rewrite_events(run_dir, 0, drop_final_check)
        with self.assertRaisesRegex(MetricsError, "之后没有 state_check"):
            load_episode_record(
                run_dir, 0, 100, run_dir.name, summary["config_sha256"]
            )

    def test_initial_state_check_must_use_reset_frames(self):
        run_dir = self.run_fake()
        summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
        original_events = load_episode_events(run_dir, 0)

        def with_initial(events, use_reset_frames):
            template = json.loads(
                json.dumps(next(e for e in events if e["event"] == "state_check"))
            )
            template["step"] = 0
            template["label"] = "success"
            if use_reset_frames:
                template["frames"] = dict(events[0]["frames"])
            else:
                first_control = next(
                    e for e in events if e["event"] == "control_result"
                )
                template["frames"] = dict(first_control["frames"])
            return [events[0], template] + events[1:]

        self._rewrite_events(
            run_dir, 0, lambda events: with_initial(events, True)
        )
        record = load_episode_record(
            run_dir, 0, 100, run_dir.name, summary["config_sha256"]
        )
        self.assertTrue(record.success)

        self._rewrite_events(
            run_dir, 0, lambda events: with_initial(original_events, False)
        )
        with self.assertRaisesRegex(MetricsError, "初始画面"):
            load_episode_record(
                run_dir, 0, 100, run_dir.name, summary["config_sha256"]
            )

    def test_step_limit_without_state_check_is_allowed(self):
        def early_agent(task, limits, initial_frames, control):
            control.final_outcome = "none"
            return {"termination": "step_limit", "agent_claimed_success": False}

        run_dir = self.run_fake(episodes=1, run_episode_fn=early_agent)
        record = load_episode_record(
            run_dir, 0, 100, run_dir.name,
            json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))[
                "config_sha256"
            ],
        )
        self.assertEqual(record.steps, 0)
        self.assertEqual(record.termination, "step_limit")

    def test_unexpected_agent_exception_aborts_without_summary(self):
        def raising_agent(*args, **kwargs):
            raise RuntimeError("boom")

        with self.assertRaisesRegex(RuntimeError, "boom"):
            self.run_fake(run_episode_fn=raising_agent)
        runs = list(self.logs_root.glob("run_*"))
        self.assertEqual(len(runs), 1)
        run_dir = runs[0]
        run_doc = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
        self.assertEqual(run_doc["status"], "aborted")
        self.assertEqual(run_doc["episodes_completed"], 0)
        self.assertIn("RuntimeError: boom", run_doc["error"])
        self.assertFalse((run_dir / "summary.json").exists())
        self.assertTrue((run_dir / "episodes" / "ep000.jsonl").exists())

    def test_missing_frame_dir_support_fails_preflight_without_run(self):
        class LegacyController(FakeController):
            def reset(self, seed):
                return super().reset(seed)

        with self.assertRaisesRegex(EvaluationError, "frame_dir"):
            self.run_fake(controller_factory=LegacyController)
        self.assertFalse(self.logs_root.exists())

    def _rewrite_events(self, run_dir, episode, transform):
        path = run_dir / "episodes" / f"ep{episode:03d}.jsonl"
        events = load_episode_events(run_dir, episode)
        path.write_text(
            "".join(
                json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n"
                for event in transform(events)
            ),
            encoding="utf-8",
        )

    def test_missing_judge_is_rejected_by_finalizer(self):
        run_dir = self.run_fake()
        summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
        self._rewrite_events(
            run_dir,
            0,
            lambda events: [e for e in events if e["event"] != "judge"],
        )
        with self.assertRaisesRegex(MetricsError, "judge"):
            load_episode_record(
                run_dir,
                0,
                100,
                run_dir.name,
                summary["config_sha256"],
            )

    def test_stale_state_check_frames_are_rejected(self):
        run_dir = self.run_fake()
        summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))

        def use_old_frames(events):
            control = [e for e in events if e["event"] == "control_result"]
            checks = [e for e in events if e["event"] == "state_check"]
            checks[1]["frames"] = dict(control[0]["frames"])
            return events

        self._rewrite_events(run_dir, 1, use_old_frames)
        with self.assertRaisesRegex(MetricsError, "最新"):
            load_episode_record(
                run_dir,
                1,
                101,
                run_dir.name,
                summary["config_sha256"],
            )

    def test_missing_frame_file_is_rejected(self):
        run_dir = self.run_fake()
        summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
        first = load_episode_events(run_dir, 0)
        control = next(e for e in first if e["event"] == "control_result")
        (run_dir / control["frames"]["global"]).unlink()
        with self.assertRaisesRegex(MetricsError, "文件不存在"):
            load_episode_record(
                run_dir,
                0,
                100,
                run_dir.name,
                summary["config_sha256"],
            )


if __name__ == "__main__":
    unittest.main()
