"""聚类热图布局：pheatmap 兼容的行/列顺序 + 切分 + 注释轨道（SIL-1220 · B2-HEATMAP）。

本模块只做**摆位**，不做聚类、不做颜色映射：

- 行/列顺序的**唯一来源**是 :mod:`ggcore.layout.tree` 的
  :meth:`Tree.leaf_order`（R `hclust$order` 口径，见 `docs/notes/layout.md` §3.3）。
  这里不重新实现聚类，也不写第二套叶序；调用方把已经聚好的 :class:`Tree`
  （或 scipy 风格 linkage）传进来。
- 切分语义照 R `stats::cutree`（`k` 与 `h` 两种），**缝隙**照 `pheatmap`
  的 `find_gaps()`：切分只决定「在第几个 tile 边界留白」，不重排行列。

坐标口径（与 `pheatmap` 的 `find_coordinates()` 同构）：

- 每格宽度 ``cell = (总宽 − 缝隙数 × gap_pt) / n``，缝隙在 tile 之间占
  ``gap_pt``（pheatmap 是 `unit(4, "bigpts")`，默认 4 pt）；
- 第 k 格（1-based）左边界 ``(k−1)·cell + gap_pt·#{缝隙 < k}``，所以**缝隙
  吃掉的是真实的版面空间**，不是叠一条白线；
- 注释轨道的每一格与对应 tile **共用同一套边界函数**，所以轨道边界与 tile
  列/行宽严格相等（浮点上逐位相等，远小于 0.1 pt 的验收门槛）。

输出的坐标单位是 **pt**（设计尺寸下的点，1 pt = 1 bigpt），原点在热图面板
左下角：矩阵本体占 ``(0, 0) − (body_width, body_height)``，行按 `row_order`
自上而下、列按 `col_order` 自左向右。所有表共用一个坐标系，调用方把它映射到
版面上（`coord_equal()` + 相同的 scale limits）即可保持 1:1。

与 `pheatmap` 对齐的几条硬规则（详见 `docs/notes/layout.md` §4）：

1. **顺序**：`cluster_rows/cols = TRUE` 时用 `hclust$order`；不聚类时用自然
   顺序 `0..n−1`（`pheatmap` 的 `row_order = 1:nrow`）。
2. **cutree 编号**：R 的 `cutree` 按**原始观测号** `1..n` 扫描编号（不是树
   序），所以簇号顺序由「该簇里最小的原始叶号」决定；这里逐位照做。
3. **缝隙**：`cutree_rows = k` 时缝隙 = 叶序相邻两格簇号变化处；`pheatmap`
   的 `gaps_row` 参数在**聚类分支里会被覆盖为 NULL**，本模块同样让显式
   `gaps_row` 只在「未聚类」时生效。
4. **未聚类时** `cutree_*` 被忽略（`pheatmap` 的 cutree 分支只在
   `cluster_rows/cols` 为真时执行）。
5. **NA**：矩阵里的 NA 原样进 `value` 列（`ColumnTable` 的 na_mask），颜色
   由调用方给 `na_col`（`pheatmap` 默认 `#DDDDDD`），布局不丢行/列。

numpy-only：只 import 标准库 + numpy。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from ggcore.layout import LayoutResult, assemble_table
from ggcore.layout.tree import Tree, tree_from_hclust, tree_from_linkage, tree_layout

__all__ = [
    "DEFAULT_GAP_PT",
    "HeatmapError",
    "HeatmapLayout",
    "cutree",
    "find_gaps",
    "heatmap_layout",
]

#: 缝隙宽度（pt）。`pheatmap::find_coordinates()` 用 `unit(4, "bigpts")`。
DEFAULT_GAP_PT = 4.0
#: 注释轨道厚度（pt）。`pheatmap` 用 `fontsize`（默认 10 bigpts）。
DEFAULT_TRACK_THICKNESS_PT = 10.0
#: 相邻两条注释轨道之间的留白（pt）。`pheatmap` 是 2 bigpts。
DEFAULT_TRACK_GAP_PT = 2.0
#: 矩阵边到第一条注释轨道近边的距离（pt）。`pheatmap` 是 3 bigpts。
DEFAULT_TRACK_OFFSET_PT = 3.0
#: 注释轨道块与树之间的留白（pt）。
DEFAULT_TREE_GAP_PT = 2.0
#: 行树宽度 / 列树高度（pt）。`pheatmap` 的 `treeheight_row/col` 默认 50。
DEFAULT_TREE_ROW_WIDTH_PT = 50.0
DEFAULT_TREE_COL_HEIGHT_PT = 50.0
#: 标签锚点到矩阵边的距离（pt）。
DEFAULT_LABEL_PAD_PT = 3.0
#: `pheatmap::draw_dendrogram()` 把高度缩到 `1/1.05`，让根不贴边。
TREE_HEIGHT_HEADROOM = 1.05


class HeatmapError(ValueError):
    """热图布局输入不合法（切分冲突、缝隙越界、树与矩阵不匹配……）。"""


# ---------------------------------------------------------------------------
# 切分（R stats::cutree 语义）
# ---------------------------------------------------------------------------


def _coerce_tree(source: Any) -> Tree:
    if isinstance(source, Tree):
        return source
    if isinstance(source, Mapping):
        # R `hclust` 口径的 dict（`ggcore.cluster.hclust()` 的返回值）可直接用。
        if "merge" in source and "height" in source:
            return tree_from_hclust(source["merge"], source["height"])
        raise HeatmapError(
            "树的 dict 需要 'merge' / 'height'（R hclust 口径），"
            f"收到键 {sorted(str(key) for key in source)}"
        )
    return tree_from_linkage(np.asarray(source, dtype=np.float64))


def _resolve_cut(
    tree: Tree | None,
    k: int | None,
    h: float | None,
    axis: str,
) -> tuple[tuple[int, ...], ...] | None:
    """按 `k` / `h` 求叶簇号；未聚类时返回 None（`pheatmap` 忽略 cutree）。"""
    if k is not None and h is not None:
        raise HeatmapError(f"cutree_{axis} 与 cutree_{axis}_h 只能给一个（R cutree 同）")
    if tree is None:
        return None
    if k is None and h is None:
        return None
    labels = cutree(tree, k=k, h=h)
    return tuple(int(value) for value in labels)


def cutree(
    tree: Tree | Mapping[str, Any] | Sequence[Sequence[float]] | np.ndarray,
    *,
    k: int | None = None,
    h: float | None = None,
) -> np.ndarray:
    """把树齐根切成 `k` 簇（或按高度 `h` 切），返回每个**原始叶**的簇号。

    ``tree`` 可以是 :class:`Tree`、scipy 风格 linkage、或 R `hclust` 口径的
    ``{"merge", "height"}`` dict（:func:`ggcore.cluster.hclust` 的返回值）。

    语义逐位对齐 R 4.5.3 `stats::cutree` / `hclust-utils.c`：

    - `k = 1` 全 1；`k = n` 全单点，簇号 `1..n`；
    - 否则保留前 `n − k` 行合并（`hclust` 行序 = 高度升序），孩子的合并都
      被保留的叶合进同一个簇；
    - **编号**：从原始叶号 `0..n−1`（Python 0-based；R 侧是 `1..n`）扫描，
      第一次遇到的簇依次编号 1、2、3……所以簇号由簇内最小原始叶号决定，
      **不是**按树序排列；
    - `h`：先换算 `k = n − #{height ≤ h}`（R 4.5.3 `stats::cutree` 的
      `k <- n + 1L - which.max(outer(c(height, Inf), h, ">"))`：严格大于 `h`
      的第一个高度之前都是「保留的合并」，所以高度**恰好等于** `h` 的合并算进
      低的一侧），再按上面的 `k` 切；`h` 小于最小高度得 `k = n`，大于等于最大
      高度得 `k = 1`。换算要求高度单调不减（R 的 `is.unsorted()` 检查），
      centroid / median 这类会倒挂的方法请直接用 `k`。
      （R-devel 给 `h` 加 `1e-8` 再比较；本仓钉的是 R 4.5.3，夹具也来自
      4.5.3，所以**不加**这个 epsilon，边界行为以夹具为准。）

    返回 `(n,)` int64 数组，下标是原始叶号。
    """
    tree = _coerce_tree(tree)
    n = tree.n_leaves
    if (k is None) == (h is None):
        raise HeatmapError("k 与 h 必须且只能给一个（R cutree 同）")

    if h is not None:
        heights = np.asarray(tree.height[n:], dtype=np.float64)
        if np.any(np.diff(heights) < 0):
            raise HeatmapError(
                "cutree(h=...) 要求 height 单调不减（R 的 is.unsorted 检查）；"
                "centroid / median 这类高度倒挂的树请用 k 切"
            )
        # R 4.5.3 的 h→k 换算：`k = n + 1 - which.max(height > h)`，等价于
        # 「保留 height <= h 的合并」；高度恰好等于 h 的算进低的一侧。
        k_eff = n - int(np.count_nonzero(heights <= float(h)))
    else:
        k_eff = int(k)  # type: ignore[arg-type]

    if not 1 <= k_eff <= n:
        raise HeatmapError(f"k 必须在 1..{n} 之间，收到 {k_eff}")

    if k_eff == 1:
        return np.ones(n, dtype=np.int64)
    if k_eff == n:
        return np.arange(1, n + 1, dtype=np.int64)

    # 保留前 n−k 行合并：Hclust 的行序就是高度升序，所以这等价于「在高度处切」。
    keep = n - k_eff
    parent = list(range(tree.n_nodes))

    def find(node: int) -> int:
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    for row in range(keep):
        node = n + row
        left = int(tree.children[node, 0])
        right = int(tree.children[node, 1])
        parent[find(left)] = find(node)
        parent[find(right)] = find(node)

    roots = [find(leaf) for leaf in range(n)]
    numbers: dict[int, int] = {}
    labels = np.empty(n, dtype=np.int64)
    for leaf in range(n):
        root = roots[leaf]
        if root not in numbers:
            numbers[root] = len(numbers) + 1
        labels[leaf] = numbers[root]
    return labels


def find_gaps(clusters: Sequence[int], order: Sequence[int] | None = None) -> tuple[int, ...]:
    """叶序上簇号变化处的**缝隙位置**（1-based，第 i 与 i+1 格之间）。

    与 `pheatmap::find_gaps()` 同构：

    ```
    v = cutree(tree, k)[tree$order]
    which((v[-1] - v[-length(v)]) != 0)
    ```
    """
    labels = np.asarray(clusters)
    if labels.ndim != 1:
        raise HeatmapError(f"clusters 必须是一维的，实际 {labels.shape}")
    if order is not None:
        labels = labels[np.asarray(order, dtype=np.int64)]
    if labels.size < 2:
        return ()
    return tuple(int(index) + 1 for index in np.flatnonzero(np.diff(labels) != 0))


# ---------------------------------------------------------------------------
# 边界函数：与 pheatmap::find_coordinates() 同构
# ---------------------------------------------------------------------------


def _gaps_before(m: Any, gaps: Sequence[int]) -> np.ndarray:
    """``#{g < m}``：m 是 1-based 的（可为小数的）位置，缝隙 g 是整数边界。"""
    values = np.asarray(m, dtype=np.float64)
    if not gaps:
        return np.zeros(values.shape, dtype=np.float64)
    edges = np.asarray(gaps, dtype=np.float64)
    return np.sum(values[..., None] > edges, axis=-1)


