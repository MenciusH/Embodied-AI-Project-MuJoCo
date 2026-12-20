"""Issue #6 口径单元测试：真实 VLM provider、model_id 登记、日志异常不吞。

标准库 unittest，pytest 也可发现。运行（仓库根目录）::

    python -m unittest control.agent.test_vlm_provider -v
    pytest -q
"""
from __future__ import annotations

import json
import os
import sys
import types
import unittest
from typing import Any, Dict, List, Optional
from unittest import mock

from .run_episode import run_episode
from .state_check import RuleProvider, state_check
from .types import AgentProtocolError
from .vlm_provider import VLMProvider, build_default_provider

TASK = {
    "instruction": "把红色方块放进蓝色盒子",
    "target_id": "red_cube",
    "target_color": "red",
    "place_id": "blue_box",
    "place_color": "blue",
}
LIMITS = {"max_retries_per_subgoal": 2, "max_total_steps": 240, "step_timeout_s": 5.0}
FRAMES = {"global": "ep0/global.png", "wrist": "ep0/wrist.png"}


class FakeControl:
    """乙 Controller 桩：返回 ok 与双相机画面，不接仿真。"""

    def __init__(self) -> None:
        self.calls: List[Dict[str, Any]] = []

    def step(self, action: Dict[str, Any]) -> Dict[str, Any]:
        self.calls.append(action)
        return {
            "status": "ok",
            "error_code": "ok",
            "frames": FRAMES,
            "elapsed_ms": 1.0,
            "step_index": len(self.calls),
            "gripper_width_m": 0.0,
            "message": "",
        }


class FixedProvider:
    """按队列返回标签的可注入 provider，自带 model_id。"""

    def __init__(self, labels: List[str], model_id: str = "test-vlm") -> None:
        self.labels = list(labels)
        self.model_id = model_id

    def __call__(
        self,
        task: Dict[str, Any],
        subgoal: str,
        frames: Dict[str, Any],
        last_action: Optional[Dict[str, Any]],
        last_execution: Dict[str, Any],
    ) -> Dict[str, Any]:
        label = self.labels.pop(0) if self.labels else "success"
        return {"label": label, "confidence": 0.6, "reason": "fixed provider"}


class FakeImageLoader:
    def __init__(self) -> None:
        self.paths: List[str] = []

    def __call__(self, path: str) -> bytes:
        self.paths.append(path)
        return b"\x89PNG-fake"


class FakeClient:
    def __init__(self, text: str = "", raises: Optional[Exception] = None) -> None:
        self.text = text
        self.raises = raises
        self.calls: List[Dict[str, Any]] = []

    def __call__(self, base_url: str, api_key: str, messages: Dict[str, Any]) -> str:
        self.calls.append({"base_url": base_url, "api_key": api_key, "messages": messages})
        if self.raises is not None:
            raise self.raises
        return self.text


def _json(label: str, confidence: float = 0.8, reason: str = "视觉判断") -> str:
    return f'{{"label": "{label}", "confidence": {confidence}, "reason": "{reason}"}}'


class TestVLMProvider(unittest.TestCase):
    def test_parses_label_and_sends_both_frames(self) -> None:
        client = FakeClient(_json("empty_grasp", 0.82, "视觉判断"))
        loader = FakeImageLoader()
        provider = VLMProvider(model_id="vlm-test", client=client, image_loader=loader)
        verdict = state_check(TASK, "g2 抓取抬起", FRAMES, {"type": "lift"}, {"error_code": "ok"}, provider=provider)

        self.assertEqual(verdict["label"], "empty_grasp")
        self.assertAlmostEqual(verdict["confidence"], 0.82)
        self.assertEqual(verdict["reason"], "视觉判断")
        # 两张帧都被读取并进入图像消息。
        self.assertEqual(sorted(loader.paths), sorted(FRAMES.values()))
        messages = client.calls[0]["messages"]
        user_content = messages[1]["content"]
        images = [part for part in user_content if part["type"] == "image_url"]
        self.assertEqual(len(images), 2)
        self.assertTrue(images[0]["image_url"]["url"].startswith("data:image"))
        self.assertIn("g2 抓取抬起", messages[0]["content"])

    def test_strips_json_fence(self) -> None:
        client = FakeClient("```json\n" + _json("wrong_object") + "\n```")
        provider = VLMProvider(model_id="vlm-test", client=client, image_loader=FakeImageLoader())
        verdict = state_check(TASK, "g2", FRAMES, None, {}, provider=provider)
        self.assertEqual(verdict["label"], "wrong_object")

    def test_bad_json_raises_agent_error(self) -> None:
        client = FakeClient("这不是 JSON")
        provider = VLMProvider(model_id="vlm-test", client=client, image_loader=FakeImageLoader())
        with self.assertRaises(AgentProtocolError):
            state_check(TASK, "g2", FRAMES, None, {}, provider=provider)

    def test_client_exception_wrapped_as_agent_error(self) -> None:
        client = FakeClient(raises=RuntimeError("network down"))
        provider = VLMProvider(model_id="vlm-test", client=client, image_loader=FakeImageLoader())
        with self.assertRaises(AgentProtocolError):
            state_check(TASK, "g2", FRAMES, None, {}, provider=provider)

    def test_unconfigured_vlm_raises_instead_of_passing(self) -> None:
        # 无 client、无 base_url / key：必须报 agent_error，不能回退规则桩放行。
        provider = VLMProvider(model_id="vlm-test")
        with self.assertRaises(AgentProtocolError):
            state_check(TASK, "g2", FRAMES, None, {}, provider=provider)

    def test_invalid_label_rejected_by_state_check(self) -> None:
        client = FakeClient(_json("explode"))
        provider = VLMProvider(model_id="vlm-test", client=client, image_loader=FakeImageLoader())
        with self.assertRaises(AgentProtocolError):
            state_check(TASK, "g2", FRAMES, None, {}, provider=provider)


