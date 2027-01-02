"""SIL-1425 · 多热图拼接与行对齐（stage 4）：横 / 纵拼接、只拼注释、尺寸权重。

三层证据：

1. **契约**：`ggheatmap_list()` 的稳定参数表（`direction` / `align_rows` /
   `widths` / `heights` / `guides` / `row_order` / `column_order`）、错误输入与
   `docs/notes/heatmap.md` §5.6 逐条对应；
2. **几何**：横向拼接共享一张行框架（统一 `row_order`、本体 y limits 逐位相等），
   纵向拼接共享列框架；本体槽位权重与最终 `Patchwork` 的
   `plot_layout(widths, heights)` 逐项相等；标签槽位宽度 / 高度用
   `ggcore.axis.text_width_cm()` + `ggcore.metrics.fallback.default_metrics()`
   实测（测试里独立复算同一个数）；R 产物 `tests/fixtures/heatmap_cutree.json`
   （R 4.5.3 `hclust` + `cutree`）与 `examples/sil1209/refs/heatmap-pheatmap.csv`
   （R pheatmap 1.0.13 的 36 行 / 10 列叶序）锚定顺序、切片与行对齐；
3. **像素**：行 / 列编码色的离散矩阵渲染成 PNG，按拼版权重把网格坐标换算成像素，
   采样各热图本体中心，断言同一显示行 / 列在不同热图里命中同一精确 RGB。
"""

from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest

import gg4py
from gg4py.heatmap import (
    HeatmapError,
    ggheatmap,
    ggheatmap_list,
    heatmap_annotation,
)
from gg4py.heatmap._list import MergedSlot, PreparedHeatmapList, build_heatmap_list
from gg4py.heatmap._single import PreparedHeatmap
from ggcore.axis import text_width_cm
from ggcore.composition import Patchwork
from ggcore.metrics.fallback import default_metrics

REPO = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
CUTREE = json.loads((FIXTURES / "heatmap_cutree.json").read_text(encoding="utf-8"))
CASES = {case["name"]: case for case in CUTREE["cases"]}
PHEATMAP_CSV = REPO / "examples" / "sil1209" / "refs" / "heatmap-pheatmap.csv"
PT_PER_CM = 72.0 / 2.54
LABEL_PAD_PT = 3.0

COLORS = {"a": "#FF0000", "b": "#00FF00", "c": "#0000FF", "d": "#FFFF00"}
RGB = {
    "a": (255, 0, 0, 255),
    "b": (0, 255, 0, 255),
    "c": (0, 0, 255, 255),
    "d": (255, 255, 0, 255),
}


# ---------------------------------------------------------------------------
# 辅助
# ---------------------------------------------------------------------------


def _pheatmap_order() -> tuple[list[int], list[int]]:
    rows: list[int] = []
    columns: list[int] = []
    with PHEATMAP_CSV.open(newline="", encoding="utf-8") as handle:
        for record in csv.DictReader(handle):
            (rows if record["kind"] == "row" else columns).append(int(record["original"]) - 1)
    return rows, columns


def measured_label_pt(text: str, size_pt: float = 10.0) -> float:
    """独立复算：ggshape 文本度量兜底表量出的一段文字宽（pt）。"""
    return float(text_width_cm(text, size_pt, default_metrics())) * PT_PER_CM


def row_label_extent(prepared: PreparedHeatmap) -> float:
    widest = max(
        measured_label_pt(label, prepared.label_size) for label in prepared.source.row_labels
    )
    return max(LABEL_PAD_PT * 2 + widest, prepared.label_size * 1.4)


def column_label_extent(prepared: PreparedHeatmap) -> float:
    widest = max(
        measured_label_pt(label, prepared.label_size) for label in prepared.source.column_labels
    )
    return max(LABEL_PAD_PT * 2 + widest, prepared.label_size * 1.4)


def displayed_colours(prepared: PreparedHeatmap, column: int = 0) -> tuple[str, ...]:
    """显示序每一行的 level 名（离散矩阵按 level 解码）。"""
    assert prepared.levels is not None
    values = prepared.display_values[:, column]
    return tuple(prepared.levels[int(value)] for value in values)


