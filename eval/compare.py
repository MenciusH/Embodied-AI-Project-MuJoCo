"""Controlled-experiment comparison for completed D runs.

The course requires 1-2 controlled experiments. This module checks that two
completed runs differ in exactly one experiment variable, then produces a
machine-readable comparison plus a Markdown table suitable for the report.
It deliberately trusts raw episode logs for validation; summary.json must
agree with the raw records.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .config import sha256_bytes
from .metrics import (
    EpisodeRecord,
    load_episode_records,
    summarize,
)


class ComparisonError(ValueError):
    """Two runs cannot be compared as a controlled experiment."""


_MISSING = object()


@dataclass(frozen=True)
class ConfigDifference:
    path: str
    baseline: Any
    variant: Any


@dataclass(frozen=True)
class LoadedRun:
    path: Path
    run_doc: Mapping[str, Any]
    config: Mapping[str, Any]
    summary: Mapping[str, Any]
    records: Tuple[EpisodeRecord, ...]


def _fail(message: str) -> None:
    raise ComparisonError(message)


def _read_json(path: Path) -> Dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        _fail(f"无法读取 {path}: {exc}")
    except json.JSONDecodeError as exc:
        _fail(f"{path} 不是有效 JSON: {exc}")
    if not isinstance(value, dict):
        _fail(f"{path} 必须是 JSON 对象")
    return value


def _jsonable(value: Any) -> Any:
    if value is _MISSING:
        return None
    return value


def _diff_values(
    baseline: Any,
    variant: Any,
    path: str,
    result: List[ConfigDifference],
) -> None:
    if isinstance(baseline, Mapping) and isinstance(variant, Mapping):
        keys = set(baseline) | set(variant)
        for key in sorted(keys):
            child = f"{path}.{key}"
            if key not in baseline:
                result.append(ConfigDifference(child, _MISSING, variant[key]))
            elif key not in variant:
                result.append(ConfigDifference(child, baseline[key], _MISSING))
            else:
                _diff_values(baseline[key], variant[key], child, result)
        return
    if isinstance(baseline, list) and isinstance(variant, list):
        # A list-valued field is one experimental variable. This keeps
        # objects / global_mask_rows / friction / mass_scale atomic.
        if baseline != variant:
            result.append(ConfigDifference(path, baseline, variant))
        return
    if type(baseline) is not type(variant) or baseline != variant:
        result.append(ConfigDifference(path, baseline, variant))


def diff_configs(
    baseline: Mapping[str, Any], variant: Mapping[str, Any]
) -> List[ConfigDifference]:
    """按字段比较两份配置；list 视为单个变量。忽略 seed。"""

    left = {key: value for key, value in baseline.items() if key != "seed"}
    right = {key: value for key, value in variant.items() if key != "seed"}
    result: List[ConfigDifference] = []
    _diff_values(left, right, "$", result)
    return result


def _summary_matches(
    stored: Mapping[str, Any], expected: Mapping[str, Any]
) -> None:
    exact = (
        "episodes",
        "seed",
        "config_sha256",
        "model_id",
        "prompt_version",
        "judge_version",
        "git_commit",
    )
    for key in exact:
        if stored.get(key) != expected.get(key):
            _fail(
                f"summary.json 的 {key} 与原始日志重算结果不一致: "
                f"{stored.get(key)!r} != {expected.get(key)!r}"
            )
    for key in ("success_rate", "average_stage_score", "average_steps"):
        left = stored.get(key)
        right = expected.get(key)
        if not isinstance(left, (int, float)) or not math.isclose(
            float(left), float(right), rel_tol=0.0, abs_tol=1e-12
        ):
            _fail(f"summary.json 的 {key} 与原始日志重算结果不一致")
    for key in (
        "successes",
        "failed_episodes",
        "agent_judge_agreement_rate",
        "recovery_episodes",
        "recovery_successes",
        "failure_labels",
        "terminations",
    ):
        if key in stored and stored.get(key) != expected.get(key):
            _fail(f"summary.json 的 {key} 与原始日志重算结果不一致")


def load_run(run_dir: Any) -> LoadedRun:
    """读取并校验一轮已完成的 run。"""

    path = Path(run_dir)
    run_doc = _read_json(path / "run.json")
    if run_doc.get("status") != "completed":
        _fail(f"{path} 的 run.json.status 不是 completed")
    for key in (
        "run_id",
        "episodes",
        "seed",
        "config_sha256",
        "git_commit",
        "tag",
    ):
        if key not in run_doc:
            _fail(f"{path}/run.json 缺少字段 {key}")
    episodes = run_doc["episodes"]
    seed = run_doc["seed"]
    if not isinstance(episodes, int) or episodes < 1:
        _fail(f"{path}/run.json episodes 非法")
    if not isinstance(seed, int) or seed < 0:
        _fail(f"{path}/run.json seed 非法")
    if run_doc.get("episodes_completed") not in (None, episodes):
        _fail(f"{path}/run.json episodes_completed 不等于 episodes")

    config_bytes = path / "config.json"
    if not config_bytes.is_file():
        _fail(f"{path} 缺少 config.json")
    config_data = config_bytes.read_bytes()
    actual_sha = sha256_bytes(config_data)
    if actual_sha != run_doc["config_sha256"]:
        _fail(f"{path} 的 config.json 哈希与 run.json 不一致")
    try:
        config = json.loads(config_data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        _fail(f"{path}/config.json 无法解析: {exc}")
    if not isinstance(config, dict):
        _fail(f"{path}/config.json 必须是 JSON 对象")
    if config.get("seed") != seed:
        _fail(f"{path}/config.json 的 seed 与 run.json 不一致")

    summary = _read_json(path / "summary.json")
    records = tuple(
        load_episode_records(
            path,
            episodes,
            seed,
            run_doc["run_id"],
            run_doc["config_sha256"],
        )
    )
    expected = summarize(
        records,
        episodes=episodes,
        run_id=run_doc["run_id"],
        base_seed=seed,
        config_sha256=run_doc["config_sha256"],
        git_commit=run_doc["git_commit"],
        tag=str(run_doc.get("tag", "")),
        generated_at=str(summary.get("generated_at", "")),
    )
    _summary_matches(summary, expected)
    return LoadedRun(path, run_doc, config, summary, records)


def _metric_view(summary: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        key: summary[key]
        for key in ("success_rate", "average_stage_score", "average_steps")
    }


def _failure_counts(records: Sequence[EpisodeRecord]) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for record in records:
        if not record.success:
            counts[record.failure_label] = counts.get(record.failure_label, 0) + 1
    return counts


def _episode_view(record: EpisodeRecord) -> Dict[str, Any]:
    return {
        "judge_verdict": record.judge_verdict,
        "stage": record.stage,
        "stage_score": record.stage_score,
        "steps": record.steps,
        "termination": record.termination,
        "agent_claimed_success": record.agent_claimed_success,
    }


def compare_runs(baseline_dir: Any, variant_dir: Any) -> Dict[str, Any]:
    """校验并比较两份 completed run。"""

    baseline = load_run(baseline_dir)
    variant = load_run(variant_dir)
    left = baseline.run_doc
    right = variant.run_doc

    if left["seed"] != right["seed"]:
        _fail("两次 run 的基准 seed 不同，不能做配对对照")
    if left["episodes"] != right["episodes"]:
        _fail("两次 run 的局数不同，不能做配对对照")
    if len(baseline.records) != len(variant.records):
        _fail("两次 run 的原始记录数不同")

    if left.get("git_commit") != right.get("git_commit"):
        _fail("两次 run 的 git_commit 不同，不是同一份代码")
    if left.get("model_id") != right.get("model_id"):
        _fail("两次 run 的 model_id 不同")
    if left.get("judge_version") != right.get("judge_version"):
        _fail("两次 run 的 judge_version 不同")
    if (
        baseline.summary.get("model_id") != left.get("model_id")
        or variant.summary.get("model_id") != right.get("model_id")
    ):
        _fail("summary.json 中的 model_id 与 run.json 不一致")
    if (
        baseline.summary.get("judge_version") != left.get("judge_version")
        or variant.summary.get("judge_version") != right.get("judge_version")
    ):
        _fail("summary.json 中的 judge_version 与 run.json 不一致")

    prompt_left = baseline.summary.get("prompt_version")
    prompt_right = variant.summary.get("prompt_version")
    if prompt_left is None or prompt_right is None:
        _fail("两次 run 都必须有 prompt_version，才能判断对照变量")

    diffs = diff_configs(baseline.config, variant.config)
    if len(diffs) > 1:
        paths = "、".join(diff.path for diff in diffs)
        _fail(f"配置同时改了多个字段，不能归因: {paths}")
    prompt_changed = prompt_left != prompt_right
    if diffs and prompt_changed:
        _fail("配置字段和 prompt_version 同时改变，不能归因")
    if not diffs and not prompt_changed:
        _fail("两次 run 没有任何实验变量差异")
    if not diffs and (
        left["config_sha256"] != right["config_sha256"]
    ):
        _fail("配置没有语义差异但 config_sha256 不同，无法确认是同一配置")

    warnings: List[str] = []
    if left.get("git_dirty") or right.get("git_dirty"):
        warnings.append("至少一轮工作区是 dirty 的，代码一致性需要人工确认")
    if left.get("git_commit") is None:
        warnings.append("两次 run 都没有记录 git_commit")
    if left["episodes"] != 15:
        warnings.append(
            f"本轮为 {left['episodes']} 局调试数据，最终成绩必须来自 15 局"
        )
    warnings.append(
        "本工具核对配置/seed/代码/模型/prompt 与原始日志；"
        "初始画面一致性仍应由 env 的变体检查或人工复核"
    )

    paired: Dict[str, int] = {
        "both_success": 0,
        "baseline_only": 0,
        "variant_only": 0,
        "both_fail": 0,
    }
    right_by_episode = {record.episode: record for record in variant.records}
    episodes_out: List[Dict[str, Any]] = []
    for base_record in baseline.records:
        if base_record.episode not in right_by_episode:
            _fail(f"变体缺少 episode {base_record.episode}")
        other = right_by_episode[base_record.episode]
        if base_record.seed != other.seed:
            _fail(f"episode {base_record.episode} 的 seed 不一致")
        paired[
            "both_success"
            if base_record.success and other.success
            else "baseline_only"
            if base_record.success
            else "variant_only"
            if other.success
            else "both_fail"
        ] += 1
        episodes_out.append(
            {
                "episode": base_record.episode,
                "seed": base_record.seed,
                "baseline": _episode_view(base_record),
                "variant": _episode_view(other),
            }
        )
    if all(
        row["baseline"] == row["variant"] for row in episodes_out
    ):
        warnings.append(
            "两轮逐局 judge/步数/终止完全相同，请确认实验变量确实生效"
            "（例如 grasp_offset 是否已由乙实现）"
        )

    if diffs:
        diff = diffs[0]
        variable: Dict[str, Any] = {
            "type": "config",
            "path": diff.path,
            "baseline": _jsonable(diff.baseline),
            "variant": _jsonable(diff.variant),
            "baseline_missing": diff.baseline is _MISSING,
            "variant_missing": diff.variant is _MISSING,
        }
    else:
        variable = {
            "type": "prompt_version",
            "baseline": prompt_left,
            "variant": prompt_right,
        }

    base_metrics = _metric_view(baseline.summary)
    variant_metrics = _metric_view(variant.summary)
    delta = {
        key: variant_metrics[key] - base_metrics[key] for key in base_metrics
    }
    return {
        "schema_version": "1.0",
        "baseline": {
            "path": str(baseline.path),
            "run_id": left["run_id"],
            "tag": left.get("tag"),
            "seed": left["seed"],
            "episodes": left["episodes"],
            "config_sha256": left["config_sha256"],
            "git_commit": left.get("git_commit"),
            "git_dirty": left.get("git_dirty"),
            "model_id": left.get("model_id"),
            "prompt_version": prompt_left,
            "judge_version": left.get("judge_version"),
        },
        "variant": {
            "path": str(variant.path),
            "run_id": right["run_id"],
            "tag": right.get("tag"),
            "seed": right["seed"],
            "episodes": right["episodes"],
            "config_sha256": right["config_sha256"],
            "git_commit": right.get("git_commit"),
            "git_dirty": right.get("git_dirty"),
            "model_id": right.get("model_id"),
            "prompt_version": prompt_right,
            "judge_version": right.get("judge_version"),
        },
        "experiment_variable": variable,
        "checks": {
            "same_seed": True,
            "same_episodes": True,
            "same_git_commit": left.get("git_commit") is not None
            and left.get("git_commit") == right.get("git_commit"),
            "same_model_id": True,
            "same_judge_version": True,
            "config_differences": len(diffs),
            "prompt_changed": prompt_changed,
            "episodes": left["episodes"],
            "seed": left["seed"],
        },
        "warnings": warnings,
        "metrics": {
            "baseline": base_metrics,
            "variant": variant_metrics,
            "delta": delta,
        },
        "paired": paired,
        "failure_labels": {
            "baseline": _failure_counts(baseline.records),
            "variant": _failure_counts(variant.records),
        },
        "episodes": episodes_out,
    }


def _format_value(value: Any) -> str:
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False)
    if value is None:
        return "—"
    return str(value)


def write_comparison(comparison: Mapping[str, Any], out_dir: Any) -> None:
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    (target / "comparison.json").write_text(
        json.dumps(dict(comparison), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    episodes = list(comparison["episodes"])
    columns = [
        "episode",
        "seed",
        "baseline_judge_verdict",
        "variant_judge_verdict",
        "baseline_stage_score",
        "variant_stage_score",
        "baseline_steps",
        "variant_steps",
        "baseline_termination",
        "variant_termination",
        "baseline_agent_claimed_success",
        "variant_agent_claimed_success",
    ]
    with (target / "comparison.csv").open(
        "w", encoding="utf-8", newline=""
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for row in episodes:
            left = row["baseline"]
            right = row["variant"]
            writer.writerow(
                {
                    "episode": row["episode"],
                    "seed": row["seed"],
                    "baseline_judge_verdict": left["judge_verdict"],
                    "variant_judge_verdict": right["judge_verdict"],
                    "baseline_stage_score": left["stage_score"],
                    "variant_stage_score": right["stage_score"],
                    "baseline_steps": left["steps"],
                    "variant_steps": right["steps"],
                    "baseline_termination": left["termination"],
                    "variant_termination": right["termination"],
                    "baseline_agent_claimed_success": str(
                        left["agent_claimed_success"]
                    ).lower(),
                    "variant_agent_claimed_success": str(
                        right["agent_claimed_success"]
                    ).lower(),
                }
            )

    variable = comparison["experiment_variable"]
    if variable["type"] == "config":
        variable_text = (
            f"配置字段 `{variable['path']}`："
            f"{_format_value(variable['baseline'])} → "
            f"{_format_value(variable['variant'])}"
        )
    else:
        variable_text = (
            f"prompt_version：{variable['baseline']} → {variable['variant']}"
        )
    lines = [
        "# 对照实验比较",
        "",
        f"- 基线：`{comparison['baseline']['run_id']}`",
        f"- 变体：`{comparison['variant']['run_id']}`",
        f"- 实验变量：{variable_text}",
        f"- 局数 / 基准 seed："
        f"{comparison['checks']['episodes']} / {comparison['checks']['seed']}",
        "",
        "## 主指标",
        "",
        "| 指标 | 基线 | 变体 | 差值 |",
        "| --- | ---: | ---: | ---: |",
    ]
    for key in ("success_rate", "average_stage_score", "average_steps"):
        lines.append(
            f"| {key} | {comparison['metrics']['baseline'][key]} | "
            f"{comparison['metrics']['variant'][key]} | "
            f"{comparison['metrics']['delta'][key]} |"
        )
    lines += [
        "",
        "## 配对结果",
        "",
        "| 结果 | 局数 |",
        "| --- | ---: |",
    ]
    for key, value in comparison["paired"].items():
        lines.append(f"| {key} | {value} |")
    lines += [
        "",
        "## 失败标签",
        "",
        "| 标签 | 基线 | 变体 |",
        "| --- | ---: | ---: |",
    ]
    labels = sorted(
        set(comparison["failure_labels"]["baseline"])
        | set(comparison["failure_labels"]["variant"])
    )
    for label in labels:
        lines.append(
            f"| {label} | "
            f"{comparison['failure_labels']['baseline'].get(label, 0)} | "
            f"{comparison['failure_labels']['variant'].get(label, 0)} |"
        )
    lines += [
        "",
        "## 逐局",
        "",
        "| episode | seed | 基线 | 变体 | 基线分 | 变体分 | 基线步数 | 变体步数 |",
        "| ---: | ---: | --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for row in episodes:
        left = row["baseline"]
        right = row["variant"]
        lines.append(
            f"| {row['episode']} | {row['seed']} | "
            f"{left['judge_verdict']} | {right['judge_verdict']} | "
            f"{left['stage_score']} | {right['stage_score']} | "
            f"{left['steps']} | {right['steps']} |"
        )
    if comparison.get("warnings"):
        lines += ["", "## 警告", ""]
        lines += [f"- {warning}" for warning in comparison["warnings"]]
    (target / "comparison.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m eval.compare",
        description="校验并比较两个已完成的评测 run",
    )
    parser.add_argument("baseline", help="基线 run 目录")
    parser.add_argument("variant", help="变体 run 目录")
    parser.add_argument("--out", help="比较结果输出目录")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> None:
    args = build_parser().parse_args(argv)
    comparison = compare_runs(args.baseline, args.variant)
    out = Path(args.out) if args.out else Path("logs/comparisons") / (
        f"{Path(args.baseline).name}__vs__{Path(args.variant).name}"
    )
    write_comparison(comparison, out)
    print(f"对照比较已写入: {out}")
    print(
        "实验变量: "
        + json.dumps(
            comparison["experiment_variable"], ensure_ascii=False
        )
    )


if __name__ == "__main__":
    main()