class _FakeHTTPResponse:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def __enter__(self) -> "_FakeHTTPResponse":
        return self

    def __exit__(self, *args: Any) -> bool:
        return False

    def read(self) -> bytes:
        return self._payload


class TestHTTPTransport(unittest.TestCase):
    def _response(self, content: str) -> _FakeHTTPResponse:
        return _FakeHTTPResponse(
            json.dumps(
                {
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {"content": content},
                        }
                    ]
                }
            ).encode("utf-8")
        )

    def test_opencode_go_headers_session_and_token_budget(self) -> None:
        captured: List[Any] = []
        payload = _json("success", 0.8, "ok")

        def fake_urlopen(request: Any, timeout: float = 0) -> _FakeHTTPResponse:
            captured.append(request)
            return self._response(payload)

        provider = VLMProvider(
            model_id="deepseek-v4.1-flash",
            base_url="https://opencode.ai/inference/go/openai/v1/chat/completions",
            api_key="test-key",
            image_loader=FakeImageLoader(),
        )
        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            first = state_check(TASK, "g2", FRAMES, None, {}, provider=provider)
            state_check(TASK, "g3", FRAMES, None, {}, provider=provider)
        self.assertEqual(first["label"], "success")
        self.assertEqual(len(captured), 2)
        headers = [
            {key.lower(): value for key, value in request.headers.items()}
            for request in captured
        ]
        self.assertEqual(headers[0]["user-agent"], "embodied-ai-eval/1.0")
        self.assertTrue(headers[0]["x-opencode-session"].startswith("ses_"))
        self.assertEqual(
            headers[0]["x-opencode-session"], headers[1]["x-opencode-session"]
        )
        body = json.loads(captured[0].data.decode("utf-8"))
        self.assertEqual(body["max_tokens"], 2048)
        self.assertNotIn("test-key", captured[0].data.decode("utf-8"))

    def test_non_opencode_host_gets_ua_but_no_session_header(self) -> None:
        captured: List[Any] = []

        def fake_urlopen(request: Any, timeout: float = 0) -> _FakeHTTPResponse:
            captured.append(request)
            return self._response(_json("success"))

        provider = VLMProvider(
            model_id="other-vlm",
            base_url="https://api.example.com/v1/chat/completions",
            api_key="test-key",
            image_loader=FakeImageLoader(),
            max_tokens=2048,
        )
        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            state_check(TASK, "g2", FRAMES, None, {}, provider=provider)
        headers = {key.lower(): value for key, value in captured[0].headers.items()}
        self.assertEqual(headers["user-agent"], "embodied-ai-eval/1.0")
        self.assertNotIn("x-opencode-session", headers)
        self.assertEqual(
            json.loads(captured[0].data.decode("utf-8"))["max_tokens"], 2048
        )

    def test_empty_content_reports_finish_reason(self) -> None:
        provider = VLMProvider(
            model_id="deepseek-v4.1-flash",
            base_url="https://opencode.ai/inference/go/openai/v1/chat/completions",
            api_key="test-key",
            image_loader=FakeImageLoader(),
        )
        def empty(request: Any, timeout: float = 0) -> _FakeHTTPResponse:
            return _FakeHTTPResponse(
                json.dumps(
                    {
                        "choices": [
                            {
                                "finish_reason": "length",
                                "message": {"content": ""},
                            }
                        ]
                    }
                ).encode("utf-8")
            )

        with mock.patch("urllib.request.urlopen", side_effect=empty):
            with self.assertRaisesRegex(AgentProtocolError, "finish_reason='length'"):
                state_check(TASK, "g2", FRAMES, None, {}, provider=provider)


