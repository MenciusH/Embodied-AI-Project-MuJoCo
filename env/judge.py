"""计分判定函数（甲）。

契约：docs/附录-共享契约.md 第 1.2 节。
只接受仿真状态与配置，不读画面、不调用大模型、不看状态检查标签。
"""


def judge(state, config):
    """返回 stage / stage_score / verdict 等字段；供丁在每局结束时调用。"""
    raise NotImplementedError(
        "甲：按契约 1.2 实现 judge(state, config)，"
        "并补齐 0/50/100 与不叠加的单测"
    )
