"""SIL-1225 · B3-NETWORK：7 例网络图布局示例（计划 §6.4，SIL-1196 行 46–52）。

布局在 `ggcore.layout.network`，本文件只负责把 `LayoutResult` 变成核心 geom
能画的几何列：边走 `geom_segment`，节点走 `geom_point`（`shape = 21` 的填充圆），
标签走 `geom_text`；坐标用 `coord_fixed()` 锁住比例。内核零改动。

| 行号 | 函数 | 图形 | 布局 |
| ---: | --- | --- | --- |
| 46 | `plot_46()` | 同一张网络的四种布局（2×2 拼图） | FR / KK / circle / layered |
| 47 | `plot_47()` | 网络图参数：节点配色、大小、标签 | FR |
| 48 | `plot_48()` | 节点变量 + 边权映射到线宽 | FR |
| 49 | `plot_49()` | 聚类结果可视化（按社团着色，层内/跨层边分色） | FR |
| 50 | `plot_50()` | 节点大小 ∝ 度数 | FR |
| 51 | `plot_51()` | 任意输入：边表 / 邻接矩阵两张图（同一布局） | FR |
| 52 | `plot_52()` | 交互网络图的静态首帧（不实现交互） | FR |

命令：

```
pixi run examples:sil1209:network          # 逐例写 out/<行号>-<slug>.{svg,png}
pixi run examples:sil1209:network -- --only 46
pixi run examples:sil1209:network:check    # 几何断言 + IR 预算 + 构建确定性
```

**T3 口径**：行 46–52 的位置本身不能与 R Graph Gallery / igraph 逐点对齐
（力导向 / 应力解不唯一）。`refs-ext-layout` 的 8 个 environment 已随 SIL-1236 /
PR #176 落地（`r-ggraph` 2.2.1 在 `refs-ext-layout-ggraph`），但清单里没有
`r-igraph`、该组本轮也不取图，R 数值腿只作 T3 补证，所以 T2 的 2% / 1% PNG
对拍本轮做不了，按计划 §2.1 退 T3：几何不变量用数值断言（不重叠 / 边端点 /
跨进程 sha256）+ 人工视觉签收
（`out/*.svg|png`）。理由与未来打开方式写在 `docs/notes/layout.md` 的 NETWORK 一节。

节点半径与绘制尺寸是同一套口径：示例先按面板宽度把 `geom_point(size = s_mm)`
换算成布局单位（`radius = s_mm / 2 × 2.8346 / 面板宽度_pt`），再作为
`node_radius` 传给布局，所以「布局说中心距 ≥ 半径和」与「画出来两圆不重叠」
是同一件事，而不是两套近似。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import numpy as np

_HERE = Path(__file__).resolve().parent
_SRC = _HERE.parents[1] / "src"
for _path in (str(_SRC), str(_HERE)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from ggcore.ir import encode
from ggcore.layout.network import NetworkGraph, audit_network, network_graph, network_layout
from ggcore.plot import (
    aes,
    coord_fixed,
    geom_point,
    geom_segment,
    geom_text,
    ggplot,
    labs,
    plot_layout,
    scale_fill_manual,
    scale_linewidth_identity,
    scale_size_identity,
    theme_void,
    wrap_plots,
)
from ggcore.plotspec import build_scene
from ggcore.theme import element_text, margin, theme
from ggio.frame import to_column_table

#: 希腊-法兰西风格的 16 节点网络（《悲惨世界》人物，边权是叙事强度）。
NAMES = (
    "Valjean",
    "Javert",
    "Fantine",
    "Cosette",
    "Marius",
    "Thenardier",
    "Eponine",
    "Gavroche",
    "Enjolras",
    "Combeferre",
    "Courfeyrac",
    "Feuilly",
    "Bahorel",
    "Bossuet",
    "Joly",
    "Grantaire",
)

#: 两个社会圈层：Seine 一侧与 ABC 朋友会。
GROUPS = {
    "Valjean": "Seine",
    "Javert": "Seine",
    "Fantine": "Seine",
    "Cosette": "Seine",
    "Marius": "Seine",
    "Thenardier": "Seine",
    "Eponine": "Seine",
    "Gavroche": "Seine",
    "Enjolras": "ABC",
    "Combeferre": "ABC",
    "Courfeyrac": "ABC",
    "Feuilly": "ABC",
    "Bahorel": "ABC",
    "Bossuet": "ABC",
    "Joly": "ABC",
    "Grantaire": "ABC",
}

#: 行 49 的「聚类结果」：一个固定的 4 社团划分（不在示例里做社区发现）。
CLUSTERS = {
    "Valjean": "A",
    "Javert": "A",
    "Fantine": "B",
    "Cosette": "B",
    "Marius": "B",
    "Thenardier": "C",
    "Eponine": "C",
    "Gavroche": "C",
    "Enjolras": "D",
    "Combeferre": "D",
    "Courfeyrac": "D",
    "Feuilly": "D",
    "Bahorel": "D",
    "Bossuet": "D",
    "Joly": "D",
    "Grantaire": "D",
}

#: `(source, target, weight)`：带权重的无向边（自环 / 重边没有，布局层另有测试）。
LINKS = (
    ("Valjean", "Javert", 3.0),
    ("Valjean", "Fantine", 2.0),
    ("Valjean", "Cosette", 4.0),
    ("Valjean", "Marius", 1.5),
    ("Valjean", "Thenardier", 1.0),
    ("Valjean", "Gavroche", 1.0),
    ("Javert", "Thenardier", 1.0),
    ("Javert", "Cosette", 1.0),
    ("Fantine", "Cosette", 3.0),
    ("Fantine", "Thenardier", 2.0),
    ("Cosette", "Marius", 4.0),
    ("Marius", "Eponine", 2.5),
    ("Marius", "Enjolras", 2.0),
    ("Thenardier", "Eponine", 3.0),
    ("Thenardier", "Gavroche", 2.0),
    ("Eponine", "Gavroche", 2.0),
    ("Enjolras", "Combeferre", 3.0),
    ("Enjolras", "Courfeyrac", 2.5),
    ("Enjolras", "Feuilly", 2.0),
    ("Enjolras", "Bahorel", 1.5),
    ("Enjolras", "Bossuet", 1.5),
    ("Enjolras", "Joly", 1.5),
    ("Enjolras", "Grantaire", 1.5),
    ("Combeferre", "Courfeyrac", 2.0),
    ("Combeferre", "Feuilly", 1.5),
    ("Courfeyrac", "Bossuet", 1.5),
    ("Bahorel", "Bossuet", 1.0),
    ("Bossuet", "Joly", 2.5),
    ("Joly", "Grantaire", 1.0),
    ("Feuilly", "Bahorel", 1.0),
    ("Gavroche", "Bahorel", 0.5),
)

SLUGS = {
    46: "network-four-layouts",
    47: "network-chart-parameters",
    48: "network-node-link-features",
    49: "network-clustering",
    50: "network-degree-size",
    51: "network-any-input",
    52: "network-interactive-first-frame",
}
ROWS = tuple(sorted(SLUGS))

SIZE = {
    46: (10.0, 7.6),
    47: (6.4, 5.2),
    48: (6.4, 5.2),
    49: (6.4, 5.2),
    50: (6.4, 5.2),
    51: (9.6, 4.6),
    52: (6.4, 5.2),
}

#: 行 46 的四个面板宽度（10 in 两列后的单面板估计）；其余行单面板。
_PANEL_WIDTH_IN = {46: 4.3, 51: 4.2}
_DEFAULT_PANEL_WIDTH_IN = 5.4

#: 固定的 `geom_point(size = ...)`（mm）。行 50 按度数放大，见 `_size_mm`。
FIXED_SIZE_MM = {
    46: 3.6,
    47: 4.8,
    48: 4.8,
    49: 4.6,
    50: None,
    51: 3.4,
    52: 4.8,
}

INK = "#222222"
MUTED = "#9AA0A6"
EDGE = "#B9C0C7"
GROUP_FILL = {"Seine": "#4C72B0", "ABC": "#DD8452"}
CLUSTER_FILL = {
    "A": "#4C72B0",
    "B": "#DD8452",
    "C": "#55A868",
    "D": "#C44E52",
}
PALETTE = ("#4C72B0", "#DD8452", "#55A868", "#C44E52")

_GRAPH = network_graph(
    NAMES,
    [(source, target) for source, target, _ in LINKS],
    weights=[weight for _, _, weight in LINKS],
)
_DEGREE = _GRAPH.degrees()

_LAYOUT_CACHE: dict[tuple[int, str], tuple[Any, np.ndarray]] = {}


# ---------------------------------------------------------------------------
# 半径 / 尺寸
# ---------------------------------------------------------------------------


def _panel_width_in(row: int) -> float:
    return _PANEL_WIDTH_IN.get(row, _DEFAULT_PANEL_WIDTH_IN)


def _size_mm(row: int) -> np.ndarray:
    """每个节点的绘制直径（mm）。行 50 是度数 ∝ √size，其余是常数。"""
    if row == 50:
        scaled = _DEGREE / max(float(_DEGREE.max()), 1.0)
        return 2.4 + 5.2 * np.sqrt(scaled)
    return np.full(len(NAMES), float(FIXED_SIZE_MM[row]))


def _node_radius(row: int, size_mm: np.ndarray) -> np.ndarray:
    """绘制直径（mm）→ 布局单位半径（面板宽 = 1 个归一化单位）。"""
    panel_pt = _panel_width_in(row) * 72.0
    return size_mm / 2.0 * (72.0 / 25.4) / panel_pt


def _layout(row: int, kind: str) -> tuple[Any, np.ndarray]:
    key = (row, kind)
    if key not in _LAYOUT_CACHE:
        radii = _node_radius(row, _size_mm(row))
        graph: NetworkGraph = _GRAPH
        if row == 50:
            graph = network_graph(
                NAMES,
                [(source, target) for source, target, _ in LINKS],
                weights=[weight for _, _, weight in LINKS],
                sizes=_DEGREE + 1.0,
            )
        elif row == 51 and kind == "matrix":
            edges, edge_weights = _weighted_edges_from_matrix(_adjacency())
            graph = network_graph(NAMES, edges, weights=edge_weights)
        result = network_layout(graph, layout="fr" if row == 51 else kind, node_radius=radii)
        _LAYOUT_CACHE[key] = (result, radii)
    return _LAYOUT_CACHE[key]


# ---------------------------------------------------------------------------
# LayoutResult → geom 列
# ---------------------------------------------------------------------------


def _frames(
    result: Any,
    *,
    fill_of: dict[str, str],
    size_mm: np.ndarray,
    width_of: dict[str, float] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """节点表 + 边表；坐标只从 LayoutResult 取，不在示例里重算布局。"""
    nodes = result.table
    labels = nodes.column("label").values.tolist()
    node_frame = {
        "x": nodes.column("x").values,
        "y": nodes.column("y").values,
        "label": labels,
        "fill": [fill_of[label] for label in labels],
        "size_mm": np.asarray(size_mm, dtype=np.float64),
    }
    edges = result.layers["edges"]
    pairs = np.column_stack(
        [
            edges.column("from").values.astype(np.int64),
            edges.column("to").values.astype(np.int64),
        ]
    )
    weights = edges.column("weight").values
    edge_frame = {
        "x": edges.column("x").values,
        "y": edges.column("y").values,
        "xend": edges.column("xend").values,
        "yend": edges.column("yend").values,
        "width": (
            np.array([width_of[(labels[u], labels[v])] for u, v in pairs])
            if width_of is not None
            else 0.45 + 0.35 * (weights / float(weights.max() if weights.size else 1.0))
        ),
        "weight": weights,
    }
    return node_frame, edge_frame


def _network_plot(
    result: Any,
    *,
    row: int,
    kind: str,
    fill_of: dict[str, str],
    size_mm: np.ndarray,
    fill_values: dict[str, str],
    title: str,
    labels: bool = True,
    edge_colour: str = EDGE,
    width_of: dict[str, float] | None = None,
    label_size: float = 2.3,
    label_colour: str = INK,
) -> ggplot:
    node_frame, edge_frame = _frames(result, fill_of=fill_of, size_mm=size_mm, width_of=width_of)
    plot = (
        ggplot(
            to_column_table(edge_frame),
            aes(x="x", y="y", xend="xend", yend="yend", linewidth="width"),
        )
        + geom_segment(colour=edge_colour, lineend="round")
        + geom_point(
            data=to_column_table(node_frame),
            mapping=aes(x="x", y="y", fill="fill", size="size_mm"),
            inherit_aes=False,
            shape=21,
            colour="white",
            stroke=0.8,
        )
        + scale_fill_manual(values=fill_values)
        + scale_size_identity()
        + scale_linewidth_identity()
        + coord_fixed()
        + theme_void()
        + labs(title=title)
        + theme(
            **{
                "plot.title": element_text(size=9.5, face="bold", colour=INK, hjust=0.0),
                "plot.margin": margin(3.0, 3.0, 3.0, 3.0),
                "legend.position": "none",
            }
        )
    )
    if labels:
        plot = plot + geom_text(
            data=to_column_table(node_frame),
            mapping=aes(x="x", y="y", label="label"),
            inherit_aes=False,
            size=label_size,
            colour=label_colour,
        )
    return plot


def _group_fill() -> tuple[dict[str, str], dict[str, str]]:
    fill_of = {name: GROUP_FILL[GROUPS[name]] for name in NAMES}
    return fill_of, {colour: colour for colour in GROUP_FILL.values()}


def _cluster_fill() -> tuple[dict[str, str], dict[str, str]]:
    fill_of = {name: CLUSTER_FILL[CLUSTERS[name]] for name in NAMES}
    return fill_of, {colour: colour for colour in CLUSTER_FILL.values()}


# ---------------------------------------------------------------------------
# 7 个 plot_<行号>()
# ---------------------------------------------------------------------------


_FOUR_LAYOUT_TITLES = {
    "fr": "Fruchterman–Reingold",
    "kk": "Kamada–Kawai",
    "circle": "Circle",
    "layered": "Layered (Sugiyama)",
}


def _four_layout_panels() -> list[tuple[str, ggplot]]:
    fill_of, fill_values = _group_fill()
    panels: list[tuple[str, ggplot]] = []
    for kind in ("fr", "kk", "circle", "layered"):
        result, _ = _layout(46, kind)
        panels.append(
            (
                kind,
                _network_plot(
                    result,
                    row=46,
                    kind=kind,
                    fill_of=fill_of,
                    size_mm=_size_mm(46),
                    fill_values=fill_values,
                    title=_FOUR_LAYOUT_TITLES[kind],
                    labels=True,
                    label_size=1.9,
                    label_colour="white",
                ),
            )
        )
    return panels


def plot_46() -> Any:
    """行 46 · Network graph layouts：同一张网络的 FR / KK / circle / layered。"""
    figures = [figure for _, figure in _four_layout_panels()]
    return wrap_plots(*figures, ncol=2) + plot_layout(guides="collect")


def plot_47() -> ggplot:
    """行 47 · Network chart parameters：节点配色 / 大小 / 标签。"""
    fill_of, fill_values = _group_fill()
    result, _ = _layout(47, "fr")
    return _network_plot(
        result,
        row=47,
        kind="fr",
        fill_of=fill_of,
        size_mm=_size_mm(47),
        fill_values=fill_values,
        title="Network chart parameters",
        labels=True,
        label_size=2.4,
        label_colour="white",
    )


def plot_48() -> ggplot:
    """行 48 · Node / link features：边权映射到线宽。"""
    fill_of, fill_values = _group_fill()
    result, _ = _layout(48, "fr")
    width_of = {(source, target): 0.25 + 0.5 * weight for source, target, weight in LINKS}
    return _network_plot(
        result,
        row=48,
        kind="fr",
        fill_of=fill_of,
        size_mm=_size_mm(48),
        fill_values=fill_values,
        title="Node and link features",
        labels=True,
        label_size=2.3,
        label_colour="white",
        width_of=width_of,
    )


def plot_49() -> ggplot:
    """行 49 · Clustering result：按固定社团着色，跨社团边用浅色。"""
    fill_of, fill_values = _cluster_fill()
    result, _ = _layout(49, "fr")
    labels = result.table.column("label").values.tolist()
    width_of = {}
    for source, target, weight in LINKS:
        same = CLUSTERS[source] == CLUSTERS[target]
        width_of[(source, target)] = (0.35 + 0.35 * weight) if same else 0.25
    plot = _network_plot(
        result,
        row=49,
        kind="fr",
        fill_of=fill_of,
        size_mm=_size_mm(49),
        fill_values=fill_values,
        title="Clustering result on the network",
        labels=False,
        width_of=width_of,
        edge_colour="#C9CDD3",
    )
    # 只给度数最高的 6 个节点贴名字，社团图的重点在色块而不是文字。
    top = set(np.argsort(-_DEGREE, kind="stable")[:6].tolist())
    node_frame = {
        "x": [float(result.table.column("x").values[index]) for index in sorted(top)],
        "y": [float(result.table.column("y").values[index]) for index in sorted(top)],
        "label": [labels[index] for index in sorted(top)],
    }
    return plot + geom_text(
        data=to_column_table(node_frame),
        mapping=aes(x="x", y="y", label="label"),
        inherit_aes=False,
        size=2.1,
        colour=INK,
    )


def plot_50() -> ggplot:
    """行 50 · Node size based on edge number：大小 ∝ 度数。"""
    fill_of = {name: PALETTE[0] for name in NAMES}
    result, _ = _layout(50, "fr")
    return _network_plot(
        result,
        row=50,
        kind="fr",
        fill_of=fill_of,
        size_mm=_size_mm(50),
        fill_values={PALETTE[0]: PALETTE[0]},
        title="Node size by degree",
        labels=True,
        label_size=2.1,
        label_colour="white",
    )


def _weighted_edges_from_matrix(matrix: np.ndarray) -> tuple[list[tuple[int, int]], list[float]]:
    """对称权重矩阵 → 上三角边表 + 权重（行 51 的第二种输入形态）。"""
    rows, cols = np.nonzero(np.triu(matrix, k=1))
    edges = [(int(row), int(col)) for row, col in zip(rows, cols, strict=True)]
    weights = [float(matrix[row, col]) for row, col in edges]
    return edges, weights


def _adjacency() -> np.ndarray:
    """对称权重矩阵：同一对节点取最大边权（与 `_GRAPH` 的无向语义一致）。"""
    index = {name: position for position, name in enumerate(NAMES)}
    matrix = np.zeros((len(NAMES), len(NAMES)), dtype=np.float64)
    for source, target, weight in LINKS:
        left = index[source]
        right = index[target]
        matrix[left, right] = max(matrix[left, right], weight)
        matrix[right, left] = max(matrix[right, left], weight)
    return matrix


def _any_input_panels() -> list[tuple[str, ggplot]]:
    fill_of, fill_values = _group_fill()
    panels: list[tuple[str, ggplot]] = []
    for kind, title in (("edge-list", "Input: edge list"), ("matrix", "Input: adjacency matrix")):
        result, _ = _layout(51, kind)
        panels.append(
            (
                kind,
                _network_plot(
                    result,
                    row=51,
                    kind="fr",
                    fill_of=fill_of,
                    size_mm=_size_mm(51),
                    fill_values=fill_values,
                    title=title,
                    labels=True,
                    label_size=1.8,
                    label_colour="white",
                ),
            )
        )
    return panels


def plot_51() -> Any:
    """行 51 · Any type of input：边表 vs 邻接矩阵（同一张图，两个面板）。"""
    panels = [figure for _, figure in _any_input_panels()]
    return wrap_plots(*panels, ncol=2) + plot_layout(guides="collect")


def plot_52() -> ggplot:
    """行 52 · Interactive network chart 的静态首帧（交互不在本轮范围）。"""
    fill_of, fill_values = _group_fill()
    result, _ = _layout(52, "fr")
    return _network_plot(
        result,
        row=52,
        kind="fr",
        fill_of=fill_of,
        size_mm=_size_mm(52),
        fill_values=fill_values,
        title="Interactive network (static first frame)",
        labels=True,
        label_size=2.4,
        label_colour="white",
    )


PLOTS = {
    46: plot_46,
    47: plot_47,
    48: plot_48,
    49: plot_49,
    50: plot_50,
    51: plot_51,
    52: plot_52,
}


# ---------------------------------------------------------------------------
# 几何审计 / 渲染 / CLI
# ---------------------------------------------------------------------------


def _min_ratio(result: Any) -> float:
    pos = np.column_stack([result.table.column("x").values, result.table.column("y").values])
    radii = result.table.column("radius").values
    delta = pos[:, None, :] - pos[None, :, :]
    distance = np.hypot(delta[:, :, 0], delta[:, :, 1])
    np.fill_diagonal(distance, np.inf)
    needed = radii[:, None] + radii[None, :]
    return float(np.min(distance / needed))


def _audit_rows() -> list[tuple[int, str, Any, np.ndarray]]:
    """逐行（行 46 / 51 展开成单个面板）返回布局结果，供 check 断言。"""
    rows: list[tuple[int, str, Any, np.ndarray]] = []
    for row in ROWS:
        if row == 46:
            kinds = ("fr", "kk", "circle", "layered")
        elif row == 51:
            kinds = ("edge-list", "matrix")
        else:
            kinds = ("fr",)
        for kind in kinds:
            result, radii = _layout(row, kind)
            rows.append((row, kind, result, radii))
    return rows


def _panel_figure(row: int, kind: str) -> Any:
    """单面板 figure（IR 预算与确定性按面板算，组合图不重复编码）。"""
    if row == 46:
        return dict(_four_layout_panels())[kind]
    if row == 51:
        return dict(_any_input_panels())[kind]
    return PLOTS[row]()


def check() -> int:
    """复跑几何 / 确定性断言并打印实测数字；有问题返回 1。"""
    problems: list[str] = []
    limit = 512 * 1024
    for row, kind, result, _radii in _audit_rows():
        figure = _panel_figure(row, kind)
        payload = encode(build_scene({"plot": figure, "size": list(SIZE[row])}))
        again = encode(build_scene({"plot": _panel_figure(row, kind), "size": list(SIZE[row])}))
        if payload != again:
            problems.append(f"行 {row}/{kind}: 同进程两次构建的 IR 字节不同")
        report = audit_network(result)
        ratio = _min_ratio(result)
        print(
            f"row {row:>3} {kind:<9} "
            f"nodes {result.meta['n_nodes']:>3} edges {result.meta['n_edges']:>3} "
            f"IR {len(payload):>6} B  min-ratio {ratio:.6f}  "
            f"overlap {report['max_overlap']:.2e}  edge-crossings {int(report['edge_crossings'])}"
        )
        if len(payload) > limit:
            problems.append(f"行 {row}/{kind}: IR {len(payload)} B > {limit} B（单图预算）")
        if ratio < 1.0 - 1e-6:
            problems.append(f"行 {row}/{kind}: 最小中心距/半径和 = {ratio:.9f} < 1 − 1e-6")
        if report["max_overlap"] > 1e-9:
            problems.append(f"行 {row}/{kind}: 最大穿透 {report['max_overlap']:.3e} > 1e-9")
        if result.meta["n_nodes"] != len(NAMES):
            problems.append(f"行 {row}/{kind}: 节点数 {result.meta['n_nodes']} != {len(NAMES)}")
        if result.meta["n_edges"] != len(LINKS):
            problems.append(f"行 {row}/{kind}: 边数 {result.meta['n_edges']} != {len(LINKS)}")
    # 行 51 的两种输入必须得到同一布局（「任意输入」的例子承诺）。
    edge_list = network_graph(
        NAMES,
        [(source, target) for source, target, _ in LINKS],
        weights=[weight for _, _, weight in LINKS],
    )
    radii = _node_radius(51, _size_mm(51))
    left = network_layout(edge_list, layout="fr", node_radius=radii)
    matrix_edges, matrix_weights = _weighted_edges_from_matrix(_adjacency())
    from_matrix = network_graph(NAMES, matrix_edges, weights=matrix_weights)
    right = network_layout(from_matrix, layout="fr", node_radius=radii)
    if not np.array_equal(left.table.column("x").values, right.table.column("x").values):
        problems.append("行 51: 边表与邻接矩阵的布局不一致")
    if problems:
        for problem in problems:
            print(f"FAIL {problem}", file=sys.stderr)
        return 1
    print("ok: 7 例 IR 均在 512 KiB 内；不重叠 / 确定性 / 两种输入一致三条断言全过")
    return 0


def render(directory: Path, rows: tuple[int, ...] = ROWS) -> int:
    from gg4py import ggsave

    directory.mkdir(parents=True, exist_ok=True)
    for row in rows:
        figure = PLOTS[row]()
        width, height = SIZE[row]
        for suffix in ("svg", "png"):
            target = directory / f"{row:03d}-{SLUGS[row]}.{suffix}"
            ggsave(figure, target, width=width, height=height)
            print(f"row {row:>3}  → {target}")
    return 0


def sheet(directory: Path) -> int:
    """把 7 例拼成一张总览（PR 视觉签收用，不入库）。"""
    from gg4py import ggsave, plot_layout, wrap_plots

    figures = [PLOTS[row]() for row in ROWS]
    combined = wrap_plots(*figures, ncol=3) + plot_layout(guides="collect")
    target = directory / "network-sheet.png"
    directory.mkdir(parents=True, exist_ok=True)
    ggsave(combined, target, width=18.0, height=14.0)
    print(f"→ {target}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--sheet", action="store_true")
    parser.add_argument("--only", type=int, nargs="+", default=None, metavar="ROW")
    parser.add_argument(
        "--out", type=Path, default=_HERE / "out", metavar="DIR", help="逐例产物目录"
    )
    options = parser.parse_args(argv)
    if options.check:
        return check()
    if options.sheet:
        return sheet(options.out)
    rows = ROWS if options.only is None else tuple(sorted(options.only))
    unknown = [row for row in rows if row not in PLOTS]
    if unknown:
        parser.error(f"未知行号：{unknown}（可用：{', '.join(str(row) for row in ROWS)}）")
    return render(options.out, rows)


if __name__ == "__main__":
    raise SystemExit(main())