def render(plot: Any, path: Path, *, width_in: float, height_in: float) -> Any:
    from PIL import Image

    gg4py.ggsave(plot, path, width=width_in, height=height_in)
    return Image.open(path).convert("RGBA")


def fraction_center(weights: tuple[float, ...], index: int, inner: float = 0.5) -> float:
    total = float(sum(weights))
    before = float(sum(weights[:index]))
    return (before + weights[index] * inner) / total


def pixel_at_fraction(image: Any, x_fraction: float, y_fraction_from_top: float) -> tuple[int, ...]:
    px = min(image.size[0] - 1, max(0, round(x_fraction * image.size[0])))
    py = min(image.size[1] - 1, max(0, round(y_fraction_from_top * image.size[1])))
    return image.getpixel((px, py))


def body_column_index(merged: PreparedHeatmapList, heatmap: int) -> int:
    for index, slot in enumerate(merged.columns):
        if slot.key[0] == "body" and slot.source == heatmap:
            return index
    raise AssertionError(f"合并列里找不到第 {heatmap} 张热图的本体列")


def body_row_index(merged: PreparedHeatmapList, slice_index: int = 0) -> int:
    for index, slot in enumerate(merged.rows):
        if slot.key == ("body", slice_index):
            return index
    raise AssertionError(f"合并行里找不到本体切片 {slice_index}")


def row_names_slot(merged: PreparedHeatmapList, heatmap: int) -> MergedSlot | None:
    for slot in merged.columns:
        if slot.key[0].startswith("row_names") and slot.source == heatmap:
            return slot
    return None


def scene_texts(plot: Any, *, width_in: float = 5.0, height_in: float = 4.0) -> list[str]:
    from ggskia.text import ShaperMetrics

    scene = plot.to_scene(metrics=ShaperMetrics(), width_in=width_in, height_in=height_in)
    out: list[str] = []

    def walk(node: Any) -> None:
        if node.texts:
            out.extend(str(text) for text in node.texts)
        for child in node.children or ():
            walk(child)

    walk(scene.root)
    return out


# ---------------------------------------------------------------------------
# 公开契约
# ---------------------------------------------------------------------------


def test_ggheatmap_list_returns_standard_patchwork() -> None:
    matrix = np.arange(6.0).reshape(3, 2)
    first = ggheatmap(matrix, cluster_rows=False, cluster_columns=False)
    second = ggheatmap(matrix + 1.0, cluster_rows=False, cluster_columns=False)
    merged = ggheatmap_list(first, second)
    assert isinstance(merged, Patchwork)
    assert merged.layout.guides == "collect"
    # 标准 Patchwork：可继续组合 / 主题 / 输出。
    combined = merged | gg4py.ggplot()
    assert isinstance(combined, Patchwork)
    assert isinstance(merged + gg4py.theme_void(), Patchwork)


def test_ggheatmap_list_rejects_bad_inputs() -> None:
    matrix = np.arange(6.0).reshape(3, 2)
    first = ggheatmap(matrix, cluster_rows=False, cluster_columns=False)
    with pytest.raises(HeatmapError):
        ggheatmap_list()
    with pytest.raises(HeatmapError):
        ggheatmap_list(first, direction="diagonal")
    with pytest.raises(HeatmapError):
        ggheatmap_list(first, align_rows="yes")  # type: ignore[arg-type]
    with pytest.raises(HeatmapError):
        ggheatmap_list(first, guides="sideways")
    with pytest.raises(HeatmapError):
        ggheatmap_list(first, unknown=True)
    with pytest.raises(HeatmapError):
        ggheatmap_list(first, heights=[1.0])  # 横向只接受 widths
    with pytest.raises(HeatmapError):
        ggheatmap_list(first, widths=[1.0, 2.0])  # 长度与项数不一致
    with pytest.raises(HeatmapError):
        ggheatmap_list(first, widths=[0.0])
    with pytest.raises(HeatmapError):
        ggheatmap_list(first, row_order=[1, 2, 3], align_rows=False)
    # 经 `+` / `|` 修改后的对象丢失拼版配方，必须显式报错而不是静默错位。
    with pytest.raises(HeatmapError, match="ggheatmap"):
        ggheatmap_list(first + gg4py.theme_void())
    # 注释轨道与热图不能混在同一列表。
    track = heatmap_annotation([1.0, 2.0, 3.0], type="simple")
    with pytest.raises(HeatmapError, match="注释轨道"):
        ggheatmap_list(first, track)


