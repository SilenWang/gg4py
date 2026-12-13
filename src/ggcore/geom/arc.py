"""圆与圆弧几何（SIL-1221 / 计划 §5.7）：`geom_circle()` / `geom_arc()`。

对应上游扩展 `ggforce::geom_circle()` / `ggforce::geom_arc()`：圆心与半径都在
**数据坐标**里给（`x` / `y` / `r`），因此 `coord_fixed()` 下才是正圆；半径的
像素换算随面板跨度走，与 R 的 `GeomCircle` 同口径。

离散方式与 §2 的曲线预算一致：整圆固定 :data:`CIRCLE_SEGMENTS` 段（写死 96），
圆弧按扫过角度取 `ceil(sweep / 2π × 96)` 段。顶点都在理想圆上（半径误差为 0），
折线与理想圆的**最大弦高**是 `r × (1 − cos(π / n))`；`n = 96` 时即使半径 144 pt
也只有 0.077 pt，落在 0.1 pt 门槛内（`tests/test_geom_arc.py` 有数值断言）。

两个 geom 都按行独立绘制：每行一个圆 / 一段弧，`fill` / `colour` / `linewidth`
取该行；非线性坐标统一走 `munch_xy()`（`coord_polar` 下圆会变成扇形带）。

`geom_arc` 的 `fill` 是**可选扩展**：给一个非 NA 的填充色时，弧按弦闭合后填充
（半圆 = `start = 0, end = π` 的半圆面积图）；不给时仍是 `ggforce::geom_arc`
那样的开放折线。这一条服务于 SRplot 的「Proportional half circle area chart」，
在本仓库的 `docs/notes/sil1209-examples.md` 记档。

```python
ggplot(df, aes(x="x", y="y", r="r")) + geom_circle(fill="#4C78A8") + coord_fixed()
ggplot(df, aes(x="x", y="y", r="r")) + geom_arc(start=0.0, end=3.14159)
```
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from ggcore.data import ColumnTable
from ggcore.geom.base import (
    POINT_PER_MM,
    GeomError,
    GeomRenderer,
    alpha_colour,
    lty_value,
    munch_xy,
    table_numeric,
    table_values,
)
from ggcore.grobs import g_tree, null_grob, polygon_grob, polyline_grob
from ggcore.units import unit
from ggcore.viewport import NA

__all__ = [
    "CIRCLE_SEGMENTS",
    "ArcRenderer",
    "CircleRenderer",
    "arc_points",
    "arc_segments",
    "circle_points",
]

#: 整圆的采样段数。写死而不是按半径自适应，保证跨进程 / 跨调用的顶点完全一致。
CIRCLE_SEGMENTS = 96
#: `geom_arc()` 的缺省终点（一整圈，弧度）。
FULL_CIRCLE = 2.0 * math.pi


def _finite(value: Any, name: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise GeomError(f"geom_circle / geom_arc 的 {name} 必须是数值，收到 {value!r}") from None
    if not math.isfinite(number):
        raise GeomError(f"geom_circle / geom_arc 的 {name} 必须是有限数，收到 {value!r}")
    return number


def _radius(value: Any) -> float:
    radius = _finite(value, "r")
    if radius < 0.0:
        raise GeomError(f"geom_circle / geom_arc 的半径必须 ≥0，收到 {radius!r}")
    return radius


def arc_segments(start: float, end: float, *, n: int | None = None) -> int:
    """一段弧的采样段数：整圆 96 段，按扫过角度线性取整（至少 1 段）。"""
    if n is not None:
        if isinstance(n, bool) or int(n) != n or int(n) < 1:
            raise GeomError(f"geom_arc 的 n 必须是 ≥1 的整数，收到 {n!r}")
        return int(n)
    sweep = abs(_finite(end, "end") - _finite(start, "start"))
    if sweep <= 0.0:
        return 1
    return max(1, math.ceil(sweep / FULL_CIRCLE * CIRCLE_SEGMENTS))


def _sample_angles(start: float, end: float, segments: int) -> np.ndarray:
    return np.linspace(float(start), float(end), segments + 1, dtype=np.float64)


def arc_points(
    x: Any,
    y: Any,
    r: Any,
    start: Any = 0.0,
    end: Any = FULL_CIRCLE,
    *,
    n: int | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """一段圆弧的顶点（数据坐标，含两个端点；`start` / `end` 是弧度）。

    `n` 是段数（不是点数）：不传时按 :func:`arc_segments` 的 96 段 / 圈取整。
    """
    cx = _finite(x, "x")
    cy = _finite(y, "y")
    radius = _radius(r)
    start_value = _finite(start, "start")
    end_value = _finite(end, "end")
    segments = arc_segments(start_value, end_value, n=n)
    angles = _sample_angles(start_value, end_value, segments)
    return cx + radius * np.cos(angles), cy + radius * np.sin(angles)


def circle_points(
    x: Any, y: Any, r: Any, *, n: int = CIRCLE_SEGMENTS
) -> tuple[np.ndarray, np.ndarray]:
    """整圆的顶点（数据坐标，不含闭合重复点）；`n` 是段数（96 段 / 圈）。"""
    if isinstance(n, bool) or int(n) != n or int(n) < 3:
        raise GeomError(f"geom_circle 的 n 必须是 ≥3 的整数，收到 {n!r}")
    cx = _finite(x, "x")
    cy = _finite(y, "y")
    radius = _radius(r)
    angles = np.linspace(0.0, FULL_CIRCLE, int(n), endpoint=False, dtype=np.float64)
    return cx + radius * np.cos(angles), cy + radius * np.sin(angles)


def _gpar(
    *,
    colours: list[Any],
    fills: list[Any],
    linewidth: np.ndarray,
    linetype: list[Any],
    alpha: np.ndarray,
    index: int,
) -> dict[str, Any]:
    return {
        "col": alpha_colour(colours[index], alpha[index]),
        "fill": alpha_colour(fills[index], alpha[index]),
        "lwd": float(linewidth[index]) * POINT_PER_MM,
        "lty": lty_value(linetype[index]),
    }


def _columns(data: ColumnTable) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    return (
        table_numeric(data, "x"),
        table_numeric(data, "y"),
        table_numeric(data, "r"),
    )


class CircleRenderer(GeomRenderer):
    """`geom_circle`：每行一个填充圆（数据坐标的 `x` / `y` / `r`）。"""

    name = "circle"
    non_missing_aes = ("r",)

    def draw(self, geom: Any, build: Any, panel: Any, coord: Any, theme: Any, metrics: Any) -> Any:
        data = build.data
        if data.nrows == 0:
            return null_grob(name="geom_circle")
        x, y, r = _columns(data)
        colours = table_values(data, "colour", "black")
        fills = table_values(data, "fill", None)
        linewidth = table_numeric(data, "linewidth", default=0.5)
        linetype = table_values(data, "linetype", 1)
        alpha = table_numeric(data, "alpha", default=math.nan)
        segments = build.params.get("n", CIRCLE_SEGMENTS)
        grobs: list[Any] = []
        for index in range(data.nrows):
            if not all(math.isfinite(value) for value in (x[index], y[index], r[index])):
                continue
            cx, cy = circle_points(x[index], y[index], r[index], n=int(segments))
            px, py, ids = munch_xy(panel, cx, cy, [0.0] * cx.size, closed=True)
            grobs.append(
                polygon_grob(
                    unit(px.tolist(), "native"),
                    unit(py.tolist(), "native"),
                    id=ids,
                    default_units="native",
                    name="geom_circle",
                    gp=_gpar(
                        colours=colours,
                        fills=fills,
                        linewidth=linewidth,
                        linetype=linetype,
                        alpha=alpha,
                        index=index,
                    ),
                )
            )
        if not grobs:
            return null_grob(name="geom_circle")
        if len(grobs) == 1:
            return grobs[0]
        return g_tree(*grobs, name="geom_circle")


class ArcRenderer(GeomRenderer):
    """`geom_arc`：每行一段圆弧（弧度制 `start` / `end`，数据坐标的 `x` / `y` / `r`）。"""

    name = "arc"
    non_missing_aes = ("r",)

    def draw(self, geom: Any, build: Any, panel: Any, coord: Any, theme: Any, metrics: Any) -> Any:
        data = build.data
        if data.nrows == 0:
            return null_grob(name="geom_arc")
        x, y, r = _columns(data)
        start = table_numeric(data, "start", default=0.0)
        end = table_numeric(data, "end", default=FULL_CIRCLE)
        colours = table_values(data, "colour", "black")
        fills = table_values(data, "fill", None)
        linewidth = table_numeric(data, "linewidth", default=0.5)
        linetype = table_values(data, "linetype", 1)
        alpha = table_numeric(data, "alpha", default=math.nan)
        n = build.params.get("n")
        grobs: list[Any] = []
        for index in range(data.nrows):
            if not all(math.isfinite(value) for value in (x[index], y[index], r[index])):
                continue
            if not math.isfinite(float(start[index])) or not math.isfinite(float(end[index])):
                continue
            cx, cy = arc_points(x[index], y[index], r[index], start[index], end[index], n=n)
            filled = fills[index] is not None and fills[index] is not NA
            px, py, ids = munch_xy(panel, cx, cy, [0.0] * cx.size, closed=filled)
            if filled:
                grobs.append(
                    polygon_grob(
                        unit(px.tolist(), "native"),
                        unit(py.tolist(), "native"),
                        id=ids,
                        default_units="native",
                        name="geom_arc",
                        gp=_gpar(
                            colours=colours,
                            fills=fills,
                            linewidth=linewidth,
                            linetype=linetype,
                            alpha=alpha,
                            index=index,
                        ),
                    )
                )
            else:
                grobs.append(
                    polyline_grob(
                        unit(px.tolist(), "native"),
                        unit(py.tolist(), "native"),
                        default_units="native",
                        name="geom_arc",
                        gp=_gpar(
                            colours=colours,
                            fills=fills,
                            linewidth=linewidth,
                            linetype=linetype,
                            alpha=alpha,
                            index=index,
                        ),
                    )
                )
        if not grobs:
            return null_grob(name="geom_arc")
        if len(grobs) == 1:
            return grobs[0]
        return g_tree(*grobs, name="geom_arc")
