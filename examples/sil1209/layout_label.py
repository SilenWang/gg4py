"""SIL-1228 · B3-LABEL-AVOID：7 例标签避让 + 沿路径文字（计划 §6.7）。

布局在 `ggcore.layout.label`（`repel_labels`）与 `ggcore.layout.textpath`
（`textpath_layout`），本文件只负责把数据变成坐标、把布局输出接回现有
`geom_text()` / `geom_segment()`；**内核零改动、不改 IR、不改渲染器**。

| 行号 | 函数 | 图形 | 能力 | 组件能力 |
| ---: | --- | --- | --- | --- |
| 1 | `plot_1()` | 散点 + 两条趋势线，标签压在线上 | 沿路径文字 | `textpath_layout` |
| 2 | `plot_2()` | 散点 + 自动避让标签 | 标签避让 | `repel_labels` |
| 3 | `plot_3()` | 散点 + 回归拟合 + 避让标签 | 标签避让 | `repel_labels` |
| 7 | `plot_7()` | 连线散点（时间路径）+ 避让标签 | 标签避让 | `repel_labels` |
| 9 | `plot_9()` | 密度曲线 + 沿曲线标签 | 沿路径文字 | `textpath_layout` |
| 17 | `plot_17()` | 折线图 + 线尾标签（富文本降级为纯文本） | 标签避让 | `repel_labels` |
| 110 | `plot_110()` | 平行坐标 + 每条折线右端标签 | 标签避让 | `repel_labels` |

命令：

```
pixi run examples:sil1209:label          # 逐例写 out/<行号>-<slug>.{svg,png}
pixi run examples:sil1209:label -- --only 9
pixi run examples:sil1209:label:check    # 避让 / glyph 锚点 / IR 预算 / 确定性
```

面板几何（数据单位 ↔ pt 的换算）**不是估的**：`_panel_geometry()` 先构建不含
标签层的基础图，用 `plot_layout()` 拿到该图面板的物理尺寸（cm → pt），
`panel_params.x_range` / `y_range` 拿含 expand 的范围；标签层只画在面板内部，
基础图又用 `coord_cartesian(xlim=, ylim=)` 锁死了范围，所以加标签不会改变面板
几何。这条链路让「bbox 两两不重叠、留 1 pt 余量」在真实版面里成立，而不是在
一个假想的坐标框里成立。

对拍口径：仓库没有 `refs-ext`（r-ggrepel / r-geomtextpath）环境，7 例全部按
计划 §2.1 的兜底条款走 **T3**——几何断言（`--check`）+ 双渲染器门槛 + 视觉
签收；与 ggrepel 的观感差距逐条写在 `docs/notes/layout.md` §9.4。
"""

from __future__ import annotations

