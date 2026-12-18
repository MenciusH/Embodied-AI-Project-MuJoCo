# LIBERO 桌面环境使用指南

任务是抓起红方块，避开绿方块，放入蓝色开口盒。桌面高度为 0.90 米。丁可直接调用[终态计分](#终态计分)，物理扰动见[对照实验](#物理参数对照实验)。

## 甲的交付清单与分工

甲基于 LIBERO 搭建了 Panda 桌面场景，接入全局和腕部 RGB-D 相机，支持固定布局、按种子复现随机布局和两种控制器。甲还实现了终态计分，提供了 7 份实验配置和[固定坐标抓放演示](media/panda_grasp.mp4)。

| 谁来接手 | 可以直接用什么 | 下一步 |
|---|---|---|
| 乙 · 控制 | [安装说明](#首次安装)、[接口速查](#甲乙接口速查) | 先跑 `python -m env.smoke`，再用固定布局调试视觉定位和抓放。与甲确认偏移方向和触发次数，由乙在规划时应用偏移 |
| 丙 · 视觉闭环 | 乙返回的最新双相机画面和执行结果，格式见[共享契约](../docs/附录-共享契约.md) | 与乙对齐帧路径，用画面判断是否抓空、是否重试。不要将仿真真值或终态评分用于决策 |
| 丁 · 评测 | [终态计分](#终态计分)、[实验配置](../configs/experiments/README.md) | 在下一局复位前调用 `judge(env.get_state(), env.config)`，用相同种子对比实验组与基准组 |

**额外实验与工具**　[黄色干扰方块](../configs/experiments/distractor.json)用于测试误抓，[全局视角遮挡](../configs/experiments/occlusion.json)用于测试局部画面缺失。可查看[实验预览方法](../configs/experiments/README.md)、[原生自动抓放演示](#实时三维演示)和[回归测试记录](#本机验证记录2026-12-17)。

**本机验证范围**　27 项单元测试通过。基准组与物理扰动组各 15 个种子均通过离线抓放检查。检查使用仿真真值定位，演示使用预设坐标。正式视觉闭环成绩待全组联调后统计。

**版本范围**　当前环境已实现以下行为，相关契约增补列为 v1.0 后续版本提案，详见[共享契约中的 A-01、A-02、A-03、A-06 和 A-07](../docs/附录-共享契约.md)。甲后续配合排查环境问题并提供报告插图。

## 甲交给乙的环境

**建议乙保留默认控制器 `OSC_POSE`，调试抓放时显式调用 `env.reset(seed, layout="fixed")`。** 用相机估计目标位置后，根据目标与 TCP 的位姿差循环发送末端增量指令，直到到达目标或超时。这样可以复用现成控制器，省去自己写逆运动学（IK）求解器和关节控制器的工作。

| 甲已完成并在本机验证 | 乙可以直接使用 |
|---|---|
| LIBERO Panda、红绿方块、蓝色开口盒 | `TabletopEnv("configs/scene.json")` |
| 固定复位、随机位置与朝向、同一种子复现 | `env.reset(seed=0, layout="fixed")`，调通后换为 `"random"` |
| 两种控制器的移动、夹爪开合和位姿刷新 | `env.step(action)`、`env.gripper_width_m`、TCP site `gripper0_grip_site` |
| 全局和腕部 RGB-D 输出、复位视野与深度抽样检查 | `env.render("global")`、`env.render("wrist", depth=True)`，两台相机均可取彩色图和深度图 |

### 甲乙接口速查

先执行 `from env import TabletopEnv`，再用 `env = TabletopEnv("configs/scene.json")` 创建环境。

| 接口 | 用途 |
|---|---|
| `env.model`、`env.data` | MuJoCo 模型和实时仿真数据 |
| `env.reset(seed=0, layout="fixed")` | 固定布局调试 |
| `env.reset(seed=0)` | 按配置复位。基准布局为 `random`，相同种子可复现；固定配置仍用 `fixed` |
| `env.step(action)` | 推进一个控制周期，接收归一化向量，维度见 `env.action_dim` |
| `env.gripper_width_m` | 当前夹爪开度，单位为米 |
| `env.render(camera)`、`env.render(camera, depth=True)` | 分别读取 RGB 和米制深度数组，`camera` 可选 `"global"` 或 `"wrist"` |
| `env.get_state()` | 一维终态快照，仅供丁整体传给 `judge` |
| `env.close()` | 释放环境和渲染资源 |

两种控制器共用以下名称。手臂执行器接收力矩，请勿把角度直接写入 `env.data.ctrl`。

| 部件 | MuJoCo 模型名称 |
|---|---|
| 手臂关节 / 执行器 | `robot0_joint1` 至 `robot0_joint7` / `robot0_torq_j1` 至 `robot0_torq_j7` |
| 夹爪关节 | `gripper0_finger_joint1`、`gripper0_finger_joint2` |
| 夹爪执行器 | `gripper0_gripper_finger_joint1`、`gripper0_gripper_finger_joint2` |
| TCP site | `gripper0_grip_site` |
| 全局 / 腕部相机 | `agentview` / `robot0_eye_in_hand` |

### 乙从哪里开始

1. 按[首次安装](#首次安装)配置环境，运行 `python -m env.smoke --controller OSC_POSE`，确认显示 `OSC_POSE PASS`。
2. 在固定布局下练习移动和夹爪开合，再通过 RGB-D 估计目标坐标，封装 `move_to`、`close_gripper`、`lift`、`open_gripper`。
3. 切换随机布局验证视觉定位与抓放，按[乙需要对接的部分](#乙需要对接的部分)接入最新画面和可选抓取偏移。

**测试边界**　甲已用仿真真值做过 15 个种子的物理抓放检查。这个结果只说明场景可操作，视觉抓取仍需乙验证。正式控制不能用 `env.get_state()`、物体真值或配置中的固定坐标代替视觉定位。

[下载或播放抓放演示（MP4，13 秒）](media/panda_grasp.mp4) · 左侧为仿真全景，右侧依次为全局和腕部相机。

**看视频时请区分固定布局和固定坐标。** 固定布局让每次复位后的方块位置相同，方便重复调试。原生演示 `native_demo.py` 预先设置了抓取点和放置点，用来验证夹爪能抓起方块、机械臂能到达盒子。画面中的双相机展示了动作过程，程序没有用图像定位或自动纠错。

**乙接入正式控制时**，可参考原生演示的动作顺序，在自己的控制模块中用最新 RGB-D 画面估计抓取点。先用固定布局验证定位，再用 `env.reset(seed=i, layout="random")` 测试不同位置。只切换布局不会让预设坐标跟着方块移动，演示结果也不能计入正式 15 局成绩。

### 乙如何获取位姿真值（仅限单元调试）

调试时可以用仿真中的准确位置和朝向对照视觉估计，区分定位误差和控制误差。下面是独立的 Python 示例，在项目根目录激活虚拟环境后运行。仅在离线调试时显式打开示例中的 `debug_truth`，保留日志标记。

```python
from env import TabletopEnv

debug_truth = True  # 仅用于这个离线测试，不要放进正式控制循环
if debug_truth:
    print("debug_truth=true | offline pose check")
    env = TabletopEnv("configs/scene.json")
    try:
        env.reset(seed=0, layout="fixed")
        for name in ("red_cube", "green_cube", "blue_box"):
            body = env.data.body(name)
            position_m = body.xpos.copy()
            quaternion_wxyz = body.xquat.copy()
            print(name, position_m, quaternion_wxyz)
        print("TCP", env.data.site("gripper0_grip_site").xpos.copy())
    finally:
        env.close()
```

位置为世界坐标系下的 `[x, y, z]`（米），朝向为四元数 `[w, x, y, z]`。用 `.copy()` 保存当前读数，避免仿真推进后旧值跟着变化。

**正式评测禁止乙、丙用物体真值进行定位、规划或纠错。** 目标位置应从最新 RGB-D 图像估计。乙仍可读取机械臂自身的 TCP 位姿做运动反馈。丁在局末将 `env.get_state()` 传给 `judge` 计分，结果不得反馈给控制或决策模块。

## 乙如何选择控制器

省略 `controller` 时使用 7 维末端控制。若要发送 8 维关节指令，请显式传入 `controller="JOINT_POSITION"`。

**创建环境时用 `controller` 选择控制方式，复位时用 `layout` 选择物体布局。** 两者独立，任一控制器都可用于固定调试和随机实验，无需修改共享配置。

| 乙希望控制什么 | `controller` | 每次传给 `env.step()` 的动作 |
|---|---|---|
| 按关节角度控制 | `JOINT_POSITION` | 8 维，7 个关节位置增量指令 + 夹爪 |
| 直接控制夹爪末端的位置与姿态 | `OSC_POSE`（默认） | 7 维，3 个平移指令 + 3 个旋转指令 + 夹爪 |

两种模式均接收归一化指令，范围为 `[-1, 1]`，最后一维 `+1` 闭合、`-1` 张开。不要直接传入绝对坐标或关节目标角度。

```python
from env import TabletopEnv

env = TabletopEnv("configs/scene.json")
try:
    env.reset(seed=0, layout="fixed")
    print(env.controller, env.action_dim)  # OSC_POSE 7
finally:
    env.close()
```

切换控制器时需要重新创建环境，并同步调整动作维度。丙继续调用乙封装的四个动作原语，无需拼接底层动作向量。

## 复位时如何选择布局

| 使用场景 | 调用方式 | 复位后的效果 |
|---|---|---|
| 乙调试抓取 | `env.reset(seed=0, layout="fixed")` | 方块回到固定位置，换种子也不移动 |
| 丁检查第 1 局 | `env.reset(seed=0)` | 默认按种子随机摆放，重复用同一种子可复现 |
| 复查第 4 局（起始种子为 0） | `env.reset(seed=3, layout="random")` | 使用与该局相同的场景配置即可还原布局 |

**乙调试时只在调用中指定 `fixed`，无需修改共享配置。** 选择顺序是本次调用的 `layout` → `configs/scene.json` 中的 `randomization.layout` → 默认值 `random`。单次覆盖只影响这一次复位。

- `random` 从每个方块的 `initial_region` 抽取 x、y 和绕 +Z 轴的转角 yaw。蓝盒子固定。质量与摩擦单独控制，默认不变。
- `fixed` 使用每个方块的 `fixed_xy_m`。例如红方块为 `[-0.11, -0.075]`。省略该字段时取 `initial_region` 的 x、y 中点，红方块对应 `[-0.10, 0.00]`。固定模式下 yaw 为零。
- 位置采用世界坐标，单位为米，角度单位为弧度。控制代码按名称查询关节，不能假定 `qpos` 前七项属于机械臂。

### 丁如何安排 15 局

正式评测前确认配置使用 `random`，每局通过控制器复位一次。若起始种子为 0，依次用 0 到 14。对照组复用同一组种子和布局配置，便于逐局比较。

以下是仅检查初始化的示例，可在安装后从项目根目录运行。它不执行抓取或计分。

```python
from env import TabletopEnv

env = TabletopEnv("configs/scene.json")
try:
    base_seed = 0
    for i in range(15):
        seed = base_seed + i
        env.reset(seed=seed, layout="random")
        print(f"第 {i + 1} 局已复位，seed={seed}")
finally:
    env.close()
```

### 终态计分

丁在本局最后一次动作完成后、下一次复位前调用一次。以下示例中的 `env` 必须是刚执行完任务的同一个环境。乙无需修改动作向量，丙无需读取真值。

```python
from env.judge import judge

result = judge(env.get_state(), env.config)
print(result["stage"], result["stage_score"], result["verdict"])
```

| 终态条件 | stage | stage_score | verdict |
|---|---|---:|---|
| 红方块中心在盒子内腔容差范围内，夹爪张开且已松开目标 | placed | 100 | success |
| 红方块在盒外，双指夹住，方块最低点离桌面严格超过 0.05 米 | lifted | 50 | fail |
| 其余情况，包括抓空、只抓住绿块、抓起后掉回盒外桌面 | none | 0 | fail |

只记终态，放入后总分为 100。另有 `target_id`、`in_container`、`grasped`、`judge_version` 四个返回字段。目标和容器从 `task` 读取，抬起阈值和内腔各轴容差（默认 0.02 米）从 `judge` 读取。

**当前环境的判定规则（A-06）**　两侧手指或指垫都与目标存在有效接触才算夹住。夹爪宽度至少 0.06 米且未夹住目标算松开。盒内按目标中心相对盒底和盒口的三维位置判断。课程环境的快照保留旧向量前缀，末尾新增 8 个值，包含格式标记和判定数据。不要手动切片或将其直接用于恢复仿真。旧快照缺少接触信息，不能用于新判定。

### 物理参数对照实验

[全部实验配置与预览命令](../configs/experiments/README.md)包含固定布局、单项物理扰动、联合压力测试、额外干扰物、全局视野遮挡和抓取偏移参数。遮挡组的全局深度为 0 的像素必须过滤。抓取偏移需要乙执行。

| 用途 | 创建环境时传入的配置 | 每局复位效果 |
|---|---|---|
| 乙调试、丁的基准组 | [scene.json](../configs/scene.json) | 默认随机布局，质量和摩擦保持基准值 |
| 丁的联合压力测试 | [physics.json](../configs/experiments/physics.json) | 相同种子保持布局，额外改变质量和摩擦 |

上表两个文件仅 `randomization.physics_enabled` 不同，缺省或 false 关闭。开启后每局按种子独立均匀抽取两项参数。两方块共用 0.8–1.2 倍质量倍率（各 40–60 克），转动惯量同比缩放。两方块和桌面共用 0.4–1.0 的滑动摩擦系数。缺少某项范围时该项维持基准值。盒子、指垫和机械臂参数保持不变。复位从基准值重新计算，不会累乘。

丁可在复位后记录 `env.physics_params`，其中含开关、质量倍率、各方块千克质量及滑动摩擦系数。两组使用相同代码、模型与种子 0–14。单项实验直接选择 [mass.json](../configs/experiments/mass.json) 或 [friction.json](../configs/experiments/friction.json)，分别用 `physics_only` 指定单项，联合开关保持关闭。不要用联合实验推断单项影响。

每局上限 `max_total_steps=240`，高于三步任务建议的 216。步数与重试由上层控制和评测模块管理。

## 首次安装

使用 **Python 3.11、Git 和独立的 venv**。在含 `requirements.txt` 的仓库根目录打开终端。每位组员在自己的机器上创建环境，首次安装需要联网，不需要训练数据或 API 密钥。安装脚本会下载指定版本的 LIBERO（`8f1084e3132a39270c3a13ebe37270a43ece2a01`）到虚拟环境内。已有可用的项目环境时，直接激活后重新运行 `python env/setup_libero.py`，无需重建。

### Windows（PowerShell）

建议使用较短的本地路径，例如 `C:\work\tabletop`。下面用解释器完整相对路径，不需要修改 PowerShell 执行策略。

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe env\setup_libero.py
.\.venv\Scripts\python.exe -m env.smoke
.\.venv\Scripts\python.exe -m env.preview
```

可选运行 `.\.venv\Scripts\Activate.ps1`。若未激活，后文命令中的 `python` 一律替换为 `.\.venv\Scripts\python.exe`。没有 `py` 时可先检查 `python --version`，确认为 3.11 后用 `python` 替代 `py -3.11`。

Windows 安装脚本仅在本虚拟环境内为 robosuite 1.4.1 补齐它查找的 `utils/mujoco.dll`（来自已装的 mujoco 包），并在缺少 `macros_private.py` 时写入 `MUJOCO_GPU_RENDERING = False`，避免强制使用 EGL。已有配置会保留。脚本仅对 LIBERO 的 Git 调用开启长路径支持，不改系统 Git 设置。

### macOS 和 Linux 桌面

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python env/setup_libero.py
python -m env.smoke
python -m env.preview
```

使用 uv 时，将创建命令换为 `uv venv --python 3.11 .venv`，安装依赖换为 `uv pip install -r requirements.txt`。macOS 的原生面板演示请使用项目的普通 Python 运行 `python -m env.native_demo`。

### Linux 无桌面服务器

按上面的步骤完成安装。先运行 `python -m env.smoke --no-camera` 检查控制。若服务器具备可用的 EGL 驱动，可在启动进程前指定离屏渲染后端。软件渲染可在已安装 OSMesa 的机器上将下列 `egl` 改为 `osmesa`。原生交互窗口需要桌面显示。

```bash
MUJOCO_GL=egl python -m env.smoke
MUJOCO_GL=egl python -m env.preview
```

### 验收和排错

验收时应看到 `JOINT_POSITION PASS` 和 `OSC_POSE PASS`。预览命令只写文件，查看 `runs/course/global.png`、`runs/course/wrist.png` 和同名深度数组。再运行 `python -m env.check_cameras` 验证相机标定。

| 现象 | 排查步骤 |
|---|---|
| 找不到 mujoco、libero 或 env | 在仓库根目录运行 `python -c "import sys; print(sys.executable, sys.version)"`，确认指向本项目的 3.11 虚拟环境。VS Code 选择同一解释器，按模块方式运行。先安装依赖，再运行安装脚本 |
| 安装后仍指向旧 LIBERO 路径 | 新终端里清除自定义的 `LIBERO_CONFIG_PATH` 后重试。PowerShell 用 `Remove-Item Env:LIBERO_CONFIG_PATH -ErrorAction SilentlyContinue`，macOS/Linux 用 `unset LIBERO_CONFIG_PATH` |
| 中文配置解码失败、材质找不到 | JSON 保存为 UTF-8，可带 BOM。确认 Git 下载完整，重新运行安装脚本。Windows 可在较短的英文路径下新建虚拟环境排查第三方路径限制 |
| Windows 报 DLL 不一致或 EGL 无效 | 不要从网上单独下载 DLL。使用干净的 3.11 venv 重新安装。已有自定义宏时检查 GPU 选项，并清除手动设置的 `MUJOCO_GL=egl` |
| 仅 `--no-camera` 通过 | 检查桌面会话和 OpenGL 驱动。Linux X11 默认选择 GLX，显式指定的后端优先。macOS 可能提示深度精度受限，请结合相机测试判断 |

**验证范围**　macOS 本机已在含中文和空格的临时目录中，使用缓存依赖和本地固定版本 LIBERO 重建虚拟环境，验证了安装脚本、双控制器、双相机及两组离线抓放。Windows DLL 与宏配置使用模拟文件测试，未加载真实 Windows DLL。Windows 和 Linux 的说明供组员联调，暂未在这两个系统实机验收。遇到问题请记录系统、Python 版本、执行命令和完整报错。

## 乙需要对接的部分

乙用选定的控制器封装四个动作原语。
甲的 `env.reset(seed)` 和 `env.step(action)` 均返回 `None`。乙在复位和每个动作原语结束后分别调用 `env.render("global")`、`env.render("wrist")`，将图像保存到本步独立文件。按共享契约，`Controller.reset` 向丁返回初始帧路径，`Controller.step` 向丙返回最新帧路径和执行结果。

### 抓取偏移与自动重抓

甲提供 `env.config.get("randomization", {}).get("grasp_offset_m", 0.0)`，单位为米。默认 0 表示不加扰动。按共享契约，由乙在抓取规划时对目标点应用一次偏移。环境不移动方块，控制循环也不应每步累加偏移。

**联调建议，待甲乙确认并由乙实现。** 为演示抓空后的视觉纠错，建议每局只对红方块的首次抓取加偏移。若抓空，重新取图定位，用新估计的目标点重抓，不再加人为偏移。每局复位时清零尝试次数。取消偏移本身不代表完成了视觉纠错。

例如沿世界 +X 偏移 0.02 米，第一次瞄准估计位置沿该方向平移 2 厘米后的位置，不保证一定抓空。若每次重抓都重新加同样的 2 厘米，测的是持续定位误差下的鲁棒性，可能反复抓空。该方案可另作压力测试，方向和触发规则需事先约定。

请确认控制器、图像读写和 TCP 约定；反馈时附系统版本、失败命令与完整报错。

### TCP 和相机标定

相机位姿取 `env.data.camera(env.cameras["wrist"]).xpos` 和 `.xmat`，垂直视场角取 `env.model.camera(env.cameras["wrist"]).fovy`。全局相机将 `wrist` 换为 `global`。

当前使用 LIBERO / robosuite 的 Panda，关节和执行器名称见文首速查表。
TCP site 为 `gripper0_grip_site`，相对父坐标系 `gripper0_eef` 的位置为 [0, 0, 0] 米，四元数 wxyz 为 [1, 0, 0, 0]。零偏移仅针对该父坐标系。直接读取 site 的世界位姿即可，无需额外补偿指长。
两种控制器共用同一套刷新逻辑。`env.step()` 返回后即可读取 TCP 和腕部相机位姿，无需手动调用 `sim.forward()`。记录历史值时请调用 `.copy()`。

| 相机调用名 | 模型名称 | 安装参考系 | RGB 和深度分辨率（宽 × 高） |
|---|---|---|---|
| global | agentview | world | 640 × 480 |
| wrist | robot0_eye_in_hand | robot0_right_hand | 320 × 240 |

按当前配置，复位时两台相机的几何视野都覆盖红绿方块的整个 initial_region，已按任意水平转角的包围体检查四角。机械臂运动后可能遮挡，使用最新帧及对应时刻的相机位姿。全局深度可供粗定位。
深度值为沿相机光轴的正深度（米）。反投影时使用相机局部 -Z 方向，图像向下为局部 -Y。

在项目根目录运行 `python -m env.check_cameras` 可复查上述几何关系。该离线测试读取真值，
对种子 0–14 的两块方块上表面中心附近各采一个像素，每台相机共 30 个样本，
与几何平面比较，要求误差小于 2 毫米。该检查不衡量视觉识别或实际抓取精度。

## 可选的关节控制示例（8 维）

```python
from env import TabletopEnv
env = TabletopEnv("configs/scene.json", controller="JOINT_POSITION")
try:
    env.reset(seed=0, layout="fixed")
    model, data = env.model, env.data
    tcp = data.site("gripper0_grip_site").xpos.copy()
    env.step([0.2, 0, 0, 0, 0, 0, 0, -1])
    rgb = env.render("global")
    depth_m = env.render("wrist", depth=True)
finally:
    env.close()
```

- JOINT_POSITION 的低层 step 每次推进 0.05 秒。前 7 维是 [-1,1] 的相对位置指令，乘 0.05 得到目标增量（弧度）。若 IK 给出绝对目标角，用 clip((目标角 - 当前角)/0.05, -1, 1) 循环反馈。第 8 维 +1 闭合、-1 张开，需多步。乙自行封装上层字典动作及帧保存。
- get_state() 返回仿真快照，仅供评测侧，控制不得读取物体真值。reset 会设置 Python 和 NumPy 全局随机种子，建议单进程单环境。grasp_offset_m 仅预留给乙。

## 默认的末端控制示例（7 维）

```python
from env import TabletopEnv
env = TabletopEnv("configs/scene.json", controller="OSC_POSE")
try:
    env.reset(seed=1, layout="fixed")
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

## 随机布局的约束与验证

按外接圆留出间距，红方块中心距盒壁至少 7 cm；两台相机均需容纳方块包围体。
位置检查最多重采样 256 次，找不到布局时报错，不回退到固定场景。

在项目根目录运行 `python -m env.check_layouts`。种子 0–14 的双视图截图与 checks.csv
按时间写入 runs/layout-*。仅限 debug_truth=true 几何单测，OSC 读真值，
检查 0.5 秒静置、可见色块、抓取和放置位置误差（5 mm），不代表闭环成绩。
更改相机、模型、物理参数、种子范围后需重新验证。真值日志不可交给策略。

### 本机验证记录（2026-12-17）

在项目根目录激活 Python 3.11 虚拟环境后运行以下命令。两组抓放检查使用仿真真值定位，输出目录独立，均标记 `debug_truth=true`。**不能计入正式 15 局视觉闭环成绩。**

| 命令 | 本机结果 |
|---|---|
| `python -m pytest -q env` | 27 项通过，覆盖跨平台路径与配置、计分边界、不叠加、随机复现和恢复默认参数 |
| `python -m env.check_variants` | 15 个种子的额外干扰物与全局遮挡画面检查通过 |
| `python -m env.smoke` | 两种控制器均 PASS，检查夹爪和双相机输出 |
| `python -m env.check_cameras` | 每台 30 个深度样本，最大误差全局约 0.0049 毫米、腕部约 0.0013 毫米 |
| `python -m env.check_layouts` | 基准组 15 个种子均通过可见性、可达性和 0 → 50 → 100 分检查 |
| `python -m env.check_layouts --physics` | 物理扰动组同样通过 15 个种子的检查 |

**PR #1 本地测试记录**　2026-12-18，macOS，Python 3.11.18，提交 `e230fc3`。以下摘录保留进度和汇总。三条警告均来自 robosuite 的 `macros.py` 第 53–55 行使用已弃用的 `warn` 方法。

```text
$ python -m pytest -q env
...........................                                              [100%]
27 passed, 3 warnings in 3.17s
```

深度误差来自仿真几何抽样，不代表真实抓取精度。macOS 本机有 OpenGL 深度精度警告。正式成绩需等控制、视觉决策和评测模块联调后再统计。

## 实时三维演示

在项目根目录激活项目虚拟环境后，用普通 Python 启动原生面板。

```bash
python -m env.native_demo
```

Run 继续、Pause 暂停、Reset 从固定姿态重新演示。一次抓放结束后保持姿态。控制器会重写 Control 指令，观看时请勿拖动关节或执行器。该脚本只检查固定场景的物理可行性，不实现正式的视觉定位、动作接口或纠错。
