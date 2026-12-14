"""SIL-1221：`geom_pie()` 的扇区几何与「饼图矩阵图例合并」夹具。

计划 §5.7 的两个已知难点之一是**饼图矩阵的图例合并**：多个饼共享同一套 `fill`
标度时，图例必须只有一份（每个类别一个键），而不是每个饼各出一份。这里用
IR 节点计数直接验证：

- 3 个饼 × 3 个类别 → 9 个 polygon（扇区），但图例只有 3 个 rect 键；
- 扇区张角按 `value` 比例分配，4 等分时每个 90°（误差 ≤ 1e-3°，IR 是 f32）；
- 甜甜圈（`inner_radius > 0`）的内外半径都落在理想值上。
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from ggcore import ir
from ggcore.geom.base import GeomError
from ggcore.geom.pie import PIE_SEGMENTS, pie_angles, pie_fractions, wedge_points
from ggcore.geom.scene import scene_from_plot
from ggcore.plot import (
    aes,
    coord_fixed,
    geom_pie,
    ggplot,
    scale_x_continuous,
    scale_y_continuous,
    theme_void,
)
from ggio.frame import to_column_table

SIZE = dict(width_in=4.0, height_in=3.0)
#: 1×1 的固定坐标范围 + `coord_fixed()` → 216×216 pt 的面板本地坐标；
#: 面板视口可能带 (36, 0) 的平移，所以断言一律用**面板本地**坐标。
CENTER_PT = (108.0, 108.0)
UNIT_PT = 216.0
LIMITS = (0.5, 1.5)


def _scene(
    rows: dict[str, list],
    *,
    radius: float | None = 0.4,
    inner: float = 0.0,
    x_limits: tuple[float, float] = LIMITS,
) -> ir.Scene:
    data = to_column_table(rows)
    params: dict[str, object] = {"inner_radius": inner}
    if radius is not None:
        params["radius"] = radius
    mapping: dict[str, str] = {"x": "x", "y": "y", "value": "value", "fill": "cat"}
    if "radius" in rows:
        mapping["radius"] = "radius"
    plot = (
        ggplot(data, aes(**mapping))
        + geom_pie(**params)
        + coord_fixed()
        + scale_x_continuous(limits=x_limits, expand=(0, 0))
        + scale_y_continuous(limits=LIMITS, expand=(0, 0))
        + theme_void()
    )
    return scene_from_plot(plot, **SIZE)


def _nodes(scene: ir.Scene, kind: ir.NodeKind) -> list[ir.Node]:
    return [node for node in ir.walk(scene.root) if node.kind is kind]


def _slice_angles(points: np.ndarray, center: tuple[float, float]) -> np.ndarray:
    return np.arctan2(-(points[:, 1] - center[1]), points[:, 0] - center[0])


def test_pie_constant_is_pinned() -> None:
    assert PIE_SEGMENTS == 96


def test_pie_fractions_are_normalised() -> None:
    np.testing.assert_allclose(pie_fractions([1, 2, 1]), [0.25, 0.5, 0.25], atol=1e-15)
    with pytest.raises(GeomError, match="不能为负"):
        pie_fractions([1, -1])
    with pytest.raises(GeomError, match="之和必须 > 0"):
        pie_fractions([0, 0])


def test_pie_angles_sum_to_one_turn_and_follow_direction() -> None:
    clockwise = pie_angles([1, 1, 1, 1], start=math.pi / 2.0, direction=1)
    assert len(clockwise) == 4
    for start, end in clockwise:
        assert end - start == pytest.approx(-math.pi / 2.0)
    assert clockwise[-1][1] == pytest.approx(math.pi / 2.0 - 2.0 * math.pi)
    counter = pie_angles([1, 1], start=0.0, direction=-1)
    assert counter[0] == (0.0, pytest.approx(math.pi))


def test_wedge_points_respect_inner_and_outer_radius() -> None:
    # 实心扇区：外弧在 r 上，最后一个点是圆心。
    xs, ys = wedge_points(0.0, 0.0, 1.0, 0.0, math.pi / 2.0)
    radii = np.hypot(xs, ys)
    assert radii.max() == pytest.approx(1.0, abs=1e-12)
    assert radii.min() == pytest.approx(0.0, abs=1e-12)
    assert np.allclose(radii[radii > 0.0], 1.0, atol=1e-12)
    # 扇环：内外两圈都在理想半径上。
    xs, ys = wedge_points(0.0, 0.0, 1.0, 0.0, math.pi / 2.0, inner_radius=0.5)
    radii = np.hypot(xs, ys)
    assert radii.min() == pytest.approx(0.5, abs=1e-12)
    assert radii.max() == pytest.approx(1.0, abs=1e-12)


def test_four_equal_slices_are_quarter_turns() -> None:
    rows = {
        "x": [1.0] * 4,
        "y": [1.0] * 4,
        "value": [1.0, 1.0, 1.0, 1.0],
        "cat": ["a", "b", "c", "d"],
    }
    scene = _scene(rows)
    center = CENTER_PT
    polygons = _nodes(scene, ir.NodeKind.POLYGON)
    assert len(polygons) == 4
    for polygon in polygons:
        points = np.asarray(polygon.bufs["points"])
        # 去掉圆心点（它的极角没有意义），只看外弧。
        outer = points[np.hypot(points[:, 0] - center[0], points[:, 1] - center[1]) > 1.0]
        angles = np.unwrap(_slice_angles(outer, center))
        span = abs(float(angles.max() - angles.min()))
        assert span == pytest.approx(math.pi / 2.0, abs=math.radians(1e-3))


def test_pie_matrix_merges_one_legend_for_all_pies() -> None:
    categories = ["a", "b", "c"]
    rows: dict[str, list] = {"x": [], "y": [], "value": [], "cat": []}
    for pie in range(3):
        for index, category in enumerate(categories):
            rows["x"].append(float(pie + 1))
            rows["y"].append(1.0)
            rows["value"].append(float(index + 1))
            rows["cat"].append(category)
    scene = _scene(rows, x_limits=(0.5, 3.5))
    assert len(_nodes(scene, ir.NodeKind.POLYGON)) == 9
    # 图例键就是 3 个 rect：合并成一份，不是 9 个（每个饼各一份）。
    assert len(_nodes(scene, ir.NodeKind.RECT)) == 3


def test_donut_never_fills_the_centre() -> None:
    rows = {
        "x": [1.0] * 4,
        "y": [1.0] * 4,
        "value": [1.0] * 4,
        "cat": ["a", "b", "c", "d"],
    }
    scene = _scene(rows, radius=0.4, inner=0.2)
    center = CENTER_PT
    for polygon in _nodes(scene, ir.NodeKind.POLYGON):
        points = np.asarray(polygon.bufs["points"])
        radii = np.hypot(points[:, 0] - center[0], points[:, 1] - center[1])
        assert float(radii.min()) >= 0.2 * UNIT_PT - 0.01
        assert float(radii.max()) <= 0.4 * UNIT_PT + 0.01


def test_half_pie_sweep_and_per_pie_radius() -> None:
    """`sweep=π` + 每饼半径：半圆面积图与不同大小的饼都走同一条绘制路径。"""
    half = pie_angles([1.0], start=0.0, direction=-1, sweep=math.pi)
    assert half[0] == (0.0, pytest.approx(math.pi))
    spans = []
    for radius in (0.25, 0.4):
        rows = {
            "x": [1.0],
            "y": [1.0],
            "value": [1.0],
            "cat": ["a"],
            "radius": [radius],
        }
        polygons = _nodes(_scene(rows, radius=None), ir.NodeKind.POLYGON)
        assert len(polygons) == 1
        points = np.asarray(polygons[0].bufs["points"])
        radii = np.hypot(points[:, 0] - CENTER_PT[0], points[:, 1] - CENTER_PT[1])
        spans.append(float(radii.max()))
    assert spans[0] == pytest.approx(0.25 * UNIT_PT, abs=0.01)
    assert spans[1] == pytest.approx(0.4 * UNIT_PT, abs=0.01)


def test_pie_rejects_bad_parameters() -> None:
    rows = {
        "x": [1.0],
        "y": [1.0],
        "value": [1.0],
        "cat": ["a"],
    }
    with pytest.raises(GeomError, match="radius 必须 > 0"):
        _scene(rows, radius=0.0)
    with pytest.raises(GeomError, match="inner_radius"):
        _scene(rows, radius=0.4, inner=0.4)


def test_pie_legend_key_is_polygon() -> None:
    from ggcore.legend_draw import default_key_glyph

    assert default_key_glyph("pie") == "polygon"
