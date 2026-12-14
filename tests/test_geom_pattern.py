"""SIL-1234：图案填充的三个 geom（`geom_bar_pattern` / `geom_area_pattern` /
`geom_tile_pattern`）。

计划 §6.13 的验收口径逐条落在本文件：

- pattern 的 **tile 尺寸 / 原点 / 内容 bbox ≤ 0.1 pt**（`test_*_tile_*`）；
- 图案内容按**整层 bbox** 摆（R `grid::pattern()` 的口径，SIL-833），一层里
  每根柱共用同一份内容与同一个 tile 原点；
- `pattern = "gradient"` 不落 `TilePattern`（IR 的 pattern 内容只收纯色），
  映射成自下而上的 `LinearGradient`——这是源站行 23 的唯一路径；
- `pattern = "none"` 退回底色纯色。

`patternTransform` 的跨渲染腿相位差（`docs/notes/ir.md` §6.1）在本实现里**不
会产生可见差**：tile 周期就是被填充层的 bbox，图案内容也只铺满这一个 tile，
形状全部落在首个 tile 内；渲染器往窗外重复的部分都被形状裁剪掉了。测试因此
断言「首个 tile 的尺寸 / 原点」而不是逐 tile 位置。
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from ggcore import ir
from ggcore.fills import TilePatternSpec
from ggcore.geom.base import GeomError
from ggcore.geom.pattern import (
    PatternOptions,
    pattern_content,
    pattern_fills,
    pattern_spec,
    stripe_segments,
)
from ggcore.plot import (
    aes,
    geom_area_pattern,
    geom_bar_pattern,
    geom_tile_pattern,
    ggplot,
    theme_void,
)
from ggcore.plotspec import build_scene
from ggio.frame import to_column_table

BOX = (10.0, 20.0, 110.0, 220.0)  # 100 × 200 pt
TOL = 0.1


def _table(rows: dict[str, list]) -> object:
    return to_column_table(rows)


def _pattern_nodes(scene: ir.Scene) -> list[ir.Node]:
    nodes: list[ir.Node] = []
    for node in ir.walk(scene.root):
        fill = getattr(node.gpar, "fill", None)
        if isinstance(fill, ir.TilePattern):
            nodes.append(node)
    return nodes


def _scene(plot: object, size: tuple[float, float] = (4.0, 3.0)) -> ir.Scene:
    return build_scene({"plot": plot, "size": list(size)})


# ---------------------------------------------------------------------------
# 写方：tile 尺寸 / 原点 / 内容 bbox
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["stripe", "crosshatch", "circle"])
def test_tile_covers_the_layer_bbox_exactly(kind: str) -> None:
    """tile = 被填充层的 bbox：尺寸与原点都在 0.1 pt 内等于 bbox。"""
    fill = pattern_spec(PatternOptions(kind=kind, fill="white", motif="black"))
    assert isinstance(fill, TilePatternSpec)
    pattern = fill.resolve(BOX)
    width, height = BOX[2] - BOX[0], BOX[3] - BOX[1]
    assert pattern.size == pytest.approx((width, height), abs=TOL)
    assert pattern.origin == pytest.approx((BOX[0], BOX[1]), abs=TOL)
    assert pattern.extend is ir.Extend.REPEAT
    # 内容的首个节点是铺满 bbox 的底色（R pattern() 的 pattern_fill 背景）。
    background = pattern.content[0]
    assert background.kind is ir.NodeKind.RECT
    assert background.bufs["rect"].tolist()[0] == pytest.approx(list(BOX), abs=TOL)


def test_content_bbox_is_the_layer_bbox_for_every_pattern() -> None:
    """所有图案内容都落在 bbox 内，且内容的最小外接矩形覆盖整层。"""
    for kind in ("stripe", "crosshatch", "circle"):
        nodes = pattern_content(BOX, PatternOptions(kind=kind, fill="white", motif="black"))
        assert nodes, kind
        xs: list[float] = []
        ys: list[float] = []
        for node in nodes:
            kind_name = node.kind.value
            if kind_name == "rect":
                rows = node.bufs["rect"].tolist()
                xs.extend(row[0] for row in rows)
                xs.extend(row[2] for row in rows)
                ys.extend(row[1] for row in rows)
                ys.extend(row[3] for row in rows)
            elif kind_name == "segments":
                rows = node.bufs["segments"].tolist()
                xs.extend(row[0] for row in rows)
                xs.extend(row[2] for row in rows)
                ys.extend(row[1] for row in rows)
                ys.extend(row[3] for row in rows)
            elif kind_name == "circle":
                rows = node.bufs["circle"].tolist()
                xs.extend(row[0] - row[2] for row in rows)
                xs.extend(row[0] + row[2] for row in rows)
                ys.extend(row[1] - row[2] for row in rows)
                ys.extend(row[1] + row[2] for row in rows)
        assert min(xs) >= BOX[0] - TOL
        assert max(xs) <= BOX[2] + TOL
        assert min(ys) >= BOX[1] - TOL
        assert max(ys) <= BOX[3] + TOL
        # 底色矩形本身必须与 bbox 重合（≤0.1 pt）。
        assert nodes[0].bufs["rect"].tolist()[0] == pytest.approx(list(BOX), abs=TOL)


def test_stripe_spacing_and_density_follow_the_snpc_unit() -> None:
    """条纹周期 = `pattern_spacing × min(bbox 宽, 高)`，带宽 = `density × 周期`。"""
    spacing, density, angle = 0.05, 0.2, 30.0
    period = spacing * min(BOX[2] - BOX[0], BOX[3] - BOX[1])  # 100 × 0.05 = 5 pt
    rows = stripe_segments(BOX, spacing=period, angle=angle, density=density)
    assert len(rows) > 4
    # 相邻两条带的法向间距 = period（带中心过 bbox 中心，按整数周期对称铺）。
    radians = math.radians(angle)
    normal = np.array([math.sin(radians), math.cos(radians)])
    middles = np.array([[(row[0] + row[2]) / 2, (row[1] + row[3]) / 2] for row in rows])
    offsets = middles @ normal
    gaps = np.diff(np.sort(offsets))
    assert gaps == pytest.approx(period, abs=1e-9)
    nodes = pattern_content(
        BOX,
        PatternOptions(
            kind="stripe",
            fill="white",
            motif="black",
            spacing=spacing,
            density=density,
            angle=angle,
        ),
    )
    segments = [node for node in nodes if node.kind is ir.NodeKind.SEGMENTS]
    assert len(segments) == 1
    # 带宽 = density × 周期（IR 的 lwd 单位是 pt）。
    assert segments[0].gpar.lwd == pytest.approx(density * period, abs=TOL)


def test_crosshatch_adds_a_perpendicular_set() -> None:
    rows = stripe_segments(BOX, spacing=10.0, angle=30.0, density=0.2)
    perpendicular = stripe_segments(BOX, spacing=10.0, angle=120.0, density=0.2)
    first = np.array([rows[0][2] - rows[0][0], rows[0][3] - rows[0][1]])
    second = np.array(
        [perpendicular[0][2] - perpendicular[0][0], perpendicular[0][3] - perpendicular[0][1]]
    )
    first /= np.linalg.norm(first)
    second /= np.linalg.norm(second)
    assert abs(float(first @ second)) < 1e-9  # 正交


def test_circle_radius_is_area_faithful() -> None:
    spacing, density = 0.05, 0.5
    period = spacing * min(BOX[2] - BOX[0], BOX[3] - BOX[1])
    nodes = pattern_content(
        BOX,
        PatternOptions(
            kind="circle", fill="white", motif="black", spacing=spacing, density=density
        ),
    )
    circles = [node for node in nodes if node.kind is ir.NodeKind.CIRCLE]
    assert circles
    radius = circles[0].bufs["circle"].tolist()[0][2]
    expected = 0.5 * period * math.sqrt(density / math.pi)
    assert radius == pytest.approx(expected, abs=1e-6)


def test_gradient_is_a_linear_gradient_not_a_tile_pattern() -> None:
    fill = pattern_spec(
        PatternOptions(kind="gradient", fill="#00000000", motif="white", fill2="#4169E1")
    )
    assert fill is not None
    assert isinstance(fill.resolve(BOX), ir.LinearGradient)
    # 自下而上：npc y=0（底边）是 pattern_fill，y=1（顶边）是 pattern_fill2。
    fill = fill.resolve(BOX)
    assert fill.start == pytest.approx((60.0, 220.0))
    assert fill.end == pytest.approx((60.0, 20.0))
    assert fill.stops[0].colour == (255, 255, 255, 255)
    assert fill.stops[-1].colour == (65, 105, 225, 255)


def test_unknown_pattern_type_is_rejected() -> None:
    with pytest.raises(GeomError, match="pattern 不认识"):
        pattern_spec(PatternOptions(kind="plasma"))


# ---------------------------------------------------------------------------
# 端到端：三个 geom 都落到 IR 的 TilePattern
# ---------------------------------------------------------------------------


def test_bar_pattern_layer_shares_one_tile_and_one_content() -> None:
    data = _table({"x": ["a", "b", "c"], "y": [3.0, 5.0, 2.0]})
    plot = (
        ggplot(data, aes(x="x", y="y"))
        + geom_bar_pattern(pattern="stripe", pattern_fill="black", fill="white")
        + theme_void()
    )
    nodes = _pattern_nodes(_scene(plot))
    assert len(nodes) == 3
    patterns = [node.gpar.fill for node in nodes]
    # 一层一根柱一个 rect 节点，三根柱共用同一份 tile 几何。
    assert all(isinstance(item, ir.TilePattern) for item in patterns)
    first = patterns[0]
    assert all(item.size == first.size for item in patterns)
    assert all(item.origin == first.origin for item in patterns)
    assert all(len(item.content) == len(first.content) for item in patterns)
    rects = np.array([node.bufs["rect"].tolist()[0] for node in nodes])
    union = (
        float(rects[:, 0].min()),
        float(rects[:, 1].min()),
        float(rects[:, 2].max()),
        float(rects[:, 3].max()),
    )
    assert first.size == pytest.approx((union[2] - union[0], union[3] - union[1]), abs=TOL)
    assert first.origin == pytest.approx((union[0], union[1]), abs=TOL)


def test_area_pattern_gradient_matches_the_source_example() -> None:
    """行 23：`geom_area_pattern(pattern="gradient", pattern_fill=white, pattern_fill2=red)`。"""
    data = _table({"x": [1.0, 2.0, 3.0, 4.0, 5.0], "y": [95.0, 122.0, 118.0, 140.0, 151.0]})
    plot = (
        ggplot(data, aes(x="x", y="y"))
        + geom_area_pattern(pattern="gradient", pattern_fill="white", pattern_fill2="red")
        + theme_void()
    )
    gradients = []
    for node in ir.walk(_scene(plot).root):
        fill = getattr(node.gpar, "fill", None)
        if isinstance(fill, ir.LinearGradient):
            gradients.append(fill)
    assert gradients
    assert gradients[0].stops[0].colour == (255, 255, 255, 255)
    assert gradients[0].stops[-1].colour == (255, 0, 0, 255)


def test_tile_pattern_uses_the_tile_geometry() -> None:
    data = _table({"x": [0.25, 0.5, 0.75], "y": [0.25, 0.5, 0.75]})
    plot = (
        ggplot(data, aes(x="x", y="y"))
        + geom_tile_pattern(
            pattern="circle", pattern_fill="black", fill="white", width=0.2, height=0.2
        )
        + theme_void()
    )
    nodes = _pattern_nodes(_scene(plot))
    assert len(nodes) == 3
    circles = [item for item in nodes[0].gpar.fill.content if item.kind is ir.NodeKind.CIRCLE]
    assert circles


def test_none_pattern_falls_back_to_the_background_colour() -> None:
    data = _table({"x": ["a", "b"], "y": [1.0, 2.0]})
    fills = pattern_fills(
        _table({"x": ["a", "b"], "fill": ["white", "white"], "pattern": ["none", "none"]}),
        {},
    )
    from ggcore.grobs import parse_colour

    assert all(parse_colour(item) == parse_colour("white") for item in fills)
    plot = (
        ggplot(data, aes(x="x", y="y"))
        + geom_bar_pattern(pattern="none", fill="steelblue")
        + theme_void()
    )
    nodes = _pattern_nodes(_scene(plot))
    assert nodes == []
