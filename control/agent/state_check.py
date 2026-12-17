"""运行期状态检查（丙）。

只看最新的全局与腕部画面、任务、当前子指令和上一步执行结果；
不得读取仿真真值或调用甲的 judge。
"""


def state_check(task, subgoal, latest_frames, last_action, last_execution):
    """返回 label、confidence、reason；标签为 success/empty_grasp/wrong_object/offset。"""
    raise NotImplementedError(
        "丙：实现 state_check，输入必须包含最新两台相机画面"
    )
