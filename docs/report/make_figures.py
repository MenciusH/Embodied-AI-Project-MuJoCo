#!/usr/bin/env python3
"""Build the report figures from the frozen logs in logs/final/.

Requires matplotlib, numpy and Pillow (all in requirements.txt).
Run from the repository root:  python docs/report/make_figures.py
"""

from __future__ import annotations

import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.font_manager import FontProperties
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[2]
FINAL = ROOT / "logs" / "final"
OUT = ROOT / "docs" / "report" / "figures"
OUT.mkdir(parents=True, exist_ok=True)

FONT_MEDIUM = "/System/Library/Fonts/STHeiti Medium.ttc"
FONT_LIGHT = "/System/Library/Fonts/STHeiti Light.ttc"
matplotlib.rcParams["font.family"] = "sans-serif"
matplotlib.rcParams["font.sans-serif"] = ["Heiti TC"]

INK = "#243040"
MUTED = "#526174"
BLUE = "#2F6FA8"
PURPLE = "#7251A5"
GREEN = "#2F7B52"
ORANGE = "#B76622"
PALE_BLUE = "#EAF2FB"
PALE_PURPLE = "#F1ECFA"
PALE_GREEN = "#EAF5EE"
PALE_ORANGE = "#FFF3E4"
PALE_YELLOW = "#FFF8DE"
PALE_GRAY = "#F3F5F8"
LINE = "#8793A3"


def fp(size: float, bold: bool = False) -> FontProperties:
    return FontProperties(fname=FONT_MEDIUM if bold else FONT_LIGHT, size=size)


def add_box(
    ax,
    x: float,
    y: float,
    w: float,
    h: float,
    title: str,
    body: str = "",
    *,
    face: str = PALE_GRAY,
    title_color: str = INK,
    title_size: float = 13.0,
    body_size: float = 11.1,
    edge: str | None = None,
) -> None:
    edge = edge or title_color
    box = FancyBboxPatch(
        (x, y),
        w,
        h,
        boxstyle="round,pad=0.04,rounding_size=0.16",
        linewidth=1.25,
        edgecolor=edge,
        facecolor=face,
        zorder=2,
    )
    ax.add_patch(box)
    if body:
        ax.text(
            x + w / 2,
            y + h - 0.25,
            title,
            ha="center",
            va="top",
            color=title_color,
            fontproperties=fp(title_size, True),
            zorder=3,
        )
        ax.text(
            x + w / 2,
            y + (h - 0.48) / 2 - 0.06,
            body,
            ha="center",
            va="center",
            color=INK,
            fontproperties=fp(body_size),
            linespacing=1.32,
            zorder=3,
        )
    else:
        ax.text(
            x + w / 2,
            y + h / 2,
            title,
            ha="center",
            va="center",
            color=title_color,
            fontproperties=fp(title_size, True),
            linespacing=1.3,
            zorder=3,
        )


def arrow(
    ax,
    start: tuple[float, float],
    end: tuple[float, float],
    *,
    color: str = LINE,
    style: str = "-|>",
    lw: float = 1.9,
    dashed: bool = False,
    rad: float = 0.0,
    zorder: float = 1.2,
) -> None:
    patch = FancyArrowPatch(
        start,
        end,
        arrowstyle=style,
        mutation_scale=18,
        linewidth=lw,
        color=color,
        linestyle=(0, (4, 3)) if dashed else "solid",
        connectionstyle=f"arc3,rad={rad}",
        shrinkA=0,
        shrinkB=0,
        zorder=zorder,
    )
    ax.add_patch(patch)


def arrow_label(
    ax,
    x: float,
    y: float,
    text: str,
    *,
    size: float = 9.6,
    color: str = MUTED,
    ha: str = "center",
) -> None:
    ax.text(
        x,
        y,
        text,
        ha=ha,
        va="center",
        color=color,
        fontproperties=fp(size),
        linespacing=1.2,
        bbox={"facecolor": "white", "edgecolor": "none", "pad": 1.2, "alpha": 0.96},
        zorder=5,
    )