def _cell_starts(n: int, cell: float, gaps: Sequence[int], gap_pt: float) -> np.ndarray:
    """第 1..n 格的起始偏移（0-based，从面板边算）。"""
    index = np.arange(1, n + 1, dtype=np.float64)
    return (index - 1.0) * cell + gap_pt * _gaps_before(index, gaps)


def _offset_at(m: Any, cell: float, gaps: Sequence[int], gap_pt: float) -> np.ndarray:
    """小区间位置 → 偏移；``m`` 是 0..n 的 1-based 位置（叶中心是 p−0.5）。"""
    values = np.asarray(m, dtype=np.float64)
    return values * cell + gap_pt * _gaps_before(values, gaps)


def _validate_gaps(gaps: Sequence[int] | None, n: int, axis: str) -> tuple[int, ...]:
    if gaps is None:
        return ()
    resolved: list[int] = []
    for value in gaps:
        gap = int(value)
        if gap != value:
            raise HeatmapError(f"gaps_{axis} 里的位置必须是整数：{value!r}")
        if not 1 <= gap <= n - 1:
            raise HeatmapError(f"gaps_{axis} 的位置必须在 1..{n - 1} 之间，收到 {gap}")
        if resolved and gap <= resolved[-1]:
            raise HeatmapError(f"gaps_{axis} 必须严格递增：{[*resolved, gap]}")
        resolved.append(gap)
    return tuple(resolved)


