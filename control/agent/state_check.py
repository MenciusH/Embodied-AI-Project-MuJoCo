"""运行期状态检查（丙），契约 1.3 签名固定：

```python
def state_check(task, subgoal, latest_frames, last_action, last_execution) -> dict:
    # -> {"label": "success|empty_grasp|wrong_object|offset",
    #     "confidence": 0.86, "reason": "..."}
```

只看最新两台相机画面、任务、当前子指令和上一步执行结果；不读仿真真值、不调用甲的 judge。
`provider` 是状态检查的模型适配层（规则桩 / 本地 VLM / 云端 VLM），由 `run_episode` 注入。
Issue #6：`run_episode` 默认路径必须使用真实 VLM provider；`RuleProvider` 只留给显式
单测 / 冒烟（`model_id="rule-stub"`，不能当正式成绩），底层 `state_check` 未注入时用它占位。
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Optional

from .types import AgentProtocolError, Label, VALID_LABELS

Provider = Callable[[Dict[str, Any], str, Dict[str, Any], Optional[Dict[str, Any]], Dict[str, Any]], Dict[str, Any]]


def _require_two_frames(latest_frames: Any) -> Dict[str, Any]:
    if not isinstance(latest_frames, dict) or not latest_frames.get("global") or not latest_frames.get("wrist"):
        # 契约 1.3 硬规则 1：必须同时拿到最新全局与腕部画面；缺一台视为违约，不静默放行。
        raise AgentProtocolError("状态检查缺少最新的 global 或 wrist 画面")
    return latest_frames


def _validate(raw: Any) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        raise AgentProtocolError("状态检查输出不是 JSON 对象")
    label = raw.get("label")
    if label not in VALID_LABELS:
        # 契约 1.3 硬规则 2：标签非法 / 解析失败不得当成 success。
        raise AgentProtocolError(f"非法状态检查标签: {label!r}")
    try:
        confidence = float(raw.get("confidence", 1.0))
    except (TypeError, ValueError) as exc:
        raise AgentProtocolError(f"confidence 非法: {raw.get('confidence')!r}") from exc
    confidence = max(0.0, min(1.0, confidence))
    reason = str(raw.get("reason", ""))
    return {"label": label, "confidence": confidence, "reason": reason}


class RuleProvider:
    """规则桩：不接画面，仅用于显式单测 / 冒烟（Issue #6）。

    优先读取执行结果里的 `hinted_label`（测试 / 占位用，真实乙不提供该字段）；
    否则占位放行并在 reason 注明“无视觉证据”。它不是解析失败，不触发 agent_error。
    `model_id="rule-stub"` 只能用于冒烟，正式成绩必须来自真实 VLM provider。
    """

    model_id = "rule-stub"

    def __call__(
        self,
        task: Dict[str, Any],
        subgoal: str,
        latest_frames: Dict[str, Any],
        last_action: Optional[Dict[str, Any]],
        last_execution: Dict[str, Any],
    ) -> Dict[str, Any]:
        hinted = (last_execution or {}).get("hinted_label")
        if hinted in VALID_LABELS:
            return {"label": hinted, "confidence": 0.5, "reason": "rule stub: 执行结果提示标签（占位）"}
        return {"label": Label.SUCCESS.value, "confidence": 0.3,
                "reason": "rule stub: 无视觉证据，占位放行；待接 VLM"}


def state_check(
    task: Dict[str, Any],
    subgoal: str,
    latest_frames: Dict[str, Any],
    last_action: Optional[Dict[str, Any]],
    last_execution: Dict[str, Any],
    *,
    provider: Optional[Provider] = None,
) -> Dict[str, Any]:
    """返回校验后的状态检查结果；输入缺画面或输出非法时抛 AgentProtocolError。"""
    frames = _require_two_frames(latest_frames)
    provider = provider or RuleProvider()
    raw = provider(task, subgoal, frames, last_action, last_execution or {})
    return _validate(raw)
