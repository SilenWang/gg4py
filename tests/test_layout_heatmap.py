"""聚类热图布局（SIL-1220 · B2-HEATMAP）的契约测试。

两层证据：

1. **切分**：`tests/fixtures/heatmap_cutree.json` 由
   `pixi run -e refs refs:heatmap` 用 **R 4.5.3 的 base R**
   （`stats::hclust` + `stats::cutree`）生成，逐位比对 `cutree(k)` /
   `cutree(h)` / `pheatmap::find_gaps()`。夹具覆盖单调、并列、ward.D2、
   转置（列方向）与 n=4 手可核的小树。
2. **几何**：按 `pheatmap::find_coordinates()` 的解析式独立重算一遍，
   断言 tile 矩形偏差 ≤ 0.1 pt、缝隙恰好吃掉 `gap_pt`、注释轨道边界与对应
   tile 列/行宽 **严格相等**（数值断言，不靠肉眼）。

T3 补证（R 数值腿，不构成 T2）：`r-pheatmap` 1.0.13
（`refs-ext-layout-pheatmap`）已解出，行序 36/36、列序 10/10 与示例逐位一致
（`pixi run examples:sil1209:t2-refs`）；缝隙不比——pheatmap
1.0.13 不回传 `cutree` 的 gaps，仍由本文件的 base R 夹具守。像素腿不适用
（grid 版面与示例手工版面不同源）；双渲染器见 `pixi run examples:parity`。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from ggcore.layout.heatmap import (
    DEFAULT_GAP_PT,
    DEFAULT_TRACK_GAP_PT,
    DEFAULT_TRACK_OFFSET_PT,
    DEFAULT_TRACK_THICKNESS_PT,
    HeatmapError,
    cutree,
    find_gaps,
    heatmap_layout,
)
from ggcore.layout.tree import tree_from_hclust, tree_from_linkage

FIXTURES = Path(__file__).resolve().parent / "fixtures"
PAYLOAD = json.loads((FIXTURES / "heatmap_cutree.json").read_text(encoding="utf-8"))
CASES = PAYLOAD["cases"]
CASE_IDS = [str(case["name"]) for case in CASES]

#: 6 × 4 的演示数据：行树两两成对再合并，列树同理。
ROW_LINKAGE = np.asarray(
    [
        [0.0, 1.0, 1.0],
        [2.0, 3.0, 1.2],
        [6.0, 7.0, 2.0],
        [8.0, 4.0, 2.5],
        [9.0, 5.0, 3.0],
    ]
)
COL_LINKAGE = np.asarray(
    [
        [0.0, 1.0, 0.8],
        [2.0, 3.0, 1.1],
        [4.0, 5.0, 2.0],
    ]
)

MATRIX = np.asarray(
    [
        [1.0, 2.0, 3.0, 4.0],
        [1.2, 2.2, 3.1, 4.3],
        [5.0, 5.5, 6.0, 6.4],
        [5.2, 5.4, 6.1, 6.6],
        [9.0, 9.2, 9.4, 9.6],
        [9.1, 9.3, 9.5, 9.7],
    ]
)

BODY_W = 300.0
BODY_H = 240.0


def _trees(nrow: int = 6, ncol: int = 4):
    row_linkage = ROW_LINKAGE if nrow == 6 else None
    col_linkage = COL_LINKAGE if ncol == 4 else None
    return tree_from_linkage(row_linkage), tree_from_linkage(col_linkage)


def _layout(**kwargs):
    row_tree, col_tree = _trees()
    params = {
        "row_tree": row_tree,
        "col_tree": col_tree,
        "cutree_rows": 3,
        "cutree_cols": 2,
        "row_annotation": {"group": ["a", "a", "b", "b", "c", "c"]},
        "col_annotation": {"batch": ["x", "x", "y", "y"]},
        "body_width": BODY_W,
        "body_height": BODY_H,
    }
    params.update(kwargs)
    return heatmap_layout(MATRIX, **params)


def _expected_starts(n: int, cell: float, gaps, gap_pt: float) -> list[float]:
    """pheatmap::find_coordinates() 的解析式：第 k 格左边界。"""
    return [(k - 1) * cell + gap_pt * sum(1 for gap in gaps if gap < k) for k in range(1, n + 1)]


def _tiles(layout):
    table = layout.tiles.table
    return {name: table.column(name).values for name in table.names}


# ---------------------------------------------------------------------------
# 切分：与 R 4.5.3 逐位一致
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_cutree_k_matches_r(case: dict) -> None:
    tree = tree_from_hclust(np.asarray(case["merge"]), np.asarray(case["height"]))
    assert tree.leaf_order().tolist() == [value - 1 for value in case["order"]]
    for index, k in enumerate(case["k"]):
        assert cutree(tree, k=k).tolist() == case["cutree_k"][index], f"k = {k}"


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_cutree_h_matches_r(case: dict) -> None:
    tree = tree_from_hclust(np.asarray(case["merge"]), np.asarray(case["height"]))
    for index, h in enumerate(case["h"]):
        assert cutree(tree, h=h).tolist() == case["cutree_h"][index], f"h = {h!r}"


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_find_gaps_matches_pheatmap(case: dict) -> None:
    tree = tree_from_hclust(np.asarray(case["merge"]), np.asarray(case["height"]))
    order = tree.leaf_order()
    for index, k in enumerate(case["k"]):
        labels = cutree(tree, k=k)
        reference = case["gaps_k"][index]
        if isinstance(reference, int):
            reference = [reference]
        assert list(find_gaps(labels, order)) == reference, f"k = {k}"


def test_cutree_tie_heights_are_inclusive() -> None:
    """高度恰好等于 h 的合并算进低的一侧（R 4.5.3 的严格大于比较）。"""
    tree = tree_from_hclust(
        np.asarray([[-1.0, -2.0], [-3.0, -4.0], [1.0, 2.0]]),
        np.asarray([1.0, 1.5, 2.0]),
    )
    exact = float(tree.height[tree.n_leaves + 1])
    assert cutree(tree, h=exact).tolist() == [1, 1, 2, 2]
    assert cutree(tree, h=exact - 1e-9).tolist() == [1, 1, 2, 3]


def test_cutree_requires_exactly_one_of_k_and_h() -> None:
    tree, _ = _trees()
    with pytest.raises(HeatmapError):
        cutree(tree)
    with pytest.raises(HeatmapError):
        cutree(tree, k=2, h=1.5)


def test_cutree_k_out_of_range() -> None:
    tree, _ = _trees()
    with pytest.raises(HeatmapError):
        cutree(tree, k=0)
    with pytest.raises(HeatmapError):
        cutree(tree, k=7)


def test_cutree_h_rejects_nonmonotone_heights() -> None:
    tree = tree_from_linkage(np.asarray([[0.0, 1.0, 3.0], [2.0, 3.0, 1.0], [4.0, 5.0, 2.0]]))
    with pytest.raises(HeatmapError):
        cutree(tree, h=2.0)


def test_cutree_labels_are_scanned_in_original_leaf_order() -> None:
    """簇号按原始叶号扫描编号，不是按树序——R `hclust-utils.c` 的口径。"""
    tree = tree_from_hclust(
        np.asarray([[-1.0, -2.0], [-3.0, -4.0], [1.0, 2.0]]),
        np.asarray([1.0, 1.1, 2.0]),
    )
    # 树序是 [0, 1, 2, 3] 的某种排列，但 k=2 的簇号一定按最小原始叶号编号。
    assert cutree(tree, k=2).tolist() == [1, 1, 2, 2]


# ---------------------------------------------------------------------------
# 顺序：唯一来源是 TREE 的 hclust 叶序
# ---------------------------------------------------------------------------


def test_row_and_col_order_come_from_tree() -> None:
    layout = _layout()
    row_tree, col_tree = _trees()
    assert layout.row_order == tuple(int(v) for v in row_tree.leaf_order())
    assert layout.col_order == tuple(int(v) for v in col_tree.leaf_order())
    tiles = _tiles(layout)
    assert tiles["row"].tolist() == [value for value in layout.row_order for _ in range(4)]
    assert tiles["col"].tolist() == list(layout.col_order) * 6


def test_unclustered_uses_natural_order_and_ignores_cutree() -> None:
    layout = heatmap_layout(MATRIX, cutree_rows=2, body_width=BODY_W, body_height=BODY_H)
    assert layout.row_order == tuple(range(6))
    assert layout.col_order == tuple(range(4))
    assert layout.row_clusters is None
    assert layout.gaps_row == ()


def test_clustered_layout_ignores_explicit_gaps_like_pheatmap() -> None:
    """pheatmap 的聚类分支会把 `gaps_row` 置 NULL，显式缝隙不生效。"""
    layout = _layout(gaps_row=(2,), gaps_col=(1,))
    assert layout.gaps_row == (1, 2)  # 全部来自 cutree_rows = 3
    assert layout.gaps_col == (2,)


def test_unclustered_layout_uses_explicit_gaps() -> None:
    layout = heatmap_layout(
        MATRIX, gaps_row=(2, 4), gaps_col=(1, 3), body_width=BODY_W, body_height=BODY_H
    )
    assert layout.gaps_row == (2, 4)
    assert layout.gaps_col == (1, 3)


# ---------------------------------------------------------------------------
# 几何：tile 矩形 ≤ 0.1 pt（与解析式逐位对齐）
# ---------------------------------------------------------------------------


def test_tile_rects_match_pheatmap_coordinates_within_0_1_pt() -> None:
    layout = _layout()
    tiles = _tiles(layout)
    x_starts = _expected_starts(4, layout.cell_width, layout.gaps_col, DEFAULT_GAP_PT)
    row_starts = _expected_starts(6, layout.cell_height, layout.gaps_row, DEFAULT_GAP_PT)
    errors = []
    for index in range(layout.tiles.table.nrows):
        ordinal_row = int(tiles["ord_row"][index])
        ordinal_col = int(tiles["ord_col"][index])
        expected_xmin = x_starts[ordinal_col]
        expected_ymax = BODY_H - row_starts[ordinal_row]
        errors.extend(
            [
                abs(float(tiles["xmin"][index]) - expected_xmin),
                abs(float(tiles["xmax"][index]) - (expected_xmin + layout.cell_width)),
                abs(float(tiles["ymax"][index]) - expected_ymax),
                abs(float(tiles["ymin"][index]) - (expected_ymax - layout.cell_height)),
            ]
        )
    assert max(errors) <= 0.1, f"tile 矩形最大偏差 {max(errors):.6f} pt"
    assert max(errors) <= 1e-9, f"解析式重算应逐位相等，实际 {max(errors):.3e}"


def test_every_tile_is_exactly_one_cell() -> None:
    layout = _layout()
    tiles = _tiles(layout)
    widths = np.asarray(tiles["xmax"]) - np.asarray(tiles["xmin"])
    heights = np.asarray(tiles["ymax"]) - np.asarray(tiles["ymin"])
    assert np.allclose(widths, layout.cell_width, atol=1e-9)
    assert np.allclose(heights, layout.cell_height, atol=1e-9)
    assert layout.tiles.table.nrows == 24


def test_gap_consumes_exactly_gap_points_of_body() -> None:
    layout = _layout(cutree_rows=2, cutree_cols=2)
    assert layout.gaps_row == (1,) and layout.gaps_col == (2,)
    assert layout.cell_width * 4 + DEFAULT_GAP_PT == pytest.approx(BODY_W, abs=1e-9)
    assert layout.cell_height * 6 + DEFAULT_GAP_PT == pytest.approx(BODY_H, abs=1e-9)
    tiles = _tiles(layout)
    by_ordinal = {
        (int(row), int(col)): index
        for index, (row, col) in enumerate(zip(tiles["ord_row"], tiles["ord_col"], strict=False))
    }
    # 行序第 1、2 格之间：空白带恰好 DEFAULT_GAP_PT（≤ 0.1 pt 的验收口径）。
    upper = int(by_ordinal[(0, 0)])
    lower = int(by_ordinal[(1, 0)])
    gap = float(tiles["ymin"][upper]) - float(tiles["ymax"][lower])
    assert gap == pytest.approx(DEFAULT_GAP_PT, abs=1e-9)
    assert abs(gap - DEFAULT_GAP_PT) <= 0.1


# ---------------------------------------------------------------------------
# 注释轨道：边界严格等于对应 tile 的列/行宽
# ---------------------------------------------------------------------------


def test_row_track_cells_align_with_row_tiles_within_0_1_pt() -> None:
    layout = _layout()
    tiles = _tiles(layout)
    track = layout.row_tracks["group"].table
    ymin = track.column("ymin").values
    ymax = track.column("ymax").values
    xmin = track.column("xmin").values
    xmax = track.column("xmax").values
    errors = []
    for ordinal in range(6):
        tile_index = int(np.flatnonzero(np.asarray(tiles["ord_row"]) == ordinal)[0])
        errors.extend(
            [
                abs(float(ymin[ordinal]) - float(tiles["ymin"][tile_index])),
                abs(float(ymax[ordinal]) - float(tiles["ymax"][tile_index])),
            ]
        )
    assert max(errors) <= 0.1, f"行轨道与 tile 行边界最大偏差 {max(errors):.6f} pt"
    assert max(errors) <= 1e-9
    # 轨道贴边：近边距矩阵 = track_offset，厚度 = track_thickness。
    assert float(np.max(xmax)) == pytest.approx(0.0 - DEFAULT_TRACK_OFFSET_PT, abs=1e-9)
    assert float(np.max(xmax) - np.min(xmin)) == pytest.approx(DEFAULT_TRACK_THICKNESS_PT, abs=1e-9)


def test_col_track_cells_align_with_col_tiles_within_0_1_pt() -> None:
    layout = _layout()
    tiles = _tiles(layout)
    track = layout.col_tracks["batch"].table
    xmin = track.column("xmin").values
    xmax = track.column("xmax").values
    ymin = track.column("ymin").values
    ymax = track.column("ymax").values
    errors = []
    for ordinal in range(4):
        tile_index = int(np.flatnonzero(np.asarray(tiles["ord_col"]) == ordinal)[0])
        errors.extend(
            [
                abs(float(xmin[ordinal]) - float(tiles["xmin"][tile_index])),
                abs(float(xmax[ordinal]) - float(tiles["xmax"][tile_index])),
            ]
        )
    assert max(errors) <= 0.1, f"列轨道与 tile 列边界最大偏差 {max(errors):.6f} pt"
    assert max(errors) <= 1e-9
    assert float(np.min(ymin)) == pytest.approx(BODY_H + DEFAULT_TRACK_OFFSET_PT, abs=1e-9)
    assert float(np.max(ymax) - np.min(ymin)) == pytest.approx(DEFAULT_TRACK_THICKNESS_PT, abs=1e-9)


def test_second_track_is_spaced_by_track_gap() -> None:
    layout = _layout(col_annotation={"batch": ["x", "x", "y", "y"], "type": ["u", "v", "u", "v"]})
    first = layout.col_tracks["batch"].table
    second = layout.col_tracks["type"].table
    assert float(np.min(second.column("ymin").values)) == pytest.approx(
        float(np.max(first.column("ymax").values)) + DEFAULT_TRACK_GAP_PT, abs=1e-9
    )


def test_track_discrete_and_continuous_encoding() -> None:
    layout = _layout(
        col_annotation={
            "batch": ["x", "x", "y", "y"],
            "score": [1.0, 2.0, 3.0, 4.0],
            "mixed": ["b", "a", None, "a"],
        }
    )
    discrete = layout.col_tracks["batch"].table
    assert discrete.column("kind").values[0] == "discrete"
    assert discrete.column("level").values.tolist() == ["x", "x", "y", "y"]
    assert discrete.column("value").values.tolist() == [0.0, 0.0, 1.0, 1.0]
    continuous = layout.col_tracks["score"].table
    assert continuous.column("kind").values[0] == "continuous"
    assert continuous.column("value").values.tolist() == [1.0, 2.0, 3.0, 4.0]
    mixed = layout.col_tracks["mixed"].table
    values = mixed.column("value").values
    mask = mixed.column("value").na_mask
    assert mask is not None and bool(mask[2])  # 缺失值进 na_mask（ColumnTable 约定）
    assert values[2] == 0.0
    assert mixed.column("level").values.tolist() == ["b", "a", "", "a"]
    assert mixed.column("value").values[:2].tolist() == [1.0, 0.0]


# ---------------------------------------------------------------------------
# 树：叶端必须落在 tile 中心
# ---------------------------------------------------------------------------


def test_col_tree_leaves_align_with_tile_centers() -> None:
    layout = _layout()
    tiles = _tiles(layout)
    table = layout.col_tree.table
    child = table.column("child").values
    x = table.column("x").values
    errors = []
    for index, leaf in enumerate(child):
        if leaf < 0 or leaf >= 4:
            continue
        ordinal = layout.col_order.index(int(leaf))
        tile_index = int(np.flatnonzero(np.asarray(tiles["ord_col"]) == ordinal)[0])
        center = 0.5 * (float(tiles["xmin"][tile_index]) + float(tiles["xmax"][tile_index]))
        errors.append(abs(float(x[index]) - center))
    assert errors, "列树没有叶端段，夹具失效"
    assert max(errors) <= 0.1, f"列树叶端与 tile 中心最大偏差 {max(errors):.6f} pt"


def test_row_tree_leaves_align_with_tile_centers() -> None:
    layout = _layout()
    tiles = _tiles(layout)
    table = layout.row_tree.table
    child = table.column("child").values
    y = table.column("y").values
    errors = []
    for index, leaf in enumerate(child):
        if leaf < 0 or leaf >= 6:
            continue
        ordinal = layout.row_order.index(int(leaf))
        tile_index = int(np.flatnonzero(np.asarray(tiles["ord_row"]) == ordinal)[0])
        center = 0.5 * (float(tiles["ymin"][tile_index]) + float(tiles["ymax"][tile_index]))
        errors.append(abs(float(y[index]) - center))
    assert errors, "行树没有叶端段，夹具失效"
    assert max(errors) <= 0.1, f"行树叶端与 tile 中心最大偏差 {max(errors):.6f} pt"


def test_trees_sit_outside_the_annotation_block() -> None:
    layout = _layout()
    assert layout.row_tree.bounds[2] < 0.0
    assert layout.row_tree.bounds[2] <= float(
        np.min(layout.row_tracks["group"].table.column("xmin").values)
    )
    assert layout.col_tree.bounds[1] >= float(
        np.max(layout.col_tracks["batch"].table.column("ymax").values)
    )


# ---------------------------------------------------------------------------
# 其它契约
# ---------------------------------------------------------------------------


def test_matrix_na_is_preserved_in_value_column() -> None:
    matrix = MATRIX.copy()
    matrix[2, 1] = np.nan
    layout = heatmap_layout(
        matrix,
        row_tree=_trees()[0],
        col_tree=_trees()[1],
        body_width=BODY_W,
        body_height=BODY_H,
    )
    table = layout.tiles.table
    mask = table.column("value").na_mask
    assert mask is not None and bool(mask.any())
    rows = table.column("row").values[mask]
    cols = table.column("col").values[mask]
    assert (rows.tolist(), cols.tolist()) == ([2], [1])


def test_bounds_cover_every_table() -> None:
    layout = _layout()
    xmin, ymin, xmax, ymax = layout.bounds
    tables = [
        layout.tiles,
        layout.row_tree,
        layout.col_tree,
        layout.row_labels,
        layout.col_labels,
        *layout.row_tracks.values(),
        *layout.col_tracks.values(),
    ]
    for result in tables:
        assert result is not None
        txmin, tymin, txmax, tymax = result.bounds
        assert xmin <= txmin + 1e-9 and ymin <= tymin + 1e-9
        assert xmax + 1e-9 >= txmax and ymax + 1e-9 >= tymax


def test_cell_size_makes_square_tiles() -> None:
    layout = heatmap_layout(
        MATRIX,
        row_tree=_trees()[0],
        col_tree=_trees()[1],
        cutree_rows=3,
        body_width=None,
        body_height=None,
        cell_size=20.0,
    )
    assert layout.cell_width == pytest.approx(20.0, abs=1e-9)
    assert layout.cell_height == pytest.approx(20.0, abs=1e-9)
    assert layout.body[2] == pytest.approx(
        4 * 20.0 + len(layout.gaps_col) * DEFAULT_GAP_PT, abs=1e-9
    )
    assert layout.body[3] == pytest.approx(
        6 * 20.0 + len(layout.gaps_row) * DEFAULT_GAP_PT, abs=1e-9
    )


def test_labels_follow_display_order() -> None:
    row_tree = tree_from_linkage(ROW_LINKAGE, labels=("r0", "r1", "r2", "r3", "r4", "r5"))
    layout = heatmap_layout(MATRIX, row_tree=row_tree, body_width=BODY_W, body_height=BODY_H)
    labels = layout.row_labels.table.column("label").values.tolist()
    assert labels == [f"r{index}" for index in layout.row_order]
    assert layout.row_order != tuple(range(6)), "夹具的叶序应与自然序不同，否则没验证"


def test_layout_is_deterministic() -> None:
    first = _layout()
    second = _layout()
    for result in (first.tiles, second.tiles):
        payload = b"".join(
            np.ascontiguousarray(result.table.column(name).values).tobytes()
            for name in result.table.names
        )
        digest = hashlib.sha256(payload).hexdigest()
        if result is first.tiles:
            reference = digest
        else:
            assert digest == reference


def test_invalid_inputs_raise() -> None:
    row_tree, col_tree = _trees()
    with pytest.raises(HeatmapError):
        heatmap_layout(MATRIX, body_width=BODY_W, body_height=BODY_H, row_tree=col_tree)
    with pytest.raises(HeatmapError):
        heatmap_layout(MATRIX, body_width=BODY_W, body_height=BODY_H, gaps_row=(6,))
    with pytest.raises(HeatmapError):
        heatmap_layout(MATRIX, body_width=BODY_W, body_height=BODY_H, gaps_row=(3, 2))
    with pytest.raises(HeatmapError):
        heatmap_layout(
            MATRIX,
            body_width=BODY_W,
            body_height=BODY_H,
            row_annotation={"bad": ["a", "b"]},
        )
    with pytest.raises(HeatmapError):
        heatmap_layout(MATRIX, row_tree=row_tree, cutree_rows=2, cutree_rows_h=1.0)
    with pytest.raises(HeatmapError):
        heatmap_layout(np.asarray([1.0, 2.0]), body_width=10.0, body_height=10.0)
    with pytest.raises(HeatmapError):
        heatmap_layout(MATRIX)
