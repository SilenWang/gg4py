"""SIL-1432 · 单热图核心：色标、顺序、subset、树、切分与 gap。

三层证据：

1. **坐标**：全部坐标来自 `ggcore.layout.heatmap.heatmap_layout`；测试直接读
   `PreparedHeatmap`（`gg4py.heatmap._single.build_heatmap` 的内部产物）核对
   tile / 树 / 标签 / 切片边界的 pt 数字。
2. **R 夹具**：`tests/fixtures/heatmap_cutree.json`（R 4.5.3 base R）守
   cutree 的 `k` / `h`、簇号与 `pheatmap::find_gaps()` 的缝隙位置；
   `examples/sil1209/refs/heatmap-pheatmap.csv`（R pheatmap 1.0.13）守 36 行 /
   10 列叶序。两处都是既有 R 产物，不在本测试里重算聚类。
3. **像素**：4×4 离散矩阵 + 20 pt gap 渲染成 PNG，按数据坐标采样 tile 中心与
   gap 中心，断言颜色落在正确的像素上（gap 是白底，tile 是精确 RGB）。
"""

from __future__ import annotations

import csv
import importlib.util
import json
import math
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

import gg4py
from gg4py.heatmap import HeatmapError, color_ramp2, ggheatmap
from gg4py.heatmap._single import build_heatmap
from ggcore.components import Scale
from ggcore.layout.tree import tree_from_hclust, tree_from_linkage

REPO = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
CUTREE = json.loads((FIXTURES / "heatmap_cutree.json").read_text(encoding="utf-8"))
CASES = {case["name"]: case for case in CUTREE["cases"]}
PHEATMAP_CSV = REPO / "examples" / "sil1209" / "refs" / "heatmap-pheatmap.csv"

MATRIX = np.asarray(
    [
        [1.0, 2.0, 3.0, 4.0],
        [1.2, 2.1, 3.1, 4.2],
        [5.0, 5.4, 6.0, 6.5],
        [5.3, 5.2, 6.2, 6.1],
    ]
)
ROW_LINKAGE = np.asarray([[0.0, 1.0, 1.0], [2.0, 3.0, 1.2], [4.0, 5.0, 2.0]])
COL_LINKAGE = np.asarray([[0.0, 1.0, 1.0], [2.0, 3.0, 1.2], [4.0, 5.0, 2.0]])


def fixture_tree(case: dict):
    return tree_from_hclust(np.asarray(case["merge"]), np.asarray(case["height"]))


def case_matrix(case: dict) -> np.ndarray:
    return np.asarray(case["matrix"], dtype=np.float64)


def body_fill(prepared, row_slice: int = 0, column_slice: int = 0) -> tuple[np.ndarray, np.ndarray]:
    table = prepared.body_cell(row_slice, column_slice).table
    column = table.column("fill")
    return np.asarray(column.values), np.asarray(column.na_mask, dtype=bool)


def png_pixel(
    path: Path, data_x: float, data_y: float, *, width: float, height: float
) -> tuple[int, ...]:
    from PIL import Image

    image = Image.open(path).convert("RGBA")
    px = round(data_x / width * image.size[0] - 0.5)
    py = round((1.0 - data_y / height) * image.size[1] - 0.5)
    return image.getpixel((px, py))


# ---------------------------------------------------------------------------
# 色标
# ---------------------------------------------------------------------------


def test_color_ramp2_returns_a_standard_scale_with_data_anchors() -> None:
    scale = color_ramp2(["white", "red"], values=[0.0, 10.0], na_color="#DDDDDD")
    assert isinstance(scale, Scale)
    assert scale.name == "fill_gradientn"
    assert scale.aesthetic == "fill"
    assert scale.params["limits"] == (0.0, 10.0)
    assert scale.params["values"] == (0.0, 1.0)
    assert scale.params["na.value"] == "#DDDDDD"
    assert scale.params["oob"] == "squish"
    # 标准组件：能直接加到 ggplot 上。
    (gg4py.ggplot() + scale)


def test_color_ramp2_rejects_bad_inputs() -> None:
    with pytest.raises(HeatmapError):
        color_ramp2(["white"])
    with pytest.raises(HeatmapError):
        color_ramp2("white")
    with pytest.raises(HeatmapError):
        color_ramp2(["white", "red"], values=[0.0])
    with pytest.raises(HeatmapError):
        color_ramp2(["white", "red"], values=[1.0, 0.0])
    with pytest.raises(HeatmapError):
        color_ramp2(["white", "red"], values=[0.0, math.inf])
    with pytest.raises(HeatmapError):
        color_ramp2(["white", "red"], space="rgb")


# ---------------------------------------------------------------------------
# 连续 / 离散 / NA
# ---------------------------------------------------------------------------


