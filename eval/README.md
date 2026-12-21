# 评测与分析（丁）

本目录负责 15 局评测、原始日志、指标汇总、失败分析和最终图表。字段与事件以
[共享契约](../docs/附录-共享契约.md) 为准，不要再各自手写 JSONL。

## 当前状态

- `eval/run.py`、`eval/logwriter.py`、`eval/config.py`、`eval/harness.py`、
  `eval/metrics.py` 已实现并随 PR #3 合入 main；甲的环境、乙的 `Controller` 和
  丙的 `control/agent/` 闭环与真实 `VLMProvider`（PR #8）也已合入；PR #10
  补齐 OpenCode Go 的 UA、会话头、60 秒超时和 2048 token 预算。
- 2026-12-20 已用真实 VLM `deepseek-v4.1-flash` + 真实 MuJoCo 完成正式两轮
  15 局（seed 0–14，同一代码提交 `d5eace6`、`git_dirty=false`）：
  基线 `formal-baseline-v2` 15/15 成功、平均 100 分、5.4 步；
  `grasp_offset` `formal-grasp-offset-v2` 15/15 成功、平均 100 分、10.07 步，
  13/15 局触发恢复并最终成功（12 次由 VLM 的 `empty_grasp` 复核触发，1 次由乙的 `no_solution` 执行错误触发）。比较器输出
  `logs/comparisons/baseline-vs-grasp_offset-v2/`，`grasp_offset_m` 0.0→0.02
  是唯一配置变量，成功率与阶段分差为 0，平均步数差为 +4.67。
- 正式日志已整理到 `logs/final/`（见[最终日志包](../logs/final/README.md)）。首轮 baseline 因 10 秒超时/1024 token
  预算出现 13 局 `agent_error`，判为无效、不纳入成绩；提升到 60 秒/2048 token
  后重跑并得到上述结果。未配置 VLM 时默认路径仍会 `agent_error`，不回退
  `rule-stub`；只有显式 `AGENT_PROVIDER=rule` 的冒烟才写 `model_id=rule-stub`。
- 2026-12-18 的假数据门槛由 `eval/test_eval_pipeline.py` 覆盖：它用伪 Controller、
  伪 agent、伪 judge 跑完 3 局并验证全部产物。

## 真实 15 局命令

```bash
python -m eval.run --episodes 15 --seed 0
```

可选参数：`--config` 指定实验变体，`--tag` 区分轮次。调试可以少于 15 局，但最终
成绩必须来自 15 局。评测器会：

1. 读取并校验配置（在创建 run 目录前失败）；
2. 创建 `logs/run_<时间>_<标签>/`，复制本轮**有效配置**为 `config.json`；
3. 每局 `seed_i = seed + i`，调用乙的 `Controller.reset(seed_i, frame_dir=...)`；
4. 调用丙的 `run_episode(task, limits, initial_frames, control)`；
5. 无论丙怎样终止，都调用甲的 `judge`；
6. 写 `judge`、`episode_end`，再由原始 JSONL 重算并输出汇总。

传给丙的 `task` 是 `config.task` 的副本，并附加由 `target_id` / `place_id` 对应
物体 `color` 派生的 `target_color` / `place_color`；`config.json` 原样保留。
若 `run_episode` 返回 `agent_error` 说明字符串，评测器会写入
`episode_end.agent_error`，状态检查解析失败时保留原因。

## 文件

| 文件 | 作用 |
| --- | --- |
| `config.py` | 启动校验、有效配置和配置哈希 |
| `logwriter.py` | 共享事件追加与运行上下文 |
| `harness.py` | 单局循环、运行目录、异常中止 |
| `metrics.py` | 原始事件到单局记录、summary、CSV 的校验与汇总 |
| `compare.py` | 对照实验合规检查与基线/变体比较 |
| `run.py` | 命令行入口 |
| `test_*.py` | 不依赖真实环境的单元/端到端测试 |

## 乙、丙怎样写日志

丁每局会设置 `episode_context(run_dir, run_id, episode, seed)`。乙、丙只需要：

```python
from eval.logwriter import log_event

# 乙：Controller.step 完成后
log_event(
    "control_result",
    step=step_index,
    actor="control",
    status="ok",
    error_code="ok",
    elapsed_ms=240,
    frames={"global": "...", "wrist": "..."},
    step_index=step_index,
)

# 丙：状态检查后
log_event(
    "state_check",
    step=step_index,
    actor="agent",
    label="empty_grasp",
    confidence=0.86,
    reason="夹爪已闭合，红色方块仍在桌面",
    frames={"global": "...", "wrist": "..."},
    model_id="<模型名>",
    prompt_version="p1",
)
```

如果不在丁的 `episode_context` 内，可使用
`append_event(run_dir, "event", run_id=..., episode=..., seed=..., step=..., actor=..., ...)`。
**不要自己 `open(..., "a")` 拼 JSONL。** 写入器会统一补：

```text
schema_version, ts, run_id, episode, seed, step, actor, event
```

帧路径可以是绝对路径或相对于 run 目录的路径，日志里统一保存为相对 run 目录的
POSIX 路径。`episode_start.frames` 记录 reset 后双相机初始帧。评测器在结束时核对
文件存在，并检查：

- 同一局的 `control_result` 不复用此前步骤或初始 reset 的帧路径，
  `control_result.step_index` 从 1 连续递增；
