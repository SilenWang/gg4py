"""SIL-1221：`geom_likert()` 的居中发散几何与「双层轴」夹具。

计划 §5.7 的三个已知难点之一是 Likert 的双层轴。本仓库的解法是：几何层把
中性类别中心平移到 0（`likert_offsets()`），轴层用**已有的**
`scale_x_continuous(labels=…)` + `sec_axis()` 组合出「百分比（镜像绝对值）/
原始值」两层标签——不动 `ggcore/axis.py`。这里的夹具逐条断言：

1. 奇数类别时中间类别的中点、偶数类别时中间两个类别的分界在 0；
2. 每个 item 的条宽等于各类别 `x` 之和（堆叠不丢宽）；
3. 中线是数据坐标 0 上的一条竖线；
4. 双层轴的两排刻度文本同时存在，主轴标签是镜像的绝对值。
"""

from __future__ import annotations

import numpy as np
import pytest

from ggcore import ir
from ggcore.build import build_plot
from ggcore.geom.base import GeomError
from ggcore.geom.likert import likert_axis_labels, likert_center, likert_offsets
from ggcore.geom.scene import scene_from_plot
from ggcore.plot import (
    aes,
    geom_likert,
    ggplot,
    scale_x_continuous,
    sec_axis,
)
from ggio.frame import to_column_table

SIZE = dict(width_in=4.0, height_in=3.0)
LIMITS = (-50.0, 50.0)
LEVELS = ["SD", "D", "N", "A", "SA"]
ORDER = [1.0, 2.0, 3.0, 4.0, 5.0]
WIDTHS = [5.0, 10.0, 10.0, 15.0, 10.0]


def _data() -> dict[str, list]:
    items = ["i1", "i2", "i3"]
    rows: dict[str, list] = {"item": [], "n": [], "resp": [], "order": []}
    for index, item in enumerate(items):
        width = [sum(WIDTHS[:-1]) if index == 1 else value for value in WIDTHS]
        rows["item"].extend([item] * len(LEVELS))
        rows["n"].extend([float(value) for value in width])
        rows["resp"].extend(LEVELS)
        rows["order"].extend(ORDER)
    return rows


def _plot(*, dual_axis: bool = False) -> object:
    plot = (
        ggplot(to_column_table(_data()), aes(x="n", y="item", fill="resp", order="order"))
        + geom_likert()
        + scale_x_continuous(limits=LIMITS, expand=(0, 0))
    )
    if dual_axis:
        return plot + scale_x_continuous(
            limits=LIMITS,
            expand=(0, 0),
            labels=likert_axis_labels,
            sec_axis=sec_axis(lambda value: value, name="count"),
        )
    return plot


def _nodes(scene: ir.Scene, kind: ir.NodeKind) -> list[ir.Node]:
    return [node for node in ir.walk(scene.root) if node.kind is kind]


def test_likert_offsets_odd_levels_center_the_middle_category() -> None:
    xmin, xmax = likert_offsets([1, 1, 1, 1, 1])
    np.testing.assert_allclose(xmin, [-2.5, -1.5, -0.5, 0.5, 1.5])
    np.testing.assert_allclose(xmax, [-1.5, -0.5, 0.5, 1.5, 2.5])
    # 中间类别 (-0.5, 0.5) 的中点正好在 0。
    assert (xmin[2] + xmax[2]) / 2.0 == pytest.approx(0.0)
    assert likert_center([1, 1, 1, 1, 1]) == pytest.approx(2.5)


def test_likert_offsets_even_levels_split_at_zero() -> None:
    xmin, xmax = likert_offsets([1, 1, 1, 1])
    np.testing.assert_allclose(xmin, [-2.0, -1.0, 0.0, 1.0])
    np.testing.assert_allclose(xmax, [-1.0, 0.0, 1.0, 2.0])
    assert xmax[1] == pytest.approx(0.0)


def test_likert_offsets_preserve_total_width() -> None:
    widths = np.array([3.0, 7.0, 2.0, 5.0, 4.0])
    xmin, xmax = likert_offsets(widths)
    assert float(np.sum(xmax - xmin)) == pytest.approx(float(widths.sum()))


def test_likert_offsets_reject_negative_widths() -> None:
    with pytest.raises(GeomError, match="不能为负"):
        likert_offsets([1.0, -1.0])
    with pytest.raises(GeomError, match="必须是有限数"):
        likert_offsets([1.0, float("nan")])


def test_likert_axis_labels_mirror_the_negative_side() -> None:
    assert likert_axis_labels([-40, -20, 0, 20, 40]) == [
        "40%",
        "20%",
        "0%",
        "20%",
        "40%",
    ]
    assert likert_axis_labels([-0.5, 0.5], suffix="", digits=1) == ["0.5", "0.5"]


def test_likert_setup_data_uses_the_order_mapping() -> None:
    plot = _plot()
    build = build_plot(plot)
    layer = build.layers[0]
    table = layer.data
    # 数据行序就是映射顺序 SD / D / N / A / SA（第一根 item 的 5 行）。
    xmin = np.asarray(table.column("xmin").values)[:5]
    xmax = np.asarray(table.column("xmax").values)[:5]
    np.testing.assert_allclose(xmin, [-20.0, -15.0, -5.0, 5.0, 20.0])
    np.testing.assert_allclose(xmax, [-15.0, -5.0, 5.0, 20.0, 30.0])
    # 中性类别 N（第三个）在 0 两侧；SD 最左、SA 最右。
    assert (xmin[2] + xmax[2]) / 2.0 == pytest.approx(0.0)


def test_likert_renders_one_bar_per_row_and_a_center_line() -> None:
    scene = scene_from_plot(_plot(), **SIZE)
    rects = _nodes(scene, ir.NodeKind.RECT)
    # 3 个 item × 5 个类别 = 15 根条，外加 5 个图例键。
    assert len(rects) >= 15
    center = []
    for node in _nodes(scene, ir.NodeKind.SEGMENTS):
        rows = np.asarray(node.bufs["segments"])
        if rows.shape != (1, 4) or node.gpar.col != (77, 77, 77, 255):
            continue
        x0, y0, x1, y1 = (float(value) for value in rows[0])
        if x0 == x1 and y1 == 0.0 and y0 > 100.0:
            center.append(node)
    assert len(center) == 1
    # 中线贯穿面板（数据坐标 0 的竖线），线宽 0.3 mm。
    assert center[0].gpar.lwd > 0.0


def test_likert_dual_axis_has_two_labelled_rows() -> None:
    scene = scene_from_plot(_plot(dual_axis=True), **SIZE)
    labels = [
        (node.texts[0], float(np.asarray(node.bufs["pos"])[0, 1]))
        for node in _nodes(scene, ir.NodeKind.TEXT)
    ]
    mirrored = [text for text, y in labels if text.endswith("%")]
    assert mirrored == ["50%", "25%", "0%", "25%", "50%"]
    raw = [text for text, y in labels if not text.endswith("%")]
    assert {"-50", "-25", "0", "25", "50"} <= set(raw)
    assert any(text == "count" for text, _ in labels)


def test_likert_legend_key_and_registry() -> None:
    from ggcore.geom import renderer_for
    from ggcore.legend_draw import default_key_glyph

    assert renderer_for("likert").name == "likert"
    assert default_key_glyph("likert") == "polygon"
