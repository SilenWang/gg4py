"""SIL-1222 · B3-CHORD：10 例环状 / 弦图（计划 §6.1，行 27–36）。

全部由 ``ggcore.layout.chord`` 的布局表 + 现有 ``geom_polygon`` /
``geom_segment`` / ``geom_path`` / ``geom_point`` / ``geom_text`` 画出：不新增
geom、不改 IR / 渲染器。

| 行 | 原例（R Graph Gallery） | 函数 | 画法 |
| ---: | --- | --- | --- |
| 27 | Advanced chord（migration） | `plot_27` | 移民矩阵；严格 `> 60%` 分位（14 条）+ 白条 / 刻度 |
| 28 | Advanced chord（adjacency） | `plot_28` | 20×5 矩阵，25 扇区，半透明 ribbon |
| 29 | Introduction to circlize | `plot_29` | 8 扇区圆环散点 + 刻度 |
| 30 | Circular chart customization | `plot_30` | 加高轨道、浅紫背景、外置刻度与次刻度 |
| 31 | Available chart types | `plot_31` | 2×2：散点 / 折线 / 竖线 / 直方图 |
| 32 | Several tracks | `plot_32` | 3 条轨道，只首轨有刻度 |
| 33 | Introduction to chord | `plot_33` | 8 扇区 + 三条手动 `circos.link()` |
| 34 | Several chord diagrams | `plot_34` | 3×3 九宫格，每格一个 8×8 弦图 |
| 35 | Draw part of circular chart | `plot_35` | 4 扇区、裁到第一象限，只显示 a 的竖线 |
| 36 | Interactive chord | `plot_36` | chorddiag 4×4 发色矩阵的**静态首帧** |

数据都是**确定性**的合成数据（``default_rng(行号)``）；行 27 用的是 R 原文里的
移民矩阵（除以 1e4），行 36 用的是 chorddiag 文档里的 4×4 发色矩阵——这两例的
输入与 R 源码逐值一致。

档位：计划 §6.1 的 T2（``r-circlize``）已由 SIL-1240 的
``refs-ext-geom-circlize`` 接上——扇区角 / 流量角宽实测 0.000°（门槛 0.05°）；
ribbon 形状与标签按计划 §2.1 的兜底条款走 **T3**：几何断言 + 双渲染器门槛 +
人工视觉签收。口径与复跑命令见 ``docs/notes/layout.md`` §15。

命令：

```
pixi run examples:sil1209:chord           # 逐例出 SVG / PNG 到 out/，打印索引
pixi run examples:sil1209:chord:check     # 分弧 / ribbon 偏差 / 标签 / IR 断言
pixi run examples:sil1209:chord -- --emit-data .pixi/sil1209-data
```
"""

from __future__ import annotations

import argparse
import csv
import math
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

import numpy as np

from gg4py import (
    aes,
    coord_fixed,
    geom_path,
    geom_point,
    geom_polygon,
    geom_segment,
    geom_text,
    ggplot,
    ggsave,
    labs,
    scale_fill_identity,
    scale_fill_manual,
    scale_x_continuous,
    scale_y_continuous,
    theme_void,
    wrap_plots,
)
from ggcore.ir import encode
from ggcore.layout import (
    LayoutResult,
    assemble_table,
    chord_layout,
    circular_axis,
    circular_layout,
    circular_points,
    circular_rect,
    link_ribbons,
    ribbon_deviation,
)
from ggcore.plotspec import build_scene
from ggcore.theme import element_rect, element_text, theme

IR_BUDGET = 512 * 1024
PALETTE = [
    "#4C78A8",
    "#F58518",
    "#54A24B",
    "#E45756",
    "#72B7B2",
    "#B279A2",
    "#FF9DA6",
    "#9D755D",
    "#8C6D31",
]
ROWS = (27, 28, 29, 30, 31, 32, 33, 34, 35, 36)
SLUGS = {
    27: "chord-migration",
    28: "chord-adjacency",
    29: "circular-basic",
    30: "circular-custom",
    31: "circular-chart-types",
    32: "circular-tracks",
    33: "circular-links",
    34: "chord-small-multiples",
    35: "circular-partial",
    36: "chord-interactive-frame",
}
SIZE_IN = {
    27: (4.8, 4.8),
    28: (4.8, 4.8),
    29: (4.4, 4.4),
    30: (4.6, 4.6),
    31: (7.2, 6.4),
    32: (4.6, 4.6),
    33: (4.4, 4.4),
    34: (6.8, 6.8),
    35: (4.2, 4.2),
    36: (4.8, 4.8),
}

#: R 原文（行 122）的移民矩阵：行 = 出发国，列 = 到达国，单位 1e4。
COUNTRIES = ("Australia", "India", "China", "Japan", "Thailand", "Malaysia")
MIGRATION = (
    np.array(
        [
            [1, 35000, 10000, 7000, 70000, 60000],
            [150000, 1, 7000, 8000, 30000, 90000],
            [90000, 10000, 1, 175000, 22000, 110000],
            [180000, 12000, 40000, 1, 120000, 14000],
            [15000, 25000, 5000, 11000, 1, 30000],
            [10000, 8000, 4000, 18000, 40000, 1],
        ],
        dtype=np.float64,
    )
    / 1e4
)

#: 行 122 的扇区 / 连线颜色（R 里的 r/g/b 列）。
COUNTRY_COLOURS = {
    "Australia": "#FF3333",
    "India": "#FF9933",
    "China": "#FFFF33",
    "Japan": "#99FF33",
    "Thailand": "#33FF33",
    "Malaysia": "#33FF99",
}

