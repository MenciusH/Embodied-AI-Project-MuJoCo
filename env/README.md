# LIBERO 桌面环境交付 · 甲 → 乙

默认使用 LIBERO Tabletop 的固定桌面任务：抓起红方块，避开绿方块，放入蓝色开口盒。
桌面 z=0.90 米。scene.json 的 fixed_xy_m 与盒子 position_m 使用世界坐标。默认固定复位，可选随机位置；计分尚未接入。请按关节名称查询，勿假设 qpos 前七项属于机器人。

## 首次安装

使用 Python 3.11 和 Git。在含 requirements.txt 的项目根目录运行。首次安装需联网获取官方 LIBERO 场景资源，无需训练数据或 API 密钥。建议用独立目录试跑，避免覆盖正在开发的代码。

```bash
uv venv --python 3.11 .venv
source .venv/bin/activate
uv pip install -r requirements.txt
python env/setup_libero.py
python -m env.smoke
python -m env.preview
```

没有 uv 时，用 `python3.11 -m venv .venv` 替换第一行，激活后将第三行换为 `python -m pip install -r requirements.txt`。Windows PowerShell 激活命令为 `.venv\Scripts\Activate.ps1`。
脚本固定 LIBERO 版本 8f1084e3132a39270c3a13ebe37270a43ece2a01，资源放在当前虚拟环境内。请勿复制别人的虚拟环境。
如果另设过 LIBERO_CONFIG_PATH，请先取消该变量。需要支持 OpenGL 的图形环境。

**验收**　终端显示 JOINT_POSITION PASS 和 OSC_POSE PASS，打开 runs/course/global.png、wrist.png 可看到红绿方块和蓝盒子。测试是离屏渲染，不弹出窗口。若只有 --no-camera 能通过，先排查图形环境。Mac 可能提示深度精度受限，视觉定位需另行标定。

## 乙需要对接的部分

任选一种控制器实现四个动作原语。建议先跑 OSC_POSE，已有 IK 代码可选 JOINT_POSITION。
`reset`、`step` 均不返回帧，动作后主动调用 `render` 获取新图。由乙把数组保存成每步唯一的帧路径，再根据共享契约返回给丙。
需要抓取扰动时，乙从 config["randomization"].get("grasp_offset_m", 0.0) 读取并应用，环境不会叠加。
请确认控制器、图像读写和 TCP 约定；反馈时附系统版本、失败命令与完整报错。

## 乙的调用示例

```python
from env import TabletopEnv
env = TabletopEnv("configs/scene.json", controller="JOINT_POSITION")
try:
    env.reset(seed=0)
    model, data = env.model, env.data
    tcp = data.site("gripper0_grip_site").xpos.copy()
    env.step([0.2, 0, 0, 0, 0, 0, 0, -1])
    rgb = env.render("global")
    depth_m = env.render("wrist", depth=True)
finally:
    env.close()
```

- JOINT_POSITION 的低层 step 每次推进 0.05 秒。前 7 维是 [-1,1] 的相对位置指令，乘 0.05 得到目标增量（弧度）。若 IK 给出绝对目标角，用 clip((目标角 - 当前角)/0.05, -1, 1) 循环反馈。第 8 维 +1 闭合、-1 张开，需多步。乙自行封装上层字典动作及帧保存。
- 手臂关节 robot0_joint1 至 robot0_joint7，执行器 robot0_torq_j1 至 robot0_torq_j7 是力矩执行器，禁止将角度直接写入 data.ctrl。
- 夹爪关节 gripper0_finger_joint1/2，执行器 gripper0_gripper_finger_joint1/2。TCP 为 gripper0_grip_site。
- global 对应 agentview，wrist 对应 robot0_eye_in_hand。位姿取 data.camera(实际名称).xpos 和 xmat，垂直视场角取 model.camera(实际名称).fovy。深度图尚未验证测距精度。
- get_state() 返回仿真快照，仅供评测侧，控制不得读取物体真值。reset 会设置 Python 和 NumPy 全局随机种子，建议单进程单环境。grasp_offset_m 仅预留给乙。

## 可选的末端控制模式

```python
from env import TabletopEnv
env = TabletopEnv("configs/scene.json", controller="OSC_POSE")
try:
    env.reset(seed=1)
    for _ in range(8):
        env.step([0, 0, 0.2, 0, 0, 0, -1])  # 向世界 +Z 移动并张开夹爪
    print(env.data.site("gripper0_grip_site").xpos, env.gripper_width_m)
finally:
    env.close()
```

OSC_POSE 的 7 维输入依次为世界坐标平移、轴角旋转各三维和夹爪一维。
均在 [-1,1] 范围，按当前配置平移乘 0.05 米、旋转乘 0.5 弧度，
得到每步目标增量。实际位移需用 TCP 反馈确认。两种模式都以 20 Hz 控制，
由构造参数选择，切换时关闭旧环境并新建。env.action_dim 可查询动作维度。

```bash
python -m env.smoke --controller JOINT_POSITION
python -m env.smoke --controller OSC_POSE
```

不带参数依次验证两种模式。无图形环境可加 --no-camera，仅测复位、运动和空夹爪开合。

## 画面检查

项目根目录执行 `python -m env.preview`。全局和腕部 RGB 图以及以米为单位的浮点深度数组保存在 runs/course/，不上传 Git。
腕部外参相对 robot0_right_hand，世界位姿随手臂运动实时更新。图像原点左上，MuJoCo 相机朝局部 -Z。
固定布局仅供联调。正式控制不能读 fixed_xy_m 或物体真值作为抓取目标。
仅在固定布局下用 python -m env.check_scene 做几何抓放单测，显式读取真值，不可用于正式评测或自主纠错演示。

## 15 局随机布局
乙调试保留 fixed。丁加载 JSON 后在构造环境前设置
`config["randomization"]["layout"] = "random"`，逐局调用
`env.reset(seed=base_seed+i)`（i 为 0 到 14）。单次检查也可用
`env.reset(seed=3, layout="random")`，下一次无覆盖的 reset 仍按配置。
不要只改变 seed 而忘记启用随机模式。方块 x、y 为世界坐标（米），yaw 绕 +Z，单位弧度。
当前只抽样位置与转角，不改变质量、摩擦或抓取偏移。盒子保持固定。
按外接圆留出间距，红方块中心距盒壁至少 7 cm；两台相机均需容纳方块包围体。
位置检查最多重采样 256 次，找不到布局时报错，不回退到固定场景。

在项目根目录运行 `python -m env.check_layouts`。种子 0–14 的双视图截图与 checks.csv
按时间写入 runs/layout-*。仅限 debug_truth=true 几何单测，OSC 读真值，
检查 0.5 秒静置、可见色块、抓取和放置位置误差（5 mm），不代表闭环成绩。
更改相机、模型、物理参数、种子范围后需重新验证。真值日志不可交给策略。