# ---------------------------------------------------------------------------
# 结果类型
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HeatmapLayout:
    """一次聚类热图布局的全部坐标表（单位 pt，坐标原点在矩阵本体左下角）。

    Attributes
    ----------
    tiles:
        热图本体：每行一个 tile，列 ``row`` / ``col``（原始行号 / 列号）、
        ``ord_row`` / ``ord_col``（显示位置）、``value``、``xmin`` / ``xmax`` /
        ``ymin`` / ``ymax``。
    row_tree / col_tree:
        行树 / 列树的段表（``geom_segment`` 可直接画），叶端贴着矩阵；
        没有聚类时为 ``None``。
    row_tracks / col_tracks:
        注释轨道：``{轨道名: LayoutResult}``，每格一行，列 ``track`` /
        ``kind``（discrete / continuous）/ ``index``（原始行号或列号）/
        ``ordinal``（显示位置）/ ``value``（颜色码：离散是 level 下标，连续是
        原值，缺失为 NaN）/ ``level``（离散标签，连续为空串）/ ``xmin`` …
    row_labels / col_labels:
        标签锚点：``index`` / ``ordinal`` / ``label`` / ``x`` / ``y`` /
        ``angle`` / ``hjust`` / ``vjust``。
    row_order / col_order:
        显示顺序（原始行号 / 列号）。
    row_clusters / col_clusters:
        每个原始行 / 列的簇号（1-based，R cutree 口径）；没切分时为 ``None``。
    gaps_row / gaps_col:
        缝隙位置（1-based，第 i 与 i+1 格之间）。
    body:
        矩阵本体的矩形 ``(xmin, ymin, xmax, ymax)``。
    bounds:
        全部坐标表的外接矩形（不含文本墨迹，只含锚点）。
    """

    tiles: LayoutResult
    row_tree: LayoutResult | None
    col_tree: LayoutResult | None
    row_tracks: Mapping[str, LayoutResult]
    col_tracks: Mapping[str, LayoutResult]
    row_labels: LayoutResult
    col_labels: LayoutResult
    row_order: tuple[int, ...]
    col_order: tuple[int, ...]
    row_clusters: tuple[int, ...] | None
    col_clusters: tuple[int, ...] | None
    gaps_row: tuple[int, ...]
    gaps_col: tuple[int, ...]
    body: tuple[float, float, float, float]
    bounds: tuple[float, float, float, float]
    cell_width: float
    cell_height: float


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------


