# control/agent/ —— 丙（大模型闭环）

契约依据：`docs/附录-共享契约.md` 第 1.3（状态检查边界）、2（动作接口）、3（日志事件）、4.2（`run_episode` 调用时序）。

## 文件与职责

| 文件 | 职责 |
| --- | --- |
| `run_episode.py` | 单局闭环入口：子目标拆解、逐步状态检查、恢复与重试 / 步数守卫，返回 `termination` 与 `agent_claimed_success` |
| `state_check.py` | 运行期状态检查：输入最新双相机画面与上一步执行结果，输出 `label/confidence/reason`；非法输出抛 `AgentProtocolError` |
| `types.py` | 标签、终止原因、乙执行错误码、四个动作原语枚举与动作构造函数 |
| `prompts.py` | 任务分解与状态检查提示词模板、`prompt_version`、占位 `model_id` |
| `test_agent.py` | 单元测试：完成、恢复、重试上限、步数上限、`agent_error`、标签校验与边界检查 |

## 固定签名（冻结后不改语义）

```python
def state_check(task, subgoal, latest_frames, last_action, last_execution) -> dict:
    # {"label": "success|empty_grasp|wrong_object|offset", "confidence": 0~1, "reason": str}

def run_episode(task, limits, initial_frames, control) -> dict:
    # {"termination": "completed|retry_limit|step_limit|agent_error",
    #  "agent_claimed_success": bool}
```

`run_episode` 额外的 `provider / logger / model_id` 为可选注入参数，缺省走规则桩，不影响丁的默认调用。

## 边界（红线）

- 丙**不** import `env`、**不**调用甲的 `judge`、**不**读物体真值位姿；成绩只由甲 `judge` 在局末给出。
- 抓空 / 抓错 / 偏移是丙的状态检查标签；乙的执行错误码只有 `ok / no_solution / timeout`，两者分字段记录，不混写。
- 动作原语只用 `move_to / close_gripper / lift / open_gripper`。
- 丙不自己拼 JSONL 日志；事件默认经丁的 `eval.logwriter.log_event` 写入（惰性导入，未接入日志上下文时静默跳过），可选 `logger` 回调仅供单元测试捕获。
- 状态检查解析 / 标签非法 → 终止为 `agent_error`，不得当成 `success`。

## 测试

仓库根目录：

```bash
python -m unittest control.agent.test_agent -v
pytest -q
```

## 已对齐契约与乙 / 丁实现的点

- **调用方式**：丁的评测循环按 `run_episode(task, limits, initial_frames, control)` 四参调用，不传日志器；丙在同一调用栈内经共享日志写入器写事件，返回 `termination / agent_claimed_success`。
- **动作结构**（契约 2.2，与乙 `validate_action` 一致）：`move_to` 的定位信息放在 `params.target`（`mode: color|pose`），`approach_height_m` 与其平级；`lift` 用 `params.height_m`；`close_gripper / open_gripper` 无参数。
- **日志事件**：`subgoal / action / state_check / recovery` 的必填字段与 `eval.logwriter` 校验一致；`step` 对齐乙的 `step_index`（`action` 为 `step_index+1`，`state_check / recovery` 为该步返回的 `step_index`）；`schema_version / ts / run_id / episode / seed` 由丁写入器补齐。
- 状态检查输入为最新 `global + wrist` 双相机帧；返回 `label / confidence / reason`，事件另带 `model_id / prompt_version`。
- 恢复只由丙的状态检查标签或乙的 `no_solution / timeout` 触发；`grasp_offset_m` 由乙在规划时注入一次，丙不施加物理偏移。
- 丙不调 `env.get_state()`、不调 `judge`、不算成绩；终态计分只由甲 `judge` 在局末给丁。

## 待对接缺口（不阻塞骨架合并，在 Issue #2 留档）

1. **目标定位字段**：`move_to` 的 `color` 模式需要目标 / 容器颜色；当前从 `task.target_color / task.place_color` 读取，缺省按当前场景 red / blue 兜底（在乙 `SUPPORTED_COLORS` 内）。需确认 `task` 是否增补颜色字段，或契约增补 `id` 模式（丙发目标 id、乙查 `config.objects` 定位）。
2. **VLM provider**：当前 `RuleProvider` 为骨架桩；接云端 / 本地 VLM 时实现同签名 `Provider` 并注入 `run_episode(provider=...)`，`model_id` 与 `prompt_version` 的登记方式需与丁对齐。
3. **真实帧**：`latest_frames` 路径由乙落盘后提供；丙只引用路径，不渲染画面。`gripper_width_m` 已随 `last_execution` 传给 provider，可用于抓空 / 松开判断。