def test_continuous_heatmap_structure_and_na_mask() -> None:
    matrix = np.asarray([[1.0, 2.0, 3.0], [4.0, 5.0, 6.0], [7.0, np.nan, 9.0]])
    prepared = build_heatmap(matrix, cluster_rows=False, cluster_columns=False)
    assert prepared.layout.body == (0.0, 0.0, 60.0, 60.0)
    assert prepared.layout.cell_width == pytest.approx(20.0)
    assert prepared.layout.cell_height == pytest.approx(20.0)
    assert prepared.row_slices == (type(prepared.row_slices[0])(0, 3, None),)
    assert prepared.column_slices == (type(prepared.column_slices[0])(0, 3, None),)
    assert prepared.scale.name == "fill_gradientn"
    assert prepared.scale.params["limits"] == (1.0, 9.0)
    assert prepared.scale.params["na.value"] == "#DDDDDD"
    values, mask = body_fill(prepared)
    assert mask.tolist() == [False, False, False, False, False, False, False, True, False]
    assert values[mask].tolist() == [0.0]  # ColumnTable 的 NA 占位
    assert prepared.body_cell(0, 0).geom == "tile"
    assert prepared.use_raster is False


def test_standard_fill_scale_and_discrete_colour_sequence_inputs() -> None:
    supplied = gg4py.scale_fill_gradientn(colours=("black", "white"))
    prepared = build_heatmap(
        MATRIX,
        cluster_rows=False,
        cluster_columns=False,
        color=supplied,
    )
    assert prepared.scale.name == "fill_gradientn"
    assert prepared.scale.params["limits"] == (1.0, 6.5)
    # 离散热图给颜色序列时按水平循环取色。
    discrete = build_heatmap(
        np.asarray([["a", "b", "c"], ["b", "c", "a"]], dtype=object),
        cluster_rows=False,
        cluster_columns=False,
        color=["#FF0000", "#00FF00"],
    )
    assert discrete.scale.params["values"] == ("#FF0000", "#00FF00", "#FF0000")


def test_discrete_heatmap_levels_colors_and_na() -> None:
    matrix = np.asarray([["a", "b", "a"], ["b", "a", None], ["a", "a", "b"]], dtype=object)
    prepared = build_heatmap(
        matrix,
        cluster_rows=False,
        cluster_columns=False,
        color={"a": "#FF0000", "b": "#00FF00"},
    )
    assert prepared.numeric is False
    assert prepared.levels == ("a", "b")
    assert prepared.scale.name == "fill_manual"
    assert prepared.scale.params["values"] == ("#FF0000", "#00FF00")
    values, mask = body_fill(prepared)
    assert values.tolist() == ["a", "b", "a", "b", "a", "", "a", "a", "b"]
    assert mask.tolist() == [False, False, False, False, False, True, False, False, False]


def test_continuous_na_renders_as_na_colour(tmp_path: Path) -> None:
    matrix = np.asarray([[1.0, 2.0], [3.0, np.nan]])
    prepared = build_heatmap(
        matrix,
        cluster_rows=False,
        cluster_columns=False,
        row_names=False,
        column_names=False,
        legend=False,
        width=40.0,
        height=40.0,
    )
    output = tmp_path / "na.png"
    gg4py.ggsave(prepared.plot, output, width=2.0, height=2.0)
    rgb = png_pixel(output, 30.0, 10.0, width=40.0, height=40.0)
    assert rgb == (221, 221, 221, 255)


# ---------------------------------------------------------------------------
# 输入形态 / subset / order
# ---------------------------------------------------------------------------


def test_input_forms_are_equivalent() -> None:
    matrix = np.asarray([[1.0, 2.0], [3.0, 4.0], [5.0, 6.0]])
    base = build_heatmap(matrix, cluster_rows=False, cluster_columns=False)
    reference = base.display_values.tolist()
    assert reference == matrix.tolist()

    as_dict = build_heatmap(
        {"x": matrix[:, 0], "y": matrix[:, 1]},
        cluster_rows=False,
        cluster_columns=False,
    )
    assert as_dict.display_values.tolist() == reference
    assert as_dict.source.column_labels == ("x", "y")

    pd = pytest.importorskip("pandas")
    frame = pd.DataFrame(matrix, index=["r1", "r2", "r3"], columns=["c1", "c2"])
    as_frame = build_heatmap(frame, cluster_rows=False, cluster_columns=False)
    assert as_frame.display_values.tolist() == reference
    assert as_frame.source.row_labels == ("r1", "r2", "r3")
    assert as_frame.source.column_labels == ("c1", "c2")

    pa = pytest.importorskip("pyarrow")
    table = pa.table({"c1": matrix[:, 0], "c2": matrix[:, 1]})
    as_arrow = build_heatmap(table, cluster_rows=False, cluster_columns=False)
    assert as_arrow.display_values.tolist() == reference
    assert as_arrow.source.column_labels == ("c1", "c2")


