# Embodied-AI-Project-MuJoCo

具身智能课程大作业：在 MuJoCo 里搭一个带机械臂的桌面抓取放置场景，用视觉语言大模型做规划与状态检查，用逆运动学原语或开源策略做底层控制，形成能发现抓空、抓错、偏移并自主恢复的闭环。

- **仓库初始化**：2026-12-17
- **共享契约**：v1.0（拟冻结；接口冻结与第一次合体：2026-12-18）
- **远端**：<https://github.com/MenciusH/Embodied-AI-Project-MuJoCo>

**甲已完成桌面环境和终态计分，可开始联调。** 查看[甲的交付清单与分工](env/README.md#甲的交付清单与分工) · [13 秒抓放演示](env/media/panda_grasp.mp4) · [实验配置](configs/experiments/README.md)

## 先读

按顺序读这三份，先对齐"为什么这么分"和"接口长什么样"，再写代码：

1. [大作业解读与四人分工方案](docs/大作业解读与四人分工方案.md)：题目、术语、系统图、生命周期、四人分工与时间线。
2. [附录：共享契约](docs/附录-共享契约.md)：判定权责、配置、动作接口、错误码、日志、评测入口、冻结流程与签字表。
3. [CHANGELOG.md](CHANGELOG.md)：本仓库的契约变更记录。

AI 编程代理和编辑器集成先读 [AGENTS.md](AGENTS.md)；它规定仓库级工作约定、文件地图、接口边界和禁止事项。

## 角色与目录

| 成员 | 目录 / 产物 | 本周从哪开始 |
| --- | --- | --- |
| 甲 环境与场景 | `env/`、`configs/` | 场景 MJCF、两台相机、`configs/scene.json`、`env/judge.py` |
| 乙 底层控制 | `control/`（不含 `agent/`） | `control/controller.py`：`reset`、`step`、四个动作原语、三个执行错误码 |
| 丙 大模型闭环 | `control/agent/` | `state_check.py`、`run_episode.py`、提示词与恢复状态机 |
| 丁 评测与分析 | `eval/`、最终日志 | `eval/run.py`、`eval/logwriter.py`、15 局统计、对照实验与报告图表 |

README 由丁继续维护；各人先补自己目录下的接口桩，再实现功能。

```text
.
├── docs/                    # 共享文档；接口以附录为准
├── configs/
│   ├── scene.json           # 契约样例配置（甲维护）
│   └── experiments/         # 对照实验变体（甲维护、丁使用）
├── env/                     # 甲：环境、相机、判定函数
├── control/                 # 乙：动作原语与执行错误码
│   └── agent/               # 丙：提示词、状态检查、恢复状态机
├── eval/                    # 丁：评测入口、日志写入、统计
├── logs/                    # 运行产物；默认不进 Git
├── scripts/                 # 仓库检查脚本
├── Makefile                 # make lint / make verify
├── AGENTS.md                # AI/协作成员的仓库级规则
├── .github/workflows/lint.yml
├── .pre-commit-config.yaml
├── requirements.txt
├── CHANGELOG.md
└── .gitignore
```

## 现在有什么

甲的 LIBERO Panda 桌面环境可独立运行。安装、相机、控制示例、计分和物理扰动请看[环境使用指南](env/README.md)。

- `configs/scene.json` 是基准配置，[实验配置目录](configs/experiments/README.md)列出 7 份变体、预览命令及需要组员配合的方案。
- `env/judge.py` 已实现终态计分，乙的 `controller` 已实现四原语、RGB-D 视觉定位和 `reset/step/get_state`；环境真值测试不得计入正式成绩。
- 丙的 `control/agent/` 已接入 OpenAI 兼容的真实视觉 `VLMProvider`（PR #8），默认走真实模型；`model_id` 整局固定写入 `state_check`，未配置接口时终止 `agent_error`，不会回退规则桩。`RuleProvider` 只在 `AGENT_PROVIDER=rule` 时作冒烟。接口变量见 [control/agent/README.md](control/agent/README.md)。
- `VLMProvider` 已按 OpenCode Go 要求补齐 UA、稳定 `x-opencode-session`、60 秒超时和 2048 token 预算（PR #10）。真实 `deepseek-v4.1-flash` + 真实 MuJoCo 已完成两轮正式 15 局（seed 0–14，代码提交 `d5eace6`，`git_dirty=false`）：基线 **15/15、平均 100 分、5.4 步**；`grasp_offset` **15/15、平均 100 分、10.07 步**，其中 **13/15 局**触发恢复并最终成功（12 次由 VLM 的 `empty_grasp` 复核触发，1 次由乙的 `no_solution` 执行错误触发）。对照比较器确认唯一变量是 `randomization.grasp_offset_m` 0.0→0.02。
- 丁的 `eval/` 已实现评测循环、统一日志写入器、指标与失败统计、单变量对照比较器，接入方式见[评测说明](eval/README.md)；`python3 -m unittest discover -s eval -t .` 跑 32 项单元测试。环境测试 27 项、control 46 项（含 28 项 agent/provider）通过；真实环境依赖见 [env/README.md](env/README.md) 的 Python 3.11 / LIBERO 安装说明。两轮正式 30 局原始日志、比较输出与报告关键帧已整理到[最终日志包](logs/final/README.md)；筛选后的日志由 `git add -f` 单独入库。
- 2026-12-21 生成 6 页课程报告：[PDF](docs/report/embodied-ai-course-report.pdf) · [DOCX](docs/report/embodied-ai-course-report.docx)。报告含系统架构图、恢复状态机、两组 15 局主结果、逐 seed 步数图与两个已恢复的中间失败案例；图表可由 [make_figures.py](docs/report/make_figures.py) 从最终日志重建。
- 2026-12-24 补 2 分 20 秒[仿真录屏](docs/demo/recovery-demo.mp4)：仅 MuJoCo 全局相机的连续画面，无 PPT、旁白、字幕。真实 VLM 的 `grasp_offset` seed 0 新运行中 step 3 `empty_grasp 0.93` → 恢复 → 重抓 → `judge placed 100`（11 步，1 次恢复成功）。说明与录制证据见 [docs/demo/README.md](docs/demo/README.md)，逐条要求核对见[课程要求核对表](docs/课程要求核对表.md)。
- `make lint` 检查 AGENTS.md 的 200 行 / 8000 字符上限；`make verify` 同时做编译、lint 和评测 CLI 冒烟检查。

## 开始工作

```bash
git clone https://github.com/MenciusH/Embodied-AI-Project-MuJoCo.git
cd Embodied-AI-Project-MuJoCo
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python env/setup_libero.py
python -m env.smoke
python -m eval.run --help
make lint
make verify
```

然后按角色建分支，例如：

```bash
git switch -c feature/a-env-scene
git switch -c feature/b-control-primitives
git switch -c feature/c-state-machine
git switch -c feature/d-eval-harness
```

对 main 只通过 Pull Request 合并；跨目录改动先开 Issue 或群内说明，至少一位其他成员 review；契约变更按附录第 5.2 节处理。

## 协作约定

- **接口冻结前**（2026-12-18 前）：优先把签名、字段、桩和样例补齐，允许桩实现；冻结后只做向后兼容的新增。
- **契约变更必须同步**：改 `docs/附录-共享契约.md` 和 `CHANGELOG.md`，说明影响的生产者、消费者与迁移方式；破坏性变更升版本并四人确认。
- **决策落到文档**：会上的决定写进文档或 CHANGELOG，聊天记录不算文档；周一、周四各一次短会，其余异步。
- **不要越权读真值**：甲判定函数只供丁计分；丙只看最新画面与执行结果；乙运行期不读目标物体真值位姿；`debug_truth` 只给单元测试并必须记日志。
- **不要提交**：课程 PDF、API 密钥、`.env`、模型权重、TB 级数据，以及未经筛选的运行日志/截图。
- **日志路径**：日常 `logs/` 默认被忽略；最终由丁在提交前整理 **15 局原始日志**与报告用关键帧，再单独入库，见 `logs/README.md`。
- **AGENTS.md 限额**：不超过 200 行、8000 字符；改动后跑 `make lint`，或 `pre-commit install` 让本地提交自动检查。

## 关键节点

| 日期 | 节点 |
| --- | --- |
| 2026-12-18 | 接口冻结（v1.0）+ 第一次合体；之后只允许向后兼容的增补 |
| 2026-12-20 | 打通主干：指令 → 拆解 → 动作 |
| 2026-12-28 | 初步成果：完整链路 + 一次自动恢复 |
| 2027-01-03 | 功能冻结；正式对照实验开跑 |
| 2027-01-10 | 数据冻结：15 局成绩、对照数据、失败案例入库 |
| 2027-01-17 | 提交：报告、录屏、代码与 15 局日志 |

完整时间线与任务拆分见主文档第七节；若实际进度与节点冲突，先改文档和 CHANGELOG，不要只在聊天里改口径。

## 参考材料

课程作业 PDF 与课程讲义保留在本地工作区，不纳入本仓库（见 `.gitignore`）；需要共享时由组长单独提供。题目要求与评分口径以课程 PDF 为准。