def test_merge_helper_exposes_the_composition_recipe() -> None:
    matrix = np.arange(6.0).reshape(3, 2)
    first = ggheatmap(matrix, cluster_rows=False, cluster_columns=False)
    second = ggheatmap(matrix + 1.0, cluster_rows=False, cluster_columns=False)
    merged = build_heatmap_list(first, second)
    assert isinstance(merged, PreparedHeatmapList)
    assert merged.kind == "heatmaps"
    assert merged.aligned is True
    assert merged.body_rows == 1
    assert merged.body_columns == 2
    assert tuple(slot.weight for slot in merged.columns) == merged.plot.layout.widths
    assert tuple(slot.weight for slot in merged.rows) == merged.plot.layout.heights


# ---------------------------------------------------------------------------
# 只拼注释（§5.5.4 载体）
# ---------------------------------------------------------------------------


def test_annotation_only_column_tracks_stack_with_size_pt() -> None:
    labels = [1.0, 2.0, 3.0]
    first = heatmap_annotation(labels, type="simple", name="one", side="top")
    second = heatmap_annotation(labels, type="points", side="top", size=20.0)
    merged = ggheatmap_list(first, second)
    assert isinstance(merged, Patchwork)
    assert merged.layout.ncol == 1
    assert merged.layout.heights == (first.size_pt, 20.0)
    assert merged.layout.guides == "collect"
    assert merged.plots == (first.plot, second.plot)
    # 轨道自身坐标仍是轴位索引：x = 0..n-1、xlim = (-0.5, n-0.5)。
    for track in (first, second):
        params = track.plot.coordinates.params
        assert params["xlim"] == (-0.5, 2.5)
    # 厚度方向的默认尺寸进入拼版权重（simple 14 pt，points 显式 20 pt）。
    assert first.size_pt == 14.0


def test_annotation_only_row_tracks_place_side_by_side() -> None:
    first = heatmap_annotation([1.0, 2.0, 3.0], type="barplot", side="left")
    second = heatmap_annotation(["x", "y", "z"], type="simple", side="left", size=18.0)
    merged = ggheatmap_list(first, second)
    assert merged.layout.nrow == 1
    assert merged.layout.widths == (20.0, 18.0)
    assert merged.plots == (first.plot, second.plot)


def test_annotation_only_respects_explicit_weights_and_guides() -> None:
    first = heatmap_annotation([1.0, 2.0, 3.0], type="simple", side="bottom")
    second = heatmap_annotation([3.0, 2.0, 1.0], type="text", side="bottom")
    merged = ggheatmap_list(first, second, heights=[30.0, 10.0], guides="keep")
    assert merged.layout.heights == (30.0, 10.0)
    assert merged.layout.guides == "keep"
    with pytest.raises(HeatmapError):
        ggheatmap_list(first, second, widths=[1.0, 2.0])


def test_annotation_only_rejects_mixed_axis_n_and_order_params() -> None:
    top = heatmap_annotation([1.0, 2.0, 3.0], type="simple", side="top")
    left = heatmap_annotation([1.0, 2.0, 3.0], type="simple", side="left")
    with pytest.raises(HeatmapError, match="axis"):
        ggheatmap_list(top, left)
    shorter = heatmap_annotation([1.0, 2.0], type="simple", side="top")
    with pytest.raises(HeatmapError, match="n"):
        ggheatmap_list(top, shorter)
    with pytest.raises(HeatmapError, match="row_order"):
        ggheatmap_list(top, top, row_order=[1, 2, 3])


# ---------------------------------------------------------------------------
# 横向拼接：统一 row_order + 共享 y limits
# ---------------------------------------------------------------------------