def test_column_table_input_from_from_dict() -> None:
    from ggio.frame import from_dict

    table = from_dict({"a": [1.0, 2.0, 3.0], "b": [4.0, 5.0, 6.0]})
    prepared = build_heatmap(table, cluster_rows=False, cluster_columns=False)
    assert prepared.numeric is True
    assert prepared.source.column_labels == ("a", "b")
    assert prepared.source.row_labels == ("1", "2", "3")
    assert prepared.display_values.tolist() == [[1.0, 4.0], [2.0, 5.0], [3.0, 6.0]]
    assert prepared.scale.params["limits"] == (1.0, 6.0)
    # 离散 / NA 的 ColumnTable 同样保留缺失与水平顺序。
    discrete_table = from_dict({"g": ["a", "b", None], "h": ["b", "a", "a"]})
    discrete = build_heatmap(discrete_table, cluster_rows=False, cluster_columns=False)
    assert discrete.numeric is False
    assert discrete.levels == ("a", "b")
    assert discrete.source.column_labels == ("g", "h")
    values, mask = body_fill(discrete)
    assert values.tolist() == ["a", "b", "b", "a", "", "a"]
    assert mask.tolist() == [False, False, False, False, True, False]


def test_column_table_bool_matches_dict_discrete() -> None:
    from ggio.frame import from_dict

    # bool-only 必须走离散：levels / scale.name 与 dict 输入一致。
    bool_table = from_dict({"b": [True, False, True]})
    from_table = build_heatmap(bool_table, cluster_rows=False, cluster_columns=False)
    from_dict_input = build_heatmap(
        {"b": [True, False, True]}, cluster_rows=False, cluster_columns=False
    )
    assert from_table.numeric is False
    assert from_table.levels == ("False", "True")
    assert from_table.scale.name == "fill_manual"
    assert (from_table.levels, from_table.scale.name) == (
        from_dict_input.levels,
        from_dict_input.scale.name,
    )
    values, mask = body_fill(from_table)
    assert values.tolist() == ["True", "False", "True"]
    assert not mask.any()

    # bool + 数值列混合时同样保持离散，且与 dict 输入同一套水平与色标。
    mixed_table = from_dict({"b": [True, False, True], "x": [1.0, 4.0, 2.5]})
    mixed_from_table = build_heatmap(mixed_table, cluster_rows=False, cluster_columns=False)
    mixed_from_dict = build_heatmap(
        {"b": [True, False, True], "x": [1.0, 4.0, 2.5]},
        cluster_rows=False,
        cluster_columns=False,
    )
    assert mixed_from_table.numeric is False
    assert mixed_from_table.scale.name == "fill_manual"
    assert (mixed_from_table.levels, mixed_from_table.scale.name) == (
        mixed_from_dict.levels,
        mixed_from_dict.scale.name,
    )
    assert mixed_from_table.levels == ("1", "2.5", "4", "False", "True")


def test_subset_and_explicit_order() -> None:
    matrix = np.asarray([[1.0, 2.0, 3.0], [4.0, 5.0, 6.0], [7.0, 8.0, 9.0]])
    prepared = build_heatmap(
        matrix,
        cluster_rows=False,
        cluster_columns=False,
        subset={"rows": ["3", "1"], "columns": [2, 0]},
        row_order=["1", "3"],
        column_order=["3", "1"],
    )
    assert prepared.source.row_labels == ("3", "1")
    assert prepared.source.column_labels == ("3", "1")
    # subset 后是 [[9, 7], [3, 1]]；显式顺序把两行反过来、列按 0,2 不变。
    assert prepared.row_order == (1, 0)
    assert prepared.column_order == (0, 1)
    assert prepared.display_values.tolist() == [[3.0, 1.0], [9.0, 7.0]]
    values, _ = body_fill(prepared)
    assert values.tolist() == [3.0, 1.0, 9.0, 7.0]


def test_subset_and_order_errors() -> None:
    with pytest.raises(HeatmapError):
        build_heatmap(MATRIX, cluster_rows=False, cluster_columns=False, subset=["1"])
    with pytest.raises(HeatmapError):
        build_heatmap(
            MATRIX,
            cluster_rows=False,
            cluster_columns=False,
            subset={"rows": ["missing"]},
        )
    with pytest.raises(HeatmapError):
        build_heatmap(MATRIX, cluster_rows=False, cluster_columns=False, row_order=[0, 1])
    with pytest.raises(HeatmapError):
        build_heatmap(MATRIX, cluster_rows=False, cluster_columns=False, row_order=[0, 0, 1, 2])
    with pytest.raises(HeatmapError):
        build_heatmap(MATRIX, cluster_rows=False, cluster_columns=False, subset={"bad": [1]})


# ---------------------------------------------------------------------------
# stage 边界 / 参数校验
# ---------------------------------------------------------------------------


