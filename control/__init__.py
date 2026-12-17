"""控制层（乙）。

包含动作原语、执行错误码与视觉抓取点估计。
接口与字段见 docs/附录-共享契约.md 第 2 节。
"""

from .controller import Controller

__all__ = ["Controller"]