def test_horizontal_list_unifies_row_order_and_shares_y_limits() -> None:
    first_matrix = np.arange(8.0).reshape(4, 2)
    second_matrix = np.arange(12.0).reshape(4, 3) + 100.0
    first = ggheatmap(
        first_matrix, cluster_rows=False, cluster_columns=False, row_order=[2, 0, 3, 1]
    )
    second = ggheatmap(
        second_matrix, cluster_rows=False, cluster_columns=False, row_order=[1, 3, 0, 2]
    )
    merged = build_heatmap_list(first, second)
    # 共享行序取第一张热图的显示序（默认标签 "1".."4" → 3, 1, 4, 2）。
    assert merged.shared_order == ("3", "1", "4", "2")
    assert tuple(item.row_order for item in merged.prepared) == ((2, 0, 3, 1),) * 2
    assert merged.body_rows == 1
    assert merged.body_columns == 2
    # 本体 y limits 逐位相等（4 行 × 20 pt）。
    y_limits = {cell.coordinates.params["ylim"] for cells in merged.body_cells for cell in cells}
    assert y_limits == {(0.0, 80.0)}
    # 两张热图列数不同 → 本体 x limits 不同（2 列 40 pt / 3 列 60 pt）。
    x_limits = [cell.coordinates.params["xlim"] for cells in merged.body_cells for cell in cells]
    assert x_limits == [(0.0, 40.0), (0.0, 60.0)]
    # 本体落在同一拼版行；列按各自热图的列块依次排列。
    row_index = body_row_index(merged)
    width = len(merged.columns)
    for heatmap_index, cells in enumerate(merged.body_cells):
        column_index = body_column_index(merged, heatmap_index)
        assert merged.plot.plots[row_index * width + column_index] is cells[0]
    assert merged.plot.layout.widths == tuple(slot.weight for slot in merged.columns)
    assert merged.plot.layout.heights == tuple(slot.weight for slot in merged.rows)


def test_horizontal_list_matches_pheatmap_leaf_order_fixture() -> None:
    rows, columns = _pheatmap_order()
    assert len(rows) == 36 and len(columns) == 10
    base = np.arange(360.0).reshape(36, 10)
    row_labels = [f"G{index + 1:02d}" for index in range(36)]
    column_labels = [f"S{index + 1:02d}" for index in range(10)]
    first = ggheatmap(
        base,
        cluster_rows=False,
        cluster_columns=False,
        row_order=rows,
        column_order=columns,
        row_labels=row_labels,
        column_labels=column_labels,
    )
    # 第二张热图给一个不同的初始顺序：列表必须把它统一回 R pheatmap 叶序。
    second = ggheatmap(
        base * 2.0,
        cluster_rows=False,
        cluster_columns=False,
        row_order=list(reversed(rows)),
        column_order=columns,
        row_labels=row_labels,
        column_labels=column_labels,
    )
    merged = build_heatmap_list(first, second)
    assert merged.shared_order == tuple(row_labels[index] for index in rows)
    for prepared in merged.prepared:
        assert prepared.row_order == tuple(rows)
    assert merged.rows[0].weight == pytest.approx(36 * 20.0)


def test_horizontal_list_with_row_split_matches_cutree_fixture() -> None:
    case = CASES["block-8x5"]
    matrix = np.asarray(case["matrix"], dtype=np.float64)
    expected_order = tuple(int(value) - 1 for value in case["order"])
    k_two = case["k"][1]
    gaps = case["gaps_k"][1]
    expected_gaps = () if gaps == [] else (gaps,) if isinstance(gaps, int) else tuple(gaps)
    linkage = np.asarray(case["merge"], dtype=np.float64)
    heights = np.asarray(case["height"], dtype=np.float64)
    first = ggheatmap(
        matrix,
        cluster_rows={"merge": linkage, "height": heights},
        cluster_columns=False,
        row_split=k_two,
    )
    second = ggheatmap(
        matrix * 3.0,
        cluster_rows={"merge": linkage, "height": heights},
        cluster_columns=False,
        row_split=k_two,
    )
    merged = build_heatmap_list(first, second)
    assert merged.prepared[0].row_order == expected_order
    assert merged.prepared[1].row_order == expected_order
    assert merged.prepared[0].row_slices == merged.prepared[1].row_slices
    assert len(merged.prepared[0].row_slices) == int(k_two)
    assert merged.prepared[0].layout.gaps_row == expected_gaps
    body_slots = [slot for slot in merged.rows if slot.key[0] == "body"]
    assert [slot.key for slot in body_slots] == [("body", 0), ("body", 1)]
    # 两张热图的切片 y limits 逐位相等（同一 cutree 顺序 + 相同本体高度）。
    for slice_index in (0, 1):
        y_limits = {
            merged.body_cells[heatmap][slice_index].coordinates.params["ylim"] for heatmap in (0, 1)
        }
        assert len(y_limits) == 1
        bottom, top = next(iter(y_limits))
        assert bottom < top


