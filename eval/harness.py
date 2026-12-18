"""15 局评测编排（丁维护）。

一次 run 的顺序严格按共享契约第 4.2 节：

    controller.reset(seed_i, frame_dir=...)
    run_episode(task, limits, initial_frames, control)
    judge(controller.get_state(), config)
    append judge / episode_end

乙尚未接入 ``Controller`` 时，调用方可通过 ``controller_factory``、
``run_episode_fn``、``judge_fn`` 传入符合契约的伪实现做骨架验证。
真实命令见 ``python -m eval.run --help``。
"""

from __future__ import annotations

import inspect
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional, Tuple

from .config import (
    effective_config,
    load_config,
    sha256_bytes,
    snapshot_bytes,
)
from .logwriter import (
    SCHEMA_VERSION,
    TERMINATIONS,
    append_event,
    episode_context,
    load_episode_events,
)
from .metrics import (
    summarize,
    load_episode_records,
    write_failure_breakdown_csv,
    write_metrics_csv,
)


class EvaluationError(RuntimeError):
    """评测链路尚未满足共享契约。"""


def _iso(now: datetime) -> str:
    return now.astimezone().isoformat(timespec="seconds")


def _default_clock() -> datetime:
    return datetime.now().astimezone()


def _git_info() -> Tuple[Optional[str], Optional[bool]]:
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "--short=12", "HEAD"],
            cwd=str(Path.cwd()),
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        status = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=str(Path.cwd()),
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None, None
    if commit.returncode != 0:
        return None, None
    dirty = status.returncode == 0 and bool(status.stdout.strip())
    return commit.stdout.strip() or None, dirty


def _sanitize_tag(tag: str) -> str:
    if not isinstance(tag, str):
        raise ValueError("tag 必须是字符串")
    cleaned = re.sub(r"[^\w.-]+", "_", tag.strip(), flags=re.UNICODE).strip("._-")
    return cleaned[:40]