class TestDefaultProviderFactory(unittest.TestCase):
    def test_rule_switch_returns_rule_provider(self) -> None:
        with mock.patch.dict(os.environ, {"AGENT_PROVIDER": "rule"}):
            provider = build_default_provider()
        self.assertIsInstance(provider, RuleProvider)
        self.assertEqual(provider.model_id, "rule-stub")

    def test_default_builds_vlm_provider_with_model_id(self) -> None:
        env = {"AGENT_VLM_MODEL": "doubao-vision-pro", "AGENT_VLM_BASE_URL": "https://example/v3",
               "AGENT_VLM_API_KEY": "secret-not-in-repo"}
        with mock.patch.dict(os.environ, env, clear=False):
            os.environ.pop("AGENT_PROVIDER", None)
            provider = build_default_provider()
        self.assertIsInstance(provider, VLMProvider)
        self.assertEqual(provider.model_id, "doubao-vision-pro")
        self.assertEqual(provider._model, "doubao-vision-pro")


class TestRunEpisodeModelId(unittest.TestCase):
    def test_provider_model_id_written_to_state_check(self) -> None:
        events: List[Dict[str, Any]] = []
        result = run_episode(
            TASK, LIMITS, FRAMES, FakeControl(),
            provider=FixedProvider(["success"] * 3, model_id="vlm-a"),
            logger=events.append,
        )
        self.assertEqual(result["termination"], "completed")
        for event in events:
            if event["event"] == "state_check":
                self.assertEqual(event["model_id"], "vlm-a")
                self.assertEqual(event["prompt_version"], "p1")

    def test_explicit_model_id_overrides_provider(self) -> None:
        events: List[Dict[str, Any]] = []
        run_episode(
            TASK, LIMITS, FRAMES, FakeControl(),
            provider=FixedProvider(["success"] * 3, model_id="vlm-a"),
            logger=events.append, model_id="explicit-model",
        )
        self.assertTrue(all(e["model_id"] == "explicit-model" for e in events))


class TestEmitErrorPolicy(unittest.TestCase):
    """Issue #6 第 2 条：只降级无 episode_context 场景；校验 / IO 异常必须暴露。"""

    def setUp(self) -> None:
        self._saved: Dict[str, Any] = {}

    def tearDown(self) -> None:
        for key, value in self._saved.items():
            if value is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = value

    def _install_fake_logwriter(self, log_event: Any) -> None:
        for key in ("eval", "eval.logwriter"):
            self._saved[key] = sys.modules.pop(key, None)
        eval_pkg = types.ModuleType("eval")
        eval_pkg.__path__ = []
        logwriter = types.ModuleType("eval.logwriter")
        logwriter.log_event = log_event
        sys.modules["eval"] = eval_pkg
        sys.modules["eval.logwriter"] = logwriter

    def test_log_validation_error_propagates(self) -> None:
        def boom(_event: str, **_fields: Any) -> None:
            raise ValueError("字段非法，必须暴露，不能静默丢事件")

        self._install_fake_logwriter(boom)
        with self.assertRaises(ValueError):
            run_episode(
                TASK, LIMITS, FRAMES, FakeControl(),
                provider=FixedProvider(["success"] * 3),
            )

    def test_no_context_error_degrades_without_crash(self) -> None:
        def no_context(_event: str, **_fields: Any) -> None:
            raise RuntimeError("当前没有 episode_context")

        self._install_fake_logwriter(no_context)
        result = run_episode(
            TASK, LIMITS, FRAMES, FakeControl(),
            provider=FixedProvider(["success"] * 3),
        )
        self.assertEqual(result["termination"], "completed")


class TestDefaultRunDoesNotSilentlyPass(unittest.TestCase):
    def test_unconfigured_default_run_ends_agent_error(self) -> None:
        # 不注入 provider / logger、不配 VLM：默认路径不得用规则桩静默放行。
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AGENT_PROVIDER", None)
            os.environ.pop("AGENT_VLM_BASE_URL", None)
            os.environ.pop("AGENT_VLM_API_KEY", None)
            result = run_episode(TASK, LIMITS, FRAMES, FakeControl())
        self.assertEqual(result["termination"], "agent_error")
        self.assertIn("agent_error", result)


if __name__ == "__main__":
    unittest.main()
