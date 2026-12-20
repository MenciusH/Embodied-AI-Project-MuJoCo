"""真实视觉 VLM provider（Issue #6）。

Provider 签名对齐 :data:`control.agent.state_check.Provider`::

    provider(task, subgoal, frames, last_action, last_execution) ->
        {"label": "success|empty_grasp|wrong_object|offset",
         "confidence": 0.0~1.0, "reason": str}

真实 provider 由 :func:`control.agent.run_episode.run_episode` 内部默认构造；
丁按冻结四参 ``run_episode(task, limits, initial_frames, control)`` 调用，
不传 ``provider / model_id / logger``。模型开关、base_url、模型名、密钥只从
环境变量读取，密钥不入库、不写日志、也不进入 ``reason``。

边界（契约 1.3）：本模块不 import ``env``、不调用甲的 ``judge``、不读物体真值位姿；
判断依据只有最新双相机画面、任务、子目标、上一步动作与乙返回的执行结果。
"""
from __future__ import annotations

import base64
import json
import mimetypes
import os
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from .prompts import VERIFY_PROMPT
from .types import AgentProtocolError

#: ``client(base_url, api_key, messages) -> assistant 文本``，单测注入以隔离网络。
Client = Callable[[str, str, Dict[str, Any]], str]
#: ``image_loader(path) -> 图片字节``，单测注入以隔离真实帧文件。
ImageLoader = Callable[[str], bytes]
DEFAULT_USER_AGENT = "embodied-ai-eval/1.0"
DEFAULT_MAX_TOKENS = 2048


def _read_image(path: str, loader: Optional[ImageLoader]) -> bytes:
    try:
        if loader is not None:
            return loader(path)
        return Path(path).read_bytes()
    except OSError as exc:
        # 画面是状态检查的唯一视觉依据；读不到不能静默放行（Issue #6）。
        raise AgentProtocolError(f"无法读取最新画面 {path!r}: {exc}") from exc


def _strip_json(text: str) -> Dict[str, Any]:
    """从模型回复里提取 JSON 对象；解析失败抛 :class:`AgentProtocolError`。"""
    text = (text or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:].strip()
    first, last = text.find("{"), text.rfind("}")
    if first < 0 or last <= first:
        raise AgentProtocolError(f"VLM 输出不是 JSON 对象: {text[:120]!r}")
    try:
        parsed = json.loads(text[first : last + 1])
    except (ValueError, TypeError) as exc:
        raise AgentProtocolError(f"VLM 输出 JSON 解析失败: {exc}") from exc
    if not isinstance(parsed, dict):
        raise AgentProtocolError("VLM 输出不是 JSON 对象")
    return parsed


def _action_brief(action: Optional[Dict[str, Any]]) -> str:
    if not action:
        return "无"
    action_type = action.get("type")
    params = action.get("params") or {}
    if action_type == "move_to":
        target = params.get("target") or {}
        detail = target.get("color") or target.get("position_m") or ""
        return f"move_to({target.get('mode')}, {detail})"
    return str(action_type)


