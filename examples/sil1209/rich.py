"""SIL-1229 · B3-RICH：4 例富文本 runs + 自适应字号（计划 §6.8）。

富文本解析在 ``src/ggcore/rich.py``，落字在 ``ggcore.geom.text.rich_text_grobs()``
（``geom_text(rich = TRUE)`` 是 opt-in，默认路径不动），tile 内自适应字号在
``ggcore.layout.treemap.fit_labels()``。本文件只负责把四例画出来并跑 T3 验收。

| 行号 | 函数 | 图形 | 富文本 / 字号能力 |
| ---: | --- | --- | --- |
| 14 | ``plot_14()`` | 山脊图 + 内嵌标注 | 粗体 + 彩色 span + 上标 |
| 19 | ``plot_19()`` | 折线小多图 | 每面板一条富文本注解（含上标） |
| 87 | ``plot_87()`` | 华夫图（10×10） | 粗体类别 + 下标 ``CO<sub>2</sub>`` |
| 105 | ``plot_105()`` | 矩形树图 + 标注 | 自适应字号 + 省略号截断 + 粗体标签 |

命令：

```
pixi run examples:sil1209:rich            # 逐例写 out/<行号>-<slug>.{svg,png}
pixi run examples:sil1209:rich -- --only 105
pixi run examples:sil1209:rich:check      # 逐例断言 + 双度量 + IR 预算 + 确定性
```

对拍口径：``refs-ext-text``（``r-ggtext`` / ``r-ggrepel`` / ``r-geomtextpath``）
在 ``pixi.toml`` 里没有 feature，按计划 §2.1 退 **T3**——逐例断言 + 双渲染器
门槛（兜底表度量 vs 设备 ``ShaperMetrics``）+ 源站截图人工签收。回退理由写在
``docs/notes/sil1209-examples.md`` 的 B3-RICH 小节，源站入口在 ``SOURCE`` 表里，
``--check`` 结束时也会打印出来，签收时直接按行号对图。
"""

from __future__ import annotations

