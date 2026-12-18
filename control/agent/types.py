"""丙模块的契约常量与数据结构（对齐 docs/附录-共享契约.md v1.0）。

边界（契约 0.1 / 1.3）：本模块不 import `env`、不读 `judge`、不读物体真值位姿；
阶段与成绩只由甲的 `judge` 计算，丙只负责状态检查标签与恢复驱动。
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, Optional


class Label(str, Enum):
    """丙的运行期状态检查标签（契约 1.3）。不是乙的执行错误码。"""

    SUCCESS = "success"
    EMPTY_GRASP = "empty_grasp"
    WRONG_OBJECT = "wrong_object"
    OFFSET = "offset"


class Termination(str, Enum):
    """`run_episode` 返回的终止原因（契约 4.2）。"""

    COMPLETED = "completed"
    RETRY_LIMIT = "retry_limit"
    STEP_LIMIT = "step_limit"
    AGENT_ERROR = "agent_error"


class ControlErrorCode(str, Enum):
    """乙的执行错误码（契约 2.3）：只描述动作执行，不描述任务成败。"""

    OK = "ok"
    NO_SOLUTION = "no_solution"
    TIMEOUT = "timeout"


class ActionType(str, Enum):
    """乙的四个动作原语（契约 2.2）。"""

    MOVE_TO = "move_to"
    CLOSE_GRIPPER = "close_gripper"
    LIFT = "lift"
    OPEN_GRIPPER = "open_gripper"


VALID_LABELS = {item.value for item in Label}


class AgentProtocolError(RuntimeError):
    """状态检查输出无法解析、缺字段或标签非法。

    契约 1.3 硬规则：解析失败不得当成 `success`，由 `run_episode` 终止为 `agent_error`。
    """


def make_move_to_color(color: str, approach_height_m: Optional[float] = None) -> Dict[str, Any]:
    """移动到按颜色定位的目标（color 模式，禁止读取真值位姿，用当前帧）。

    结构对齐契约 2.2：``params.target`` 承载定位模式，``approach_height_m`` 与其平级。
    """
    params: Dict[str, Any] = {"target": {"mode": "color", "color": color}}
    if approach_height_m is not None:
        params["approach_height_m"] = approach_height_m
    return {"type": ActionType.MOVE_TO.value, "params": params}


def make_move_to_pose(
    position_m: list[float],
    quaternion_wxyz: list[float],
    approach_height_m: Optional[float] = None,
) -> Dict[str, Any]:
    """移动到指定世界位姿（pose 模式）；预留接口，丙骨架默认走 color 模式。"""
    params: Dict[str, Any] = {
        "target": {"mode": "pose", "position_m": position_m, "quaternion_wxyz": quaternion_wxyz}
    }
    if approach_height_m is not None:
        params["approach_height_m"] = approach_height_m
    return {"type": ActionType.MOVE_TO.value, "params": params}


def make_close_gripper() -> Dict[str, Any]:
    return {"type": ActionType.CLOSE_GRIPPER.value}


def make_lift(height_m: float = 0.05) -> Dict[str, Any]:
    return {"type": ActionType.LIFT.value, "params": {"height_m": height_m}}


def make_open_gripper() -> Dict[str, Any]:
    return {"type": ActionType.OPEN_GRIPPER.value}


@dataclass
class SubGoal:
    id: str
    instruction: str
    kind: str  # inspect / grasp / place
    done: bool = False
