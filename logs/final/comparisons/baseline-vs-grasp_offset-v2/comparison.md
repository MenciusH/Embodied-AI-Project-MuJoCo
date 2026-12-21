# 对照实验比较

- 基线：`run_20261220_163934_formal-baseline-v2`
- 变体：`run_20261220_165350_formal-grasp-offset-v2`
- 实验变量：配置字段 `$.randomization.grasp_offset_m`：0.0 → 0.02
- 局数 / 基准 seed：15 / 0

## 主指标

| 指标 | 基线 | 变体 | 差值 |
| --- | ---: | ---: | ---: |
| success_rate | 1.0 | 1.0 | 0.0 |
| average_stage_score | 100.0 | 100.0 | 0.0 |
| average_steps | 5.4 | 10.066666666666666 | 4.666666666666666 |

## 配对结果

| 结果 | 局数 |
| --- | ---: |
| both_success | 15 |
| baseline_only | 0 |
| variant_only | 0 |
| both_fail | 0 |

## 失败标签

| 标签 | 基线 | 变体 |
| --- | ---: | ---: |

## 逐局

| episode | seed | 基线 | 变体 | 基线分 | 变体分 | 基线步数 | 变体步数 |
| ---: | ---: | --- | --- | ---: | ---: | ---: | ---: |
| 0 | 0 | success | success | 100 | 100 | 5 | 11 |
| 1 | 1 | success | success | 100 | 100 | 5 | 11 |
| 2 | 2 | success | success | 100 | 100 | 5 | 11 |
| 3 | 3 | success | success | 100 | 100 | 5 | 11 |
| 4 | 4 | success | success | 100 | 100 | 11 | 11 |
| 5 | 5 | success | success | 100 | 100 | 5 | 9 |
| 6 | 6 | success | success | 100 | 100 | 5 | 11 |
| 7 | 7 | success | success | 100 | 100 | 5 | 11 |
| 8 | 8 | success | success | 100 | 100 | 5 | 11 |
| 9 | 9 | success | success | 100 | 100 | 5 | 11 |
| 10 | 10 | success | success | 100 | 100 | 5 | 11 |
| 11 | 11 | success | success | 100 | 100 | 5 | 5 |
| 12 | 12 | success | success | 100 | 100 | 5 | 5 |
| 13 | 13 | success | success | 100 | 100 | 5 | 11 |
| 14 | 14 | success | success | 100 | 100 | 5 | 11 |

## 警告

- 本工具核对配置/seed/代码/模型/prompt 与原始日志；初始画面一致性仍应由 env 的变体检查或人工复核
