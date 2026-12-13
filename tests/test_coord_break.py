"""纵向断轴（`coord_break`）的契约：分段线性、断口裁剪、反向与对数轴组合。

断轴是 **opt-in** 的：不写 `coord_break()` 时面板参数里的 `breaks` 是空映射，
`PanelParams.npc()` 走原来的线性公式——本文件最后一条用例把这件事钉成契约。
R `ggbreak` 的 PNG 对拍属于 T2；当前 `refs-ext-text` 环境未解出，按计划 §4.3
退 T3：这里用几何夹具 + 场景里真实生成的断口斜线守住可测的部分。
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pytest

from ggcore import registry
from ggcore.aes import aes
from ggcore.axis import axis_ticks
from ggcore.build import PlotBuild, build_plot
from ggcore.components import Coord
from ggcore.coord import BreakCoord, BreakMap, CoordError, coord_from_component
from ggcore.data import Column, ColumnTable
from ggcore.geom.scene import (
    _BREAK_SLASH_HALF_HEIGHT_CM,
    _break_axis_grobs,
    _theme_of,
    scene_from_build,
)
from ggcore.gtable import CellBox
from ggcore.plot import ggplot

DATA = ColumnTable(
    [
        ("x", Column("str", np.array(["a", "b", "c", "d", "e"]))),
        ("y", Column("float", np.array([0.0, 25.0, 50.0, 75.0, 100.0]))),
    ]
)

LOG_DATA = ColumnTable(
    [
        ("x", Column("str", np.array(["a", "b", "c", "d"]))),
        ("y", Column("float", np.array([1.0, 10.0, 100.0, 1000.0]))),
    ]
)


def break_plot(y_breaks, **params) -> ggplot:
    return (
        ggplot(DATA, aes(x="x", y="y"))
        + registry.geom_point()
        + registry.coord_break(y=y_breaks, **params)
    )


def panel(build: PlotBuild):
    assert build.panel_params is not None
    return build.panel_params


def test_piecewise_linear_with_equal_segments() -> None:
    build = build_plot(break_plot([(40.0, 60.0)]))
    params = panel(build)
    mapping = params.breaks["y"]
    low, high = params.y_range
    assert mapping.gaps == ((40.0, 60.0),)
    assert [segment[:2] for segment in mapping.segments] == [(low, 40.0), (60.0, high)]
    # 默认 expand 5%：[-5, 105]，两段等宽 → 断口边界落在 0.5。
    assert low == pytest.approx(-5.0)
    assert high == pytest.approx(105.0)
    assert mapping.boundaries == pytest.approx((0.5,))

    values = np.array([low, 17.5, 40.0, 60.0, 82.5, high])
    np.testing.assert_allclose(params.npc("y", values), [0.0, 0.25, 0.5, 0.5, 0.75, 1.0])


def test_break_gap_maps_to_missing_and_keeps_out_of_range_extrapolation() -> None:
    build = build_plot(break_plot([(40.0, 60.0)], expand=False))
    params = panel(build)
    assert params.y_range == (0.0, 100.0)
    assert math.isnan(float(params.npc("y", np.array([40.0001]))[0]))
    assert math.isnan(float(params.npc("y", np.array([50.0]))[0]))
    # 面板范围外仍按首 / 尾段外推（coord_cartesian 的「画到面板外再裁」）。
    assert float(params.npc("y", np.array([-20.0]))[0]) == pytest.approx(-0.25)
    assert float(params.npc("y", np.array([120.0]))[0]) == pytest.approx(1.25)


def test_transform_column_masks_rows_inside_the_break() -> None:
    build = build_plot(break_plot([(40.0, 60.0)], expand=False))
    params = panel(build)
    table = ColumnTable([("y", Column("float", np.array([10.0, 50.0, 90.0])))])
    column = params.transform_column(table, "y", "y")
    assert column.kind == "float"
    assert list(column.na_mask) == [False, True, False]
    np.testing.assert_allclose(column.values[~column.na_mask], [0.125, 0.875], atol=1e-12)


def test_free_scales_weights_segments_by_data_span() -> None:
    build = build_plot(break_plot([(20.0, 60.0)], scales="free", expand=False))
    params = panel(build)
    mapping = params.breaks["y"]
    assert params.y_range == (0.0, 100.0)
    assert mapping.boundaries == pytest.approx((1.0 / 3.0,))
    np.testing.assert_allclose(
        params.npc("y", np.array([0.0, 20.0, 60.0, 100.0])),
        [0.0, 1.0 / 3.0, 1.0 / 3.0, 1.0],
    )


def test_reverse_flips_the_piecewise_mapping() -> None:
    build = build_plot(break_plot([(20.0, 60.0)], expand=False, reverse="y"))
    params = panel(build)
    # fixed（默认）两段等宽，断口边界在 0.5；reverse 只翻转映射方向。
    np.testing.assert_allclose(
        params.npc("y", np.array([0.0, 20.0, 60.0, 100.0])),
        [1.0, 0.5, 0.5, 0.0],
    )


def test_log10_scale_breaks_operate_in_transformed_space() -> None:
    plot = (
        ggplot(LOG_DATA, aes(x="x", y="y"))
        + registry.geom_point()
        + registry.scale_y_log10()
        + registry.coord_break(y=[(1.0, 2.0)], expand=False)
    )
    params = panel(build_plot(plot))
    # log10 空间：1..1000 → 0..3，断口 (1, 2) 两侧各 1 个单位 → 边界 0.5。
    assert params.y_range == pytest.approx((0.0, 3.0))
    np.testing.assert_allclose(
        params.npc("y", np.array([0.0, 1.0, 1.5, 2.0, 3.0])),
        [0.0, 0.5, float("nan"), 0.5, 1.0],
    )


def test_axis_ticks_drop_values_inside_the_break_gap() -> None:
    build = build_plot(break_plot([(40.0, 60.0)]))
    params = panel(build)
    scale = build.panels[0].scales.scale("y")
    ticks = axis_ticks(scale, params, "left")
    # 默认连续断点 0 / 25 / 50 / 75 / 100，50 落在断口里。
    assert 50.0 not in [float(label) for label in ticks.labels]
    assert len(ticks.positions) == len(ticks.labels)
    assert all(0.0 <= position <= 1.0 for position in ticks.positions)


def _slash_centres(build: PlotBuild, box: CellBox) -> tuple[Any, np.ndarray]:
    """断口斜线的中心 y（cm）：每对平行线取均值再补回半高。"""
    params = panel(build)
    grobs = _break_axis_grobs(params, _theme_of(build), {"left": box}, "left", 1)
    assert len(grobs) == 1
    grob = grobs[0]
    ys = np.asarray([element.amount for element in grob.y0.elements], dtype=float)
    return grob, ys.reshape(-1, 2).mean(axis=1) + _BREAK_SLASH_HALF_HEIGHT_CM


def test_scene_slashes_land_on_exact_break_boundaries() -> None:
    """审计四处精确断言：单断口 0.5；两断口 1/3、2/3；reverse + free 的 2/3。"""
    box = CellBox(1, 1, 1, 1, 2.0, 3.0, 4.0, 10.0)

    def expected(boundary: float) -> float:
        return box.y_cm + boundary * box.height_cm

    # (1) 单断口：两段等宽，边界正好 0.5。
    build = build_plot(break_plot([(40.0, 60.0)], expand=False))
    grob, centres = _slash_centres(build, box)
    assert grob.count == 2  # 1 个断口 × 2 条平行斜线
    np.testing.assert_allclose(centres, [expected(0.5)])
    np.testing.assert_allclose(panel(build).break_boundaries("y"), [0.5])

    # (2)(3) 两个断口：三段等宽，边界 1/3 与 2/3。
    build = build_plot(break_plot([(20.0, 40.0), (60.0, 80.0)], expand=False))
    grob, centres = _slash_centres(build, box)
    assert grob.count == 4
    np.testing.assert_allclose(centres, [expected(1.0 / 3.0), expected(2.0 / 3.0)])
    np.testing.assert_allclose(panel(build).break_boundaries("y"), [1.0 / 3.0, 2.0 / 3.0])

    # (4) reverse + free：两段长度 20 / 40 → 断口在 1/3，翻转后屏幕位置 2/3。
    build = build_plot(break_plot([(20.0, 60.0)], expand=False, scales="free", reverse="y"))
    params = panel(build)
    grob, centres = _slash_centres(build, box)
    assert grob.count == 2
    np.testing.assert_allclose(centres, [expected(2.0 / 3.0)])
    np.testing.assert_allclose(params.break_boundaries("y"), [2.0 / 3.0])
    # 轴 / 数据点与斜线必须落在同一位置：数据断口两端的 npc 也是 2/3。
    np.testing.assert_allclose(params.npc("y", np.array([20.0, 60.0])), [2.0 / 3.0] * 2)
    assert params.breaks["y"].boundaries == pytest.approx((1.0 / 3.0,))

    # 场景里确实多了这个 segments 节点（2 条线），不是只存在于 grob 层。
    scene = scene_from_build(build)
    from ggcore import ir

    segments = [node for node in ir.walk(scene.root) if node.kind.value == "segments" and node.bufs]
    assert any(buf["segments"].shape[0] == 2 for buf in (node.bufs for node in segments))


def test_break_is_opt_in_and_leaves_cartesian_untouched() -> None:
    plain = panel(build_plot(ggplot(DATA, aes(x="x", y="y")) + registry.geom_point()))
    assert plain.breaks == {}
    values = np.array([-5.0, 0.0, 33.0, 100.0, 105.0])
    np.testing.assert_allclose(plain.npc("y", values), (values + 5.0) / 110.0)

    # 断口完全落在面板范围之外 → 不产生映射，仍是普通线性坐标。
    outside = panel(build_plot(break_plot([(1000.0, 2000.0)])))
    assert outside.breaks == {}
    np.testing.assert_allclose(outside.npc("y", values), plain.npc("y", values))


def test_break_coord_validation_and_registry_round_trip() -> None:
    coord = registry.coord_break(y=[(40.0, 60.0)])
    assert isinstance(coord, Coord)
    implementation = coord_from_component(coord)
    assert isinstance(implementation, BreakCoord)
    assert implementation.y == ((40.0, 60.0),)

    with pytest.raises(CoordError):
        coord_from_component(registry.coord_break())
    with pytest.raises(CoordError):
        coord_from_component(registry.coord_break(y=(5.0, 5.0)))
    with pytest.raises(CoordError):
        coord_from_component(registry.coord_break(y=[(1.0, 2.0, 3.0)]))
    with pytest.raises(CoordError):
        coord_from_component(registry.coord_break(y=[(1.0, 2.0)], scales="equal"))
    with pytest.raises(CoordError):
        coord_from_component(registry.coord_break(y=[(1.0, 2.0)], ratio=1.0))


def test_overlapping_breaks_merge_and_empty_after_clipping_is_a_noop() -> None:
    coord = coord_from_component(registry.coord_break(y=[(60.0, 80.0), (40.0, 70.0)]))
    assert isinstance(coord, BreakCoord)
    assert coord.y == ((40.0, 80.0),)

    build = build_plot(break_plot([(200.0, 300.0)]))
    assert panel(build).breaks == {}


def test_break_map_rejects_a_gap_covering_the_whole_range() -> None:
    with pytest.raises(CoordError):
        build_plot(break_plot([(-1e9, 1e9)]))


def test_break_map_preserves_missing_values() -> None:
    mapping = BreakMap(
        axis="y",
        gaps=((2.0, 3.0),),
        segments=((0.0, 2.0, 0.0, 0.5), (3.0, 5.0, 0.5, 1.0)),
        boundaries=(0.5,),
    )
    out = mapping.map(np.array([np.nan, 1.0, 2.5]))
    assert math.isnan(out[0])
    assert out[1] == pytest.approx(0.25)
    assert math.isnan(out[2])
