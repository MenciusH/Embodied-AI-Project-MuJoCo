"""大模型闭环（丙）：提示词、状态检查、恢复状态机。

契约：docs/附录-共享契约.md 第 1.3、4.2 节。本包不 import `env`、不调用 `judge`。
"""
from .run_episode import run_episode
from .state_check import state_check, RuleProvider
from .types import (
    AgentProtocolError,
    ControlErrorCode,
    Label,
    Termination,
)
from .vlm_provider import VLMProvider, build_default_provider

__all__ = [
    "run_episode",
    "state_check",
    "RuleProvider",
    "VLMProvider",
    "build_default_provider",
    "AgentProtocolError",
    "ControlErrorCode",
    "Label",
    "Termination",
]