#: 行 123 的邻接矩阵规模（原文是 `sample(1:1000, 100)`，这里固定 seed）。
ADJ_ORIGINS = tuple(f"orig-{index}" for index in range(1, 21))
ADJ_DESTS = tuple(f"dest-{index}" for index in range(1, 6))
ADJACENCY = np.random.default_rng(1228).integers(1, 1001, 100).astype(np.float64).reshape(20, 5)

#: 行 228 的 8 个扇区（a–h）。
LINK_SECTORS = tuple("abcdefgh")

#: 行 36（chorddiag 文档）的发色矩阵。
HAIR_NAMES = ("black", "blonde", "brown", "red")
HAIR_COLOURS = {
    "black": "#000000",
    "blonde": "#FFDD89",
    "brown": "#957244",
    "red": "#F26223",
}
HAIR_MATRIX = np.array(
    [
        [11975, 5871, 8916, 2868],
        [1951, 10048, 2060, 6171],
        [8010, 16145, 8090, 8045],
        [1013, 990, 940, 6907],
    ],
    dtype=np.float64,
)

#: 行 31 / 32 的四种图表类型名称。
CHART_TYPES = (
    "Circular scatterplot",
    "Circular line chart",
    "Vertical ablines",
    "Circular histogram",
)


# ---------------------------------------------------------------------------
# 小工具：拼接 ColumnTable / 加一列 / 读数
# ---------------------------------------------------------------------------


def _stack(tables: list[Any]) -> Any:
    """纵向拼若干 ``ColumnTable``（列名一致）。"""
    valid = [table for table in tables if table is not None and table.nrows]
    names = valid[0].names
    columns = {
        name: np.concatenate([np.asarray(table.column(name).values) for table in valid])
        for name in names
    }
    return assemble_table(columns)


def _values(table: Any, name: str) -> np.ndarray[Any, Any]:
    return np.asarray(table.column(name).values)


def _with_column(table: Any, name: str, values: Any) -> Any:
    columns = {column: np.asarray(table.column(column).values) for column in table.names}
    columns[name] = np.asarray(values)
    return assemble_table(columns)


def _radii(table: Any) -> np.ndarray[Any, Any]:
    return np.hypot(_values(table, "x"), _values(table, "y"))


def _no_legend() -> dict[str, Any]:
    return {"legend.position": "none"}


