"""单局闭环入口（丙），契约 4.2 签名固定：

```python
run_episode(task, limits, initial_frames, control) -> {
    "termination": "completed|retry_limit|step_limit|agent_error",
    "agent_claimed_success": bool,
}
```

边界：丙不调用 `judge`、不算成绩、不读物体真值；阶段与成绩由丁在局末调用甲的 `judge` 给出。
日志：丙只通过可选 `logger` 回调产出事件 dict（`actor="agent"`）；写 JSONL 归丁的 `append_event`，
丙不自己拼日志行。

Issue #6：冻结四参签名，丁不传 provider / model_id / logger；真实 VLM provider 由本模块
内部默认构造（模型 / 开关走环境变量，密钥不入库）。`provider / logger / model_id` 仅留给
显式单测与冒烟。
"""
from __future__ import annotations

import importlib
from typing import Any, Callable, Dict, Optional

from .prompts import DEFAULT_MODEL_ID, PROMPT_VERSION
from .state_check import Provider, state_check
from .vlm_provider import build_default_provider
from .types import (
    AgentProtocolError,
    ControlErrorCode,
    Label,
    SubGoal,
    Termination,
    make_close_gripper,
    make_lift,
    make_move_to_color,
    make_open_gripper,
)

Logger = Callable[[Dict[str, Any]], None]


def _decompose(task: Dict[str, Any]) -> list[SubGoal]:
    target_color = task.get("target_color", "red")
    place_color = task.get("place_color", "blue")
    return [
        SubGoal("g1", "识别目标并排除干扰物", "inspect"),
        SubGoal("g2", f"绕开干扰物抓取{target_color}目标并可靠抬起", "grasp"),
        SubGoal("g3", f"把目标放入{place_color}盒子并确认松开", "place"),
    ]


def _end(termination: Termination, claimed: bool, reason: str = "") -> Dict[str, Any]:
    result: Dict[str, Any] = {
        "termination": termination.value,
        "agent_claimed_success": claimed,
    }
    if reason:
        result["agent_error"] = reason
    return result


