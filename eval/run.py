"""评测入口（丁）。

目标命令见 docs/附录-共享契约.md 第 4 节：
    python -m eval.run --episodes 15 --seed 0
当前为接口桩；最终需实现 15 局循环、指标汇总并调用甲的 judge。
"""

import argparse


def build_parser():
    parser = argparse.ArgumentParser(
        prog="python -m eval.run",
        description="运行 MuJoCo 桌面操作闭环评测（当前为接口桩）",
    )
    parser.add_argument("--episodes", type=int, default=15)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--config", default="configs/scene.json")
    parser.add_argument("--tag", default="")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    raise NotImplementedError(
        "丁：实现 15 局评测循环；"
        f"episodes={args.episodes}, seed={args.seed}, config={args.config}"
    )


if __name__ == "__main__":
    main()
