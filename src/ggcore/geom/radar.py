"""雷达图几何（SIL-1234 / 计划 §6.13）：`geom_radar()`。

对标 `ggradar::ggradar()` 与 SRplot 的雷达图，只做三件事——**顶点、轴 / 网格、
多边形**。轴上的文字（变量名、0% / 50% / 100% 网格标注、图例文字）属于
B3-RICH（SIL-1229）的富文本能力，这里一律不画；需要时用 `geom_text()` 叠。

口径与 `ggradar` 对齐：

- **第一根轴在正上方**，默认**顺时针**（`ggradar` 的
  `x = r·sin(θ), y = r·cos(θ)`，θ 从 0 起）；`start_angle` / `clockwise` 可改。
- 数值先按 `(value − grid_min) / (grid_max − grid_min)` 折成 0..1（`ggradar`
  的 `rescale()` + `grid.min / grid.max` 口径），越界值夹到 [0, 1]。
- 网格是**同心正多边形**（`grid_levels`，缺省 0.5 / 1.0），辐条从圆心连到
  最外圈；背景圆盘的色 / alpha 与 `ggradar` 的 `background.circle.*` 同缺省。
- 每条序列折线与顶点各一份 `polygon` / `points`；`fill` 给面积时按行取 alpha。

坐标系统：雷达在**面板 npc** 里画，圆的横纵半径按 `min(面板宽, 面板高)` 折算
（`radius` 是该短边的比例），所以面板不是正方形时也是正圆，不需要
`coord_fixed()`。代价是它不参与 `coord_flip()` / `coord_polar()` 的数据变换：
这两者下的雷达语义没有定义，本版不支持。

数据形状是长表：`x` 是轴（离散位置，按映射后的数值排序），`y` 是数值，`group`
是序列。每个 group 必须覆盖**同一组**轴各一次，缺轴直接报 `GeomError`（不猜
补零，补零会让面积图说谎）。轴的显示标签不在数据里（IR 的离散标签属于标度 /
轴层），这里不画。
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import numpy as np

from ggcore.data import ColumnTable
from ggcore.geom.base import (
    POINT_PER_MM,
    GeomError,
    GeomRenderer,
    alpha_colour,
    lty_value,
    table_numeric,
    table_values,
)
from ggcore.grobs import (
    g_tree,
    null_grob,
    points_grob,
    polygon_grob,
    polyline_grob,
    segments_grob,
)
from ggcore.units import unit
from ggcore.viewport import NA

__all__ = [
    "RADAR_LEVELS",
    "RADAR_RADIUS",
    "RadarRenderer",
    "radar_angles",
    "radar_points",
    "radar_ring",
    "radar_vertices",
]

#: 缺省网格圈（0..1 的比例；0 圈在圆心，画不出来，不列）。
RADAR_LEVELS: tuple[float, ...] = (0.5, 1.0)
#: 缺省外圈半径（面板短边的比例）。
RADAR_RADIUS = 0.42
#: 网格 / 辐条的采样点数（正多边形几边由轴数决定，圈只用这些点闭合）。
RADAR_CIRCLE_SEGMENTS = 96


def radar_angles(count: int, *, start_angle: float = 90.0, clockwise: bool = True) -> np.ndarray:
    """`count` 根轴的弧度角：第一根在 `start_angle`，顺时针 / 逆时针等分。"""
    if count < 1:
        raise GeomError(f"雷达图至少需要一根轴，收到 {count}")
    step = 360.0 / float(count)
    direction = -1.0 if clockwise else 1.0
    degrees = float(start_angle) + direction * step * np.arange(int(count), dtype=np.float64)
    return np.deg2rad(degrees)


def radar_ring(
    count: int,
    radius_x: float,
    radius_y: float,
    *,
    center: tuple[float, float] = (0.0, 0.0),
    start_angle: float = 90.0,
    clockwise: bool = True,
) -> tuple[np.ndarray, np.ndarray]:
    """一圈正多边形（首点重复，直接给 `polyline_grob` / `polygon_grob`）。"""
    angles = radar_angles(count, start_angle=start_angle, clockwise=clockwise)
    centre_x, centre_y = float(center[0]), float(center[1])
    xs = np.concatenate(
        [centre_x + radius_x * np.cos(angles), [centre_x + radius_x * np.cos(angles[0])]]
    )
    ys = np.concatenate(
        [centre_y + radius_y * np.sin(angles), [centre_y + radius_y * np.sin(angles[0])]]
    )
    return xs, ys


def radar_vertices(
    values: Any,
    *,
    count: int,
    grid_min: float = 0.0,
    grid_max: float = 1.0,
    center: tuple[float, float] = (0.5, 0.5),
    radius_x: float = RADAR_RADIUS,
    radius_y: float = RADAR_RADIUS,
    start_angle: float = 90.0,
    clockwise: bool = True,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """一条序列的顶点：返回 `(x, y, fraction)`（npc 坐标 + 归一化半径）。"""
    values_array = np.asarray(values, dtype=np.float64).reshape(-1)
    if values_array.size != count:
        raise GeomError(f"雷达序列有 {values_array.size} 个值，但轴数是 {count}")
    if not np.all(np.isfinite(values_array)):
        raise GeomError("雷达序列的数值必须是有限数")
    span = float(grid_max) - float(grid_min)
    if span <= 0:
        raise GeomError(f"grid_max（{grid_max}）必须大于 grid_min（{grid_min}）")
    fractions = np.clip((values_array - float(grid_min)) / span, 0.0, 1.0)
    angles = radar_angles(count, start_angle=start_angle, clockwise=clockwise)
    return (
        float(center[0]) + radius_x * fractions * np.cos(angles),
        float(center[1]) + radius_y * fractions * np.sin(angles),
        fractions,
    )


def radar_points(
    values: Any,
    *,
    count: int,
    center: tuple[float, float] = (0.5, 0.5),
    radius: float = RADAR_RADIUS,
) -> tuple[np.ndarray, np.ndarray]:
    """只算顶点、不做 group 语义的便捷函数（测试 / 上层布局复用）。"""
    return radar_vertices(values, count=count, center=center, radius_x=radius, radius_y=radius)[:2]


def _levels(params: Any) -> tuple[float, ...]:
    raw = params.get("grid_levels", RADAR_LEVELS)
    if isinstance(raw, str):
        items: Sequence[Any] = [item for item in raw.replace(";", ",").split(",") if item.strip()]
    elif np.isscalar(raw):
        items = [raw]
    else:
        items = list(raw)
    levels = []
    for item in items:
        try:
            number = float(item)
        except (TypeError, ValueError) as exc:
            raise GeomError(f"grid_levels 里出现了非数值 {item!r}") from exc
        if not math.isfinite(number) or number <= 0 or number > 1:
            raise GeomError(f"grid_levels 的每一项必须在 (0, 1]，收到 {item!r}")
        levels.append(number)
    return tuple(sorted(set(levels)))


def _groups(data: ColumnTable) -> list[float]:
    if "group" not in data:
        return [0.0] * data.nrows
    return [float(item) for item in np.asarray(data.column("group").values).tolist()]


class RadarRenderer(GeomRenderer):
    """`geom_radar`：顶点 + 轴 / 网格 + 多边形（文字留给 B3-RICH）。"""

    name = "radar"

    def draw(self, geom: Any, build: Any, panel: Any, coord: Any, theme: Any, metrics: Any) -> Any:
        data = build.data
        if data.nrows == 0:
            return null_grob(name="geom_radar")
        if "x" not in data or "y" not in data:
            raise GeomError("geom_radar() 需要映射 x（轴）与 y（数值）")
        xs = table_numeric(data, "x")
        ys = table_numeric(data, "y")
        groups = _groups(data)
        finite = np.isfinite(xs) & np.isfinite(ys)
        if not bool(finite.any()):
            return null_grob(name="geom_radar")
        axes = np.unique(xs[finite])
        count = int(axes.size)
        if count < 3:
            raise GeomError(f"雷达图至少需要 3 根轴（当前 {count} 根）；两根轴的雷达退化成一维")
        index = np.searchsorted(axes, xs)

        params = build.params
        grid_min = float(params.get("grid_min", 0.0))
        grid_max = float(params.get("grid_max", 1.0))
        if grid_max <= grid_min:
            raise GeomError(f"grid_max（{grid_max}）必须大于 grid_min（{grid_min}）")
        start_angle = float(params.get("start_angle", 90.0))
        clockwise = bool(params.get("clockwise", True))
        radius = float(params.get("radius", RADAR_RADIUS))
        if not math.isfinite(radius) or radius <= 0 or radius > 0.5:
            raise GeomError(f"radius 必须在 (0, 0.5]，收到 {radius!r}")
        width_in = float(getattr(panel, "panel_width_in", 4.0) or 4.0)
        height_in = float(getattr(panel, "panel_height_in", 3.0) or 3.0)
        short = min(width_in, height_in)
        radius_x = radius * short / width_in
        radius_y = radius * short / height_in
        center = (0.5, 0.5)
        if not bool(params.get("grid", True)):
            levels: tuple[float, ...] = ()
        else:
            levels = _levels(params)

        grid_colour = params.get("grid_colour", "grey60")
        grid_linewidth = float(params.get("grid_linewidth", 0.5))
        grid_linetype = params.get("grid_linetype", 5)  # R 的 "longdash"
        axis_colour = params.get("axis_colour", "grey60")
        axis_linewidth = float(params.get("axis_linewidth", 0.5))
        background = params.get("background", "#D7D6D1")
        background_alpha = float(params.get("background_alpha", 0.2))
        point_size = float(params.get("point_size", 2.0))
        point_shape = int(params.get("point_shape", 19))

        grobs: list[Any] = []
        grid_gp = {
            "col": grid_colour,
            "lwd": grid_linewidth * POINT_PER_MM,
            "lty": lty_value(grid_linetype),
        }
        if background is not None and background is not NA:
            ring_x, ring_y = radar_ring(
                64,
                radius_x,
                radius_y,
                center=center,
                start_angle=start_angle,
                clockwise=clockwise,
            )
            grobs.append(
                polygon_grob(
                    unit(ring_x.tolist(), "npc"),
                    unit(ring_y.tolist(), "npc"),
                    id=[0] * ring_x.size,
                    default_units="npc",
                    name="geom_radar_background",
                    gp={"fill": background, "col": None, "lwd": 0.0, "alpha": background_alpha},
                )
            )
        for level in levels:
            ring_x, ring_y = radar_ring(
                count,
                radius_x * level,
                radius_y * level,
                center=center,
                start_angle=start_angle,
                clockwise=clockwise,
            )
            grobs.append(
                polyline_grob(
                    unit(ring_x.tolist(), "npc"),
                    unit(ring_y.tolist(), "npc"),
                    default_units="npc",
                    name="geom_radar_grid",
                    gp=grid_gp,
                )
            )
        if levels:
            angles = radar_angles(count, start_angle=start_angle, clockwise=clockwise)
            grobs.append(
                segments_grob(
                    [0.5] * count,
                    [0.5] * count,
                    (0.5 + radius_x * np.cos(angles)).tolist(),
                    (0.5 + radius_y * np.sin(angles)).tolist(),
                    default_units="npc",
                    name="geom_radar_axis",
                    gp={"col": axis_colour, "lwd": axis_linewidth * POINT_PER_MM},
                )
            )

        colours = table_values(data, "colour", "black")
        fills = table_values(data, "fill", None)
        linewidths = table_numeric(data, "linewidth", default=0.5)
        linetypes = table_values(data, "linetype", 1)
        alphas = table_numeric(data, "alpha", default=math.nan)

        drawn: set[float] = set()
        for group in groups:
            if group in drawn:
                continue
            drawn.add(group)
            rows = [i for i, item in enumerate(groups) if item == group and finite[i]]
            if not rows:
                continue
            rows.sort(key=lambda item: float(xs[item]))
            axis_ids = [int(index[item]) for item in rows]
            if axis_ids != list(range(count)):
                missing = sorted(set(range(count)) - set(axis_ids))
                raise GeomError(
                    f"geom_radar() 的 group {group!r} 少了 {len(missing)} 根轴"
                    f"（索引 {missing}）；每条序列必须覆盖全部 {count} 根轴"
                )
            values = ys[rows]
            first = rows[0]
            vx, vy, _ = radar_vertices(
                values,
                count=count,
                grid_min=grid_min,
                grid_max=grid_max,
                center=center,
                radius_x=radius_x,
                radius_y=radius_y,
                start_angle=start_angle,
                clockwise=clockwise,
            )
            closed_x = np.concatenate([vx, [vx[0]]])
            closed_y = np.concatenate([vy, [vy[0]]])
            fill = fills[first]
            colour = colours[first]
            if fill is not None and fill is not NA:
                grobs.append(
                    polygon_grob(
                        unit(closed_x.tolist(), "npc"),
                        unit(closed_y.tolist(), "npc"),
                        id=[0] * closed_x.size,
                        default_units="npc",
                        name="geom_radar",
                        gp={
                            "fill": alpha_colour(fill, alphas[first]),
                            "col": None,
                            "lwd": 0.0,
                        },
                    )
                )
            if colour is not None and colour is not NA:
                grobs.append(
                    polyline_grob(
                        unit(closed_x.tolist(), "npc"),
                        unit(closed_y.tolist(), "npc"),
                        default_units="npc",
                        name="geom_radar",
                        gp={
                            "col": alpha_colour(colour, alphas[first]),
                            "lwd": float(linewidths[first]) * POINT_PER_MM,
                            "lty": lty_value(linetypes[first]),
                        },
                    )
                )
                grobs.append(
                    points_grob(
                        unit(vx.tolist(), "npc"),
                        unit(vy.tolist(), "npc"),
                        pch=point_shape,
                        size=unit(point_size, "mm"),
                        size_units="mm",
                        default_units="npc",
                        name="geom_radar_point",
                        gp={
                            "col": alpha_colour(colour, alphas[first]),
                            "fill": alpha_colour(
                                fill if fill is not None and fill is not NA else colour,
                                alphas[first],
                            ),
                            "lwd": 0.0,
                        },
                    )
                )
        if not grobs:
            return null_grob(name="geom_radar")
        if len(grobs) == 1:
            return grobs[0]
        return g_tree(*grobs, name="geom_radar")
