"""SIL-1232（B3-SCALES）：多色阶 `new_scale_colour()` / `new_scale_fill()`。

口径对齐 ggnewscale：

- `+ new_scale_colour()` 之后加入的图层，`colour` 映射走**新一代**标度；之前
  的图层保持原来那套；
- 两代标度各自训练、各自出一张图例（标题取各自图层的数据列），**不合并**；
- 它是 opt-in 的：不调用 `new_scale_*()` 时 `Layer.scale_key == ""`，
  `LayerBuild.scale_keys == {}`，流水线走 M1-4 的原路径（既有 case 逐字节
  不变由全量 `pixi run snapshots:check` 守着）。

这里只跑内存小表；参考图与示例见 `examples/sil1209/new_scale.py`、口径全文
见 `docs/notes/scales.md` 的「多色阶」一节。
"""

from __future__ import annotations

import numpy as np
import pytest

from ggcore.build import build_layer, build_plot, layer_scale_keys
from ggcore.guide import build_guides
from ggcore.plot import (
    aes,
    geom_area,
    geom_line,
    ggplot,
    guides,
    new_scale,
    new_scale_colour,
    new_scale_fill,
    scale_colour_brewer,
    scale_colour_gradient,
    scale_fill_brewer,
)
from ggcore.scales import NewScale, ScaleError, ScaleSet
from ggio.frame import to_column_table

# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------


def two_series() -> ggplot:
    """基础图：一条离散 colour 的线（原路径）。"""
    table = to_column_table(
        {
            "x": [1.0, 2.0, 3.0, 4.0],
            "group": ["a", "b", "a", "b"],
            "y": [1.0, 2.0, 1.5, 2.5],
            "value": [0.1, 0.5, 0.9, 0.3],
        }
    )
    return ggplot(table, aes(x="x")) + geom_line(aes(y="y", colour="group"))


def two_colour_plot() -> ggplot:
    return two_series() + new_scale_colour() + geom_line(aes(y="value", colour="value"))


def fill_table():
    return to_column_table(
        {
            "x": [1.0, 2.0, 3.0, 1.0, 2.0, 3.0],
            "group": ["a", "a", "a", "b", "b", "b"],
            "y": [1.0, 2.0, 1.5, 0.5, 1.0, 0.8],
        }
    )


# ---------------------------------------------------------------------------
# 组件 / opt-in 语义
# ---------------------------------------------------------------------------


def test_new_scale_component_and_validation() -> None:
    assert NewScale() == NewScale("colour")
    assert new_scale("color") == NewScale("colour")
    assert new_scale_colour().aesthetic == "colour"
    assert new_scale_fill().aesthetic == "fill"
    with pytest.raises(ScaleError, match="只能给非位置美学"):
        NewScale("x")
    with pytest.raises(ScaleError, match="只能给非位置美学"):
        new_scale("theta")


def test_new_scale_only_marks_layers_added_after_it() -> None:
    """`+ new_scale_colour()` 不碰已有图层，也不共享可变状态。"""
    base = two_series()
    after = base + new_scale_colour() + geom_line(aes(y="value", colour="value"))
    assert len(base.layers) == 1
    assert base.layers[0].scale_key == ""
    assert base.scale_key_history == []
    assert [layer.scale_key for layer in after.layers] == ["", "1"]
    assert after.scale_key_history == [(1, "colour")]
    # `new_scale` 之后再分叉：两个克隆各自记自己的代次，互不影响。
    other = base + new_scale_fill() + geom_area(aes(fill="group"))
    assert other.scale_key_history == [(1, "fill")]


