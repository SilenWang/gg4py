"""SIL-1234：`geom_radar()` 的顶点 / 轴 / 网格 / 多边形。

计划 §6.13 的验收口径：**雷达角度 ≤ 0.05°、顶点 ≤ 0.1 pt**。本文件两层验证：

1. 纯几何函数（`radar_angles` / `radar_vertices` / `radar_ring`）逐值对；
2. 端到端 IR：`theme_void()` 下叶子坐标已经烘焙成页面 pt（viewport 变换在
   `Scene.to_ir_scene()` 里折进几何），所以可以直接拿 4×4 in = 288×288 pt
   的页面坐标断言顶点离圆心的距离与角度。

雷达只做顶点、轴 / 网格和多边形：本文件同时守住「没有 text 节点」——多轴标签
归 B3-RICH（SIL-1229），不在本组件扩。
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from ggcore import ir
from ggcore.geom.base import GeomError
from ggcore.geom.radar import radar_angles, radar_ring, radar_vertices
from ggcore.plot import aes, geom_radar, ggplot, theme_void
from ggcore.plotspec import build_scene
from ggio.frame import to_column_table

SIZE_PT = 288.0
CENTER = (144.0, 144.0)
RADIUS = 0.42 * SIZE_PT  # 120.96 pt
TOL_PT = 0.1
TOL_DEG = 0.05


def _scene(size: tuple[float, float] = (4.0, 4.0)) -> ir.Scene:
    # 离散轴的顺序是**字母序**（ggplot2 的离散标度缺省），所以这里直接按
    # 字母序写 axis，测试期望才与渲染顺序一致。
    rows = {
        "axis": ["agility", "iq", "speed", "strength"] * 2,
        "value": [0.4, 0.8, 0.9, 0.6, 0.7, 0.3, 0.5, 0.9],
        "team": ["A"] * 4 + ["B"] * 4,
    }
    plot = (
        ggplot(
            to_column_table(rows),
            aes(x="axis", y="value", group="team", colour="team"),
        )
        + geom_radar(show_legend=False)
        + theme_void()
    )
    return build_scene({"plot": plot, "size": list(size)})


def _nodes(scene: ir.Scene, kind: str) -> list[ir.Node]:
    return [node for node in ir.walk(scene.root) if node.kind.value == kind]


def _series(scene: ir.Scene) -> list[np.ndarray]:
    """每条序列的顶点（闭合折线的前 n 个点）。"""
    result = []
    for node in _nodes(scene, "polyline"):
        if node.gpar is not None and node.gpar.lty:
            continue  # 网格圈是 longdash（lty 非空），序列折线是实线
        points = np.asarray(node.bufs["points"].tolist(), dtype=np.float64)
        if points.shape[0] >= 3:
            result.append(points[:-1])
    return result


# ---------------------------------------------------------------------------
# 纯几何
# ---------------------------------------------------------------------------


def test_angles_start_at_the_top_and_go_clockwise() -> None:
    angles = np.rad2deg(radar_angles(4))
    # 第一根在正上方（90°），顺时针：90 → 0 → -90 → -180。
    assert angles == pytest.approx([90.0, 0.0, -90.0, -180.0], abs=1e-9)


def test_angle_step_is_within_the_tolerance() -> None:
    for count in (3, 4, 5, 6, 7, 12):
        angles = np.rad2deg(radar_angles(count))
        steps = np.diff(np.concatenate([angles, [angles[0] - 360.0]]))
        expected = 360.0 / count
        assert np.allclose(np.abs(steps), expected, atol=TOL_DEG), count


def test_counterclockwise_can_be_requested() -> None:
    angles = np.rad2deg(radar_angles(4, clockwise=False))
    assert angles == pytest.approx([90.0, 180.0, 270.0, 360.0], abs=1e-9)


def test_vertices_follow_the_value_fraction() -> None:
    xs, ys, fractions = radar_vertices(
        [1.0, 0.5, 0.0, 0.75],
        count=4,
        center=(0.0, 0.0),
        radius_x=100.0,
        radius_y=100.0,
    )
    assert fractions == pytest.approx([1.0, 0.5, 0.0, 0.75])
    assert (xs[0], ys[0]) == pytest.approx((0.0, 100.0), abs=1e-9)
    assert (xs[1], ys[1]) == pytest.approx((50.0, 0.0), abs=1e-9)
    assert (xs[2], ys[2]) == pytest.approx((0.0, 0.0), abs=1e-9)
    assert (xs[3], ys[3]) == pytest.approx((-75.0, 0.0), abs=1e-9)


def test_values_are_clipped_to_the_grid() -> None:
    xs, ys, fractions = radar_vertices(
        [-1.0, 2.0, 1.0],
        count=3,
        center=(0.0, 0.0),
        radius_x=10.0,
        radius_y=10.0,
    )
    assert fractions == pytest.approx([0.0, 1.0, 1.0])
    assert (xs[0], ys[0]) == pytest.approx((0.0, 0.0), abs=1e-9)


def test_ring_is_closed_and_regular() -> None:
    xs, ys = radar_ring(5, 10.0, 10.0)
    assert len(xs) == 6  # 首点重复
    assert (xs[0], ys[0]) == pytest.approx((xs[-1], ys[-1]))
    radii = np.hypot(xs, ys)
    assert radii == pytest.approx(np.full(6, 10.0))


# ---------------------------------------------------------------------------
# 端到端 IR
# ---------------------------------------------------------------------------


def test_every_vertex_sits_on_the_expected_radius() -> None:
    scene = _scene()
    series = _series(scene)
    # 序列 A / B + 图例 key（4 点）与背景圆（64 点）也会是 polyline / polygon，
    # 这里只挑 4 顶点的序列折线。
    series = [item for item in series if item.shape[0] == 4]
    assert len(series) == 2
    expected_sets = {
        tuple(np.round(np.array(values) * RADIUS, 6))
        for values in ([0.4, 0.8, 0.9, 0.6], [0.7, 0.3, 0.5, 0.9])
    }
    seen = set()
    for points in series:
        radii = np.hypot(points[:, 0] - CENTER[0], points[:, 1] - CENTER[1])
        # 每条序列的四个顶点分别落在自己的四个值上（顺序由轴序决定）。
        match = [
            key for key in expected_sets if np.allclose(np.sort(radii), np.sort(key), atol=TOL_PT)
        ]
        assert match, radii
        seen.add(match[0])
    assert seen == expected_sets


def test_vertex_angles_match_the_axis_step() -> None:
    series = [item for item in _series(_scene()) if item.shape[0] == 4]
    assert series
    points = series[0]
    angles = np.degrees(np.arctan2(points[:, 1] - CENTER[1], points[:, 0] - CENTER[0]))
    # 页面坐标是 y 向下：正上方的 atan2 角是 -90°，顺时针每根 +90°。
    expected = [-90.0 + 90.0 * index for index in range(4)]
    for actual, wanted in zip(angles, expected, strict=True):
        delta = (actual - wanted + 180.0) % 360.0 - 180.0
        assert abs(delta) <= TOL_DEG, (actual, wanted)


def test_radar_is_circular_on_a_non_square_panel() -> None:
    """`radius` 按面板短边折：4×3 in 下面板仍是正圆（横纵半径差 ≤ 0.1 pt）。"""
    scene = _scene((4.0, 3.0))
    rings = [
        np.asarray(node.bufs["points"].tolist())
        for node in _nodes(scene, "polyline")
        if len(node.bufs["points"]) == 5
        and node.gpar is not None
        and node.gpar.lty  # 只取网格圈（longdash）
    ]
    # 4 根轴的外圈（1.0）与中圈（0.5）都是 4 边形 + 闭合点 = 5 点。
    extents = [
        (float(ring[:, 0].max() - ring[:, 0].min()), float(ring[:, 1].max() - ring[:, 1].min()))
        for ring in rings
    ]
    assert extents
    for width, height in extents:
        assert width == pytest.approx(height, abs=TOL_PT)


def test_grid_and_spokes_are_drawn_but_no_text() -> None:
    scene = _scene()
    kinds = {node.kind.value for node in ir.walk(scene.root)}
    assert "segments" in kinds  # 辐条
    assert "polygon" in kinds  # 背景圆盘 + 面积
    assert "text" not in kinds  # 多轴标签归 B3-RICH


def test_missing_axis_in_a_group_is_rejected() -> None:
    rows = {
        "axis": ["a", "b", "c", "a", "b", "c", "a", "b"],
        "value": [1.0, 0.5, 0.2, 0.7, 0.4, 0.9, 0.3, 0.8],
        "g": ["p"] * 3 + ["q"] * 3 + ["r"] * 2,
    }
    plot = (
        ggplot(to_column_table(rows), aes(x="axis", y="value", group="g"))
        + geom_radar(show_legend=False)
        + theme_void()
    )
    with pytest.raises(GeomError, match="少了"):
        build_scene({"plot": plot, "size": [4.0, 4.0]})


def test_two_axes_are_not_a_radar() -> None:
    rows = {"axis": ["a", "b"], "value": [1.0, 0.5]}
    plot = (
        ggplot(to_column_table(rows), aes(x="axis", y="value"))
        + geom_radar(show_legend=False)
        + theme_void()
    )
    with pytest.raises(GeomError, match="至少需要 3 根轴"):
        build_scene({"plot": plot, "size": [4.0, 4.0]})


def test_grid_levels_out_of_range_are_rejected() -> None:
    rows = {"axis": ["a", "b", "c"], "value": [1.0, 0.5, 0.25]}
    plot = (
        ggplot(to_column_table(rows), aes(x="axis", y="value"))
        + geom_radar(grid_levels=(0.5, 1.5))
        + theme_void()
    )
    with pytest.raises(GeomError, match="grid_levels"):
        build_scene({"plot": plot, "size": [4.0, 4.0]})


def test_degrees_helper_matches_the_geometry() -> None:
    """0.05° 门槛的换算：半径 120.96 pt 上，0.05° 对应 0.105 pt 的弦长。"""
    arc = math.radians(TOL_DEG) * RADIUS
    assert arc == pytest.approx(0.1055, abs=1e-3)
