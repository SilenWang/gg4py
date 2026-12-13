"""图案填充 geom（SIL-1234 / 计划 §6.13）：`geom_bar_pattern` / `geom_area_pattern` /
`geom_tile_pattern`。

对标 `ggpattern` 1.3.x 的三个 Region geom（本仓库只做**几何图案**，图片 / magick /
plasma 等数组图案不在这一版）。填充本体**直接复用** `ggcore.fills` 的
`TilePatternSpec`：图案不是新 IR 类型，`TilePattern` 的 tile 尺寸 / 原点 /
内容 bbox 口径与 SIL-751 / SIL-833 完全一致，两个渲染器不用改。

图案内容的坐标系：R `grid::pattern()` 的内容按**被填充 grob 的 bbox** 折 npc，
所有 tile 共用同一份内容（SIL-833）。这里把一整层当成一个 tile 窗口
（`width = height = 1 npc`、锚点中心），内容直接按 bbox 的 pt 坐标摆满整层：
于是「矩形被图案裁剪」这件事由渲染器的 `<pattern>` 裁剪完成，与 R 逐 polygon
裁剪的视觉效果等价，而且相位只由 bbox 决定，跨渲染腿没有逐 tile 累积误差
（`docs/notes/ir.md` §6.1 记的 resvg / Chromium 相位差按容差断言）。

参数与 `ggpattern` 对齐（`R/geom-bar-pattern.R` 的 `default_aes`）：

| 美学 | 缺省 | 说明 |
| --- | --- | --- |
| `pattern` | `"stripe"` | 图案类型：`stripe` / `crosshatch` / `circle` / `gradient` / `none` |
| `pattern_fill` | `"grey80"` | 图案主体颜色（条纹 / 圆 / 渐变起点） |
| `pattern_fill2` | `"#4169E1"` | `crosshatch` 的第二组线 / `gradient` 的终点色 |
| `pattern_colour` | `"grey20"` | 描边颜色（圆的边） |
| `pattern_angle` | `30` | 条纹旋转角（度，逆时针，R 口径） |
| `pattern_density` | `0.2` | 图案占面积的比例（0..1） |
| `pattern_spacing` | `0.05` | 重复间距（snpc：bbox 短边的比例） |
| `pattern_linewidth` | `0.5` | 描边线宽（mm） |
| `pattern_linetype` | `1` | 描边线型 |
| `pattern_alpha` | `NA` | 图案自身的 alpha（与图层 `alpha` 相乘的是后者，本列只折进图案颜色） |

`pattern = "gradient"` 是唯一不走 `TilePattern` 的分支：IR 的
`pattern.content` 只收纯色（`nodes.py` 的 `TilePattern` 校验），R 的
`gradient` 图案在网格里是「pattern 内容塞一层 linearGradient」，本仓库没有这条
嵌套。语义等价映射成 `LinearGradientSpec`（从下到上 `pattern_fill` →
`pattern_fill2`），被填充面的裁剪相同；这一条在
`docs/notes/sil1209-examples.md` 记档，不扩 IR。

与 ggpattern 的两处**有意差异**（不打算修）：

1. 图例 key 仍是纯色块（`draw_key_polygon` 不认识图案）。图案映射到美学时图例
   只能表达「哪一组」，不能表达纹理本身；
2. `pattern_spacing` 的 snpc 分母是**整层 bbox 的短边**（R 是每个 grob 的
   bbox）；一层一个 bbox 是本仓库 `TilePattern` 的既有口径（SIL-833），不在这
   一版拆成逐元素。
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

from ggcore import ir
from ggcore.data import ColumnTable
from ggcore.fills import (
    Box,
    FillSpec,
    linear_gradient,
    pattern_circle,
    pattern_rect,
    tile_pattern,
)
from ggcore.geom.bar import AreaRenderer, BarRenderer
from ggcore.geom.base import (
    POINT_PER_MM,
    GeomError,
    alpha_colour,
    table_values,
)
from ggcore.geom.rect import TileRenderer
from ggcore.viewport import NA

__all__ = [
    "PATTERN_DEFAULTS",
    "PATTERN_TYPES",
    "PatternAreaRenderer",
    "PatternBarRenderer",
    "PatternOptions",
    "PatternTileRenderer",
    "pattern_content",
    "pattern_fills",
    "pattern_spec",
    "stripe_segments",
]

#: 支持为几何图案的类型。`gradient` 见模块头（走 LinearGradient，不是 tile）。
PATTERN_TYPES: tuple[str, ...] = ("circle", "crosshatch", "gradient", "none", "stripe")

#: `ggpattern::GeomBarPattern$default_aes` 的静态值（与 `registry._PATTERN_DEFAULTS` 同源；
#: 这里放一份是为了让裸用 `PatternBarRenderer` 的单元测试也有缺省）。
PATTERN_DEFAULTS: dict[str, Any] = {
    "pattern": "stripe",
    "pattern_fill": "grey80",
    "pattern_fill2": "#4169E1",
    "pattern_colour": "grey20",
    "pattern_angle": 30.0,
    "pattern_density": 0.2,
    "pattern_spacing": 0.05,
    "pattern_linewidth": 0.5,
    "pattern_linetype": 1,
    "pattern_alpha": None,
}


@dataclass(frozen=True)
class PatternOptions:
    """一行的图案参数（逐行可映射；缺省值见 :data:`PATTERN_DEFAULTS`）。"""

    kind: str = "stripe"
    #: 底色（图层的 `fill` 美学）；图案主体用 :attr:`motif`（`pattern_fill`）。
    fill: Any = "grey35"
    motif: Any = "grey80"
    fill2: Any = "#4169E1"
    colour: Any = "grey20"
    angle: float = 30.0
    density: float = 0.2
    spacing: float = 0.05
    linewidth: float = 0.5
    linetype: Any = 1
    alpha: float | None = None


def _paint(value: Any) -> Any:
    """`NA` / `None` / `"transparent"` → 全透明黑（IR 的渐变 / 节点颜色要具体值）。"""
    if value is None or value is NA:
        return (0, 0, 0, 0)
    if isinstance(value, str) and value.strip().lower() == "transparent":
        return (0, 0, 0, 0)
    return value


def _with_alpha(value: Any, alpha: float | None) -> Any:
    if alpha is None or not math.isfinite(float(alpha)) or float(alpha) >= 1.0:
        return _paint(value)
    return alpha_colour(_paint(value), max(0.0, float(alpha)))


def _checked(kind: str) -> str:
    name = str(kind or "stripe").strip().lower()
    if name not in PATTERN_TYPES:
        raise GeomError(
            f"pattern 不认识 {kind!r}；可选：{', '.join(PATTERN_TYPES)}"
            "（图片 / magick / plasma 等数组图案不在本版范围）"
        )
    return name


def _number(value: Any, name: str, *, minimum: float | None = None) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise GeomError(f"{name} 必须是数值，收到 {value!r}") from exc
    if not math.isfinite(number):
        raise GeomError(f"{name} 必须是有限数，收到 {value!r}")
    if minimum is not None and number < minimum:
        raise GeomError(f"{name} 不能小于 {minimum}，收到 {number!r}")
    return number


def _segments_node(rows: Sequence[Sequence[float]], colour: Any, lwd: float) -> ir.Node:
    """图案内容里的一条 / 一组线段（`PATTERN_KINDS` 允许 segments）。

    IR 的 `Gpar` 只收解析后的 RGBA（`ggcore.ir.nodes`），所以这里先过
    `parse_colour`；`na` 在 `_paint()` 里已经折成全透明。
    """
    from ggcore.grobs import parse_colour

    resolved = parse_colour(colour) if isinstance(colour, str) else colour
    return ir.Node(
        ir.NodeKind.SEGMENTS,
        gpar=ir.Gpar(col=resolved, lwd=max(float(lwd), 0.0), lineend=ir.LineEnd.BUTT),
        bufs={"segments": ir.f32([list(row) for row in rows])},
    )


def _clip_segment(
    start: tuple[float, float], end: tuple[float, float], bbox: Box
) -> tuple[float, float, float, float] | None:
    """Liang–Barsky：把一条线段裁到 bbox 内；完全在外返回 None。"""
    x0, y0, x1, y1 = bbox
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    lower, upper = 0.0, 1.0
    for p, q in (
        (-dx, start[0] - x0),
        (dx, x1 - start[0]),
        (-dy, start[1] - y0),
        (dy, y1 - start[1]),
    ):
        if abs(p) < 1e-12:
            if q < 0:
                return None
            continue
        ratio = q / p
        if p < 0:
            lower = max(lower, ratio)
        else:
            upper = min(upper, ratio)
        if lower > upper:
            return None
    return (
        start[0] + lower * dx,
        start[1] + lower * dy,
        start[0] + upper * dx,
        start[1] + upper * dy,
    )


def stripe_segments(
    bbox: Box,
    *,
    spacing: float,
    angle: float,
    density: float,
    bounds: Box | None = None,
) -> list[tuple[float, float, float, float]]:
    """一组等距平行带（用线段 + 线宽表达，gridpattern 用同位置的矩形）。

    `spacing` 是图案周期（pt，沿法线量），`density` 是带宽占周期的比例。带中心
    过 bbox 中心，向两侧按整数周期铺满整个 bbox（含半个对角线余量），再逐条裁
    到 `bounds`（缺省 = bbox；调用方会按半条带宽内缩，保证**带的外沿**也不越界）。
    """
    x0, y0, x1, y1 = (float(value) for value in bbox)
    width, height = x1 - x0, y1 - y0
    if width <= 0 or height <= 0 or spacing <= 0 or density <= 0:
        return []
    angle_rad = math.radians(float(angle))
    # IR 的局部坐标 y 向下；R 的 angle 是 y 向上的逆时针角，所以 dy 取负。
    dx, dy = math.cos(angle_rad), -math.sin(angle_rad)
    nx, ny = -dy, dx
    centre_x, centre_y = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    half_length = 0.5 * math.hypot(width, height) + spacing
    span = 0.5 * (abs(width * nx) + abs(height * ny)) + spacing
    count = math.ceil(span / spacing) + 1
    clip_box = bbox if bounds is None else bounds
    rows: list[tuple[float, float, float, float]] = []
    for index in range(-count, count + 1):
        offset_x = centre_x + index * spacing * nx
        offset_y = centre_y + index * spacing * ny
        clipped = _clip_segment(
            (offset_x - dx * half_length, offset_y - dy * half_length),
            (offset_x + dx * half_length, offset_y + dy * half_length),
            clip_box,
        )
        if clipped is not None:
            rows.append(clipped)
    return rows


def _stripe_content(bbox: Box, options: PatternOptions, *, angle: float, colour: Any) -> list[Any]:
    """一组条纹：线宽 = `density × spacing`，即 gridpattern 的矩形带。"""
    size = max(float(options.spacing), 0.0) * min(bbox[2] - bbox[0], bbox[3] - bbox[1])
    if size <= 0:
        return []
    band = float(options.density) * size
    inset = band / 2.0
    x0, y0, x1, y1 = bbox
    bounds = (
        (x0 + inset, y0 + inset, x1 - inset, y1 - inset)
        if (x1 - x0) > band and (y1 - y0) > band
        else bbox
    )
    rows = stripe_segments(
        bbox, spacing=size, angle=angle, density=float(options.density), bounds=bounds
    )
    if not rows:
        return []
    return [_segments_node(rows, colour, float(options.density) * size)]


def _circle_content(bbox: Box, options: PatternOptions, colour: Any) -> list[Any]:
    """方阵圆点：面积占比 = density（半径 = spacing·√(density/π)）。"""
    size = max(float(options.spacing), 0.0) * min(bbox[2] - bbox[0], bbox[3] - bbox[1])
    if size <= 0 or float(options.density) <= 0:
        return []
    radius = 0.5 * size * math.sqrt(float(options.density) / math.pi)
    if radius <= 0:
        return []
    x0, y0, x1, y1 = (float(value) for value in bbox)
    centre_x, centre_y = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    count_x = math.ceil((x1 - x0) / size) + 2
    count_y = math.ceil((y1 - y0) / size) + 2
    nodes: list[Any] = []
    for iy in range(-count_y, count_y + 1):
        for ix in range(-count_x, count_x + 1):
            cx = centre_x + ix * size
            cy = centre_y + iy * size
            # 只收完整落在 bbox 内的圆：内容 bbox 不回越 tile 窗口（超出部分在
            # 渲染器里会被 tile 裁掉，画出来是半圆，不是 gridpattern 的口径）。
            if cx - radius < x0 or cx + radius > x1 or cy - radius < y0 or cy + radius > y1:
                continue
            nodes.append(
                pattern_circle(
                    (cx, cy),
                    radius,
                    colour,
                    colour=options.colour if options.colour is not NA else None,
                    lwd=float(options.linewidth) * POINT_PER_MM,
                )
            )
    return nodes


def pattern_content(bbox: Box, options: PatternOptions) -> list[Any]:
    """一个 bbox 里的图案内容（纯色图元；背景 + 图案主体）。"""
    kind = _checked(options.kind)
    if kind in ("none", "gradient"):
        return []
    x0, y0, x1, y1 = (float(value) for value in bbox)
    if x1 <= x0 or y1 <= y0:
        return []
    background = _with_alpha(options.fill, options.alpha)
    nodes: list[Any] = []
    if background is not None:
        nodes.append(pattern_rect((x0, y0, x1, y1), background))
    primary = _with_alpha(
        options.motif if options.motif is not None and options.motif is not NA else options.fill,
        options.alpha,
    )
    secondary = _with_alpha(
        options.fill2 if options.fill2 is not None and options.fill2 is not NA else options.motif,
        options.alpha,
    )
    if kind == "stripe":
        nodes.extend(_stripe_content(bbox, options, angle=float(options.angle), colour=primary))
    elif kind == "crosshatch":
        nodes.extend(_stripe_content(bbox, options, angle=float(options.angle), colour=primary))
        nodes.extend(
            _stripe_content(bbox, options, angle=float(options.angle) + 90.0, colour=secondary)
        )
    elif kind == "circle":
        nodes.extend(_circle_content(bbox, options, primary))
    return nodes


def pattern_spec(options: PatternOptions) -> FillSpec | None:
    """一行图案参数 → 待解析填充（`gradient` 走 LinearGradient；`none` 返回 None）。"""
    kind = _checked(options.kind)
    if kind == "none":
        return None
    if kind == "gradient":
        start = _with_alpha(
            options.motif
            if options.motif is not None and options.motif is not NA
            else options.fill,
            options.alpha,
        )
        end = _with_alpha(
            options.fill2
            if options.fill2 is not None and options.fill2 is not NA
            else options.motif,
            options.alpha,
        )
        # R 的 gradient 图案从下往上：npc y=0 是底边、y=1 是顶边（grid 口径）。
        return linear_gradient(
            [start, end], x1=0.5, y1=0.0, x2=0.5, y2=1.0, units="npc", group=True
        )
    options = replace(
        options,
        kind=kind,
        spacing=_number(options.spacing, "pattern_spacing", minimum=0.0),
        density=_number(options.density, "pattern_density", minimum=0.0),
        linewidth=_number(options.linewidth, "pattern_linewidth", minimum=0.0),
        angle=_number(options.angle, "pattern_angle"),
    )
    if options.spacing <= 0:
        raise GeomError("pattern_spacing 必须为正")
    return tile_pattern(
        lambda bbox: pattern_content(bbox, options),
        width=1.0,
        height=1.0,
        x=0.5,
        y=0.5,
        units="npc",
        anchor_units="npc",
        extend="repeat",
    )


# ---------------------------------------------------------------------------
# 逐行参数：数据列优先，其次图层参数，最后 `PATTERN_DEFAULTS`
# ---------------------------------------------------------------------------


def _column_values(data: ColumnTable, params: Any, name: str, default: Any) -> list[Any]:
    if name in data:
        return table_values(data, name, default)
    fallback = params.get(name, default) if params is not None else default
    if fallback is None:
        fallback = default
    return [fallback] * data.nrows


def _row_value(columns: dict[str, list[Any]], index: int, name: str) -> Any:
    item = columns[name][index]
    return PATTERN_DEFAULTS.get(name) if item is NA else item


def _row_options(data: ColumnTable, params: Any) -> list[PatternOptions]:
    names = (
        "pattern",
        "fill",
        "pattern_fill",
        "pattern_fill2",
        "pattern_colour",
        "pattern_angle",
        "pattern_density",
        "pattern_spacing",
        "pattern_linewidth",
        "pattern_linetype",
        "pattern_alpha",
    )
    columns = {
        name: _column_values(data, params, name, PATTERN_DEFAULTS.get(name, None)) for name in names
    }
    options: list[PatternOptions] = []
    for index in range(data.nrows):
        alpha = _row_value(columns, index, "pattern_alpha")
        options.append(
            PatternOptions(
                kind=str(_row_value(columns, index, "pattern") or "stripe"),
                fill=_row_value(columns, index, "fill"),
                motif=_row_value(columns, index, "pattern_fill"),
                fill2=_row_value(columns, index, "pattern_fill2"),
                colour=_row_value(columns, index, "pattern_colour"),
                angle=float(_row_value(columns, index, "pattern_angle")),
                density=float(_row_value(columns, index, "pattern_density")),
                spacing=float(_row_value(columns, index, "pattern_spacing")),
                linewidth=float(_row_value(columns, index, "pattern_linewidth")),
                linetype=_row_value(columns, index, "pattern_linetype"),
                alpha=None if alpha is None or alpha is NA else float(alpha),
            )
        )
    return options


def pattern_fills(data: ColumnTable, params: Any) -> list[Any]:
    """一层的逐行填充：图案行是 `FillSpec`，`pattern = "none"` 的行退回底色。"""
    fills: list[Any] = []
    for options in _row_options(data, params):
        spec = pattern_spec(options)
        fills.append(_paint(options.fill) if spec is None else spec)
    return fills


# ---------------------------------------------------------------------------
# 三个 Region geom
# ---------------------------------------------------------------------------


class _PatternFill:
    """把逐行图案塞进父类 `draw()` 读的 `build.params["fill"]`（R 的按模回收）。"""

    def _patterned_build(self, build: Any) -> Any:
        fills = pattern_fills(build.data, build.params)
        return replace(build, params={**dict(build.params), "fill": fills})

    def draw(self, geom: Any, build: Any, panel: Any, coord: Any, theme: Any, metrics: Any) -> Any:
        if build.data.nrows == 0:
            return super().draw(geom, build, panel, coord, theme, metrics)  # type: ignore[misc]
        return super().draw(  # type: ignore[misc]
            geom, self._patterned_build(build), panel, coord, theme, metrics
        )


class PatternBarRenderer(_PatternFill, BarRenderer):
    """`geom_bar_pattern`：柱 / 直方图的图案填充（绘制路径与 `geom_bar` 相同）。"""

    name = "bar_pattern"


class PatternAreaRenderer(_PatternFill, AreaRenderer):
    """`geom_area_pattern`：面积图的图案填充（`gradient` 即源站的行 23）。"""

    name = "area_pattern"


class PatternTileRenderer(TileRenderer):
    """`geom_tile_pattern`：瓦片的图案填充（`RectRenderer.draw` 不吃 FillSpec，单独传）。"""

    name = "tile_pattern"

    def draw(self, geom: Any, build: Any, panel: Any, coord: Any, theme: Any, metrics: Any) -> Any:
        from ggcore.geom.rect import _draw_rects

        if build.data.nrows == 0:
            return super().draw(geom, build, panel, coord, theme, metrics)
        return _draw_rects(
            self.name,
            build.data,
            build.params,
            panel,
            fills=pattern_fills(build.data, build.params),
        )
