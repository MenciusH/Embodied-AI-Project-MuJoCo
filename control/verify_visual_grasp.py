"""乙的桌面实机 RGB-D 视觉定位、实时 3D 可视化与录屏验证脚本（需桌面 OpenGL 环境）。

用法（在项目根目录，使用纯英文路径的 .venv 运行）：
    # 1. 实时弹 MuJoCo 3D 窗口观看纯视觉抓放（支持鼠标旋转缩放）
    python -m control.verify_visual_grasp --episodes 3 --view

    # 2. 实时观看 2cm 偏抓抓空 -> 自动重新视觉定位抓起放入（并顺手录 MP4）
    python -m control.verify_visual_grasp --config configs/experiments/grasp_offset.json --episodes 2 --test-recovery --view --save-video runs/grasp_recovery_demo.mp4

    # 3. 批量 15 局无窗口快速验收
    python -m control.verify_visual_grasp --config configs/scene.json --episodes 15
"""

from __future__ import annotations

import argparse
import tempfile
import time
from pathlib import Path
from typing import Any, List, Optional

import cv2
import mujoco
import mujoco.viewer
import numpy as np

from control import Controller
from control.vision import estimate_color_target
from env.judge import judge


def _compose_dual_frame(
    global_rgb: np.ndarray, wrist_rgb: np.ndarray, caption: str
) -> np.ndarray:
    """将全局图 (640x480) 与缩放后的腕部图拼成左右双视图 BGR 帧，加状态字幕。"""
    h, w = global_rgb.shape[:2]
    wrist_resized = cv2.resize(wrist_rgb, (w, h), interpolation=cv2.INTER_NEAREST)
    panel = np.hstack([global_rgb, wrist_resized])
    bgr = cv2.cvtColor(panel, cv2.COLOR_RGB2BGR)
    cv2.rectangle(bgr, (0, 0), (bgr.shape[1], 34), (24, 24, 24), -1)
    cv2.putText(
        bgr,
        caption,
        (12, 24),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.65,
        (240, 240, 240),
        2,
        cv2.LINE_AA,
    )
    cv2.putText(bgr, "GLOBAL", (12, h - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 180), 2)
    cv2.putText(bgr, "WRIST", (w + 12, h - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 180), 2)
    return bgr


