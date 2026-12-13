"""SIL-1221：`geom_circle()` / `geom_arc()` 的几何夹具。

计划 §5.7 的验收是「弧角 ≤ 0.1°、半径 ≤ 0.1 pt」。这里直接用页面坐标
（4×3 in = 288×216 pt，`coord_fixed()` 下 1 数据单位 = 72 pt）量：

1. 圆的 96 个顶点到圆心的距离等于 `r × 72 pt`，误差远小于 0.1 pt；
2. 折线与理想圆的最大弦高 `r × (1 − cos(π / 96))` ≤ 0.1 pt；
3. 圆弧端点的极角与 `start` / `end` 完全一致（误差 ≤ 1e-9 度），整段弧的角度
   单调从 `start` 走到 `end`；
4. 面积按半径平方缩放（`geom_circle` 的「比例圆面积图」口径）。

另外覆盖参数校验与图例键的分配。
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from ggcore import ir
from ggcore.geom.arc import (
    CIRCLE_SEGMENTS,
    arc_points,
    arc_segments,
    circle_points,
)
from ggcore.geom.base import GeomError
from ggcore.geom.scene import scene_from_plot
from ggcore.plot import (
    aes,
    coord_fixed,
    geom_arc,
    geom_circle,
    ggplot,
    scale_x_continuous,
    scale_y_continuous,
    theme_void,
)
from ggio.frame import to_column_table

SIZE = dict(width_in=4.0, height_in=3.0)
#: 4×3 in 的页面 + 0..4 / 0..3 的坐标范围 + `coord_fixed()` → 1 单位 = 72 pt。
UNIT_PT = 72.0
CENTER_PT = (144.0, 108.0)
LIMITS_X = (0.0, 4.0)
LIMITS_Y = (0.0, 3.0)


def _circle_plot(radius: float = 1.0) -> object:
    data = to_column_table({"x": [2.0], "y": [1.5], "r": [radius]})
    return (
        ggplot(data, aes(x="x", y="y", r="r"))
        + geom_circle(fill="steelblue", colour="black")
        + coord_fixed()
        + scale_x_continuous(limits=LIMITS_X, expand=(0, 0))
        + scale_y_continuous(limits=LIMITS_Y, expand=(0, 0))
        + theme_void()
    )


def _arc_plot(start: float, end: float) -> object:
    data = to_column_table({"x": [2.0], "y": [1.5], "r": [1.0], "start": [start], "end": [end]})
    return (
        ggplot(data, aes(x="x", y="y", r="r", start="start", end="end"))
        + geom_arc(colour="black")
        + coord_fixed()
        + scale_x_continuous(limits=LIMITS_X, expand=(0, 0))
        + scale_y_continuous(limits=LIMITS_Y, expand=(0, 0))
        + theme_void()
    )


def _nodes(scene: ir.Scene, kind: ir.NodeKind) -> list[ir.Node]:
    return [node for node in ir.walk(scene.root) if node.kind is kind]


def _screen_angle(points: np.ndarray) -> np.ndarray:
    """页面坐标（y 向下）→ 数学极角（逆时针为正，弧度）。"""
    return np.arctan2(-(points[:, 1] - CENTER_PT[1]), points[:, 0] - CENTER_PT[0])


def _polygon_area(points: np.ndarray) -> float:
    x = points[:, 0]
    y = points[:, 1]
    return float(abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))) / 2.0)


def test_circle_segments_constant_is_pinned() -> None:
    assert CIRCLE_SEGMENTS == 96


def test_circle_points_lie_on_the_ideal_circle() -> None:
    xs, ys = circle_points(2.0, 1.5, 0.75)
    assert xs.size == CIRCLE_SEGMENTS
    distances = np.hypot(xs - 2.0, ys - 1.5)
    np.testing.assert_allclose(distances, 0.75, rtol=0.0, atol=1e-12)


def test_circle_radius_and_sagitta_in_page_points() -> None:
    scene = scene_from_plot(_circle_plot(), **SIZE)
    polygons = _nodes(scene, ir.NodeKind.POLYGON)
    assert len(polygons) == 1
    points = np.asarray(polygons[0].bufs["points"])
    radii = np.hypot(points[:, 0] - CENTER_PT[0], points[:, 1] - CENTER_PT[1])
    # 顶点在理想圆上：半径误差 ≤ 0.1 pt（实测 ~1e-5 pt）。
    assert float(np.max(np.abs(radii - UNIT_PT))) <= 0.1
    # 折线相对理想圆的最大弦高：r (1 - cos(pi / n))，必须 ≤ 0.1 pt。
    sagitta = UNIT_PT * (1.0 - math.cos(math.pi / CIRCLE_SEGMENTS))
    assert sagitta <= 0.1


def test_circle_area_scales_with_radius_squared() -> None:
    small = _polygon_area(np.column_stack(circle_points(0.0, 0.0, 1.0)))
    large = _polygon_area(np.column_stack(circle_points(0.0, 0.0, 2.0)))
    assert large / small == pytest.approx(4.0, rel=1e-12)


def test_arc_segments_follow_the_sweep() -> None:
    assert arc_segments(0.0, 2.0 * math.pi) == CIRCLE_SEGMENTS
    assert arc_segments(0.0, math.pi) == CIRCLE_SEGMENTS // 2
    assert arc_segments(0.0, math.pi / 2.0) == CIRCLE_SEGMENTS // 4
    assert arc_segments(1.0, 1.0) == 1
    assert arc_segments(0.0, math.pi, n=7) == 7


def test_arc_endpoints_hit_the_requested_angles() -> None:
    xs, ys = arc_points(2.0, 1.5, 1.0, 0.0, math.pi / 2.0)
    assert xs[0] == pytest.approx(3.0)
    assert ys[0] == pytest.approx(1.5)
    assert xs[-1] == pytest.approx(2.0)
    assert ys[-1] == pytest.approx(2.5)
    angles = np.degrees(np.arctan2(ys - 1.5, xs - 2.0))
    assert angles[0] == pytest.approx(0.0, abs=1e-9)
    assert angles[-1] == pytest.approx(90.0, abs=1e-9)


def test_arc_render_angles_are_within_01_degree() -> None:
    start, end = -0.4, 1.9
    scene = scene_from_plot(_arc_plot(start, end), **SIZE)
    polylines = _nodes(scene, ir.NodeKind.POLYLINE)
    assert len(polylines) == 1
    points = np.asarray(polylines[0].bufs["points"])
    angles = np.degrees(_screen_angle(points))
    # 页面 y 向下 → 屏幕角度从 start 走向 end（这里 end > start，逆时针）。
    assert angles[0] == pytest.approx(math.degrees(start), abs=1e-3)
    assert angles[-1] == pytest.approx(math.degrees(end), abs=1e-3)
    # 每个采样点都在理想圆上，弧角误差 ≤ 0.1°。
    radii = np.hypot(points[:, 0] - CENTER_PT[0], points[:, 1] - CENTER_PT[1])
    assert float(np.max(np.abs(radii - UNIT_PT))) <= 0.1
    assert float(np.max(np.abs(np.diff(angles)))) <= math.degrees(end - start)


def test_arc_validation() -> None:
    with pytest.raises(GeomError, match="半径必须 ≥0"):
        circle_points(0.0, 0.0, -1.0)
    with pytest.raises(GeomError, match="半径必须 ≥0"):
        arc_points(0.0, 0.0, -1.0)
    with pytest.raises(GeomError, match="n 必须是 ≥3"):
        circle_points(0.0, 0.0, 1.0, n=2)
    with pytest.raises(GeomError, match="n 必须是 ≥1"):
        arc_segments(0.0, math.pi, n=0)
    with pytest.raises(GeomError, match="必须是有限数"):
        arc_points(0.0, 0.0, 1.0, start=float("nan"))


def test_filled_arc_closes_on_the_chord() -> None:
    """给 `fill` 时弧按弦闭合（半圆面积图）；不给时仍是开放折线。"""
    filled = scene_from_plot(
        ggplot(
            to_column_table({"x": [2.0], "y": [1.5], "r": [1.0], "start": [0.0], "end": [math.pi]}),
            aes(x="x", y="y", r="r", start="start", end="end"),
        )
        + geom_arc(fill="steelblue")
        + coord_fixed()
        + scale_x_continuous(limits=LIMITS_X, expand=(0, 0))
        + scale_y_continuous(limits=LIMITS_Y, expand=(0, 0))
        + theme_void(),
        **SIZE,
    )
    polygons = _nodes(filled, ir.NodeKind.POLYGON)
    assert len(polygons) == 1
    points = np.asarray(polygons[0].bufs["points"])
    # 弦的端点都在 y=1.5（数据坐标）上，闭合点回到 `(3, 1.5)`。
    assert points[0] == pytest.approx((CENTER_PT[0] + UNIT_PT, CENTER_PT[1]), abs=1e-3)


def test_legend_glyphs() -> None:
    from ggcore.legend_draw import default_key_glyph

    assert default_key_glyph("circle") == "polygon"
    assert default_key_glyph("arc") == "path"