def test_default_clustering_uses_r_stats_and_explicit_order_wins() -> None:
    # stage 7（SIL-1427）已接入默认聚类：cluster_rows=True 现算 hclust(dist(x))。
    clustered = build_heatmap(MATRIX, cluster_columns=False)
    assert clustered.row_tree is not None
    assert sorted(clustered.row_order) == [0, 1, 2, 3]
    # 显式顺序仍然优先（不画树）。
    prepared = build_heatmap(MATRIX, row_order=[3, 2, 1, 0], cluster_columns=False)
    assert prepared.row_order == (3, 2, 1, 0)
    assert prepared.row_tree is None
    # linkage / Tree 形态都能用。
    from_linkage = build_heatmap(MATRIX, cluster_rows=ROW_LINKAGE, cluster_columns=False)
    from_tree = build_heatmap(
        MATRIX,
        cluster_rows=tree_from_linkage(ROW_LINKAGE, labels=("a", "b", "c", "d")),
        cluster_columns=False,
    )
    assert from_linkage.row_order == from_tree.row_order


def test_tree_and_explicit_order_conflict_and_size_mismatch() -> None:
    tree = tree_from_linkage(COL_LINKAGE)
    with pytest.raises(HeatmapError, match="不能再给"):
        build_heatmap(MATRIX, cluster_rows=tree, row_order=[0, 1, 2, 3], cluster_columns=False)
    short_tree = tree_from_linkage(np.asarray([[0.0, 1.0, 1.0], [2.0, 3.0, 2.0]]))
    with pytest.raises(HeatmapError, match="叶"):
        build_heatmap(MATRIX, cluster_rows=short_tree, cluster_columns=False)


def test_stage_gated_parameters_point_at_their_issues() -> None:
    # stage 7（SIL-1427）已实现 row_km / column_km：k-means 切片（见 tests/test_cluster.py）。
    km = build_heatmap(MATRIX, row_km=2, cluster_rows=False, cluster_columns=False)
    assert [slice_.name for slice_ in km.row_slices] == ["Cluster 1", "Cluster 2"]
    # stage 3（SIL-1430）已实现 annotation：非轨道输入报 HeatmapError。
    with pytest.raises(HeatmapError, match="AnnotationTrack"):
        build_heatmap(MATRIX, annotation=object(), cluster_rows=False, cluster_columns=False)
    # stage 5（SIL-1426）已实现图例非 bool 形态：方位 / Guide / 选项 dict 见
    # tests/test_heatmap_legend.py。
    assert (
        build_heatmap(
            MATRIX, legend="right", cluster_rows=False, cluster_columns=False
        ).legend_position
        == "right"
    )
    with pytest.raises(HeatmapError, match="不认识的参数"):
        build_heatmap(MATRIX, cluster_rows=False, cluster_columns=False, typo=True)


def test_split_with_tree_plus_caller_groups_is_refused_in_stage2() -> None:
    tree = tree_from_linkage(ROW_LINKAGE)
    with pytest.raises(HeatmapError, match="分组"):
        build_heatmap(
            MATRIX, cluster_rows=tree, row_split=["a", "a", "b", "b"], cluster_columns=False
        )
    with pytest.raises(HeatmapError, match="需要调用方传入 linkage"):
        build_heatmap(MATRIX, row_split=2, cluster_rows=False, cluster_columns=False)


# ---------------------------------------------------------------------------
# 切分：R 夹具
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("case_name", ["small-4x3", "block-cols", "block-8x5"])
def test_cutree_k_gaps_and_clusters_match_r_fixture(case_name: str) -> None:
    case = CASES[case_name]
    tree = fixture_tree(case)
    matrix = case_matrix(case)
    for index, k in enumerate(case["k"]):
        prepared = build_heatmap(
            matrix,
            cluster_rows=tree,
            cluster_columns=False,
            row_split=int(k),
        )
        gaps = case["gaps_k"][index]
        expected_gaps = () if gaps == [] else (gaps,) if isinstance(gaps, int) else tuple(gaps)
        assert prepared.layout.gaps_row == expected_gaps
        assert len(prepared.row_slices) == int(k)
        assert prepared.row_slices[0].start == 0
        assert prepared.row_slices[-1].stop == case["n"]
        expected_clusters = case["cutree_k"][index]
        assert prepared.layout.row_clusters == tuple(int(value) for value in expected_clusters)


def test_cutree_h_gaps_match_r_fixture() -> None:
    case = CASES["small-4x3"]
    tree = fixture_tree(case)
    matrix = case_matrix(case)
    for index, h in enumerate(case["h"]):
        prepared = build_heatmap(
            matrix,
            cluster_rows=tree,
            cluster_columns=False,
            row_split=float(h),
        )
        expected_clusters = case["cutree_h"][index]
        assert prepared.layout.row_clusters == tuple(int(value) for value in expected_clusters)
        # 簇号变化处就是缝隙（pheatmap::find_gaps() 口径）。
        labels = [int(prepared.layout.row_clusters[int(row)]) for row in prepared.row_order]
        expected_gaps = tuple(
            position + 1
            for position in range(len(labels) - 1)
            if labels[position] != labels[position + 1]
        )
        assert prepared.layout.gaps_row == expected_gaps