def test_horizontal_list_rejects_mismatched_row_slices() -> None:
    matrix = np.arange(16.0).reshape(4, 4)
    plain = ggheatmap(matrix, cluster_rows=False, cluster_columns=False)
    split = ggheatmap(matrix, cluster_rows=False, cluster_columns=False, row_split=[1, 1, 2, 2])
    with pytest.raises(HeatmapError, match="切片"):
        ggheatmap_list(plain, split)


# ---------------------------------------------------------------------------
# 纵向拼接：统一 column_order + 共享 x limits
# ---------------------------------------------------------------------------


def test_vertical_list_unifies_column_order_and_shares_x_limits() -> None:
    first_matrix = np.arange(6.0).reshape(2, 3)
    second_matrix = np.arange(6.0).reshape(2, 3) + 100.0
    first = ggheatmap(
        first_matrix, cluster_rows=False, cluster_columns=False, column_order=[1, 0, 2]
    )
    second = ggheatmap(
        second_matrix, cluster_rows=False, cluster_columns=False, column_order=[2, 0, 1]
    )
    merged = build_heatmap_list(first, second, direction="vertical")
    assert merged.shared_order == ("2", "1", "3")
    assert tuple(item.column_order for item in merged.prepared) == ((1, 0, 2),) * 2
    assert merged.body_columns == 1
    x_limits = {cell.coordinates.params["xlim"] for cells in merged.body_cells for cell in cells}
    assert x_limits == {(0.0, 60.0)}
    # 纵向：列槽位共享，本体列权重取两张热图的最大值（2 行 × 20 pt = 40 pt 高）。
    body = [slot for slot in merged.columns if slot.key[0] == "body"]
    assert len(body) == 1 and body[0].weight == pytest.approx(60.0)
    assert merged.plot.layout.widths == tuple(slot.weight for slot in merged.columns)
    assert merged.plot.layout.heights == tuple(slot.weight for slot in merged.rows)


# ---------------------------------------------------------------------------
# 像素证据
# ---------------------------------------------------------------------------


def test_horizontal_rows_align_across_different_label_widths(tmp_path: Path) -> None:
    first_matrix = np.asarray([["a", "a"], ["b", "b"], ["c", "c"]], dtype=object)
    second_matrix = np.asarray([["a", "a", "a"], ["b", "b", "b"], ["c", "c", "c"]], dtype=object)
    first = ggheatmap(
        first_matrix,
        cluster_rows=False,
        cluster_columns=False,
        color=COLORS,
        legend=False,
        row_labels=["r1", "r2", "r3"],
        column_names=False,
    )
    second = ggheatmap(
        second_matrix,
        cluster_rows=False,
        cluster_columns=False,
        color=COLORS,
        legend=False,
        row_labels=[
            "a very long row label one",
            "a very long row label two",
            "a very long row label three",
        ],
        column_names=False,
    )
    merged = build_heatmap_list(first, second)
    # 不同标签宽度体现为不同的行标签槽位权重；本体高度不受影响。
    first_labels = row_names_slot(merged, 0)
    second_labels = row_names_slot(merged, 1)
    assert first_labels is not None and second_labels is not None
    assert second_labels.weight > first_labels.weight
    assert row_label_extent(merged.prepared[1]) == pytest.approx(second_labels.weight)
    assert row_label_extent(merged.prepared[0]) == pytest.approx(first_labels.weight)

    image = render(merged.plot, tmp_path / "horizontal.png", width_in=4.0, height_in=2.0)
    column_weights = tuple(slot.weight for slot in merged.columns)
    row_weights = tuple(slot.weight for slot in merged.rows)
    for heatmap_index, cells in enumerate(merged.body_cells):
        assert len(cells) == 1
        prepared = merged.prepared[heatmap_index]
        expected = displayed_colours(prepared)
        ncol = prepared.source.ncol
        # 取本体第一列的中心，避免落在两列交界处的抗锯齿像素上。
        x_fraction = fraction_center(
            column_weights, body_column_index(merged, heatmap_index), 0.5 / ncol
        )
        for row_index, colour in enumerate(expected):
            y_fraction = fraction_center(row_weights, body_row_index(merged), (row_index + 0.5) / 3)
            assert pixel_at_fraction(image, x_fraction, y_fraction) == RGB[colour]