def _new_run_dir(logs_root: Path, now: datetime, tag: str) -> Path:
    logs_root.mkdir(parents=True, exist_ok=True)
    suffix = f"_{tag}" if tag else ""
    base = f"run_{now.strftime('%Y%m%d_%H%M%S')}{suffix}"
    candidate = logs_root / base
    serial = 2
    while candidate.exists():
        candidate = logs_root / f"{base}_{serial}"
        serial += 1
    candidate.mkdir(parents=False, exist_ok=False)
    return candidate


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.write_text(
        json.dumps(dict(payload), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _has_state_accessor(control: Any) -> bool:
    if callable(getattr(control, "get_state", None)):
        return True
    env = getattr(control, "env", None)
    return callable(getattr(env, "get_state", None))


def _get_terminal_state(control: Any) -> Any:
    getter = getattr(control, "get_state", None)
    if callable(getter):
        return getter()
    env = getattr(control, "env", None)
    getter = getattr(env, "get_state", None)
    if callable(getter):
        return getter()
    raise EvaluationError(
        "Controller 没有可用的 get_state()（或 controller.env.get_state()）；"
        "丁无法取得与当前局一致的终态。见 GitHub Issue #2。"
    )


def _supports_frame_dir(reset: Callable[..., Any]) -> bool:
    try:
        signature = inspect.signature(reset)
    except (TypeError, ValueError):
        return True  # 交给实际调用报错，不在这里误判包装函数
    parameters = signature.parameters
    if "frame_dir" in parameters:
        return True
    return any(p.kind == inspect.Parameter.VAR_KEYWORD for p in parameters.values())


def _resolve_initial_frame(
    run_dir: Path, frame_dir: Path, raw: Any, label: str
) -> Path:
    if not isinstance(raw, (str, Path)) or not str(raw):
        raise EvaluationError(f"reset 返回的 {label} 不是路径: {raw!r}")
    path = Path(raw)
    candidates = (
        [path] if path.is_absolute() else [run_dir / path, frame_dir / path]
    )
    for candidate in candidates:
        resolved = candidate.resolve()
        try:
            resolved.relative_to(frame_dir.resolve())
        except ValueError:
            continue
        if resolved.is_file():
            return resolved
    raise EvaluationError(
        f"reset 返回的 {label} 不在本局 frame_dir 内或文件不存在: {raw!r}"
    )


def _validate_reset_result(
    result: Any, run_dir: Path, frame_dir: Path
) -> Mapping[str, Any]:
    if not isinstance(result, Mapping):
        raise EvaluationError("Controller.reset 必须返回对象")
    frames = result.get("frames")
    if not isinstance(frames, Mapping):
        raise EvaluationError("Controller.reset 返回的 frames 必须是对象")
    for camera in ("global", "wrist"):
        if camera not in frames:
            raise EvaluationError(f"Controller.reset 返回的 frames 缺少 {camera}")
        _resolve_initial_frame(run_dir, frame_dir, frames[camera], camera)
    step_index = result.get("step_index")
    if step_index != 0:
        raise EvaluationError(
            f"Controller.reset 返回的 step_index 必须是 0，得到 {step_index!r}"
        )
    return result


def _validate_agent_result(result: Any) -> Tuple[str, bool, Optional[str]]:
    if not isinstance(result, Mapping):
        raise EvaluationError("run_episode 必须返回对象")
    if "termination" not in result or "agent_claimed_success" not in result:
        raise EvaluationError(
            "run_episode 至少返回 termination 与 agent_claimed_success"
        )
    termination = result["termination"]
    claimed = result["agent_claimed_success"]
    if termination not in TERMINATIONS:
        raise EvaluationError(f"run_episode.termination 非法: {termination!r}")
    if not isinstance(claimed, bool):
        raise EvaluationError("run_episode.agent_claimed_success 必须是布尔值")
    error = result.get("agent_error")
    if error is not None and (not isinstance(error, str) or not error.strip()):
        raise EvaluationError("run_episode.agent_error 必须是非空字符串（若提供）")
    return str(termination), claimed, error


def _task_for_agent(config: Mapping[str, Any]) -> Dict[str, Any]:
    """复制 task 并补齐丙 move_to(color) 需要的目标/容器颜色（由物体角色派生）。"""

    task = dict(config["task"])
    colors = {
        obj["id"]: str(obj["color"]).lower() for obj in config["objects"]
    }
    task["target_color"] = colors[task["target_id"]]
    task["place_color"] = colors[task["place_id"]]
    return task


def _validate_judge_result(result: Any) -> Mapping[str, Any]:
    if not isinstance(result, Mapping):
        raise EvaluationError("judge 必须返回对象")
    for key in ("verdict", "stage", "stage_score", "judge_version"):
        if key not in result:
            raise EvaluationError(f"judge 返回值缺少 {key}")
    verdict = result["verdict"]
    stage = result["stage"]
    score = result["stage_score"]
    if verdict not in ("success", "fail"):
        raise EvaluationError(f"judge.verdict 非法: {verdict!r}")
    if stage not in ("none", "lifted", "placed"):
        raise EvaluationError(f"judge.stage 非法: {stage!r}")
    if score not in (0, 50, 100):
        raise EvaluationError(f"judge.stage_score 非法: {score!r}")
    expected = {"none": 0, "lifted": 50, "placed": 100}[stage]
    if score != expected:
        raise EvaluationError("judge.stage_score 与 stage 不一致")
    if (verdict == "success") != (stage == "placed"):
        raise EvaluationError("judge.verdict 必须在 stage=placed 时为 success")
    if not isinstance(result["judge_version"], str):
        raise EvaluationError("judge.judge_version 必须是字符串")
    return result


def _count_control_results(run_dir: Path, episode: int) -> int:
    return sum(
        1
        for event in load_episode_events(run_dir, episode)
        if event.get("event") == "control_result"
    )


def _default_component_factory() -> Callable[[Mapping[str, Any]], Any]:
    from control.controller import Controller

    return lambda config: Controller(config)


def _default_run_episode() -> Callable[..., Any]:
    from control.agent.run_episode import run_episode

    return run_episode


def _default_judge() -> Callable[..., Any]:
    from env.judge import judge

    return judge


def run_evaluation(
    config_path: Any,
    *,
    episodes: int,
    seed: int,
    tag: str = "",
    logs_root: Any = "logs",
    controller_factory: Optional[Callable[[Mapping[str, Any]], Any]] = None,
    run_episode_fn: Optional[Callable[..., Any]] = None,
    judge_fn: Optional[Callable[..., Any]] = None,
    git_commit: Optional[str] = None,
    git_dirty: Optional[bool] = None,
    clock: Optional[Callable[[], datetime]] = None,
) -> Path:
    """执行一轮评测，返回包含原始日志与汇总的 run 目录。"""

    if not isinstance(episodes, int) or isinstance(episodes, bool) or episodes < 1:
        raise ValueError("episodes 必须是 >= 1 的整数")
    if not isinstance(seed, int) or isinstance(seed, bool) or seed < 0:
        raise ValueError("seed 必须是 >= 0 的整数")
    if not isinstance(tag, str):
        raise ValueError("tag 必须是字符串")

    loaded = load_config(config_path)
    config = effective_config(loaded, seed)
    task = _task_for_agent(config)
    run_episode_fn = run_episode_fn or _default_run_episode()
    judge_fn = judge_fn or _default_judge()
    controller_factory = controller_factory or _default_component_factory()
    if not callable(run_episode_fn) or not callable(judge_fn):
        raise EvaluationError("run_episode_fn / judge_fn 必须可调用")
    if not callable(controller_factory):
        raise EvaluationError("controller_factory 必须可调用")

    control = controller_factory(config)
    reset = getattr(control, "reset", None)
    if not callable(reset):
        raise EvaluationError("Controller 没有 reset(seed, frame_dir=None)")
    if not _supports_frame_dir(reset):
        raise EvaluationError(
            "Controller.reset 尚未接受可选参数 frame_dir；"
            "丁无法把本局画面直接写入日志目录。见 GitHub Issue #2。"
        )
    if not _has_state_accessor(control):
        raise EvaluationError(
            "Controller 没有 get_state()，也没有 controller.env.get_state()；"
            "丁无法调用甲的终态 judge。见 GitHub Issue #2。"
        )

    now = clock or _default_clock
    started_at = now()
    # Controller 返回的帧路径会原样拼到它收到的 frame_dir 上；这里统一用
    # 绝对路径传入，避免相对 logs 目录被 Controller 和评测器重复拼接。
    # JSONL 中的帧路径仍由 logwriter 规范化为 run 相对路径。
    logs_root_path = Path(logs_root).resolve()
    safe_tag = _sanitize_tag(tag)
    run_dir = _new_run_dir(logs_root_path, started_at, safe_tag)
    run_id = run_dir.name
    config_data = snapshot_bytes(config)
    try:
        (run_dir / "config.json").write_bytes(config_data)
    except OSError as exc:
        raise EvaluationError(f"无法写入 config.json: {exc}") from exc
    config_sha256 = sha256_bytes(config_data)

    if git_commit is None or git_dirty is None:
        detected_commit, detected_dirty = _git_info()
        git_commit = detected_commit if git_commit is None else git_commit
        git_dirty = detected_dirty if git_dirty is None else git_dirty

    run_doc: Dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id,
        "status": "running",
        "started_at": _iso(started_at),
        "finished_at": None,
        "episodes": episodes,
        "episodes_completed": 0,
        "seed": seed,
        "seed_end": seed + episodes - 1,
        "config_path": str(config_path),
        "config_sha256": config_sha256,
        "tag": safe_tag,
        "git_commit": git_commit,
        "git_dirty": git_dirty,
        "model_id": None,
        "prompt_version": None,
        "judge_version": None,
    }
    _write_json(run_dir / "run.json", run_doc)

    completed = 0
    try:
        for episode in range(episodes):
            episode_seed = seed + episode
            frame_dir = run_dir / "episodes" / f"ep{episode:03d}" / "frames"
            frame_dir.mkdir(parents=True, exist_ok=True)
            with episode_context(run_dir, run_id, episode, episode_seed):
                reset_result = reset(episode_seed, frame_dir=frame_dir)
                _validate_reset_result(reset_result, run_dir, frame_dir)
                append_event(
                    run_dir,
                    "episode_start",
                    step=0,
                    actor="eval",
                    task=task,
                    config_sha256=config_sha256,
                    # 保存 reset 后的初始双相机帧；首步 action 之前若发生
                    # state_check，评测器据此核对它确实用了本局初始画面。
                    frames=reset_result["frames"],
                )
                agent_result = run_episode_fn(
                    task,
                    config["limits"],
                    reset_result["frames"],
                    control,
                )
                termination, claimed, agent_error = _validate_agent_result(
                    agent_result
                )
                state = _get_terminal_state(control)
                judged = _validate_judge_result(judge_fn(state, config))
                steps = _count_control_results(run_dir, episode)
                append_event(
                    run_dir,
                    "judge",
                    step=steps,
                    actor="judge",
                    **dict(judged),
                )
                end_fields: Dict[str, Any] = {
                    "success": judged["verdict"] == "success",
                    "stage_score": judged["stage_score"],
                    "steps": steps,
                    "termination": termination,
                    "agent_claimed_success": claimed,
                }
                if agent_error is not None:
                    end_fields["agent_error"] = agent_error
                append_event(
                    run_dir,
                    "episode_end",
                    step=steps,
                    actor="eval",
                    **end_fields,
                )
            completed += 1
            run_doc["episodes_completed"] = completed
            _write_json(run_dir / "run.json", run_doc)

        records = load_episode_records(
            run_dir,
            episodes,
            seed,
            run_id,
            config_sha256,
        )
        finished_at = now()
        summary = summarize(
            records,
            episodes=episodes,
            run_id=run_id,
            base_seed=seed,
            config_sha256=config_sha256,
            git_commit=git_commit,
            tag=safe_tag,
            generated_at=_iso(finished_at),
        )
        _write_json(run_dir / "summary.json", summary)
        write_metrics_csv(run_dir / "metrics.csv", records)
        write_failure_breakdown_csv(
            run_dir / "failure_breakdown.csv", records
        )
        run_doc.update(
            {
                "status": "completed",
                "finished_at": _iso(finished_at),
                "episodes_completed": episodes,
                "model_id": summary.get("model_id"),
                "prompt_version": summary.get("prompt_version"),
                "judge_version": summary.get("judge_version"),
            }
        )
        _write_json(run_dir / "run.json", run_doc)
    except Exception as exc:
        run_doc.update(
            {
                "status": "aborted",
                "finished_at": _iso(now()),
                "episodes_completed": completed,
                "error": f"{type(exc).__name__}: {exc}",
            }
        )
        _write_json(run_dir / "run.json", run_doc)
        raise

    return run_dir
