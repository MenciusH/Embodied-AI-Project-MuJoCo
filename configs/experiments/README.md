# 桌面抓取实验配置

老师要求选择 1～2 组实验。建议先跑基准组和质量组，若视觉闭环已接好，再对比是否允许纠错。各 JSON 都是可直接加载的完整场景，**每次只选一份**。基准组为 [scene.json](../scene.json)。提交前保持它不变。

## 甲提供的配置

| 配置 | 相对基准的唯一改动 | 可研究的问题 |
|---|---|---|
| [fixed.json](fixed.json) | `randomization.layout` 为 fixed | 固定摆放调试。不能替代随机 15 局 |
| [mass.json](mass.json) | `physics_only` 为 mass | 仅改变两块方块质量，共用倍率 0.8～1.2，各 40～60 克。桌面与方块摩擦不变 |
| [friction.json](friction.json) | `physics_only` 为 friction | 仅改变桌面和方块的滑动摩擦系数，共用 0.4～1.0 的采样值。质量不变 |
| [physics.json](physics.json) | `physics_enabled` 为 true | 质量和摩擦联合压力测试。不能据此分辨单项影响 |
| [distractor.json](distractor.json) | `objects` 新增一个黄色方块 | 比较有一个和两个干扰物时的识别与误抓表现 |
| [occlusion.json](occlusion.json) | `global_mask_rows` 为 [266, 282] | 模拟全局相机局部画面缺失，腕部相机不遮挡 |
| [grasp_offset.json](grasp_offset.json) | `grasp_offset_m` 为 0.02 | 提供 2 厘米偏移量。需要乙在抓取规划中应用才能生效 |

除 objects 外，上述字段均在 `randomization` 下。单项模式用 `physics_only` 选择质量或摩擦，此时联合开关保持 false。两项开关不能同时启用。开启任一模式后，可从 `env.physics_params` 读取本局实际参数。场景变更后要同步更新所有配置，再跑回归检查。

**遮挡约定**　仅在 `env.render("global")` 和对应深度图上将第 266～281 行置零（左上角为原点，从 0 计数）。乙做反投影时只用有限且大于 0 的深度。原生自由视角不显示这条遮挡带。遮挡带固定在画面上，不读取红块真值，也不保证每局都挡住它。

## 预览与验收

先按[环境安装说明](../../env/README.md#首次安装)配置 Python，在项目根目录运行。可替换配置文件名和种子。

```bash
python -m env.preview --config configs/experiments/occlusion.json --seed 0
python -m pytest -q env
python -m env.check_variants
```

预览保存到 `runs/course/occlusion-0/`，含 global 和 wrist 的 PNG 彩色图与 NPY 米制深度数组。同配置同种子的预览会覆盖。只改质量或摩擦时，初始图片看起来可能一样，终端会输出本局物理参数。

控制端可直接传相对路径，例如 `env = TabletopEnv("configs/experiments/mass.json")`。每局调用 `env.reset(seed=i)`，不要额外覆盖 layout。调试完调用 `env.close()`。

本机离线复查（种子 0～14）覆盖全部 7 份配置。除固定布局外，红绿方块初始位置和朝向与基准逐局一致。黄色方块在双视图中均可见。全局遮挡带在 14 局覆盖部分红色像素，种子 10 未覆盖，不影响腕部图。**这些是环境检查，不能当作正式抓取成功率。**

## 需要乙、丙、丁配合的方案

以下为待对接的实验设计，没有在环境中添加虚假的控制开关。

| 比较方向 | 两组共用条件 | 唯一调整项与负责人 |
|---|---|---|
| 抓取偏移对成功率的影响 | 相同控制与纠错规则 | 乙分别读取基准 0 和 grasp_offset 的 0.02 米，约定方向与触发次数并记录实际偏移 |
| 视觉闭环纠错 | 两组均用 grasp_offset，同种子首次尝试均加同样偏移 | 丙切换是否根据失败画面重新定位并重抓。不要同时改偏移量。乙应先确认首次偏移、重抓不偏移的约定 |
| 提示词 | 相同场景、模型、温度、动作集合和重试上限 | 丙仅替换提示词，丁记录 prompt_version |
| 子任务粒度 | 同一任务指令、场景、模型和可执行原语 | 丙只调整拆解粒度，例如整段规划与逐步规划。分别记录版本，保持评分规则不变 |

丁在正式评测中为每组复用种子 0～14、同一份代码和模型。按[共享契约 §4.4](../../docs/附录-共享契约.md)独立保留配置、日志、成功率、平均阶段分和平均步数。选至少两个实际失败案例，结合逐步截图和日志分析原因及改进方案。
