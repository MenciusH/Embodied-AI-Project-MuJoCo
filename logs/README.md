# 运行日志

`logs/` 只用于放评测运行产物。每轮评测一个 `run_*` 目录，每局一个 `episodes/epXXXX.jsonl`，并保留 `run.json`、`summary.json`、`metrics.csv` 等汇总文件。

日常运行默认不入库（见根目录 `.gitignore` 的 `logs/*`），避免把大量截图和中间结果带进 Git。

最终提交前由丁选出 **15 局原始日志**与报告用关键帧，放到 `logs/final/` 后用 `git add -f` 单独提交，并在 README 写明结果路径。已定稿的原始日志不得修改；派生分析另存。

2026-12-21 已整理：两轮正式 30 局的原始日志、比较输出与报告关键帧见
[`final/README.md`](final/README.md)。后续如重跑或调整实验，应在新的目录另存，
不得覆盖 `logs/final/` 中已冻结的结果。