def heatmap_layout(
    matrix: Any,
    *,
    row_tree: Tree | Mapping[str, Any] | Sequence[Sequence[float]] | np.ndarray | None = None,
    col_tree: Tree | Mapping[str, Any] | Sequence[Sequence[float]] | np.ndarray | None = None,
    cutree_rows: int | None = None,
    cutree_cols: int | None = None,
    cutree_rows_h: float | None = None,
    cutree_cols_h: float | None = None,
    gaps_row: Sequence[int] | None = None,
    gaps_col: Sequence[int] | None = None,
    row_annotation: Mapping[str, Sequence[Any]] | None = None,
    col_annotation: Mapping[str, Sequence[Any]] | None = None,
    row_labels: Sequence[str] | None = None,
    col_labels: Sequence[str] | None = None,
    body_width: float | None = None,
    body_height: float | None = None,
    cell_size: float | None = None,
    gap_pt: float = DEFAULT_GAP_PT,
    track_thickness: float = DEFAULT_TRACK_THICKNESS_PT,
    track_gap: float = DEFAULT_TRACK_GAP_PT,
    track_offset: float = DEFAULT_TRACK_OFFSET_PT,
    tree_gap: float = DEFAULT_TREE_GAP_PT,
    tree_row_width: float = DEFAULT_TREE_ROW_WIDTH_PT,
    tree_col_height: float = DEFAULT_TREE_COL_HEIGHT_PT,
    label_pad: float = DEFAULT_LABEL_PAD_PT,
) -> HeatmapLayout:
    """把「矩阵 + 已聚好的行/列树 + 切分 + 注释」摆成一张 pheatmap 风格的坐标表。

    Parameters
    ----------
    matrix:
        `(nrow, ncol)` 的数值矩阵；NA / NaN 原样保留在 `tiles.value` 的 na_mask 里。
    row_tree, col_tree:
        `Tree`、`(n−1)×3` linkage 或 R `hclust` 口径的 `{"merge", "height"}`
        dict；给 `None` 表示该方向不聚类（自然顺序，与 `pheatmap(cluster_rows = FALSE)` 一致）。
    cutree_rows, cutree_cols:
        切分簇数 `k`（`pheatmap` 的 `cutree_rows/cols`）。
    cutree_rows_h, cutree_cols_h:
        按高度切（R `cutree(h = ...)`，`pheatmap` 本身不暴露这个参数）。
    gaps_row, gaps_col:
        未聚类时的缝隙位置（`pheatmap` 的 `gaps_row/gaps_col`）；聚类时被
        `cutree_*` 的结果覆盖（`pheatmap` 会把它置 NULL）。
    row_annotation, col_annotation:
        `{轨道名: 与行/列一一对应的值}`；数值列按连续轨道、其余按离散轨道。
    body_width / body_height / cell_size:
        版面尺寸（pt）。给 `cell_size` 时按正方形格子反推本体宽度与高度；
        同时显式给了 `body_width` / `body_height` 的维度以显式值为准（用于非等比
        版面，格子就不再是正方形）。
    """
    values = np.asarray(matrix, dtype=np.float64)
    if values.ndim != 2:
        raise HeatmapError(f"matrix 必须是二维的，实际 {values.shape}")
    nrow, ncol = values.shape
    if nrow < 1 or ncol < 1:
        raise HeatmapError("matrix 至少要有一行一列")

    row_tree_obj = _coerce_tree(row_tree) if row_tree is not None else None
    col_tree_obj = _coerce_tree(col_tree) if col_tree is not None else None
    if row_tree_obj is not None and row_tree_obj.n_leaves != nrow:
        raise HeatmapError(f"行树有 {row_tree_obj.n_leaves} 个叶，矩阵有 {nrow} 行")
    if col_tree_obj is not None and col_tree_obj.n_leaves != ncol:
        raise HeatmapError(f"列树有 {col_tree_obj.n_leaves} 个叶，矩阵有 {ncol} 列")

    row_order = (
        tuple(int(value) for value in row_tree_obj.leaf_order())
        if row_tree_obj is not None
        else tuple(range(nrow))
    )
    col_order = (
        tuple(int(value) for value in col_tree_obj.leaf_order())
        if col_tree_obj is not None
        else tuple(range(ncol))
    )

    row_clusters = _resolve_cut(row_tree_obj, cutree_rows, cutree_rows_h, "rows")
    col_clusters = _resolve_cut(col_tree_obj, cutree_cols, cutree_cols_h, "cols")

    # 聚类时缝隙来自 cutree（并把显式 gaps 覆盖掉）；未聚类时才用 gaps_*。
    if row_tree_obj is not None:
        effective_gaps_row = find_gaps(row_clusters, row_order) if row_clusters else ()
    else:
        effective_gaps_row = _validate_gaps(gaps_row, nrow, "row")
    if col_tree_obj is not None:
        effective_gaps_col = find_gaps(col_clusters, col_order) if col_clusters else ()
    else:
        effective_gaps_col = _validate_gaps(gaps_col, ncol, "col")

    width, height = _resolve_body_size(
        nrow,
        ncol,
        len(effective_gaps_row),
        len(effective_gaps_col),
        body_width=body_width,
        body_height=body_height,
        cell_size=cell_size,
        gap_pt=gap_pt,
    )
    cell_w = (width - len(effective_gaps_col) * gap_pt) / ncol
    cell_h = (height - len(effective_gaps_row) * gap_pt) / nrow
    if cell_w <= 0 or cell_h <= 0:
        raise HeatmapError(f"缝隙占掉了整个面板：cell = ({cell_w:.3f}, {cell_h:.3f}) pt")

    x0, y0, x1, y1 = 0.0, 0.0, width, height

    # --- tiles ------------------------------------------------------------
    col_starts = _cell_starts(ncol, cell_w, effective_gaps_col, gap_pt)
    row_starts = _cell_starts(nrow, cell_h, effective_gaps_row, gap_pt)
    ord_row = np.repeat(np.arange(nrow, dtype=np.int64), ncol)
    ord_col = np.tile(np.arange(ncol, dtype=np.int64), nrow)
    original_row = np.asarray(row_order, dtype=np.int64)[ord_row]
    original_col = np.asarray(col_order, dtype=np.int64)[ord_col]
    tile_xmin = x0 + col_starts[ord_col]
    tile_xmax = tile_xmin + cell_w
    tile_ymax = y1 - row_starts[ord_row]
    tile_ymin = tile_ymax - cell_h
    tiles = LayoutResult(
        table=assemble_table(
            {
                "row": original_row,
                "col": original_col,
                "ord_row": ord_row,
                "ord_col": ord_col,
                "value": values[original_row, original_col],
                "xmin": tile_xmin,
                "xmax": tile_xmax,
                "ymin": tile_ymin,
                "ymax": tile_ymax,
            }
        ),
        bounds=(x0, y0, x1, y1),
        order=tuple(int(value) for value in (original_row * ncol + original_col)),
    )

    # --- 注释轨道 ---------------------------------------------------------
    row_track_total = _track_block_extent(
        len(row_annotation or {}), track_offset, track_thickness, track_gap
    )
    col_track_total = _track_block_extent(
        len(col_annotation or {}), track_offset, track_thickness, track_gap
    )

    row_tracks = _build_tracks(
        row_annotation,
        axis="row",
        n=nrow,
        order=row_order,
        starts=row_starts,
        cell=cell_h,
        offset=track_offset,
        thickness=track_thickness,
        gap=track_gap,
        x0=x0,
        y1=y1,
    )
    col_tracks = _build_tracks(
        col_annotation,
        axis="col",
        n=ncol,
        order=col_order,
        starts=col_starts,
        cell=cell_w,
        offset=track_offset,
        thickness=track_thickness,
        gap=track_gap,
        x0=x0,
        y1=y1,
    )

    # --- 树 ---------------------------------------------------------------
    col_tree_base_y = y1 + col_track_total + (tree_gap if col_annotation else 0.0)
    row_tree_right_x = x0 - row_track_total - (tree_gap if row_annotation else 0.0)
    row_tree_left_x = row_tree_right_x - tree_row_width

    col_tree_result = (
        _map_tree(
            col_tree_obj,
            axis="col",
            cell=cell_w,
            gaps=effective_gaps_col,
            gap_pt=gap_pt,
            origin=y0,
            axis_origin=x0,
            start=col_tree_base_y,
            extent=tree_col_height,
        )
        if col_tree_obj is not None
        else None
    )
    row_tree_result = (
        _map_tree(
            row_tree_obj,
            axis="row",
            cell=cell_h,
            gaps=effective_gaps_row,
            gap_pt=gap_pt,
            origin=y1,
            axis_origin=x0,
            start=row_tree_left_x,
            extent=tree_row_width,
        )
        if row_tree_obj is not None
        else None
    )

    # --- 标签 -------------------------------------------------------------
    row_label_text = _labels_of(row_labels, row_tree_obj, nrow, row_order)
    col_label_text = _labels_of(col_labels, col_tree_obj, ncol, col_order)
    row_labels_result = LayoutResult(
        table=assemble_table(
            {
                "index": np.asarray(row_order, dtype=np.int64),
                "ordinal": np.arange(nrow, dtype=np.int64),
                "label": np.asarray(row_label_text, dtype=str),
                "x": np.full(nrow, x1 + label_pad),
                "y": y1 - row_starts - 0.5 * cell_h,
                "angle": np.zeros(nrow),
                "hjust": np.zeros(nrow),
                "vjust": np.full(nrow, 0.5),
            }
        ),
        bounds=(x1 + label_pad, y0, x1 + label_pad, y1),
        order=row_order,
    )
    col_labels_result = LayoutResult(
        table=assemble_table(
            {
                "index": np.asarray(col_order, dtype=np.int64),
                "ordinal": np.arange(ncol, dtype=np.int64),
                "label": np.asarray(col_label_text, dtype=str),
                "x": x0 + col_starts + 0.5 * cell_w,
                "y": np.full(ncol, y0 - label_pad),
                "angle": np.full(ncol, 270.0),
                "hjust": np.zeros(ncol),
                "vjust": np.full(ncol, 0.5),
            }
        ),
        bounds=(x0, y0 - label_pad, x1, y0 - label_pad),
        order=col_order,
    )

    bounds = _union_bounds(
        [
            (x0, y0, x1, y1),
            *_track_bounds(row_tracks),
            *_track_bounds(col_tracks),
            *([col_tree_result.bounds] if col_tree_result else []),
            *([row_tree_result.bounds] if row_tree_result else []),
            row_labels_result.bounds,
            col_labels_result.bounds,
        ]
    )

    return HeatmapLayout(
        tiles=tiles,
        row_tree=row_tree_result,
        col_tree=col_tree_result,
        row_tracks=row_tracks,
        col_tracks=col_tracks,
        row_labels=row_labels_result,
        col_labels=col_labels_result,
        row_order=row_order,
        col_order=col_order,
        row_clusters=row_clusters,
        col_clusters=col_clusters,
        gaps_row=effective_gaps_row,
        gaps_col=effective_gaps_col,
        body=(x0, y0, x1, y1),
        bounds=bounds,
        cell_width=cell_w,
        cell_height=cell_h,
    )