def test_layer_scale_keys_resolve_per_aesthetic() -> None:
    """colour 与 fill 可以是不同代：中间插一次 new_scale_fill。"""
    plot = (
        two_series()
        + new_scale_colour()
        + geom_line(aes(y="value", colour="value"))
        + new_scale_fill()
        + geom_area(aes(fill="group"), stat="identity")
    )
    keys = [dict(layer_scale_keys(plot, layer)) for layer in plot.layers]
    assert keys == [{}, {"colour": "1"}, {"colour": "1", "fill": "2"}]
    # plot 级 mapping 继承出来的美学也按代次解析（`aes(colour=)` 写在 ggplot 上）。
    inherited = ggplot(
        to_column_table({"x": [1.0, 2.0], "g": ["a", "b"], "v": [1.0, 2.0]}),
        aes(x="x", colour="g"),
    )
    inherited = inherited + geom_line(aes(y="v")) + new_scale_colour() + geom_line(aes(y="v"))
    assert [dict(layer_scale_keys(inherited, layer)) for layer in inherited.layers] == [
        {},
        {"colour": "1"},
    ]


def test_default_path_is_byte_identical_when_new_scale_is_unused() -> None:
    """不调用 new_scale 时没有额外 key：标度集合与图层标记都是原路径。"""
    base = two_series()
    build = build_plot(base)
    assert base.layers[0].scale_key == ""
    assert dict(build.layers[0].scale_keys) == {}
    assert build.scales.scale_entries() == (("y", ""), ("colour", ""), ("x", ""))
    # 没有任何 `@代` 的内部键
    assert all("@" not in name for name in build.scales.aesthetics())


# ---------------------------------------------------------------------------
# 训练 / 映射
# ---------------------------------------------------------------------------


def test_two_colour_scales_train_separately() -> None:
    build = build_plot(two_colour_plot())
    primary, secondary = build.layers
    assert dict(primary.scale_keys) == {}
    assert dict(secondary.scale_keys) == {"colour": "1"}
    # 原路径是离散 hue，第二套按数值列解析成连续梯度：两套各自训练。
    assert build.scales.scale("colour") is not build.scales.scale("colour", "1")
    assert build.scales.scale("colour").discrete
    assert not build.scales.scale("colour", "1").discrete
    assert build.scales.levels("colour") == ("a", "b")
    # 映射结果来自各自的调色板：第一层只用 hue 色，第二层是连续梯度。
    assert set(primary.scaled.column("colour").values.tolist()) <= {
        "#F8766D",
        "#00BFC4",
    }
    assert secondary.scaled.column("colour").values.tolist()[0] != "#F8766D"


def test_explicit_scale_after_new_scale_targets_new_generation() -> None:
    plot = (
        two_series()
        + new_scale_colour()
        + scale_colour_gradient(low="#FFFFFF", high="#000000")
        + geom_line(aes(y="value", colour="value"))
    )
    assert sorted(plot.scales) == ["colour@1"]
    build = build_plot(plot)
    assert build.scales.scale("colour").discrete is True
    secondary = build.layers[1].scaled.column("colour").values.tolist()
    assert secondary[0] == "#FFFFFF"  # 0.1 = 数据最小值
    assert secondary[2] == "#000000"  # 0.9 = 数据最大值


def test_explicit_scale_before_new_scale_stays_primary() -> None:
    plot = two_series() + scale_colour_brewer(palette="Dark2") + new_scale_colour()
    plot = plot + geom_line(aes(y="value", colour="value"))
    assert sorted(plot.scales) == ["colour"]
    build = build_plot(plot)
    assert build.scales.levels("colour") == ("a", "b")
    assert build.scales.levels("colour", "1") == ()


def test_new_scale_before_first_layer_applies_to_that_layer() -> None:
    table = to_column_table({"x": [1.0, 2.0], "v": [1.0, 2.0]})
    plot = ggplot(table, aes(x="x")) + new_scale_colour() + geom_line(aes(y="v", colour="v"))
    build = build_plot(plot)
    assert build.layers[0].scale_keys["colour"] == "1"
    assert build.scales.scale("colour") is None
    assert build.scales.scale_entries() == (("y", ""), ("colour", "1"), ("x", ""))


