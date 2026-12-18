"""RGB-D 视觉目标定位（乙）。

只读取最新相机 RGB/Depth 画面、相机内参、机器人正向运动学给出的相机外参，
以及配置中的静态物体规格；不读取物体运行时真值位姿或调用 env.judge。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

import cv2
import numpy as np

# OpenCV HSV 范围：H in [0, 179], S in [0, 255], V in [0, 255]
# 对应 env/scene.py 中的红、绿、黄、蓝四种高饱和度物体颜色
COLOR_HSV_RANGES: Dict[str, Tuple[Tuple[Tuple[int, int, int], Tuple[int, int, int]], ...]] = {
    "red": (
        ((0, 90, 50), (10, 255, 255)),
        ((168, 90, 50), (179, 255, 255)),
    ),
    "green": (
        ((42, 70, 45), (92, 255, 255)),
    ),
    "yellow": (
        ((15, 90, 70), (38, 255, 255)),
    ),
    "blue": (
        ((95, 75, 55), (132, 255, 255)),
    ),
}

SUPPORTED_COLORS = frozenset(COLOR_HSV_RANGES.keys())


@dataclass(frozen=True)
class VisionEstimate:
    """单次颜色视觉定位的结果。"""

    position_m: np.ndarray
    camera: str
    pixel_count: int
    z_top_m: float
    is_container: bool
    clipped_ratio: float


def color_mask(rgb: np.ndarray, color: str) -> np.ndarray:
    """按颜色名称在 RGB 图像中分割前景二值掩码（uint8，0 或 255）。"""
    key = color.lower()
    if key not in COLOR_HSV_RANGES:
        raise ValueError(f"不支持的颜色: {color!r}，可选 {sorted(SUPPORTED_COLORS)}")
    if rgb.ndim != 3 or rgb.shape[2] != 3:
        raise ValueError(f"RGB 图像形状必须为 (H, W, 3)，得到 {rgb.shape}")
    hsv = cv2.cvtColor(np.ascontiguousarray(rgb, dtype=np.uint8), cv2.COLOR_RGB2HSV)
    mask = np.zeros(rgb.shape[:2], dtype=np.uint8)
    for lower, upper in COLOR_HSV_RANGES[key]:
        part = cv2.inRange(hsv, np.array(lower, dtype=np.uint8), np.array(upper, dtype=np.uint8))
        mask = cv2.bitwise_or(mask, part)
    kernel = np.ones((3, 3), dtype=np.uint8)
    opened = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    # 极小物体在远景中可能被开运算抹掉，此时退回未开运算的原始掩码
    return opened if int(np.count_nonzero(opened)) >= 10 else mask


def backproject_pixels(
    u: np.ndarray,
    v: np.ndarray,
    depth_m: np.ndarray,
    intrinsics: Mapping[str, float],
    cam_xpos: np.ndarray,
    cam_xmat: np.ndarray,
) -> np.ndarray:
    """按 MuJoCo 相机几何（光轴局部 -Z，图像向下局部 -Y）反投影像素到世界坐标。

    与 env/check_cameras.py 校验过的投影关系保持完全一致。
    """
    fx = float(intrinsics["fx"])
    fy = float(intrinsics["fy"])
    cx = float(intrinsics["cx"])
    cy = float(intrinsics["cy"])
    rot = np.asarray(cam_xmat, dtype=np.float64).reshape(3, 3)
    origin = np.asarray(cam_xpos, dtype=np.float64).reshape(3)

    u_f = np.asarray(u, dtype=np.float64)
    v_f = np.asarray(v, dtype=np.float64)
    d_f = np.asarray(depth_m, dtype=np.float64)

    ray_cam = np.stack(
        [
            (u_f + 0.5 - cx) / fx,
            (cy - v_f - 0.5) / fy,
            -np.ones_like(u_f, dtype=np.float64),
        ],
        axis=-1,
    )
    ray_world = ray_cam @ rot.T
    return origin[None, :] + d_f[:, None] * ray_world


def _object_spec_for_color(config: Mapping[str, Any], color: str) -> Tuple[bool, float]:
    """从静态配置中查找颜色对应的角色（是否容器）及标称高度（米）。"""
    key = color.lower()
    for obj in config.get("objects", ()):
        if str(obj.get("color", "")).lower() == key:
            is_container = obj.get("role") == "container" or obj.get("kind") == "box"
            size = obj.get("size_m")
            height = float(size[2]) if size and len(size) == 3 else (0.06 if is_container else 0.04)
            return is_container, height
    return (key == "blue"), (0.06 if key == "blue" else 0.04)


def detect_color_in_camera(
    rgb: np.ndarray,
    depth_m: np.ndarray,
    color: str,
    intrinsics: Mapping[str, float],
    cam_xpos: np.ndarray,
    cam_xmat: np.ndarray,
    *,
    camera_name: str,
    is_container: bool = False,
    nominal_height_m: float = 0.04,
    min_pixels: int = 12,
    depth_min_m: float = 0.02,
    depth_max_m: float = 4.0,
) -> Optional[VisionEstimate]:
    """在单台相机的 RGB-D 画面中定位指定颜色物体的三维抓取/放置点。"""
    if depth_m.shape[:2] != rgb.shape[:2]:
        raise ValueError(f"深度图 {depth_m.shape} 与 RGB {rgb.shape} 分辨率不一致")

    raw_mask = color_mask(rgb, color)
    valid_depth = np.isfinite(depth_m) & (depth_m > depth_min_m) & (depth_m < depth_max_m)
    valid_mask = (raw_mask > 0) & valid_depth
    if int(np.count_nonzero(valid_mask)) < min_pixels:
        return None

    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(
        valid_mask.astype(np.uint8), connectivity=8
    )
    if num_labels <= 1:
        return None

    areas = stats[1:, cv2.CC_STAT_AREA]
    best_idx = int(np.argmax(areas)) + 1
    pixel_count = int(stats[best_idx, cv2.CC_STAT_AREA])
    if pixel_count < min_pixels:
        return None

    comp = labels == best_idx
    x0 = int(stats[best_idx, cv2.CC_STAT_LEFT])
    y0 = int(stats[best_idx, cv2.CC_STAT_TOP])
    bw = int(stats[best_idx, cv2.CC_STAT_WIDTH])
    bh = int(stats[best_idx, cv2.CC_STAT_HEIGHT])
    h_img, w_img = rgb.shape[:2]

    pad_y0 = max(0, y0 - 2)
    pad_y1 = min(h_img, y0 + bh + 2)
    pad_x0 = max(0, x0 - 2)
    pad_x1 = min(w_img, x0 + bw + 2)
    zero_depth_nearby = float(np.mean(~valid_depth[pad_y0:pad_y1, pad_x0:pad_x1]))
    touch_border = (
        int(x0 <= 1)
        + int(y0 <= 1)
        + int(x0 + bw >= w_img - 1)
        + int(y0 + bh >= h_img - 1)
    )
    clipped_ratio = min(1.0, zero_depth_nearby + 0.25 * touch_border)

    vs, us = np.nonzero(comp)
    ds = depth_m[vs, us]
    pts = backproject_pixels(us, vs, ds, intrinsics, cam_xpos, cam_xmat)

    z_vals = pts[:, 2]
    z_top = float(np.percentile(z_vals, 98))

    if is_container:
        x_lo, x_hi = np.percentile(pts[:, 0], [3, 97])
        y_lo, y_hi = np.percentile(pts[:, 1], [3, 97])
        cx_w = 0.5 * float(x_lo + x_hi)
        cy_w = 0.5 * float(y_lo + y_hi)
        cz_w = z_top + 0.075
    else:
        top_sel = z_vals >= (z_top - 0.005)
        ref_pts = pts[top_sel] if int(np.count_nonzero(top_sel)) >= 8 else pts
        x_lo, x_hi = np.percentile(ref_pts[:, 0], [5, 95])
        y_lo, y_hi = np.percentile(ref_pts[:, 1], [5, 95])
        cx_w = 0.5 * float(x_lo + x_hi)
        cy_w = 0.5 * float(y_lo + y_hi)
        cz_w = z_top - 0.375 * nominal_height_m

    return VisionEstimate(
        position_m=np.array([cx_w, cy_w, cz_w], dtype=np.float64),
        camera=camera_name,
        pixel_count=pixel_count,
        z_top_m=z_top,
        is_container=is_container,
        clipped_ratio=clipped_ratio,
    )


def estimate_color_target(
    env: Any,
    color: str,
    config: Mapping[str, Any],
    cameras: Sequence[str] = ("wrist", "global"),
) -> Optional[VisionEstimate]:
    """融合可用 RGB-D 相机估计指定颜色物体的世界坐标抓取/放置点。"""
    is_container, nominal_height_m = _object_spec_for_color(config, color)
    cam_specs = config.get("cameras", {})
    cam_name_map = getattr(env, "cameras", {"global": "agentview", "wrist": "robot0_eye_in_hand"})

    candidates: list[VisionEstimate] = []
    for logical in cameras:
        spec = cam_specs.get(logical)
        if not spec:
            continue
        modalities = spec.get("modalities", ())
        if "rgb" not in modalities or "depth" not in modalities:
            continue
        rgb = env.render(logical, depth=False)
        depth_m = env.render(logical, depth=True)
        mj_cam = env.data.camera(cam_name_map[logical])
        est = detect_color_in_camera(
            rgb,
            depth_m,
            color,
            spec["intrinsics"],
            mj_cam.xpos.copy(),
            mj_cam.xmat.copy(),
            camera_name=logical,
            is_container=is_container,
            nominal_height_m=nominal_height_m,
        )
        if est is not None:
            candidates.append(est)

    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]

    def _score(est: VisionEstimate) -> float:
        score = float(min(est.pixel_count, 1600)) / 400.0
        score -= 10.0 * est.clipped_ratio
        if is_container and est.camera == "global":
            score += 4.0
        elif (not is_container) and est.camera == "wrist" and est.pixel_count >= 20:
            score += 5.0
        return score

    return max(candidates, key=_score)