def test_column_cutree_split_matches_r_fixture() -> None:
    case = CASES["block-cols"]
    tree = fixture_tree(case)
    matrix = case_matrix(case)[:, :5]
    for index, k in enumerate(case["k"]):
        prepared = build_heatmap(
            matrix,
            cluster_rows=False,
            cluster_columns=tree,
            column_split=int(k),
        )
        gaps = case["gaps_k"][index]
        expected_gaps = () if gaps == [] else (gaps,) if isinstance(gaps, int) else tuple(gaps)
        assert prepared.layout.gaps_col == expected_gaps
        assert len(prepared.column_slices) == int(k)


# ---------------------------------------------------------------------------
# 调用方分组 / 切片标题 / 边框
# ---------------------------------------------------------------------------


def test_group_split_slices_order_and_gaps() -> None:
    prepared = build_heatmap(
        MATRIX,
        cluster_rows=False,
        cluster_columns=False,
        row_split={"second": [2, 3], "first": [0, 1]},
        column_split=["x", "x", "y", "y"],
        row_split_titles=["B", "A"],
        column_split_titles=["L", "R"],
        border=True,
    )
    assert [slice_.name for slice_ in prepared.row_slices] == ["second", "first"]
    assert [slice_.name for slice_ in prepared.column_slices] == ["x", "y"]
    assert prepared.layout.gaps_row == (2,)
    assert prepared.layout.gaps_col == (2,)
    assert prepared.row_order == (2, 3, 0, 1)
    assert prepared.row_slices[0] == type(prepared.row_slices[0])(0, 2, "second")
    assert prepared.row_slices[1] == type(prepared.row_slices[1])(2, 4, "first")
    row_titles = [
        cell.table.column("label").values.tolist()
        for cell in prepared.cells
        if cell.kind == "row_slice_title"
    ]
    column_titles = [
        cell.table.column("label").values.tolist()
        for cell in prepared.cells
        if cell.kind == "column_slice_title"
    ]
    assert row_titles == [["B"], ["A"]]
    assert column_titles == [["L"], ["R"]]
    # 每个 body 子图都多了一条 4 段的边框（border=True）。
    for cell in prepared.cells:
        if cell.kind != "body":
            continue
        assert len(cell.plot.layers) == 2
        assert cell.plot.layers[1].geom.name == "segment"


def test_grid_uses_composition_not_facets() -> None:
    prepared = build_heatmap(
        MATRIX,
        cluster_rows=False,
        cluster_columns=False,
        row_split=[0, 0, 1, 1],
        column_split=[0, 0, 1, 1],
        row_split_titles=False,
        column_split_titles=False,
        row_names=False,
        column_names=False,
    )
    from ggcore.composition import Patchwork

    assert isinstance(prepared.plot, Patchwork)
    body_cells = [cell for cell in prepared.cells if cell.kind == "body"]
    assert len(body_cells) == 4
    # 列数 = 两个列切片；行数 = 两个行切片。
    assert prepared.grid_shape == (2, 2)
    for cell in body_cells:
        assert all(layer.geom.name != "facet" for layer in cell.plot.layers)


# ---------------------------------------------------------------------------
# 树几何：叶位 / 标签 / tile 边界
# ---------------------------------------------------------------------------


def _table_columns(cell) -> dict[str, np.ndarray]:
    assert cell.table is not None
    return {name: np.asarray(cell.table.column(name).values) for name in cell.table.names}


def test_rectangular_tree_geometry_aligns_with_tiles_and_labels() -> None:
    row_tree = tree_from_linkage(ROW_LINKAGE)
    column_tree = tree_from_linkage(COL_LINKAGE)
    prepared = build_heatmap(
        MATRIX,
        cluster_rows=row_tree,
        cluster_columns=column_tree,
        row_split=2,
        column_split=2,
    )
    assert prepared.row_order == tuple(int(value) for value in row_tree.leaf_order())
    assert prepared.column_order == tuple(int(value) for value in column_tree.leaf_order())

    # 行树每个叶段的 y 与 tile 行中心 / 行标签 y 一致。
    layout = prepared.layout
    tile_y = ordered_centres(layout, "row")
    tile_x = ordered_centres(layout, "column")
    row_tree_table = layout.row_tree.table
    nrows = row_tree.n_leaves
    leaf_y = []
    for index in range(row_tree_table.nrows):
        child = int(row_tree_table.column("child").values[index])
        if 0 <= child < nrows:
            leaf_y.append(float(row_tree_table.column("y").values[index]))
    assert sorted(leaf_y) == pytest.approx(sorted(tile_y.tolist()), abs=1e-9)

    col_tree_table = layout.col_tree.table
    ncols = column_tree.n_leaves
    leaf_x = []
    for index in range(col_tree_table.nrows):
        child = int(col_tree_table.column("child").values[index])
        if 0 <= child < ncols:
            leaf_x.append(float(col_tree_table.column("x").values[index]))
    assert sorted(leaf_x) == pytest.approx(sorted(tile_x.tolist()), abs=1e-9)

    # 同一行切片：body / 行树 / 行标签三格的 y 范围和权重完全相同。
    for index, _slice in enumerate(prepared.row_slices):
        body = prepared.body_cell(index, 0)
        row_tree_cell = next(
            c for c in prepared.cells if c.kind == "row_tree" and c.row_slice == index
        )
        row_names_cell = next(
            c for c in prepared.cells if c.kind == "row_names" and c.row_slice == index
        )
        assert body.ylim == row_tree_cell.ylim == row_names_cell.ylim
        assert body.height == row_tree_cell.height == row_names_cell.height
    for index, _slice in enumerate(prepared.column_slices):
        body = prepared.body_cell(0, index)
        col_tree_cell = next(
            c for c in prepared.cells if c.kind == "column_tree" and c.column_slice == index
        )
        col_names_cell = next(
            c for c in prepared.cells if c.kind == "column_names" and c.column_slice == index
        )
        assert body.xlim == col_tree_cell.xlim == col_names_cell.xlim
        assert body.width == col_tree_cell.width == col_names_cell.width


