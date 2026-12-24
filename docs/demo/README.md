# 仿真录屏：抓空 → 自动重抓 → 放入

[recovery-demo.mp4](recovery-demo.mp4) 是唯一提交用的录屏：

- **2 分 20 秒**（140.47 s）、1440×1080、30 fps、H.264 / yuv420p；
- **只有 MuJoCo 全局相机的仿真画面**：没有 PPT、标题卡、图表、字幕、旁白、配乐或文字叠层；
- 无音轨、无字幕轨；画面从复位后的初始帧连续到 `judge placed 100`，未换局、未拼接其他局；
- 同一局包含：首抓 `empty_grasp 0.93` → 恢复 → 重抓成功 → 放入蓝盒 → `judge success 100`、11 个控制步。

## 这次录制是什么

录制日期 2026-12-24，`configs/experiments/grasp_offset.json` 的 seed 0，**真实调用
`deepseek-v4.1-flash`** 走完自动状态机（不是把旧截图或旧 PPT 拼起来）：

- step 3：模型判 `empty_grasp 0.93`，触发 1 次恢复；
- step 9：重抓后判 `success 0.90`；
- step 11：判 `success 0.98`，局末 judge 为 `placed / 100`；
- `recovery_episodes=1`、`recovery_successes=1`。

`recording_run/` 保存了这次单局运行的 `summary.json`、`run.json`、`metrics.csv`、
`config.json` 和 `episode_000.jsonl`。它是**录制用单局，不计入正式 15 局成绩**。

## 画是怎么来的

没有用应用窗口的屏幕捕获，而是把 MuJoCo 全局相机在物理步上的渲染帧连续编码成视频；
画面里没有任何叠加文字。抓取过程按物理步抽样：仿真时间步 0.002 s，每 2 个物理步
取一帧，再加复位初始帧和最终帧，共 4214 帧；按 30 fps 播放，得到 140.47 s。
因此这是同一次自动运行的 **0.12× 匀速慢放**，没有删去任何动作或重试，只用于看清
抓空、恢复和重抓的完整过程。

为了在 `env.step` 内加渲染时不让原 5 秒单步超时误触发，录制时仅把
`limits.step_timeout_s` 调到 120 秒；其余配置与正式 run 相同。`recording_run/run.json`
里的 `git_dirty=true` 是因为运行时 MuJoCo 生成了未跟踪的警告日志，代码没有改动；
这次单局也不作为正式成绩。

## 证据位置

- `docs/demo/recording_run/episode_000.jsonl`：step 3 的 `empty_grasp`、`recovery`、
  step 9 的 `success`、step 11 的 `success` 与 judge 事件；
- `docs/demo/recording_run/summary.json`：1/1 成功、11 步、1 次恢复成功；
- `docs/demo/recording_run/config.json`：录制时唯一的配置差异见 `limits.step_timeout_s`；
- 正式两轮 30 局和报告不在这个目录，仍是 `logs/final/` 与 `docs/report/`。