# ---------------------------------------------------------------------------
# 内部装配
# ---------------------------------------------------------------------------


def _resolve_body_size(
    nrow: int,
    ncol: int,
    n_gaps_row: int,
    n_gaps_col: int,
    *,
    body_width: float | None,
    body_height: float | None,
    cell_size: float | None,
    gap_pt: float,
) -> tuple[float, float]:
    if cell_size is not None:
        if cell_size <= 0:
            raise HeatmapError(f"cell_size 必须为正，收到 {cell_size}")
        width = ncol * float(cell_size) + n_gaps_col * gap_pt
        height = nrow * float(cell_size) + n_gaps_row * gap_pt
        return (
            float(body_width) if body_width is not None else width,
            float(body_height) if body_height is not None else height,
        )
    if body_width is None or body_height is None:
        raise HeatmapError("body_width / body_height / cell_size 至少给一组")
    if body_width <= 0 or body_height <= 0:
        raise HeatmapError(f"body 尺寸必须为正，收到 ({body_width}, {body_height})")
    return float(body_width), float(body_height)


def _track_block_extent(count: int, offset: float, thickness: float, gap: float) -> float:
    """矩阵边 → 最外一条轨道外缘的距离。"""
    if count <= 0:
        return 0.0
    return offset + count * thickness + (count - 1) * gap


