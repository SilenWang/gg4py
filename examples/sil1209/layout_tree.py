"""SIL-1216 · B2-TREE：6 例聚类树布局示例（行 96 / 97 / 98 / 99 / 100 / 121）。

每例先用同一份合成数据做 average linkage（numpy，固定种子、无并列），再把
：mod:`ggcore.layout.tree` 的坐标表交给核心 `geom_segment` / `geom_text` /
`geom_rect` 画出来——布局层不新增 geom，也不改 IR 与渲染器。

| 行号 | 函数 | 图形 |
| ---: | --- | --- |
| 96 | `plot_96()` | 矩形树：叶端散点 + 按 4 个切分簇着色 |
| 97 | `plot_97()` | 矩形树：分支按簇着色（dendextend 风格） |
| 98 | `plot_98()` | 交互树（R 版为 zoom/brush）的**静态首帧**：高亮一个叶 |
| 99 | `plot_99()` | 圆形树：叶标签沿切线旋转 |
| 100 | `plot_100()` | 斜向树（`geom_edge_diagonal` 简化语义）+ 着色分支 |
| 121 | `plot_121()` | SRplot 风格：矩形树 + 叶端一列簇色条（热图前置） |

三种投影（矩形 / 圆形 / 斜向）都由 `tree_projections()` 一次给出，示例只决定
画哪一张表。叶序与 R `hclust$order` 逐位一致（`tests/test_layout_tree.py`）。

命令：

```
pixi run examples:sil1209              # 画廊（plot.py 会把 6 例拼进总览）
pixi run examples:sil1209:tree         # 写 out/ 下 6 例
pixi run examples:sil1209:tree:check   # IR ≤ 512 KiB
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

from ggcore.ir import encode
from ggcore.layout.tree import (
    Tree,
    tree_from_linkage,
    tree_layout,
    tree_nodes,
)
from ggcore.plot import (
    aes,
    coord_equal,
    geom_point,
    geom_rect,
    geom_segment,
    geom_text,
    ggplot,
    scale_colour_identity,
    scale_fill_identity,
    scale_x_continuous,
    scale_y_continuous,
    theme_void,
)
from ggcore.plotspec import build_scene
from ggcore.theme import margin, theme
from ggio.frame import to_column_table

SIZE = (4.0, 3.0)
#: 6 例的行号（SIL-1196 的 158 行清单）。
ROWS = (96, 97, 98, 99, 100, 121)
#: 行号 → `docs/cases` 风格的 slug（只用于 out/ 文件名）。
SLUGS = {
    96: "sil1209-tree-rect",
    97: "sil1209-tree-branches",
    98: "sil1209-tree-interactive-first-frame",
    99: "sil1209-tree-circular",
    100: "sil1209-tree-diagonal",
    121: "sil1209-tree-srplot-strip",
}

#: 4 个簇的配色（来源站截图是蓝/橙/绿/紫系；具体色值不参与对拍）。
PALETTE = ("#3B6FB6", "#E08A2E", "#4C9A52", "#8A5AA8")
MIXED = "#333333"
INK = "#222222"
HILITE = "#C0392B"
#: 合成数据：4 个组各 8 个点，二维。
_GROUPS = 4
_PER_GROUP = 6


# ---------------------------------------------------------------------------
# 数据与平均连接（只为示例服务；内核不做距离计算）
# ---------------------------------------------------------------------------


def _points() -> tuple[np.ndarray, list[str]]:
    rng = np.random.default_rng(1216)
    centres = np.asarray([[-2.2, -0.6], [1.8, -1.2], [-1.2, 1.9], [2.0, 1.6]])
    points = []
    labels = []
    for group in range(_GROUPS):
        jitter = rng.normal(scale=0.55, size=(_PER_GROUP, 2))
        for index in range(_PER_GROUP):
            points.append(centres[group] + jitter[index])
            labels.append(f"{group + 1}-{index + 1}")
    return np.asarray(points, dtype=np.float64), labels


def _average_linkage(points: np.ndarray) -> np.ndarray:
    """average linkage（UPGMA），返回 scipy 风格 `(n−1)×3`；并列按扫描顺序。"""
    n = points.shape[0]
    diff = points[:, None, :] - points[None, :, :]
    distance = np.sqrt(np.sum(diff * diff, axis=2))
    members = {index: [index] for index in range(n)}
    active = list(range(n))
    rows: list[list[float]] = []
    while len(active) > 1:
        best = None
        for first in range(len(active)):
            for second in range(first + 1, len(active)):
                left, right = active[first], active[second]
                value = float(np.mean(distance[np.ix_(members[left], members[right])]))
                if best is None or value < best[0]:
                    best = (value, left, right)
        assert best is not None
        value, left, right = best
        new_id = n + len(rows)
        rows.append([float(left), float(right), value])
        members[new_id] = members[left] + members[right]
        del members[left], members[right]
        active = [node for node in active if node not in (left, right)]
        active.append(new_id)
    return np.asarray(rows, dtype=np.float64)


def _tree() -> Tree:
    points, labels = _points()
    return tree_from_linkage(_average_linkage(points), labels=labels)


TREE = _tree()


# ---------------------------------------------------------------------------
# 切分 / 表 → 绘图数据
# ---------------------------------------------------------------------------


def _cut_groups(tree: Tree, k: int) -> np.ndarray:
    """把树齐根切 k 簇，返回每个叶的簇号（按叶序首次出现编号）。"""
    parent = list(range(tree.n_nodes))

    def find(node: int) -> int:
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    def union(left: int, right: int) -> None:
        parent[find(right)] = find(left)

    groups = tree.n_leaves
    for node in range(tree.n_leaves, tree.n_nodes):
        if groups <= k:
            break
        union(node, int(tree.children[node, 0]))
        union(node, int(tree.children[node, 1]))
        groups -= 1
    raw = [find(leaf) for leaf in range(tree.n_leaves)]
    mapping = {root: index for index, root in enumerate(dict.fromkeys(raw))}
    return np.asarray([mapping[root] for root in raw], dtype=np.int64)


def _homogeneous(tree: Tree, groups: np.ndarray) -> np.ndarray:
    """每个节点是否整棵子树同簇；同簇给簇号，否则 -1。"""
    value = np.full(tree.n_nodes, -1, dtype=np.int64)
    value[: tree.n_leaves] = groups
    for node in range(tree.n_leaves, tree.n_nodes):
        left, right = int(tree.children[node, 0]), int(tree.children[node, 1])
        if value[left] >= 0 and value[left] == value[right]:
            value[node] = value[left]
    return value


def _colour_of(node: int, homogeneous: np.ndarray) -> str:
    group = int(homogeneous[node])
    return MIXED if group < 0 else PALETTE[group % len(PALETTE)]


def _segment_frame(segments, tree: Tree, homogeneous: np.ndarray) -> dict:
    segments = segments
    colours = []
    for row in range(segments.nrows):
        child = int(segments.column("child").values[row])
        node = int(segments.column("node").values[row])
        colours.append(_colour_of(child if child >= 0 else node, homogeneous))
    return {
        "x": segments.column("x").values,
        "y": segments.column("y").values,
        "xend": segments.column("xend").values,
        "yend": segments.column("yend").values,
        "colour": np.asarray(colours, dtype=str),
    }


def _leaf_frame(nodes, tree: Tree, groups: np.ndarray, *, offset: float) -> dict:
    order = tree.leaf_order()
    leaf_colour = [PALETTE[int(groups[leaf]) % len(PALETTE)] for leaf in order]
    if "angle" in nodes:
        angle = nodes.column("angle").values[order]
        radius = float(np.max(nodes.column("radius").values)) + offset
        radians = np.deg2rad(angle)
        x = radius * np.cos(radians)
        y = radius * np.sin(radians)
        rotation = np.where(np.cos(radians) >= 0.0, angle - 90.0, angle + 90.0)
        return {
            "x": x,
            "y": y,
            "label": np.asarray([tree.labels[leaf] for leaf in order], dtype=str),
            "angle": rotation,
            "colour": np.asarray(leaf_colour, dtype=str),
        }
    x = nodes.column("x").values[order]
    y = nodes.column("y").values[order] - offset
    return {
        "x": x,
        "y": y,
        "label": np.asarray([tree.labels[leaf] for leaf in order], dtype=str),
        "angle": np.zeros(tree.n_leaves),
        "colour": np.asarray(leaf_colour, dtype=str),
    }


# ---------------------------------------------------------------------------
# 绘图小工具
# ---------------------------------------------------------------------------


def _rect_limits(nodes, *, bottom: float = 0.18) -> tuple[tuple[float, float], tuple[float, float]]:
    x = nodes.column("x").values
    y = nodes.column("y").values
    xmin, xmax = float(np.min(x)), float(np.max(x))
    ymin, ymax = float(np.min(y)), float(np.max(y))
    pad = 0.045 * (xmax - xmin)
    span = ymax - ymin
    return (xmin - pad, xmax + pad), (ymin - bottom * span, ymax + 0.04 * span)


def _circular_limits() -> tuple[tuple[float, float], tuple[float, float]]:
    return (-1.28, 1.28), (-1.28, 1.28)


def _base(segments: dict, limits, *, linewidth: float = 0.45, equal: bool = False) -> ggplot:
    """底图：一张段表 + 坐标范围；层都挂在这张图上。圆形投影要等比例。"""
    plot = (
        ggplot()
        + geom_segment(
            data=to_column_table(segments),
            mapping=aes(x="x", y="y", xend="xend", yend="yend", colour="colour"),
            linewidth=linewidth,
            lineend="round",
        )
        + scale_colour_identity()
        + scale_x_continuous(limits=limits[0], expand=(0.0, 0.0))
        + scale_y_continuous(limits=limits[1], expand=(0.0, 0.0))
        + theme_void()
        + theme(**{"plot.margin": margin(6, 6, 6, 6)})
    )
    if equal:
        plot = plot + coord_equal()
    return plot


def _label_layer(frame: dict, *, size: float = 2.0):
    return geom_text(
        data=to_column_table(frame),
        mapping=aes(x="x", y="y", label="label", angle="angle", colour="colour"),
        size=size,
        hjust=0.5,
        vjust=0.5,
    )


def _leaf_positions(nodes, tree: Tree, groups: np.ndarray) -> dict:
    """叶端坐标（矩形 / 斜向是 y=0，圆形是外圈），供散点与高亮使用。"""
    order = tree.leaf_order()
    return {
        "x": nodes.column("x").values[order],
        "y": nodes.column("y").values[order],
        "colour": np.asarray(
            [PALETTE[int(group) % len(PALETTE)] for group in groups[order]], dtype=str
        ),
    }


def _tables(tree: Tree, projection: str):
    """共享骨架只有一个 `LayoutResult`（段表）；节点表单独取。"""
    result = tree_layout(tree, projection=projection)  # type: ignore[arg-type]
    return result.table, tree_nodes(tree, projection=projection)  # type: ignore[arg-type]


def _rect_plot(
    segments,
    nodes,
    tree: Tree,
    groups: np.ndarray,
    *,
    linewidth: float = 0.45,
    bottom: float = 0.18,
) -> ggplot:
    homogeneous = _homogeneous(tree, groups)
    frame = _segment_frame(segments, tree, homogeneous)
    labels = _leaf_frame(nodes, tree, groups, offset=0.06 * float(np.max(tree.height)))
    plot = _base(frame, _rect_limits(nodes, bottom=bottom), linewidth=linewidth)
    return plot + _label_layer(labels)


def _circular_plot(
    segments, nodes, tree: Tree, groups: np.ndarray, *, linewidth: float = 0.45
) -> ggplot:
    homogeneous = _homogeneous(tree, groups)
    frame = _segment_frame(segments, tree, homogeneous)
    labels = _leaf_frame(nodes, tree, groups, offset=0.10)
    plot = _base(frame, _circular_limits(), linewidth=linewidth, equal=True)
    return plot + _label_layer(labels, size=2.2)


# ---------------------------------------------------------------------------
# 6 例
# ---------------------------------------------------------------------------


def plot_96() -> ggplot:
    """行 96 · 矩形树：叶端散点 + 4 个切分簇着色。"""
    tree = TREE
    groups = _cut_groups(tree, 4)
    segments, nodes = _tables(tree, "rectangular")
    plot = _rect_plot(segments, nodes, tree, groups)
    points = _leaf_positions(nodes, tree, groups)
    return plot + geom_point(
        data=to_column_table(points),
        mapping=aes(x="x", y="y", colour="colour"),
        size=1.1,
    )


def plot_97() -> ggplot:
    """行 97 · 分支按簇着色，线宽加大（dendextend 风格的 branch coloring）。"""
    groups = _cut_groups(TREE, 4)
    segments, nodes = _tables(TREE, "rectangular")
    return _rect_plot(segments, nodes, TREE, groups, linewidth=0.8)


def plot_98() -> ggplot:
    """行 98 · Interactive dendrogram 的静态首帧：高亮一个叶（R 版可 zoom / brush）。"""
    tree = TREE
    groups = _cut_groups(tree, 4)
    segments, nodes = _tables(tree, "rectangular")
    plot = _rect_plot(segments, nodes, tree, groups)
    positions = _leaf_positions(nodes, tree, groups)
    leaf = int(tree.leaf_order()[2])
    position = int(tree.leaf_order().tolist().index(leaf))
    highlight = {
        "x": np.asarray([positions["x"][position]]),
        "y": np.asarray([positions["y"][position]]),
    }
    # 静态首帧：只把「被 hover 的叶」画成红点；R 版的 zoom / brush 不在本轮。
    return plot + geom_point(
        data=to_column_table(highlight),
        mapping=aes(x="x", y="y"),
        size=2.6,
        colour=HILITE,
    )


def plot_99() -> ggplot:
    """行 99 · 圆形树：叶标签沿切线旋转。"""
    groups = _cut_groups(TREE, 4)
    segments, nodes = _tables(TREE, "circular")
    return _circular_plot(segments, nodes, TREE, groups)


def plot_100() -> ggplot:
    """行 100 · 斜向树（`geom_edge_diagonal` 的简化语义）+ 着色分支。"""
    groups = _cut_groups(TREE, 4)
    segments, nodes = _tables(TREE, "diagonal")
    return _rect_plot(segments, nodes, TREE, groups, linewidth=0.55)


def plot_121() -> ggplot:
    """行 121 · SRplot 风格：矩形树 + 叶端一列簇色条（热图前置）。"""
    tree = TREE
    groups = _cut_groups(tree, 4)
    segments, nodes = _tables(tree, "rectangular")
    plot = _rect_plot(segments, nodes, tree, groups, bottom=0.32)
    order = tree.leaf_order()
    x = nodes.column("x").values[order]
    step = 1.0 / tree.n_leaves
    ymax = float(np.max(tree.height))
    strip = {
        "xmin": x - 0.5 * step,
        "xmax": x + 0.5 * step,
        "ymin": np.full(tree.n_leaves, -0.22 * ymax),
        "ymax": np.full(tree.n_leaves, -0.12 * ymax),
        "fill": np.asarray([PALETTE[int(g) % len(PALETTE)] for g in groups[order]], dtype=str),
    }
    return (
        plot
        + geom_rect(
            data=to_column_table(strip),
            mapping=aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax", fill="fill"),
            colour="white",
            linewidth=0.2,
        )
        + scale_fill_identity()
    )


PLOTS = {
    96: plot_96,
    97: plot_97,
    98: plot_98,
    99: plot_99,
    100: plot_100,
    121: plot_121,
}


# ---------------------------------------------------------------------------
# 命令行
# ---------------------------------------------------------------------------


def build_figure(row: int) -> ggplot:
    return PLOTS[row]()


def check() -> int:
    problems: list[str] = []
    limit = 512 * 1024
    for row in ROWS:
        scene = build_scene({"plot": build_figure(row), "size": list(SIZE)})
        size = len(encode(scene))
        print(f"row {row:>3}  IR {size:>7} B")
        if size > limit:
            problems.append(f"行 {row}: IR {size} B > {limit} B")
    if problems:
        for problem in problems:
            print(f"FAIL {problem}", file=sys.stderr)
        return 1
    print("ok: 6 例 IR 均在 512 KiB 内")
    return 0


def render(directory: Path) -> int:
    from gg4py import ggsave

    directory.mkdir(parents=True, exist_ok=True)
    for row in ROWS:
        figure = build_figure(row)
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