def make_architecture() -> None:
    fig, ax = plt.subplots(figsize=(11.2, 6.8))
    ax.set_xlim(0, 16.1)
    ax.set_ylim(0, 8.6)
    ax.axis("off")

    add_box(ax, 0.25, 6.3, 2.85, 1.55, "任务指令", "把红色方块\n放进蓝色盒子", face=PALE_GRAY)
    add_box(
        ax,
        4.05,
        6.12,
        4.9,
        1.92,
        "丙 · 高层闭环",
        "三段子目标 inspect → grasp → place\n状态机 · 重试守卫 · 恢复调度",
        face=PALE_PURPLE,
        title_color=PURPLE,
        title_size=13.4,
    )
    add_box(
        ax,
        10.05,
        6.12,
        5.8,
        1.92,
        "VLM 状态复核",
        "最新 global + wrist 画面 · 上步动作与执行结果\n输出 label / confidence / reason",
        face=PALE_BLUE,
        title_color=BLUE,
        title_size=13.4,
    )
    add_box(
        ax,
        4.05,
        3.55,
        4.9,
        1.82,
        "乙 · 底层控制",
        "RGB-D 视觉定位 → OSC 姿态原语\nmove_to · close · lift · open",
        face=PALE_GREEN,
        title_color=GREEN,
        title_size=13.4,
    )
    add_box(
        ax,
        10.05,
        3.55,
        5.8,
        1.82,
        "甲 · MuJoCo / LIBERO 场景",
        "Panda · 红目标块 / 绿干扰块 / 蓝盒\n随机布局 · 全局与腕部 RGB-D 相机",
        face=PALE_ORANGE,
        title_color=ORANGE,
        title_size=13.4,
    )
    add_box(
        ax,
        4.05,
        0.85,
        4.9,
        1.78,
        "丁 · 自动评测（外层循环）",
        "seed 0–14 · reset → run_episode → judge\n统一事件日志 · metrics · compare",
        face=PALE_BLUE,
        title_color=BLUE,
        title_size=13.4,
    )
    add_box(
        ax,
        10.05,
        0.85,
        5.8,
        1.78,
        "甲 · 终态判定 judge",
        "仅局末读取真值快照 · 不回馈控制\nplaced 100 / lifted 50 / none 0",
        face=PALE_YELLOW,
        title_color="#8A6813",
        title_size=13.4,
    )
    add_box(
        ax,
        0.25,
        0.85,
        3.25,
        2.05,
        "信息边界",
        "丙：只看最新画面与执行结果\n乙：不读目标真值\n成绩只由丁调用 judge 认定",
        face=PALE_GRAY,
        title_color=MUTED,
        title_size=12.2,
        body_size=10.2,
    )

    # Task and the VLM query loop.
    arrow(ax, (3.1, 7.08), (4.05, 7.08), color=LINE)
    arrow(ax, (8.95, 7.35), (10.05, 7.35), color=BLUE, style="<|-|>")
    arrow_label(ax, 9.5, 7.62, "每步", size=9.2, color=BLUE)

    # Agent -> Control -> Env and return feedback.
    arrow(ax, (5.75, 6.12), (5.75, 5.37), color=PURPLE)
    arrow_label(ax, 6.72, 5.77, "动作原语", color=PURPLE)
    arrow(ax, (8.95, 4.5), (10.05, 4.5), color=GREEN)
    arrow_label(ax, 9.5, 4.83, "env.step", color=GREEN)
    arrow(ax, (10.05, 3.95), (8.95, 3.95), color=ORANGE)
    arrow_label(ax, 9.5, 3.62, "RGB-D\n图像", color=ORANGE, size=9.2)
    arrow(ax, (7.75, 5.37), (7.75, 6.12), color=PURPLE)
    arrow_label(ax, 7.75, 5.76, "最新双图 +\nexecution", color=PURPLE, size=9.0)

    # Terminal scoring is outside the control loop.
    arrow(ax, (12.95, 3.55), (12.95, 2.63), color="#8A6813")
    arrow_label(ax, 13.0, 3.1, "终态快照", color="#8A6813")
    arrow(ax, (10.05, 1.65), (8.95, 1.65), color="#8A6813")
    arrow_label(ax, 9.5, 1.98, "verdict\n分数", color="#8A6813", size=9.2)
    arrow(ax, (8.2, 2.63), (11.2, 3.55), color=BLUE, dashed=True, lw=1.5)
    arrow_label(ax, 8.5, 3.08, "外层驱动 reset(seed)", color=BLUE, size=9.2)

    fig.subplots_adjust(left=0.01, right=0.99, top=0.99, bottom=0.01)
    fig.savefig(OUT / "fig1_architecture.png", dpi=220, facecolor="white")
    plt.close(fig)