def test_horizontal_panels_align_for_different_row_counts(tmp_path: Path) -> None:
    three = np.asarray([["a", "a"], ["b", "b"], ["c", "c"]], dtype=object)
    five = np.asarray([["a", "a"], ["a", "a"], ["b", "b"], ["c", "c"], ["c", "c"]], dtype=object)
    first = ggheatmap(three, cluster_rows=False, cluster_columns=False, color=COLORS, legend=False)
    second = ggheatmap(five, cluster_rows=False, cluster_columns=False, color=COLORS, legend=False)
    merged = build_heatmap_list(first, second)
    assert merged.shared_order is None  # 行数不同：不做逐行身份对齐，只对齐面板。
    body = [slot for slot in merged.rows if slot.key[0] == "body"]
    assert len(body) == 1 and body[0].weight == pytest.approx(100.0)
    assert [cell.coordinates.params["ylim"] for cells in merged.body_cells for cell in cells] == [
        (0.0, 60.0),
        (0.0, 100.0),
    ]
    image = render(merged.plot, tmp_path / "rows.png", width_in=4.0, height_in=2.0)
    column_weights = tuple(slot.weight for slot in merged.columns)
    row_weights = tuple(slot.weight for slot in merged.rows)
    for heatmap_index, (_cells, nrow) in enumerate(zip(merged.body_cells, (3, 5), strict=True)):
        prepared = merged.prepared[heatmap_index]
        x_fraction = fraction_center(
            column_weights, body_column_index(merged, heatmap_index), 0.5 / 2
        )
        top = pixel_at_fraction(
            image, x_fraction, fraction_center(row_weights, body_row_index(merged), 0.5 / nrow)
        )
        bottom = pixel_at_fraction(
            image,
            x_fraction,
            fraction_center(row_weights, body_row_index(merged), (nrow - 0.5) / nrow),
        )
        assert top == RGB[displayed_colours(prepared)[0]]
        assert bottom == RGB[displayed_colours(prepared)[-1]]


def test_vertical_columns_align_across_different_label_widths(tmp_path: Path) -> None:
    first_matrix = np.asarray([["a", "b", "c"], ["a", "b", "c"]], dtype=object)
    second_matrix = np.asarray([["c", "b", "a"], ["c", "b", "a"]], dtype=object)
    first = ggheatmap(
        first_matrix,
        cluster_rows=False,
        cluster_columns=False,
        color=COLORS,
        legend=False,
        row_names_side="left",
        row_labels=["short", "labels"],
        column_names=False,
    )
    second = ggheatmap(
        second_matrix,
        cluster_rows=False,
        cluster_columns=False,
        color=COLORS,
        legend=False,
        row_names_side="left",
        row_labels=["a much longer left row label", "another very long row label"],
        column_names=False,
    )
    merged = build_heatmap_list(first, second, direction="vertical")
    # 共享列框架：行标签列只出现一次，权重取两张热图的较大者。
    label_slots = [slot for slot in merged.columns if slot.key[0] == "row_names_left"]
    assert len(label_slots) == 1
    assert label_slots[0].weight == pytest.approx(row_label_extent(merged.prepared[1]))
    assert row_label_extent(merged.prepared[1]) > row_label_extent(merged.prepared[0])
    assert [cell.coordinates.params["xlim"] for cells in merged.body_cells for cell in cells] == [
        (0.0, 60.0),
        (0.0, 60.0),
    ]
    image = render(merged.plot, tmp_path / "vertical.png", width_in=4.0, height_in=4.0)
    column_weights = tuple(slot.weight for slot in merged.columns)
    row_weights = tuple(slot.weight for slot in merged.rows)
    body_column = next(index for index, slot in enumerate(merged.columns) if slot.key[0] == "body")
    for heatmap_index, _cells in enumerate(merged.body_cells):
        prepared = merged.prepared[heatmap_index]
        row_index = next(
            index
            for index in range(len(row_weights))
            if merged.rows[index].source == heatmap_index and merged.rows[index].key[0] == "body"
        )
        for column_index in range(3):
            x_fraction = fraction_center(column_weights, body_column, (column_index + 0.5) / 3)
            # 2 行：取第一行的中心（0.5 / 2），避免落在行交界处的抗锯齿像素上。
            y_fraction = fraction_center(row_weights, row_index, 0.5 / 2)
            assert (
                pixel_at_fraction(image, x_fraction, y_fraction)
                == RGB[prepared.levels[int(prepared.display_values[0, column_index])]]
            )