def _build_tracks(
    annotation: Mapping[str, Sequence[Any]] | None,
    *,
    axis: str,
    n: int,
    order: Sequence[int],
    starts: np.ndarray,
    cell: float,
    offset: float,
    thickness: float,
    gap: float,
    x0: float,
    y1: float,
) -> dict[str, LayoutResult]:
    """一条条轨道装配成 LayoutResult；每格的轴边界与对应 tile 完全相同。"""
    results: dict[str, LayoutResult] = {}
    if not annotation:
        return results
    original = np.asarray(order, dtype=np.int64)
    ordinal = np.arange(n, dtype=np.int64)
    for index, (name, values) in enumerate(annotation.items()):
        array = np.asarray(values)
        if array.ndim != 1 or array.shape[0] != n:
            raise HeatmapError(f"注释轨道 {name!r} 应有 {n} 个值，实际 {array.shape}")
        kind, codes, levels = _encode_track(array)
        near = offset + index * (thickness + gap)
        if axis == "row":
            # 行轨道在矩阵左侧：x 恒定，y 与 tile 行边界共用同一套 starts。
            xmin = np.full(n, x0 - near - thickness)
            xmax = np.full(n, x0 - near)
            ymax = y1 - starts
            ymin = ymax - cell
        else:
            # 列轨道在矩阵上方：y 恒定，x 与 tile 列边界共用同一套 starts。
            xmin = x0 + starts
            xmax = xmin + cell
            ymin = np.full(n, y1 + near)
            ymax = ymin + thickness
        table = {
            "track": np.asarray([str(name)] * n),
            "kind": np.asarray([kind] * n),
            "index": original,
            "ordinal": ordinal,
            "value": codes,
            "level": levels,
            "xmin": xmin,
            "xmax": xmax,
            "ymin": ymin,
            "ymax": ymax,
        }
        results[str(name)] = LayoutResult(
            table=assemble_table(table),
            bounds=(
                float(np.min(xmin)),
                float(np.min(ymin)),
                float(np.max(xmax)),
                float(np.max(ymax)),
            ),
            order=tuple(int(value) for value in original),
        )
    return results