def make_state_machine() -> None:
    fig, ax = plt.subplots(figsize=(11.2, 6.3))
    ax.set_xlim(0, 18)
    ax.set_ylim(0, 9.2)
    ax.axis("off")

    add_box(ax, 0.25, 5.9, 3.05, 1.65, "inspect 初检", "记录初始画面标签\n不参与成功门控", face=PALE_GRAY)
    add_box(
        ax,
        4.35,
        5.72,
        4.95,
        1.98,
        "执行当前子目标",
        "grasp：move_to → close_gripper → lift\nplace：move_to → open_gripper",
        face=PALE_PURPLE,
        title_color=PURPLE,
    )
    add_box(
        ax,
        10.25,
        5.72,
        3.55,
        1.98,
        "VLM 状态检查",
        "最新 global + wrist\nlabel ∈ 四类标签",
        face=PALE_BLUE,
        title_color=BLUE,
    )
    add_box(
        ax,
        14.5,
        5.72,
        3.25,
        1.98,
        "success",
        "进入下一子目标\n三者完成 → completed",
        face=PALE_YELLOW,
        title_color="#8A6813",
    )
    add_box(
        ax,
        4.55,
        2.18,
        6.4,
        1.75,
        "恢复序列",
        "open_gripper → lift(0.08) → move_to(target)",
        face=PALE_ORANGE,
        title_color=ORANGE,
    )
    add_box(
        ax,
        0.25,
        0.3,
        17.5,
        0.92,
        "",
        "守卫：每子目标最多 2 次恢复（attempt+1）  |  全局最多 240 个控制步  |  缺画面 / 非法标签 / 解析错误 → agent_error",
        face=PALE_GRAY,
        title_color=MUTED,
        body_size=11.4,
    )

    arrow(ax, (3.3, 6.75), (4.35, 6.75), color=LINE)
    arrow(ax, (9.3, 6.75), (10.25, 6.75), color=LINE)
    arrow(ax, (13.8, 6.75), (14.5, 6.75), color=GREEN)

    # The two triggers that enter recovery.
    arrow(ax, (7.0, 5.72), (7.0, 3.93), color=ORANGE, lw=1.8)
    arrow_label(ax, 7.0, 4.7, "no_solution / timeout（乙）", color=ORANGE, size=9.7)
    arrow(ax, (11.7, 5.72), (10.7, 3.93), color=ORANGE, lw=1.8)
    arrow_label(
        ax,
        12.75,
        4.55,
        "empty_grasp / wrong_object / offset",
        color=ORANGE,
        size=9.3,
    )
    arrow(ax, (5.75, 3.93), (5.75, 5.72), color=ORANGE, lw=1.8)
    arrow_label(ax, 4.58, 4.55, "同一子目标重试\nattempt+1", color=ORANGE, size=9.5)

    # Notes that make the two initial/runtime labels explicit.
    ax.text(
        1.77,
        5.65,
        "日志 step 0 的 empty_grasp\n只是初检标签，不触发恢复",
        ha="center",
        va="top",
        color=MUTED,
        fontproperties=fp(9.0),
        linespacing=1.2,
    )
    fig.subplots_adjust(left=0.01, right=0.99, top=0.99, bottom=0.01)
    fig.savefig(OUT / "fig2_recovery_state_machine.png", dpi=220, facecolor="white")
    plt.close(fig)