def test_new_scale_fill_second_scale_and_keyed_manual_palette() -> None:
    plot = (
        ggplot(fill_table(), aes(x="x", y="y", fill="group"))
        + geom_area()
        + new_scale_fill()
        + scale_fill_brewer(palette="Set2")
        + geom_area(alpha=0.5)
    )
    assert sorted(plot.scales) == ["fill@1"]
    build = build_plot(plot)
    assert dict(build.layers[0].scale_keys) == {}
    assert dict(build.layers[1].scale_keys) == {"fill": "1"}
    primary = build.scales.scale("fill")
    secondary = build.scales.scale("fill", "1")
    assert primary is not secondary
    assert primary.colours(["a", "b"]) != secondary.colours(["a", "b"])


def test_build_layer_and_build_plot_agree() -> None:
    plot = two_colour_plot()
    layer_build = build_layer(plot, plot.layers[1], 1, ScaleSet(plot.scales))
    whole = build_plot(plot)
    assert dict(layer_build.scale_keys) == {"colour": "1"}
    np.testing.assert_array_equal(
        np.asarray(layer_build.scaled.column("colour").values),
        np.asarray(whole.layers[1].scaled.column("colour").values),
    )


# ---------------------------------------------------------------------------
# 图例：两代各自一张，不合并
# ---------------------------------------------------------------------------


def test_two_colour_guides_are_not_merged() -> None:
    guides_build = build_guides(build_plot(two_colour_plot()))
    assert [(item.scale_key, item.aesthetics, item.layers) for item in guides_build] == [
        ("", ("colour",), (0,)),
        ("1", ("colour",), (1,)),
    ]
    # 标题取各自那一代的第一条映射：group / value；一图例一色条。
    assert [item.title for item in guides_build] == ["group", "value"]
    assert [item.kind for item in guides_build] == ["legend", "colourbar"]


def test_two_identical_titles_still_render_two_guides() -> None:
    """标题（含 `labs(colour=)`）相同也必须两张：代次不同即不合并。"""
    plot = (
        ggplot(
            to_column_table(
                {
                    "x": [1.0, 2.0],
                    "g": ["a", "b"],
                    "g2": ["a", "b"],
                    "y": [1.0, 2.0],
                }
            ),
            aes(x="x"),
        )
        + geom_line(aes(y="y", colour="g"))
        + new_scale_colour()
        + geom_line(aes(y="y", colour="g2"))
        + guides(colour="legend")
    )
    built = build_guides(build_plot(plot))
    assert [item.scale_key for item in built] == ["", "1"]
    # 两套离散色阶的关键色不同（同一 hue 调色板按各自水平顺序出键），但标题
    # 都是 "g"（`guides` 只作用于原路径那一套，第二套仍按数据列名取标题）。
    assert [item.title for item in built] == ["g", "g2"]


def test_guides_none_and_scale_guide_apply_to_primary_only() -> None:
    plot = two_colour_plot() + guides(colour="none")
    built = build_guides(build_plot(plot))
    assert [item.scale_key for item in built] == ["1"]
    # 第二套可以用它自己的显式标度配 guide：`scale_colour_gradient(guide="none")`。
    plot = (
        two_series()
        + new_scale_colour()
        + scale_colour_gradient(guide="none")
        + geom_line(aes(y="value", colour="value"))
    )
    assert [item.scale_key for item in build_guides(build_plot(plot))] == [""]


def test_fill_and_colour_legends_from_different_generations() -> None:
    plot = (
        ggplot(fill_table(), aes(x="x", y="y"))
        + geom_area(aes(fill="group"))
        + new_scale_colour()
        + geom_line(aes(y="y", colour="y"))
    )
    built = build_guides(build_plot(plot))
    assert {(item.aesthetics[0], item.scale_key) for item in built} == {
        ("fill", ""),
        ("colour", "1"),
    }


def test_scale_key_is_internal_and_not_part_of_aes() -> None:
    """`scale_key` 只是内部标记：不进 mapping、不改 `aes()` 的列名。"""
    plot = two_colour_plot()
    assert tuple(plot.layers[1].mapping) == ("y", "colour")
    build = build_plot(plot)
    assert {"x", "colour"} <= set(build.layers[1].scaled.names)
    assert "scale_key" not in build.layers[1].scaled.names
    assert "scale_key" not in build.layers[1].data.names