# ---------------------------------------------------------------------------
# 尺寸权重：ggshape 文本度量
# ---------------------------------------------------------------------------


def test_component_weights_use_ggshape_text_metrics() -> None:
    matrix = np.arange(6.0).reshape(2, 3)
    long_rows = ggheatmap(
        matrix,
        cluster_rows=False,
        cluster_columns=False,
        row_labels=["WWWWWWWWWW", "short"],
        column_labels=["iiiiiiiiii", "WWWWWWWWWW", "mid"],
    )
    merged = build_heatmap_list(long_rows)
    prepared = merged.prepared[0]
    # 行标签列宽 = 最长标签的实测宽 + 2×pad（不小于字高）。
    assert merged.columns[1].key == ("row_names_right", 0)
    assert merged.columns[1].weight == pytest.approx(row_label_extent(prepared))
    # 列标签行高 = 旋转 270° 后最长标签的实测宽 + 2×pad。
    names_row = next(slot for slot in merged.rows if slot.key[0] == "column_names_bottom")
    assert names_row.weight == pytest.approx(column_label_extent(prepared))
    # 证明不是旧的「字符数 × 0.56 em」估算：W 串的实测宽明显更宽。
    old_estimate = LABEL_PAD_PT * 2 + 10 * 10.0 * 0.56
    assert merged.columns[1].weight > old_estimate + 5.0


def test_explicit_widths_scale_each_heatmap_block() -> None:
    matrix = np.arange(6.0).reshape(3, 2)
    first = ggheatmap(matrix, cluster_rows=False, cluster_columns=False)
    second = ggheatmap(matrix + 1.0, cluster_rows=False, cluster_columns=False)
    merged = build_heatmap_list(first, second, widths=[2.0, 1.0])
    first_total = sum(slot.weight for slot in merged.columns if slot.source == 0)
    second_total = sum(slot.weight for slot in merged.columns if slot.source == 1)
    assert first_total == pytest.approx(2.0)
    assert second_total == pytest.approx(1.0)
    assert first_total / second_total == pytest.approx(2.0)


def test_align_rows_false_keeps_opaque_plots_and_titles() -> None:
    matrix = np.arange(6.0).reshape(3, 2)
    first = ggheatmap(matrix, cluster_rows=False, cluster_columns=False, column_title="first")
    second = ggheatmap(
        matrix + 1.0, cluster_rows=False, cluster_columns=False, column_title="second"
    )
    merged = build_heatmap_list(first, second, align_rows=False)
    assert merged.aligned is False
    assert merged.plot.plots == (first, second)
    assert first._ggheatmap_prepared.has_title_strips
    texts = scene_texts(merged.plot)
    assert "first" in texts and "second" in texts
    with pytest.raises(HeatmapError, match="row_title"):
        ggheatmap_list(first, second)
    with pytest.raises(HeatmapError, match="row_order"):
        ggheatmap_list(first, second, align_rows=False, row_order=[1, 2, 3])


def test_heatmap_list_import_stays_numpy_only() -> None:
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
        "from gg4py.heatmap import ggheatmap, ggheatmap_list\n"
        "matrix = np.arange(6.0).reshape(3, 2)\n"
        "first = ggheatmap(matrix, cluster_rows=False, cluster_columns=False)\n"
        "second = ggheatmap(matrix + 1.0, cluster_rows=False, cluster_columns=False)\n"
        "plot = ggheatmap_list(first, second)\n"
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