def ordered_centres(layout, axis: str) -> np.ndarray:
    table = layout.tiles.table
    ordinals = np.asarray(table.column("ord_row" if axis == "row" else "ord_col").values, dtype=int)
    low = np.asarray(table.column("ymin" if axis == "row" else "xmin").values)
    high = np.asarray(table.column("ymax" if axis == "row" else "xmax").values)
    n = int(ordinals.max()) + 1
    centres = np.zeros(n)
    for ordinal in range(n):
        centres[ordinal] = 0.5 * (
            low[ordinals == ordinal].mean() + high[ordinals == ordinal].mean()
        )
    return centres


def test_gap_geometry_is_exactly_gap_pt() -> None:
    prepared = build_heatmap(
        MATRIX,
        cluster_rows=False,
        cluster_columns=False,
        row_split=[0, 0, 1, 1],
        column_split=[0, 0, 1, 1],
        gap_pt=7.0,
    )
    # 相邻面板在 gap 之后无缝相接；gap 是面板里的真实留白（吃坐标空间）。
    assert prepared.body_cell(0, 0).ylim[0] == pytest.approx(prepared.body_cell(1, 0).ylim[1])
    assert prepared.body_cell(0, 0).xlim[1] == pytest.approx(prepared.body_cell(0, 1).xlim[0])
    tiles = prepared.layout.tiles.table
    ord_row = np.asarray(tiles.column("ord_row").values, dtype=int)
    ord_col = np.asarray(tiles.column("ord_col").values, dtype=int)
    ymin = np.asarray(tiles.column("ymin").values)
    ymax = np.asarray(tiles.column("ymax").values)
    xmin = np.asarray(tiles.column("xmin").values)
    xmax = np.asarray(tiles.column("xmax").values)
    row_gap = ymin[ord_row < 2].min() - ymax[ord_row >= 2].max()
    col_gap = xmin[ord_col >= 2].min() - xmax[ord_col < 2].max()
    assert row_gap == pytest.approx(7.0)
    assert col_gap == pytest.approx(7.0)
    # 上 / 左切片的面板把自己的 gap 包进去：面板宽度 = 2 格 + gap。
    assert prepared.body_cell(0, 0).width == pytest.approx(2 * 20.0 + 7.0)
    assert prepared.body_cell(0, 1).width == pytest.approx(2 * 20.0)
    assert prepared.body_cell(0, 0).height == pytest.approx(2 * 20.0 + 7.0)
    assert prepared.body_cell(1, 0).height == pytest.approx(2 * 20.0)


def test_diagonal_tree_leaves_touch_the_body_edge() -> None:
    row_tree = tree_from_linkage(ROW_LINKAGE)
    column_tree = tree_from_linkage(COL_LINKAGE)
    prepared = build_heatmap(
        MATRIX,
        cluster_rows=row_tree,
        cluster_columns=column_tree,
        row_tree_style="diagonal",
        column_tree_style="diagonal",
    )
    tile_y = ordered_centres(prepared.layout, "row")
    tile_x = ordered_centres(prepared.layout, "column")
    row_cell = next(cell for cell in prepared.cells if cell.kind == "row_tree")
    columns = _table_columns(row_cell)
    leaves = (columns["child"] >= 0) & (columns["child"] < row_tree.n_leaves)
    assert np.allclose(columns["x"][leaves], prepared.layout.body[0], atol=1e-9)
    assert sorted(columns["y"][leaves].tolist()) == pytest.approx(sorted(tile_y.tolist()), abs=1e-9)
    col_cell = next(cell for cell in prepared.cells if cell.kind == "column_tree")
    columns = _table_columns(col_cell)
    leaves = (columns["child"] >= 0) & (columns["child"] < column_tree.n_leaves)
    assert np.allclose(columns["y"][leaves], prepared.layout.body[3], atol=1e-9)
    assert sorted(columns["x"][leaves].tolist()) == pytest.approx(sorted(tile_x.tolist()), abs=1e-9)


