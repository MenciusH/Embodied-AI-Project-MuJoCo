"""从原始 JSONL 还原单局结果并汇总（丁维护）。

这里的汇总只信任甲的 judge 事件；丙的 state_check 仅用于失败标签分析和
自评一致率，不参与成绩。所有派生结果都可以从 episodes/*.jsonl 重算。
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from .logwriter import (
    SCHEMA_VERSION,
    STATE_LABELS,
    TERMINATIONS,
    load_episode_events,
)

FAILED_STATE_LABELS = ("empty_grasp", "wrong_object", "offset")
FAILURE_LABEL_ORDER = (
    "empty_grasp",
    "wrong_object",
    "offset",
    "agent_error",
    "retry_limit",
    "step_limit",
    "unlabeled",
)


class MetricsError(ValueError):
    """原始日志不能支持可信汇总。"""


@dataclass(frozen=True)
class EpisodeRecord:
    episode: int
    seed: int
    judge: Mapping[str, Any]
    end: Mapping[str, Any]
    steps: int
    recovery_count: int
    model_ids: Tuple[str, ...]
    prompt_versions: Tuple[str, ...]
    judge_versions: Tuple[str, ...]
    failure_label: str

    @property
    def judge_verdict(self) -> str:
        return str(self.judge["verdict"])

    @property
    def success(self) -> bool:
        return self.judge_verdict == "success"

    @property
    def stage(self) -> str:
        return str(self.judge["stage"])

    @property
    def stage_score(self) -> int:
        return int(self.judge["stage_score"])

    @property
    def termination(self) -> str:
        return str(self.end["termination"])

    @property
    def agent_claimed_success(self) -> bool:
        return bool(self.end["agent_claimed_success"])

    @property
    def agent_judge_agree(self) -> bool:
        return self.agent_claimed_success == self.success


def _fail(message: str) -> None:
    raise MetricsError(message)


def _require(mapping: Mapping[str, Any], key: str, where: str) -> Any:
    if key not in mapping:
        _fail(f"{where} 缺少字段 {key!r}")
    return mapping[key]


def _frames_for_event(
    run_dir: Path, frames: Any, where: str
) -> Dict[str, str]:
    if not isinstance(frames, Mapping):
        _fail(f"{where}.frames 必须是对象")
    result: Dict[str, str] = {}
    for camera in ("global", "wrist"):
        if camera not in frames:
            _fail(f"{where}.frames 缺少 {camera}")
        raw = frames[camera]
        if not isinstance(raw, str) or not raw:
            _fail(f"{where}.frames.{camera} 必须是非空路径字符串")
        path = Path(raw)
        if path.is_absolute():
            _fail(f"{where}.frames.{camera} 应使用 run 相对路径")
        candidate = (run_dir / path).resolve()
        try:
            candidate.relative_to(run_dir.resolve())
        except ValueError:
            _fail(f"{where}.frames.{camera} 越出 run 目录: {raw!r}")
        if not candidate.is_file():
            _fail(f"{where}.frames.{camera} 文件不存在: {raw!r}")
        result[camera] = candidate.relative_to(run_dir.resolve()).as_posix()
    return result


def _validate_judge(judge: Mapping[str, Any], where: str) -> None:
    verdict = _require(judge, "verdict", where)
    stage = _require(judge, "stage", where)
    score = _require(judge, "stage_score", where)
    if verdict not in ("success", "fail"):
        _fail(f"{where}.verdict 非法: {verdict!r}")
    if stage not in ("none", "lifted", "placed"):
        _fail(f"{where}.stage 非法: {stage!r}")
    if score not in (0, 50, 100):
        _fail(f"{where}.stage_score 非法: {score!r}")
    expected = {"none": 0, "lifted": 50, "placed": 100}[stage]
    if score != expected:
        _fail(f"{where}.stage_score 与 stage 不一致")
    if (verdict == "success") != (stage == "placed"):
        _fail(f"{where}.verdict 必须当且仅当 stage=placed 时为 success")
    if not isinstance(_require(judge, "judge_version", where), str):
        _fail(f"{where}.judge_version 必须是字符串")


def load_episode_record(
    run_dir: Any,
    episode: int,
    expected_seed: int,
    expected_run_id: str,
    expected_config_sha256: str,
) -> EpisodeRecord:
    """读取一局并做完整性/一致性检查。"""

    run_path = Path(run_dir)
    events = load_episode_events(run_path, episode)
    if not events:
        _fail(f"ep{episode:03d}.jsonl 为空")
    common_fields = (
        "schema_version",
        "ts",
        "run_id",
        "episode",
        "seed",
        "step",
        "actor",
        "event",
    )
    for index, event in enumerate(events):
        where = f"ep{episode:03d}.jsonl 第 {index + 1} 行"
        for key in common_fields:
            _require(event, key, where)
        if event["schema_version"] != SCHEMA_VERSION:
            _fail(f"{where} schema_version 不是 {SCHEMA_VERSION}")
        if event["run_id"] != expected_run_id:
            _fail(f"{where} run_id 与 run.json 不一致")
        if event["episode"] != episode:
            _fail(f"{where} episode 不一致")
        if event["seed"] != expected_seed:
            _fail(f"{where} seed 应为 {expected_seed}")

    if events[0]["event"] != "episode_start":
        _fail(f"ep{episode:03d} 第一条事件必须是 episode_start")
    starts = [event for event in events if event["event"] == "episode_start"]
    if len(starts) != 1:
        _fail(f"ep{episode:03d} 必须恰好有一条 episode_start")
    if _require(starts[0], "config_sha256", "episode_start") != expected_config_sha256:
        _fail(f"ep{episode:03d} episode_start.config_sha256 与 run.json 不一致")
    _require(starts[0], "task", "episode_start")
    initial_frames: Optional[Dict[str, str]] = None
    if "frames" in starts[0]:
        initial_frames = _frames_for_event(
            run_path, starts[0]["frames"], f"ep{episode:03d}.episode_start"
        )

    ends = [(i, event) for i, event in enumerate(events) if event["event"] == "episode_end"]
    if len(ends) != 1:
        _fail(f"ep{episode:03d} 必须恰好有一条 episode_end")
    end_index, end = ends[0]
    if end_index != len(events) - 1:
        _fail(f"ep{episode:03d} episode_end 必须是最后一条事件")

    judges = [(i, event) for i, event in enumerate(events) if event["event"] == "judge"]
    if len(judges) != 1:
        _fail(f"ep{episode:03d} 必须恰好有一条 judge")
    judge_index, judge = judges[0]
    if judge_index >= end_index:
        _fail(f"ep{episode:03d} judge 必须出现在 episode_end 之前")
    _validate_judge(judge, f"ep{episode:03d}.judge")

    if not isinstance(_require(end, "success", "episode_end"), bool):
        _fail(f"ep{episode:03d} episode_end.success 必须是布尔值")
    if end["success"] != (judge["verdict"] == "success"):
        _fail(f"ep{episode:03d} episode_end.success 与 judge.verdict 不一致")
    if end["stage_score"] != judge["stage_score"]:
        _fail(f"ep{episode:03d} episode_end.stage_score 与 judge 不一致")
    if end["termination"] not in TERMINATIONS:
        _fail(f"ep{episode:03d} termination 非法: {end['termination']!r}")
    if not isinstance(end.get("agent_claimed_success"), bool):
        _fail(f"ep{episode:03d} episode_end.agent_claimed_success 必须是布尔值")

    last_control_frames: Optional[Dict[str, str]] = None
    last_control_index: Optional[int] = None
    seen_control_frames = (
        set(initial_frames.values()) if initial_frames is not None else set()
    )
    last_state_check_index: Optional[int] = None
    last_state_check_label: Optional[str] = None
    steps = 0
    recovery_count = 0
    model_ids = set()
    prompt_versions = set()
    judge_versions = {str(judge["judge_version"])}
    last_failed_label: Optional[str] = None
    for index, event in enumerate(events):
        name = event["event"]
        where = f"ep{episode:03d}.jsonl 第 {index + 1} 行({name})"
        if "frames" in event:
            current_frames = _frames_for_event(run_path, event["frames"], where)
            if name == "control_result":
                reused = sorted(
                    set(current_frames.values()) & seen_control_frames
                )
                if reused:
                    _fail(
                        f"{where} 复用了此前步骤（或初始画面）的帧路径: "
                        + "、".join(reused)
                    )
                seen_control_frames.update(current_frames.values())
                last_control_frames = current_frames
                last_control_index = index
            elif name == "state_check":
                if last_control_frames is None:
                    # 允许在首个 action 前做一次基于 reset 初始帧的状态检查；
                    # 它必须正好使用 episode_start 记录的初始双相机帧。
                    if initial_frames is None:
                        _fail(f"{where} 之前没有 control_result，也没有初始帧可供核对")
                    if current_frames != initial_frames:
                        _fail(f"{where} 在首个 control_result 之前没有使用本局 reset 的初始画面")
                elif current_frames != last_control_frames:
                    _fail(f"{where} 没有使用最新的 control_result 画面")
        if name == "control_result":
            steps += 1
            for key in ("status", "error_code", "elapsed_ms", "frames", "step_index"):
                _require(event, key, where)
            if not isinstance(event.get("step_index"), int) or isinstance(
                event.get("step_index"), bool
            ):
                _fail(f"{where} control_result.step_index 必须是整数")
            if event["step_index"] != steps:
                _fail(
                    f"{where} control_result.step_index 必须按 1、2、… 递增，"
                    f"这里应为 {steps}，得到 {event['step_index']!r}"
                )
        elif name == "state_check":
            for key in (
                "label",
                "confidence",
                "reason",
                "frames",
                "model_id",
                "prompt_version",
            ):
                _require(event, key, where)
            label = event.get("label")
            if label not in STATE_LABELS:
                _fail(f"{where} state_check.label 非法: {label!r}")
            if label in FAILED_STATE_LABELS:
                last_failed_label = label
            last_state_check_index = index
            last_state_check_label = label
            model_ids.add(str(event["model_id"]))
            prompt_versions.add(str(event["prompt_version"]))
        elif name == "recovery":
            for key in ("label", "attempt", "next_action"):
                _require(event, key, where)
            recovery_count += 1
        elif name == "judge":
            judge_versions.add(str(event.get("judge_version")))

    if end.get("steps") != steps:
        _fail(f"ep{episode:03d} episode_end.steps={end.get('steps')} 与 control_result 数量 {steps} 不一致")

    if end["termination"] == "completed":
        if last_control_index is None:
            _fail(f"ep{episode:03d} termination=completed 但没有任何 control_result")
        if (
            last_state_check_index is None
            or last_state_check_index < last_control_index
        ):
            _fail(
                f"ep{episode:03d} termination=completed 但最后一个 control_result "
                "之后没有 state_check"
            )
        if last_state_check_label != "success":
            _fail(
                f"ep{episode:03d} termination=completed 的最后一条 state_check "
                f"必须是 success，得到 {last_state_check_label!r}"
            )
        if end["agent_claimed_success"] is not True:
            _fail(
                f"ep{episode:03d} termination=completed 时 "
                "agent_claimed_success 必须为 true"
            )

    if judge["verdict"] == "success":
        failure_label = ""
    elif end["termination"] == "agent_error":
        failure_label = "agent_error"
    elif last_failed_label is not None:
        failure_label = last_failed_label
    elif end["termination"] in ("retry_limit", "step_limit"):
        failure_label = str(end["termination"])
    else:
        failure_label = "unlabeled"

    return EpisodeRecord(
        episode=episode,
        seed=expected_seed,
        judge=judge,
        end=end,
        steps=steps,
        recovery_count=recovery_count,
        model_ids=tuple(sorted(model_ids)),
        prompt_versions=tuple(sorted(prompt_versions)),
        judge_versions=tuple(sorted(judge_versions)),
        failure_label=failure_label,
    )


def load_episode_records(
    run_dir: Any,
    episodes: int,
    base_seed: int,
    run_id: str,
    config_sha256: str,
) -> List[EpisodeRecord]:
    if episodes < 1:
        _fail("episodes 必须 >= 1")
    run_path = Path(run_dir)
    return [
        load_episode_record(
            run_path,
            episode,
            base_seed + episode,
            run_id,
            config_sha256,
        )
        for episode in range(episodes)
    ]


def _single(values: Iterable[str], label: str) -> Optional[str]:
    unique = sorted({value for value in values if value is not None})
    if len(unique) > 1:
        _fail(f"同一轮评测出现多个 {label}: {unique}")
    return unique[0] if unique else None


def summarize(
    records: Sequence[EpisodeRecord],
    *,
    episodes: int,
    run_id: str,
    base_seed: int,
    config_sha256: str,
    git_commit: Optional[str],
    tag: str,
    generated_at: str,
) -> Dict[str, Any]:
    if len(records) != episodes:
        _fail(f"记录数 {len(records)} 与评测局数 {episodes} 不一致")
    if episodes == 0:
        _fail("不能汇总 0 局")
    total = len(records)
    successes = sum(1 for record in records if record.success)
    failed = [record for record in records if not record.success]
    failure_counts: Dict[str, int] = {}
    for record in failed:
        failure_counts[record.failure_label] = (
            failure_counts.get(record.failure_label, 0) + 1
        )
    termination_counts: Dict[str, int] = {}
    for record in records:
        termination_counts[record.termination] = (
            termination_counts.get(record.termination, 0) + 1
        )
    recoveries = [record for record in records if record.recovery_count > 0]
    model_id = _single(
        (value for record in records for value in record.model_ids), "model_id"
    )
    prompt_version = _single(
        (value for record in records for value in record.prompt_versions),
        "prompt_version",
    )
    judge_version = _single(
        (value for record in records for value in record.judge_versions),
        "judge_version",
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id,
        "episodes": total,
        "seed": base_seed,
        "config_sha256": config_sha256,
        "success_rate": successes / total,
        "average_stage_score": sum(r.stage_score for r in records) / total,
        "average_steps": sum(r.steps for r in records) / total,
        "successes": successes,
        "failed_episodes": len(failed),
        "model_id": model_id,
        "prompt_version": prompt_version,
        "judge_version": judge_version,
        "git_commit": git_commit,
        "tag": tag,
        "agent_judge_agreement_rate": sum(
            1 for record in records if record.agent_judge_agree
        )
        / total,
        "recovery_episodes": len(recoveries),
        "recovery_successes": sum(1 for record in recoveries if record.success),
        "failure_labels": failure_counts,
        "terminations": termination_counts,
        "generated_at": generated_at,
    }


def _bool_csv(value: bool) -> str:
    return "true" if value else "false"


def write_metrics_csv(path: Any, records: Sequence[EpisodeRecord]) -> None:
    fieldnames = [
        "episode",
        "seed",
        "judge_verdict",
        "stage_score",
        "steps",
        "termination",
        "agent_claimed_success",
    ]
    with Path(path).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for record in records:
            writer.writerow(
                {
                    "episode": record.episode,
                    "seed": record.seed,
                    "judge_verdict": record.judge_verdict,
                    "stage_score": record.stage_score,
                    "steps": record.steps,
                    "termination": record.termination,
                    "agent_claimed_success": _bool_csv(
                        record.agent_claimed_success
                    ),
                }
            )


def write_failure_breakdown_csv(
    path: Any, records: Sequence[EpisodeRecord]
) -> None:
    failed = [record for record in records if not record.success]
    counts: Dict[str, int] = {}
    for record in failed:
        counts[record.failure_label] = counts.get(record.failure_label, 0) + 1
    order = list(FAILURE_LABEL_ORDER)
    for label in sorted(counts):
        if label not in order:
            order.append(label)
    with Path(path).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            ["failure_label", "episodes", "share_of_failed_episodes"]
        )
        for label in order:
            if label not in counts:
                continue
            writer.writerow(
                [
                    label,
                    counts[label],
                    f"{counts[label] / len(failed):.6f}" if failed else "0.000000",
                ]
            )