def _encode_track(array: np.ndarray) -> tuple[str, np.ndarray, np.ndarray]:
    """轨道值 → (kind, 颜色码, 离散标签)。"""
    if array.dtype.kind in "iuf":
        codes = array.astype(np.float64, copy=False)
        return "continuous", codes, np.full(array.shape[0], "", dtype=str)
    missing = np.asarray([value is None for value in array])
    text = np.asarray(["" if value is None else str(value) for value in array], dtype=str)
    present = text[~missing]
    levels = sorted({str(value) for value in present})
    index = {level: position for position, level in enumerate(levels)}
    codes = np.full(array.shape[0], np.nan, dtype=np.float64)
    for row in range(array.shape[0]):
        if missing[row]:
            continue
        codes[row] = index[text[row]]
    return "discrete", codes, text


def _map_tree(
    tree: Tree,
    *,
    axis: str,
    cell: float,
    gaps: Sequence[int],
    gap_pt: float,
    origin: float,
    axis_origin: float,
    start: float,
    extent: float,
) -> LayoutResult:
    """把 rectangular 段表映射到热图版面（列树在上、行树在左）。"""
    result = tree_layout(tree, projection="rectangular")
    table = result.table
    x = table.column("x").values
    y = table.column("y").values
    xend = table.column("xend").values
    yend = table.column("yend").values
    height = table.column("height").values
    heightend = table.column("heightend").values

    height_max = float(np.max(tree.height))
    scale = 0.0 if height_max <= 0.0 else extent / (height_max * TREE_HEIGHT_HEADROOM)

    n = tree.n_leaves
    if axis == "col":
        # 叶位（x 小数）映射到含缝隙的列边界；高度向上生长。
        mapped_x = axis_origin + _offset_at(x * n, cell, gaps, gap_pt)
        mapped_xend = axis_origin + _offset_at(xend * n, cell, gaps, gap_pt)
        mapped_y = start + y * scale
        mapped_yend = start + yend * scale
    else:
        # 行树绕 90° 转：高度沿 −x 生长，叶位沿 y 自上而下。
        mapped_x = start + extent - y * scale
        mapped_xend = start + extent - yend * scale
        mapped_y = origin - _offset_at(x * n, cell, gaps, gap_pt)
        mapped_yend = origin - _offset_at(xend * n, cell, gaps, gap_pt)

    columns = {
        "node": table.column("node").values,
        "child": table.column("child").values,
        "kind": table.column("kind").values,
        "x": mapped_x,
        "y": mapped_y,
        "xend": mapped_xend,
        "yend": mapped_yend,
        "height": np.asarray(height, dtype=np.float64),
        "heightend": np.asarray(heightend, dtype=np.float64),
    }
    all_x = np.concatenate([mapped_x, mapped_xend])
    all_y = np.concatenate([mapped_y, mapped_yend])
    return LayoutResult(
        table=assemble_table(columns),
        bounds=(
            float(all_x.min()),
            float(all_y.min()),
            float(all_x.max()),
            float(all_y.max()),
        ),
        order=result.order,
    )


def _labels_of(
    provided: Sequence[str] | None,
    tree: Tree | None,
    n: int,
    order: Sequence[int],
) -> tuple[str, ...]:
    if provided is not None:
        resolved = tuple(str(value) for value in provided)
        if len(resolved) != n:
            raise HeatmapError(f"标签有 {len(resolved)} 个，应是 {n} 个")
        return resolved
    if tree is not None:
        return tuple(str(tree.labels[index]) for index in order)
    return tuple(str(index + 1) for index in order)


def _track_bounds(tracks: Mapping[str, LayoutResult]) -> list[tuple[float, float, float, float]]:
    return [result.bounds for result in tracks.values()]


def _union_bounds(
    bounds: Sequence[tuple[float, float, float, float]],
) -> tuple[float, float, float, float]:
    xmin = min(item[0] for item in bounds)
    ymin = min(item[1] for item in bounds)
    xmax = max(item[2] for item in bounds)
    ymax = max(item[3] for item in bounds)
    return (float(xmin), float(ymin), float(xmax), float(ymax))