def test_circular_tree_with_split_is_clipped_per_slice() -> None:
    row_tree = tree_from_linkage(ROW_LINKAGE)
    prepared = build_heatmap(
        MATRIX,
        cluster_rows=row_tree,
        cluster_columns=False,
        row_split=2,
        row_tree_style="circular",
    )
    tree_cells = [cell for cell in prepared.cells if cell.kind == "row_tree"]
    assert len(tree_cells) == 2
    for cell in tree_cells:
        assert cell.table is not None and cell.table.nrows > 0
    # 两个切片的段表合计少于整棵树（跨簇的根段被裁掉，不会在每个切片里重复整棵树）。
    full = build_heatmap(
        MATRIX, cluster_rows=row_tree, cluster_columns=False, row_tree_style="circular"
    )
    full_tree = next(cell for cell in full.cells if cell.kind == "row_tree")
    assert sum(cell.table.nrows for cell in tree_cells) < full_tree.table.nrows


def test_circular_tree_preserves_leaf_angular_order() -> None:
    row_tree = tree_from_linkage(ROW_LINKAGE)
    prepared = build_heatmap(
        MATRIX,
        cluster_rows=row_tree,
        cluster_columns=False,
        row_tree_style="circular",
    )
    cell = next(c for c in prepared.cells if c.kind == "row_tree")
    columns = _table_columns(cell)
    leaves = (columns["child"] >= 0) & (columns["child"] < row_tree.n_leaves)
    points = np.column_stack([columns["x"][leaves], columns["y"][leaves]])
    centre = np.asarray(
        [
            0.5 * (cell.xlim[0] + cell.xlim[1]),
            0.5 * (cell.ylim[0] + cell.ylim[1]),
        ]
    )
    angles = np.degrees(np.arctan2(points[:, 1] - centre[1], points[:, 0] - centre[0])) % 360.0
    ordered_leaves = [int(value) for value in row_tree.leaf_order()]
    leaf_ids = columns["child"][leaves].astype(int)
    by_angle = [int(leaf) for _, leaf in sorted(zip(angles, leaf_ids, strict=True))]
    # 圆周角顺序与 hclust 叶序一致（0° 在 3 点钟、逆时针）。
    assert by_angle == ordered_leaves


# ---------------------------------------------------------------------------
# 标签 / 标题 / 尺寸
# ---------------------------------------------------------------------------


def test_labels_sides_rotations_and_titles() -> None:
    prepared = build_heatmap(
        MATRIX,
        cluster_rows=False,
        cluster_columns=False,
        row_names_side="left",
        column_names_side="top",
        row_names_rot=90.0,
        column_names_rot=0.0,
        row_title="Rows",
        column_title="Columns",
        row_title_rot=90.0,
        column_title_rot=0.0,
    )
    row_names_cell = next(c for c in prepared.cells if c.kind == "row_names")
    column_names_cell = next(c for c in prepared.cells if c.kind == "column_names")
    assert row_names_cell.angle == 90.0
    assert column_names_cell.angle == 0.0
    # 标签列在格子左侧（side = left），列标签在上方（side = top）。
    assert row_names_cell.xlim[0] == 0.0
    assert column_names_cell.ylim == (0.0, column_names_cell.height)
    # 总体标题是外侧条带：图幅大于网格。
    assert prepared.plot_width > prepared.grid_width
    assert prepared.plot_height > prepared.grid_height


def test_labels_can_be_hidden_and_sizes_are_controlled() -> None:
    prepared = build_heatmap(
        MATRIX,
        cluster_rows=False,
        cluster_columns=False,
        row_names=False,
        column_names=False,
        width=80.0,
        height=60.0,
    )
    assert not any(cell.kind in ("row_names", "column_names") for cell in prepared.cells)
    assert prepared.grid_shape == (1, 1)
    assert prepared.layout.body == (0.0, 0.0, 80.0, 60.0)
    assert prepared.layout.cell_width == pytest.approx(20.0)
    assert prepared.layout.cell_height == pytest.approx(15.0)


def test_use_raster_paths_and_auto_threshold() -> None:
    small = build_heatmap(MATRIX, cluster_rows=False, cluster_columns=False)
    assert small.use_raster is False
    forced = build_heatmap(MATRIX, cluster_rows=False, cluster_columns=False, use_raster=True)
    assert forced.use_raster is True
    assert forced.body_cell(0, 0).geom == "raster"
    auto = build_heatmap(
        np.arange(50 * 50, dtype=float).reshape(50, 50),
        cluster_rows=False,
        cluster_columns=False,
    )
    assert auto.use_raster is True
    assert auto.body_cell(0, 0).geom == "raster"
    # 单行 / 单列切片回落 tile（geom_raster 的等距像素在单格上无法定尺寸）。
    single = build_heatmap(
        MATRIX,
        cluster_rows=False,
        cluster_columns=False,
        row_split=[0, 1, 2, 3],
        use_raster=True,
    )
    assert single.body_cell(0, 0).geom == "tile"


