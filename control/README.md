# 底层控制模块说明（乙）

本目录除 `control/agent/`（归丙）外均由乙维护，按 [共享契约 §2](../docs/附录-共享契约.md) 与 Issue #2 实现机械臂动作原语与 RGB-D 视觉抓取点估计。

## 模块结构

- `control/controller.py`：`Controller(config)` 入口，提供 `reset(seed, frame_dir=None)`、`step(action)`、`get_state()`、`close()`。内部复用同一个 `TabletopEnv` 实例，并在处于丁的 `episode_context` 时通过 `eval.logwriter.log_event("control_result", ...)` 记录事件。
- `control/primitives.py`：基于 `OSC_POSE`（7 维末端控制）实现 `move_to`、`close_gripper`、`lift`、`open_gripper`，包含顶部逼近避障、可达性检查、单步超时保护与 `ValueError` 入参校验。
- `control/vision.py`：纯 RGB-D 视觉目标定位（支持 `red`/`green`/`yellow`/`blue`），采用与 `env/check_cameras.py` 一致的针孔反投影公式，自动过滤零深度遮挡带并在全局/腕部双相机间择优切换，不读取物体真值位姿。
- `control/test_control.py`：契约单测、视觉几何精度测试、静态信息边界检查与真实物理抓放回归测试。
- `control/verify_visual_grasp.py`：桌面 OpenGL 实机视觉定位误差与 15 局纯视觉盲抓验证脚本。

## TCP 与坐标约定

- 世界坐标系单位为米，桌面高度约 `0.90 m`。
- 末端参考点直接采用甲场景的 `gripper0_grip_site`（相对 `gripper0_eef` 偏移 `[0, 0, 0]` 米，四元数 `wxyz=[1, 0, 0, 0]`）。
- 复位时夹爪初始开度约 `0.042 m`，`move_to` 在靠近方块目标下探前会自动先将夹爪张开至 `>= 0.068 m`，避免擦碰旋转方块。

## 抓取偏移（`grasp_offset_m`）规则

- 读取 `config["randomization"]["grasp_offset_m"]`（默认 `0.0` 米）。
- 每局仅对目标方块（`task.target_id` 对应颜色）的**首次** `move_to(mode="color")` 沿世界 `+Y`（Panda 夹爪开合轴方向，实测 2 cm 可 5/5 稳定触发抓空，而 +X 2 cm 仍能夹起）施加一次偏移。
- 若发生抓空触发重试，同局后续调用重新做 RGB-D 定位，不再叠加人为偏移。下一次 `reset(seed)` 时清零。
- 实际施加的偏移向量通过 `grasp_offset_applied_m` 记入 `control_result` 日志。

## 运行测试

```powershell
# 契约单测与物理抓放测试（可在无桌面环境运行）
python -m pytest -q control

# 桌面实机 RGB-D 视觉定位与 15 局纯视觉盲抓验证
python -m control.verify_visual_grasp --config configs/scene.json --episodes 15
python -m control.verify_visual_grasp --config configs/experiments/occlusion.json --episodes 15
python -m control.verify_visual_grasp --config configs/experiments/grasp_offset.json --episodes 5 --test-recovery
```
