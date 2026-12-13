"""Likert 发散条形（SIL-1221 / 计划 §5.7）：`geom_likert()`。

R 的 Likert 图（`likert` / `ggstatsplot` / `sjPlot` 一族）是**以中性类别为中心**
的发散堆叠条：负向类别从 0 向左铺、正向类别向右铺，中间类别的中点（偶数个
类别时是中间两个类别的分界）落在 0。这样正负两侧的百分比可以直接比较，坐标轴
也按绝对值镜像标注——计划里说的「likert 双层轴」就是这一条：

- 几何层：`likert_offsets()` 把每个 item 的类别宽度换成 `xmin` / `xmax`，中心
  线固定在数据坐标 0；
- 轴层：`likert_axis_labels()` 把负半轴标签折成绝对值，示例再用已有的
  `scale_x_continuous(labels=...)` + `sec_axis()` 叠第二层（百分比 / 计数）。
  **不改 `ggcore/axis.py`**：两级轴都是现成 API 的组合。

数据是长表：`x` = 该类别在 item 里的宽度（计数或比例），`y` = item，
`fill` = 响应类别。类别顺序取 `fill` 列的离散标度顺序（`Column.levels`，
ggplot2 的缺省升序）；需要自定义顺序时映射 `order`（数值，越小越靠左）：

```python
ggplot(df, aes(x="n", y="item", fill="response", order="order")) + geom_likert()
```

`geom_likert(width=0.9, centre_line=True)`：`width` 是条高（类别间距的比例），
`centre_line` 在 0 处画一条贯穿面板的细中线。
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from ggcore.data import Column, ColumnTable
from ggcore.geom.base import (
    POINT_PER_MM,
    GeomError,
    GeomRenderer,
    alpha_colour,
    lty_value,
    npc_values,
    put_column,
    table_numeric,
    table_values,
)
from ggcore.grobs import g_tree, null_grob, rect_grob, segments_grob
from ggcore.units import unit

__all__ = ["LikertRenderer", "likert_axis_labels", "likert_center", "likert_offsets"]


def _widths(values: Any) -> np.ndarray:
    array = np.asarray(values, dtype=np.float64).reshape(-1)
    if array.size == 0:
        raise GeomError("likert_offsets() 至少需要一个类别")
    if not np.all(np.isfinite(array)):
        raise GeomError("geom_likert 的 x 必须是有限数")
    if np.any(array < 0.0):
        raise GeomError("geom_likert 的 x（类别宽度）不能为负")
    return array


def likert_center(widths: Any) -> float:
    """中性中心在累计宽度上的位置（奇数类别的中点 / 偶数类别的分界）。"""
    array = _widths(widths)
    boundaries = np.concatenate(([0.0], np.cumsum(array)))
    n = array.size
    if n % 2 == 1:
        return float(boundaries[(n - 1) // 2] + array[(n - 1) // 2] / 2.0)
    return float(boundaries[n // 2])


def likert_offsets(widths: Any) -> tuple[np.ndarray, np.ndarray]:
    """一个 item 的类别宽度 → `(xmin, xmax)`（已把中性中心平移到 0）。

    奇数个类别时中间类别的中点在 0；偶数个类别时中间两个类别的分界在 0。
    这是 `likert` / `sjPlot` 的居中口径，也是「负向在左、正向在右」的充要条件。
    """
    array = _widths(widths)
    center = likert_center(array)
    boundaries = np.concatenate(([0.0], np.cumsum(array))) - center
    return boundaries[:-1], boundaries[1:]


def likert_axis_labels(
    values: Any,
    *,
    suffix: str = "%",
    digits: int = 0,
    formatter: Any = None,
) -> list[str]:
    """镜像轴标签：负半轴按绝对值显示（`-40` → `40%`），0 只出现一次。"""
    if formatter is not None:
        return [str(formatter(abs(float(value)))) for value in np.asarray(values).reshape(-1)]
    labels: list[str] = []
    for value in np.asarray(values, dtype=np.float64).reshape(-1):
        number = abs(float(value))
        text = f"{number:.{int(digits)}f}"
        if suffix:
            text += suffix
        labels.append(text)
    return labels


def _level_values(data: ColumnTable) -> list[Any]:
    """类别的全局顺序：`order` 列 > `fill` 的 levels > 首次出现。"""
    fills = table_values(data, "fill", "grey20")
    if "order" in data:
        order = table_numeric(data, "order", default=math.nan)
        ranked: dict[Any, float] = {}
        for index, level in enumerate(fills):
            value = order[index]
            if not math.isfinite(value):
                value = math.inf
            ranked[level] = min(ranked.get(level, math.inf), value)
        return sorted(ranked, key=lambda level: (ranked[level], str(level)))
    if "fill" in data:
        levels = data.column("fill").levels
        if levels:
            return list(levels)
    seen: dict[Any, None] = {}
    for level in fills:
        seen.setdefault(level, None)
    return list(seen)


class LikertRenderer(GeomRenderer):
    """`geom_likert`：按 `y` 分组、以中性类别为中心的发散堆叠条。"""

    name = "likert"
    non_missing_aes = ("x",)

    def setup_data(self, data: ColumnTable, params: Any) -> ColumnTable:
        if data.nrows == 0:
            return data
        width = float(params.get("width", 0.9))
        if not math.isfinite(width) or width <= 0.0:
            raise GeomError(f"geom_likert 的 width 必须 > 0，收到 {width!r}")
        xs = table_numeric(data, "x")
        ys = table_numeric(data, "y")
        levels = _level_values(data)
        level_index = {level: position for position, level in enumerate(levels)}
        fills = table_values(data, "fill", "grey20")
        panels = table_values(data, "PANEL", "1") if "PANEL" in data else ["1"] * data.nrows

        xmin = np.full(data.nrows, np.nan, dtype=np.float64)
        xmax = np.full(data.nrows, np.nan, dtype=np.float64)
        groups: dict[str, list[int]] = {}
        for index in range(data.nrows):
            groups.setdefault(str(panels[index]), []).append(index)
        for rows in groups.values():
            items: dict[float, list[int]] = {}
            for index in rows:
                items.setdefault(float(ys[index]), []).append(index)
            for item_rows in items.values():
                widths = np.zeros(len(levels), dtype=np.float64)
                for index in item_rows:
                    position = level_index[fills[index]]
                    widths[position] += float(xs[index])
                item_xmin, item_xmax = likert_offsets(widths)
                for index in item_rows:
                    position = level_index[fills[index]]
                    xmin[index] = item_xmin[position]
                    xmax[index] = item_xmax[position]

        columns = [(name, data.column(name)) for name in data.names]
        columns = put_column(columns, "xmin", Column("float", xmin))
        columns = put_column(columns, "xmax", Column("float", xmax))
        columns = put_column(columns, "ymin", Column("float", ys - width / 2.0))
        columns = put_column(columns, "ymax", Column("float", ys + width / 2.0))
        return ColumnTable(columns, nrows=data.nrows)

    def draw(self, geom: Any, build: Any, panel: Any, coord: Any, theme: Any, metrics: Any) -> Any:
        data = build.data
        if data.nrows == 0:
            return null_grob(name="geom_likert")
        if "xmin" not in data or "xmax" not in data:
            raise GeomError("geom_likert 的绘制需要 setup_data() 派生的 xmin / xmax")
        params = build.params
        fills = table_values(data, "fill", "grey20")
        colours = table_values(data, "colour", None)
        linewidth = table_numeric(data, "linewidth", default=0.5)
        linetype = table_values(data, "linetype", 1)
        alpha = table_numeric(data, "alpha", default=math.nan)

        if getattr(panel, "is_linear", True):
            xmin = npc_values(panel, data, "xmin", "x")
            xmax = npc_values(panel, data, "xmax", "x")
            ymin = npc_values(panel, data, "ymin", "y")
            ymax = npc_values(panel, data, "ymax", "y")
            bars = rect_grob(
                x=((xmin + xmax) / 2.0).tolist(),
                y=((ymin + ymax) / 2.0).tolist(),
                width=(xmax - xmin).tolist(),
                height=(ymax - ymin).tolist(),
                just="centre",
                default_units="native",
                name="geom_likert",
                gp={
                    "col": [
                        alpha_colour(value, alpha[index]) for index, value in enumerate(colours)
                    ],
                    "fill": [
                        alpha_colour(value, alpha[index]) for index, value in enumerate(fills)
                    ],
                    "lwd": (linewidth * POINT_PER_MM).tolist(),
                    "lty": lty_value(linetype[0]) if linetype else 1,
                },
            )
        else:
            from ggcore.geom.bar import _munch_rects

            bars = _munch_rects(
                data,
                panel,
                fills=fills,
                colours=colours,
                alpha=alpha,
                linewidth=linewidth,
                linetype=linetype,
                linejoin="mitre",
                lineend="butt",
                name="geom_likert",
            )
        if not bool(params.get("centre_line", True)) or not getattr(panel, "is_linear", True):
            return bars
        centre, _ = panel.project_xy(np.array([0.0]), np.array([0.0]))
        line = segments_grob(
            unit(float(centre[0]), "native"),
            unit(0.0, "native"),
            unit(float(centre[0]), "native"),
            unit(1.0, "native"),
            default_units="native",
            name="geom_likert-centre",
            gp={
                "col": alpha_colour(params.get("centre_colour", "grey30"), None),
                "lwd": float(params.get("centre_linewidth", 0.3)) * POINT_PER_MM,
                "lty": "solid",
            },
        )
        return g_tree(bars, line, name="geom_likert")
