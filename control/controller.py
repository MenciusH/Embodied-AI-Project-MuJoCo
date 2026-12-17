"""控制模块入口（乙）。"""


class Controller:
    """四原语与执行错误码的载体；config 由丁在构造时传入。"""

    def __init__(self, config):
        self.config = config

    def reset(self, seed):
        """恢复场景并返回初始两台相机画面。"""
        raise NotImplementedError(
            "乙：实现 reset(seed)，按契约返回 frames 与 step_index"
        )

    def step(self, action):
        """执行一个动作原语，返回 status / error_code / frames 等字段。"""
        raise NotImplementedError(
            "乙：实现 step(action)，支持 ok、no_solution、timeout 三个执行错误码"
        )
