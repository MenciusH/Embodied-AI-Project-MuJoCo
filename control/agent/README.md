# control/agent/ —— 丙（大模型闭环）

契约依据：`docs/附录-共享契约.md` 第 1.3（状态检查边界）、2（动作接口）、3（日志事件）、4.2（`run_episode` 调用时序）。Issue #6：真实视觉 provider 与 `model_id` 接入。

## 文件与职责

| 文件 | 职责 |
| --- | --- |
| `run_episode.py` | 单局闭环入口：子目标拆解、逐步状态检查、恢复与重试 / 步数守卫；内部默认构造真实 VLM provider，返回 `termination` 与 `agent_claimed_success` |
| `state_check.py` | 运行期状态检查：输入最新双相机画面与上一步执行结果，输出 `label/confidence/reason`；非法输出抛 `AgentProtocolError` |
| `vlm_provider.py` | 真实视觉 VLM provider（OpenAI 兼容多模态 chat completions）与默认工厂；模型 / 开关走环境变量，密钥不入库 |
| `types.py` | 标签、终止原因、乙执行错误码、四个动作原语枚举与动作构造函数 |
| `prompts.py` | 任务分解与状态检查提示词模板、`prompt_version`、规则桩占位 `model_id` |
| `test_agent.py` | 骨架单测：完成、恢复、重试上限、步数上限、`agent_error`、标签校验与边界检查 |
| `test_vlm_provider.py` | Issue #6 单测：VLM 消息构造与解析、配置缺失不静默放行、`model_id` 登记、日志异常不吞 |

## 固定签名（冻结后不改语义）

```python
def state_check(task, subgoal, latest_frames, last_action, last_execution) -> dict:
    # {"label": "success|empty_grasp|wrong_object|offset", "confidence": 0~1, "reason": str}

def run_episode(task, limits, initial_frames, control) -> dict:
    # {"termination": "completed|retry_limit|step_limit|agent_error",
    #  "agent_claimed_success": bool}
```

丁的评测循环按四参调用，**不传** `provider / model_id / logger`；真实 provider 由 `control/agent` 内部默认构造。`provider / logger / model_id` 仅留给显式单测与冒烟。

## VLM 配置（环境变量，密钥不入库）

| 变量 | 作用 |
| --- | --- |
| `AGENT_PROVIDER` | `vlm`（默认）走真实 `VLMProvider`；`rule` 为显式冒烟 / 单测开关，走 `RuleProvider`（`model_id="rule-stub"`，只能冒烟，不能当正式成绩） |
| `AGENT_VLM_BASE_URL` | OpenAI 兼容 chat completions 接口地址 |
| `AGENT_VLM_MODEL` | 请求模型名，同时作为写入 `state_check` 的 `model_id`；同一 run 固定一致 |
| `AGENT_VLM_API_KEY` | 接口密钥；仅运行时读取，不入库、不写日志、不进 `reason` |

未配置 `base_url / key` 时，provider 在状态检查时抛 `AgentProtocolError`，`run_episode` 终止 `agent_error`；**不会**回退规则桩静默放行。

OpenCode Go（`https://opencode.ai/inference/go/openai/v1/chat/completions`）：

- `VLMProvider` 会发送可识别的 `User-Agent: embodied-ai-eval/1.0`（默认 `Python-urllib` 会被 Cloudflare 1010 拒绝）。
- 对 `*.opencode.ai` 自动附带每个 provider 实例稳定一致的 `x-opencode-session: ses_<uuid>`（Go 网关缺失会报 400 `MissingSessionID`）。
- `max_tokens` 默认 2048、单次请求超时默认 60 秒；推理模型（如 `deepseek-v4.1-flash`）在 256/1024 时可能把额度耗在 reasoning 上而返回空 `content` 或截断 JSON，10 秒超时也可能在真实长推理时触发 `agent_error`。
- 示例：`AGENT_VLM_MODEL=deepseek-v4.1-flash`，`AGENT_VLM_BASE_URL=https://opencode.ai/inference/go/openai/v1/chat/completions`。

## 边界（红线）

- 丙**不** import `env`、**不**调用甲的 `judge`、**不**读物体真值位姿；成绩只由甲 `judge` 在局末给出。
- 抓空 / 抓错 / 偏移是丙的状态检查标签；乙的执行错误码只有 `ok / no_solution / timeout`，两者分字段记录，不混写。
- 动作原语只用 `move_to / close_gripper / lift / open_gripper`。
- 丙不自己拼 JSONL 日志；事件经丁的 `eval.logwriter.log_event` 写入。仅在无 `episode_context` 的独立单测场景降级；评测上下文内的字段校验 `ValueError`、写盘 `FileNotFoundError / OSError` 必须向上暴露，不静默丢事件（Issue #6）。
- 状态检查解析 / 标签非法 → 终止为 `agent_error`，不得当成 `success`。
- `model_id` 写实际模型标识，`prompt_version` 仍用 `p1`；同一 run 的 `model_id`、`prompt_version` 必须一致。

## 测试

仓库根目录：

```bash
python -m unittest control.agent.test_agent control.agent.test_vlm_provider -v
pytest -q
```

## 已对齐契约与乙 / 丁实现的点

- **调用方式**：丁的评测循环按 `run_episode(task, limits, initial_frames, control)` 四参调用，不传日志器；丙在同一调用栈内经共享日志写入器写事件，返回 `termination / agent_claimed_success`。
- **动作结构**（契约 2.2，与乙 `validate_action` 一致）：`move_to` 的定位信息放在 `params.target`（`mode: color|pose`），`approach_height_m` 与其平级；`lift` 用 `params.height_m`；`close_gripper / open_gripper` 无参数。
- **日志事件**：`subgoal / action / state_check / recovery` 的必填字段与 `eval.logwriter` 校验一致；`step` 对齐乙的 `step_index`（`action` 为 `step_index+1`，`state_check / recovery` 为该步返回的 `step_index`）；`schema_version / ts / run_id / episode / seed` 由丁写入器补齐。
- 状态检查输入为最新 `global + wrist` 双相机帧；返回 `label / confidence / reason`，事件另带 `model_id / prompt_version`。
- 恢复只由丙的状态检查标签或乙的 `no_solution / timeout` 触发；`grasp_offset_m` 由乙在规划时注入一次，丙不施加物理偏移。
- 丙不调 `env.get_state()`、不调 `judge`、不算成绩；终态计分只由甲 `judge` 在局末给丁。
- **目标颜色**：`target_color / place_color` 由丁在调用前按物体角色派生并补齐进 `task`；丙从 `task` 读取，red / blue 仅为缺省兜底，正常评测不靠兜底。

## Issue #6 落地状态

- **真实 provider**：`VLMProvider` 输入最新 `global + wrist` 帧（base64 data URL）加任务 / 子目标 / 上一步动作与执行结果，输出四标签之一、`confidence`、`reason`；非法 JSON、非法标签、调用失败都抛 `AgentProtocolError` → `agent_error`。
- **model_id**：provider 自带 `model_id`，`run_episode` 整局解析一次并写进每条 `state_check`；显式 `model_id` 参数仅用于单测覆盖。
- **日志异常**：`emit` 只降级无上下文的 `RuntimeError / NotImplementedError`，其余异常上抛。
- **验收链路**（抓空 / 偏移判定 → recovery → 重抓成功）由丁在真实 MuJoCo + 真实 VLM 环境冒烟跑通；最终成绩仍以甲 `judge` 为准。