def run_episode(
    task: Dict[str, Any],
    limits: Dict[str, Any],
    initial_frames: Dict[str, Any],
    control: Any,
    *,
    provider: Optional[Provider] = None,
    logger: Optional[Logger] = None,
    model_id: Optional[str] = None,
    lift_height_m: float = 0.05,
) -> Dict[str, Any]:
    limits = limits or {}
    max_retries = int(limits.get("max_retries_per_subgoal", 2))
    max_steps = int(limits.get("max_total_steps", 240))
    provider = provider or build_default_provider()
    # model_id 整局解析一次，保证同一 run 的 state_check 事件 model_id 一致（Issue #6）。
    resolved_model_id = model_id or getattr(provider, "model_id", None) or DEFAULT_MODEL_ID
    state: Dict[str, Any] = {"steps": 0, "claimed": False, "frames": initial_frames or {}, "last_step": 0}

    def _step_index() -> int:
        """当前已完成控制步号：优先取乙 Controller.step_index，否则用丙内部计数兜底。"""
        return int(getattr(control, "step_index", state["last_step"]) or 0)

    def emit(event: str, **fields: Any) -> None:
        # 事件字段对齐契约第 3 节与 eval.logwriter 的 required 校验；
        # schema_version / ts / run_id / episode / seed 由丁的写入器统一补齐。
        payload: Dict[str, Any] = {
            "actor": "agent",
            "model_id": resolved_model_id,
            "prompt_version": PROMPT_VERSION,
            **fields,
        }
        if logger is not None:
            # 可选回调仅供单元测试捕获事件；真实评测走共享日志写入器。
            logger({"event": event, **payload})
            return
        try:
            logwriter = importlib.import_module("eval.logwriter")
        except ImportError:
            # 未接入丁的日志模块（独立单测 / 冒烟）：降级跳过。
            return
        log_event = getattr(logwriter, "log_event", None)
        if not callable(log_event):
            return
        try:
            log_event(event, **payload)
        except (RuntimeError, NotImplementedError):
            # 仅“无 episode_context 的独立单测”场景降级（logwriter.current_run_dir 抛
            # RuntimeError）；评测上下文内的字段校验 ValueError、写盘 FileNotFoundError /
            # OSError 必须向上暴露，不静默丢事件（Issue #6）。
            return

    def check(sub: SubGoal, action: Optional[Dict[str, Any]], execution: Dict[str, Any]) -> Dict[str, Any]:
        verdict = state_check(task, sub.instruction, state["frames"], action, execution, provider=provider)
        state["claimed"] = verdict["label"] == Label.SUCCESS.value
        step = execution.get("step_index", _step_index())
        state["last_step"] = step
        emit("state_check", step=step, label=verdict["label"], confidence=verdict["confidence"],
             reason=verdict["reason"], frames=state["frames"])
        return verdict

    def step_control(action: Dict[str, Any]) -> Dict[str, Any]:
        emit("action", step=_step_index() + 1, action=action)
        execution = control.step(action)
        state["steps"] += 1
        state["last_step"] = execution.get("step_index", _step_index()) if isinstance(execution, dict) else state["last_step"]
        if isinstance(execution, dict) and execution.get("frames"):
            state["frames"] = execution["frames"]
        return execution or {}

    def recovery_actions() -> list[Dict[str, Any]]:
        return [
            make_open_gripper(),
            make_lift(0.08),
            make_move_to_color(task.get("target_color", "red")),
        ]

    subgoals = _decompose(task)
    for sub in subgoals:
        attempt = 0
        while True:
            if state["steps"] >= max_steps:
                return _end(Termination.STEP_LIMIT, state["claimed"])
            emit("subgoal", step=_step_index(), subgoal_id=sub.id, instruction=sub.instruction, attempt=attempt)
            try:
                if sub.kind == "inspect":
                    check(sub, None, {"error_code": ControlErrorCode.OK.value})
                    break

                if sub.kind == "grasp":
                    actions = [
                        make_move_to_color(task.get("target_color", "red")),
                        make_close_gripper(),
                        make_lift(lift_height_m),
                    ]
                else:
                    actions = [
                        make_move_to_color(task.get("place_color", "blue")),
                        make_open_gripper(),
                    ]

                verdict: Optional[Dict[str, Any]] = None
                execution: Dict[str, Any] = {}
                for action in actions:
                    if state["steps"] >= max_steps:
                        return _end(Termination.STEP_LIMIT, state["claimed"])
                    execution = step_control(action)
                    error_code = execution.get("error_code", ControlErrorCode.OK.value)
                    if error_code in (ControlErrorCode.NO_SOLUTION.value, ControlErrorCode.TIMEOUT.value):
                        # 契约 1.3 守卫：no_solution / timeout 直接转恢复，计入重试。
                        verdict = {
                            "label": Label.OFFSET.value,
                            "confidence": 0.5,
                            "reason": f"执行错误码 {error_code}，转入恢复",
                        }
                        state["claimed"] = False
                        break
                else:
                    verdict = check(sub, actions[-1], execution)

                if verdict is None or verdict["label"] == Label.SUCCESS.value:
                    sub.done = True
                    break

                if attempt >= max_retries:
                    return _end(Termination.RETRY_LIMIT, state["claimed"])
                attempt += 1
                recovery = recovery_actions()
                emit("recovery", step=state["last_step"], label=verdict["label"], attempt=attempt, next_action=recovery[0])
                for action in recovery:
                    if state["steps"] >= max_steps:
                        return _end(Termination.STEP_LIMIT, state["claimed"])
                    step_control(action)
            except AgentProtocolError as exc:
                return _end(Termination.AGENT_ERROR, state["claimed"], reason=str(exc))

    return _end(Termination.COMPLETED, state["claimed"])
