"""饼图与饼图矩阵（SIL-1221 / 计划 §5.7）：`geom_pie()`。

一个图层里可以有多个饼：数据行按 `(x, y)` 分组，每个分组是一个饼；组内的
`value` 决定扇区张角，`fill` 决定扇区颜色。这正是 SRplot 的「pie matrix」——
多个饼共享同一套 `fill` 标度，因此图例天然只有一份（`docs/notes/`
`sil1209-examples.md` 的「图例合并」口径）。

接口（全部是数据坐标 / 弧度）：

```python
ggplot(df, aes(x="cx", y="cy", value="n", fill="group")) + geom_pie() + coord_fixed()
```

- `radius`：饼的半径（数据单位），缺省 0.45；`inner_radius`：内半径，缺省 0
  （甜甜圈图给一个正数）。三个参数都可以映射成美学（`aes(radius=…)` /
  `geom_pie(radius=列)`），矩阵里每个饼就能有不同半径 / 内径 / 张角。
- `start`：第一个扇区的起始角，弧度，缺省 `π / 2`（12 点方向）。
- `direction`：`1` 顺时针（屏幕坐标，缺省）、`-1` 逆时针。
- `n`：整圆采样段数，缺省 :data:`PIE_SEGMENTS`（写死 96）；扇区按张角取整。
- `sweep`：整张饼的总张角（弧度），缺省一整圈；`π` 画半圆（半圆面积图）。

扇区顶点在数据空间算好后统一走 `munch_xy()`，所以 `coord_polar()` / 对数轴下
仍然是同一套图元；`coord_fixed()` 下每个饼是正圆。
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
from ggcore.grobs import g_tree, null_grob, polygon_grob
from ggcore.units import unit

__all__ = ["PIE_SEGMENTS", "PieRenderer", "pie_angles", "pie_fractions", "wedge_points"]

#: 整圆的采样段数（写死，跨进程一致）。
PIE_SEGMENTS = 96
#: 第一个扇区的缺省起始角：12 点方向。
PIE_START = math.pi / 2.0


def pie_fractions(values: Any) -> np.ndarray:
    """扇区权重 → 归一化比例；负数 / 非有限值 / 全零都报错。"""
    array = np.asarray(values, dtype=np.float64).reshape(-1)
    if array.size == 0:
        raise GeomError("geom_pie 的一个饼至少要有一个 value")
    if not np.all(np.isfinite(array)):
        raise GeomError("geom_pie 的 value 必须是有限数")
    if np.any(array < 0.0):
        raise GeomError("geom_pie 的 value 不能为负")
    total = float(array.sum())
    if total <= 0.0:
        raise GeomError("geom_pie 的 value 之和必须 > 0")
    return array / total


def pie_angles(
    values: Any,
    *,
    start: float = PIE_START,
    direction: int = 1,
    sweep: float = 2.0 * math.pi,
) -> list[tuple[float, float]]:
    """每个扇区的 `(起始角, 终止角)`（弧度）。

    `direction = 1` 顺时针（角度递减），`-1` 逆时针；`sweep` 是整张饼的总张角
    （缺省一整圈，`π` 是半圆）。返回的顺序就是输入顺序。
    """
    fractions = pie_fractions(values)
    if direction not in (1, -1):
        raise GeomError(f"geom_pie 的 direction 只能是 1 或 -1，收到 {direction!r}")
    if not math.isfinite(float(start)):
        raise GeomError(f"geom_pie 的 start 必须是有限数，收到 {start!r}")
    total = float(sweep)
    if not math.isfinite(total) or total <= 0.0 or total > 2.0 * math.pi + 1e-12:
        raise GeomError(f"geom_pie 的 sweep 必须在 (0, 2π] 内，收到 {sweep!r}")
    angles: list[tuple[float, float]] = []
    current = float(start)
    for fraction in fractions:
        end = current - float(direction) * total * float(fraction)
        angles.append((current, end))
        current = end
    return angles


def wedge_points(
    x: Any,
    y: Any,
    radius: Any,
    start: float,
    end: float,
    *,
    inner_radius: float = 0.0,
    n: int = PIE_SEGMENTS,
) -> tuple[np.ndarray, np.ndarray]:
    """一个扇区（或扇环）的顶点（数据坐标，不重复闭合点）。

    `n` 是整圆的段数；扇区实际段数 = `ceil(|end - start| / 2π × n)`，至少 1。
    """
    cx = float(x)
    cy = float(y)
    outer = float(radius)
    inner = float(inner_radius)
    if not all(math.isfinite(value) for value in (cx, cy, outer, inner, start, end)):
        raise GeomError("geom_pie 的圆心 / 半径 / 角度必须是有限数")
    if outer <= 0.0:
        raise GeomError(f"geom_pie 的 radius 必须 > 0，收到 {outer!r}")
    if inner < 0.0 or inner >= outer:
        raise GeomError(f"geom_pie 的 inner_radius 必须在 [0, radius) 内，收到 {inner!r}")
    if isinstance(n, bool) or int(n) != n or int(n) < 3:
        raise GeomError(f"geom_pie 的 n 必须是 ≥3 的整数，收到 {n!r}")
    sweep = abs(end - start)
    segments = max(1, math.ceil(sweep / (2.0 * math.pi) * int(n)))
    angles = np.linspace(float(start), float(end), segments + 1, dtype=np.float64)
    xs = list(cx + outer * np.cos(angles))
    ys = list(cy + outer * np.sin(angles))
    if inner > 0.0:
        xs.extend(cx + inner * np.cos(angles[::-1]))
        ys.extend(cy + inner * np.sin(angles[::-1]))
    else:
        xs.append(cx)
        ys.append(cy)
    return np.asarray(xs, dtype=np.float64), np.asarray(ys, dtype=np.float64)


def _ordered_levels(data: ColumnTable) -> list[Any]:
    """`fill` 的扇区顺序：离散列的标度顺序；没有 levels 时按首次出现。"""
    if "fill" not in data:
        return []
    column = data.column("fill")
    if column.levels:
        return list(column.levels)
    seen: dict[Any, None] = {}
    for value in column.values.tolist():
        seen.setdefault(value, None)
    return list(seen)


def _pie_keys(data: ColumnTable) -> list[tuple[float, float]]:
    x = table_numeric(data, "x")
    y = table_numeric(data, "y")
    seen: dict[tuple[float, float], None] = {}
    for index in range(data.nrows):
        if not (math.isfinite(x[index]) and math.isfinite(y[index])):
            continue
        seen.setdefault((float(x[index]), float(y[index])), None)
    return list(seen)


class PieRenderer(GeomRenderer):
    """`geom_pie`：按 `(x, y)` 分组画饼，`value` 定张角、`fill` 定颜色。"""

    name = "pie"
    non_missing_aes = ("value",)

    def draw(self, geom: Any, build: Any, panel: Any, coord: Any, theme: Any, metrics: Any) -> Any:
        data = build.data
        if data.nrows == 0:
            return null_grob(name="geom_pie")
        params = build.params
        radius = float(params.get("radius", 0.45))
        inner = float(params.get("inner_radius", 0.0))
        start = float(params.get("start", PIE_START))
        direction = int(params.get("direction", 1))
        sweep = float(params.get("sweep", 2.0 * math.pi))
        n = int(params.get("n", PIE_SEGMENTS))
        if not math.isfinite(radius) or radius <= 0.0:
            raise GeomError(f"geom_pie 的 radius 必须 > 0，收到 {radius!r}")
        if not math.isfinite(inner) or inner < 0.0:
            raise GeomError(f"geom_pie 的 inner_radius 必须 ≥0，收到 {inner!r}")
        if "radius" not in data and inner >= radius:
            raise GeomError(f"geom_pie 的 inner_radius 必须在 [0, radius) 内，收到 {inner!r}")
        values = table_numeric(data, "value")
        fills = table_values(data, "fill", "grey20")
        colours = table_values(data, "colour", None)
        linewidth = table_numeric(data, "linewidth", default=0.5)
        linetype = table_values(data, "linetype", 1)
        alpha = table_numeric(data, "alpha", default=math.nan)
        levels = _ordered_levels(data)
        order_index = {value: position for position, value in enumerate(levels)}
        xs = table_numeric(data, "x")
        ys = table_numeric(data, "y")
        radii = table_numeric(data, "radius") if "radius" in data else None
        sweeps = table_numeric(data, "sweep") if "sweep" in data else None
        inners = table_numeric(data, "inner_radius") if "inner_radius" in data else None

        grobs: list[Any] = []
        for cx, cy in _pie_keys(data):
            rows = [
                index
                for index in range(data.nrows)
                if math.isfinite(xs[index])
                and math.isfinite(ys[index])
                and float(xs[index]) == cx
                and float(ys[index]) == cy
            ]
            # 扇区顺序跟随 fill 的标度顺序；同一 fill 出现多次时把它们相加。
            rows.sort(key=lambda index: (order_index.get(fills[index], len(levels)), index))
            merged: list[list[int]] = []
            for index in rows:
                if merged and fills[merged[-1][0]] == fills[index]:
                    merged[-1].append(index)
                else:
                    merged.append([index])
            if not merged:
                continue
            weights = [float(np.sum(values[group])) for group in merged]
            pie_sweep = sweep if sweeps is None else float(sweeps[rows[0]])
            pie_inner = inner if inners is None else float(inners[rows[0]])
            angles = pie_angles(weights, start=start, direction=direction, sweep=pie_sweep)
            pie_radius = radius if radii is None else float(radii[rows[0]])
            if not math.isfinite(pie_radius) or pie_radius <= 0.0:
                raise GeomError(f"geom_pie 的 radius 必须 > 0，收到 {pie_radius!r}")
            if not math.isfinite(pie_inner) or pie_inner < 0.0 or pie_inner >= pie_radius:
                raise GeomError(
                    f"geom_pie 的 inner_radius 必须在 [0, radius) 内，收到 "
                    f"{pie_inner!r} / {pie_radius!r}"
                )
            for group, weight, (angle_start, angle_end) in zip(
                merged, weights, angles, strict=True
            ):
                if weight <= 0.0:
                    continue
                px, py = wedge_points(
                    cx,
                    cy,
                    pie_radius,
                    angle_start,
                    angle_end,
                    inner_radius=pie_inner,
                    n=n,
                )
                qx, qy, ids = munch_xy(panel, px, py, [0.0] * px.size, closed=True)
                first = group[0]
                grobs.append(
                    polygon_grob(
                        unit(qx.tolist(), "native"),
                        unit(qy.tolist(), "native"),
                        id=ids,
                        default_units="native",
                        name="geom_pie",
                        gp={
                            "col": alpha_colour(colours[first], alpha[first]),
                            "fill": alpha_colour(fills[first], alpha[first]),
                            "lwd": float(linewidth[first]) * POINT_PER_MM,
                            "lty": lty_value(linetype[first]),
                        },
                    )
                )
        if not grobs:
            return null_grob(name="geom_pie")
        if len(grobs) == 1:
            return grobs[0]
        return g_tree(*grobs, name="geom_pie")
