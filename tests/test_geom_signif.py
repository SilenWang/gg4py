"""SIL-1230 · B3-SIGNIF：`annotate_signif()` 的几何与 T1 自参考。

验收口径（计划 §6.9，SIL-1196 行 10 / 84）：

- **T1**：参考图用核心 `geom_segment` + `annotate()` 手写（3 段括号 + 1 条文字），
  与 `annotate_signif()` 的输出**逐字节相等**（SVG 与 IR 两路都比）；
- **括号端点 ≤ 0.1 pt**：把数据坐标按真实面板几何投到页面 pt，与 IR 里
  `segments` 缓冲的坐标逐点比；
- 符号映射（`*` / `**` / `***` / `ns` / `p = …`）由调用方传入：内核不按 p 改文案，
  同一个 label 换 p 得到同一张图；
- 不新增 IR 图元：一对比只有 3 条 `segments` + 1 个 `text`，节点种类不变。

面板几何取自 `build_plot()` + `plot_layout()`（与 `examples/sil1209/layout_label.py`
同一路数），所以断言量的是真实版面，不是假想坐标框。
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

import ggskia  # noqa: F401  （注册 ggsave 的 SVG/PNG 后端）
from ggcore import ir
from ggcore.build import build_plot
from ggcore.geom.scene import plot_layout, scene_from_plot
from ggcore.geom.signif import annotate_signif, signif_segments
from ggcore.io import ggsave
from ggcore.layer import Layer, LayerGroup
from ggcore.metrics.fallback import default_metrics
from ggcore.plot import (
    aes,
    annotate,
    geom_col,
    ggplot,
    scale_x_continuous,
    scale_y_continuous,
    theme_void,
)
from ggio.frame import to_column_table

SIZE_IN = (4.0, 3.0)
XLIM = (0.0, 4.0)
YLIM = (0.0, 5.0)
#: `annotate_signif()` 的默认线 / 字属性：T1 参考图必须逐项复现。
DEFAULT_SEGMENT = {
    "colour": "black",
    "linewidth": 0.5,
    "linetype": 1,
    "alpha": 1.0,
}
DEFAULT_TEXT = {
    "colour": "black",
    "size": 3.87,
    "family": "",
    "fontface": 1,
    "hjust": 0.5,
    "vjust": 0.0,
    "angle": 0.0,
    "alpha": 1.0,
}


def _base() -> ggplot:
    data = to_column_table({"x": [1.0, 2.0, 3.0], "y": [1.0, 2.0, 1.5]})
    return (
        ggplot(data, aes(x="x", y="y"))
        + geom_col()
        + scale_x_continuous(limits=XLIM, expand=(0, 0))
        + scale_y_continuous(limits=YLIM, expand=(0, 0))
        + theme_void()
    )


def _reference_layers(
    x1: float,
    x2: float,
    y: float,
    label: str,
    *,
    height: float = 0.1,
    text_offset: float = 0.0,
) -> tuple[Layer, Layer]:
    """核心 `geom_segment` + `annotate()` 手写的参考（T1 的「上游」）。"""
    segments = signif_segments(x1, x2, y, height)
    xs, ys, xends, yends = zip(*segments, strict=True)
    bracket = annotate(
        "segment",
        x=list(xs),
        y=list(ys),
        xend=list(xends),
        yend=list(yends),
        **DEFAULT_SEGMENT,
    )
    text = annotate(
        "text",
        x=(x1 + x2) / 2.0,
        y=segments[1][1] + text_offset,
        label=label,
        **DEFAULT_TEXT,
    )
    return bracket, text


def _nodes(scene: ir.Scene, kind: ir.NodeKind) -> list[ir.Node]:
    return [node for node in ir.walk(scene.root) if node.kind is kind]


def _panel_geometry(
    plot: ggplot,
) -> tuple[tuple[float, float], tuple[float, float], object]:
    """`(x_range, y_range, panel_box)`：真实版面（cm，y 向上）。

    IR 原语挂在 `panel-1` 视口里，坐标是**面板局部** pt；视口 `transform` 才把它
    挪到版面位置。所以下面只乘面板宽高，不加 `box.x_cm` / `box.y_cm`。
    """
    build = build_plot(plot)
    layout = plot_layout(
        build, width_in=SIZE_IN[0], height_in=SIZE_IN[1], metrics=default_metrics()
    )
    panel = build.panels[0]
    return (
        tuple(panel.panel_params.x_range),
        tuple(panel.panel_params.y_range),
        layout.panel_boxes[panel.panel],
    )


def _data_to_pt(
    x: float, y: float, geometry: tuple[tuple[float, float], tuple[float, float], object]
) -> tuple[float, float]:
    """数据坐标 → 面板局部 pt（y 向下，与 IR 同向）。"""
    x_range, y_range, box = geometry
    npc_x = (x - x_range[0]) / (x_range[1] - x_range[0])
    npc_y = (y - y_range[0]) / (y_range[1] - y_range[0])
    pt_per_cm = 72.0 / 2.54
    return (npc_x * box.width_cm * pt_per_cm, (1.0 - npc_y) * box.height_cm * pt_per_cm)


# ---------------------------------------------------------------------------
# T1：与核心 geom_segment + annotate 写出来的参考逐字节相等
# ---------------------------------------------------------------------------


def test_t1_svg_is_byte_identical_to_core_annotate_reference(tmp_path: Path) -> None:
    helper = _base() + annotate_signif(1, 2, 3.2, 0.0004, "***", height=0.5)
    bracket, text = _reference_layers(1, 2, 3.2, "***", height=0.5)
    reference = _base() + bracket + text

    first = ggsave(helper, tmp_path / "helper.svg", width=SIZE_IN[0], height=SIZE_IN[1])
    second = ggsave(reference, tmp_path / "reference.svg", width=SIZE_IN[0], height=SIZE_IN[1])
    assert first.path.read_bytes() == second.path.read_bytes()


def test_t1_ir_is_byte_identical_to_core_annotate_reference() -> None:
    helper = _base() + annotate_signif(1, 3, 3.0, 0.02, "p = 0.02", height=0.4, text_offset=0.05)
    bracket, text = _reference_layers(1, 3, 3.0, "p = 0.02", height=0.4, text_offset=0.05)
    reference = _base() + bracket + text

    assert ir.encode(
        scene_from_plot(
            helper, width_in=SIZE_IN[0], height_in=SIZE_IN[1], metrics=default_metrics()
        )
    ) == ir.encode(
        scene_from_plot(
            reference, width_in=SIZE_IN[0], height_in=SIZE_IN[1], metrics=default_metrics()
        )
    )


def test_t1_three_brackets_keep_layer_order(tmp_path: Path) -> None:
    calls = [
        (1, 2, 2.6, "***", 0.4),
        (2, 3, 3.0, "ns", 0.4),
        (1, 3, 3.8, "*", 0.5),
    ]
    helper = _base()
    reference = _base()
    for x1, x2, y, label, height in calls:
        helper = helper + annotate_signif(x1, x2, y, 0.01, label, height=height)
        bracket, text = _reference_layers(x1, x2, y, label, height=height)
        reference = reference + bracket + text

    first = ggsave(helper, tmp_path / "helper.svg", width=SIZE_IN[0], height=SIZE_IN[1])
    second = ggsave(reference, tmp_path / "reference.svg", width=SIZE_IN[0], height=SIZE_IN[1])
    assert first.path.read_bytes() == second.path.read_bytes()


# ---------------------------------------------------------------------------
# 几何：括号端点 ≤ 0.1 pt
# ---------------------------------------------------------------------------


def test_bracket_endpoints_are_within_tolerance_of_panel_geometry() -> None:
    cases = [
        (1, 2, 3.2, 0.5, 0.0),
        (1, 3, 2.4, 0.8, 0.1),
        (2, 1, 1.0, 0.25, 0.0),  # 反向：x1 > x2，括号朝向不变、宽度取绝对值
    ]
    for x1, x2, y, height, offset in cases:
        plot = _base() + annotate_signif(x1, x2, y, 0.05, "ns", height=height, text_offset=offset)
        geometry = _panel_geometry(plot)
        scene = scene_from_plot(
            plot, width_in=SIZE_IN[0], height_in=SIZE_IN[1], metrics=default_metrics()
        )
        nodes = _nodes(scene, ir.NodeKind.SEGMENTS)
        assert len(nodes) == 1
        actual = np.asarray(nodes[0].bufs["segments"], dtype=np.float64)
        expected = np.asarray(
            [
                (*_data_to_pt(x, y, geometry), *_data_to_pt(xend, yend, geometry))
                for x, y, xend, yend in signif_segments(x1, x2, y, height)
            ],
            dtype=np.float64,
        )
        deviation = float(np.abs(actual - expected).max())
        print(f"括号端点偏差 x1={x1} x2={x2} y={y} height={height}: {deviation:.6f} pt")
        assert deviation <= 0.1, (x1, x2, y, height, deviation)

        text = _nodes(scene, ir.NodeKind.TEXT)[0]
        text_pos = np.asarray(text.bufs["pos"], dtype=np.float64)[0]
        expected_text = np.asarray(
            _data_to_pt((x1 + x2) / 2.0, y + height + offset, geometry), dtype=np.float64
        )
        assert text.texts == ("ns",)
        assert float(np.abs(text_pos - expected_text).max()) <= 0.1


def test_bracket_has_three_segments_left_bar_right() -> None:
    assert signif_segments(1.0, 3.0, 2.0, 0.5) == (
        (1.0, 2.0, 1.0, 2.5),
        (1.0, 2.5, 3.0, 2.5),
        (3.0, 2.5, 3.0, 2.0),
    )


# ---------------------------------------------------------------------------
# 语义：p 只记录、符号映射由调用方传入
# ---------------------------------------------------------------------------


def test_p_is_recorded_but_does_not_change_the_drawing(tmp_path: Path) -> None:
    thin_group = annotate_signif(1, 2, 3.0, 0.0001, "**", height=0.4)
    fat_group = annotate_signif(1, 2, 3.0, 0.9, "**", height=0.4)
    assert thin_group.meta["p"] == pytest.approx(0.0001)
    assert fat_group.meta["p"] == pytest.approx(0.9)

    thin = _base() + thin_group
    fat = _base() + fat_group
    first = ggsave(thin, tmp_path / "thin.svg", width=SIZE_IN[0], height=SIZE_IN[1])
    second = ggsave(fat, tmp_path / "fat.svg", width=SIZE_IN[0], height=SIZE_IN[1])
    assert first.path.read_bytes() == second.path.read_bytes()


def test_labels_are_caller_supplied() -> None:
    plot = (
        _base()
        + annotate_signif(1, 2, 3.0, 0.04, "*", height=0.3)
        + annotate_signif(2, 3, 3.5, 0.0001, "***", height=0.3)
        + annotate_signif(1, 3, 4.0, 0.2, "p = 0.2", height=0.3)
    )
    scene = scene_from_plot(
        plot, width_in=SIZE_IN[0], height_in=SIZE_IN[1], metrics=default_metrics()
    )
    labels = [text for node in _nodes(scene, ir.NodeKind.TEXT) for text in node.texts]
    assert labels == ["*", "***", "p = 0.2"]


def test_bracket_only_emits_existing_ir_primitives() -> None:
    plot = _base() + annotate_signif(1, 2, 3.0, 0.01, "***", height=0.4)
    scene = scene_from_plot(
        plot, width_in=SIZE_IN[0], height_in=SIZE_IN[1], metrics=default_metrics()
    )
    kinds = {node.kind for node in ir.walk(scene.root)}
    assert ir.NodeKind.SEGMENTS in kinds
    assert ir.NodeKind.TEXT in kinds
    # 对比两例：除了柱子（rect）与括号/文字，没有第三种图元。
    assert kinds <= {ir.NodeKind.VIEWPORT, ir.NodeKind.RECT, ir.NodeKind.SEGMENTS, ir.NodeKind.TEXT}


# ---------------------------------------------------------------------------
# 参数校验与容器语义
# ---------------------------------------------------------------------------


def test_invalid_arguments_are_rejected() -> None:
    with pytest.raises(ValueError, match="x1 / x2"):
        annotate_signif(1, 1, 3.0, 0.01, "ns")
    with pytest.raises(ValueError, match="height"):
        annotate_signif(1, 2, 3.0, 0.01, "ns", height=0.0)
    with pytest.raises(ValueError, match=r"0\.\.1"):
        annotate_signif(1, 2, 3.0, 1.5, "ns")
    with pytest.raises(TypeError, match="label"):
        annotate_signif(1, 2, 3.0, 0.01, "")
    with pytest.raises(TypeError, match="数值"):
        annotate_signif(1, 2, "3.0", 0.01, "ns")
    assert annotate_signif(1, 2, 3.0, 0.01, "ns", color="red").layers[0].params["colour"] == "red"


def test_layer_group_appends_layers_in_order() -> None:
    group = annotate_signif(1, 2, 3.0, 0.01, "***", height=0.4)
    assert isinstance(group, LayerGroup)
    assert [layer.geom.name for layer in group.layers] == ["segment", "text"]

    by_group = _base() + group
    by_hand = _base() + group.layers[0] + group.layers[1]
    assert [layer.geom.name for layer in by_group.layers] == [
        layer.geom.name for layer in by_hand.layers
    ]
    assert by_group.layers[-2:] == by_hand.layers[-2:]


def test_layer_group_is_immutable() -> None:
    group = annotate_signif(1, 2, 3.0, 0.01, "***", height=0.4)
    with pytest.raises(TypeError):
        group.meta["p"] = 0.5  # type: ignore[index]
    with pytest.raises(TypeError):
        LayerGroup(("not-a-layer",))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="不能为空"):
        LayerGroup(())
