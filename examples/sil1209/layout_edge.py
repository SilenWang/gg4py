"""SIL-1223 · B3-EDGE：3 例层次边捆绑（SIL-1196 行 37 / 38 / 39）。

三张图共用同一棵树与同一份叶间关系，只改画法：

| 行号 | 函数 | 图形 |
| ---: | --- | --- |
| 37 | `plot_37()` | 基础层次边捆绑：树 + 单色半透明捆绑边 |
| 38 | `plot_38()` | 定制：按来源簇着色、按权重加粗、叶端节点圆 |
| 39 | `plot_39()` | 给边加标签：中点锚点 + 切线角（沿曲线排版的 `textpath` 尚待 B3-LABEL-AVOID） |

布局全部走 :mod:`ggcore.layout.edge`（纯 numpy，输出 pt 坐标的长表折线），
绘制只用现有 `geom_path` / `geom_segment` / `geom_point` / `geom_text`；
**没有新增 IR 图元，也没有改任何渲染器**。捆绑强度用默认 0.85（D3
`curveBundle` 的 `beta` 默认，依据见 `docs/notes/layout.md` §9）。

数据：24 个叶分 4 簇，每簇 6 个；树是固定高度的手工 balanced linkage，边权
由叶号确定性地生成（没有随机数），因此同输入跨进程输出逐字节一致。

命令：

```
pixi run examples:sil1209:edge         # 写 out/ 下 3 例
pixi run examples:sil1209:edge:check   # 几何 + IR 预算断言
pixi run examples:sil1209               # 画廊（若 plot.py 已登记本模块）
```
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_SRC = _HERE.parents[1] / "src"
for _path in (str(_SRC), str(_HERE)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import numpy as np

from gg4py import labs
from ggcore.ir import encode
from ggcore.layout import assemble_table
from ggcore.layout.edge import (
    DEFAULT_ANGLE_SMOOTHING,
    DEFAULT_NODE_RADIUS_PT,
    DEFAULT_RADIUS_PT,
    DEFAULT_STRENGTH,
    BundleEdge,
    edge_bundle_layout,
    edge_label_anchors,
)
from ggcore.layout.tree import tree_from_linkage, tree_layout, tree_nodes
from ggcore.plot import (
    aes,
    coord_fixed,
    geom_path,
    geom_point,
    geom_segment,
    geom_text,
    ggplot,
    scale_colour_identity,
    scale_x_continuous,
    scale_y_continuous,
    theme_void,
)
from ggcore.plotspec import build_scene
from ggcore.theme import theme

SIZE = (4.6, 4.2)
ROWS = (37, 38, 39)
SLUGS = {
    37: "sil1209-edge-basic",
    38: "sil1209-edge-custom",
    39: "sil1209-edge-labels",
}
RADIUS = DEFAULT_RADIUS_PT
NODE_RADIUS = DEFAULT_NODE_RADIUS_PT
#: 外圈叶标签再往外放 6 pt；坐标轴范围也按这个留边。
LABEL_OFFSET = 6.0
LIMIT = RADIUS + 34.0
#: 4 个簇的配色（来源站截图是蓝 / 橙 / 绿 / 紫系，具体色值不参与对拍）。
PALETTE = ("#3B6FB6", "#E08A2E", "#4C9A52", "#8A5AA8")
INK = "#222222"
TREE_INK = "#555555"
EDGE_INK = "#4C78A8"

#: 每簇叶数；4 簇 × 6 = 24 个叶。
PER_GROUP = 6
GROUPS = 4
NAMES = tuple(
    f"{chr(ord('A') + group)}{index + 1}" for group in range(GROUPS) for index in range(PER_GROUP)
)


def _linkage() -> np.ndarray:
    """手工 balanced linkage：pair 1、pair 合并 2、簇根 3、簇间 4/5/6。"""
    rows: list[list[float]] = []
    next_id = len(NAMES)
    group_roots: list[int] = []
    for group in range(GROUPS):
        base = group * PER_GROUP
        pairs: list[int] = []
        for pair in range(PER_GROUP // 2):
            rows.append([base + 2 * pair, base + 2 * pair + 1, 1.0])
            pairs.append(next_id)
            next_id += 1
        rows.append([pairs[0], pairs[1], 2.0])
        merged = next_id
        next_id += 1
        rows.append([merged, pairs[2], 3.0])
        group_roots.append(next_id)
        next_id += 1
    rows.append([group_roots[0], group_roots[1], 4.0])
    left = next_id
    next_id += 1
    rows.append([left, group_roots[2], 5.0])
    right = next_id
    next_id += 1
    rows.append([right, group_roots[3], 6.0])
    return np.asarray(rows, dtype=np.float64)


TREE = tree_from_linkage(_linkage(), labels=NAMES)


def _edges() -> list[BundleEdge]:
    """簇内全连接（权重 1..4 轮转）+ 簇间每个首叶两两相连。"""
    rows: list[BundleEdge] = []
    for first in range(len(NAMES)):
        for second in range(first + 1, len(NAMES)):
            group_first = first // PER_GROUP
            group_second = second // PER_GROUP
            if group_first == group_second:
                weight = 1 + ((first * 5 + second * 3) % 4)
                rows.append(BundleEdge(first, second, float(weight)))
            elif first % PER_GROUP == 0 and second % PER_GROUP == 0:
                rows.append(
                    BundleEdge(
                        first,
                        second,
                        2.0,
                        f"{NAMES[first]}–{NAMES[second]}",
                    )
                )
    return rows


EDGES = _edges()
#: 行 39 只标跨簇的 6 条边，避免 66 个标签糊成一片。
CROSS_EDGES = frozenset(index for index, edge in enumerate(EDGES) if edge.label)


def _result(strength: float = DEFAULT_STRENGTH):
    return edge_bundle_layout(
        TREE,
        EDGES,
        strength=strength,
        angle_smoothing=DEFAULT_ANGLE_SMOOTHING,
        radius_pt=RADIUS,
        node_radius_pt=NODE_RADIUS,
    )


LAYOUTS = {37: _result(), 38: _result(), 39: _result()}


# ---------------------------------------------------------------------------
# 表 → 绘图数据
# ---------------------------------------------------------------------------


def _tree_segments() -> object:
    segments = tree_layout(TREE, projection="circular", radius_pt=RADIUS)
    table = segments.table
    return assemble_table(
        {
            name: np.asarray(table.column(name).values, dtype=np.float64) * RADIUS
            if name in ("x", "y", "xend", "yend")
            else table.column(name).values
            for name in ("x", "y", "xend", "yend")
        }
    )


def _leaf_table(result) -> object:
    nodes = result.layer("nodes")
    leaf = np.asarray(nodes.column("leaf").values, dtype=np.int64) >= 0
    return assemble_table(
        {name: np.asarray(nodes.column(name).values)[leaf] for name in ("node", "x", "y", "angle")}
    )


def _leaf_labels() -> object:
    nodes = tree_nodes(TREE, projection="circular", radius_pt=RADIUS)
    angle = np.asarray(nodes.column("angle").values, dtype=np.float64)[: TREE.n_leaves]
    radians = np.deg2rad(angle)
    return assemble_table(
        {
            "x": (RADIUS + LABEL_OFFSET) * np.cos(radians),
            "y": (RADIUS + LABEL_OFFSET) * np.sin(radians),
            "label": np.asarray(NAMES, dtype=str),
            "angle": np.where(np.cos(radians) >= 0.0, angle - 90.0, angle + 90.0),
        }
    )


def _edge_table(result, *, colour: bool, width: bool) -> object:
    """把布局长表复制一份，按边补 ``colour`` / ``linewidth`` 列。"""
    table = result.table
    summary = result.layer("edges")
    edge = np.asarray(table.column("edge").values, dtype=np.int64)
    source = np.asarray(summary.column("source").values, dtype=np.int64)
    weight = np.asarray(summary.column("weight").values, dtype=np.float64)
    columns = {name: table.column(name).values for name in table.names}
    if colour:
        columns["colour"] = np.asarray(
            [PALETTE[(int(source[index]) // PER_GROUP) % len(PALETTE)] for index in edge],
            dtype=str,
        )
    if width:
        columns["linewidth"] = (0.24 + 0.16 * weight[edge]).astype(np.float64)
    return assemble_table(columns)


def _base() -> ggplot:
    return (
        ggplot()
        + geom_segment(
            data=_tree_segments(),
            mapping=aes(x="x", y="y", xend="xend", yend="yend"),
            colour=TREE_INK,
            linewidth=0.35,
            inherit_aes=False,
        )
        + geom_point(
            data=_leaf_table(LAYOUTS[37]),
            mapping=aes(x="x", y="y"),
            size=0.9,
            colour=INK,
            inherit_aes=False,
        )
        + geom_text(
            data=_leaf_labels(),
            mapping=aes(x="x", y="y", label="label", angle="angle"),
            size=2.0,
            colour=INK,
            inherit_aes=False,
        )
        + scale_x_continuous(limits=(-LIMIT, LIMIT), expand=(0, 0))
        + scale_y_continuous(limits=(-LIMIT, LIMIT), expand=(0, 0))
        + coord_fixed()
        + theme_void()
        + theme(**{"legend.position": "none"})
    )


# ---------------------------------------------------------------------------
# 3 个 plot_<行号>()
# ---------------------------------------------------------------------------


def plot_37() -> ggplot:
    """行 37 · Introduction to Hierarchical Edge Bundling：单色半透明边。"""
    result = LAYOUTS[37]
    return (
        _base()
        + geom_path(
            data=_edge_table(result, colour=False, width=False),
            mapping=aes(x="x", y="y", group="group"),
            colour=EDGE_INK,
            linewidth=0.45,
            alpha=0.30,
            lineend="round",
            inherit_aes=False,
        )
        + labs(title="37 · hierarchical edge bundling")
    )


def plot_38() -> ggplot:
    """行 38 · Customize：按来源簇上色、按权重加粗。"""
    result = LAYOUTS[38]
    return (
        _base()
        + geom_path(
            data=_edge_table(result, colour=True, width=True),
            mapping=aes(x="x", y="y", group="group", colour="colour", linewidth="linewidth"),
            alpha=0.55,
            lineend="round",
            inherit_aes=False,
        )
        + scale_colour_identity()
        + labs(title="38 · bundled edges by source cluster")
    )


def plot_39() -> ggplot:
    """行 39 · Add labels：中点锚点 + 切线角。

    TODO(SIL-1228)：真正的沿曲线文字要等 B3-LABEL-AVOID 的 ``textpath``
    （路径弧长采样 + 逐 glyph 旋转）；这里只把**整段**标签按切线角旋转，是
    有意降级，不是最终口径。
    """
    result = LAYOUTS[39]
    # 6 条跨簇边都在圆心附近交汇；沿弧长错开 t，避免整段标签叠在一起。
    pieces: dict[str, list] = {
        "edge": [],
        "x": [],
        "y": [],
        "angle": [],
        "label": [],
        "colour": [],
    }
    for order, edge_id in enumerate(sorted(CROSS_EDGES)):
        anchors = edge_label_anchors(result, t=0.20 + 0.025 * order)
        row = int(np.flatnonzero(np.asarray(anchors.column("edge").values) == edge_id)[0])
        source = int(EDGES[edge_id].source)
        for name in ("edge", "x", "y", "angle", "label"):
            pieces[name].append(anchors.column(name).values[row])
        pieces["colour"].append(PALETTE[(source // PER_GROUP) % len(PALETTE)])
    labels = assemble_table(
        {
            "edge": np.asarray(pieces["edge"], dtype=np.int64),
            "x": np.asarray(pieces["x"], dtype=np.float64),
            "y": np.asarray(pieces["y"], dtype=np.float64),
            "angle": np.asarray(pieces["angle"], dtype=np.float64),
            "label": np.asarray(pieces["label"], dtype=str),
            "colour": np.asarray(pieces["colour"], dtype=str),
        }
    )
    return (
        _base()
        + geom_path(
            data=_edge_table(result, colour=True, width=False),
            mapping=aes(x="x", y="y", group="group", colour="colour"),
            linewidth=0.35,
            alpha=0.50,
            lineend="round",
            inherit_aes=False,
        )
        + scale_colour_identity()
        + geom_text(
            data=labels,
            mapping=aes(x="x", y="y", label="label", angle="angle", colour="colour"),
            size=2.0,
            fontface="bold",
            inherit_aes=False,
        )
        + scale_colour_identity()
        + labs(title="39 · edge labels (textpath TODO)")
    )


PLOTS = {37: plot_37, 38: plot_38, 39: plot_39}


# ---------------------------------------------------------------------------
# 验收
# ---------------------------------------------------------------------------


def _ir_size(figure: ggplot) -> int:
    scene = build_scene({"plot": figure, "size": list(SIZE)})
    return len(encode(scene))


def _independent_endpoint_error(result) -> float:
    """独立从节点表复算：每个折线端点都落在叶端圆周上。"""
    nodes = result.layer("nodes")
    x = np.asarray(nodes.column("x").values, dtype=np.float64)
    y = np.asarray(nodes.column("y").values, dtype=np.float64)
    table = result.table
    group = np.asarray(table.column("group").values, dtype=np.int64)
    px = np.asarray(table.column("x").values, dtype=np.float64)
    py = np.asarray(table.column("y").values, dtype=np.float64)
    source = np.asarray(table.column("source").values, dtype=np.int64)
    target = np.asarray(table.column("target").values, dtype=np.int64)
    worst = 0.0
    for edge_id in range(result.layer("edges").nrows):
        rows = np.flatnonzero(group == edge_id)
        leaf_source = int(source[rows[0]])
        leaf_target = int(target[rows[0]])
        for point, leaf in (
            (np.array([px[rows[0]], py[rows[0]]]), leaf_source),
            (np.array([px[rows[-1]], py[rows[-1]]]), leaf_target),
        ):
            distance = float(np.hypot(point[0] - x[leaf], point[1] - y[leaf]))
            worst = max(worst, abs(distance - NODE_RADIUS))
    return worst


def check() -> int:
    problems: list[str] = []
    limit = 512 * 1024
    for row in ROWS:
        result = LAYOUTS[row]
        figure = PLOTS[row]()
        size = _ir_size(figure)
        endpoint = _independent_endpoint_error(result)
        meta = result.meta
        chord = float(meta["max_chord_error_measurement_pt"])
        control = float(meta["max_control_error_pt"])
        clearance = float(meta["min_node_clearance_pt"])
        radius = float(meta["max_path_radius_pt"])
        print(
            f"row {row:>3}  edges={meta['edges']:>3}  points={meta['points']:>5}  "
            f"endpoint={endpoint:.3e} pt  control={control:.3e} pt  "
            f"chord={chord:.3f} pt  clearance={clearance:.3f} pt  "
            f"max_r={radius:.3f} pt  IR={size} B"
        )
        if endpoint > 0.15:
            problems.append(f"行 {row}: 端点误差 {endpoint:.3e} > 0.15 pt")
        if control > 0.15:
            problems.append(f"行 {row}: 控制点误差 {control:.3e} > 0.15 pt")
        if chord > 0.15:
            problems.append(f"行 {row}: 离散弦高 {chord:.3e} > 0.15 pt")
        if clearance < -1e-6:
            problems.append(f"行 {row}: 边进入节点圆 {clearance:.3e} pt")
        if radius > RADIUS - NODE_RADIUS + 1e-6:
            problems.append(f"行 {row}: 边跑出叶端圆 {radius:.3f} > {RADIUS - NODE_RADIUS:.3f} pt")
        if size > limit:
            problems.append(f"行 {row}: IR {size} B > {limit} B")
    if problems:
        for problem in problems:
            print(f"FAIL {problem}", file=sys.stderr)
        return 1
    print("ok: 3 例端点 / 控制点 / 弦高 ≤ 0.15 pt，边不进入节点圆，IR ≤ 512 KiB")
    return 0


def render(directory: Path) -> int:
    from gg4py import ggsave

    directory.mkdir(parents=True, exist_ok=True)
    for row in ROWS:
        figure = PLOTS[row]()
        for suffix in ("svg", "png"):
            path = directory / f"{row:03d}-{SLUGS[row]}.{suffix}"
            ggsave(figure, path, width=SIZE[0], height=SIZE[1])
            print(f"wrote {path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--out", type=Path, default=_HERE / "out", metavar="DIR")
    options = parser.parse_args(argv)
    if options.check:
        return check()
    return render(options.out)


if __name__ == "__main__":
    raise SystemExit(main())
