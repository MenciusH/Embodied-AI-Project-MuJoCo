# AGENTS.md

本文件是给在本仓库工作的 AI 编程代理和协作成员的长期约定：项目是什么、文件在哪、命令怎么跑、接口边界在哪、哪些事不能做。任务背景和排期看 docs；字段级接口以 `docs/附录-共享契约.md` 为准。

## 项目

- 具身智能课程大作业：在 MuJoCo 中搭建带机械臂的桌面整理场景，用支持视觉输入的大模型做任务拆解与逐步状态检查，用视觉语言动作模型、扩散策略或逆运动学原语做底层控制，完成能发现抓空、抓错、位置偏移并自动恢复的抓取放置闭环。
- 课程要求：至少 3 个物体、2 台相机（第三人称全局相机 + 腕部相机）、至少 3 步任务；自动评测随机初始位置 15 局，统计成功率、阶段得分、平均步数；至少分析 2 个失败案例。
- 四人分工：甲环境与场景，乙底层控制，丙大模型闭环，丁评测与分析。
- 仓库从契约、文档和接口桩起步；实现未完成处遇到 `NotImplementedError` 时先查负责人和契约，不要自行绕过或重写别人的模块。
- 远端：<https://github.com/MenciusH/Embodied-AI-Project-MuJoCo>。课程原始 PDF 与讲义不入库。

## 先读

1. [README](README.md)：入口、命令、目录与当前状态。
2. [大作业解读与四人分工方案](docs/大作业解读与四人分工方案.md)：题目、术语、系统图、生命周期与分工。
3. [附录：共享契约](docs/附录-共享契约.md)：判定权责、配置、动作、错误码、日志、评测、冻结与变更流程。
4. [CHANGELOG](CHANGELOG.md)：契约与协作规则变更。

接口细节以附录为准，课程要求以课程 PDF 为准。发现文档互相矛盾时先开 Issue，不要静默选择；不要把接口桩当成接口定义。

## 常用命令

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

make lint                    # AGENTS.md 的 200 行 / 8000 字符上限
make verify                  # 编译、AGENTS lint、评测 CLI 冒烟
python -m eval.run --help

# 最终目标（接口桩未实现时会抛出 NotImplementedError）
python -m eval.run --episodes 15 --seed 0

