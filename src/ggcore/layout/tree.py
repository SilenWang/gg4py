"""聚类树布局：R `hclust` 兼容叶序 + 矩形 / 圆形 / 斜向三种投影（SIL-1216 · B2-TREE）。

输入是**已经聚好的树**，不是原始数据：本模块不做距离计算、不做 linkage 更新，
只负责把树摆成坐标。三种输入形态统一归一成 :class:`Tree`：

1. :func:`tree_from_linkage` —— scipy 风格的 `(n−1)×3` 矩阵，行
   `[left, right, distance]`，其中 `0..n−1` 是叶、`n+i` 是第 i 行生成的内部节点；
2. :func:`tree_from_hclust` —— R `hclust` 的 `merge`（`(n−1)×2`，负数 `-k` 表示
   第 k 个叶（1-based），正数 `j` 表示第 j 行合并出的簇）+ `height`；
3. :func:`tree_from_edges` —— 任意层级的父子 / 高度表（`parent`、`child` 两条边
   列 + 内部节点高度映射）。

叶序与 R `hclust$order` **逐位一致**，规则来自 R 源码
`src/library/stats/src/hclust.f` 的 `HCASS2`（见 `docs/notes/layout.md` §叶序）：

- 两个子节点都是叶：原始叶号小的在左；
- 一个叶、一个内部节点：叶在左；
- 两个都是内部节点：**先合并出来的（合并行号小）在左**；`hclust` 的叶序函数
  不读 `height`，所以高度并列时也按合并行号，不按高度均值。

三种投影（`tree_layout(..., projection=...)`）：

- ``"rectangular"``：直角折线（竖段 + 水平连接段），叶等距占 `[0, 1]`，`y` 是高度；
- ``"circular"``：叶等分圆周（第 k 个叶中心角 `360°·(k+0.5)/n`，0° 在 3 点钟、
  逆时针），半径 `r = 1 − height/height_max`（叶在外圈、根在圆心），段表里径向段
  加按弦高误差 ≤ `max_chord_error_pt` 离散的圆弧折线；
- ``"diagonal"``：与矩形同一套叶位 / 高度，但每条边是一根从子节点直接连到父节点的
  斜线（ggraph `geom_edge_diagonal` 的简化语义）。

输出契约复用 SIL-1215 在 `ggcore.layout` 立的骨架（`LayoutResult` +
`assemble_table`），不另立结果类型：

- :func:`tree_layout` 返回 :class:`ggcore.layout.LayoutResult`：`table` 是**段表**
  （每行一个直线段，可直接喂 `geom_segment`），`order` 是**叶序**（原始叶号，
  与 `hclust$order` 一致），`bounds` 是 `(xmin, ymin, xmax, ymax)`；
- :func:`tree_nodes` 返回**节点表**（每节点一行：`node` / `parent` / `leaf` /
  `height` / `is_leaf` / `leaf_order` / `x` / `y`；圆形另加 `angle` 度、`radius`
  0..1）；下游 HEATMAP / EDGE 用这张表，段表只负责画分支。

    >>> linkage = np.array([[0, 1, 1.0], [2, 3, 2.0]])   # n = 3
    >>> tree = tree_from_linkage(linkage)
    >>> tree.leaf_order().tolist()
    [2, 0, 1]
    >>> result = tree_layout(tree, projection="circular")

numpy-only：只 import 标准库 + numpy。
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np

from ggcore.data import ColumnTable
from ggcore.layout import LayoutResult, assemble_table

__all__ = [
    "Projection",
    "Tree",
    "TreeError",
    "circular",
    "diagonal",
    "rectangular",
    "tree_from_edges",
    "tree_from_hclust",
    "tree_from_linkage",
    "tree_layout",
    "tree_projections",
]

#: 支持的投影名。
Projection = Literal["rectangular", "circular", "diagonal"]

_PROJECTIONS: tuple[str, ...] = ("rectangular", "circular", "diagonal")

#: 圆弧离散默认按 200 pt 的物理半径算弦高；调用方可按实际版面覆盖。
DEFAULT_RADIUS_PT = 200.0
#: 圆弧离散的最大弦高误差（pt），与计划 §2「曲线离散」同一口径。
DEFAULT_MAX_CHORD_ERROR_PT = 0.15


class TreeError(ValueError):
    """树输入不合法（编号越界、缺根、环、高度缺失……）。"""


def _readonly(array: np.ndarray) -> np.ndarray:
    frozen = np.array(array, copy=True, subok=False)
    frozen.setflags(write=False)
    return frozen


@dataclass(frozen=True)
class Tree:
    """归一化后的二叉树。

    节点编号固定为 scipy 约定：叶是 `0..n−1`（原始叶序），内部节点是
    `n..2n−2`，且**按创建顺序编号**（子节点编号一定小于父节点）。根是
    `2n−2`。`height` 是每个节点的高度（叶固定 0），`labels` 是叶的显示名，
    顺序对应原始叶号 `0..n−1`。
    """

    children: np.ndarray
    height: np.ndarray
    labels: tuple[str, ...]
    _n_leaves: int

    def __post_init__(self) -> None:
        children = np.asarray(self.children)
        height = np.asarray(self.height)
        if children.ndim != 2 or children.shape[1] != 2:
            raise TreeError(f"children 必须是 (n_nodes, 2)，实际 {children.shape}")
        if height.ndim != 1 or height.shape[0] != children.shape[0]:
            raise TreeError(f"height 形状 {height.shape} 与节点数 {children.shape[0]} 不一致")
        n = int(self._n_leaves)
        if children.shape[0] != 2 * n - 1:
            raise TreeError(f"{n} 个叶应有一共 {2 * n - 1} 个节点，实际 {children.shape[0]}")
        if len(self.labels) != n:
            raise TreeError(f"labels 有 {len(self.labels)} 个，叶是 {n} 个")
        if not np.all(np.isfinite(height)):
            raise TreeError("height 里有非有限值")
        if np.any(height < 0):
            raise TreeError("height 不能为负")
        for node in range(n, 2 * n - 1):
            left, right = int(children[node, 0]), int(children[node, 1])
            if not (0 <= left < node and 0 <= right < node and left != right):
                raise TreeError(f"内部节点 {node} 的子节点 ({left}, {right}) 不合规")
        if np.any(children[:n] != -1):
            raise TreeError("叶节点的 children 必须是 (-1, -1)")
        object.__setattr__(self, "children", _readonly(children.astype(np.int64, copy=False)))
        object.__setattr__(self, "height", _readonly(height.astype(np.float64, copy=False)))

    # -- 结构 -------------------------------------------------------------

    @property
    def n_leaves(self) -> int:
        return self._n_leaves

    @property
    def n_nodes(self) -> int:
        return 2 * self._n_leaves - 1

    @property
    def root(self) -> int:
        return self.n_nodes - 1

    @property
    def is_leaf(self) -> np.ndarray:
        return self.children[:, 0] < 0

    def parent(self) -> np.ndarray:
        """父节点编号；根为 -1。"""
        parent = np.full(self.n_nodes, -1, dtype=np.int64)
        for node in range(self.n_leaves, self.n_nodes):
            for child in self.children[node]:
                parent[int(child)] = node
        return parent

    def ordered_children(self, node: int) -> tuple[int, int]:
        """按 R `hclust` 的规则给出左右子节点。

        节点编号本身已经编码了 HCASS2 的三条判据：叶是 `0..n−1`、内部节点是
        `n..2n−2` 且按合并先后编号，所以「叶优先、同类按合并先后」等价于
        「按节点编号升序」。
        """
        left = int(self.children[node, 0])
        right = int(self.children[node, 1])
        return (left, right) if left < right else (right, left)

    def leaf_order(self) -> np.ndarray:
        """与 R `hclust$order` 一致的叶序（返回原始叶号，0-based）。"""
        order: list[int] = []
        stack = [self.root]
        while stack:
            node = stack.pop()
            if node < self.n_leaves:
                order.append(node)
                continue
            left, right = self.ordered_children(node)
            stack.append(right)
            stack.append(left)
        return _readonly(np.asarray(order, dtype=np.int64))

    def __repr__(self) -> str:
        return f"Tree(n_leaves={self.n_leaves}, height_max={float(np.max(self.height)):.6g})"


# ---------------------------------------------------------------------------
# 三种构造器
# ---------------------------------------------------------------------------


def tree_from_linkage(
    linkage: Sequence[Sequence[float]] | np.ndarray,
    n_leaves: int | None = None,
    *,
    labels: Sequence[str] | None = None,
) -> Tree:
    """scipy 风格 `(n−1)×3` 的 linkage → :class:`Tree`。

    叶编号 `0..n−1`，第 i 行的 `[left, right, distance]` 生成内部节点 `n+i`。
    距离列只作为节点高度使用，不要求单调（centroid / median 可以下降）。
    """
    matrix = np.asarray(linkage, dtype=np.float64)
    if matrix.ndim != 2 or matrix.shape[1] != 3:
        raise TreeError(f"linkage 必须是 (n−1, 3)，实际 {matrix.shape}")
    if matrix.shape[0] < 1:
        raise TreeError("至少要有 2 个叶（linkage 至少 1 行）")
    n = matrix.shape[0] + 1 if n_leaves is None else int(n_leaves)
    if n < 2 or matrix.shape[0] != n - 1:
        raise TreeError(f"{n} 个叶应有 {n - 1} 行 linkage，实际 {matrix.shape[0]} 行")
    if not np.all(np.isfinite(matrix[:, 2])):
        raise TreeError("linkage 的距离列有非有限值")

    children = np.full((2 * n - 1, 2), -1, dtype=np.int64)
    for row in range(n - 1):
        for slot in (0, 1):
            value = matrix[row, slot]
            if not math.isfinite(value) or value != math.floor(value):
                raise TreeError(f"linkage 第 {row} 行的子节点编号不是整数：{value!r}")
            node = int(value)
            if not 0 <= node < n + row:
                raise TreeError(f"linkage 第 {row} 行引用了尚未生成的节点 {node}")
            children[n + row, slot] = node
        if children[n + row, 0] == children[n + row, 1]:
            raise TreeError(f"linkage 第 {row} 行把同一个节点合并了两次")

    used = np.bincount(children[children >= 0], minlength=2 * n - 1)
    if np.any(used[: 2 * n - 2] != 1) or used[2 * n - 2] != 0:
        raise TreeError("linkage 不是一棵覆盖所有节点的树（有节点被漏掉或重复使用）")

    height = np.zeros(2 * n - 1, dtype=np.float64)
    height[n:] = matrix[:, 2]
    return Tree(children, height, _labels_of(labels, n), n)


def tree_from_hclust(
    merge: Sequence[Sequence[float]] | np.ndarray,
    height: Sequence[float] | np.ndarray,
    *,
    labels: Sequence[str] | None = None,
) -> Tree:
    """R `hclust` 的 `merge` + `height` → :class:`Tree`。

    `merge` 用 R 的编码：负数 `-k` 是第 k 个叶（1-based），正数 `j` 是第 j 行
    （1-based）合并出的簇；`height` 与 `merge` 行一一对应。
    """
    matrix = np.asarray(merge)
    if matrix.ndim != 2 or matrix.shape[1] != 2:
        raise TreeError(f"merge 必须是 (n−1, 2)，实际 {matrix.shape}")
    n = matrix.shape[0] + 1
    if n < 2:
        raise TreeError("至少要有 2 个叶（merge 至少 1 行）")
    heights = np.asarray(height, dtype=np.float64)
    if heights.ndim != 1 or heights.shape[0] != n - 1:
        raise TreeError(f"height 应有 {n - 1} 个，实际 {heights.shape}")
    if not np.all(np.isfinite(heights)):
        raise TreeError("height 里有非有限值")
    if not np.all(np.isfinite(matrix.astype(np.float64, copy=False))):
        raise TreeError("merge 里有非有限值")

    children = np.full((2 * n - 1, 2), -1, dtype=np.int64)
    for row in range(n - 1):
        for slot in (0, 1):
            value = matrix[row, slot]
            if value != math.floor(value) or value == 0:
                raise TreeError(f"merge 第 {row + 1} 行的编号不合规：{value!r}")
            ref = int(value)
            if ref < 0:
                node = -ref - 1
                if not 0 <= node < n:
                    raise TreeError(f"merge 第 {row + 1} 行引用了越界的叶 {-ref}")
            else:
                if not 1 <= ref <= row:
                    raise TreeError(f"merge 第 {row + 1} 行引用了尚未生成的合并行 {ref}")
                node = n + ref - 1
            children[n + row, slot] = node
        if children[n + row, 0] == children[n + row, 1]:
            raise TreeError(f"merge 第 {row + 1} 行把同一个节点合并了两次")

    used = np.bincount(children[children >= 0], minlength=2 * n - 1)
    if np.any(used[: 2 * n - 2] != 1) or used[2 * n - 2] != 0:
        raise TreeError("merge 不是一棵覆盖所有节点的树（有节点被漏掉或重复使用）")

    full_height = np.zeros(2 * n - 1, dtype=np.float64)
    full_height[n:] = heights
    return Tree(children, full_height, _labels_of(labels, n), n)


def tree_from_edges(
    parent: Sequence[Any],
    child: Sequence[Any],
    height: Mapping[Any, float] | None = None,
    *,
    labels: Mapping[Any, str] | None = None,
) -> Tree:
    """父子 / 高度表 → :class:`Tree`。

    `parent` / `child` 是等长的节点 id 序列（整数或字符串均可），`height` 是
    **内部节点** id → 高度；叶没有高度（固定 0）。叶的原始编号按它们在
    `child` 里首次出现的顺序；内部节点按后序（先子后父）编号，等价于
    `hclust` 的合并行号。
    """
    parents = list(parent)
    children_in = list(child)
    if len(parents) != len(children_in):
        raise TreeError(f"parent 有 {len(parents)} 个、child 有 {len(children_in)} 个，必须等长")
    if not parents:
        raise TreeError("边表为空")
    pairs: list[tuple[Any, Any]] = []
    seen_child: set[Any] = set()
    for p, c in zip(parents, children_in, strict=True):
        if p == c:
            raise TreeError(f"自环：{p!r} → {c!r}")
        if c in seen_child:
            raise TreeError(f"节点 {c!r} 出现了不止一个父节点")
        seen_child.add(c)
        pairs.append((p, c))

    parent_set = set(parents)
    leaves = [c for _p, c in pairs if c not in parent_set]
    if len(set(leaves)) != len(leaves):
        raise TreeError("叶 id 重复")
    roots = [p for p in dict.fromkeys(parents) if p not in seen_child]
    if len(roots) != 1:
        raise TreeError(f"边表必须构成一棵单根树，实际根有 {len(roots)} 个：{roots!r}")
    root = roots[0]

    kids: dict[Any, list[Any]] = {}
    for p, c in pairs:
        kids.setdefault(p, []).append(c)
    for node, node_kids in kids.items():
        if len(node_kids) != 2:
            raise TreeError(f"内部节点 {node!r} 有 {len(node_kids)} 个子节点，只支持二叉树")
    leaf_ids = {leaf: index for index, leaf in enumerate(leaves)}
    height_map = {} if height is None else dict(height)
    for node in kids:
        if node not in height_map:
            raise TreeError(f"内部节点 {node!r} 缺少高度（height 映射）")

    # 后序编号：先递归子树，再给父节点编号。
    order: list[Any] = []
    stack: list[tuple[Any, bool]] = [(root, False)]
    while stack:
        node, visited = stack.pop()
        if node in leaf_ids:
            continue
        if visited:
            order.append(node)
            continue
        stack.append((node, True))
        for kid in reversed(kids[node]):
            if kid not in leaf_ids:
                stack.append((kid, False))

    n = len(leaves)
    index = {node: n + i for i, node in enumerate(order)}
    total = 2 * n - 1
    child_array = np.full((total, 2), -1, dtype=np.int64)
    for node in order:
        for slot, kid in enumerate(kids[node]):
            child_array[index[node], slot] = leaf_ids[kid] if kid in leaf_ids else index[kid]
    height_array = np.zeros(total, dtype=np.float64)
    for node in order:
        value = float(height_map[node])
        if not math.isfinite(value) or value < 0:
            raise TreeError(f"节点 {node!r} 的高度不合规：{value!r}")
        height_array[index[node]] = value
    label_tuple = (
        tuple(str(labels.get(leaf, leaf)) for leaf in leaves)
        if labels is not None
        else tuple(str(leaf) for leaf in leaves)
    )
    return Tree(child_array, height_array, label_tuple, n)


def _labels_of(labels: Sequence[str] | None, n: int) -> tuple[str, ...]:
    """叶标签：缺省沿用 R `hclust` 的 `1..n`。"""
    if labels is None:
        return tuple(str(index + 1) for index in range(n))
    resolved = tuple(str(label) for label in labels)
    if len(resolved) != n:
        raise TreeError(f"labels 有 {len(resolved)} 个，叶是 {n} 个")
    return resolved


# ---------------------------------------------------------------------------
# 投影
# ---------------------------------------------------------------------------


def tree_layout(
    source: Tree | Sequence[Sequence[float]] | np.ndarray,
    *,
    projection: Projection = "rectangular",
    radius_pt: float = DEFAULT_RADIUS_PT,
    max_chord_error_pt: float = DEFAULT_MAX_CHORD_ERROR_PT,
) -> LayoutResult:
    """把树摆成坐标表。`source` 可以是 :class:`Tree` 或 `(n−1)×3` linkage。

    返回的 `LayoutResult.table` 是段表（每行一个 `geom_segment` 可画的直线段），
    `order` 是叶序（原始叶号，`hclust$order` 口径），`bounds` 是
    `(xmin, ymin, xmax, ymax)`。节点坐标用 :func:`tree_nodes`。
    """
    tree = source if isinstance(source, Tree) else tree_from_linkage(source)
    _check_projection(projection)
    _nodes, segments, bounds = _geometry(
        tree, projection, radius_pt=radius_pt, max_chord_error_pt=max_chord_error_pt
    )
    return LayoutResult(
        table=assemble_table(segments),
        bounds=bounds,
        order=_leaf_order_tuple(tree),
    )


def tree_nodes(
    source: Tree | Sequence[Sequence[float]] | np.ndarray,
    *,
    projection: Projection = "rectangular",
    radius_pt: float = DEFAULT_RADIUS_PT,
    max_chord_error_pt: float = DEFAULT_MAX_CHORD_ERROR_PT,
) -> ColumnTable:
    """节点坐标表：每节点一行；列见模块 docstring 与 `docs/notes/layout.md`。"""
    tree = source if isinstance(source, Tree) else tree_from_linkage(source)
    _check_projection(projection)
    nodes, _segments, _bounds = _geometry(
        tree, projection, radius_pt=radius_pt, max_chord_error_pt=max_chord_error_pt
    )
    return assemble_table(nodes)


def tree_projections(
    source: Tree | Sequence[Sequence[float]] | np.ndarray,
    *,
    radius_pt: float = DEFAULT_RADIUS_PT,
    max_chord_error_pt: float = DEFAULT_MAX_CHORD_ERROR_PT,
) -> dict[str, LayoutResult]:
    """一次返回三种投影的段表（下游 HEATMAP / EDGE 可按需取节点表）。"""
    tree = source if isinstance(source, Tree) else tree_from_linkage(source)
    return {
        name: tree_layout(
            tree,
            projection=name,  # type: ignore[arg-type]
            radius_pt=radius_pt,
            max_chord_error_pt=max_chord_error_pt,
        )
        for name in _PROJECTIONS
    }


def rectangular(tree: Tree) -> LayoutResult:
    """直角折线树：叶等距占 `[0, 1]`，内部节点 x 取子节点中点，y 是高度。"""
    return tree_layout(tree, projection="rectangular")


def diagonal(tree: Tree) -> LayoutResult:
    """斜向树：叶位 / 高度与矩形一致，但每条边是一根子→父的斜线。"""
    return tree_layout(tree, projection="diagonal")


def circular(
    tree: Tree,
    *,
    radius_pt: float = DEFAULT_RADIUS_PT,
    max_chord_error_pt: float = DEFAULT_MAX_CHORD_ERROR_PT,
) -> LayoutResult:
    """圆形树：叶等分圆周，半径 `1 − height/height_max`（叶外圈、根圆心）。"""
    return tree_layout(
        tree,
        projection="circular",
        radius_pt=radius_pt,
        max_chord_error_pt=max_chord_error_pt,
    )


def _check_projection(projection: str) -> None:
    if projection not in _PROJECTIONS:
        raise TreeError(f"未知投影 {projection!r}（支持：{', '.join(_PROJECTIONS)}）")


def _leaf_order_tuple(tree: Tree) -> tuple[int, ...]:
    return tuple(int(leaf) for leaf in tree.leaf_order())


def _geometry(
    tree: Tree,
    projection: str,
    *,
    radius_pt: float,
    max_chord_error_pt: float,
) -> tuple[dict[str, Any], dict[str, Any], tuple[float, float, float, float]]:
    """一次算出 (节点表列, 段表列, bounds)；三种投影共用这套装配。"""
    if projection == "circular":
        return _circular_geometry(tree, radius_pt=radius_pt, max_chord_error_pt=max_chord_error_pt)
    x = _slot_x(tree)
    y = tree.height
    nodes = _node_frame(tree, x, y, None, None)
    if projection == "rectangular":
        segments = _rect_segments(tree, x, y)
    else:
        segments = _edge_rows(tree, x, y, "diagonal")
    height_max = float(np.max(y))
    return nodes, segments, (0.0, 0.0, 1.0, height_max)


# ---------------------------------------------------------------------------
# 表装配
# ---------------------------------------------------------------------------


def _slot_x(tree: Tree) -> np.ndarray:
    """叶占 n 个等宽槽位，内部节点取子节点中点（自底向上）。"""
    n = tree.n_leaves
    order = tree.leaf_order()
    x = np.zeros(tree.n_nodes, dtype=np.float64)
    for slot, leaf in enumerate(order):
        x[leaf] = (slot + 0.5) / n
    for node in range(n, tree.n_nodes):
        left, right = tree.ordered_children(node)
        x[node] = 0.5 * (x[left] + x[right])
    return x


def _node_frame(
    tree: Tree,
    x: np.ndarray,
    y: np.ndarray,
    angle: np.ndarray | None,
    radius: np.ndarray | None,
) -> dict[str, Any]:
    n = tree.n_leaves
    order = tree.leaf_order()
    position = np.full(tree.n_nodes, -1, dtype=np.int64)
    position[order] = np.arange(n)
    leaf = np.full(tree.n_nodes, -1, dtype=np.int64)
    leaf[:n] = np.arange(n)
    columns: dict[str, Any] = {
        "node": np.arange(tree.n_nodes, dtype=np.int64),
        "parent": tree.parent(),
        "leaf": leaf,
        "height": tree.height,
        "is_leaf": tree.is_leaf,
        "leaf_order": position,
        "x": x,
        "y": y,
    }
    if angle is not None:
        columns["angle"] = angle
        columns["radius"] = radius
    return columns


def _edge_rows(tree: Tree, x: np.ndarray, y: np.ndarray, kind: str) -> dict[str, Any]:
    rows: dict[str, list[Any]] = {
        "node": [],
        "child": [],
        "kind": [],
        "x": [],
        "y": [],
        "xend": [],
        "yend": [],
        "height": [],
        "heightend": [],
        "angle": [],
        "angleend": [],
    }
    for node in range(tree.n_leaves, tree.n_nodes):
        left, right = tree.ordered_children(node)
        for child in (left, right):
            rows["node"].append(int(node))
            rows["child"].append(int(child))
            rows["kind"].append(kind)
            rows["x"].append(float(x[child]))
            rows["y"].append(float(y[child]))
            rows["xend"].append(float(x[node]))
            rows["yend"].append(float(y[node]))
            rows["height"].append(float(y[child]))
            rows["heightend"].append(float(y[node]))
            rows["angle"].append(0.0)
            rows["angleend"].append(0.0)
    return _finalize_rows(rows)


def _rect_segments(tree: Tree, x: np.ndarray, y: np.ndarray) -> dict[str, Any]:
    rows: dict[str, list[Any]] = {
        "node": [],
        "child": [],
        "kind": [],
        "x": [],
        "y": [],
        "xend": [],
        "yend": [],
        "height": [],
        "heightend": [],
        "angle": [],
        "angleend": [],
    }
    for node in range(tree.n_leaves, tree.n_nodes):
        left, right = tree.ordered_children(node)
        for child in (left, right):
            _append_segment(
                rows,
                kind="vertical",
                node=int(node),
                child=int(child),
                x=float(x[child]),
                y=float(y[child]),
                xend=float(x[child]),
                yend=float(y[node]),
                height=float(y[child]),
                heightend=float(y[node]),
            )
        _append_segment(
            rows,
            kind="connector",
            node=int(node),
            child=-1,
            x=float(x[left]),
            y=float(y[node]),
            xend=float(x[right]),
            yend=float(y[node]),
            height=float(y[node]),
            heightend=float(y[node]),
        )
    return _finalize_rows(rows)


def _circular_geometry(
    tree: Tree,
    *,
    radius_pt: float,
    max_chord_error_pt: float,
) -> tuple[dict[str, Any], dict[str, Any], tuple[float, float, float, float]]:
    if radius_pt <= 0:
        raise TreeError("radius_pt 必须为正")
    if not 0 < max_chord_error_pt < radius_pt:
        raise TreeError("max_chord_error_pt 必须为正且小于 radius_pt")
    n = tree.n_leaves
    order = tree.leaf_order()
    # 叶中心角：360°·(k+0.5)/n，0° 在 3 点钟、逆时针；避免叶压在 0°/360° 接缝上。
    leaf_angle = np.empty(n, dtype=np.float64)
    for slot in range(n):
        leaf_angle[order[slot]] = 360.0 * (slot + 0.5) / n

    lo = np.zeros(tree.n_nodes, dtype=np.float64)
    hi = np.zeros(tree.n_nodes, dtype=np.float64)
    angle = np.zeros(tree.n_nodes, dtype=np.float64)
    for leaf in range(n):
        lo[leaf] = hi[leaf] = leaf_angle[leaf]
        angle[leaf] = leaf_angle[leaf]
    for node in range(n, tree.n_nodes):
        left, right = tree.ordered_children(node)
        lo[node] = lo[left]
        hi[node] = hi[right]
        angle[node] = 0.5 * (lo[node] + hi[node])

    height_max = float(np.max(tree.height))
    if height_max > 0:
        radius = 1.0 - tree.height / height_max
    else:  # 退化：所有高度都是 0，仍然把叶放到外圈。
        radius = np.where(tree.is_leaf, 1.0, 0.0)
    radians = np.deg2rad(angle)
    x = radius * np.cos(radians)
    y = radius * np.sin(radians)

    segments = _circular_segments(
        tree,
        angle,
        radius,
        radius_pt=radius_pt,
        max_chord_error_pt=max_chord_error_pt,
    )
    nodes = _node_frame(tree, x, y, angle, radius)
    all_x = np.concatenate([x, segments["x"], segments["xend"]])
    all_y = np.concatenate([y, segments["y"], segments["yend"]])
    bounds = (float(all_x.min()), float(all_y.min()), float(all_x.max()), float(all_y.max()))
    return nodes, segments, bounds


def _circular_segments(
    tree: Tree,
    angle: np.ndarray,
    radius: np.ndarray,
    *,
    radius_pt: float,
    max_chord_error_pt: float,
) -> dict[str, Any]:
    rows: dict[str, list[Any]] = {
        "node": [],
        "child": [],
        "kind": [],
        "x": [],
        "y": [],
        "xend": [],
        "yend": [],
        "height": [],
        "heightend": [],
        "angle": [],
        "angleend": [],
    }
    radians = np.deg2rad(angle)
    for node in range(tree.n_leaves, tree.n_nodes):
        left, right = tree.ordered_children(node)
        for child in (left, right):
            _append_segment(
                rows,
                kind="radial",
                node=int(node),
                child=int(child),
                x=float(radius[child] * math.cos(radians[child])),
                y=float(radius[child] * math.sin(radians[child])),
                xend=float(radius[node] * math.cos(radians[child])),
                yend=float(radius[node] * math.sin(radians[child])),
                height=float(tree.height[child]),
                heightend=float(tree.height[node]),
                angle=float(angle[child]),
                angleend=float(angle[child]),
            )
        # 父节点半径上的圆弧，连接两个子节点的角度；离散成折线。
        for start, end in _arc_samples(
            angle[left], angle[right], radius_pt=radius_pt, max_chord_error_pt=max_chord_error_pt
        ):
            _append_segment(
                rows,
                kind="arc",
                node=int(node),
                child=-1,
                x=float(radius[node] * math.cos(math.radians(start))),
                y=float(radius[node] * math.sin(math.radians(start))),
                xend=float(radius[node] * math.cos(math.radians(end))),
                yend=float(radius[node] * math.sin(math.radians(end))),
                height=float(tree.height[node]),
                heightend=float(tree.height[node]),
                angle=float(start),
                angleend=float(end),
            )
    return _finalize_rows(rows)


def _append_segment(
    rows: dict[str, list[Any]],
    *,
    kind: str,
    node: int,
    child: int,
    x: float,
    y: float,
    xend: float,
    yend: float,
    height: float,
    heightend: float,
    angle: float = 0.0,
    angleend: float = 0.0,
) -> None:
    rows["node"].append(node)
    rows["child"].append(child)
    rows["kind"].append(kind)
    rows["x"].append(x)
    rows["y"].append(y)
    rows["xend"].append(xend)
    rows["yend"].append(yend)
    rows["height"].append(height)
    rows["heightend"].append(heightend)
    rows["angle"].append(angle)
    rows["angleend"].append(angleend)


def _finalize_rows(rows: dict[str, list[Any]]) -> dict[str, Any]:
    return {
        "node": np.asarray(rows["node"], dtype=np.int64),
        "child": np.asarray(rows["child"], dtype=np.int64),
        "kind": np.asarray(rows["kind"], dtype=str),
        "x": np.asarray(rows["x"], dtype=np.float64),
        "y": np.asarray(rows["y"], dtype=np.float64),
        "xend": np.asarray(rows["xend"], dtype=np.float64),
        "yend": np.asarray(rows["yend"], dtype=np.float64),
        "height": np.asarray(rows["height"], dtype=np.float64),
        "heightend": np.asarray(rows["heightend"], dtype=np.float64),
        "angle": np.asarray(rows["angle"], dtype=np.float64),
        "angleend": np.asarray(rows["angleend"], dtype=np.float64),
    }


def _arc_samples(
    start_deg: float,
    end_deg: float,
    *,
    radius_pt: float,
    max_chord_error_pt: float,
) -> list[tuple[float, float]]:
    """把一段圆弧按弦高误差上限切成若干直线段，返回每段的起止角（度）。"""
    span = abs(end_deg - start_deg)
    if span <= 0.0:
        return [(start_deg, start_deg)]
    if radius_pt <= max_chord_error_pt:
        step = math.pi / 2.0
    else:
        step = 2.0 * math.acos(1.0 - max_chord_error_pt / radius_pt)
    count = max(1, math.ceil(math.radians(span) / step))
    count = min(count, 4096)
    steps = [
        (
            start_deg + (end_deg - start_deg) * i / count,
            start_deg + (end_deg - start_deg) * (i + 1) / count,
        )
        for i in range(count)
    ]
    return steps
