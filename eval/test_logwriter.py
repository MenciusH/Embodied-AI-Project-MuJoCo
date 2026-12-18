"""Schema and context tests for the shared log writer."""

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from eval.logwriter import (
    SCHEMA_VERSION,
    append_event,
    episode_context,
    load_episode_events,
    log_event,
)


class LogWriterTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.run_dir = Path(self.temporary.name) / "run_test"
        self.run_dir.mkdir()
        self.frames_dir = self.run_dir / "episodes" / "ep000" / "frames"
        self.frames_dir.mkdir(parents=True)

    def tearDown(self):
        self.temporary.cleanup()

    def frames(self, step=1):
        global_path = self.frames_dir / f"step{step:03d}_global.png"
        wrist_path = self.frames_dir / f"step{step:03d}_wrist.png"
        global_path.write_bytes(b"fake-global")
        wrist_path.write_bytes(b"fake-wrist")
        return {"global": str(global_path), "wrist": str(wrist_path)}

    def test_log_event_uses_context_and_normalises_frames(self):
        with episode_context(self.run_dir, "run_test", 0, 0):
            event = log_event(
                "control_result",
                step=1,
                actor="control",
                status="ok",
                error_code="ok",
                elapsed_ms=12,
                frames=self.frames(1),
                step_index=1,
            )
        self.assertEqual(event["schema_version"], SCHEMA_VERSION)
        self.assertEqual(event["run_id"], "run_test")
        self.assertEqual(event["episode"], 0)
        self.assertEqual(event["seed"], 0)
        self.assertEqual(event["frames"]["global"], "episodes/ep000/frames/step001_global.png")
        self.assertIsNotNone(datetime.fromisoformat(event["ts"]).tzinfo)
        events = load_episode_events(self.run_dir, 0)
        self.assertEqual(events, [event])
        raw = (self.run_dir / "episodes" / "ep000.jsonl").read_text(encoding="utf-8")
        self.assertEqual(len(raw.strip().splitlines()), 1)
        self.assertEqual(json.loads(raw), event)

    def test_explicit_common_fields_without_context(self):
        event = append_event(
            self.run_dir,
            "control_result",
            run_id="run_test",
            episode=0,
            seed=0,
            step=1,
            actor="control",
            status="ok",
            error_code="ok",
            elapsed_ms=12,
            frames=self.frames(1),
            step_index=1,
        )
        self.assertEqual(event["run_id"], "run_test")

    def test_requires_step_actor_and_context(self):
        with self.assertRaisesRegex(ValueError, "episode_context"):
            append_event(self.run_dir, "episode_start")
        with episode_context(self.run_dir, "run_test", 0, 0):
            with self.assertRaisesRegex(ValueError, "step 与 actor"):
                append_event(self.run_dir, "episode_start")
            with self.assertRaisesRegex(ValueError, "actor"):
                append_event(self.run_dir, "episode_start", step=0, actor="wrong")

    def test_rejects_inconsistent_context(self):
        with episode_context(self.run_dir, "run_test", 0, 0):
            with self.assertRaisesRegex(ValueError, "run_id"):
                append_event(
                    self.run_dir,
                    "episode_start",
                    run_id="another",
                    step=0,
                    actor="eval",
                    task={},
                    config_sha256="x",
                )

    def test_rejects_invalid_event_shapes(self):
        with episode_context(self.run_dir, "run_test", 0, 0):
            with self.assertRaisesRegex(ValueError, "status"):
                append_event(
                    self.run_dir,
                    "control_result",
                    step=1,
                    actor="control",
                    status="ok",
                    error_code="timeout",
                    elapsed_ms=1,
                    frames=self.frames(1),
                    step_index=1,
                )
            with self.assertRaisesRegex(ValueError, "state_check.label"):
                append_event(
                    self.run_dir,
                    "state_check",
                    step=1,
                    actor="agent",
                    label="unknown",
                    confidence=0.5,
                    reason="x",
                    frames=self.frames(1),
                    model_id="m",
                    prompt_version="p",
                )
            with self.assertRaisesRegex(ValueError, "必须在 run 目录内"):
                append_event(
                    self.run_dir,
                    "state_check",
                    step=1,
                    actor="agent",
                    label="success",
                    confidence=0.5,
                    reason="x",
                    frames={"global": "/tmp/nope.png", "wrist": "/tmp/nope2.png"},
                    model_id="m",
                    prompt_version="p",
                )

    def test_rejects_missing_known_event_fields(self):
        with episode_context(self.run_dir, "run_test", 0, 0):
            with self.assertRaisesRegex(ValueError, "model_id"):
                append_event(
                    self.run_dir,
                    "state_check",
                    step=1,
                    actor="agent",
                    label="success",
                    confidence=0.5,
                    reason="x",
                    frames=self.frames(1),
                    prompt_version="p",
                )


if __name__ == "__main__":
    unittest.main()
