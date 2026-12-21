# 最终评测日志

本目录是 2026-12-21 由丁整理入库的正式评测证据。原始事件与图片只做了复制；
派生分析文件放在 `derived/`，不改写原始 JSONL、CSV、JSON 或 PNG。

## 运行

| 目录 | 角色 | run_id | 起止时间 | 结果 |
| --- | --- | --- | --- | --- |
| `run_20261220_163934_formal-baseline-v2/` | 基线，`configs/scene.json` | `run_20261220_163934_formal-baseline-v2` | 2026-12-20 16:39:34–16:50:05 | 15/15 成功，平均 100 分，平均 5.4 步 |
| `run_20261220_165350_formal-grasp-offset-v2/` | 对照，`configs/experiments/grasp_offset.json` | `run_20261220_165350_formal-grasp-offset-v2` | 2026-12-20 16:53:50–17:01:09 | 15/15 成功，平均 100 分，平均 10.0667 步 |

两组均为 `run.json` 状态 `completed`，`git_commit=d5eace6d0bcd`、`git_dirty=false`，
模型 `deepseek-v4.1-flash`、`prompt_version=p1`、`judge_version=1.0`，seed 0–14。
唯一配置差异是 `randomization.grasp_offset_m`：0.0 → 0.02。

- 基线：`recovery_episodes=1`、`recovery_successes=1`，触发标签为 `empty_grasp`。
- 抓取偏移：`recovery_episodes=13`、`recovery_successes=13`；12 次由 VLM 的
  `empty_grasp` 触发，1 次（seed 5）由乙的 `no_solution` 触发。source 日志中后者
  的 `recovery.label` 为 `offset`，同时 `control_result.error_code=no_solution`，
  两字段可相互核对。
- 两组均无最终失败局；正式「失败案例」是中间失败并成功恢复的案例，见报告。

## 对照与一致性

`comparisons/baseline-vs-grasp_offset-v2/` 是 `eval.compare` 的三份原始输出：
成功率差 0、阶段分差 0、平均步数差 +4.6667，15 局全部 `both_success`。

`derived/initial_frames_sha256.csv` 逐局比较两组复位后的
`step000_global.png` 与 `step000_wrist.png`：30/30 张完全一致，SHA-256 相同。
这补上了比较器提示的人工初始画面复核。`derived/case_evidence.csv` 抽查了报告
所引用的 JSONL 行号与关键字段，完整上下文仍在各 run 的 `episodes/epXXX.jsonl`。

## 读取顺序

1. `summary.json` / `metrics.csv` 看结果；`run.json` 看代码版本、模型和有效性。
2. 逐局原语与判定在 `episodes/epXXX.jsonl`，同局图片在
   `episodes/epXXX/frames/`。
3. 报告用的未改图关键帧在 `keyframes/`，每张图均注明来源。
4. 提交前可用 `shasum -a 256 -c SHA256SUMS` 校验包内文件。

首轮 baseline 因 10 秒超时和 1024 token 预算出现 13 局 `agent_error`，已经判为
无效，不列入本目录，也不计入任何成绩。修复后使用 `d5eace6` 重跑的上表两轮运行
才是正式结果。原运行产物留在整理人本机，未提交。

复现命令（在项目根目录，配好本地 VLM 环境变量后）：

```bash
python -m eval.run --episodes 15 --seed 0 --config configs/scene.json \
  --tag formal-baseline-v2
python -m eval.run --episodes 15 --seed 0 \
  --config configs/experiments/grasp_offset.json --tag formal-grasp-offset-v2
python -m eval.compare \
  logs/final/run_20261220_163934_formal-baseline-v2 \
  logs/final/run_20261220_165350_formal-grasp-offset-v2 \
  --out logs/final/comparisons/baseline-vs-grasp_offset-v2
```

安全提示：不要提交 `.env`、密钥或 `~/.config/embodied-ai/` 下的加载脚本。