import argparse
import hashlib
import math
import statistics
import sys
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent
_SRC = _HERE.parents[1] / "src"
for _path in (str(_SRC), str(_HERE)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import numpy as np

from ggcore.build import build_plot
from ggcore.geom.scene import plot_layout, scene_from_plot
from ggcore.geom.text import rich_text_width
from ggcore.ir import encode
from ggcore.layout import assemble_table
from ggcore.layout.treemap import FittedLabel, fit_labels, treemapify
from ggcore.metrics.fallback import default_metrics
from ggcore.plot import (
    aes,
    annotate,
    coord_fixed,
    facet_wrap,
    geom_line,
    geom_point,
    geom_polygon,
    geom_rect,
    geom_text,
    geom_tile,
    ggplot,
    labs,
    scale_fill_manual,
    scale_x_continuous,
    scale_y_continuous,
    theme_void,
)
from ggcore.plotspec import build_scene
from ggcore.rich import parse, plain_text
from ggcore.theme import theme
from ggio.frame import to_column_table

SIZE = (4.0, 3.0)
ROWS = (14, 19, 87, 105)
#: 单图 IR 预算（计划 §2 的「示例 IR 单图 ≤ 512 KiB」）。
IR_LIMIT = 512 * 1024
#: 富文本验收线：run 累计 advance 与整段文本误差 ≤ 0.5%（计划 §6.8）。
ADVANCE_TOL = 0.005
#: 富文本标注的基准字号（pt）。`geom_text` 默认单位是 mm，所有示例显式写 `size.unit`。
BASE_PT = 7.0
SCRIPT_PT = 10.0

SLUGS = {
    14: "ridgeline-rich",
    19: "small-multiple-rich",
    87: "waffle-subscript",
    105: "treemap-fit",
}

#: 源站截图入口（T3 人工签收用；源站按标题检索，图名与 SIL-1209 映射表一致）。
SOURCE = {
    14: ("Ridgeline plot with inside plot and annotations", "https://r-graph-gallery.com/"),
    19: ("Line chart with small multiple", "https://r-graph-gallery.com/"),
    87: ("Waffle chart for evolution", "https://r-graph-gallery.com/"),
    105: ("Treemap with annotations, labels and colors", "https://r-graph-gallery.com/"),
}

_NO_LEGEND = {"legend.position": "none"}
PALETTE_14 = {
    "2021": "#4e79a7",
    "2022": "#f28e2b",
    "2023": "#59a14f",
    "2024": "#e15759",
}
PALETTE_87 = {
    "Coal": "#264653",
    "Gas": "#2a9d8f",
    "Solar": "#e9c46a",
    "Wind": "#e76f51",
}
PALETTE_105 = {
    "Asia": "#4e79a7",
    "Europe": "#59a14f",
    "North America": "#f28e2b",
    "South America": "#e15759",
    "Africa": "#9c755f",
}


# ---------------------------------------------------------------------------
# 确定性的小数据（无随机数，跨平台一致）
# ---------------------------------------------------------------------------


def _normal(count: int, mu: float, sd: float) -> list[float]:
    dist = statistics.NormalDist()
    return [mu + sd * dist.inv_cdf((index + 0.5) / count) for index in range(count)]


def _linspace(low: float, high: float, count: int) -> list[float]:
    if count <= 1:
        return [low]
    step = (high - low) / (count - 1)
    return [low + step * index for index in range(count)]


def _kde(samples: list[float], grid: list[float], bandwidth: float) -> list[float]:
    count = len(samples)
    scale = 1.0 / (count * bandwidth * math.sqrt(2.0 * math.pi))
    out: list[float] = []
    for point in grid:
        total = 0.0
        for sample in samples:
            z = (point - sample) / bandwidth
            total += math.exp(-0.5 * z * z)
        out.append(scale * total)
    return out


GROUPS_14 = {
    "2021": _normal(60, 2.4, 0.55),
    "2022": _normal(60, 3.1, 0.62),
    "2023": _normal(60, 3.8, 0.58),
    "2024": _normal(60, 4.4, 0.70),
}
YEARS_19 = list(range(2015, 2025))
SERIES_19 = {
    "North": [12.0, 13.4, 13.1, 15.2, 16.8, 17.1, 18.9, 20.2, 21.6, 23.4],
    "South": [8.0, 8.6, 9.9, 9.7, 10.8, 12.1, 11.9, 13.4, 14.9, 15.6],
    "West": [6.2, 6.9, 7.4, 8.8, 9.1, 10.4, 11.9, 12.2, 13.9, 15.1],
}
COUNTS_87 = {"Coal": 38, "Gas": 27, "Solar": 22, "Wind": 13}
TREEMAP_105 = {
    "name": [
        "China",
        "United States",
        "Japan",
        "Germany",
        "India",
        "United Kingdom",
        "France",
        "Brazil",
        "Italy",
        "Canada",
    ],
    "continent": [
        "Asia",
        "North America",
        "Asia",
        "Europe",
        "Asia",
        "Europe",
        "Europe",
        "South America",
        "Europe",
        "North America",
    ],
    "gdp": [19.9, 19.4, 5.1, 4.5, 3.5, 3.3, 3.0, 2.1, 2.0, 1.9],
}

#: 行 14 / 19 / 87 的注解标签（逐例断言用；行 105 的标签由 ``_treemap_labels()`` 生成）。
RICH_LABELS: dict[int, list[str]] = {
    14: [
        '**2021** <span style="color:#4e79a7">μ 2.4</span>',
        '**2022** <span style="color:#f28e2b">μ 3.1</span>',
        '**2023** <span style="color:#59a14f">μ 3.8</span>',
        '**2024** <span style="color:#e15759">μ 4.4</span>',
        "**R<sup>2</sup>** = 0.93",
    ],
    19: [
        "**R<sup>2</sup>** = 0.98",
        "**R<sup>2</sup>** = 0.97",
        '**West** <span style="color:#5b8ff9">+143%</span>',
    ],
    87: [
        "**Coal**",
        "**Gas**",
        "**Solar**",
        "**Wind**",
        '**Energy mix** <span style="color:#e76f51">2024</span>: CO<sub>2</sub> −12%',
    ],
}


# ---------------------------------------------------------------------------
# 行 14：山脊图 + 内嵌富文本标注
# ---------------------------------------------------------------------------


def _ridge_frame() -> tuple[dict[str, list[Any]], tuple[float, float], tuple[float, float]]:
    low = min(min(values) for values in GROUPS_14.values()) - 0.35
    high = max(max(values) for values in GROUPS_14.values()) + 0.35
    grid = _linspace(low, high, 96)
    rows: dict[str, list[Any]] = {"x": [], "y": [], "group": []}
    for index, (name, values) in enumerate(GROUPS_14.items()):
        bandwidth = max(0.18, 0.9 * statistics.pstdev(values))
        density = _kde(values, grid, bandwidth)
        top = max(density)
        base = float(index)
        for point, value in zip(grid, density, strict=True):
            rows["x"].append(point)
            rows["y"].append(base + value / top * 1.05)
            rows["group"].append(name)
        for point in reversed(grid):
            rows["x"].append(point)
            rows["y"].append(base)
            rows["group"].append(name)
    y_low = float(min(rows["y"])) - 0.15
    # 顶部留一条标签带：四组注解排在山脊上方，不压在填充上。
    y_high = float(max(rows["y"])) + 1.70
    return rows, (low - 1e-9, high + 1e-9), (y_low, y_high)


def plot_14() -> ggplot:
    frame, xlim, ylim = _ridge_frame()
    peaks = {name: statistics.fmean(values) for name, values in GROUPS_14.items()}
    figure = (
        ggplot(to_column_table(frame), aes(x="x", y="y", group="group", fill="group"))
        + geom_polygon(colour="white", linewidth=0.3)
        + scale_fill_manual(values=PALETTE_14)
        + scale_x_continuous(limits=xlim, expand=(0.0, 0.0))
        + scale_y_continuous(limits=ylim, expand=(0.0, 0.0))
        + theme_void()
        + theme(**_NO_LEGEND)
    )
    span = xlim[1] - xlim[0]
    for index, (name, mean) in enumerate(peaks.items()):
        figure = figure + annotate(
            "text",
            x=xlim[0] + 0.05 + (index % 2) * span / 2.0,
            y=4.62 if index < 2 else 5.02,
            label=f'**{name}** <span style="color:{PALETTE_14[name]}">μ {mean:.1f}</span>',
            size=6.0,
            **{"size.unit": "pt"},
            colour="#222222",
            hjust=0.0,
            rich=True,
        )
    return figure + annotate(
        "text",
        x=xlim[0] + 0.05,
        y=5.45,
        label="**R<sup>2</sup>** = 0.93",
        size=BASE_PT,
        **{"size.unit": "pt"},
        colour="#222222",
        hjust=0.0,
        rich=True,
    )


# ---------------------------------------------------------------------------
# 行 19：折线小多图 + 每面板一条富文本注解
# ---------------------------------------------------------------------------


def _line_frame() -> dict[str, list[Any]]:
    frame: dict[str, list[Any]] = {"year": [], "value": [], "region": []}
    for region, values in SERIES_19.items():
        for year, value in zip(YEARS_19, values, strict=True):
            frame["year"].append(year)
            frame["value"].append(value)
            frame["region"].append(region)
    return frame


def _annotation_frame_19() -> dict[str, list[Any]]:
    rows: dict[str, list[Any]] = {"year": [], "value": [], "region": [], "lab": []}
    for index, (region, values) in enumerate(SERIES_19.items()):
        rows["year"].append(YEARS_19[0] + 0.2)
        rows["value"].append(max(values) * 1.01)
        rows["region"].append(region)
        rows["lab"].append(RICH_LABELS[19][index])
    return rows


def plot_19() -> ggplot:
    frame = _line_frame()
    annotations = assemble_table(_annotation_frame_19())
    return (
        ggplot(to_column_table(frame), aes(x="year", y="value", colour="region"))
        + geom_line(linewidth=0.8)
        + geom_point(size=1.2)
        + geom_text(
            data=annotations,
            mapping=aes(x="year", y="value", label="lab"),
            inherit_aes=False,
            size=BASE_PT,
            **{"size.unit": "pt"},
            colour="#222222",
            hjust=0.0,
            rich=True,
        )
        + facet_wrap("region", ncol=3)
        + scale_x_continuous(expand=(0.02, 0.02))
        + scale_y_continuous(expand=(0.05, 0.05))
        + labs(title="Line chart with small multiple")
        + theme_void()
        + theme(**_NO_LEGEND)
    )


# ---------------------------------------------------------------------------
# 行 87：华夫图 + 粗体类别 / CO2 下标
# ---------------------------------------------------------------------------


def _waffle_frame(counts: dict[str, int], side: int = 10) -> dict[str, list[Any]]:
    frame: dict[str, list[Any]] = {"x": [], "y": [], "fill": []}
    order = list(counts)
    remaining = [counts[name] for name in order]
    for index in range(side * side):
        row, column = divmod(index, side)
        frame["x"].append(column + 0.5)
        frame["y"].append(side - row - 0.5)
        cell = 0
        for position, count in enumerate(remaining):
            if count > 0:
                cell = position
                remaining[position] -= 1
                break
        frame["fill"].append(order[cell])
    return frame


def plot_87() -> ggplot:
    frame = _waffle_frame(COUNTS_87)
    figure = (
        ggplot(to_column_table(frame), aes(x="x", y="y", fill="fill"))
        + geom_tile(width=1.0, height=1.0, colour="white", linewidth=0.4)
        + scale_fill_manual(values=PALETTE_87)
        + scale_x_continuous(limits=(0.0, 10.0), expand=(0.0, 0.0))
        + scale_y_continuous(limits=(0.0, 12.5), expand=(0.0, 0.0))
        + coord_fixed()
        + theme_void()
        + theme(**_NO_LEGEND)
    )
    for index, name in enumerate(COUNTS_87):
        figure = figure + annotate(
            "text",
            x=0.3 + index * 2.45,
            y=11.0,
            label=f"**{name}**",
            size=BASE_PT,
            **{"size.unit": "pt"},
            colour=PALETTE_87[name],
            hjust=0.0,
            rich=True,
        )
    return figure + annotate(
        "text",
        x=0.3,
        y=11.85,
        label=RICH_LABELS[87][-1],
        size=6.0,
        **{"size.unit": "pt"},
        colour="#222222",
        hjust=0.0,
        rich=True,
    )


# ---------------------------------------------------------------------------
# 行 105：矩形树图 + 自适应字号 / 省略号截断
# ---------------------------------------------------------------------------


def _treemap_result():
    return treemapify(to_column_table(TREEMAP_105), "gdp")


def _treemap_rects(result) -> np.ndarray:
    return np.column_stack(
        [result.column(name).values for name in ("xmin", "ymin", "xmax", "ymax")]
    )


def _treemap_base(result) -> ggplot:
    xmin = result.column("xmin").values
    xmax = result.column("xmax").values
    ymin = result.column("ymin").values
    ymax = result.column("ymax").values
    columns = {name: result.column(name) for name in result.names}
    columns["cx"] = (xmin + xmax) / 2.0
    columns["cy"] = (ymin + ymax) / 2.0
    decorated = assemble_table(columns)
    return (
        ggplot(
            decorated,
            aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax", fill="continent"),
        )
        + geom_rect(colour="white", linewidth=0.8)
        + scale_fill_manual(values=PALETTE_105)
        + scale_x_continuous(limits=(0.0, 1.0), expand=(0.0, 0.0))
        + scale_y_continuous(limits=(0.0, 1.0), expand=(0.0, 0.0))
        + coord_fixed()
        + labs(title="Treemap with annotations")
        + theme_void()
        + theme(**_NO_LEGEND)
    )


def _panel_geometry(figure: Any) -> tuple[float, float, float, float]:
    """`(x_span, y_span, panel_w_in, panel_h_in)`——真实版面，不是估的。"""
    build = build_plot(figure)
    layout = plot_layout(build, width_in=SIZE[0], height_in=SIZE[1], metrics=default_metrics())
    panel = build.panels[0]
    box = layout.panel_boxes[panel.panel]
    params = panel.panel_params
    x_span = float(params.x_range[1] - params.x_range[0])
    y_span = float(params.y_range[1] - params.y_range[0])
    return x_span, y_span, box.width_cm / 2.54, box.height_cm / 2.54


def _treemap_measure() -> tuple[Any, tuple[float, float, float, float]]:
    """数据单位里的 `(宽, 高)` 度量：英寸 → 数据单位按真实面板尺寸换算。"""
    geometry = _panel_geometry(_treemap_base(_treemap_result()))
    x_span, y_span, panel_w, panel_h = geometry
    metrics = default_metrics()

    def measure(text: str, size: float) -> tuple[float, float]:
        width = float(metrics.strwidth(text, fontsize=size, cex=1.0, font=""))
        height = float(metrics.strheight(text, fontsize=size, cex=1.0, font=""))
        return width / panel_w * x_span, height / panel_h * y_span

    return measure, geometry


#: 行 105 的字号区间（pt）：最大 10、最小 4（再小就读不清了），步长 0.25。
FIT_MAX = 10.0
FIT_MIN = 4.0
FIT_STEP = 0.25


def _treemap_full_labels() -> list[str]:
    result = _treemap_result()
    names = result.column("name").values.tolist()
    gdp = result.column("gdp").values.tolist()
    return [f"{name} GDP {value:g}" for name, value in zip(names, gdp, strict=True)]


def _treemap_labels() -> list[FittedLabel]:
    result = _treemap_result()
    measure, _geometry = _treemap_measure()
    labels = _treemap_full_labels()
    return fit_labels(
        _treemap_rects(result),
        labels,
        measure=measure,
        max_size=FIT_MAX,
        min_size=FIT_MIN,
        step=FIT_STEP,
        inset=0.05,
    )


def _treemap_rich_text(fitted: FittedLabel, full: str) -> str:
    """未截断的标签把国名加粗；截断的标签保持纯文本（省略号不能被标记切断）。"""
    if fitted.truncated or not fitted.text or fitted.text != full:
        return fitted.text
    name, _, rest = full.partition(" GDP ")
    if not rest:
        return fitted.text
    return f"**{name}** GDP {rest}"


def plot_105() -> ggplot:
    result = _treemap_result()
    figure = _treemap_base(result)
    fitted = _treemap_labels()
    rects = _treemap_rects(result)
    full_labels = _treemap_full_labels()
    for index, item in enumerate(fitted):
        if not item.visible:
            continue
        full = full_labels[index]
        figure = figure + annotate(
            "text",
            x=float((rects[index, 0] + rects[index, 2]) / 2.0),
            y=float((rects[index, 1] + rects[index, 3]) / 2.0),
            label=_treemap_rich_text(item, full),
            size=item.size,
            **{"size.unit": "pt"},
            colour="white",
            hjust=0.5,
            rich=True,
        )
    return figure


PLOTS = {14: plot_14, 19: plot_19, 87: plot_87, 105: plot_105}


# ---------------------------------------------------------------------------
# T3 验收
# ---------------------------------------------------------------------------


def _text_nodes(scene: Any) -> list[Any]:
    out: list[Any] = []

    def walk(node: Any) -> None:
        if node.kind.value == "text":
            out.append(node)
        for child in node.children:
            walk(child)

    walk(scene.root)
    return out


def _node_texts(nodes: list[Any]) -> list[str]:
    return [text for node in nodes for text in node.texts]


def _shape_metrics() -> Any | None:
    """设备侧度量（真正落盘画字时用的那份）；没有 skia 的环境只跑兜底口径。"""
    try:
        from ggskia.text import ShaperMetrics
    except Exception:  # pragma: no cover - 没有 skia 的环境
        return None
    return ShaperMetrics()


def _advance_error(cases: list[tuple[str, float]], metrics: Any) -> tuple[float, int]:
    """run 累计 advance vs 整段文本；只比不带上下标的标签（同字号才可比）。"""
    worst = 0.0
    counted = 0
    for label, size in cases:
        runs = parse(label)
        if not runs or any(run.cex != 1.0 for run in runs):
            continue
        whole = float(metrics.strwidth(plain_text(label), fontsize=size, cex=1.0, font=""))
        total = float(rich_text_width(label, fontsize=size, metrics=metrics))
        if whole <= 0.0:
            continue
        counted += 1
        worst = max(worst, abs(total - whole) / whole)
    return worst, counted


def _row_cases(row: int) -> list[tuple[str, float]]:
    if row == 105:
        fitted = _treemap_labels()
        full_labels = _treemap_full_labels()
        return [
            (_treemap_rich_text(item, full), item.size)
            for item, full in zip(fitted, full_labels, strict=True)
            if item.visible
        ]
    return [(label, BASE_PT) for label in RICH_LABELS[row]]


def _row_labels(row: int) -> list[str]:
    return [label for label, _size in _row_cases(row)]


def _script_probe(metrics: Any) -> tuple[float, float]:
    """上/下标：返回 `(基线上移 pt, 上标字号 / 基准字号)`，用真实 IR 节点量。"""
    table = assemble_table({"x": [0.5], "y": [0.5], "lab": ["x<sup>2</sup>"]})
    figure = (
        ggplot(table, aes(x="x", y="y", label="lab"))
        + geom_text(size=SCRIPT_PT, rich=True, **{"size.unit": "pt"})
        + scale_x_continuous(limits=(0.0, 1.0), expand=(0.0, 0.0))
        + scale_y_continuous(limits=(0.0, 1.0), expand=(0.0, 0.0))
        + theme_void()
        + theme(**_NO_LEGEND)
    )
    scene = scene_from_plot(figure, width_in=SIZE[0], height_in=SIZE[1], metrics=metrics)
    nodes = _text_nodes(scene)
    if len(nodes) != 2:  # pragma: no cover - 结构变了就该报出来
        raise RuntimeError(f"上下标探针期望 2 个 text 节点，收到 {len(nodes)}")
    base, sup = nodes
    rise = float(base.bufs["pos"][0][1]) - float(sup.bufs["pos"][0][1])
    ratio = float(sup.params["size"]) / float(base.params["size"])
    return rise, ratio


def _default_path_probe() -> tuple[list[str], list[str]]:
    """默认 `geom_text`（不带 rich）应把标记原样落成文本；rich 才拆 run。"""
    table = assemble_table({"x": [0.5], "y": [0.5], "lab": ["**A**"]})

    def build(**params: Any) -> list[str]:
        figure = (
            ggplot(table, aes(x="x", y="y", label="lab"))
            + geom_text(size=SCRIPT_PT, **{"size.unit": "pt", **params})
            + scale_x_continuous(limits=(0.0, 1.0), expand=(0.0, 0.0))
            + scale_y_continuous(limits=(0.0, 1.0), expand=(0.0, 0.0))
            + theme_void()
            + theme(**_NO_LEGEND)
        )
        scene = scene_from_plot(figure, width_in=SIZE[0], height_in=SIZE[1], metrics=FAKE_PROBE)
        return _node_texts(_text_nodes(scene))

    return build(), build(rich=True)


class _ProbeMetrics:
    """仅用于默认路径探针：只要节点结构，不关心真实字宽。"""

    def strwidth(self, text: str, *, fontsize: float, cex: float, font: str = "sans") -> float:
        longest = max(len(line) for line in text.split("\n"))
        return 0.5 * float(fontsize) * float(cex) * longest / 72.0

    def strheight(self, text: str, *, fontsize: float, cex: float, font: str = "sans") -> float:
        return 0.75 * float(fontsize) * float(cex) / 72.0

    def descent(self, *, fontsize: float, cex: float = 1.0, font: str = "sans") -> float:
        return 0.22 * float(fontsize) * float(cex) / 72.0


FAKE_PROBE = _ProbeMetrics()


def check() -> int:
    problems: list[str] = []
    table_metrics = default_metrics()
    device_metrics = _shape_metrics()
    worst_advance = 0.0
    print(f"富文本 T3 验收（ADVANCE_TOL = {ADVANCE_TOL:.1%}）")

    for row in ROWS:
        figure = PLOTS[row]()
        scene = build_scene({"plot": figure, "size": list(SIZE)}, metrics=table_metrics)
        nodes = _text_nodes(scene)
        texts = _node_texts(nodes)
        size_bytes = len(encode(scene))
        rebuilt = build_scene({"plot": PLOTS[row](), "size": list(SIZE)}, metrics=table_metrics)
        again = len(encode(rebuilt))
        digest = hashlib.sha256(encode(scene)).hexdigest()
        digest_again = hashlib.sha256(
            encode(build_scene({"plot": PLOTS[row](), "size": list(SIZE)}, metrics=table_metrics))
        ).hexdigest()

        cases = _row_cases(row)
        error, counted = _advance_error(cases, table_metrics)
        worst_advance = max(worst_advance, error)
        device_error = "（无设备度量）"
        if device_metrics is not None:
            device_error_value, device_counted = _advance_error(cases, device_metrics)
            worst_advance = max(worst_advance, device_error_value)
            device_scene = build_scene(
                {"plot": PLOTS[row](), "size": list(SIZE)}, metrics=device_metrics
            )
            device_nodes = _text_nodes(device_scene)
            device_error = f"{device_error_value:.4%}（{device_counted} 条）"
            if _node_texts(device_nodes) != texts:
                problems.append(f"行 {row}: 两套度量下的 text 节点文本不一致")
            device_size = len(encode(device_scene))
            if device_size > IR_LIMIT:
                problems.append(f"行 {row}: 设备度量 IR {device_size} B > {IR_LIMIT} B")
            note = f"device {device_size} B"
        else:  # pragma: no cover
            device_size = 0
            note = "device 跳过"
        print(
            f"row {row:>3}  IR {size_bytes:>6} B  text nodes {len(nodes):>3}  "
            f"advance_err {error:.4%}（{counted} 条）/ {device_error}  {note}"
        )
        if size_bytes != again:
            problems.append(f"行 {row}: 两次构建 IR 字节数不同（{size_bytes} != {again}）")
        if digest != digest_again:
            problems.append(f"行 {row}: 两次构建 sha256 不同（不满足确定性）")
        if size_bytes > IR_LIMIT:
            problems.append(f"行 {row}: IR {size_bytes} B > {IR_LIMIT} B")
        if error > ADVANCE_TOL:
            problems.append(f"行 {row}: run 累计 advance 误差 {error:.4%} > {ADVANCE_TOL:.1%}")

        labels = _row_labels(row)
        for label in labels:
            for run in parse(label):
                if run.text.strip() and run.text not in texts:
                    problems.append(f"行 {row}: 注解 run {run.text!r} 没有落到 IR")
        if row == 14:
            if not any("<sup>" in label for label in labels):
                problems.append("行 14: 缺上标断言样本")
        if row == 19:
            if len(build_plot(figure).panels) != 3:
                problems.append(f"行 19: 小多图面板数 {len(build_plot(figure).panels)} != 3")
        if row == 87:
            if not any("<sub>" in label for label in labels):
                problems.append("行 87: 缺下标断言样本")
            if len(_waffle_frame(COUNTS_87)["x"]) != 100:
                problems.append("行 87: 华夫图不是 100 格")
        if row == 105:
            fitted = _treemap_labels()
            rects = _treemap_rects(_treemap_result())
            measure, _geometry = _treemap_measure()
            truncated = sum(1 for item in fitted if item.truncated)
            hidden = sum(1 for item in fitted if item.hidden)
            print(
                f"        行 105 字号 {min(item.size for item in fitted):.2f}–"
                f"{max(item.size for item in fitted):.2f} pt  截断 {truncated}  隐藏 {hidden}"
            )
            if truncated < 1:
                problems.append("行 105: 没有触发省略号截断，验收规则未被覆盖")
            for index, item in enumerate(fitted):
                if not item.visible:
                    continue
                if not (FIT_MIN - 1e-9 <= item.size <= FIT_MAX + 1e-9):
                    problems.append(
                        f"行 105: 标签 {item.text!r} 字号 {item.size:.3f} 超出 "
                        f"[{FIT_MIN}, {FIT_MAX}]"
                    )
                width, height = measure(item.text, item.size)
                limit_w = (rects[index, 2] - rects[index, 0]) * 0.9 + 1e-12
                limit_h = (rects[index, 3] - rects[index, 1]) * 0.9 + 1e-12
                if width > limit_w or height > limit_h:
                    problems.append(f"行 105: 标签 {item.text!r} 溢出 tile")
                if item.truncated and not item.text.endswith("…"):
                    problems.append(f"行 105: 截断标签 {item.text!r} 少了省略号")
                whole = parse(item.text)
                if any(run.cex != 1.0 for run in whole):
                    problems.append(f"行 105: 树图标签不应带上下标：{item.text!r}")

    # 上下标基线（两套度量各一次）
    for name, metrics in (("兜底", table_metrics), ("设备", device_metrics)):
        if metrics is None:
            continue
        rise, ratio = _script_probe(metrics)
        expected = 0.502 * SCRIPT_PT
        print(
            f"上下标探针（{name}）：基线上移 {rise:.3f} pt / 期望 {expected:.3f} pt，"
            f"字号比 {ratio:.4f}"
        )
        if abs(rise - expected) > 1e-3:
            problems.append(f"上下标探针（{name}）基线偏移 {rise:.3f} pt != {expected:.3f} pt")
        if abs(ratio - 0.7) > 1e-6:
            problems.append(f"上下标探针（{name}）字号比 {ratio:.4f} != 0.7")

    # 默认路径显式回归：rich 没打开时标记原样落字。
    default_texts, rich_texts = _default_path_probe()
    print(f"默认路径探针：默认 {default_texts} / rich {rich_texts}")
    if default_texts != ["**A**"]:
        problems.append(f"默认 geom_text 路径被污染：{default_texts}")
    if rich_texts != ["A"]:
        problems.append(f"rich 路径没有拆 run：{rich_texts}")

    for row in ROWS:
        name, url = SOURCE[row]
        print(f"源站截图入口 行 {row:>3}：{name} — {url}")

    if problems:
        for problem in problems:
            print(f"FAIL {problem}", file=sys.stderr)
        return 1
    print(
        "ok: 4 例富文本 — run 累计 advance 误差 ≤0.5%（兜底 + 设备两套度量）、"
        "上下标 0.7× / ±0.502em、默认 geom_text 路径未变、"
        "行 105 自适应字号与省略号截断生效；两次构建 sha256 一致"
    )
    return 0


def render(directory: Path, rows: tuple[int, ...] = ROWS) -> int:
    from gg4py import ggsave

    directory.mkdir(parents=True, exist_ok=True)
    for row in rows:
        for suffix in ("svg", "png"):
            path = directory / f"{row:03d}-{SLUGS[row]}.{suffix}"
            ggsave(PLOTS[row](), path, width=SIZE[0], height=SIZE[1])
            print(f"row {row:>3}  → {path}")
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
    rows = tuple(options.only) if options.only else ROWS
    unknown = [row for row in rows if row not in PLOTS]
    if unknown:
        print(f"未知行号：{unknown}；可选 {ROWS}", file=sys.stderr)
        return 2
    return render(options.out, rows)


if __name__ == "__main__":
    raise SystemExit(main())