# 有测试之后
python -m pytest -q
```

`pre-commit install` 会自动在本地执行同一套 lint；CI 也会执行。

## 文件地图

| 路径 | 作用 |
| --- | --- |
| `docs/` | 主文档与共享契约附录，接口的最终依据 |
| `configs/scene.json` | 契约样例配置；甲维护 |
| `configs/experiments/` | 对照实验变体；甲维护、丁使用 |
| `env/` | 甲：场景、相机、配置加载、`judge` 计分判定 |
| `control/` | 乙：`Controller.reset/step`、动作原语、执行错误码 |
| `control/agent/` | 丙：提示词、`state_check`、`run_episode`、恢复状态机 |
| `eval/` | 丁：评测入口、日志写入、统计与图表 |
| `logs/` | 运行产物，默认被 `.gitignore` 忽略 |
| `scripts/check_agents_md.py` | AGENTS.md 行数/字符数检查 |
| `Makefile` | `lint`、`verify` 本地入口 |
| `.pre-commit-config.yaml` | 本地提交前 lint |
| `.github/workflows/lint.yml` | CI 中的 AGENTS.md lint |
| `README.md`、`CHANGELOG.md` | 协作入口与变更记录 |
| `requirements.txt`、`.gitignore` | 依赖与忽略规则 |

三层代码目录固定为 `env/`、`control/`、`eval/`；丙的代码在 `control/agent/`，不另起顶层目录。

## 角色与所有权

| 成员 | 所有权 | 说明 |
| --- | --- | --- |
| 甲 | `env/`、`configs/` | 场景、相机、配置、计分判定函数 |
| 乙 | `control/`（不含 `agent/`） | 动作接口、四个原语、`ok/no_solution/timeout` |
| 丙 | `control/agent/` | 拆解、状态检查、恢复、重试计数 |
| 丁 | `eval/`、最终日志 | 15 局评测、统计、对照实验、README |

只改自己负责的模块；跨模块改动先开 Issue 或 PR 说明，并请负责人 review。README 由丁维护。

## 接口边界

- 甲的 `judge(state, config)` 只做**计分判定**，由丁每局结束调用；它不读画面、不调用大模型、不看丙的状态检查标签。
- 丙的 `state_check` 看最新两台相机画面与执行结果，输出 `success/empty_grasp/wrong_object/offset`，只驱动状态机；丙不 import `env.judge`，不读 `env.get_state()`。
- 乙的 `step` 只回执行错误码 `ok/no_solution/timeout`；抓空、抓错、偏移是丙的标签，不是乙的错误码。
- 甲的真值位姿只允许在单元测试里经 `debug_truth` 显式打开并记日志；乙运行期不得读取目标真值位姿。
- 阶段得分按终态取 0/50/100 一档，不叠加；`judge.verdict` 的 `success` 当且仅当终态为 `placed`。
- 重试与步数上限由丙维护；`step_timeout_s` 属于配置。状态检查解析失败记 `agent_error` 并终止。

## 禁止事项

- 不提交 `.env`、API 密钥、令牌、个人数据或任何秘密。
- 不提交课程 PDF/讲义、模型权重、数据集、运行日志与截图；日志由丁在最终提交前单独整理。
- 不修改已冻结的契约字段、枚举或语义；确需变更加走附录第 5.2 节的变更流程。
- 不新增顶层代码目录，不把 `control/agent/` 挪出 `control/`。
- 不让丙调用 `judge`、读取真值或自行定义成绩；不让乙产出任务级失败标签。
- 不伪造、覆盖或“美化”原始日志与评测结果；不静默吞异常。
- 不绕过 `make lint`、pre-commit 或 CI；不强推 main，不直接提交到共享分支。
- 不使用来源不明或未授权的权重、数据集和第三方代码；引入依赖要同步 `requirements.txt`。
- 不做与当前任务无关的大范围重构；不要为了通过检查改写别人负责的模块。
- 不在本文件里堆接口细节、临时日期或里程碑；这些属于 docs 和 CHANGELOG。
- 不给未验证的功能声称完成；先跑 `make verify`，涉及评测时给出具体命令和输出。
- 不把“大模型自评成功”当成通关；成绩只看甲的 `judge`。

## 工作流

1. 先读本文件与 docs，确认改动属于哪个模块、哪条契约。
2. 从 `main` 建分支，例如 `feature/a-env-scene`、`feature/b-control`、`feature/c-agent`、`feature/d-eval`。
3. 做最小、可回滚的修改；接口变更先改契约文档与 `CHANGELOG.md`，再改实现。
4. 本地跑 `make lint`、`make verify`；涉及评测时按契约跑 15 局。
5. 提交 PR，至少一位其他成员 review；契约变更需要四人确认。
6. 决定写进 docs 或 CHANGELOG；聊天记录不算文档。拿不准就开 Issue，不靠猜。

## 完成定义

- `make lint` 与 `make verify` 通过；没有跳过检查。
- 代码、配置、文档和 `CHANGELOG.md` 同步；没有提交禁止项。
- 行为改动有测试或可复现命令；评测结果来自 15 局与甲的 `judge`。
- 不把一个未实现的接口说成已实现；接口桩保留清晰的负责人和契约引用。

## AGENTS.md 自身

- 本文件上限：**不超过 200 行、8000 个字符**（Unicode 码点，含换行）。由 `scripts/check_agents_md.py`、`make lint`、pre-commit 与 CI 强制执行。
- 需要新增内容时，先删非长期、非重要的内容（临时状态、日期、重复说明），再压缩措辞；接口定义和排期应链接 docs，不复制。
- 不要为绕过检查而拆分文件、改换测量口径或删除规则；如需调整规则，先改脚本与本段并说明理由。