# ---------------------------------------------------------------------------
# 像素几何（视觉用例）
# ---------------------------------------------------------------------------


def test_pixel_geometry_of_tiles_and_gaps(tmp_path: Path) -> None:
    labels = [
        ["A", "B", "A", "B"],
        ["B", "A", "B", "A"],
        ["C", "D", "C", "D"],
        ["D", "C", "D", "C"],
    ]
    prepared = build_heatmap(
        np.asarray(labels, dtype=object),
        cluster_rows=False,
        cluster_columns=False,
        row_split=["r1", "r1", "r2", "r2"],
        column_split=["c1", "c1", "c2", "c2"],
        row_split_titles=False,
        column_split_titles=False,
        color={"A": "#FF0000", "B": "#00FF00", "C": "#0000FF", "D": "#FFFF00"},
        row_names=False,
        column_names=False,
        legend=False,
        border=False,
        width=100.0,
        height=100.0,
        gap_pt=20.0,
    )
    output = tmp_path / "grid.png"
    gg4py.ggsave(prepared.plot, output, width=4.0, height=4.0)
    width = height = 100.0

    def at(x: float, y: float) -> tuple[int, ...]:
        return png_pixel(output, x, y, width=width, height=height)

    # tile 中心：左上、右上、左下、右下，以及第二列切片。
    assert at(10.0, 90.0) == (255, 0, 0, 255)
    assert at(30.0, 90.0) == (0, 255, 0, 255)
    assert at(10.0, 30.0) == (0, 0, 255, 255)
    assert at(30.0, 30.0) == (255, 255, 0, 255)
    assert at(70.0, 90.0) == (255, 0, 0, 255)
    assert at(90.0, 10.0) == (0, 0, 255, 255)
    # 20 pt gap 的两条带子都是白底。
    for x, y in [(50.0, 90.0), (10.0, 50.0), (50.0, 50.0), (90.0, 50.0)]:
        assert at(x, y) == (255, 255, 255, 255)


# ---------------------------------------------------------------------------
# R pheatmap 夹具（36 行 / 10 列叶序）
# ---------------------------------------------------------------------------


def test_pheatmap_reference_order_matches_36_rows_and_10_columns() -> None:
    spec = importlib.util.spec_from_file_location(
        "sil1209_layout_heatmap", REPO / "examples" / "sil1209" / "layout_heatmap.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    matrix, _gene_class, _sample_group = module._matrix()
    row_labels = [f"G{index + 1:02d}" for index in range(matrix.shape[0])]
    column_labels = [f"S{index + 1:02d}" for index in range(matrix.shape[1])]
    row_tree = module._tree(matrix, row_labels)
    column_tree = module._tree(matrix.T, column_labels)
    prepared = build_heatmap(
        matrix,
        cluster_rows=row_tree,
        cluster_columns=column_tree,
        row_split=len(module.GENE_CLASSES),
        column_split=len(module.SAMPLE_GROUPS),
    )
    rows: list[int] = []
    columns: list[int] = []
    with PHEATMAP_CSV.open(newline="", encoding="utf-8") as handle:
        for record in csv.DictReader(handle):
            (rows if record["kind"] == "row" else columns).append(int(record["original"]) - 1)
    assert len(rows) == 36 and len(columns) == 10
    assert prepared.row_order == tuple(rows)
    assert prepared.column_order == tuple(columns)
    assert len(prepared.row_slices) == 4
    assert len(prepared.column_slices) == 2
    assert prepared.layout.gaps_row == (9, 18, 27)
    assert prepared.layout.gaps_col == (5,)


# ---------------------------------------------------------------------------
# 导入面：不拉 pandas / skia
# ---------------------------------------------------------------------------


def test_ggheatmap_returns_standard_patchwork() -> None:
    from ggcore.composition import Patchwork

    plot = ggheatmap(MATRIX, cluster_rows=False, cluster_columns=False)
    assert isinstance(plot, Patchwork)
    assert hasattr(plot, "gtable")


def test_heatmap_import_stays_numpy_only() -> None:
    code = (
        "import sys\n"
        "class Block:\n"
        "    def find_spec(self, fullname, path=None, target=None):\n"
        "        if fullname.split('.')[0] in {'pandas', 'pyarrow', 'skia', 'ggskia'}:\n"
        "            raise ImportError('blocked ' + fullname)\n"
        "        return None\n"
        "sys.meta_path.insert(0, Block())\n"
        "import numpy as np\n"
        "import gg4py\n"
        "from gg4py import heatmap\n"
        "plot = heatmap.ggheatmap({'a': [1.0, 2.0, 3.0], 'b': [4.0, 5.0, 6.0]}, "
        "cluster_rows=False, cluster_columns=False)\n"
        "assert type(plot).__name__ == 'Patchwork'\n"
        "assert 'pandas' not in sys.modules and 'skia' not in sys.modules\n"
        "print('ok')\n"
    )
    env = dict(os.environ, PYTHONPATH=str(REPO / "src"))
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, env=env, check=False
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"
