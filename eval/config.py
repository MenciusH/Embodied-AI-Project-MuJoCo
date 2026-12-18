"""场景配置加载与启动校验（丁维护）。

校验规则来自 docs/附录-共享契约.md 第 1.1 节，并兼容甲在环境 PR 中增加的
可选实验字段。评测入口在创建运行目录、启动 Controller 之前调用这里；
配置不合法时直接失败，不能跑出一份看似正常的 15 局成绩。
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple


class ConfigError(ValueError):
    """配置不满足共享契约。"""


def _fail(path: str, message: str) -> None:
    raise ConfigError(f"{path}: {message}")


def _mapping(value: Any, path: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        _fail(path, "必须是 JSON 对象")
    return value


def _sequence(
    value: Any, path: str, *, length: Optional[int] = None
) -> Sequence[Any]:
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        _fail(path, "必须是 JSON 数组")
    if length is not None and len(value) != length:
        _fail(path, f"长度必须是 {length}")
    return value


def _required(mapping: Mapping[str, Any], key: str, path: str) -> Any:
    if key not in mapping:
        _fail(f"{path}.{key}", "缺少字段")
    return mapping[key]


def _int(value: Any, path: str, *, minimum: Optional[int] = None) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        _fail(path, "必须是整数")
    if minimum is not None and value < minimum:
        _fail(path, f"必须 >= {minimum}")
    return value


def _number(
    value: Any,
    path: str,
    *,
    positive: bool = False,
    nonnegative: bool = False,
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _fail(path, "必须是数")
    number = float(value)
    if not math.isfinite(number):
        _fail(path, "必须是有限数")
    if positive and number <= 0:
        _fail(path, "必须 > 0")
    if nonnegative and number < 0:
        _fail(path, "必须 >= 0")
    return number


def _string(value: Any, path: str, *, nonempty: bool = True) -> str:
    if not isinstance(value, str):
        _fail(path, "必须是字符串")
    if nonempty and not value.strip():
        _fail(path, "不能为空")
    return value


def _bool(value: Any, path: str) -> bool:
    if not isinstance(value, bool):
        _fail(path, "必须是布尔值")
    return value


def _range(value: Any, path: str) -> Tuple[float, float]:
    values = _sequence(value, path, length=2)
    lo = _number(values[0], f"{path}[0]")
    hi = _number(values[1], f"{path}[1]")
    if lo > hi:
        _fail(path, "下界不能大于上界")
    return lo, hi


def _validate_initial_region(value: Any, path: str) -> bool:
    region = _mapping(value, path)
    nonzero = False
    for axis in ("x", "y", "yaw"):
        lo, hi = _range(_required(region, axis, path), f"{path}.{axis}")
        nonzero = nonzero or hi > lo
    return nonzero


def _validate_objects(objects: List[Any], path: str) -> Tuple[set, bool]:
    seen_ids = set()
    roles = set()
    has_material_range = False
    for index, raw in enumerate(objects):
        where = f"{path}[{index}]"
        obj = _mapping(raw, where)
        object_id = _string(_required(obj, "id", where), f"{where}.id")
        if object_id in seen_ids:
            _fail(f"{where}.id", f"重复的物体 id: {object_id}")
        seen_ids.add(object_id)
        role = _string(_required(obj, "role", where), f"{where}.role")
        if role not in ("target", "distractor", "container"):
            _fail(f"{where}.role", "必须是 target / distractor / container")
        roles.add(role)
        _string(_required(obj, "color", where), f"{where}.color")
        size = _sequence(_required(obj, "size_m", where), f"{where}.size_m", length=3)
        for axis, value in enumerate(size):
            _number(value, f"{where}.size_m[{axis}]", positive=True)
        _number(_required(obj, "mass_kg", where), f"{where}.mass_kg", positive=True)
        _number(
            _required(obj, "friction", where), f"{where}.friction", nonnegative=True
        )

        if "initial_region" in obj:
            if _validate_initial_region(
                obj["initial_region"], f"{where}.initial_region"
            ):
                has_material_range = True
        elif role in ("target", "distractor"):
            _fail(f"{where}.initial_region", "可移动物体必须提供")

        if "fixed_xy_m" in obj:
            fixed = _sequence(obj["fixed_xy_m"], f"{where}.fixed_xy_m", length=2)
            for axis, value in enumerate(fixed):
                _number(value, f"{where}.fixed_xy_m[{axis}]")

        if role == "container":
            position = _sequence(
                _required(obj, "position_m", where), f"{where}.position_m", length=3
            )
            for axis, value in enumerate(position):
                _number(value, f"{where}.position_m[{axis}]")
            inner = _sequence(
                _required(obj, "inner_size_m", where),
                f"{where}.inner_size_m",
                length=3,
            )
            for axis, value in enumerate(inner):
                inner_value = _number(
                    value, f"{where}.inner_size_m[{axis}]", positive=True
                )
                outer_value = float(size[axis])
                if inner_value >= outer_value:
                    _fail(
                        f"{where}.inner_size_m[{axis}]",
                        f"必须小于外尺寸 {outer_value}",
                    )

    if len(objects) < 3:
        _fail(path, "至少需要 3 个物体")
    missing_roles = {"target", "container", "distractor"} - roles
    if missing_roles:
        _fail(path, "缺少角色: " + ", ".join(sorted(missing_roles)))
    if not has_material_range:
        _fail("$.objects", "至少一个可移动物体的 initial_region 要有非零范围")
    return seen_ids, bool(roles)


def _validate_cameras(cameras: Mapping[str, Any]) -> None:
    for name in ("global", "wrist"):
        where = f"$.cameras.{name}"
        spec = _mapping(_required(cameras, name, "$.cameras"), where)
        resolution = _sequence(
            _required(spec, "resolution", where), f"{where}.resolution", length=2
        )
        for axis, value in enumerate(resolution):
            _int(value, f"{where}.resolution[{axis}]", minimum=1)

        intrinsics = _mapping(
            _required(spec, "intrinsics", where), f"{where}.intrinsics"
        )
        for key in ("fx", "fy"):
            _number(
                _required(intrinsics, key, f"{where}.intrinsics"),
                f"{where}.intrinsics.{key}",
                positive=True,
            )
        for key in ("cx", "cy"):
            _number(
                _required(intrinsics, key, f"{where}.intrinsics"),
                f"{where}.intrinsics.{key}",
            )

        extrinsics = _mapping(
            _required(spec, "extrinsics", where), f"{where}.extrinsics"
        )
        _string(
            _required(extrinsics, "parent_frame", f"{where}.extrinsics"),
            f"{where}.extrinsics.parent_frame",
        )
        position = _sequence(
            _required(extrinsics, "position_m", f"{where}.extrinsics"),
            f"{where}.extrinsics.position_m",
            length=3,
        )
        for axis, value in enumerate(position):
            _number(value, f"{where}.extrinsics.position_m[{axis}]")
        quaternion = _sequence(
            _required(extrinsics, "quaternion_wxyz", f"{where}.extrinsics"),
            f"{where}.extrinsics.quaternion_wxyz",
            length=4,
        )
        for axis, value in enumerate(quaternion):
            _number(value, f"{where}.extrinsics.quaternion_wxyz[{axis}]")

        modalities = _sequence(
            _required(spec, "modalities", where), f"{where}.modalities"
        )
        if not modalities:
            _fail(f"{where}.modalities", "不能为空")
        for index, value in enumerate(modalities):
            _string(value, f"{where}.modalities[{index}]")
        if "rgb" not in modalities:
            _fail(f"{where}.modalities", "必须包含 rgb")
        if name == "wrist" and "depth" not in modalities:
            _fail(f"{where}.modalities", "腕部相机必须包含 depth")


def _validate_randomization(
    randomization: Mapping[str, Any], global_height: int
) -> None:
    where = "$.randomization"

    if "friction" in randomization:
        lo, _ = _range(randomization["friction"], f"{where}.friction")
        if lo < 0:
            _fail(f"{where}.friction", "下界不能为负")
    if "mass_scale" in randomization:
        lo, _ = _range(randomization["mass_scale"], f"{where}.mass_scale")
        if lo <= 0:
            _fail(f"{where}.mass_scale", "质量倍率必须 > 0")
    if "layout" in randomization:
        layout = _string(randomization["layout"], f"{where}.layout")
        if layout not in ("random", "fixed"):
            _fail(f"{where}.layout", "必须是 random / fixed")
    enabled = False
    if "physics_enabled" in randomization:
        enabled = _bool(randomization["physics_enabled"], f"{where}.physics_enabled")
    if "physics_only" in randomization:
        only = _string(randomization["physics_only"], f"{where}.physics_only")
        if only not in ("mass", "friction"):
            _fail(f"{where}.physics_only", "必须是 mass / friction")
        if enabled:
            _fail(
                f"{where}.physics_only",
                "不能与 physics_enabled=true 同时启用",
            )

    if "global_mask_rows" in randomization:
        rows = _sequence(
            randomization["global_mask_rows"], f"{where}.global_mask_rows", length=2
        )
        start = _int(rows[0], f"{where}.global_mask_rows[0]", minimum=0)
        stop = _int(rows[1], f"{where}.global_mask_rows[1]", minimum=0)
        if not start < stop <= global_height:
            _fail(
                f"{where}.global_mask_rows",
                f"必须满足 0 <= start < stop <= {global_height}",
            )
    if "grasp_offset_m" in randomization:
        _number(
            randomization["grasp_offset_m"],
            f"{where}.grasp_offset_m",
            nonnegative=True,
        )


def validate_config(config: Any) -> None:
    """按共享契约校验配置，失败时抛出 ConfigError。"""

    cfg = _mapping(config, "$")
    if cfg.get("schema_version") != "1.0":
        _fail("$.schema_version", "必须是 \"1.0\"")
    if "seed" in cfg:
        _int(cfg["seed"], "$.seed", minimum=0)

    task = _mapping(_required(cfg, "task", "$"), "$.task")
    _string(_required(task, "instruction", "$.task"), "$.task.instruction")
    target_id = _string(
        _required(task, "target_id", "$.task"), "$.task.target_id"
    )
    place_id = _string(_required(task, "place_id", "$.task"), "$.task.place_id")
    _int(_required(task, "min_steps", "$.task"), "$.task.min_steps", minimum=3)

    objects = _sequence(_required(cfg, "objects", "$"), "$.objects")
    if not objects:
        _fail("$.objects", "不能为空")
    seen_ids, _ = _validate_objects(list(objects), "$.objects")
    roles = {
        obj["id"]: obj["role"]
        for obj in objects
        if isinstance(obj, Mapping) and "id" in obj and "role" in obj
    }
    if target_id not in seen_ids:
        _fail("$.task.target_id", f"找不到物体 {target_id!r}")
    if place_id not in seen_ids:
        _fail("$.task.place_id", f"找不到物体 {place_id!r}")
    if roles.get(target_id) != "target":
        _fail("$.task.target_id", f"{target_id!r} 的角色必须是 target")
    if roles.get(place_id) != "container":
        _fail("$.task.place_id", f"{place_id!r} 的角色必须是 container")

    cameras = _mapping(_required(cfg, "cameras", "$"), "$.cameras")
    _validate_cameras(cameras)
    global_height = int(cameras["global"]["resolution"][1])

    randomization = cfg.get("randomization", {})
    _validate_randomization(
        _mapping(randomization, "$.randomization"), global_height
    )

    judge = _mapping(_required(cfg, "judge", "$"), "$.judge")
    _number(
        _required(judge, "lift_height_m", "$.judge"),
        "$.judge.lift_height_m",
        positive=True,
    )
    _number(
        _required(judge, "place_tolerance_m", "$.judge"),
        "$.judge.place_tolerance_m",
        nonnegative=True,
    )

    limits = _mapping(_required(cfg, "limits", "$"), "$.limits")
    _int(
        _required(limits, "max_total_steps", "$.limits"),
        "$.limits.max_total_steps",
        minimum=1,
    )
    _int(
        _required(limits, "max_retries_per_subgoal", "$.limits"),
        "$.limits.max_retries_per_subgoal",
        minimum=0,
    )
    _number(
        _required(limits, "step_timeout_s", "$.limits"),
        "$.limits.step_timeout_s",
        positive=True,
    )


def load_config(path: Any) -> Dict[str, Any]:
    """读取 UTF-8 配置并校验；返回配置字典。"""

    config_path = Path(path)
    try:
        text = config_path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise ConfigError(f"无法读取配置文件 {config_path}: {exc}") from exc
    try:
        config = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"{config_path} 不是有效 JSON: {exc}") from exc
    validate_config(config)
    return config


def effective_config(config: Mapping[str, Any], base_seed: int) -> Dict[str, Any]:
    """复制配置并写入本次实际使用的基准 seed。"""

    if not isinstance(base_seed, int) or isinstance(base_seed, bool) or base_seed < 0:
        raise ConfigError("基准 seed 必须是 >= 0 的整数")
    result = copy.deepcopy(dict(config))
    result["seed"] = base_seed
    validate_config(result)
    return result


def snapshot_bytes(config: Mapping[str, Any]) -> bytes:
    """生成 config.json 的稳定字节表示；哈希与落盘内容使用同一份字节。"""

    text = json.dumps(
        dict(config), ensure_ascii=False, indent=2, sort_keys=True
    ) + "\n"
    return text.encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