class VLMProvider:
    """OpenAI 兼容多模态 chat completions 状态检查 provider。

    Args:
        model_id: 写入每条 ``state_check`` 事件的实际模型标识；同一 run 必须一致。
        base_url: chat completions 接口地址；缺省取 ``AGENT_VLM_BASE_URL``。
        api_key:  接口密钥；只在运行时使用，不入库、不写日志。
        model:    请求体里的模型名；缺省与 ``model_id`` 相同。
        client:    可注入的调用函数，便于单测隔离网络；正式运行走 :meth:`_http_chat`。
        image_loader: 可注入的帧读取函数，便于单测隔离真实文件。
        timeout_s: 单次请求超时秒数。
        max_tokens: 单次回复 token 上限；推理模型需要为思维链留出预算。
        user_agent: HTTP User-Agent（避免被要求正常客户端标识的网关拒绝）。
        session_id: OpenCode 系网关的稳定会话 ID；缺省每次 provider 创建生成。
    """

    def __init__(
        self,
        model_id: str,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        client: Optional[Client] = None,
        image_loader: Optional[ImageLoader] = None,
        timeout_s: float = 60.0,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        user_agent: str = DEFAULT_USER_AGENT,
        session_id: Optional[str] = None,
    ) -> None:
        if not model_id:
            raise AgentProtocolError("VLMProvider 需要非空 model_id")
        self.model_id = model_id
        self._base_url = base_url
        self._api_key = api_key
        self._model = model or model_id
        self._client = client
        self._image_loader = image_loader
        self._timeout_s = float(timeout_s)
        self._max_tokens = int(max_tokens)
        self._user_agent = user_agent
        self._session_id = session_id or ("ses_" + uuid.uuid4().hex)

    def __call__(
        self,
        task: Dict[str, Any],
        subgoal: str,
        frames: Dict[str, Any],
        last_action: Optional[Dict[str, Any]],
        last_execution: Dict[str, Any],
    ) -> Dict[str, Any]:
        try:
            if self._client is not None:
                messages = self._build_messages(task, subgoal, frames, last_action, last_execution)
                text = self._client(self._base_url or "", self._api_key or "", messages)
            else:
                self._ensure_configured()
                messages = self._build_messages(task, subgoal, frames, last_action, last_execution)
                text = self._http_chat(messages)
        except AgentProtocolError:
            raise
        except Exception as exc:  # 网络 / 序列化等失败同样不得静默放行
            raise AgentProtocolError(f"VLM provider 调用失败: {exc}") from exc

        raw = _strip_json(text)
        return {
            "label": raw.get("label"),
            "confidence": raw.get("confidence", 0.5),
            "reason": str(raw.get("reason", "")),
        }

    def _ensure_configured(self) -> None:
        if not self._base_url or not self._api_key:
            raise AgentProtocolError(
                "VLM provider 未配置：缺少 AGENT_VLM_BASE_URL / AGENT_VLM_API_KEY；"
                "正式评测不得回退规则桩静默放行"
            )

    def _request_headers(self) -> Dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self._api_key}",
            "User-Agent": self._user_agent,
        }
        host = (urllib.parse.urlparse(self._base_url or "").hostname or "").lower()
        if host == "opencode.ai" or host.endswith(".opencode.ai"):
            # OpenCode Go 自 2026-09 起要求每个会话带稳定会话头，缺失会 400
            # MissingSessionID；同一 provider 实例在同一局复用同一 ID。
            headers["x-opencode-session"] = self._session_id
        return headers

    def _http_chat(self, messages: Dict[str, Any]) -> str:
        body = json.dumps(
            {
                "model": self._model,
                "messages": messages,
                "temperature": 0.1,
                "max_tokens": self._max_tokens,
            }
        ).encode("utf-8")
        request = urllib.request.Request(
            self._base_url,
            data=body,
            method="POST",
            headers=self._request_headers(),
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout_s) as response:
                data = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, ValueError) as exc:
            raise AgentProtocolError(f"VLM 调用失败: {exc}") from exc
        try:
            choice = data["choices"][0]
            content = choice["message"]["content"]
            finish = choice.get("finish_reason")
        except (KeyError, IndexError, TypeError) as exc:
            raise AgentProtocolError(f"VLM 响应结构非法: {exc}") from exc
        if finish == "length":
            raise AgentProtocolError(
                f"VLM 响应被 max_tokens 截断（finish_reason={finish!r}）"
            )
        if not isinstance(content, str) or not content.strip():
            raise AgentProtocolError(
                f"VLM 响应 content 为空（finish_reason={finish!r}）"
            )
        return content

    def _build_messages(
        self,
        task: Dict[str, Any],
        subgoal: str,
        frames: Dict[str, Any],
        last_action: Optional[Dict[str, Any]],
        last_execution: Dict[str, Any],
    ) -> Dict[str, Any]:
        instruction = str(task.get("instruction", ""))
        target_color = str(task.get("target_color", ""))
        place_color = str(task.get("place_color", ""))
        execution = {
            "error_code": last_execution.get("error_code"),
            "gripper_width_m": last_execution.get("gripper_width_m"),
            "step_index": last_execution.get("step_index"),
        }
        system = VERIFY_PROMPT.format(
            subgoal=subgoal,
            history="最近动作与执行结果见 user 消息",
        )
        text = (
            f"任务指令：{instruction}\n"
            f"目标颜色：{target_color}；容器颜色：{place_color}\n"
            f"上一步动作：{_action_brief(last_action)}\n"
            f"上一步执行结果：{json.dumps(execution, ensure_ascii=False)}\n"
            "请依据以下最新全局与腕部画面判断，只输出约定 JSON。"
        )
        content: list[Any] = [{"type": "text", "text": text}]
        for camera in ("global", "wrist"):
            image_bytes = _read_image(frames[camera], self._image_loader)
            mime = mimetypes.guess_type(frames[camera])[0] or "image/png"
            encoded = base64.b64encode(image_bytes).decode("ascii")
            content.append(
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{encoded}"}}
            )
        return [
            {"role": "system", "content": system},
            {"role": "user", "content": content},
        ]


def build_default_provider() -> Any:
    """构造 ``run_episode`` 默认使用的 provider。

    - ``AGENT_PROVIDER=rule``：显式冒烟 / 单测开关，返回 :class:`RuleProvider`
      （``model_id="rule-stub"``，只能用于冒烟，不能当正式成绩）。
    - 缺省或其他值：返回 :class:`VLMProvider`；模型名 / model_id 取
      ``AGENT_VLM_MODEL``，接口取 ``AGENT_VLM_BASE_URL``，密钥取 ``AGENT_VLM_API_KEY``。
    """
    provider_name = os.environ.get("AGENT_PROVIDER", "vlm").strip().lower()
    if provider_name == "rule":
        from .state_check import RuleProvider

        return RuleProvider()

    model = os.environ.get("AGENT_VLM_MODEL", "").strip()
    return VLMProvider(
        model_id=model or "vlm-provider",
        base_url=os.environ.get("AGENT_VLM_BASE_URL") or None,
        api_key=os.environ.get("AGENT_VLM_API_KEY") or None,
        model=model or None,
    )