def run_verification(
    config_path: str,
    episodes: int,
    seed_start: int,
    test_recovery: bool,
    view: bool,
    save_video: Optional[str],
    slowmo: float,
) -> None:
    print(f"=== 乙视觉抓放实机验证 | config={config_path} | episodes={episodes} ===")
    print("注：定位误差统计含 debug_truth=true，仅用于离线核对视觉误差；抓放控制全程使用 mode=color。")

    loc_errors_mm: List[float] = []
    first_scores: List[int] = []
    final_scores: List[int] = []
    recovered_count = 0

    video_writer: Optional[cv2.VideoWriter] = None
    if save_video:
        out_path = Path(save_video)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        video_writer = cv2.VideoWriter(str(out_path), fourcc, 20.0, (1280, 480))

    viewer_ctx: Any = None
    status_text = ["init"]

    with tempfile.TemporaryDirectory(prefix="verify_control_") as tmp:
        ctrl = Controller(config_path)
        env = ctrl._ensure_env()
        # 隐藏碰撞代理网格，让 3D 交互窗口外观更干净
        env.model.geom_rgba[env.model.geom_group == 0, 3] = 0

        orig_step = env.step
        step_counter = [0]

        def wrapped_step(vec: np.ndarray) -> None:
            orig_step(vec)
            step_counter[0] += 1
            if viewer_ctx is not None and viewer_ctx.is_running():
                viewer_ctx.sync()
                if slowmo > 0:
                    time.sleep(slowmo)
            if video_writer is not None and step_counter[0] % 2 == 0:
                g = env.render("global", depth=False)
                w_img = env.render("wrist", depth=False)
                video_writer.write(_compose_dual_frame(g, w_img, status_text[0]))

        env.step = wrapped_step

        try:
            if view:
                viewer_ctx = mujoco.viewer.launch_passive(env.model, env.data)
                viewer_ctx.cam.lookat[:] = [-0.08, 0.05, 0.96]
                viewer_ctx.cam.distance = 1.05
                viewer_ctx.cam.azimuth = 120
                viewer_ctx.cam.elevation = -32
                viewer_ctx.sync()

            for ep in range(episodes):
                if viewer_ctx is not None and not viewer_ctx.is_running():
                    print("交互窗口已关闭，提前结束演示。")
                    break

                seed = seed_start + ep
                fdir = Path(tmp) / f"ep{ep:03d}"
                status_text[0] = f"ep={ep} seed={seed} | reset"
                ctrl.reset(seed, frame_dir=fdir)
                if viewer_ctx is not None and viewer_ctx.is_running():
                    viewer_ctx.sync()
                    time.sleep(0.3)

                est = estimate_color_target(env, "red", ctrl.config)
                true_red = env.data.body("red_cube").xpos.copy()
                if est is not None:
                    err_mm = float(np.linalg.norm(est.position_m[:2] - true_red[:2]) * 1000.0)
                    loc_errors_mm.append(err_mm)
                    cam_used = est.camera
                else:
                    err_mm = float("nan")
                    cam_used = "NONE"

                status_text[0] = f"ep={ep} seed={seed} | move_to(red) [attempt 1]"
                r1 = ctrl.step({"type": "move_to", "params": {"target": {"mode": "color", "color": "red"}}})
                status_text[0] = f"ep={ep} seed={seed} | close_gripper [attempt 1]"
                ctrl.step({"type": "close_gripper", "params": {}})
                status_text[0] = f"ep={ep} seed={seed} | lift [attempt 1]"
                ctrl.step({"type": "lift", "params": {"height_m": 0.12}})

                mid_j = judge(ctrl.get_state(), env.config)
                first_lifted = mid_j["stage"] == "lifted"

                did_recover = False
                if test_recovery and not first_lifted:
                    status_text[0] = f"ep={ep} seed={seed} | EMPTY GRASP -> RECOVER: open & re-observe"
                    ctrl.step({"type": "open_gripper", "params": {}})
                    ctrl.step(
                        {
                            "type": "move_to",
                            "params": {"target": {"mode": "pose", "position_m": [-0.20, 0.0, 1.17]}},
                        }
                    )
                    status_text[0] = f"ep={ep} seed={seed} | RECOVER: move_to(red) [attempt 2]"
                    ctrl.step({"type": "move_to", "params": {"target": {"mode": "color", "color": "red"}}})
                    status_text[0] = f"ep={ep} seed={seed} | RECOVER: close_gripper [attempt 2]"
                    ctrl.step({"type": "close_gripper", "params": {}})
                    status_text[0] = f"ep={ep} seed={seed} | RECOVER: lift [attempt 2]"
                    ctrl.step({"type": "lift", "params": {"height_m": 0.12}})
                    did_recover = True

                status_text[0] = f"ep={ep} seed={seed} | move_to(blue_box)"
                r4 = ctrl.step({"type": "move_to", "params": {"target": {"mode": "color", "color": "blue"}}})
                status_text[0] = f"ep={ep} seed={seed} | open_gripper (place)"
                r5 = ctrl.step({"type": "open_gripper", "params": {}})

                final_j = judge(ctrl.get_state(), env.config)
                status_text[0] = (
                    f"ep={ep} seed={seed} | DONE stage={final_j['stage']} score={final_j['stage_score']}"
                )
                if video_writer is not None:
                    g = env.render("global", depth=False)
                    w_img = env.render("wrist", depth=False)
                    frame = _compose_dual_frame(g, w_img, status_text[0])
                    for _ in range(15):
                        video_writer.write(frame)
                if viewer_ctx is not None and viewer_ctx.is_running():
                    viewer_ctx.sync()
                    time.sleep(0.6)

                first_scores.append(50 if first_lifted else 0)
                final_scores.append(int(final_j["stage_score"]))
                if did_recover and final_j["verdict"] == "success":
                    recovered_count += 1

                print(
                    f"ep={ep:02d} seed={seed:02d} | cam={cam_used:<6} xy_err={err_mm:5.2f}mm | "
                    f"first_lift={int(first_lifted)} recover={int(did_recover)} | "
                    f"final={final_j['stage']:<6} score={final_j['stage_score']:3d} "
                    f"codes=({r1['error_code']},{r4['error_code']},{r5['error_code']})"
                )
        finally:
            env.step = orig_step
            if viewer_ctx is not None:
                viewer_ctx.close()
            if video_writer is not None:
                video_writer.release()
                print(f"双相机演示视频已保存：{save_video}")
            ctrl.close()

    valid_errs = [e for e in loc_errors_mm if np.isfinite(e)]
    success_rate = sum(1 for s in final_scores if s == 100) / max(1, len(final_scores))
    print("\n=== 汇总 ===")
    if valid_errs:
        print(
            f"视觉水平定位误差：mean={np.mean(valid_errs):.2f} mm, "
            f"max={np.max(valid_errs):.2f} mm ({len(valid_errs)}/{len(final_scores)} 局检出)"
        )
    print(
        f"最终成功率：{success_rate * 100:.1f}% ({sum(s == 100 for s in final_scores)}/{len(final_scores)})，"
        f"平均阶段分：{np.mean(final_scores):.1f}"
    )
    if test_recovery:
        print(f"首抓未抓起局数：{sum(s == 0 for s in first_scores)}，恢复后放入成功：{recovered_count}")


def main() -> None:
    parser = argparse.ArgumentParser(description="乙模块桌面 RGB-D 视觉定位、3D 实时可视化与录屏验证")
    parser.add_argument("--config", default="configs/scene.json")
    parser.add_argument("--episodes", type=int, default=15)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--test-recovery", action="store_true")
    parser.add_argument("--view", action="store_true", help="打开 MuJoCo 实时 3D 交互窗口")
    parser.add_argument("--save-video", default=None, help="保存全局+腕部双视图 MP4 路径")
    parser.add_argument("--slowmo", type=float, default=0.015, help="--view 模式下每低层步延迟（秒）")
    args = parser.parse_args()
    run_verification(
        args.config,
        args.episodes,
        args.seed,
        args.test_recovery,
        args.view,
        args.save_video,
        args.slowmo,
    )


if __name__ == "__main__":
    main()
