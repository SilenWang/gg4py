"""SIL-1230 · B3-SIGNIF：2 例显著性标注（SIL-1196 行 10、84）。

| 行号 | 函数 | 原例 | 形态 |
| ---: | --- | --- | --- |
| 10 | `plot_10()` | Violin plot with ggstatsplot | 小提琴 + 箱线 + 散点 + 3 括号 |
| 84 | `plot_84()` | Add statistical details with ggstatsplot | 柱 + 误差棒 + 3 括号（含 p 文字） |

两例都只画**标注**：p 值、检验、多重比较都不在范围内（计划 §6.9 的注意项）。
括号走 `ggcore.geom.signif.annotate_signif()`——3 段现有 `segment` + 1 个现有
`text` 节点，不新增 IR 图元、不改渲染器；`*` / `**` / `***` / `ns` / `p = …` 的
映射写在本文件（调用方）里，内核不按 p 改文案。

**T1 口径**：参考不是 R 的 ggstatsplot，而是同一张图用核心
`geom_segment` + `annotate()` 手写（`tests/test_geom_signif.py` 里逐字节比 SVG /
IR）。本文件的 `--check` 复跑的是几何腿：按真实面板几何把括号端点投到 pt，
与 IR 的 `segments` 缓冲逐点比，门槛 0.1 pt；另加「3 段顺序 / 文字就是调用方给
的字串 / 单图 IR ≤ 512 KiB / 同进程两次构建 sha256 一致」。

```
pixi run examples:sil1209:signif          # 逐例写 out/<行号>-<slug>.{svg,png}
pixi run examples:sil1209:signif:check    # 几何 + 文案 + IR 预算 + 确定性
```
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path
from typing import Any

import numpy as np

_HERE = Path(__file__).resolve().parent
_SRC = _HERE.parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from ggcore import ir
from ggcore.build import build_plot
from ggcore.geom.scene import plot_layout
from ggcore.geom.signif import annotate_signif, signif_segments
from ggcore.metrics.fallback import default_metrics
from ggcore.plot import (
    aes,
    geom_boxplot,
    geom_col,
    geom_errorbar,
    geom_point,
    geom_violin,
    ggplot,
    labs,
    scale_x_continuous,
    scale_y_continuous,
    theme_minimal,
)
from ggcore.plotspec import build_scene
from ggio.frame import to_column_table

OUT = _HERE / "out"
SIZE = (6.0, 4.0)
IR_LIMIT = 512 * 1024
TOLERANCE_PT = 0.1
PT_PER_CM = 72.0 / 2.54

#: 行 10/84 的括号：(x1, x2, y, height, label, p)。p 只记录，不参与文案。
ROW10_BRACKETS = (
    (1.0, 2.0, 9.9, 0.55, "***", 0.0004),
    (2.0, 3.0, 9.9, 0.55, "*", 0.012),
    (1.0, 3.0, 10.8, 0.3, "ns", 0.21),
)
ROW84_BRACKETS = (
    (1.0, 2.0, 8.4, 0.5, "***", 0.0001),
    (2.0, 3.0, 8.4, 0.5, "**", 0.002),
    (1.0, 3.0, 9.2, 0.35, "p = 0.041", 0.041),
)

#: 行 10 的三组数据（确定性、无随机数；每组 16 个观测）。
ROW10_VALUES = {
    1: [3.9, 4.0, 4.2, 4.4, 4.5, 4.7, 4.8, 5.0, 5.1, 5.2, 5.3, 5.5, 5.6, 5.8, 6.0, 6.4],
    2: [4.8, 5.0, 5.2, 5.5, 5.7, 5.9, 6.0, 6.2, 6.3, 6.5, 6.7, 6.8, 7.0, 7.2, 7.5, 8.2],
    3: [5.6, 5.9, 6.1, 6.4, 6.6, 6.8, 7.0, 7.2, 7.4, 7.6, 7.8, 8.0, 8.3, 8.6, 9.1, 9.8],
}
#: 行 84 的三根柱：均值 + 95% 区间半宽。
ROW84_MEANS = (3.2, 5.8, 7.4)
ROW84_ERRORS = (0.45, 0.62, 0.5)
GROUP_LABELS = ["Placebo", "Low dose", "High dose"]
BAR_LABELS = ["Control", "Drug A", "Drug B"]
XI = "#1F4E79"
FILL = "#9ECAE1"
BAR_FILL = "#6A9BC7"


def _signif(
    x1: float, x2: float, y: float, height: float, label: str, p: float, **kwargs: Any
) -> Any:
    """示例自己的符号映射只是 `label`：这里只是把 4 个位置参数包一下。"""
    return annotate_signif(x1, x2, y, p, label, height=height, **kwargs)


def plot_10() -> ggplot:
    """行 10：三组小提琴 + 箱线 + 抖动散点，三对比较的显著性括号。"""
    rows = [(group, value) for group, values in ROW10_VALUES.items() for value in values]
    data = to_column_table(
        {
            "x": [group for group, _ in rows],
            "value": [value for _, value in rows],
            # 固定偏移代替随机抖动：同一条数据两次构建的 IR 必须逐字节相同。
            "xj": [group + ((index % 5) - 2) * 0.06 for index, (group, _) in enumerate(rows)],
        }
    )
    figure = (
        ggplot(data, aes(x="x", y="value", group="x"))
        + geom_violin(fill=FILL, colour=XI, alpha=0.85, width=0.75)
        + geom_boxplot(width=0.12, fill="white", colour=XI)
        + geom_point(aes(x="xj"), shape=21, size=2.2, fill=XI, colour="white", stroke=0.4)
        + scale_x_continuous(
            breaks=[1, 2, 3], labels=GROUP_LABELS, limits=(0.35, 3.65), expand=(0, 0)
        )
        + scale_y_continuous(limits=(0, 11.6), expand=(0, 0))
        + labs(x=None, y="Response (a.u.)")
        + theme_minimal()
    )
    for bracket in ROW10_BRACKETS:
        figure = figure + _signif(*bracket)
    return figure


def plot_84() -> ggplot:
    """行 84：柱 + 误差棒，星号与 `p = 0.041` 两种文案并排。"""
    data = to_column_table(
        {
            "x": [1.0, 2.0, 3.0],
            "mean": list(ROW84_MEANS),
            "lo": [mean - error for mean, error in zip(ROW84_MEANS, ROW84_ERRORS, strict=True)],
            "hi": [mean + error for mean, error in zip(ROW84_MEANS, ROW84_ERRORS, strict=True)],
        }
    )
    figure = (
        ggplot(data, aes(x="x", y="mean", ymin="lo", ymax="hi"))
        + geom_col(fill=BAR_FILL, colour=XI, width=0.62)
        + geom_errorbar(width=0.18, colour=XI, linewidth=0.7)
        + scale_x_continuous(
            breaks=[1, 2, 3], labels=BAR_LABELS, limits=(0.35, 3.65), expand=(0, 0)
        )
        + scale_y_continuous(limits=(0, 10.4), expand=(0, 0))
        + labs(x=None, y="Mean score")
        + theme_minimal()
    )
    for bracket in ROW84_BRACKETS:
        figure = figure + _signif(*bracket)
    return figure


PLOTS = {10: plot_10, 84: plot_84}
BRACKETS = {10: ROW10_BRACKETS, 84: ROW84_BRACKETS}
SLUGS = {10: "signif-violin", 84: "signif-bar"}


# ---------------------------------------------------------------------------
# 几何：真实面板（cm，y 向上）→ 页面 pt（y 向下，与 IR 同向）
# ---------------------------------------------------------------------------


def _scene(figure: Any) -> ir.Scene:
    return build_scene({"plot": figure, "size": list(SIZE)}, metrics=default_metrics())


def _panel_geometry(figure: Any) -> tuple[tuple[float, float], tuple[float, float], Any]:
    build = build_plot(figure)
    layout = plot_layout(build, width_in=SIZE[0], height_in=SIZE[1], metrics=default_metrics())
    panel = build.panels[0]
    return (
        tuple(panel.panel_params.x_range),
        tuple(panel.panel_params.y_range),
        layout.panel_boxes[panel.panel],
    )


def _data_to_pt(x: float, y: float, geometry: tuple[Any, ...]) -> tuple[float, float]:
    """数据坐标 → **面板局部** pt（y 向下）。

    IR 的绘制原语挂在 `panel-1` 视口里，坐标是面板局部而不是整页——视口的
    `transform` 才把它挪到版面位置。所以这里只乘面板宽高，不加 `box.x_cm` /
    `box.y_cm`（加了会整体平移一个 margin）。
    """
    x_range, y_range, box = geometry
    npc_x = (x - x_range[0]) / (x_range[1] - x_range[0])
    npc_y = (y - y_range[0]) / (y_range[1] - y_range[0])
    return (npc_x * box.width_cm * PT_PER_CM, (1.0 - npc_y) * box.height_cm * PT_PER_CM)


def _expected_rows(bracket: tuple[Any, ...], geometry: tuple[Any, ...]) -> np.ndarray:
    x1, x2, y, height = bracket[:4]
    return np.asarray(
        [
            (*_data_to_pt(x, y0, geometry), *_data_to_pt(xend, yend, geometry))
            for x, y0, xend, yend in signif_segments(x1, x2, y, height)
        ],
        dtype=np.float64,
    )


def _matched_nodes(scene: ir.Scene, row: int, geometry: tuple[Any, ...]) -> tuple[float, list[str]]:
    """每个括号找一条 `segments` 节点 + 一条 `text`；返回最大偏差与问题清单。"""
    problems: list[str] = []
    segments = [
        np.asarray(node.bufs["segments"], dtype=np.float64)
        for node in ir.walk(scene.root)
        if node.kind is ir.NodeKind.SEGMENTS
    ]
    texts = [node for node in ir.walk(scene.root) if node.kind is ir.NodeKind.TEXT]
    used: set[int] = set()
    worst = 0.0
    for bracket in BRACKETS[row]:
        expected = _expected_rows(bracket, geometry)
        candidates = [
            (float(np.abs(node - expected).max()), index)
            for index, node in enumerate(segments)
            if index not in used and node.shape == expected.shape
        ]
        if not candidates:
            problems.append(f"行 {row}: 找不到与括号 {bracket[:2]} 同形状的 segments 节点")
            continue
        deviation, index = min(candidates)
        used.add(index)
        worst = max(worst, deviation)
        if deviation > TOLERANCE_PT:
            problems.append(
                f"行 {row}: 括号 {bracket[:2]} 端点偏差 {deviation:.6f} pt > {TOLERANCE_PT} pt"
            )

        label = bracket[4]
        x1, x2, y, height = bracket[:4]
        anchor = np.asarray(_data_to_pt((x1 + x2) / 2.0, y + height, geometry), dtype=np.float64)
        matches = [
            (
                float(np.abs(np.asarray(node.bufs["pos"], dtype=np.float64)[0] - anchor).max()),
                node,
            )
            for node in texts
            if node.texts == (label,)
        ]
        if not matches:
            problems.append(f"行 {row}: 找不到文字 {label!r}")
            continue
        text_deviation, _node = min(matches, key=lambda item: item[0])
        worst = max(worst, text_deviation)
        if text_deviation > TOLERANCE_PT:
            problems.append(f"行 {row}: 文字 {label!r} 锚点偏差 {text_deviation:.6f} pt")
    return worst, problems


def check() -> int:
    problems: list[str] = []
    worst_overall = 0.0
    for row in sorted(PLOTS):
        figure = PLOTS[row]()
        scene = _scene(figure)
        payload = ir.encode(scene)
        again = ir.encode(_scene(PLOTS[row]()))
        if len(payload) > IR_LIMIT:
            problems.append(f"行 {row}: IR {len(payload)} B > {IR_LIMIT} B")
        if hashlib.sha256(payload).digest() != hashlib.sha256(again).digest():
            problems.append(f"行 {row}: 同进程两次构建 sha256 不一致")

        deviation, row_problems = _matched_nodes(scene, row, _panel_geometry(figure))
        worst_overall = max(worst_overall, deviation)
        problems.extend(row_problems)

        labels = [
            text
            for node in ir.walk(scene.root)
            if node.kind is ir.NodeKind.TEXT
            for text in node.texts
        ]
        for bracket in BRACKETS[row]:
            if bracket[4] not in labels:
                problems.append(f"行 {row}: 文案 {bracket[4]!r} 没进 IR")
        digest = hashlib.sha256(payload).hexdigest()[:12]
        print(
            f"row {row:>3}  IR {len(payload):>7} B  sha256 {digest}  "
            f"括号 {len(BRACKETS[row])} 对 端点偏差 {deviation:.6f} pt"
        )

    print(f"括号端点最大偏差: {worst_overall:.6f} pt（门槛 {TOLERANCE_PT} pt）")
    if problems:
        for problem in problems:
            print(f"FAIL {problem}", file=sys.stderr)
        return 1
    print("ok: 2 例括号端点 ≤0.1 pt、文案由调用方给定、IR ≤512 KiB、构建确定")
    return 0


def render(directory: Path) -> int:
    from gg4py import ggsave

    directory.mkdir(parents=True, exist_ok=True)
    for row in sorted(PLOTS):
        figure = PLOTS[row]()
        for suffix in ("svg", "png"):
            path = directory / f"{row:03d}-{SLUGS[row]}.{suffix}"
            ggsave(figure, path, width=SIZE[0], height=SIZE[1])
        print(f"row {row:>3} → {directory}/{row:03d}-{SLUGS[row]}.svg|.png")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--out", type=Path, default=OUT, metavar="DIR")
    options = parser.parse_args(argv)
    if options.check:
        return check()
    return render(options.out)


if __name__ == "__main__":
    raise SystemExit(main())
