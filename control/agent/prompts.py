"""提示词模板与版本登记（契约 4.4：提示词消融必须记录 prompt_version）。

真实 VLM 的 `model_id` 由 provider 自身声明、`run_episode` 整局固定后写进
`state_check` 事件；本文件只保留模板、版本号与规则桩占位模型名，不含任何密钥。
`rule-stub` 只能用于冒烟，不能当正式成绩（Issue #6）。
"""
from __future__ import annotations

PROMPT_VERSION = "p1"
DEFAULT_MODEL_ID = "rule-stub"

DECOMPOSE_PROMPT = """你是机器人操作任务的规划大脑。只把整句指令拆成可被底层控制器单步执行的子目标，不输出关节角度或轨迹。

目标颜色：{target_color}；容器颜色：{place_color}；存在干扰物需绕开。
整句指令：{instruction}

要求：子目标不超过 3 个，顺序明确，每个只表达一个动作意图（识别 / 抓取 / 放置）；
只输出 JSON：{{"subgoals": [{{"id": "g1", "instruction": "..."}}]}}。
"""

VERIFY_PROMPT = """你是状态检查器。只能根据【最新】的全局与腕部画面判断上一步是否成功，禁止复用旧画面。

当前子目标：{subgoal}
历史简记：{history}

判定类别：success（已抓住抬起，或已放入盒中并松开）/ empty_grasp（夹爪闭合但目标仍在桌面）/
wrong_object（夹住干扰物，目标仍在原处）/ offset（已夹或已松开，但未对准盒子）。

只输出 JSON：{{"label": "success|empty_grasp|wrong_object|offset", "confidence": 0.0~1.0, "reason": "一句话依据"}}。
"""
