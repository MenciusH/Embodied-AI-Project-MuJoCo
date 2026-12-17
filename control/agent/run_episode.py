"""单局闭环入口（丙）。

丁的评测循环调用本函数；函数负责拆解、逐步状态检查、重试与恢复。
"""


def run_episode(task, limits, initial_frames, control):
    """返回 termination 与 agent_claimed_success。"""
    raise NotImplementedError(
        "丙：实现 run_episode(config.task, config.limits, initial_frames, control)"
    )