def _tracks(
    seed: int, n: int = 1000
) -> tuple[dict[str, np.ndarray[Any, Any]], dict[str, np.ndarray[Any, Any]]]:
    """8 个扇区的确定性散点数据（行 224–227 的 ``data.frame`` 形状）。"""
    rng = np.random.default_rng(seed)
    factors = np.repeat(np.array(list("abcdefgh")), n // 8)
    x = rng.normal(size=factors.size)
    y = rng.random(factors.size)
    sectors = {name: x[factors == name] for name in "abcdefgh"}
    heights = {name: y[factors == name] for name in "abcdefgh"}
    return sectors, heights


def _points(
    layout: LayoutResult, x: dict[str, Any], y: dict[str, Any] | None, track: int = 0
) -> Any:
    """每扇区的 ``(x, y)`` → 画布坐标表（带 ``sector`` / ``group`` 列）。"""
    tables = []
    for name, values in x.items():
        table = circular_points(layout, name, values, y=None if y is None else y[name], track=track)
        count = table.nrows
        table = _with_column(table, "sector", np.full(count, name, dtype=object).astype(str))
        table = _with_column(table, "group", np.full(count, name, dtype=object).astype(str))
        tables.append(table)
    return _stack(tables)


def _segments(
    layout: LayoutResult, x: dict[str, Any], y0: dict[str, Any], y1: dict[str, Any], track: int = 0
) -> Any:
    """``type="h"`` 的竖线：每个 x 从 y0 到 y1。"""
    tables = []
    for name, values in x.items():
        base = circular_points(layout, name, values, y=y0[name], track=track)
        top = circular_points(layout, name, values, y=y1[name], track=track)
        table = assemble_table(
            {
                "x": _values(base, "x"),
                "y": _values(base, "y"),
                "xend": _values(top, "x"),
                "yend": _values(top, "y"),
                "sector": np.full(base.nrows, name, dtype=object).astype(str),
                "group": np.full(base.nrows, name, dtype=object).astype(str),
            }
        )
        tables.append(table)
    return _stack(tables)


def _histogram_counts(
    x: dict[str, Any], *, bins: int = 8
) -> tuple[dict[str, np.ndarray[Any, Any]], dict[str, np.ndarray[Any, Any]], int]:
    """每扇区一份直方图：``({name: counts}, {name: edges}, 最大计数)``。"""
    counts: dict[str, np.ndarray[Any, Any]] = {}
    edges: dict[str, np.ndarray[Any, Any]] = {}
    for name, values in x.items():
        bucket, edge = np.histogram(values, bins=bins)
        counts[name] = bucket.astype(np.float64)
        edges[name] = edge
    return counts, edges, int(max(bucket.max() for bucket in counts.values()))


def _histogram_rects(
    layout: LayoutResult,
    counts: dict[str, np.ndarray[Any, Any]],
    edges: dict[str, np.ndarray[Any, Any]],
    *,
    track: int = 0,
) -> Any:
    tables = []
    for name, bucket in counts.items():
        table = circular_rect(
            layout,
            name,
            edges[name][:-1],
            edges[name][1:],
            np.zeros(bucket.size),
            bucket,
            track=track,
        )
        table = _with_column(table, "sector", np.full(table.nrows, name, dtype=object).astype(str))
        tables.append(table)
    return _stack(tables)


# ---------------------------------------------------------------------------
# 画法
# ---------------------------------------------------------------------------


def _text_layers(table: Any, *, size: float, colour: str = "#222222") -> list[Any]:
    """按 ``hjust`` 拆成两组 ``geom_text``（角度走 ``aes(angle=...)``）。"""
    hjust = _values(table, "hjust")
    layers = []
    for value in (0.0, 1.0):
        mask = hjust == value
        if not np.any(mask):
            continue
        subset = assemble_table({name: _values(table, name)[mask] for name in table.names})
        layers.append(
            geom_text(
                data=subset,
                mapping=aes(x="x", y="y", label="label", angle="angle"),
                size=size,
                colour=colour,
                hjust=value,
                inherit_aes=False,
            )
        )
    return layers


def _axis_layers(axis: dict[str, Any], *, size: float = 1.7, colour: str = "#555555") -> list[Any]:
    ticks = axis["ticks"]
    major = _values(ticks, "major")
    layers = []
    for is_major in (1.0, 0.0):
        mask = major == is_major
        if not np.any(mask):
            continue
        subset = assemble_table({name: _values(ticks, name)[mask] for name in ticks.names})
        layers.append(
            geom_segment(
                data=subset,
                mapping=aes(x="x", y="y", xend="xend", yend="yend"),
                linewidth=0.32 if is_major else 0.18,
                colour=colour,
                inherit_aes=False,
            )
        )
    if axis["labels"].nrows:
        layers.extend(_text_layers(axis["labels"], size=size, colour=colour))
    return layers


def _base_chord(
    layout: LayoutResult,
    *,
    sector_colours: dict[str, str] | None = None,
    link_colours: list[str] | None = None,
    link_alpha: float = 0.55,
    label_size: float = 3.0,
    label_pad: float | None = None,
    extras: list[Any] | None = None,
    axis: dict[str, Any] | None = None,
) -> Any:
    """ribbon + 扇区环 + 标签；可选外加图层 / 刻度。"""
    names = list(dict.fromkeys(_values(layout.layer("sectors"), "label").tolist()))
    palette = {name: PALETTE[index % len(PALETTE)] for index, name in enumerate(names)}
    if sector_colours:
        palette.update(sector_colours)
    labels = layout.layer("labels")
    if label_pad is not None:
        labels = _with_column(
            labels,
            "x",
            (layout.meta["radius"] + label_pad) * np.cos(np.deg2rad(_values(labels, "mid"))),
        )
        labels = _with_column(
            labels,
            "y",
            (layout.meta["radius"] + label_pad) * np.sin(np.deg2rad(_values(labels, "mid"))),
        )

    plot = ggplot(layout.table, aes(x="x", y="y", group="group", fill="label")) + geom_polygon(
        alpha=link_alpha
    )
    if link_colours is not None:
        groups = _values(layout.table, "group").astype(int)
        ribbons = _with_column(layout.table, "fill", np.asarray(link_colours)[groups])
        plot = ggplot(ribbons, aes(x="x", y="y", group="group", fill="fill")) + geom_polygon(
            alpha=link_alpha
        )
    plot = plot + geom_polygon(
        data=layout.layer("sectors"),
        mapping=aes(x="x", y="y", group="group", fill="label"),
        colour="#333333",
        linewidth=0.35,
        inherit_aes=False,
    )
    for layer in extras or []:
        plot = plot + layer
    if axis is not None:
        for layer in _axis_layers(axis):
            plot = plot + layer
    for layer in _text_layers(labels, size=label_size):
        plot = plot + layer
    if link_colours is not None:
        plot = plot + scale_fill_identity()
    else:
        plot = plot + scale_fill_manual(values=palette)
    return (
        plot
        + scale_x_continuous(limits=(-1.0, 1.0))
        + scale_y_continuous(limits=(-1.0, 1.0))
        + coord_fixed()
        + theme_void()
        + theme(**_no_legend())
    )


def _base_circular(
    layout: LayoutResult,
    *,
    sector_colours: dict[str, str] | None = None,
    axis: dict[str, Any] | None = None,
    background: str | None = None,
    limits: tuple[float, float] = (-1.0, 1.0),
) -> Any:
    names = list(_values(layout.regions, "name").tolist())
    palette = {name: PALETTE[index % len(PALETTE)] for index, name in enumerate(names)}
    if sector_colours:
        palette.update(sector_colours)
    if sector_colours is None:
        # circlize 的 track 默认白底 + 灰边（行 29–32 / 35 的原例都是这样）。
        plot = ggplot(layout.table, aes(x="x", y="y", group="group")) + geom_polygon(
            fill="#FFFFFF", colour="#999999", linewidth=0.3
        )
    else:
        plot = ggplot(layout.table, aes(x="x", y="y", group="group", fill="label")) + geom_polygon(
            colour="#999999", linewidth=0.3
        )
    if axis is not None:
        for layer in _axis_layers(axis):
            plot = plot + layer
    if sector_colours is not None:
        plot = plot + scale_fill_manual(values=palette)
    plot = (
        plot
        + scale_x_continuous(limits=limits)
        + scale_y_continuous(limits=limits)
        + coord_fixed()
        + theme_void()
        + theme(**_no_legend())
    )
    if background is not None:
        plot = plot + theme(
            **{
                "plot.background": element_rect(fill=background, colour=None),
                "panel.background": element_rect(fill=background, colour=None),
            }
        )
    return plot


# ---------------------------------------------------------------------------
# 10 个例子
# ---------------------------------------------------------------------------


@dataclass
class Example:
    """一例的产物：图 + 参与验收的布局（34 有 9 个）+ 额外数字。"""

    figure: Any
    layouts: list[LayoutResult] = field(default_factory=list)
    notes: dict[str, float] = field(default_factory=dict)
    #: 组合图（wrap_plots）无法直接走 ``build_scene``；这里给每个面板一个
    #: ``(figure, size)``，IR 预算按面板求和，出图仍用 ``figure``。
    ir_parts: list[tuple[Any, tuple[float, float]]] = field(default_factory=list)
    #: 必须画出的流量条数（行 27 钉 14 条，防止 `reduce` 语义回退）。
    expected_links: int | None = None
    #: 需要做刻度上界断言的 ``(布局, circular_axis() 结果)``（行 27 用）。
    axes: list[tuple[LayoutResult, dict[str, Any]]] = field(default_factory=list)


def plot_27() -> Example:
    """行 27 · migration chord：6 国移民矩阵，只画严格 `> 60%` 分位的 14 条流量。"""
    # 页面 122 是 `subset(df2, m > quantile(m, 0.6))`（严格大于）；API 的
    # `reduce` 语义是「≥ reduce」，所以把阈值抬到分位值的下一个浮点数，
    # 保留 14 条而不是 15 条。不要为这一例改掉已文档化的 `≥` 语义。
    quantile = float(np.quantile(MIGRATION, 0.6))
    threshold = float(np.nextafter(quantile, np.inf))
    layout = chord_layout(
        MIGRATION,
        names=COUNTRIES,
        start_degree=90.0,
        gap_degree=4.0,
        track_height=0.1,
        reduce=threshold,
        link_order="value",
        label_pad=0.09,
    )
    totals = MIGRATION.sum(axis=1) + MIGRATION.sum(axis=0)
    col_sums = MIGRATION.sum(axis=0)
    # R 片段的「入向半区留白 + 整圈白线」：底板仍是按国家着色的扇区。
    blanks = []
    for index, name in enumerate(COUNTRIES):
        blanks.append(circular_rect(layout, name, 0.0, float(col_sums[index]), 0.0, 0.30))
        blanks.append(circular_rect(layout, name, 0.0, float(totals[index]), 0.30, 0.32))
    blank_table = _stack(blanks)
    axis = circular_axis(
        layout,
        # R 是逐扇区 `seq(0, floor(xmax), 5)`；这里给一个覆盖最大扇区
        # （Australia 62.7）的刻度序列，circular_axis() 会按各扇区 xlim 过滤。
        major=np.arange(0.0, 75.0, 5.0),
        minor=1,
        length=0.02,
        minor_length=0.01,
        label_pad=0.012,
    )
    figure = _base_chord(
        layout,
        sector_colours=COUNTRY_COLOURS,
        link_alpha=200 / 255,
        label_size=2.9,
        extras=[
            geom_polygon(
                data=blank_table,
                mapping=aes(x="x", y="y", group="group"),
                fill="white",
                colour="white",
                inherit_aes=False,
            )
        ],
        axis=axis,
    )
    return Example(
        figure,
        [layout],
        {"threshold": threshold, "links": float(layout.layer("flows").nrows)},
        expected_links=14,
        axes=[(layout, axis)],
    )


def plot_28() -> Example:
    """行 28 · adjacency matrix chord：20 个起点 × 5 个终点，半透明 ribbon。"""
    layout = chord_layout(
        ADJACENCY,
        names=(ADJ_ORIGINS, ADJ_DESTS),
        start_degree=90.0,
        gap_degree=1.0,
        track_height=0.12,
        label_pad=0.04,
    )
    figure = _base_chord(layout, link_alpha=0.5, label_size=1.9)
    return Example(figure, [layout], {"sectors": float(layout.meta["sectors"])})


def plot_29() -> Example:
    """行 29 · basic circular plot：8 扇区 × 125 个散点 + 刻度。"""
    sectors, heights = _tracks(1229)
    layout = circular_layout(sectors, tracks=(0.4,), gap_degree=1.0)
    points = _points(layout, sectors, heights)
    axis = circular_axis(layout, major=3, minor=1, length=0.025, minor_length=0.012)
    figure = _base_circular(layout, axis=axis) + geom_point(
        data=points, mapping=aes(x="x", y="y"), colour="#4C78A8", size=0.45, inherit_aes=False
    )
    return Example(figure, [layout], {"points": float(points.nrows)})


def plot_30() -> Example:
    """行 30 · customization：0.55 轨道、浅紫背景、外置刻度 + 4 个次刻度。"""
    sectors, heights = _tracks(1229)
    layout = circular_layout(sectors, tracks=(0.55,), gap_degree=1.0)
    points = _points(layout, sectors, heights)
    axis = circular_axis(layout, major=3, minor=4, length=0.03, minor_length=0.014)
    figure = _base_circular(layout, axis=axis, background="#F1E8F7") + geom_point(
        data=points, mapping=aes(x="x", y="y"), colour="#69B3A2", size=0.45, inherit_aes=False
    )
    return Example(figure, [layout], {"points": float(points.nrows)})


def _chart_type_panel(kind: str, sectors, heights) -> tuple[Any, LayoutResult]:
    if kind == "histogram":
        counts, edges, tallest = _histogram_counts(sectors, bins=8)
        layout = circular_layout(
            sectors, tracks=(0.4,), gap_degree=1.0, ylim=(0.0, float(max(tallest, 1)))
        )
        rects = _histogram_rects(layout, counts, edges)
        axis = circular_axis(layout, major=3, minor=1, length=0.025)
        return (
            _base_circular(layout, axis=axis)
            + geom_polygon(
                data=rects,
                mapping=aes(x="x", y="y", group="group"),
                fill="#69B3A2",
                colour="#3D6B60",
                linewidth=0.2,
                inherit_aes=False,
            )
        ), layout
    layout = circular_layout(sectors, tracks=(0.4,), gap_degree=1.0)
    axis = circular_axis(layout, major=3, minor=1, length=0.025)
    points = _points(layout, sectors, heights)
    base = _base_circular(layout, axis=axis)
    if kind == "scatter":
        return base + geom_point(
            data=points, mapping=aes(x="x", y="y"), colour="#69B3A2", size=0.5, inherit_aes=False
        ), layout
    if kind == "line":
        ordered = []
        for name in LINK_SECTORS:
            table = assemble_table(
                {
                    column: _values(points, column)[_values(points, "sector") == name]
                    for column in points.names
                }
            )
            order = np.argsort(_values(table, "theta"))
            table = assemble_table(
                {column: _values(table, column)[order] for column in table.names}
            )
            ordered.append(table)
        return base + geom_path(
            data=_stack(ordered),
            mapping=aes(x="x", y="y", group="group"),
            colour="#E45756",
            linewidth=0.7,
            inherit_aes=False,
        ), layout
    segments = _segments(
        layout,
        sectors,
        {name: np.zeros(sectors[name].size) for name in LINK_SECTORS},
        heights,
    )
    return base + geom_segment(
        data=segments,
        mapping=aes(x="x", y="y", xend="xend", yend="yend"),
        colour="#F58518",
        linewidth=0.45,
        inherit_aes=False,
    ), layout


def plot_31() -> Example:
    """行 31 · chart types：散点 / 折线 / 竖线 / 直方图四联图。"""
    sectors, heights = _tracks(1231, n=800)
    panels = []
    layouts = []
    for kind, title in zip(("scatter", "line", "abline", "histogram"), CHART_TYPES, strict=True):
        panel, layout = _chart_type_panel(kind, sectors, heights)
        panels.append(panel + labs(title=title) + theme(**{"plot.title": element_text(size=7.5)}))
        layouts.append(layout)
    figure = wrap_plots(*panels, ncol=2)
    return Example(
        figure,
        layouts,
        {"panels": 4.0},
        ir_parts=[(panel, (3.6, 3.2)) for panel in panels],
    )


def plot_32() -> Example:
    """行 32 · several tracks：散点 / 大点 / 竖线三条轨道，只首轨带刻度。"""
    sectors, heights = _tracks(1232, n=800)
    layout = circular_layout(sectors, tracks=(0.14, 0.14, 0.4), track_gap=0.02, gap_degree=1.0)
    first = _points(layout, sectors, heights, track=0)
    second = _points(layout, sectors, heights, track=1)
    segments = _segments(
        layout,
        sectors,
        {name: np.zeros(sectors[name].size) for name in LINK_SECTORS},
        heights,
        track=2,
    )
    axis = circular_axis(layout, track=0, major=3, minor=1, length=0.02)
    figure = (
        _base_circular(layout, axis=axis)
        + geom_point(
            data=first,
            mapping=aes(x="x", y="y"),
            colour="#1A80B8",
            size=0.45,
            alpha=0.5,
            inherit_aes=False,
        )
        + geom_point(
            data=second,
            mapping=aes(x="x", y="y"),
            colour="#E58CCB",
            size=0.7,
            alpha=0.5,
            inherit_aes=False,
        )
        + geom_segment(
            data=segments,
            mapping=aes(x="x", y="y", xend="xend", yend="yend"),
            colour="#E58C1A",
            linewidth=0.4,
            alpha=0.6,
            inherit_aes=False,
        )
    )
    return Example(figure, [layout], {"tracks": 3.0})


def _sector_colours() -> dict[str, str]:
    """R 片段 ``rgb(0.1, 0.1, seq(0, 1, 0.1), 0.4)`` 的白底混色。"""
    colours = {}
    for index, name in enumerate(LINK_SECTORS):
        blue = index * 0.1
        channel = 0.6 + 0.4 * blue
        low = 0.6 + 0.4 * 0.1
        colours[name] = f"#{round(low * 255):02X}{round(low * 255):02X}{round(channel * 255):02X}"
    return colours


def plot_33() -> Example:
    """行 33 · introduction to links：8 扇区 + 三条手动 ``circos.link()``。"""
    rng = np.random.default_rng(1233)
    sectors = {name: rng.normal(size=60) for name in LINK_SECTORS}
    layout = circular_layout(sectors, tracks=(0.2,), gap_degree=1.0)
    point_to_point = link_ribbons(layout, [("a", 0.0, 0.0, "b", 0.0, 0.0, "a-b")], link_height=0.7)
    point_to_zone = link_ribbons(layout, [("e", 0.0, 0.0, "g", -1.0, 1.0, "e-g")], link_height=0.6)
    zone_to_zone = link_ribbons(layout, [("c", -0.5, 0.5, "d", -0.5, 0.5, "c-d")], link_height=0.4)
    figure = (
        _base_circular(layout, sector_colours=_sector_colours())
        + geom_polygon(
            data=point_to_point,
            mapping=aes(x="x", y="y", group="group"),
            fill="#333333",
            alpha=0.85,
            inherit_aes=False,
        )
        + geom_polygon(
            data=point_to_zone,
            mapping=aes(x="x", y="y", group="group"),
            fill="#00B050",
            colour="#000000",
            linewidth=0.5,
            inherit_aes=False,
        )
        + geom_polygon(
            data=zone_to_zone,
            mapping=aes(x="x", y="y", group="group"),
            fill="#E45756",
            colour="#1F4E9C",
            linewidth=0.6,
            inherit_aes=False,
        )
    )
    return Example(figure, [layout], {"links": 3.0})


def _mini_chord(panel: int) -> tuple[Any, LayoutResult]:
    """行 34 的每格：8 个扇区、20 条随机流量、每条一个颜色。"""
    rng = np.random.default_rng(3400 + panel)
    matrix = np.zeros((8, 8), dtype=np.float64)
    for _ in range(20):
        source, target = (int(value) for value in rng.integers(0, 8, 2))
        matrix[source, target] += float(rng.integers(1, 10))
    if matrix.sum() == 0:
        matrix[0, 1] = 1.0
    layout = chord_layout(
        matrix, start_degree=90.0, gap_degree=2.0, track_height=0.06, link_height=0.9
    )
    flows = layout.layer("flows").nrows
    colours = [PALETTE[(panel * 7 + index) % len(PALETTE)] for index in range(flows)]
    names = list(_values(layout.layer("sectors"), "label").tolist())
    sector_colours = {
        name: PALETTE[(panel * 3 + index) % len(PALETTE)] for index, name in enumerate(names)
    }
    # 九宫格里不画扇区标签（circlize 的循环示例也没有）。
    groups = _values(layout.table, "group").astype(int)
    figure = ggplot(
        _with_column(layout.table, "fill", np.asarray(colours)[groups]),
        aes(x="x", y="y", group="group", fill="fill"),
    ) + geom_polygon(alpha=0.55)
    figure = figure + geom_polygon(
        data=_with_column(
            layout.layer("sectors"),
            "fill",
            [sector_colours[name] for name in _values(layout.layer("sectors"), "label")],
        ),
        mapping=aes(x="x", y="y", group="group", fill="fill"),
        colour="#333333",
        linewidth=0.2,
        inherit_aes=False,
    )
    figure = (
        figure
        + scale_fill_identity()
        + scale_x_continuous(limits=(-1.0, 1.0))
        + scale_y_continuous(limits=(-1.0, 1.0))
        + coord_fixed()
        + theme_void()
        + theme(**_no_legend())
    )
    return figure, layout


def plot_34() -> Example:
    """行 34 · display several chord diagrams：3×3 九宫格。"""
    figures = []
    layouts = []
    for panel in range(9):
        figure, layout = _mini_chord(panel)
        figures.append(figure)
        layouts.append(layout)
    return Example(
        wrap_plots(*figures, ncol=3),
        layouts,
        {"panels": 9.0},
        ir_parts=[(panel, (2.2, 2.2)) for panel in figures],
    )


def plot_35() -> Example:
    """行 35 · draw part of the circular chart：4 扇区 + 只显示扇区 a 的竖线。"""
    rng = np.random.default_rng(1235)
    sectors = {name: rng.random(100) for name in "abcd"}
    layout = circular_layout(
        sectors,
        start_degree=0.0,
        gap_degree=0.0,
        direction="counterclockwise",
        tracks=(0.7,),
    )
    segments = _segments(
        layout,
        {"a": sectors["a"]},
        {"a": np.zeros(sectors["a"].size)},
        {"a": sectors["a"]},
    )
    axis = circular_axis(layout, major=4, minor=1, length=0.03, direction="inside", only=("a",))
    # R 里用 canvas.xlim / canvas.ylim 做视口裁剪；这里只画扇区 a 的弧与刻度，
    # 坐标范围裁到第一象限（4 个扇区从 0° 逆时针排，扇区 a 正好占 0–90°），
    # 等价于 R 的「只露出一个扇区」。
    ring = layout.table
    mask = _values(ring, "label") == "a"
    ring_a = assemble_table({name: _values(ring, name)[mask] for name in ring.names})
    figure = (
        ggplot(ring_a, aes(x="x", y="y", group="group"))
        + geom_polygon(fill="#FFFFFF", colour="#999999", linewidth=0.3)
        + scale_x_continuous(limits=(0.0, 1.06))
        + scale_y_continuous(limits=(0.0, 1.06))
        + coord_fixed()
        + theme_void()
        + theme(**_no_legend())
    )
    for layer in _axis_layers(axis):
        figure = figure + layer
    figure = figure + geom_segment(
        data=segments,
        mapping=aes(x="x", y="y", xend="xend", yend="yend"),
        colour="#69B3A2",
        linewidth=0.8,
        inherit_aes=False,
    )
    return Example(figure, [layout], {"visible_sectors": 1.0})


def plot_36() -> Example:
    """行 36 · interactive chord（chorddiag）：只画静态首帧。"""
    layout = chord_layout(
        HAIR_MATRIX,
        names=HAIR_NAMES,
        start_degree=90.0,
        gap_degree=2.0,
        track_height=0.08,
        label_pad=0.07,
    )
    figure = _base_chord(
        layout,
        sector_colours=HAIR_COLOURS,
        link_alpha=0.55,
        label_size=3.2,
    )
    return Example(figure, [layout], {"interactive": 0.0})


PLOTS = {
    27: plot_27,
    28: plot_28,
    29: plot_29,
    30: plot_30,
    31: plot_31,
    32: plot_32,
    33: plot_33,
    34: plot_34,
    35: plot_35,
    36: plot_36,
}


# ---------------------------------------------------------------------------
# 验收（T3：分弧 / ribbon 偏差 / 标签 / IR 预算）
# ---------------------------------------------------------------------------


def _check_layout(layout: LayoutResult) -> tuple[float, float]:
    """分弧与标签断言；返回 ``(span 总和, 扇区值比例最大相对误差)``。"""
    regions = layout.regions
    spans = np.asarray(regions.column("span").values, dtype=np.float64)
    values = np.asarray(regions.column("value").values, dtype=np.float64)
    gaps = float(layout.meta["gap_degree"])
    expected = 360.0 - gaps * spans.size
    if abs(float(spans.sum()) - expected) > 1e-9:
        raise AssertionError(f"扇区总弧长 {spans.sum():.6f}° != {expected:.6f}°")
    ratio = spans / values
    if float(np.max(np.abs(ratio - ratio[0]))) > 1e-12:
        raise AssertionError("扇区弧长与 value 不成正比")
    if layout.kind == "chord":
        deviation = ribbon_deviation(layout)
        if deviation > 0.15:
            raise AssertionError(f"ribbon 边界偏差 {deviation:.4f} pt > 0.15 pt")
        labels = layout.layer("labels")
        radii = _radii(labels)
        floor = float(layout.meta["radius"]) + float(layout.meta["label_pad"]) - 1e-12
        if float(np.min(radii)) < floor:
            raise AssertionError(f"标签锚点半径 {np.min(radii):.4f} < 外圈 {floor:.4f}")
        angles = np.asarray(labels.column("angle").values, dtype=np.float64)
        if np.any((angles < -90.0) | (angles > 90.0)):
            raise AssertionError("标签角度越出 [-90, 90]，文字会倒置")
        return float(spans.sum()), deviation
    return float(spans.sum()), 0.0


def _ir_size(figure: Any, size: tuple[float, float]) -> int:
    scene = build_scene({"plot": figure, "size": list(size)})
    return len(encode(scene))


def _example_ir_size(example: Example, size: tuple[float, float]) -> int:
    """组合图按面板求和（``wrap_plots`` 的 Patchwork 不走 build_scene）。"""
    if example.ir_parts:
        return sum(_ir_size(panel, panel_size) for panel, panel_size in example.ir_parts)
    return _ir_size(example.figure, size)


def _check_axis_top_ticks(layout: LayoutResult, axis: dict[str, Any]) -> str:
    """每扇区最大 major 刻度必须落在 ``step × floor(xmax / step)`` 上。

    这就是 R ``circos.axis(major.at = seq(0, floor(xmax), 5))`` 的实际末项
    （``floor(xmax)`` 本身不一定是 5 的倍数，例如 Australia 62.7 → 62，末项
    60）；同时要求它不超过 ``floor(xmax)`` 且再走一格就超出，防止有人把
    上界悄悄截回 40 或把刻度整体缩水。
    """
    ticks = axis["ticks"]
    major = _values(ticks, "major") == 1.0
    sectors = _values(ticks, "sector")[major]
    values = _values(ticks, "value")[major]
    regions = layout.regions
    names = _values(regions, "name")
    xmaxs = _values(regions, "xmax")
    notes: list[str] = []
    for index, raw_name in enumerate(names):
        name = str(raw_name)
        chosen = np.sort(np.unique(values[sectors == name]))
        if chosen.size < 2:
            raise AssertionError(f"扇区 {name!r} 的 major 刻度少于 2 个，无法判断步长")
        step = float(np.min(np.diff(chosen)))
        floor_xmax = math.floor(float(xmaxs[index]))
        expected = step * math.floor(float(xmaxs[index]) / step)
        got = float(chosen.max())
        if abs(got - expected) > 1e-9:
            raise AssertionError(
                f"扇区 {name!r} 的最大 major 刻度 {got:g} != {expected:g}"
                f"（floor(xmax)={floor_xmax}，步长 {step:g}）"
            )
        if not (expected <= floor_xmax < expected + step):
            raise AssertionError(
                f"扇区 {name!r} 的刻度上界 {expected:g} 没盖到 floor(xmax)={floor_xmax}"
            )
        notes.append(f"{name} {got:g}")
    return "刻度上界=" + " / ".join(notes)


def _check_example(example: Example) -> tuple[float, float, int, str]:
    """对一例的全部布局跑断言；返回 ``(最大 ribbon 偏差, span 总和, 连线数, 刻度)``。"""
    worst = 0.0
    span_total = 0.0
    links = 0
    for layout in example.layouts:
        spans, deviation = _check_layout(layout)
        worst = max(worst, deviation)
        span_total = max(span_total, spans)
        links += int(layout.meta.get("flows", 0))
    if example.expected_links is not None and links != example.expected_links:
        raise AssertionError(
            f"连线数 {links} != {example.expected_links}（行 27 的 R 口径是严格 > 分位）"
        )
    axis_note = ""
    for layout, axis in example.axes:
        axis_note = _check_axis_top_ticks(layout, axis)
    return worst, span_total, links, axis_note


# ---------------------------------------------------------------------------
# 数据导出（与 R 参考图同源）
# ---------------------------------------------------------------------------


def _write_csv(path: Path, header: list[str], rows: list[tuple[Any, ...]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def _emit_data(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    flows = [
        (COUNTRIES[i], COUNTRIES[j], float(MIGRATION[i, j])) for i in range(6) for j in range(6)
    ]
    _write_csv(directory / "row-027.csv", ["source", "target", "value"], flows)
    flows = [
        (ADJ_ORIGINS[i], ADJ_DESTS[j], float(ADJACENCY[i, j])) for i in range(20) for j in range(5)
    ]
    _write_csv(directory / "row-028.csv", ["source", "target", "value"], flows)
    sectors, heights = _tracks(1229)
    rows = [
        (name, float(x), float(y))
        for name in LINK_SECTORS
        for x, y in zip(sectors[name], heights[name], strict=True)
    ]
    _write_csv(directory / "row-029.csv", ["sector", "x", "y"], rows)
    _write_csv(directory / "row-030.csv", ["sector", "x", "y"], rows)
    sectors, heights = _tracks(1231, n=800)
    rows = [
        (name, float(x), float(y))
        for name in LINK_SECTORS
        for x, y in zip(sectors[name], heights[name], strict=True)
    ]
    _write_csv(directory / "row-031.csv", ["sector", "x", "y"], rows)
    sectors, heights = _tracks(1232, n=800)
    rows = [
        (name, float(x), float(y))
        for name in LINK_SECTORS
        for x, y in zip(sectors[name], heights[name], strict=True)
    ]
    _write_csv(directory / "row-032.csv", ["sector", "x", "y"], rows)
    rng = np.random.default_rng(1233)
    sector_data = {name: rng.normal(size=60) for name in LINK_SECTORS}
    rows = [(name, float(value)) for name in LINK_SECTORS for value in sector_data[name]]
    _write_csv(directory / "row-033.csv", ["sector", "x"], rows)
    rows = []
    for panel in range(9):
        rng = np.random.default_rng(3400 + panel)
        matrix = np.zeros((8, 8), dtype=np.float64)
        for _ in range(20):
            source, target = (int(value) for value in rng.integers(0, 8, 2))
            matrix[source, target] += float(rng.integers(1, 10))
        for i in range(8):
            for j in range(8):
                if matrix[i, j]:
                    rows.append((panel + 1, i + 1, j + 1, matrix[i, j]))
    _write_csv(directory / "row-034.csv", ["panel", "source", "target", "value"], rows)
    rng = np.random.default_rng(1235)
    sectors = {name: rng.random(100) for name in "abcd"}
    rows = [(name, float(value)) for name in "abcd" for value in sectors[name]]
    _write_csv(directory / "row-035.csv", ["sector", "x"], rows)
    flows = [
        (HAIR_NAMES[i], HAIR_NAMES[j], float(HAIR_MATRIX[i, j])) for i in range(4) for j in range(4)
    ]
    _write_csv(directory / "row-036.csv", ["source", "target", "value"], flows)


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SIL-1222 · B3-CHORD 10 例")
    parser.add_argument("--check", action="store_true", help="只跑 T3 断言（不出图）")
    parser.add_argument("--emit-data", type=Path, help="把每例的输入写成 CSV（R 参考图同源）")
    args = parser.parse_args(argv)

    if args.emit_data is not None:
        _emit_data(args.emit_data)
        print(f"wrote {len(ROWS)} 份输入 CSV 到 {args.emit_data}")
        return 0

    out = Path(__file__).resolve().parent / "out"
    failures = 0
    for row in ROWS:
        example = PLOTS[row]()
        size = _example_ir_size(example, SIZE_IN[row])
        worst, spans, links, axis_note = _check_example(example)
        label = (
            f"行 {row}: 扇区={example.layouts[0].meta['sectors']} "
            f"布局={len(example.layouts)} 连线={links} 最大弧长和={spans:.3f}° "
            f"ribbon 偏差={worst:.4f} pt IR={size / 1024:.1f} KiB"
        )
        if axis_note:
            label += f" {axis_note}"
        print(label)
        if size > IR_BUDGET:
            print(f"  !! 行 {row}: 单图 IR {size} > {IR_BUDGET} 字节", file=sys.stderr)
            failures += 1
        if args.check:
            continue
        out.mkdir(parents=True, exist_ok=True)
        slug = SLUGS[row]
        ggsave(
            example.figure,
            out / f"{row:03d}-{slug}.svg",
            width=SIZE_IN[row][0],
            height=SIZE_IN[row][1],
        )
        ggsave(
            example.figure,
            out / f"{row:03d}-{slug}.png",
            width=SIZE_IN[row][0],
            height=SIZE_IN[row][1],
        )
    if failures:
        return 1
    if args.check:
        print("T3 断言全过：10 例分弧 / ribbon ≤0.15 pt / 标签不压弧 / 单图 IR ≤ 512 KiB")
    else:
        print(f"wrote {len(ROWS)} 例 × 2 种格式到 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