def make_steps_chart() -> None:
    baseline_csv = FINAL / "run_20261220_163934_formal-baseline-v2" / "metrics.csv"
    offset_csv = FINAL / "run_20261220_165350_formal-grasp-offset-v2" / "metrics.csv"

    def read(path: Path):
        with path.open(newline="", encoding="utf-8") as handle:
            return list(csv.DictReader(handle))

    rows_b = read(baseline_csv)
    rows_o = read(offset_csv)
    seeds = [int(row["seed"]) for row in rows_b]
    steps_b = np.array([int(row["steps"]) for row in rows_b])
    steps_o = np.array([int(row["steps"]) for row in rows_o])

    fig, ax = plt.subplots(figsize=(11.0, 4.6))
    x = np.arange(len(seeds))
    width = 0.37
    ax.bar(x - width / 2, steps_b, width, color="#4C78A8", label="基线（grasp_offset_m = 0.0）")
    offset_color = "#F2A541"
    bars_o = ax.bar(x + width / 2, steps_o, width, color=offset_color, label="抓取偏移（grasp_offset_m = 0.02）")

    for i in (11, 12):
        bars_o[i].set_color("#F8D08B")
        bars_o[i].set_hatch("//")
        bars_o[i].set_edgecolor("#B76622")
        bars_o[i].set_linewidth(0.8)

    mean_b = steps_b.mean()
    mean_o = steps_o.mean()
    ax.axhline(mean_b, color="#4C78A8", linestyle="--", linewidth=1.0, alpha=0.75)
    ax.axhline(mean_o, color="#B76622", linestyle="--", linewidth=1.0, alpha=0.75)
    ax.text(14.55, mean_b + 0.22, f"均值 {mean_b:.1f}", color="#4C78A8", fontsize=9.2, ha="right")
    ax.text(14.55, mean_o + 0.22, f"均值 {mean_o:.2f}", color="#B76622", fontsize=9.2, ha="right")

    ax.axvspan(10.5, 12.5, color="#F8D08B", alpha=0.12, zorder=0)
    ax.annotate(
        "seed 11、12\n未触发恢复",
        xy=(11.5, 5.4),
        xytext=(11.5, 8.1),
        ha="center",
        color="#7D4C17",
        fontsize=9.0,
        arrowprops={"arrowstyle": "-|>", "color": "#B76622", "lw": 1.0},
    )
    ax.text(
        4.1,
        11.35,
        "偏移组：12 次 empty_grasp + 1 次 no_solution → 13 次恢复均成功",
        ha="center",
        color="#7D4C17",
        fontsize=10.0,
        bbox={"facecolor": "#FFF8ED", "edgecolor": "#E8BB82", "boxstyle": "round,pad=0.35"},
    )

    ax.set_xticks(x)
    ax.set_xticklabels([str(s) for s in seeds])
    ax.set_xlabel("seed", fontproperties=fp(10.5))
    ax.set_ylabel("控制步数（control_result 次数）", fontproperties=fp(10.5))
    ax.set_ylim(0, 12.8)
    ax.set_yticks(range(0, 13, 2))
    ax.tick_params(labelsize=9.5)
    ax.grid(axis="y", color="#D9DFE6", linewidth=0.7, alpha=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.legend(loc="upper left", frameon=False, ncol=2, fontsize=9.5)

    fig.tight_layout()
    fig.savefig(OUT / "fig3_steps_by_seed.png", dpi=220, facecolor="white")
    plt.close(fig)


def make_case_contact_sheet() -> None:
    sheet_w = 1670
    margin = 26
    gap = 18
    panel_w = 520
    panel_h = 390
    title_h = 50
    label_h = 28
    row_h = title_h + label_h + panel_h + 26
    sheet_h = margin + 2 * row_h + 44
    canvas = Image.new("RGB", (sheet_w, sheet_h), "white")
    draw = ImageDraw.Draw(canvas)
    title_font = ImageFont.truetype(FONT_MEDIUM, 29)
    label_font = ImageFont.truetype(FONT_LIGHT, 20)
    small_font = ImageFont.truetype(FONT_LIGHT, 18)

    rows = [
        {
            "title": "A  抓取偏移 seed 0：真实抓空 → 恢复 → 重抓并放入成功",
            "prefix": "offset_seed0",
            "color": ORANGE,
        },
        {
            "title": "B  基线 seed 4：疑似 VLM 误报 → 触发复核 → 最终成功",
            "prefix": "baseline_seed4",
            "color": PURPLE,
        },
    ]
    labels = [
        "抬升后 · 全局相机（step 3）",
        "抬升后 · 腕部相机（step 3）",
        "恢复后 · 放入蓝盒（step 11）",
    ]
    keys = ["step003_global", "step003_wrist", "step011_global"]

    y = margin
    for row in rows:
        draw.rounded_rectangle((margin - 8, y - 5, margin + 16, y + title_h - 8), radius=4, fill=row["color"])
        draw.text((margin + 26, y), row["title"], fill=INK, font=title_font)
        y += title_h
        for j, key in enumerate(keys):
            x = margin + j * (panel_w + gap)
            draw.text((x + 4, y + 1), labels[j], fill=MUTED, font=label_font)
        y += label_h
        for j, key in enumerate(keys):
            x = margin + j * (panel_w + gap)
            src = FINAL / "keyframes" / f"{row['prefix']}_{key}.png"
            image = Image.open(src).convert("RGB").resize((panel_w, panel_h), Image.Resampling.LANCZOS)
            canvas.paste(image, (x, y))
            draw.rectangle((x, y, x + panel_w - 1, y + panel_h - 1), outline="#8A8F96", width=2)
        y += panel_h + 26

    draw.text(
        (margin, sheet_h - 38),
        "注：均取正式运行的原始 PNG；腕部原图为 320×240，为排版等比放大，未裁切、未改色。",
        fill=MUTED,
        font=small_font,
    )
    canvas.save(OUT / "fig4_case_screenshots.png", optimize=True)


if __name__ == "__main__":
    make_architecture()
    make_state_machine()
    make_steps_chart()
    make_case_contact_sheet()
    print("wrote:", ", ".join(sorted(p.name for p in OUT.glob("*.png"))))
