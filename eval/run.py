"""评测入口（丁）。

目标命令见 docs/附录-共享契约.md 第 4 节：
    python -m eval.run --episodes 15 --seed 0

实现已包含运行目录、日志、judge 调用、汇总和失败统计。真实运行要求乙的
Controller 已实现 reset(seed, frame_dir=None)、step、get_state，丙的
run_episode 已实现；缺任一项会给出明确错误，不会产出假成绩。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .config import ConfigError
from .harness import EvaluationError, run_evaluation


def build_parser():
    parser = argparse.ArgumentParser(
        prog="python -m eval.run",
        description="运行 MuJoCo 桌面操作闭环评测",
    )
    parser.add_argument("--episodes", type=int, default=15)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--config", default="configs/scene.json")
    parser.add_argument("--tag", default="")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.episodes < 1:
        parser.error("--episodes 必须是正整数")
    if args.seed < 0:
        parser.error("--seed 必须是非负整数")
    try:
        run_dir = run_evaluation(
            args.config,
            episodes=args.episodes,
            seed=args.seed,
            tag=args.tag,
        )
    except ConfigError as exc:
        raise SystemExit(f"配置校验失败: {exc}") from exc
    except EvaluationError as exc:
        raise SystemExit(f"评测前置条件未满足: {exc}") from exc

    summary = json.loads((Path(run_dir) / "summary.json").read_text(encoding="utf-8"))
    print(f"评测完成: {run_dir}")
    print(
        "成功率: {:.4f} ({}/{})".format(
            summary["success_rate"],
            summary["successes"],
            summary["episodes"],
        )
    )
    print(f"平均阶段得分: {summary['average_stage_score']:.2f}")
    print(f"平均步数: {summary['average_steps']:.2f}")


if __name__ == "__main__":
    main()