- `state_check` 引用最新一次 `control_result` 的画面；首个 `control_result` 之前
  可以基于 reset 初始帧做检查，但必须与 `episode_start.frames` 一致；
- `termination=completed` 的局不能没有动作，最后一个 `control_result` 之后必须有
  `state_check`，且最后一条状态检查为 `success`、`agent_claimed_success=true`。
  `agent_error` 或达到重试/步数上限且尚未到达复核阶段的局可以不产生
  `state_check`。

## 产物口径

一次 run 目录：

```text
logs/run_<时间>_<标签>/
├── run.json
├── config.json
├── episodes/ep000.jsonl ... ep014.jsonl
├── episodes/epXXX/frames/stepXXX_{global,wrist}.png
├── summary.json
├── metrics.csv
└── failure_breakdown.csv
```

- `config.json` 是本轮有效配置副本；命令行 `--seed` 会覆盖配置里的 `seed`，
  这样单看目录就能复现本局的基准种子。`config_sha256` 是这份 `config.json`
  文件字节的 SHA-256。
- `summary.json` 的三项指标：`success_rate`（judge 成功局数/总局数）、
  `average_stage_score`（0/50/100 的阶段分算术平均）、`average_steps`（每局
  `control_result` 事件数的平均，失败局也计入）。另外留了 `successes`、
  `failed_episodes`、`terminations`、`failure_labels`、
  `agent_judge_agreement_rate`、`recovery_episodes`、`recovery_successes`。
- `metrics.csv` 每局一行，包含契约要求的
  `episode, seed, judge_verdict, stage_score, steps, termination,
  agent_claimed_success`。`agent_claimed_success=true` 但 `judge_verdict=fail`
  是自评与真值不一致的分析数据，不是字段错误。
- `failure_breakdown.csv` 目前是本实现确定的**派生口径**：按失败局的主因统计。
  若 `termination=agent_error` 则主因为 `agent_error`；否则取最后一条非
  `success` 的 `state_check.label`；再没有则取 `retry_limit`/`step_limit`，
  最后用 `unlabeled`。每局只计一次。这个 CSV 的列尚未被共享契约冻结，
  正式操作前应在契约中确认。
- `run.json` 的 `status` 为 `completed` 才算完整；某局抛未预期异常时整个 run
  标为 `aborted`，保留已有原始日志但不写 `summary.json`，由人定位后重跑。
- 模型、提示词来自每次 `state_check` 事件；同一 run 中若出现多个
  `model_id`/`prompt_version`/`judge_version`，汇总会报错，因为这已不是同一
  个实验条件。

## 对照实验比较

完成两组 run 后（例如基线和 `configs/experiments/grasp_offset.json`），用比较器
核对是否满足单变量、同 seed、同代码/模型/ judge 的要求：

```bash
python -m eval.compare \
  logs/run_20261220_150000_base \
  logs/run_20261220_151000_offset \
  --out logs/comparisons/base-vs-offset
```

比较器读取两轮的原始 JSONL 和 `config.json`，会拒绝以下情况：

- 基准 seed 或局数不同；
- 配置同时改了两个及以上字段；
- 配置字段和 `prompt_version` 同时改变；
- `git_commit`、`model_id`、`judge_version` 不同；
- 两轮没有任何实验变量差异；
- `summary.json` 与原始日志重算结果不一致。

输出 `comparison.json`、`comparison.csv` 和 `comparison.md`，包含三项指标差值、
15 局逐局配对、成功/失败配对计数和失败标签分布。当前比较器只支持同模型对照；
模型更换还需要记录温度，当前日志契约没有这个字段，应另行补充。初始画面一致性
不由本工具判定，仍需用 env 的变体检查或独立截图核对。

## 测试

测试可用标准库运行；安装 pytest 后也可用 pytest：

```bash
python3 -m unittest discover -s eval -t . -v
# 或
python3 -m pytest -q eval
```

测试只依赖标准库，不加载 MuJoCo/LIBERO；包括：

- 配置必填/枚举/范围/可选实验字段校验；
- 日志字段、运行上下文、帧路径归一化、错误事件拒绝；
- 伪 Controller + 伪 agent + 伪 judge 的 3 局完整运行：
  输出 `run.json/config.json/episodes/*.jsonl/frames/summary.json/metrics.csv/failure_breakdown.csv`；
- 未预期异常会中止并保留原始日志，不产生假 summary；
- Controller 缺少 `frame_dir` 时在开始前失败，不创建假成绩。
- 对照比较器拒绝多变量/不同代码、接受单配置变量和 prompt 变量，并生成三份比较文件。

## 仍待对齐

见 GitHub Issue [#2](https://github.com/MenciusH/Embodied-AI-Project-MuJoCo/issues/2)：

- 丁如何拿到同一个终态 `state`（`controller.get_state()` 或 `controller.env.get_state()`）；
- `frame_dir` 的路径语义、文件名和目录归属；
- 日志上下文现已通过 `log_event` + contextvars 提供给乙/丙，需他们确认接入；
- `grasp_offset_m` 的实际注入、方向和一次性规则由乙/丙落地；
- 异常/无效 run 的最终处理口径。

真实 15 局在乙的 Controller、丙的 run_episode 完成前不能运行；当前生产线代码
不会用伪实现填充成绩。
