"""丙模块单元测试（标准库 unittest，pytest 也可发现）。

运行（仓库根目录）::

    python -m unittest control.agent.test_agent -v
    pytest -q
"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Any, Dict, List, Optional

from .run_episode import run_episode
from .state_check import state_check
from .types import ActionType, AgentProtocolError, ControlErrorCode

TASK = {
    "instruction": "把红色方块放进蓝色盒子",
    "target_id": "red_cube",
    "target_color": "red",
    "place_id": "blue_box",
    "place_color": "blue",
}
LIMITS = {"max_retries_per_subgoal": 2, "max_total_steps": 240, "step_timeout_s": 5.0}
FRAMES = {"global": "global.png", "wrist": "wrist.png"}
CONTRACT_PRIMITIVES = {item.value for item in ActionType}


class FakeControl:
    """乙控制模块的桩：记录动作、返回 ok 与两台相机画面，不接仿真。"""

    def __init__(self) -> None:
        self.calls: List[Dict[str, Any]] = []

    def step(self, action: Dict[str, Any]) -> Dict[str, Any]:
        self.calls.append(action)
        return {
            "status": "ok",
            "error_code": ControlErrorCode.OK.value,
            "frames": FRAMES,
            "elapsed_ms": 10.0,
            "step_index": len(self.calls),
            "gripper_width_m": 0.0,
            "message": "",
        }


class QueueProvider:
    """按队列依次返回状态检查标签；`__agent_error__` 模拟不可解析输出。"""

    def __init__(self, labels: List[str]) -> None:
        self.labels = list(labels)

    def __call__(
        self,
        task: Dict[str, Any],
        subgoal: str,
        frames: Dict[str, Any],
        last_action: Optional[Dict[str, Any]],
        last_execution: Dict[str, Any],
    ) -> Dict[str, Any]:
        if not self.labels:
            return {"label": "success", "confidence": 0.5, "reason": "queue empty"}
        label = self.labels.pop(0)
        if label == "__agent_error__":
            raise AgentProtocolError("injected unparseable state check")
        return {"label": label, "confidence": 0.6, "reason": "queue provider"}


def _run(labels: List[str], limits: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    events: List[Dict[str, Any]] = []
    control = FakeControl()
    result = run_episode(
        TASK,
        limits or LIMITS,
        FRAMES,
        control,
        provider=QueueProvider(labels),
        logger=events.append,
    )
    return {"result": result, "control": control, "events": events}


class TestRunEpisode(unittest.TestCase):
    def test_completed_all_success(self) -> None:
        out = _run(["success", "success", "success"])
        self.assertEqual(out["result"]["termination"], "completed")
        self.assertTrue(out["result"]["agent_claimed_success"])
        # grasp: move_to + close + lift = 3；place: move_to + open = 2
        self.assertEqual(len(out["control"].calls), 5)
        event_types = [e["event"] for e in out["events"]]
        self.assertIn("subgoal", event_types)
        self.assertIn("action", event_types)
        self.assertIn("state_check", event_types)
        self.assertNotIn("recovery", event_types)

    def test_recover_then_success(self) -> None:
        out = _run(["success", "empty_grasp", "success", "success"])
        self.assertEqual(out["result"]["termination"], "completed")
        self.assertTrue(out["result"]["agent_claimed_success"])
        recovery = [e for e in out["events"] if e["event"] == "recovery"]
        self.assertEqual(len(recovery), 1)
        self.assertEqual(recovery[0]["attempt"], 1)
        # grasp 3 + 恢复 3 + 重抓 3 + place 2
        self.assertEqual(len(out["control"].calls), 11)

    def test_retry_limit(self) -> None:
        limits = {"max_retries_per_subgoal": 1, "max_total_steps": 240, "step_timeout_s": 5.0}
        out = _run(["success", "empty_grasp", "empty_grasp"], limits=limits)
        self.assertEqual(out["result"]["termination"], "retry_limit")
        self.assertFalse(out["result"]["agent_claimed_success"])

    def test_step_limit(self) -> None:
        limits = {"max_retries_per_subgoal": 2, "max_total_steps": 2, "step_timeout_s": 5.0}
        out = _run(["success", "success", "success"], limits=limits)
        self.assertEqual(out["result"]["termination"], "step_limit")

    def test_agent_error_on_unparseable(self) -> None:
        out = _run(["__agent_error__"])
        self.assertEqual(out["result"]["termination"], "agent_error")
        self.assertIn("agent_error", out["result"])

    def test_actions_use_contract_primitives(self) -> None:
        out = _run(["success", "success", "success"])
        calls = out["control"].calls
        for action in calls:
            self.assertIn(action["type"], CONTRACT_PRIMITIVES)
        move_to = [a for a in calls if a["type"] == ActionType.MOVE_TO.value]
        self.assertTrue(move_to)
        for action in move_to:
            target = action["params"]["target"]
            self.assertEqual(target["mode"], "color")
            self.assertIn("color", target)
        lift = next(a for a in calls if a["type"] == ActionType.LIFT.value)
        self.assertIn("height_m", lift["params"])

    def test_events_carry_model_and_prompt_version(self) -> None:
        out = _run(["success", "success", "success"])
        for event in out["events"]:
            self.assertIn("model_id", event)
            self.assertIn("prompt_version", event)

    def test_events_match_logwriter_schema(self) -> None:
        # 字段与 eval.logwriter._validate_event_specific 的 required 对齐。
        out = _run(["success", "empty_grasp", "success", "success"])
        required = {
            "subgoal": {"subgoal_id", "instruction", "attempt"},
            "action": {"action"},
            "state_check": {"label", "confidence", "reason", "frames", "model_id", "prompt_version"},
            "recovery": {"label", "attempt", "next_action"},
        }
        for event in out["events"]:
            self.assertEqual(event["actor"], "agent")
            self.assertIsInstance(event["step"], int)
            self.assertGreaterEqual(event["step"], 0)
            for key in required[event["event"]]:
                self.assertIn(key, event, f"{event['event']} 缺少 {key}")


class TestStateCheck(unittest.TestCase):
    def test_missing_camera_frame_raises(self) -> None:
        with self.assertRaises(AgentProtocolError):
            state_check(TASK, "g1", {"global": "g.png"}, None, {}, provider=QueueProvider([]))

    def test_bad_label_raises_not_success(self) -> None:
        provider = lambda *a, **k: {"label": "explode", "confidence": 0.5, "reason": "x"}
        with self.assertRaises(AgentProtocolError):
            state_check(TASK, "g2", FRAMES, None, {}, provider=provider)

    def test_default_provider_reads_hinted_label(self) -> None:
        # 不传 provider 时用默认 RuleProvider，读取执行结果里的提示标签（占位用）。
        verdict = state_check(TASK, "g2", FRAMES, None, {"hinted_label": "offset"})
        self.assertEqual(verdict["label"], "offset")
        self.assertGreaterEqual(verdict["confidence"], 0.0)
        self.assertLessEqual(verdict["confidence"], 1.0)
        self.assertIsInstance(verdict["reason"], str)


class TestBoundary(unittest.TestCase):
    def test_no_env_or_judge_import(self) -> None:
        agent_dir = Path(__file__).parent
        for py in agent_dir.glob("*.py"):
            tree = ast.parse(py.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(
                            alias.name == "env" or alias.name.startswith("env."),
                            f"{py.name} 不应 import env",
                        )
                elif isinstance(node, ast.ImportFrom):
                    module = node.module or ""
                    self.assertFalse(
                        module == "env" or module.startswith("env."),
                        f"{py.name} 不应从 env 导入",
                    )


if __name__ == "__main__":
    unittest.main()
