# 课程报告与图表

本目录是 4–6 页课程报告及其可复现图表：

- `embodied-ai-course-report.pdf`：提交用版本，共 6 页；
- `embodied-ai-course-report.docx`：可编辑源；
- `figures/fig1_architecture.png`：系统架构与模块边界；
- `figures/fig2_recovery_state_machine.png`：闭环恢复状态机；
- `figures/fig3_steps_by_seed.png`：两组逐 seed 控制步数；
- `figures/fig4_case_screenshots.png`：两个中间失败案例的原始画面；
- `make_figures.py`：由 `logs/final/` 的正式日志重建四张图。

配套的 2 分 20 秒纯仿真录屏与作业要求核对表分别见
[`docs/demo/`](../demo/README.md) 和 [`课程要求核对表.md`](../课程要求核对表.md)。

报告使用 2026-12-20 的真实 VLM + MuJoCo 两轮正式结果（见
[`logs/final/README.md`](../../logs/final/README.md)）：基线 15/15、平均 100 分、
5.40 步；`grasp_offset_m=0.02` 组 15/15、平均 100 分、10.07 步，13/15 局触发
并完成恢复。报告的分析边界也写明：正式 15 局没有终局失败，第 3.2 节的两个案例
都是已恢复的中间失败；当前任务拆解仍是固定三段模板，VLM 实际负责状态复核。

## 重建图表

在项目根目录、已安装项目依赖（matplotlib、Pillow 在 `requirements.txt` 中）的
Python 环境中运行：

```bash
python docs/report/make_figures.py
```

脚本只读取 `logs/final/` 中冻结的 JSONL、CSV 和 PNG，或 `logs/final/keyframes/`
中的原图，输出覆盖本目录的 `figures/`。

## 数字口径

- 主表来自两个 `summary.json` 和
  `logs/final/comparisons/baseline-vs-grasp_offset-v2/comparison.json`；
- 两组同 seed 的初始画面对照证据在
  `logs/final/derived/initial_frames_sha256.csv`；
- 两个中间失败案例引用的 JSONL 行号与关键字段在
  `logs/final/derived/case_evidence.csv`；
- 报告引用的 15/15、13/15、平均步数 +4.67 和 95% Clopper–Pearson 下界
  0.782 均可由上述文件复核。