import argparse
import hashlib
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent
_SRC = _HERE.parents[1] / "src"
for _path in (str(_SRC), str(_HERE)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import numpy as np

from ggcore.build import build_plot
from ggcore.geom.scene import plot_layout
from ggcore.ir import encode, walk
from ggcore.layout import (
    LayoutResult,
    assemble_table,
    label_sizes,
    repel_labels,
    textpath_layout,
)
from ggcore.metrics.fallback import default_metrics
from ggcore.plot import (
    aes,
    coord_cartesian,
    geom_line,
    geom_path,
    geom_point,
    geom_segment,
    geom_text,
    ggplot,
    labs,
    scale_colour_manual,
    theme_void,
)
from ggcore.plotspec import build_scene
from ggcore.theme import margin, theme
from ggio.frame import to_column_table

SIZE = (4.0, 3.0)
#: 单图 IR 预算（验收门槛 100 KiB，见计划 §6.7）。
IR_LIMIT = 100 * 1024
#: 面板 bbox 之间要留的间隙（验收门槛 1 pt）。
MARGIN_PT = 1.0
#: 页面四边留 4 pt：标签 bbox 允许贴到面板边，页面本身要留出抗锯齿 / 字形外沿的余量。
_PLOT_MARGIN = theme(**{"plot.margin": margin(4, 4, 4, 4)})
#: 沿路径 glyph 锚点偏差门槛（验收门槛 0.5 pt）。
ANCHOR_LIMIT_PT = 0.5

#: `geom_text(size =)` 的单位是 mm；布局按 pt 算，这里统一换算。
_PT_PER_MM = 72.0 / 25.4


def _mm(size_pt: float) -> float:
    """pt → `geom_text(size=)` 的 mm。"""
    return size_pt / _PT_PER_MM


def _pt(size_mm: float) -> float:
    """`geom_text(size=)` 的 mm → pt（布局的度量口径）。"""
    return size_mm * _PT_PER_MM


#: 逐例的行号 → case 目录名（`examples/sil1209/out/<行号>-<slug>.{svg,png}`）。
SLUGS = {
    1: "label-textpath-trend",
    2: "label-repel-auto",
    3: "label-repel-regression",
    7: "label-repel-connected",
    9: "label-textpath-density",
    17: "label-repel-line-ends",
    110: "label-repel-parallel",
}
ROWS = tuple(sorted(SLUGS))


@dataclass(frozen=True, slots=True)
class Case:
    """一个示例：最终图 + 布局结果（验收断言读它，不重复跑布局）。

    ``paths`` 只有沿路径文字的例用得上：每条路径一份**原始数据坐标**折线，
    验收时独立地量「glyph 锚点到折线的距离 == 垂直偏移」。
    """

    figure: Any
    layout: LayoutResult
    paths: tuple[np.ndarray[Any, Any], ...] = ()


# ---------------------------------------------------------------------------
# 面板几何：数据单位 ↔ pt
# ---------------------------------------------------------------------------


def _panel_geometry(
    figure: Any,
) -> tuple[tuple[float, float], tuple[float, float], tuple[float, float]]:
    """`(x_range, y_range, (宽 pt, 高 pt))`——**真实版面**的面板几何。"""
    build = build_plot(figure)
    if not build.panels:  # pragma: no cover - 单面板图一定有
        raise RuntimeError("基础图没有面板")
    layout = plot_layout(build, width_in=SIZE[0], height_in=SIZE[1], metrics=default_metrics())
    first = build.panels[0]
    box = layout.panel_boxes[first.panel]
    params = first.panel_params
    return (
        (float(params.x_range[0]), float(params.x_range[1])),
        (float(params.y_range[0]), float(params.y_range[1])),
        (box.width_cm / 2.54 * 72.0, box.height_cm / 2.54 * 72.0),
    )


def _panel(figure: Any) -> tuple[tuple[float, float, float, float], tuple[float, float]]:
    x_range, y_range, size_pt = _panel_geometry(figure)
    return (x_range[0], x_range[1], y_range[0], y_range[1]), size_pt


def _labels_table(result: LayoutResult) -> Any:
    return result.table


# ---------------------------------------------------------------------------
# 数据（全部内联、确定；不下载、不用随机数）
# ---------------------------------------------------------------------------

#: 1974 年 Motor Trend 车型的 `mpg` / `wt`（短名单，标签要能被看见）。
CARS = (
    ("Toyota Corolla", 33.9, 1.835),
    ("Fiat 128", 32.4, 2.200),
    ("Honda Civic", 30.4, 1.615),
    ("Lotus Europa", 30.4, 1.513),
    ("Fiat X1-9", 27.3, 1.935),
    ("Porsche 914-2", 26.0, 2.140),
    ("Merc 240D", 24.4, 3.190),
    ("Datsun 710", 22.8, 2.320),
    ("Merc 230", 22.8, 3.150),
    ("Toyota Corona", 21.5, 2.465),
    ("Hornet 4 Drive", 21.4, 3.215),
    ("Valiant", 18.1, 3.460),
    ("Chrysler Imperial", 14.7, 5.345),
    ("Camaro Z28", 13.3, 3.840),
    ("Cadillac Fleetwood", 10.4, 5.250),
    ("Lincoln Continental", 10.4, 5.424),
)

#: `economics` 风格的时间序列（1970–1981 的 12 个点，手写常量）。
YEARS = list(range(1970, 1982))
UNEMPLOY = [4.9, 5.9, 5.6, 4.9, 5.6, 8.5, 7.7, 7.1, 6.1, 5.8, 7.1, 7.4]
PSAVERT = [12.1, 11.7, 12.2, 12.3, 11.0, 11.3, 12.3, 12.7, 12.4, 11.9, 11.6, 11.2]

#: 折线图（行 17）的四条序列。
LINE_YEARS = [2018, 2019, 2020, 2021, 2022, 2023]
LINE_SERIES = {
    "North": [12.4, 13.1, 10.8, 14.2, 15.9, 16.4],
    "South": [8.1, 8.6, 7.2, 9.4, 10.1, 10.8],
    "East": [5.6, 6.2, 5.1, 6.8, 7.4, 8.2],
    "West": [3.1, 3.4, 2.9, 4.0, 4.6, 5.3],
}

#: 平行坐标（行 110）：5 根轴、6 个车型的原始值。
PARALLEL_AXES = ("price", "mpg", "cyl", "hp", "wt")
PARALLEL_ROWS = {
    "Toyota Corolla": [3.5, 33.9, 4.0, 65.0, 1.835],
    "Cadillac Fleetwood": [21.5, 10.4, 8.0, 205.0, 5.250],
    "Camaro Z28": [13.9, 13.3, 8.0, 245.0, 3.840],
    "Honda Civic": [9.4, 30.4, 4.0, 52.0, 1.615],
    "Merc 230": [10.4, 22.8, 4.0, 95.0, 3.150],
    "Lincoln Continental": [22.4, 10.4, 8.0, 215.0, 5.424],
}

#: 三组密度样本（手写常量：月消费额，单位 100 元）。
DENSITY_GROUPS = {
    "Group A": [1.2, 1.6, 1.8, 2.0, 2.1, 2.2, 2.4, 2.5, 2.7, 2.9, 3.1, 3.4],
    "Group B": [2.0, 2.3, 2.6, 2.8, 3.0, 3.2, 3.4, 3.6, 3.8, 4.0, 4.3, 4.7],
    "Group C": [3.2, 3.6, 3.9, 4.2, 4.4, 4.6, 4.9, 5.2, 5.5, 5.9, 6.4, 7.0],
}
DENSITY_COLOURS = {"Group A": "#4C78A8", "Group B": "#F58518", "Group C": "#54A24B"}
CARS_COLOURS = (
    "#4C72B0",
    "#DD8452",
    "#55A868",
    "#C44E52",
    "#8172B3",
    "#937860",
    "#DA8BC3",
    "#B07AA1",
)


def _cars_table() -> Any:
    return to_column_table(
        {
            "model": [row[0] for row in CARS],
            "mpg": [row[1] for row in CARS],
            "wt": [row[2] for row in CARS],
        }
    )


def _line_table() -> Any:
    rows: dict[str, list[Any]] = {"year": [], "value": [], "series": []}
    for name, values in LINE_SERIES.items():
        for year, value in zip(LINE_YEARS, values, strict=True):
            rows["year"].append(float(year))
            rows["value"].append(float(value))
            rows["series"].append(name)
    return to_column_table(rows)


def _gaussian_density(samples: list[float], grid: np.ndarray, bandwidth: float = 0.45):
    """一维高斯核密度（固定带宽，无随机数、无统计库）。"""
    values = np.asarray(samples, dtype=np.float64)[:, None]
    z = (grid[None, :] - values) / bandwidth
    kernels = np.exp(-0.5 * z * z) / (bandwidth * math.sqrt(2.0 * math.pi))
    return kernels.mean(axis=0)


# ---------------------------------------------------------------------------
# 行 1：散点 + 两条趋势线，标签沿曲线
# ---------------------------------------------------------------------------


def plot_1() -> Case:
    table = _cars_table()
    mpg = np.asarray(table.column("mpg").values, dtype=np.float64)
    wt = np.asarray(table.column("wt").values, dtype=np.float64)
    grid = np.linspace(1.4, 5.6, 48)
    linear = np.polyfit(wt, mpg, 1)
    quadratic = np.polyfit(wt, mpg, 2)
    linear_y = np.polyval(linear, grid)
    quadratic_y = np.polyval(quadratic, grid)

    base = (
        ggplot(table, aes(x="wt", y="mpg"))
        + geom_point(size=1.6, colour="#4C72B0", alpha=0.9)
        + geom_line(
            data=to_column_table({"wt": grid, "mpg": linear_y, "fit": ["linear"] * grid.size}),
            mapping=aes(x="wt", y="mpg", group="fit"),
            colour="#C44E52",
            linewidth=0.9,
            inherit_aes=False,
        )
        + geom_line(
            data=to_column_table(
                {"wt": grid, "mpg": quadratic_y, "fit": ["quadratic"] * grid.size}
            ),
            mapping=aes(x="wt", y="mpg", group="fit"),
            colour="#55A868",
            linewidth=0.9,
            inherit_aes=False,
        )
        + coord_cartesian(xlim=(1.3, 5.7), ylim=(9.0, 35.5))
        + theme_void()
        + _PLOT_MARGIN
        + labs(title="Scatter plot with trend lines and labels on top")
    )
    panel, size_pt = _panel(base)
    size = 9.07
    linear_result = textpath_layout(
        np.column_stack([grid, linear_y]),
        "linear trend",
        panel=panel,
        panel_size_pt=size_pt,
        size_pt=size,
        # 正偏移 = 屏幕上方：红线在上、绿线在下，各让出半个字高多一点。
        offset_pt=size * 0.62,
        just="centre",
    )
    quadratic_result = textpath_layout(
        np.column_stack([grid, quadratic_y]),
        "quadratic trend",
        panel=panel,
        panel_size_pt=size_pt,
        size_pt=size,
        offset_pt=-size * 0.62,
        just="centre",
    )
    figure = _add(
        base,
        (
            _glyph_layer(linear_result, "#C44E52"),
            _glyph_layer(quadratic_result, "#3E7D4F"),
        ),
    )
    return Case(
        figure,
        _combine(linear_result, quadratic_result),
        (
            np.column_stack([grid, linear_y]),
            np.column_stack([grid, quadratic_y]),
        ),
    )


def _glyph_layer(result: LayoutResult, colour: str) -> Any:
    """逐 glyph `text` 节点：一列一个标签，`angle` 走美学。"""
    return geom_text(
        data=result.table,
        mapping=aes(x="x", y="y", label="label", angle="angle"),
        size=_mm(float(result.meta["size_pt"])),
        colour=colour,
        fontface="bold",
        inherit_aes=False,
    )


def _combine(*results: LayoutResult) -> LayoutResult:
    """把多条 textpath 的结果并成一条（表按出现顺序拼接，附 ``path_id``）。"""
    table_rows = sum(int(result.table.nrows) for result in results)
    columns = ("x", "y", "label", "angle", "label_id", "glyph_index", "arc_pt")
    stacked: dict[str, Any] = {
        name: np.concatenate([np.asarray(result.table.column(name).values) for result in results])
        for name in columns
    }
    stacked["path_id"] = np.concatenate(
        [
            np.full(int(result.table.nrows), index, dtype=np.float64)
            for index, result in enumerate(results)
        ]
    )
    combined = {
        "max_anchor_error_pt": max(float(result.meta["max_anchor_error_pt"]) for result in results),
        "max_offset_error_pt": max(float(result.meta["max_offset_error_pt"]) for result in results),
        "kerning_delta_pt": tuple(
            delta for result in results for delta in result.meta["kerning_delta_pt"]
        ),
        "n_glyphs": table_rows,
        "n_labels": sum(int(result.meta["n_labels"]) for result in results),
        "path_length_pt": tuple(float(result.meta["path_length_pt"]) for result in results),
        "advance_pt": tuple(advance for result in results for advance in result.meta["advance_pt"]),
        "size_pt": float(results[0].meta["size_pt"]),
        # 同一张图上所有 textpath 共用一份面板几何；验收的 bbox / 距离换算要用它。
        "panel_size_pt": tuple(results[0].meta["panel_size_pt"]),
        "offset_pt": float(results[0].meta["offset_pt"]),
    }
    return LayoutResult(
        table=assemble_table(stacked, nrows=table_rows),
        bounds=results[0].bounds,
        kind="textpath",
        order=tuple(range(table_rows)),
        meta=combined,
    )


# ---------------------------------------------------------------------------
# 行 2 / 3：散点 + 避让标签
# ---------------------------------------------------------------------------


def _scatter_base() -> Any:
    return (
        ggplot(_cars_table(), aes(x="wt", y="mpg"))
        + geom_point(size=2.2, colour="#4C72B0", alpha=0.85)
        + coord_cartesian(xlim=(1.3, 5.7), ylim=(9.0, 35.5))
        + theme_void()
        + _PLOT_MARGIN
    )


def plot_2() -> Case:
    base = _scatter_base() + labs(title="Scatterplot with automatic text repel")
    table = _cars_table()
    panel, size_pt = _panel(base)
    size = 8.5
    result = repel_labels(
        table.column("wt").values,
        table.column("mpg").values,
        table.column("model").values,
        panel=panel,
        panel_size_pt=size_pt,
        size_pt=size,
        margin_pt=MARGIN_PT,
        point_padding_pt=2.2,
        step_pt=4.5,
        metrics=default_metrics(),
    )
    return Case(_add(base, _repel_layers(result)), result)


def plot_3() -> Case:
    table = _cars_table()
    mpg = np.asarray(table.column("mpg").values, dtype=np.float64)
    wt = np.asarray(table.column("wt").values, dtype=np.float64)
    grid = np.linspace(1.3, 5.7, 64)
    fit = np.polyval(np.polyfit(wt, mpg, 2), grid)
    base = (
        ggplot(table, aes(x="wt", y="mpg"))
        + geom_point(size=2.0, colour="#8C8C8C", alpha=0.8)
        + geom_line(
            data=to_column_table({"wt": grid, "mpg": fit, "fit": ["quadratic"] * grid.size}),
            mapping=aes(x="wt", y="mpg", group="fit"),
            colour="#C44E52",
            linewidth=1.1,
            inherit_aes=False,
        )
        + coord_cartesian(xlim=(1.3, 5.7), ylim=(9.0, 35.5))
        + theme_void()
        + _PLOT_MARGIN
        + labs(title="Scatterplot with regression fit and text repel")
    )
    panel, size_pt = _panel(base)
    # 只标残差最大的 8 个点，和原例「只标离群车」的意图一致。
    residual = mpg - np.polyval(np.polyfit(wt, mpg, 2), wt)
    chosen = np.argsort(-np.abs(residual))[:8]
    size = 8.5
    result = repel_labels(
        wt[chosen],
        mpg[chosen],
        table.column("model").values[chosen],
        panel=panel,
        panel_size_pt=size_pt,
        size_pt=size,
        margin_pt=MARGIN_PT,
        point_padding_pt=2.2,
        step_pt=4.5,
        obstacles=(wt, mpg, 1.2),
        metrics=default_metrics(),
    )
    return Case(_add(base, _repel_layers(result)), result)


def _repel_layers(result: LayoutResult) -> tuple[Any, ...]:
    """标签 + 引线；引线只为真正移开的标签画。"""
    layers: list[Any] = [
        geom_text(
            data=_labels_table(result),
            mapping=aes(x="x", y="y", label="label"),
            size=_mm(float(result.meta["size_pt"])),
            colour="#222222",
            inherit_aes=False,
        )
    ]
    leaders = result.layers.get("leaders")
    if leaders is not None and leaders.nrows:
        layers.append(
            geom_segment(
                data=leaders,
                mapping=aes(x="x", y="y", xend="xend", yend="yend"),
                colour="#9A9A9A",
                linewidth=0.45,
                inherit_aes=False,
            )
        )
    return tuple(layers)


def _add(figure: Any, layers: tuple[Any, ...]) -> Any:
    for layer in layers:
        figure = figure + layer
    return figure


# ---------------------------------------------------------------------------
# 行 7：连线散点（时间路径）
# ---------------------------------------------------------------------------


def plot_7() -> Case:
    table = to_column_table(
        {
            "year": [float(year) for year in YEARS],
            "unemploy": [float(value) for value in UNEMPLOY],
            "label": [str(year) for year in YEARS],
        }
    )
    base = (
        ggplot(table, aes(x="year", y="unemploy"))
        + geom_path(colour="#B0B0B0", linewidth=0.8)
        + geom_point(size=2.0, colour="#4C72B0")
        + coord_cartesian(xlim=(1969.0, 1984.0), ylim=(3.8, 9.4))
        + theme_void()
        + _PLOT_MARGIN
        + labs(title="Connected scatterplot with R and ggplot2")
    )
    panel, size_pt = _panel(base)
    size = 8.0
    result = repel_labels(
        table.column("year").values,
        table.column("unemploy").values,
        table.column("label").values,
        panel=panel,
        panel_size_pt=size_pt,
        size_pt=size,
        margin_pt=MARGIN_PT,
        point_padding_pt=2.0,
        step_pt=3.5,
        obstacles=(table.column("year").values, table.column("unemploy").values, 1.0),
        metrics=default_metrics(),
    )
    return Case(_add(base, _repel_layers(result)), result)


# ---------------------------------------------------------------------------
# 行 9：密度曲线 + 沿曲线标签
# ---------------------------------------------------------------------------


#: 密度曲线取峰两侧多宽（网格点数；281 点覆盖 7 个单位，44 点 ≈ ±1.1）。
#: 取宽一点是有意的：标签按弧长居中落在**峰顶的平段**上，切线接近水平、读起来
#: 顺；窗口只影响「哪段线算路径」，不影响画出的曲线本身。
DENSITY_WINDOW = 44


def _density_path(samples: list[float], grid: np.ndarray) -> np.ndarray:
    density = _gaussian_density(samples, grid)
    peak = int(np.argmax(density))
    low = max(peak - DENSITY_WINDOW, 0)
    high = min(peak + DENSITY_WINDOW, grid.size - 1)
    return np.column_stack([grid[low : high + 1], density[low : high + 1]])


def plot_9() -> Case:
    grid = np.linspace(0.6, 7.6, 281)
    curves = {name: _gaussian_density(values, grid) for name, values in DENSITY_GROUPS.items()}
    rows: dict[str, list[Any]] = {"x": [], "y": [], "group": []}
    for name, density in curves.items():
        rows["x"].extend(grid.tolist())
        rows["y"].extend(density.tolist())
        rows["group"].extend([name] * grid.size)
    table = to_column_table(rows)
    base = (
        ggplot(table, aes(x="x", y="y", group="group", colour="group"))
        + geom_line(linewidth=1.0)
        + scale_colour_manual(values=DENSITY_COLOURS, name="group")
        + coord_cartesian(xlim=(0.5, 7.7), ylim=(0.0, 0.62))
        + theme_void()
        # 图例必须在**量面板几何之前**关掉：留着图例会占走右侧宽度，面板变窄，
        # 布局按那个尺寸算出来的坐标落不到最终图上（文字会整体偏出曲线）。
        + theme(**{"legend.position": "none"})
        + _PLOT_MARGIN
        + labs(title="Density plot with labels on lines")
    )
    panel, size_pt = _panel(base)
    size = 8.5
    results = []
    paths = []
    figure = base
    for name, values in DENSITY_GROUPS.items():
        path = _density_path(values, grid)
        result = textpath_layout(
            path,
            f"{name}, n={len(values)}",
            panel=panel,
            panel_size_pt=size_pt,
            size_pt=size,
            offset_pt=-size * 0.6,
            just="centre",
        )
        results.append(result)
        paths.append(path)
        figure = figure + _glyph_layer(result, DENSITY_COLOURS[name])
    return Case(figure, _combine(*results), tuple(paths))


# ---------------------------------------------------------------------------
# 行 17：线尾标签（富文本降级为纯文本）
# ---------------------------------------------------------------------------


def plot_17() -> Case:
    table = _line_table()
    base = (
        ggplot(table, aes(x="year", y="value", colour="series", group="series"))
        + geom_line(linewidth=1.0)
        + geom_point(size=1.4)
        + scale_colour_manual(
            values=dict(zip(LINE_SERIES, CARS_COLOURS, strict=False)), name="series"
        )
        + coord_cartesian(xlim=(2017.6, 2024.2), ylim=(2.0, 17.6))
        + theme_void()
        + theme(**{"legend.position": "none"})
        + _PLOT_MARGIN
        + labs(title="Line chart with labels at end of lines")
    )
    panel, size_pt = _panel(base)
    last_year = float(LINE_YEARS[-1])
    x = [last_year + 0.35] * len(LINE_SERIES)
    y = [float(values[-1]) for values in LINE_SERIES.values()]
    size = 8.3
    result = repel_labels(
        x,
        y,
        list(LINE_SERIES),
        panel=panel,
        panel_size_pt=size_pt,
        size_pt=size,
        margin_pt=MARGIN_PT,
        point_padding_pt=1.6,
        step_pt=3.0,
        obstacles=(
            [last_year] * len(LINE_SERIES),
            y,
            1.0,
        ),
        metrics=default_metrics(),
    )
    return Case(_add(base, _repel_layers(result)), result)


# ---------------------------------------------------------------------------
# 行 110：平行坐标
# ---------------------------------------------------------------------------


def plot_110() -> Case:
    names = list(PARALLEL_ROWS)
    raw = np.asarray([PARALLEL_ROWS[name] for name in names], dtype=np.float64)
    low = raw.min(axis=0)
    high = raw.max(axis=0)
    span = np.where(high - low <= 0.0, 1.0, high - low)
    normalised = (raw - low) / span
    axis_x = np.arange(len(PARALLEL_AXES), dtype=np.float64)

    rows: dict[str, list[Any]] = {"axis": [], "value": [], "name": []}
    for name, series in zip(names, normalised, strict=True):
        rows["axis"].extend(axis_x.tolist())
        rows["value"].extend(series.tolist())
        rows["name"].extend([name] * axis_x.size)
    table = to_column_table(rows)
    axis_table = to_column_table(
        {
            "x": axis_x,
            "ymin": [0.0] * axis_x.size,
            "ymax": [1.0] * axis_x.size,
            "label": list(PARALLEL_AXES),
        }
    )
    base = (
        ggplot(table, aes(x="axis", y="value", group="name", colour="name"))
        + geom_line(linewidth=0.9, alpha=0.9)
        + geom_point(size=1.2)
        + geom_segment(
            data=axis_table,
            mapping=aes(x="x", y="ymin", xend="x", yend="ymax"),
            colour="#BDBDBD",
            linewidth=0.6,
            inherit_aes=False,
        )
        + scale_colour_manual(values=dict(zip(names, CARS_COLOURS, strict=False)), name="model")
        + coord_cartesian(xlim=(-0.55, len(PARALLEL_AXES) - 0.05), ylim=(-0.08, 1.08))
        + theme_void()
        + theme(**{"legend.position": "none"})
        + _PLOT_MARGIN
        + labs(title="Parallel coordinates chart with ggplot2")
    )
    panel, size_pt = _panel(base)
    size = 7.6
    result = repel_labels(
        [float(axis_x[-1])] * len(names),
        [float(series[-1]) for series in normalised],
        names,
        panel=panel,
        panel_size_pt=size_pt,
        size_pt=size,
        margin_pt=MARGIN_PT,
        point_padding_pt=1.4,
        step_pt=3.0,
        obstacles=(
            [float(axis_x[-1])] * len(names),
            [float(series[-1]) for series in normalised],
            0.9,
        ),
        metrics=default_metrics(),
    )
    return Case(_add(base, _repel_layers(result)), result)


PLOTS: dict[int, Any] = {
    1: plot_1,
    2: plot_2,
    3: plot_3,
    7: plot_7,
    9: plot_9,
    17: plot_17,
    110: plot_110,
}


# ---------------------------------------------------------------------------
# 验收
# ---------------------------------------------------------------------------


def _scene(case: Case) -> Any:
    """场景用**布局同一份**度量（兜底表）：这就是浏览器查看器收到的那份 IR。"""
    return build_scene({"plot": case.figure, "size": list(SIZE)}, metrics=default_metrics())


def _scene_bytes(case: Case) -> int:
    return len(encode(_scene(case)))


def _text_nodes(case: Case) -> int:
    return sum(1 for node in walk(_scene(case).root) if node.kind.value == "text")


def _box_geometry(case: Case) -> tuple[Any, ...]:
    """验收只用布局自己的面板几何：与生成时同一份数字。"""
    meta = case.layout.meta
    if "panel_size_pt" in meta:
        width, height = meta["panel_size_pt"]
    else:
        raise RuntimeError("布局结果里没有 panel_size_pt，无法断 bbox")
    return float(width), float(height)


def _pair_gap(pen_x: float, pen_y: float) -> float:
    """两个轴对齐框的最近距离（pt）：负数表示重叠，绝对值是重叠深度。

    ``pen_x`` / ``pen_y`` 是每根轴上的「互相侵入量」= 两个半宽之和 − 中心距。
    >0 表示这一轴压住了；两轴都 >0 才是真的重叠（取较小的侵入量当深度），
    否则两框之间的空隙是两根轴剩余空隙的欧氏距离。
    """
    if pen_x > 0.0 and pen_y > 0.0:
        return -min(pen_x, pen_y)
    return math.hypot(max(-pen_x, 0.0), max(-pen_y, 0.0))


def _self_test_gap() -> None:
    """`_pair_gap` 的符号自检：重叠、单轴重叠、完全分开三种情形。

    验收数字全靠这一个公式；符号写反会让「80 对相撞」和「0 对」互换而没人发现
    （本项目就踩过一次），所以它在 `--check` 里先跑一遍。
    """
    assert _pair_gap(5.0, 5.0) == -5.0
    assert _pair_gap(5.0, -2.0) == 2.0
    assert abs(_pair_gap(-3.0, -4.0) - 5.0) < 1e-12
    assert _pair_gap(-3.0, 4.0) == 3.0


def _gaps(case: Case, metrics: Any = None) -> tuple[float, int, float]:
    """`(最小间隙 pt, 重叠对数, 最大重叠深度 pt)`——按 1 pt 余量的外扩框算。

    ``metrics`` 换度量口径：布局用兜底表（跨端同一份），渲染用设备自己的排版。
    ``--check`` 两边都量一遍，取更差的那个报出来。
    """
    table = case.layout.table
    widths, heights = label_sizes(
        table.column("label").values,
        size_pt=float(case.layout.meta["size_pt"]),
        metrics=metrics if metrics is not None else default_metrics(),
    )
    angles = np.asarray(table.column("angle").values, dtype=np.float64)
    radians = np.radians(angles)
    half_w = (widths * np.abs(np.cos(radians)) + heights * np.abs(np.sin(radians))) / 2.0
    half_h = (widths * np.abs(np.sin(radians)) + heights * np.abs(np.cos(radians))) / 2.0
    x = np.asarray(table.column("x").values, dtype=np.float64)
    y = np.asarray(table.column("y").values, dtype=np.float64)

    xmin, ymin, xmax, ymax = case.layout.bounds
    width_pt, height_pt = _box_geometry(case)
    scale_x = width_pt / (xmax - xmin)
    scale_y = height_pt / (ymax - ymin)

    margin = float(case.layout.meta.get("margin_pt", MARGIN_PT))
    inflate_w = half_w + margin / 2.0
    inflate_h = half_h + margin / 2.0

    worst_overlap = 0.0
    overlaps = 0
    minimum_gap = np.inf
    for left in range(x.size):
        for right in range(left + 1, x.size):
            pen_x = float(inflate_w[left] + inflate_w[right] - abs(x[left] - x[right]) * scale_x)
            pen_y = float(inflate_h[left] + inflate_h[right] - abs(y[left] - y[right]) * scale_y)
            gap = _pair_gap(pen_x, pen_y)
            if gap < 0.0:
                overlaps += 1
                worst_overlap = max(worst_overlap, -gap)
            minimum_gap = min(minimum_gap, gap)
    return (
        float(minimum_gap) if np.isfinite(minimum_gap) else float("inf"),
        overlaps,
        worst_overlap,
    )


def _final_geometry_matches(case: Case) -> list[str]:
    """最终图的面板几何必须等于布局用的那份（否则标签会整体偏出）。

    这条断言是整条链路的地基：布局把「数据坐标 → pt」算在 ``_panel(base)`` 上，
    而渲染用的是**加了标签层之后**的图。只要两边的面板范围 / 物理尺寸有任何
    一点不同（比如图例被后加的 ``theme()`` 关掉、标题换了行数），标签落点就会
    系统性偏移——这种错在只看布局 meta 的验收里是看不出来的。
    """
    x_range, y_range, size_pt = _panel_geometry(case.figure)
    xmin, ymin, xmax, ymax = case.layout.bounds
    width_pt, height_pt = _box_geometry(case)
    problems: list[str] = []
    for name, expected, actual in (
        ("x_range", (xmin, xmax), x_range),
        ("y_range", (ymin, ymax), y_range),
        ("panel_size_pt", (width_pt, height_pt), size_pt),
    ):
        if max(abs(a - b) for a, b in zip(expected, actual, strict=True)) > 1e-6:
            problems.append(f"{name} 布局 {expected} != 最终图 {actual}")
    return problems


def _inside_panel(case: Case, metrics: Any = None) -> float:
    """所有标签 bbox 超出面板的最大距离（pt，0 表示全在面板内）。"""
    table = case.layout.table
    widths, heights = label_sizes(
        table.column("label").values,
        size_pt=float(case.layout.meta["size_pt"]),
        metrics=metrics if metrics is not None else default_metrics(),
    )
    angles = np.radians(np.asarray(table.column("angle").values, dtype=np.float64))
    half_w = (widths * np.abs(np.cos(angles)) + heights * np.abs(np.sin(angles))) / 2.0
    half_h = (widths * np.abs(np.sin(angles)) + heights * np.abs(np.cos(angles))) / 2.0
    x = np.asarray(table.column("x").values, dtype=np.float64)
    y = np.asarray(table.column("y").values, dtype=np.float64)
    xmin, ymin, xmax, ymax = case.layout.bounds
    width_pt, height_pt = _box_geometry(case)
    scale_x = width_pt / (xmax - xmin)
    scale_y = height_pt / (ymax - ymin)
    left = (x - xmin) * scale_x - half_w
    right = width_pt - ((x - xmin) * scale_x + half_w)
    top = (ymax - y) * scale_y - half_h
    bottom = height_pt - ((ymax - y) * scale_y + half_h)
    excess = np.maximum.reduce(
        [
            np.maximum(0.0, -left),
            np.maximum(0.0, -right),
            np.maximum(0.0, -top),
            np.maximum(0.0, -bottom),
        ]
    )
    return float(excess.max()) if excess.size else 0.0


def _point_path_distance(point: np.ndarray[Any, Any], path: np.ndarray[Any, Any]) -> float:
    """点到折线的最短距离（pt）；折线至少两点。"""
    starts = path[:-1]
    vectors = path[1:] - starts
    lengths = np.sum(vectors * vectors, axis=1)
    safe = np.where(lengths <= 0.0, 1.0, lengths)
    ratios = np.clip(np.sum((point - starts) * vectors, axis=1) / safe, 0.0, 1.0)
    feet = starts + vectors * ratios[:, None]
    return float(np.min(np.hypot(*(feet - point).T)))


def _path_offsets(case: Case) -> float:
    """沿路径文字：每个 glyph 锚点到**原始折线**的距离与 ``|offset_pt|`` 的最大差。

    这是与 ``textpath_layout`` 自己的弧长反演**互相独立**的度量：把数据坐标的
    折线和 glyph 锚点都用最终图的面板几何换到 pt，再量点到折线的距离。它同时
    验了三件事——锚点在曲线上、垂直偏移量对、面板几何没算错。
    """
    table = case.layout.table
    x = np.asarray(table.column("x").values, dtype=np.float64)
    y = np.asarray(table.column("y").values, dtype=np.float64)
    path_id = np.asarray(table.column("path_id").values, dtype=np.int64)
    xmin, ymin, xmax, ymax = case.layout.bounds
    width_pt, height_pt = _box_geometry(case)
    scale_x = width_pt / (xmax - xmin)
    scale_y = height_pt / (ymax - ymin)

    def to_pt(points: np.ndarray[Any, Any]) -> np.ndarray[Any, Any]:
        return np.column_stack(
            [
                (points[:, 0] - xmin) * scale_x,
                (ymax - points[:, 1]) * scale_y,
            ]
        )

    paths = [to_pt(np.asarray(path, dtype=np.float64)) for path in case.paths]
    anchors = to_pt(np.column_stack([x, y]))
    expected = abs(float(case.layout.meta["offset_pt"]))
    worst = 0.0
    for index, point in enumerate(anchors):
        distance = _point_path_distance(point, paths[int(path_id[index])])
        worst = max(worst, abs(distance - expected))
    return worst


def _renderer_metrics() -> Any:
    """设备侧的度量（`ggsave` 真正画字时用的那份）。

    布局跑在兜底表上（浏览器 / 服务端同一份），但 PNG / SVG 里的字宽由设备自己
    排版决定。两者的拉丁字宽在本仓库是同一个数（兜底表就是从这些字面生成的），
    但「同一个数」不该只靠注释担保——`--check` 用这份度量把 bbox 再量一遍。
    """
    try:
        from ggskia.text import ShaperMetrics
    except Exception:  # pragma: no cover - 没有 skia 的环境只跑兜底口径
        return None
    return ShaperMetrics()


def check() -> int:
    problems: list[str] = []
    _self_test_gap()
    render_metrics = _renderer_metrics()
    worst_render_gap = float("inf")
    for row in ROWS:
        case = PLOTS[row]()
        size = _scene_bytes(case)
        again = _scene_bytes(PLOTS[row]())
        digest = hashlib.sha256(encode(_scene(case))).hexdigest()
        digest_again = hashlib.sha256(encode(_scene(PLOTS[row]()))).hexdigest()
        nodes = _text_nodes(case)
        meta = case.layout.meta
        iterations = meta.get("iterations")
        relax = (
            f"iter {int(iterations):>3}  residual {float(meta.get('max_overlap_pt', 0.0)):.3e} pt"
            if iterations is not None
            else "沿路径布局（无迭代 / 无残余重叠指标）"
        )
        print(f"row {row:>3}  IR {size:>6} B  text nodes {nodes:>3}  {relax}")
        if size != again:
            problems.append(f"行 {row}: 两次构建 IR 字节数不同（{size} != {again}）")
        if digest != digest_again:
            problems.append(f"行 {row}: 两次构建 sha256 不同（不满足确定性）")
        if size > IR_LIMIT:
            problems.append(f"行 {row}: IR {size} B > {IR_LIMIT} B（单图预算 100 KiB）")
        for detail in _final_geometry_matches(case):
            problems.append(f"行 {row}: 最终图与布局的面板几何不一致（{detail}）")
        if case.layout.kind == "repel":
            if not bool(meta["converged"]):
                problems.append(
                    f"行 {row}: {int(meta['iterations'])} 轮后仍未收敛，残余重叠 "
                    f"{float(meta['max_overlap_pt']):.3e} pt"
                )
            if int(meta["iterations"]) > 200:
                problems.append(f"行 {row}: 迭代 {int(meta['iterations'])} 次 > 200")
            gap, overlaps, worst = _gaps(case)
            excess = _inside_panel(case)
            print(
                f"         最小实际间隙 {gap + float(meta['margin_pt']):+.3f} pt"
                f"（含 1 pt 余量 {gap:+.4f}）  重叠对 {overlaps}  "
                f"最大残余 {worst:.3e} pt  引线 {int(meta['n_leaders'])}"
                f"  出界 {excess:.3e} pt"
            )
            if overlaps or gap < -1e-6:
                problems.append(f"行 {row}: {overlaps} 对标签 bbox 仍相撞（最小间隙 {gap:.4f} pt）")
            if excess > 1e-6:
                problems.append(f"行 {row}: 标签 bbox 超出面板 {excess:.3e} pt")
            if render_metrics is not None:
                render_gap, render_overlaps, render_worst = _gaps(case, render_metrics)
                render_excess = _inside_panel(case, render_metrics)
                worst_render_gap = min(worst_render_gap, render_gap)
                print(
                    f"         设备度量再量：最小实际间隙 "
                    f"{render_gap + float(meta['margin_pt']):+.3f} pt  重叠对 "
                    f"{render_overlaps}  最大残余 {render_worst:.3e} pt  "
                    f"出界 {render_excess:.3e} pt"
                )
                if render_overlaps or render_gap < -1e-6:
                    problems.append(
                        f"行 {row}: 设备度量下 {render_overlaps} 对标签相撞"
                        f"（最小间隙 {render_gap:.4f} pt）"
                    )
                if render_excess > 1e-6:
                    problems.append(f"行 {row}: 设备度量下标签超出面板 {render_excess:.3e} pt")
        else:
            error = float(meta["max_anchor_error_pt"])
            offset_error = float(meta["max_offset_error_pt"])
            path_error = _path_offsets(case)
            print(
                f"         glyph 锚点偏差 {error:.3e} pt  offset 偏差 "
                f"{offset_error:.3e} pt  点到折线偏差 {path_error:.3e} pt  "
                f"标签 {int(meta['n_labels'])} 条"
            )
            if path_error > ANCHOR_LIMIT_PT:
                problems.append(
                    f"行 {row}: glyph 锚点到折线距离与 offset 差 {path_error:.3e} pt"
                    f" > {ANCHOR_LIMIT_PT} pt"
                )
            if error > ANCHOR_LIMIT_PT:
                problems.append(f"行 {row}: glyph 锚点偏差 {error:.3e} pt > {ANCHOR_LIMIT_PT} pt")
            # 逐 glyph 一个**锚点**；`geom_text` 会把 (hjust, vjust, angle) 相同的
            # 行合进同一个 text 节点（node 支持多标签），所以节点数 ≤ glyph 数 + 1
            # （标题）。超过就说明角度没有被合并、IR 会按 glyph 数线性膨胀。
            if nodes > int(meta["n_glyphs"]) + 1:
                problems.append(
                    f"行 {row}: text 节点 {nodes} > glyph 数 {int(meta['n_glyphs'])} + 1"
                )
    if problems:
        for problem in problems:
            print(f"FAIL {problem}", file=sys.stderr)
        return 1
    print(
        "ok: 7 例 IR 均 < 100 KiB；避让 0 对重叠（1 pt 余量）、收敛 ≤200 轮"
        f"（设备度量下最小实际间隙 {worst_render_gap + MARGIN_PT:+.3f} pt）；"
        "沿路径 glyph 锚点偏差 ≤0.5 pt；两次构建 sha256 一致"
    )
    return 0


def render(directory: Path, rows: tuple[int, ...] = ROWS) -> int:
    from gg4py import ggsave

    directory.mkdir(parents=True, exist_ok=True)
    for row in rows:
        case = PLOTS[row]()
        for suffix in ("svg", "png"):
            target = directory / f"{row:03d}-{SLUGS[row]}.{suffix}"
            ggsave(case.figure, target, width=SIZE[0], height=SIZE[1])
            print(f"row {row:>3}  → {target}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--only", type=int, nargs="+", default=None, metavar="ROW")
    parser.add_argument(
        "--out", type=Path, default=_HERE / "out", metavar="DIR", help="逐例产物目录"
    )
    options = parser.parse_args(argv)
    if options.check:
        return check()
    rows = ROWS if options.only is None else tuple(sorted(options.only))
    unknown = [row for row in rows if row not in PLOTS]
    if unknown:
        parser.error(f"未知行号：{unknown}（可用：{', '.join(str(row) for row in ROWS)}）")
    return render(options.out, rows)


if __name__ == "__main__":
    raise SystemExit(main())
