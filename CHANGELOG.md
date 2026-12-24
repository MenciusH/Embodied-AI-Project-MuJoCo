# Changelog

本文件记录影响协作的变更（接口、契约、工具链）。契约规则见 [附录 5.2](docs/附录-共享契约.md#52-变更流程)。

## [Unreleased]

- 2026-12-24 · 丁：补 2 分 20 秒纯仿真录屏 `docs/demo/recovery-demo.mp4`：仅 MuJoCo 全局相机连续画面，无 PPT、旁白、字幕或文字叠层；真实 VLM 的 `grasp_offset` seed 0 新运行（不计正式成绩）中 `empty_grasp 0.93` → 恢复 → 重抓 → `placed 100`，11 步。同时新增 `docs/demo/README.md`、`docs/demo/recording_run/` 单局证据与逐条[课程要求核对表](docs/课程要求核对表.md)。核对结论：可提交材料齐备；逐字仍有一项未完全满足——任务拆解是固定三段模板、VLM 只做状态复核（报告 §4 与 #12 已披露）。课堂 5 分钟汇报与问答仍待现场完成。

- 2026-12-21 · 丁：PR #7 合入 main（`1e4e97c`），正式两轮结果与 OpenCode Go 适配说明进入主线；整理 `logs/final/`，入库两轮正式 30 局的原始 JSONL/图片、对照输出、报告关键帧、初始帧 SHA-256 与案例证据；新增 6 页课程报告与可复现图表 `docs/report/`。报告明确：正式 15 局无终局失败，两个案例是已恢复的中间失败；当前子目标拆解为固定模板，VLM 负责运行时状态复核。

- 2026-12-20 · 丁：PR #10 合入（OpenCode Go 的 UA、`x-opencode-session`、60 秒超时、2048 token 预算）。用真实 VLM `deepseek-v4.1-flash` + 真实 MuJoCo 完成两轮正式 15 局：baseline 15/15、100 分、5.4 步；`grasp_offset` 15/15、100 分、10.07 步（13/15 局触发恢复并最终成功：12 次由 VLM `empty_grasp` 复核触发，1 次由乙 `no_solution` 触发）；`eval.compare` 单变量检查通过。首轮 baseline 因 10 秒超时/1024 token 预算 13 局 `agent_error`，判无效且未计入成绩。日志与比较结果未入库。

- 2026-12-20 · 丁：PR #8 合入；丙默认真实视觉 `VLMProvider`、`model_id` 整局固定、日志校验异常向上暴露。用本地 OpenAI 兼容假 HTTP 端点与真实 MuJoCo 跑通 `grasp_offset` 1 局（100 分、11 步、1 次 `empty_grasp → recovery → 重抓成功`，仅协议/链路验证，不是真实 VLM 成绩）；未配置 VLM 时 0 步 `agent_error`，不回退 `rule-stub`。真实 VLM 凭据与实机视觉验收仍缺（#6 保持 open），正式 15 局未产出。

- 2026-12-19 · 丁：PR #3、#4、#5 合并后同步状态；评测循环已接乙的 `Controller` 与丙的状态机骨架，并用乙测试里的假 `TabletopEnv` 跑通 1 局日志校验。丙真实视觉 VLM provider 尚未接入（#6），当前正式 15 局、对照实验与报告数据尚未产出。

- 2026-12-19 · 丁：修复相对 logs 路径下帧路径重复拼接；评测校验增加跨步帧复用拒绝、`completed` 局末复核完整性，以及首个动作前 `state_check` 对 reset 初始帧的核对。传给 `run_episode` 的 task 补齐由角色派生的 `target_color/place_color`，并保留 `agent_error` 原因。新增 7 项回归测试，共 32 项。

- 2026-12-18 · 丁：实现评测循环、统一日志写入器、指标与失败统计、单变量对照比较器（PR #3）；`eval/logwriter.log_event` 供乙/丙记录事件。`Controller.reset(frame_dir=...)`、`get_state()` 与丙的 `run_episode` 仍待接入，真实 15 局尚未产出。

- 2026-12-18 · 甲：将 A-01、A-02、A-03、A-06、A-07 的实现说明并入共享契约 §1、§2.1 和 §4.4。以下记录说明当前环境行为，相关契约增补列为 v1.0 后续版本提案，不改变本次冻结要求。

- 2026-12-17 · 甲：补充 Windows、macOS、Linux 安装与排错说明，处理 UTF-8 配置、材质路径、Windows 虚拟环境 DLL 与渲染选项、Linux X11 默认后端。新增兼容性测试。Windows 和 Linux 实机验证待联调。

- A-07 · 甲 · 2026-12-17：新增固定、单项质量、单项摩擦、黄色干扰物、全局遮挡和偏移参数配置。新增 physics_only 和 global_mask_rows，遮挡深度 0 为无效值。默认场景不变。

- A-06 · 甲 · 2026-12-17：接入终态判定，课程快照追加计分数据，保留原向量前缀；新增可选 physics_enabled 和本局 physics_params，默认不改动力学。乙的动作与相机接口不变。

- 2026-12-17：新增 `AGENTS.md`（≤200 行、≤8000 字符）与 `scripts/check_agents_md.py`；本地 `make lint`、pre-commit 与 CI 强制执行。
- 等待 2026-12-18 接口冻结会确认 v1.0。

- A-01 · 2026-12-17 · 甲：为乙提供 LIBERO Panda 测试接口与双相机深度。保留 global/wrist 逻辑名，
实际标定使用运行时模型。丁可选配 randomization.grasp_offset_m，缺省为零；
乙负责应用偏移，丙仍读取 RGB。环境已接入终态计分（见 A-06），完整评测流程待联调。
控制模式默认 `OSC_POSE`，使用 `JOINT_POSITION` 需显式指定（见 A-05）。

- A-02 · 甲 · 2026-12-17：联调场景使用红绿方块和蓝色开口盒，更新样例坐标与相机标定。固定布局仅供显式选择，随机评测使用默认布局（见 A-04）。

- A-03 · 甲 · 2026-12-17：增加可选 randomization.layout 和复位覆盖参数。乙可用 `env.reset(seed, layout="fixed")` 单局覆盖默认随机布局，不影响后续复位。

- A-04 · 甲 · 2026-12-17：默认及缺省布局改为 random。乙可显式选 fixed，缺少 fixed_xy_m 时使用区域中心。丁每局递增种子。

- A-05 · 甲 · 2026-12-17：为简化乙的末端控制，TabletopEnv 默认改为 OSC_POSE（7 维）。已有 8 维调用须显式传 controller="JOINT_POSITION"。布局默认值仍为 random。

## [1.0.0] - 2026-12-18（拟冻结）

- 2026-12-17：初始化四人协作仓库，导入主文档与共享契约附录。
- 增加样例配置 `configs/scene.json`、目录骨架与接口桩。
- 建立 `logs/` 不入库、最终由丁整理 15 局原始日志的约定。

后续新增字段、默认值或可选参数记入 `[Unreleased]`；改名、删字段、改语义或改枚举值必须按附录第 5.2 节升版本并由四人确认。
