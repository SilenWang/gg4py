"""B2-PAIRS（SIL-1219）：n×n 散点矩阵布局的几何与共享范围契约。

口径见 ``docs/notes/layout.md`` §7 与计划 §5.5：

- 格子严格等分（验收「格子边界 ≤ 0.1 pt」：本文件在表级量 panel 矩形，
  实测偏差为 0）；
- 同一列的 x 范围、同一行的 y 范围严格相等，且 ``(i, j)`` 的 x 范围恒等于
  ``(j, i)`` 的 y 范围（同一个变量的范围只算一次）；
- 对角线变量标注正确（``label`` 只在 ``row == col`` 上出现，顺序 = 输入顺序）。

计划的 T2 口径（``r-GGally`` 2.5.0）已解出，但 ``ggpairs()`` 的对角密度 /
平滑语义与示例的 car 口径不是同一张图，像素参考不可比（见
`docs/notes/layout.md` §7.4）；R 数值腿只作 T3 补证，保持
**T3**：本文件 + ``examples:sil1209:pairs:check`` 提供几何夹具与双渲染器门槛。
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from ggcore.data import Column, ColumnTable
from ggcore.layout import LayoutResult
from ggcore.layout.pairs import PairsError, pairs_layout, pairs_limits, pairs_ranges

FEATURES = ("mpg", "disp", "hp")


def values(result: LayoutResult, name: str) -> np.ndarray[Any, Any]:
    return np.asarray(result.table.column(name).values)


def intervals(result: LayoutResult) -> np.ndarray[Any, Any]:
    """每格 ``(xmin, xmax, ymin, ymax)``，行优先。"""
    return np.column_stack([values(result, name) for name in ("xmin", "xmax", "ymin", "ymax")])


# ---------------------------------------------------------------------------
# 等分格
# ---------------------------------------------------------------------------


def test_default_canvas_is_n_by_n_equal_cells() -> None:
    result = pairs_layout(FEATURES)
    assert isinstance(result, LayoutResult)
    assert isinstance(result.table, ColumnTable)
    assert result.bounds == (0.0, 0.0, 1.0, 1.0)
    assert result.table.nrows == 9

    boxes = intervals(result)
    widths = boxes[:, 1] - boxes[:, 0]
    heights = boxes[:, 3] - boxes[:, 2]
    np.testing.assert_allclose(widths, 1.0 / 3.0, atol=1e-12)
    np.testing.assert_allclose(heights, 1.0 / 3.0, atol=1e-12)

    # 行优先：row / col 都是 0,0,0,1,1,1,2,2,2。
    assert values(result, "row").tolist() == [0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 2.0, 2.0, 2.0]
    assert values(result, "col").tolist() == [0.0, 1.0, 2.0] * 3
    assert result.order == tuple(range(9))


def test_grid_is_contiguous_and_anchored_at_bounds() -> None:
    result = pairs_layout(FEATURES)
    boxes = intervals(result)
    # 同一列相邻两行共享边界；同一行相邻两列共享边界（gap = 0）。
    for row in range(2):
        for col in range(3):
            lower = boxes[row * 3 + col]
            below = boxes[(row + 1) * 3 + col]
            assert lower[2] == pytest.approx(below[3], abs=1e-12)
    for row in range(3):
        for col in range(2):
            left = boxes[row * 3 + col]
            right = boxes[row * 3 + col + 1]
            assert left[1] == pytest.approx(right[0], abs=1e-12)
    # 左/上边界贴着 bounds；中心线在同一行/列一致。
    np.testing.assert_allclose(boxes[:, 0].min(), 0.0, atol=1e-12)
    np.testing.assert_allclose(boxes[:, 3].max(), 1.0, atol=1e-12)
    for row in range(3):
        ys = values(result, "y")[row * 3 : (row + 1) * 3]
        np.testing.assert_allclose(ys, ys[0], atol=1e-12)


def test_diagonal_labels_and_flags() -> None:
    result = pairs_layout(FEATURES)
    labels = values(result, "label").tolist()
    diagonal = values(result, "is_diagonal").tolist()
    expected = [FEATURES[row] if row == col else "" for row in range(3) for col in range(3)]
    assert labels == expected
    assert diagonal == [row == col for row in range(3) for col in range(3)]
    # 对角线标注落在对角格的中心（这里只验证行列映射，中心由 x/y 列给出）。
    for row in range(3):
        cell = result.table
        assert cell.column("row").values[row * 3 + row] == row
        assert cell.column("col").values[row * 3 + row] == row


def test_gap_keeps_cells_equal_and_separates_them() -> None:
    result = pairs_layout(FEATURES, gap=0.02)
    boxes = intervals(result)
    widths = boxes[:, 1] - boxes[:, 0]
    heights = boxes[:, 3] - boxes[:, 2]
    np.testing.assert_allclose(widths, widths[0], atol=1e-12)
    np.testing.assert_allclose(heights, heights[0], atol=1e-12)
    assert widths[0] == pytest.approx((1.0 - 2 * 0.02) / 3.0, abs=1e-12)
    for row in range(3):
        first, second = boxes[row * 3], boxes[row * 3 + 1]
        assert second[0] - first[1] == pytest.approx(0.02, abs=1e-12)


def test_rectangular_canvas_scales_each_axis_independently() -> None:
    result = pairs_layout(("a", "b"), xlim=(-2.0, 4.0), ylim=(10.0, 20.0))
    boxes = intervals(result)
    np.testing.assert_allclose(boxes[:, 1] - boxes[:, 0], 3.0, atol=1e-12)
    np.testing.assert_allclose(boxes[:, 3] - boxes[:, 2], 5.0, atol=1e-12)
    assert result.bounds == (-2.0, 10.0, 4.0, 20.0)


def test_layout_is_deterministic_across_calls() -> None:
    first = pairs_layout(FEATURES)
    second = pairs_layout(FEATURES)
    assert first.table.names == second.table.names
    for name in first.table.names:
        np.testing.assert_array_equal(
            first.table.column(name).values, second.table.column(name).values
        )


@pytest.mark.parametrize(
    ("features", "match"),
    [
        ((), "至少要有 1 个变量"),
        (("a", "a"), "变量名重复"),
        (("a", ""), "空字符串"),
        ((1, "b"), "必须是 str"),
        ("ab", "不能是单个字符串"),
    ],
)
def test_bad_features_are_rejected(features: Any, match: str) -> None:
    with pytest.raises(PairsError, match=match):
        pairs_layout(features)


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({"xlim": (1.0, 1.0)}, "low < high"),
        ({"ylim": (2.0, 1.0)}, "low < high"),
        ({"gap": -0.1}, "非负"),
        ({"gap": 0.6}, "放不下"),
    ],
)
def test_bad_geometry_is_rejected(kwargs: dict[str, Any], match: str) -> None:
    with pytest.raises(PairsError, match=match):
        pairs_layout(FEATURES, **kwargs)


# ---------------------------------------------------------------------------
# 行/列共享范围
# ---------------------------------------------------------------------------


def test_ranges_ignore_non_finite_and_are_shared_by_both_axes() -> None:
    data = {
        "mpg": np.array([1.0, 3.0, np.nan]),
        "disp": np.array([2.0, 4.0, 6.0]),
        "hp": np.array([np.inf, -1.0, 5.0]),
    }
    ranges = pairs_ranges(data, FEATURES)
    assert ranges == ((1.0, 3.0), (2.0, 6.0), (-1.0, 5.0))

    # 第 j 列 x = 第 j 行 y；交叉格 (i, j) 的 x 与 (j, i) 的 y 是同一区间。
    for row in range(3):
        for col in range(3):
            xlim, ylim = pairs_limits(ranges, row, col)
            assert xlim == ranges[col]
            assert ylim == ranges[row]
            assert pairs_limits(ranges, col, row)[1] == xlim


def test_ranges_from_column_table_keep_column_order() -> None:
    table = ColumnTable(
        [
            ("b", Column("float", np.array([2.0, 5.0]))),
            ("a", Column("int", np.array([1.0, 4.0]))),
        ]
    )
    assert pairs_ranges(table) == ((2.0, 5.0), (1.0, 4.0))
    assert pairs_ranges(table, ("a", "b")) == ((1.0, 4.0), (2.0, 5.0))


def test_constant_range_is_padded_symmetrically() -> None:
    ranges = pairs_ranges({"a": [3.0, 3.0], "b": [0.0, 0.0]})
    assert ranges[0] == (3.0 - 0.15, 3.0 + 0.15)
    assert ranges[1] == (-0.5, 0.5)
    # 走布局也不塌：两个变量的范围都是正长度。
    assert ranges[0][0] < ranges[0][1]


def test_ranges_reject_missing_non_numeric_and_all_nan() -> None:
    with pytest.raises(PairsError, match="没有这些变量"):
        pairs_ranges({"a": [1.0]}, ("a", "b"))
    with pytest.raises(PairsError, match="不是数值列"):
        pairs_ranges({"a": ["x", "y"]})
    with pytest.raises(PairsError, match="没有有限数值"):
        pairs_ranges({"a": [np.nan, np.nan]})
    table = ColumnTable([("a", Column("str", np.array(["x", "y"])))])
    with pytest.raises(PairsError, match="不是数值列"):
        pairs_ranges(table)


def test_pairs_limits_rejects_out_of_range_indices() -> None:
    ranges = pairs_ranges({"a": [1.0], "b": [2.0]})
    with pytest.raises(IndexError, match="越界"):
        pairs_limits(ranges, 0, 2)


# ---------------------------------------------------------------------------
# 组合：等分格 + 共享范围（走 wrap_plots / plot_layout / align_scales）
# ---------------------------------------------------------------------------


def _panel(
    kind: str,
    xlim: tuple[float, float],
    ylim: tuple[float, float],
    *,
    label: str = "",
) -> Any:
    from ggcore.plot import (
        aes,
        annotate,
        geom_point,
        ggplot,
        scale_x_continuous,
        scale_y_continuous,
        theme_void,
    )
    from ggio.frame import from_dict

    if kind == "text":
        plot = (
            ggplot()
            + annotate(
                "text",
                x=(xlim[0] + xlim[1]) / 2.0,
                y=(ylim[0] + ylim[1]) / 2.0,
                label=label,
                size=3.6,
            )
            + theme_void()
        )
    else:
        frame = from_dict({"x": [xlim[0], xlim[1]], "y": [ylim[0], ylim[1]]})
        plot = ggplot(frame, aes(x="x", y="y")) + geom_point() + theme_void()
    # 先不设 limits：交给 align_scales 绑死，模拟示例的接线。
    return plot + scale_x_continuous(expand=(0.0, 0.0)) + scale_y_continuous(expand=(0.0, 0.0))


def _composed(ranges: tuple[tuple[float, float], ...]) -> Any:
    from ggcore.align import align_scales
    from ggcore.composition import plot_layout, wrap_plots

    n = len(ranges)
    panels = [
        [
            _panel("text" if row == col else "scatter", *pairs_limits(ranges, row, col))
            for col in range(n)
        ]
        for row in range(n)
    ]
    for col in range(n):
        aligned = align_scales(
            [panels[row][col] for row in range(n)],
            axis="x",
            limits="explicit",
            x=ranges[col],
            expand="first",
        )
        for row, plot in enumerate(aligned):
            panels[row][col] = plot
    for row in range(n):
        aligned = align_scales(
            panels[row], axis="y", limits="explicit", y=ranges[row], expand="first"
        )
        panels[row] = list(aligned)
    return wrap_plots(*(plot for row in panels for plot in row), ncol=n) + plot_layout(
        widths=[1.0] * n, heights=[1.0] * n
    )


def _panel_boxes(plot: Any, *, width_in: float = 6.0, height_in: float = 4.0) -> dict[str, tuple]:
    from ggcore.units import UnitContext
    from ggskia.text import ShaperMetrics

    metrics = ShaperMetrics()
    ctx = UnitContext(metrics=metrics)
    table = plot.gtable(metrics=metrics, width_in=width_in, height_in=height_in)
    sizes = table.resolve(width_in * 2.54, height_in * 2.54, ctx=ctx)
    total_height = sum(sizes.heights_cm)
    boxes: dict[str, tuple[float, float, float, float]] = {}
    for row in table.layout:
        if not row.name.startswith("panel-area-"):
            continue
        boxes[row.name] = (
            sum(sizes.widths_cm[: row.l - 1]) * 72.0 / 2.54,
            (total_height - sum(sizes.heights_cm[: row.t])) * 72.0 / 2.54,
            sizes.widths_cm[row.l - 1] * 72.0 / 2.54,
            sizes.heights_cm[row.t - 1] * 72.0 / 2.54,
        )
    return boxes


def test_composed_panels_are_equal_within_0_1_pt() -> None:
    ranges = pairs_ranges({"a": [0.0, 3.0], "b": [1.0, 5.0], "c": [-2.0, 2.0]})
    boxes = _panel_boxes(_composed(ranges))
    assert set(boxes) == {f"panel-area-{row}-{col}" for row in (1, 2, 3) for col in (1, 2, 3)}
    widths = [boxes[f"panel-area-{row}-{col}"][2] for row in (1, 2, 3) for col in (1, 2, 3)]
    heights = [boxes[f"panel-area-{row}-{col}"][3] for row in (1, 2, 3) for col in (1, 2, 3)]
    # 验收门槛 0.1 pt；实测是同一组全局列宽 / 行高，偏差为 0。
    assert max(widths) - min(widths) <= 0.1
    assert max(heights) - min(heights) <= 0.1
    # 同列 x/w 相同、同行 y/h 相同（组合层的 panel 对齐）。
    for col in (1, 2, 3):
        for row in (2, 3):
            assert boxes[f"panel-area-1-{col}"][0] == boxes[f"panel-area-{row}-{col}"][0]
            assert boxes[f"panel-area-1-{col}"][2] == boxes[f"panel-area-{row}-{col}"][2]
    for row in (1, 2, 3):
        for col in (2, 3):
            assert boxes[f"panel-area-{row}-1"][1] == boxes[f"panel-area-{row}-{col}"][1]
            assert boxes[f"panel-area-{row}-1"][3] == boxes[f"panel-area-{row}-{col}"][3]


def test_composed_panels_share_column_x_and_row_y_limits() -> None:
    ranges = pairs_ranges({"a": [0.0, 3.0], "b": [1.0, 5.0], "c": [-2.0, 2.0]})
    figure = _composed(ranges)
    panels = figure.plots
    assert len(panels) == 9
    for row in range(3):
        for col in range(3):
            panel = panels[row * 3 + col]
            assert panel.scales["x"].params["limits"] == ranges[col]
            assert panel.scales["y"].params["limits"] == ranges[row]
            assert (
                panels[row * 3 + col].scales["x"].params["limits"]
                == (panels[col * 3 + row].scales["y"].params["limits"])
            )
