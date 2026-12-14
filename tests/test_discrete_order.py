"""SIL-1100：离散水平顺序由标度解析结果决定，轴刻度与几何位置同源。

口径见 `docs/notes/scales.md` §5，与 ggplot2 4.0.3 `ggplot_build()` 实测一致：

- 普通字符列没有 `limits=` 时**升序**（不是 data 行序首次出现）；
- `categorical` 列（factor / `reorder()` 的结果）按 `Column.levels`；
- 显式 `limits=` 完全接管，含数据里没出现的水平。

这三种情形里，轴的 tick 位置与几何位置都必须从**同一份** `scale.levels` 派生。
以前 `axis._tick_positions` 用 `scale.levels`（训练顺序）、映射用
`scale.limits()`（显式 limits），`scale_*_discrete(limits = ...)` 时两边各排一次
序，整列标签与柱子错位（srplot-dot-bar-plot / srplot-left-right-bar）。
"""

from __future__ import annotations

import numpy as np
import pytest

from ggcore.axis import axis_ticks
from ggcore.build import PlotBuild, build_plot
from ggcore.data import Column, ColumnTable
from ggcore.plot import aes, coord_flip, geom_col, ggplot, scale_x_discrete


def _table(values: list[str], levels: tuple[str, ...] | None = None) -> ColumnTable:
    if levels is None:
        column = Column("str", np.array(values, dtype=object))
    else:
        index = {level: position for position, level in enumerate(levels)}
        column = Column(
            "categorical",
            np.array([index[value] for value in values], dtype=np.int32),
            levels=levels,
        )
    y = Column("float", np.arange(1.0, len(values) + 1.0))
    return ColumnTable([("g", column), ("y", y)])


def _build(
    values: list[str],
    *,
    levels: tuple[str, ...] | None = None,
    limits: tuple[str, ...] | None = None,
    flip: bool = False,
) -> PlotBuild:
    plot = ggplot(_table(values, levels), aes(x="g", y="y")) + geom_col()
    if limits is not None:
        plot = plot + scale_x_discrete(limits=limits)
    if flip:
        plot = plot + coord_flip()
    return build_plot(plot)


def _assert_ticks_share_the_geometry_levels(
    build: PlotBuild, values: list[str], *, side: str = "bottom"
) -> tuple[str, ...]:
    """tick 标签 / 位置与柱子的水平号必须来自同一份 `scale.levels`。"""
    panel = build.panels[0]
    scale = panel.scales.scale(panel.panel_params.scale_key(side))
    screen_axis = panel.panel_params.screen_axis(side)
    levels = tuple(scale.levels)
    ticks = axis_ticks(scale, panel.panel_params, side)
    assert ticks.labels == levels

    by_label = dict(zip(ticks.labels, ticks.positions, strict=True))
    bars = build.layers[0].data.column("x").values
    for value, code in zip(values, bars.tolist(), strict=True):
        if value not in levels:  # limits 之外的水平的哨兵值，单独断言
            continue
        # 几何位置 = 水平号（1 起的 codes）；轴刻度位置由同一个号换算成 npc。
        assert code == pytest.approx(levels.index(value) + 1.0)
        assert by_label[value] == pytest.approx(
            panel.panel_params.position_of(screen_axis, float(code))
        )
    return levels


def test_character_without_limits_follows_the_ggplot2_sorted_default() -> None:
    """ggplot2 4.0.3 对 character 列升序去重，不是 data 行序首次出现顺序。

    R 实测（`ggplot_build()`）：`c("c", "a", "b")` → limits / breaks
    `c("a", "b", "c")`，bar 的 x = 3, 1, 2。
    """
    build = _build(["c", "a", "b"])

    levels = _assert_ticks_share_the_geometry_levels(build, ["c", "a", "b"])

    assert levels == ("a", "b", "c")
    assert build.layers[0].data.column("x").values.tolist() == [3.0, 1.0, 2.0]


def test_explicit_limits_drive_both_axis_and_geometry() -> None:
    build = _build(["a", "b", "c"], limits=("b", "c", "a"))

    levels = _assert_ticks_share_the_geometry_levels(build, ["a", "b", "c"])

    assert levels == ("b", "c", "a")
    assert build.layers[0].data.column("x").values.tolist() == [3.0, 1.0, 2.0]
    assert build.panels[0].scales.scale("x").limits() == ("b", "c", "a")


def test_explicit_limits_keep_unseen_levels_in_the_same_order() -> None:
    """limits 里未出现的水平也占位置（R：tick 与柱子都按 limits 编号）。"""
    build = _build(["a", "b", "c"], limits=("c", "z", "a"))

    levels = _assert_ticks_share_the_geometry_levels(build, ["a", "b", "c"])

    assert levels == ("c", "z", "a")
    assert build.layers[0].data.column("x").values.tolist() == [3.0, 0.0, 1.0]
    mapped = build.panels[0].scales.scale("x").map(Column("str", np.array(["b"], dtype=object)))
    assert mapped.na_mask.tolist() == [True]  # `b` 不在 limits 里 → NA


def test_reorder_categorical_levels_drive_both_axis_and_geometry() -> None:
    """`reorder()` / `factor(levels = )` 落成 categorical 列，levels 决定顺序。"""
    levels = ("G1", "G2", "G3")
    build = _build(["G3", "G1", "G2"], levels=levels)

    got = _assert_ticks_share_the_geometry_levels(build, ["G3", "G1", "G2"])

    assert got == levels
    assert build.layers[0].data.column("x").values.tolist() == [3.0, 1.0, 2.0]


def test_coord_flip_keeps_the_same_level_table_on_the_visual_axis() -> None:
    """`geom_col + coord_flip + scale_x_discrete(limits=)`：标签随条换边，不重排。"""
    levels = ("G1", "G2", "G3")
    build = _build(["G2", "G3", "G1"], levels=levels, flip=True)

    panel = build.panels[0]
    scale = panel.scales.scale(panel.panel_params.scale_key("left"))
    ticks = axis_ticks(scale, panel.panel_params, "left")
    assert ticks.labels == levels

    bars = build.layers[0].data.column("x").values
    assert bars.tolist() == [2.0, 3.0, 1.0]
    # flip 后左侧轴的 npc 来自 y 方向，但水平号仍是同一份 codes。
    by_label = dict(zip(ticks.labels, ticks.positions, strict=True))
    for value, code in zip(["G2", "G3", "G1"], bars.tolist(), strict=True):
        assert by_label[value] == pytest.approx(panel.panel_params.position_of("y", code))
