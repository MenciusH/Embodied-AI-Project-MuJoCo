"""共享日志写入器（丁维护）。

字段与事件见 docs/附录-共享契约.md 第 3 节。
甲、乙、丙通过本模块追加事件，不要各自手工拼 JSON 行。

丁在一局开始时用 ``episode_context(...)`` 设置 run_id / episode / seed。
该上下文通过 contextvars 传给当前调用栈里的控制、状态机和日志调用，
因此甲、乙、丙只需传入 ``event``、``step``、``actor`` 和事件自己的字段。
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
from typing import Any, Dict, Iterator, List, Mapping, Optional

SCHEMA_VERSION = "1.0"

ACTORS = frozenset({"env", "control", "agent", "judge", "eval"})
TERMINATIONS = frozenset({"completed", "retry_limit", "step_limit", "agent_error"})
STATE_LABELS = frozenset({"success", "empty_grasp", "wrong_object", "offset"})
CONTROL_STATUSES = frozenset({"ok", "error"})
ERROR_CODES = frozenset({"ok", "no_solution", "timeout"})


@dataclass(frozen=True)
class EpisodeContext:
    """当前正在写入的一局。"""

    run_dir: Path
    run_id: str
    episode: int
    seed: int


_current_context: Optional[ContextVar] = None


def _context_var() -> ContextVar:
    """延迟创建，避免模块 import 时做任何 I/O 或状态初始化。"""

    global _current_context
    if _current_context is None:
        _current_context = ContextVar("eval_log_episode_context", default=None)
    return _current_context


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _require(mapping: Mapping[str, Any], key: str, event: str) -> Any:
    if key not in mapping:
        raise ValueError(f"event={event!r} 缺少字段 {key!r}")
    return mapping[key]


def _normalise_frames(run_dir: Path, frames: Any) -> Dict[str, str]:
    """把帧路径统一为相对 run 目录的 POSIX 路径。

    乙/丙可以传绝对路径或 run 相对路径；日志里统一保存相对路径，便于整轮
    日志搬家。绝对路径跑到 run 目录之外会被拒绝，避免日志指向不可移交的文件。
    """

    if not isinstance(frames, Mapping):
        raise ValueError("frames 必须是对象")
    result: Dict[str, str] = {}
    for camera, raw in frames.items():
        if not isinstance(camera, str) or not camera:
            raise ValueError("frames 的相机名必须是非空字符串")
        if raw is None:
            raise ValueError(f"frames.{camera} 不能为空")
        path = Path(raw)
        candidate = path if path.is_absolute() else run_dir / path
        candidate = candidate.resolve()
        try:
            candidate.relative_to(run_dir.resolve())
        except ValueError as exc:
            raise ValueError(
                f"frames.{camera} 必须在 run 目录内: {raw!r}"
            ) from exc
        result[camera] = candidate.relative_to(run_dir.resolve()).as_posix()
    return result


def _validate_common(
    payload: Dict[str, Any], run_dir: Path, event: str, actor: str
) -> None:
    if actor not in ACTORS:
        raise ValueError(f"actor 必须是 {sorted(ACTORS)} 之一，得到 {actor!r}")
    if not isinstance(payload.get("step"), int) or payload["step"] < 0:
        raise ValueError("step 必须是 >= 0 的整数")
    if not _is_int(payload.get("episode")) or payload["episode"] < 0:
        raise ValueError("episode 必须是 >= 0 的整数")
    if not _is_int(payload.get("seed")) or payload["seed"] < 0:
        raise ValueError("seed 必须是 >= 0 的整数")
    if not isinstance(payload.get("run_id"), str) or not payload["run_id"]:
        raise ValueError("run_id 必须是非空字符串")
    if not isinstance(event, str) or not event:
        raise ValueError("event 必须是非空字符串")

    if "frames" in payload:
        payload["frames"] = _normalise_frames(run_dir, payload["frames"])


def _validate_event_specific(event: str, payload: Mapping[str, Any]) -> None:
    """校验契约中已列举事件的必要字段和取值。"""

    required = {
        "episode_start": ("task", "config_sha256"),
        "subgoal": ("subgoal_id", "instruction", "attempt"),
        "action": ("action",),
        "control_result": (
            "status",
            "error_code",
            "elapsed_ms",
            "frames",
            "step_index",
        ),
        "state_check": (
            "label",
            "confidence",
            "reason",
            "frames",
            "model_id",
            "prompt_version",
        ),
        "recovery": ("label", "attempt", "next_action"),
        "judge": ("verdict", "stage", "stage_score", "judge_version"),
        "episode_end": (
            "success",
            "stage_score",
            "steps",
            "termination",
            "agent_claimed_success",
        ),
    }.get(event)
    if required:
        for key in required:
            _require(payload, key, event)

    if event == "control_result":
        status = payload["status"]
        code = payload["error_code"]
        if status not in CONTROL_STATUSES or code not in ERROR_CODES:
            raise ValueError("control_result 的 status/error_code 不在枚举内")
        if (status == "ok") != (code == "ok"):
            raise ValueError("control_result 必须 status=ok 当且仅当 error_code=ok")
        if not _is_number(payload["elapsed_ms"]) or payload["elapsed_ms"] < 0:
            raise ValueError("control_result.elapsed_ms 必须是 >= 0 的数")
        if not _is_int(payload["step_index"]) or payload["step_index"] < 0:
            raise ValueError("control_result.step_index 必须是 >= 0 的整数")

    elif event == "state_check":
        if payload["label"] not in STATE_LABELS:
            raise ValueError(f"state_check.label 不在枚举内: {payload['label']!r}")
        if not _is_number(payload["confidence"]):
            raise ValueError("state_check.confidence 必须是数")
        if not isinstance(payload["reason"], str):
            raise ValueError("state_check.reason 必须是字符串")

    elif event == "episode_end":
        if payload["termination"] not in TERMINATIONS:
            raise ValueError(
                f"episode_end.termination 不在枚举内: {payload['termination']!r}"
            )
        if not isinstance(payload["success"], bool):
            raise ValueError("episode_end.success 必须是布尔值")
        if payload["stage_score"] not in (0, 50, 100):
            raise ValueError("episode_end.stage_score 必须是 0/50/100")
        if not _is_int(payload["steps"]) or payload["steps"] < 0:
            raise ValueError("episode_end.steps 必须是 >= 0 的整数")
        if not isinstance(payload["agent_claimed_success"], bool):
            raise ValueError("episode_end.agent_claimed_success 必须是布尔值")

    elif event == "judge":
        if payload["verdict"] not in ("success", "fail"):
            raise ValueError("judge.verdict 必须是 success/fail")
        if payload["stage_score"] not in (0, 50, 100):
            raise ValueError("judge.stage_score 必须是 0/50/100")
        if not isinstance(payload["judge_version"], str):
            raise ValueError("judge.judge_version 必须是字符串")


@contextmanager
def episode_context(
    run_dir: Any, run_id: str, episode: int, seed: int
) -> Iterator[EpisodeContext]:
    """设置当前写入上下文；丁的评测循环每局调用一次。"""

    run_path = Path(run_dir)
    if not run_path.is_dir():
        raise FileNotFoundError(f"run 目录不存在: {run_path}")
    if not isinstance(run_id, str) or not run_id:
        raise ValueError("run_id 必须是非空字符串")
    if not _is_int(episode) or episode < 0:
        raise ValueError("episode 必须是 >= 0 的整数")
    if not _is_int(seed) or seed < 0:
        raise ValueError("seed 必须是 >= 0 的整数")
    context = EpisodeContext(run_path.resolve(), run_id, episode, seed)
    token = _context_var().set(context)
    try:
        yield context
    finally:
        _context_var().reset(token)


def episode_path(run_dir: Any, episode: int) -> Path:
    """返回某局 JSONL 的路径。"""

    if not _is_int(episode) or episode < 0:
        raise ValueError("episode 必须是 >= 0 的整数")
    return Path(run_dir) / "episodes" / f"ep{episode:03d}.jsonl"


def current_run_dir() -> Path:
    """返回当前 episode_context 的 run 目录；供乙/丙写入事件时使用。"""

    ctx = _context_var().get()
    if ctx is None:
        raise RuntimeError("当前没有 episode_context，不能解析 run 目录")
    return ctx.run_dir


def log_event(event: str, **fields: Any) -> Dict[str, Any]:
    """在丁设置的当前上下文里追加事件，乙/丙无需自己传 run_dir。

    用法::

        log_event("control_result", step=3, actor="control", ...)

    丁的评测循环会在每局调用 episode_context(...)，因此乙/丙不需要自己拼
    run_id、episode、seed。需要显式 run_dir 的场景仍可使用 append_event。
    """

    return append_event(current_run_dir(), event, **fields)


def append_event(run_dir: Any, event: str, **fields: Any) -> Dict[str, Any]:
    """向当前运行目录的一局 JSONL 追加一条事件。

    调用者必须传入 ``step`` 与 ``actor``。``run_id``、``episode``、``seed``
    从丁设置的上下文补全；单元测试也可以显式传入三者。
    """

    if not isinstance(event, str) or not event:
        raise ValueError("event 必须是非空字符串")
    if "schema_version" in fields or "ts" in fields:
        raise ValueError("schema_version 与 ts 由日志写入器统一生成")
    if "event" in fields:
        raise ValueError("event 是位置参数，不能重复放在 fields 中")

    run_path = Path(run_dir)
    if not run_path.is_dir():
        raise FileNotFoundError(f"run 目录不存在: {run_path}")

    ctx = _context_var().get()
    if ctx is not None:
        if Path(ctx.run_dir).resolve() != run_path.resolve():
            raise ValueError("append_event 的 run_dir 与当前 episode_context 不一致")
        for key, expected in (
            ("run_id", ctx.run_id),
            ("episode", ctx.episode),
            ("seed", ctx.seed),
        ):
            if key in fields and fields.pop(key) != expected:
                raise ValueError(f"{key} 与当前 episode_context 不一致")
        run_id = ctx.run_id
        episode = ctx.episode
        seed = ctx.seed
    else:
        missing = [key for key in ("run_id", "episode", "seed") if key not in fields]
        if missing:
            raise ValueError(
                "没有 episode_context 时必须显式传入 " + "、".join(missing)
            )
        run_id = fields.pop("run_id")
        episode = fields.pop("episode")
        seed = fields.pop("seed")

    step = fields.pop("step", None)
    actor = fields.pop("actor", None)
    if step is None or actor is None:
        raise ValueError("append_event 必须传入 step 与 actor")

    payload: Dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
        "run_id": run_id,
        "episode": episode,
        "seed": seed,
        "step": step,
        "actor": actor,
        "event": event,
    }
    payload.update(fields)
    _validate_common(payload, run_path, event, actor)
    _validate_event_specific(event, payload)

    out_path = episode_path(run_path, episode)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    with out_path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(line + "\n")
        handle.flush()
    return payload


def load_episode_events(run_dir: Any, episode: int) -> List[Dict[str, Any]]:
    """读取并解析一局 JSONL；解析失败时报出文件与行号。"""

    path = episode_path(run_dir, episode)
    events: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{line_number} 不是有效 JSON: {exc}") from exc
            if not isinstance(event, dict):
                raise ValueError(f"{path}:{line_number} 必须是 JSON 对象")
            events.append(event)
    return events
