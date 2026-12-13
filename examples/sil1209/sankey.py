"""SIL-1224 · B3-SANKEY：6 例桑基 / 冲积图（行 40 / 41 / 42 / 44 / 120 / 154）。

布局在 ``src/ggcore/layout/sankey.py``（纯 numpy：最长路径分层 + 重心排序 +
流量带离散），本文件只把 ``LayoutResult`` 交给现有的 ``geom_polygon``（流量带）
与 ``geom_rect``（节点）+ ``geom_text``（标签）画出来，**不改内核、不新增 geom、
不改注册表 / IR / 渲染器**。

| 行号 | 函数 | 图形 | 布局用法 |
| ---: | --- | --- | --- |
| 40 | ``plot_40()`` | 最基础的三段桑基图（能源 → 转换 → 用途） | ``sankey_layout``，重心排序 |
| 41 | ``plot_41()`` | 自定义配色（节点 + 流量同色） | 同一张图，换色板 |
| 42 | ``plot_42()`` | 能源消费四级流向（5 → 3 → 4 → 3） | 4 列，重心排序 |
| 44 | ``plot_44()`` | Sankey bump chart（2017–2021 名次） | 5 列等权节点，输入顺序锁定名次 |
| 120 | ``plot_120()`` | Titanic 冲积图（Class × Sex × Survived） | ``alluvial_layout`` + 权重列 |
| 154 | ``plot_154()`` | 桑基 + 点图组合（patchwork 并排） | 左冲积 + 右富集点图 |

行 44 的描边文字按 2026-12-13 的口径用**八向 halo**（与
``examples/sil1209/eq_anno.py`` 的 ``plot_113`` 同一套做法：8 个白色 ``text``
节点垫底 + 实心字），不改 IR（``text`` 节点没有 stroke 字段）。

命令：

```
pixi run examples:sil1209:sankey            # 逐例写 out/<行号>-<slug>.{svg,png}
pixi run examples:sil1209:sankey -- --check # 几何 / 带宽 / IR / 排序夹具 / 场景计数
pixi run examples:sil1209:sankey -- --sha   # 6 例 IR 的合并 sha256（跨进程比对）
```

验收口径：计划 §6.3 写 T2（``r-ggalluvial``），但仓库没有 ``refs-ext-layout``
环境（归 SIL-1236 统一产出）。按 2026-12-13 裁决走 **T3**：重心排序夹具 + 双渲染器
门槛 + 源站截图人工签收；``refs-ext-layout`` 解出后本条再补 PNG 2% / 1% 参考图，
那时是补证不是返工。口径与实测数字见 ``docs/notes/layout.md`` §11。
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from functools import cache
from itertools import pairwise
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_SRC = _HERE.parents[1] / "src"
for _path in (str(_SRC), str(_HERE)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import numpy as np

import ggskia  # noqa: F401  # 注册 skia 渲染后端（示例出图走真实设备）
from ggcore.composition import Patchwork
from ggcore.io import ggsave
from ggcore.ir import encode
from ggcore.layout import LayoutResult
from ggcore.layout.sankey import (
    SankeyGraph,
    alluvial_layout,
    barycenter_order,
    sankey_layout,
)
from ggcore.metrics.fallback import default_metrics
from ggcore.plot import (
    aes,
    coord_fixed,
    geom_point,
    geom_polygon,
    geom_rect,
    geom_text,
    ggplot,
    labs,
    plot_gtable,
    plot_layout,
    scale_colour_gradient,
    scale_fill_manual,
    scale_size_continuous,
    scale_x_continuous,
    scale_y_continuous,
    scale_y_discrete,
    theme_minimal,
    theme_void,
    wrap_plots,
)
from ggcore.plotspec import build_scene
from ggcore.theme import element_text, theme
from ggio.frame import to_column_table

OUT = _HERE / "out"
IR_LIMIT = 512 * 1024
SLUGS = {
    40: "sankey-basic",
    41: "sankey-colours",
    42: "sankey-energy",
    44: "sankey-bump",
    120: "alluvial-titanic",
    154: "sankey-dotplot",
}
ROWS = tuple(sorted(SLUGS))
SIZES = {
    40: (4.8, 3.6),
    41: (4.8, 3.6),
    42: (5.9, 4.4),
    44: (7.0, 4.4),
    120: (5.4, 4.0),
    154: (9.4, 4.3),
}
#: 布局自己的 x 范围（节点铺满这个区间）。
LAYOUT_X = {
    40: (0.0, 1.0),
    41: (0.0, 1.0),
    42: (0.0, 1.0),
    44: (0.02, 0.98),
    # 冲积图在两侧各留一段「标签槽」：节点画在 LAYOUT_X 里，SCALE_X 再往外扩，
    # 外侧标签因此仍在画布内、不会被 scale 的 limits 裁掉。
    120: (-0.30, 1.18),
    154: (-0.35, 1.40),
}
#: 布局 / 画布的 y 范围（行 44 在顶部留一条「年份」槽）。
LAYOUT_Y = {
    44: (0.0, 0.94),
    120: (0.07, 1.0),
    154: (0.07, 1.0),
}
SCALE_Y = {
    44: (0.02, 0.98),
}
#: 画布的 x 范围（= 布局范围 + 标签槽）；`--check` 的 pt 换算按这个跨度算。
SCALE_X = {
    40: (0.0, 1.0),
    41: (0.0, 1.0),
    42: (0.0, 1.0),
    44: (0.02, 0.98),
    120: (-0.42, 1.30),
    154: (-0.55, 1.55),
}
INK = "#2B2B2B"
PAPER = "#FFFFFF"
FONT = 2.2

# ---------------------------------------------------------------------------
# 数据（全部确定性；没有随机数）
# ---------------------------------------------------------------------------

#: 行 40 / 41：能源 → 转换 → 终端，三段各 150（入出平衡，便于逐位核账）。
ENERGY_40 = [
    ("Coal", "Electricity", 40.0),
    ("Coal", "Heat", 20.0),
    ("Gas", "Electricity", 35.0),
    ("Gas", "Heat", 15.0),
    ("Oil", "Electricity", 15.0),
    ("Oil", "Heat", 25.0),
    ("Electricity", "Industry", 40.0),
    ("Electricity", "Homes", 30.0),
    ("Electricity", "Transport", 20.0),
    ("Heat", "Industry", 15.0),
    ("Heat", "Homes", 20.0),
    ("Heat", "Transport", 25.0),
]

#: 行 42：四级能源流向（320 单位，级级平衡）。
ENERGY_42 = [
    ("Coal", "Electricity", 45.0),
    ("Coal", "Refined", 15.0),
    ("Coal", "Direct", 20.0),
    ("Oil", "Electricity", 10.0),
    ("Oil", "Refined", 75.0),
    ("Oil", "Direct", 15.0),
    ("Gas", "Electricity", 30.0),
    ("Gas", "Refined", 25.0),
    ("Gas", "Direct", 15.0),
    ("Nuclear", "Electricity", 40.0),
    ("Nuclear", "Direct", 10.0),
    ("Hydro", "Electricity", 20.0),
    ("Electricity", "Industry", 60.0),
    ("Electricity", "Residential", 50.0),
    ("Electricity", "Commercial", 35.0),
    ("Refined", "Transport", 80.0),
    ("Refined", "Industry", 35.0),
    ("Direct", "Industry", 15.0),
    ("Direct", "Residential", 20.0),
    ("Direct", "Commercial", 25.0),
    ("Industry", "Process", 110.0),
    ("Residential", "Buildings", 70.0),
    ("Commercial", "Buildings", 60.0),
    ("Transport", "Mobility", 80.0),
]

#: 行 44：2017–2021 六支队伍的名次（1 = 最好）。每一列一个完整排列。
BUMP_YEARS = ("2017", "2018", "2019", "2020", "2021")
BUMP_RANKS = {
    "2017": ("Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta"),
    "2018": ("Beta", "Alpha", "Gamma", "Epsilon", "Delta", "Zeta"),
    "2019": ("Gamma", "Beta", "Alpha", "Epsilon", "Zeta", "Delta"),
    "2020": ("Gamma", "Beta", "Epsilon", "Alpha", "Zeta", "Delta"),
    "2021": ("Beta", "Gamma", "Epsilon", "Alpha", "Delta", "Zeta"),
}

#: 行 120：Titanic 乘员表（R ``datasets::Titanic`` 的 16 个组合，总数 2201）。
TITANIC = {
    "Class": [
        "1st",
        "1st",
        "1st",
        "1st",
        "2nd",
        "2nd",
        "2nd",
        "2nd",
        "3rd",
        "3rd",
        "3rd",
        "3rd",
        "Crew",
        "Crew",
        "Crew",
        "Crew",
    ],
    "Sex": ["Male", "Male", "Female", "Female"] * 4,
    "Survived": ["No", "Yes", "No", "Yes"] * 4,
    "n": [
        118.0,
        62.0,
        4.0,
        141.0,
        154.0,
        25.0,
        13.0,
        93.0,
        422.0,
        88.0,
        106.0,
        90.0,
        670.0,
        192.0,
        3.0,
        20.0,
    ],
}

#: 行 154：DEG 方向 → 聚类 → 通路（93 个基因；SRplot 的「sankey + dot plot」口径）。
DEG_LONG = {
    "group": ["Up"] * 6 + ["Down"] * 6,
    "cluster": ["C1", "C1", "C2", "C2", "C3", "C3"] * 2,
    "pathway": [
        "OxPhos",
        "Ribosome",
        "Cell cycle",
        "DNA repl",
        "p53",
        "Apoptosis",
        "PPAR",
        "Fatty acid",
        "PPAR",
        "Complement",
        "Apoptosis",
        "OxPhos",
    ],
    "n": [12.0, 8.0, 10.0, 6.0, 9.0, 7.0, 11.0, 5.0, 8.0, 7.0, 6.0, 4.0],
}

DOT = {
    "pathway": [
        "OxPhos",
        "Ribosome",
        "Cell cycle",
        "DNA repl",
        "p53",
        "Apoptosis",
        "PPAR",
        "Fatty acid",
        "Complement",
    ],
    "ratio": [0.42, 0.31, 0.28, 0.22, 0.35, 0.26, 0.45, 0.18, 0.24],
    "count": [16.0, 8.0, 10.0, 6.0, 9.0, 13.0, 19.0, 5.0, 7.0],
    "padj": [0.001, 0.012, 0.004, 0.031, 0.002, 0.008, 0.0005, 0.045, 0.021],
}

PALETTE = {
    "40": {
        "Coal": "#2E4057",
        "Gas": "#66A182",
        "Oil": "#C7522A",
        "Electricity": "#E0A33B",
        "Heat": "#9C89B8",
        "Industry": "#4C72B0",
        "Homes": "#DD8452",
        "Transport": "#55A868",
    },
    "41": {
        "Coal": "#1B3A4B",
        "Gas": "#2A9D8F",
        "Oil": "#E76F51",
        "Electricity": "#F4A261",
        "Heat": "#8E7DBE",
        "Industry": "#3D5A80",
        "Homes": "#EE6C4D",
        "Transport": "#5B8C5A",
    },
    "42": {
        "Coal": "#264653",
        "Oil": "#C7522A",
        "Gas": "#66A182",
        "Nuclear": "#7B6D8D",
        "Hydro": "#3A86A8",
        "Electricity": "#E0A33B",
        "Refined": "#B07AA1",
        "Direct": "#937860",
        "Industry": "#4C72B0",
        "Transport": "#55A868",
        "Residential": "#DD8452",
        "Commercial": "#8172B3",
        "Process": "#3D5A80",
        "Buildings": "#B4654A",
        "Mobility": "#6A994E",
    },
    "44": {
        "Alpha": "#4C72B0",
        "Beta": "#DD8452",
        "Gamma": "#55A868",
        "Delta": "#C44E52",
        "Epsilon": "#8172B3",
        "Zeta": "#937860",
    },
    "120": {
        "Class#1st": "#4C72B0",
        "Class#2nd": "#DD8452",
        "Class#3rd": "#55A868",
        "Class#Crew": "#C44E52",
        "Sex#Male": "#8172B3",
        "Sex#Female": "#DA8BC3",
        "Survived#No": "#937860",
        "Survived#Yes": "#CCB974",
    },
    "154": {
        "group#Up": "#C44E52",
        "group#Down": "#4C72B0",
        "cluster#C1": "#DD8452",
        "cluster#C2": "#55A868",
        "cluster#C3": "#8172B3",
        "pathway#OxPhos": "#3D5A80",
        "pathway#Ribosome": "#5B8C5A",
        "pathway#Cell cycle": "#B4654A",
        "pathway#DNA repl": "#8172B3",
        "pathway#p53": "#937860",
        "pathway#Apoptosis": "#C44E52",
        "pathway#PPAR": "#4C72B0",
        "pathway#Fatty acid": "#DD8452",
        "pathway#Complement": "#55A868",
    },
}


# ---------------------------------------------------------------------------
# 布局
# ---------------------------------------------------------------------------


def _bump_links() -> tuple[list[str], list[tuple[str, str, float]]]:
    """行 44：同一条队伍跨年连线（每段 1 单位），节点名带年份。"""
    nodes: list[str] = []
    for year in BUMP_YEARS:
        nodes.extend(f"{team}@{year}" for team in BUMP_RANKS[year])
    links: list[tuple[str, str, float]] = []
    for left, right in pairwise(BUMP_YEARS):
        for team in BUMP_RANKS[left]:
            links.append((f"{team}@{left}", f"{team}@{right}", 1.0))
    return nodes, links


@cache
def layout_for(row: int) -> LayoutResult:
    """逐例的布局结果（``lru_cache`` 保证渲染与 `--check` 用的是同一份）。"""
    if row in (40, 41):
        return sankey_layout(
            ENERGY_40,
            xlim=LAYOUT_X[40],
            node_width=0.10,
            node_gap=0.025,
            labels={},
        )
    if row == 42:
        return sankey_layout(
            ENERGY_42,
            xlim=LAYOUT_X[42],
            node_width=0.09,
            node_gap=0.02,
        )
    if row == 44:
        nodes, links = _bump_links()
        layers = {
            f"{team}@{year}": index
            for index, year in enumerate(BUMP_YEARS)
            for team in BUMP_RANKS[year]
        }
        return sankey_layout(
            links,
            nodes=nodes,
            layers=layers,
            labels={f"{team}@{year}": team for year in BUMP_YEARS for team in BUMP_RANKS[year]},
            xlim=LAYOUT_X[44],
            ylim=LAYOUT_Y[44],
            node_width=0.05,
            node_gap=0.012,
            order="input",
        )
    if row == 120:
        return alluvial_layout(
            TITANIC,
            ["Class", "Sex", "Survived"],
            weight="n",
            xlim=LAYOUT_X[120],
            ylim=LAYOUT_Y[120],
            node_width=0.05,
            node_gap=0.0,
            order="input",
        )
    if row == 154:
        return alluvial_layout(
            DEG_LONG,
            ["group", "cluster", "pathway"],
            weight="n",
            xlim=LAYOUT_X[154],
            ylim=LAYOUT_Y[154],
            node_width=0.05,
            node_gap=0.0,
            order="input",
        )
    raise KeyError(f"没有这一行：{row}")


# ---------------------------------------------------------------------------
# 绘制辅助
# ---------------------------------------------------------------------------


def _table_values(result: LayoutResult, name: str) -> np.ndarray:
    return np.asarray(result.table.column(name).values)


def _row_of(result: LayoutResult) -> dict[int, int]:
    return {int(node): row for row, node in enumerate(_table_values(result, "id"))}


def _base_plot(
    result: LayoutResult,
    fills: dict[str, str],
    *,
    x_limits: tuple[float, float],
    band_alpha: float = 0.55,
    node_linewidth: float = 0.35,
) -> ggplot:
    """流量带（``layers["bands"]``）+ 节点矩形（``table``）的底图。"""
    bands = result.layer("bands")
    nodes = result.table
    keys = set(np.asarray(bands.column("key").values).tolist())
    keys |= set(_table_values(result, "name").tolist())
    missing = sorted(keys - set(fills))
    if missing:
        raise AssertionError(f"配色缺这些节点：{missing}")
    return (
        ggplot(bands, aes(x="x", y="y", group="group", fill="key"))
        + geom_polygon(colour=PAPER, linewidth=0.0, alpha=band_alpha)
        + geom_rect(
            data=nodes,
            mapping=aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax", fill="name"),
            inherit_aes=False,
            colour=PAPER,
            linewidth=node_linewidth,
        )
        + scale_fill_manual(values=fills)
        + scale_x_continuous(limits=x_limits, expand=(0.0, 0.0))
        + scale_y_continuous(limits=(0.0, 1.0), expand=(0.0, 0.0))
        + coord_fixed()
        + theme_void()
        + theme(**{"legend.position": "none"})
    )


def _inside_labels(
    result: LayoutResult,
    *,
    rows: list[int] | None = None,
) -> dict[str, list]:
    """节点中心的内嵌标签；``rows`` 是表的行号（默认全部）。"""
    frame: dict[str, list] = {"x": [], "y": [], "label": []}
    x = _table_values(result, "x")
    y = _table_values(result, "y")
    labels = _table_values(result, "label").tolist()
    chosen = range(result.table.nrows) if rows is None else rows
    for row in chosen:
        frame["x"].append(float(x[row]))
        frame["y"].append(float(y[row]))
        frame["label"].append(str(labels[row]))
    return frame


def _outside_labels(
    result: LayoutResult,
    *,
    layer: int,
    side: str,
    dx: float,
    colour: str = INK,
    size: float = FONT,
    bold: bool = False,
    min_value: float = 0.0,
) -> dict[str, list]:
    """某一列节点的外侧标签：``side="left"`` 右对齐贴左边界，``"right"`` 左对齐。"""
    frame: dict[str, list] = {"x": [], "y": [], "label": []}
    xmin = _table_values(result, "xmin")
    xmax = _table_values(result, "xmax")
    y = _table_values(result, "y")
    layer_of = _table_values(result, "layer").astype(int)
    value = _table_values(result, "value")
    labels = _table_values(result, "label").tolist()
    for row in range(result.table.nrows):
        if layer_of[row] != layer or value[row] < min_value:
            continue
        edge = float(xmin[row]) if side == "left" else float(xmax[row])
        frame["x"].append(edge + dx)
        frame["y"].append(float(y[row]))
        frame["label"].append(str(labels[row]))
    return frame


def _merge(*frames: dict[str, list]) -> dict[str, list]:
    merged: dict[str, list] = {"x": [], "y": [], "label": []}
    for frame in frames:
        for key in merged:
            merged[key].extend(frame[key])
    return merged


def _text(plot: ggplot, frame: dict[str, list], **kwargs) -> ggplot:
    """在底图上加一层文本；空 frame 直接返回原图。"""
    if not frame["x"]:
        return plot
    return plot + geom_text(
        data=to_column_table(frame),
        mapping=aes(x="x", y="y", label="label"),
        inherit_aes=False,
        **kwargs,
    )


def _title(plot: ggplot, text: str, *, size: float = 9.2) -> ggplot:
    """统一的标题样式（theme_void 的默认标题太大，示例里钉死字号）。"""
    return (
        plot
        + labs(title=text)
        + theme(**{"plot.title": element_text(size=size, face="bold", hjust=0.0)})
    )


def _halo_text(
    plot: ggplot,
    result: LayoutResult,
    frame: dict[str, list],
    *,
    size: float = FONT,
    colour: str = INK,
    halo: str = PAPER,
    bold: bool = False,
    offset: float = 0.0042,
) -> ggplot:
    """八向 halo：8 个白色 text 垫底 + 实心字（不改 IR，口径同 ``plot_113``）。

    ``offset`` 单位与坐标相同；默认 0.0042 ≈ 1.2 pt（面板 288 pt / 单位 1）。
    """
    eight = (
        (-offset, 0.0),
        (offset, 0.0),
        (0.0, -offset),
        (0.0, offset),
        (-offset, -offset),
        (-offset, offset),
        (offset, -offset),
        (offset, offset),
    )
    for nudge_x, nudge_y in eight:
        plot = _text(
            plot,
            frame,
            size=size,
            colour=halo,
            fontface="bold" if bold else "plain",
            nudge_x=nudge_x,
            nudge_y=nudge_y,
        )
    return _text(
        plot,
        frame,
        size=size,
        colour=colour,
        fontface="bold" if bold else "plain",
    )


def _axis_titles(plot: ggplot, result: LayoutResult, names: tuple[str, ...]) -> ggplot:
    """冲积图的列名：放在列中心、画布下沿。"""
    xmin = _table_values(result, "xmin")
    xmax = _table_values(result, "xmax")
    layers = sorted({int(value) for value in _table_values(result, "layer").tolist()})
    frame = {"x": [], "y": [], "label": []}
    for layer, name in zip(layers, names, strict=True):
        rows = np.flatnonzero(_table_values(result, "layer") == layer)
        frame["x"].append(float((xmin[rows].min() + xmax[rows].max()) / 2.0))
        frame["y"].append(0.033)
        frame["label"].append(name)
    return _text(plot, frame, size=FONT - 0.2, colour=INK, fontface="bold", vjust=0.5)


# ---------------------------------------------------------------------------
# 六张图
# ---------------------------------------------------------------------------


def plot_40() -> tuple[ggplot, tuple[float, float]]:
    """行 40 · Most basic Sankey Diagram：三列、八节点、十二条流量。"""
    result = layout_for(40)
    plot = _base_plot(result, PALETTE["40"], x_limits=SCALE_X[40])
    plot = _text(plot, _inside_labels(result), size=FONT, colour=PAPER, fontface="bold")
    plot = _title(plot, "Energy flow: sources \u2192 carriers \u2192 sectors")
    return plot, SIZES[40]


def plot_41() -> tuple[ggplot, tuple[float, float]]:
    """行 41 · Customize colors：同一张图，自定义节点 / 流量配色。"""
    result = layout_for(41)
    plot = _base_plot(result, PALETTE["41"], x_limits=SCALE_X[41], band_alpha=0.5)
    plot = _text(plot, _inside_labels(result), size=FONT, colour=PAPER, fontface="bold")
    plot = _title(plot, "Custom colours per node (flows inherit the source)")
    return plot, SIZES[41]


def plot_42() -> tuple[ggplot, tuple[float, float]]:
    """行 42 · Sankey Diagram for energy consumption：四级 5 → 3 → 4 → 3。"""
    result = layout_for(42)
    plot = _base_plot(result, PALETTE["42"], x_limits=SCALE_X[42], band_alpha=0.5)
    plot = _text(plot, _inside_labels(result), size=FONT - 0.1, colour=PAPER, fontface="bold")
    plot = _title(plot, "Energy consumption by source, carrier, sector and end use")
    return plot, SIZES[42]


def plot_44() -> tuple[ggplot, tuple[float, float]]:
    """行 44 · Sankey bump chart：2017–2021 的名次变化 + 八向 halo 标签。"""
    result = layout_for(44)
    team_fills = {
        f"{team}@{year}": PALETTE["44"][team] for year in BUMP_YEARS for team in BUMP_RANKS[year]
    }
    plot = _base_plot(result, team_fills, x_limits=SCALE_X[44], band_alpha=0.45)
    frame = _inside_labels(result)
    plot = _halo_text(
        plot, result, frame, size=FONT - 0.4, colour=INK, halo=PAPER, bold=True, offset=0.0018
    )
    years = {"x": [], "y": [], "label": []}
    xmin = _table_values(result, "xmin")
    xmax = _table_values(result, "xmax")
    for layer, year in enumerate(BUMP_YEARS):
        rows = np.flatnonzero(_table_values(result, "layer") == layer)
        years["x"].append(float((xmin[rows].min() + xmax[rows].max()) / 2.0))
        years["y"].append(0.972)
        years["label"].append(year)
    plot = _text(plot, years, size=FONT - 0.1, colour=INK, fontface="bold")
    return _title(plot, "Team ranking 2017–2021 (sankey bump chart)"), SIZES[44]


def plot_120() -> tuple[ggplot, tuple[float, float]]:
    """行 120 · Alluvial plot：Titanic 的 Class × Sex × Survived（2201 人）。"""
    result = layout_for(120)
    plot = _base_plot(result, PALETTE["120"], x_limits=SCALE_X[120], band_alpha=0.6)
    # 两端列的标签放到画布外侧（那里没有流量带）；中间列的类别名竖排进节点。
    left = _outside_labels(result, layer=0, side="left", dx=-0.025, size=FONT - 0.2)
    right = _outside_labels(result, layer=2, side="right", dx=0.025, size=FONT - 0.2)
    plot = _text(plot, _merge(left, right), size=FONT - 0.2, colour=INK)
    middle_rows = [
        row for row in range(result.table.nrows) if int(_table_values(result, "layer")[row]) == 1
    ]
    plot = _text(
        plot,
        _inside_labels(result, rows=middle_rows),
        size=FONT - 0.5,
        colour=PAPER,
        fontface="bold",
    )
    plot = _axis_titles(plot, result, ("Class", "Sex", "Survived"))
    plot = _title(plot, "Titanic survivors by class and sex (alluvial)")
    return plot, SIZES[120]


def plot_154_left() -> tuple[ggplot, tuple[float, float]]:
    """行 154 左panel：DEG 方向 → 聚类 → 通路的冲积图。"""
    result = layout_for(154)
    plot = _base_plot(result, PALETTE["154"], x_limits=SCALE_X[154], band_alpha=0.6)
    left = _outside_labels(result, layer=0, side="left", dx=-0.025, size=FONT - 0.2)
    right = _outside_labels(result, layer=2, side="right", dx=0.03, size=FONT - 0.2)
    plot = _text(plot, _merge(left, right), size=FONT - 0.2, colour=INK)
    middle_rows = [
        row for row in range(result.table.nrows) if int(_table_values(result, "layer")[row]) == 1
    ]
    plot = _text(
        plot,
        _inside_labels(result, rows=middle_rows),
        size=FONT - 0.6,
        colour=PAPER,
        fontface="bold",
    )
    plot = _axis_titles(plot, result, ("DEG direction", "Cluster", "KEGG pathway"))
    return _title(plot, "DEGs flow into pathways", size=8.8), SIZES[154]


def plot_154_right() -> tuple[ggplot, tuple[float, float]]:
    """行 154 右panel：通路富集点图（x = GeneRatio，点大小 = 基因数，颜色 = p.adjust）。"""
    plot = (
        ggplot(to_column_table(DOT), aes(x="ratio", y="pathway"))
        + geom_point(aes(size="count", colour="padj"))
        + scale_size_continuous(range=(1.0, 5.0), name="Count")
        + scale_colour_gradient(low="#B2182B", high="#2166AC", name="p.adjust")
        + scale_y_discrete(limits=tuple(reversed(DOT["pathway"])))
        + labs(x="Gene ratio", y=None, title="Pathway enrichment")
        + theme_minimal(base_size=9)
        + theme(**{"legend.position": "right"})
    )
    return plot, SIZES[154]


def plot_154() -> tuple[Patchwork, tuple[float, float]]:
    """行 154 · sankey + dot plot：左冲积、右富集点图，patchwork 并排。"""
    left, _ = plot_154_left()
    right, _ = plot_154_right()
    figure = wrap_plots(left, right, nrow=1) + plot_layout(widths=(2.35, 1.0))
    return figure, SIZES[154]


PLOTS = {
    40: plot_40,
    41: plot_41,
    42: plot_42,
    44: plot_44,
    120: plot_120,
    154: plot_154,
}


# ---------------------------------------------------------------------------
# 审计 / 渲染 / CLI
# ---------------------------------------------------------------------------


def _scene(figure: object, size: tuple[float, float]):
    """IR 场景：统一走 ``default_metrics()``（与 Pyodide 门禁同一份表，字节稳定）。"""
    metrics = default_metrics()
    if isinstance(figure, Patchwork):
        return figure.to_scene(metrics=metrics, width_in=size[0], height_in=size[1])
    return build_scene({"plot": figure, "size": list(size)}, metrics=metrics)


def _panel_size_pt(figure: object, size: tuple[float, float]) -> tuple[float, float]:
    """实测面板宽 / 高（pt）：单图取唯一的 ``panel``，组合取面积最大的 panel。"""
    from ggcore.units import UnitContext
    from ggskia.text import ShaperMetrics

    metrics = ShaperMetrics()
    if isinstance(figure, Patchwork):
        table = figure.gtable(metrics=metrics, width_in=size[0], height_in=size[1])
    else:
        table = plot_gtable(figure, metrics=metrics, width_in=size[0], height_in=size[1])
    sizes = table.resolve(size[0] * 2.54, size[1] * 2.54, ctx=UnitContext(metrics=metrics))
    best: tuple[float, float] | None = None
    for row in table.layout:
        if not row.name.startswith("panel"):
            continue
        width = sizes.widths_cm[row.l - 1] * 72.0 / 2.54
        height = sizes.heights_cm[row.t - 1] * 72.0 / 2.54
        if best is None or width * height > best[0] * best[1]:
            best = (width, height)
    if best is None:
        raise AssertionError("gtable 里没有 panel 行，无法量面板尺寸")
    return best


def _scene_counts(scene: object) -> dict[str, int]:
    """场景里各类图元的数量（渲染腿的冒烟计数）。"""
    counts: dict[str, int] = {}

    def walk(node: object) -> None:
        kind = getattr(node, "kind", "")
        counts[kind] = counts.get(kind, 0) + 1
        for child in getattr(node, "children", []) or []:
            walk(child)

    walk(scene.root)
    return counts


def _reference_stack(result: LayoutResult) -> np.ndarray:
    """独立重算每个节点的 ``(ymin, ymax)``：按 value·ky 从列顶居中往下摞。"""
    ky = float(result.meta["ky"])
    gap = float(result.meta["node_gap"])
    low, high = result.meta["ylim"]
    node_ids = _table_values(result, "id").astype(int)
    value = np.empty(result.table.nrows, dtype=np.float64)
    value[node_ids] = _table_values(result, "value")
    reference = np.zeros((result.table.nrows, 2), dtype=np.float64)
    orders = result.meta["orders"]
    for ids in orders:
        heights = value[np.asarray(ids, dtype=np.int64)] * ky
        content = float(heights.sum()) + gap * (len(ids) - 1)
        cursor = low + (high - low + content) / 2.0
        for node, height in zip(ids, heights, strict=True):
            reference[node] = (cursor - height, cursor)
            cursor -= height + gap
    return reference


def check() -> dict[str, float]:
    """逐例复跑验收断言，返回实测数字（``main --check`` 打印）。"""
    numbers: dict[str, float] = {}
    x_span = {row: SCALE_X[row][1] - SCALE_X[row][0] for row in ROWS}
    y_span = {
        row: SCALE_Y.get(row, (0.0, 1.0))[1] - SCALE_Y.get(row, (0.0, 1.0))[0] for row in ROWS
    }
    # --- 重心排序夹具：与 tests/test_layout_sankey.py 同一张图、同一组期望 ---
    fixture = SankeyGraph.from_links(
        [
            ("A", "E", 1.0),
            ("B", "D", 1.0),
            ("C", "F", 1.0),
            ("D", "G", 1.0),
            ("E", "H", 1.0),
            ("F", "G", 1.0),
        ]
    )
    ordering = barycenter_order(fixture)
    index_of = {name: position for position, name in enumerate(fixture.names)}
    expected = tuple(
        tuple(index_of[name] for name in group)
        for group in (["A", "B", "C"], ["E", "D", "F"], ["H", "G"])
    )
    assert ordering.orders == expected, ordering.orders
    assert (ordering.initial_crossings, ordering.crossings) == (2, 0)
    numbers["fixture_initial_crossings"] = float(ordering.initial_crossings)
    numbers["fixture_crossings"] = float(ordering.crossings)

    worst_y = 0.0
    worst_port = 0.0
    worst_ratio = 0.0
    worst_ir = 0.0
    total_polygons = 0
    for row in ROWS:
        result = layout_for(row)
        figure, size = PLOTS[row]()
        scene = _scene(figure, size)
        payload = encode(scene)
        assert len(payload) <= IR_LIMIT, (row, len(payload))
        worst_ir = max(worst_ir, float(len(payload)))

        panel_width, panel_height = _panel_size_pt(figure, size)
        y_pt = panel_height / y_span[row]
        x_pt = panel_width / x_span[row]

        # 1) 节点 y / 高度：与独立重算的参考值逐节点比（pt）。
        reference = _reference_stack(result)[_table_values(result, "id").astype(int)]
        ymin = _table_values(result, "ymin")
        ymax = _table_values(result, "ymax")
        y_error = max(
            float(np.max(np.abs(reference[:, 0] - ymin))),
            float(np.max(np.abs(reference[:, 1] - ymax))),
        )
        y_error_pt = y_error * y_pt
        assert y_error_pt <= 0.1, (row, y_error_pt)
        worst_y = max(worst_y, y_error_pt)
        assert np.all(ymax - ymin > 0.0), row

        # 2) 流量带宽严格等于计数比例（同一个 ky）。
        links = result.layer("links")
        bands = result.layer("bands")
        values = np.asarray(links.column("value").values)
        thickness = np.asarray(links.column("thickness").values)
        ratio_error = float(np.max(np.abs(thickness / values - float(result.meta["ky"]))))
        worst_ratio = max(worst_ratio, ratio_error)
        assert ratio_error <= 1e-12, (row, ratio_error)

        # 3) 带宽两端与节点端口对齐（pt）；端口不越出节点。
        band_x = np.asarray(bands.column("x").values)
        band_y = np.asarray(bands.column("y").values)
        band_link = np.asarray(bands.column("link").values).astype(int)
        x0 = np.asarray(links.column("x0").values)
        y0_top = np.asarray(links.column("y0_top").values)
        y0_bottom = np.asarray(links.column("y0_bottom").values)
        port_error = 0.0
        for link in range(values.size):
            rows = np.flatnonzero(band_link == link)
            port_error = max(
                port_error,
                abs(float(band_x[rows[0]]) - float(x0[link])) * x_pt,
                abs(float(band_y[rows[0]]) - float(y0_top[link])) * y_pt,
                abs(float(band_x[rows[-1]]) - float(x0[link])) * x_pt,
                abs(float(band_y[rows[-1]]) - float(y0_bottom[link])) * y_pt,
            )
        assert port_error <= 0.1, (row, port_error)
        worst_port = max(worst_port, port_error)

        # 端口必须留在节点里，且节点高度 = value·ky（pt 口径再核一次）。
        row_of = _row_of(result)
        source = np.asarray(links.column("source").values).astype(int)
        target = np.asarray(links.column("target").values).astype(int)
        for link in range(values.size):
            src, tgt = row_of[int(source[link])], row_of[int(target[link])]
            assert y0_top[link] <= ymax[src] + 1e-12
            assert y0_bottom[link] >= ymin[src] - 1e-12
            assert np.asarray(links.column("y1_top").values)[link] <= ymax[tgt] + 1e-12
            assert np.asarray(links.column("y1_bottom").values)[link] >= ymin[tgt] - 1e-12

        counts = _scene_counts(scene)
        polygons = counts.get("polygon", 0)
        total_polygons += polygons
        assert polygons == values.size, (row, polygons, values.size)
        assert counts.get("rect", 0) >= result.table.nrows

        print(
            f"row {row:3d}: nodes {result.table.nrows:2d} links {values.size:2d} "
            f"ir {len(payload):6d} B  y/h {y_error_pt:.3e} pt  port {port_error:.3e} pt  "
            f"band/core {ratio_error:.3e}  crossings "
            f"{result.meta['initial_crossings']}\u2192{result.meta['crossings']}  "
            f"polygons {polygons}"
        )

    numbers.update(
        {
            "rows": float(len(ROWS)),
            "worst_y_pt": worst_y,
            "worst_port_pt": worst_port,
            "worst_ratio": worst_ratio,
            "worst_ir": worst_ir,
            "polygons": float(total_polygons),
        }
    )
    return numbers


def digest() -> str:
    """6 例 IR 的合并 sha256（跨进程跑两次应逐字节相同）。"""
    hasher = hashlib.sha256()
    for row in ROWS:
        figure, size = PLOTS[row]()
        payload = encode(_scene(figure, size))
        hasher.update(f"{row}:{len(payload)}:".encode())
        hasher.update(payload)
    return hasher.hexdigest()


def render(out_dir: Path = OUT, *, only: int | None = None) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for row in ROWS:
        if only is not None and row != only:
            continue
        figure, size = PLOTS[row]()
        for suffix in ("svg", "png"):
            path = out_dir / f"{row:03d}-{SLUGS[row]}.{suffix}"
            ggsave(figure, path, width=size[0], height=size[1], dpi=150)
            written.append(path)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SIL-1224 · B3-SANKEY 6 例")
    parser.add_argument("--check", action="store_true", help="复跑验收断言并打印数字")
    parser.add_argument("--sha", action="store_true", help="打印 6 例 IR 的合并 sha256")
    parser.add_argument("--only", type=int, default=None, choices=ROWS, help="只渲染某一行")
    args = parser.parse_args(argv)

    if args.sha:
        print(f"sankey-ir-sha256: {digest()}")
        return 0
    if args.check:
        numbers = check()
        print(
            (
                "sankey: {rows:.0f} 例；节点 y/高度最大偏差 {worst_y_pt:.3e} pt"
                "（门槛 0.1）；端口对齐 {worst_port_pt:.3e} pt；"
                "带宽/计数偏差 {worst_ratio:.3e}（≤1e-12）；"
                "最大单图 IR {worst_ir:.0f} B（预算 524288）；"
                "polygon 组 {polygons:.0f}"
            ).format(**numbers)
        )
        return 0
    for path in render(only=args.only):
        print(path.relative_to(OUT.parent))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
