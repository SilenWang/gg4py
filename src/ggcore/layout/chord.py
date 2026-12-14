"""环状 / 弦图布局（B3-CHORD，计划 §6.1，行 27–36）。

本模块只做**几何**：把「若干扇区 + 扇区之间的流量」变成 ``ColumnTable``，
再用现有 ``geom_polygon`` / ``geom_segment`` / ``geom_text`` 绘制。不新增 geom、
不改 ``registry.py``、不改 IR / 渲染器；纯 numpy，不 import pandas / scipy。

坐标契约（与 ``docs/notes/layout.md`` §15 一致）：

- 画布默认是 ``xlim = ylim = (-1, 1)`` 的 ``coord_fixed`` 口径，圆心在原点，
  单位圆上 ``x = r·cosθ``、``y = r·sinθ``；角度用**度**，从 ``+x`` 轴逆时针量。
- 扇区按 ``value``（矩阵的行和 + 列和）分弧；``gap_degree`` 是相邻扇区之间的
  角度缝，``n`` 个扇区共留 ``n`` 条缝，所以总弧长 = ``360 - n·gap``。
- ``direction="clockwise"``（默认，与 circlize ``clock.wise = TRUE`` 一致）时
  扇区从 ``start_degree`` 顺时针排；``"counterclockwise"`` 反过来。
- 每个扇区的 ``x`` 轴范围是 ``[0, 行和 + 列和]``：**入向流量**占
  ``[0, 列和]``，**出向流量**占 ``[列和, 列和 + 行和]``——与 circlize
  ``chordDiagram()`` / 行 122 手写 ``circos.link()`` 的坐标口径一致。
- ribbon 的两条边界是三次 Bézier：端点落在扇区内弧上，控制点取
  ``(1 - link_height) × 端点``（``link_height=1`` 时控制点在圆心）。离散走
  :func:`ggcore.layout.tessellate`，弦高误差按 ``0.15 pt`` 折算成 npc 单位，
  所以 ribbon 边界与理想曲线的偏差 ≤ 0.15 pt。
- 标签锚点在最外圈之外 ``label_pad`` 处，沿切线旋转；左右半圆按 circlize 的
  ``facing`` 规则翻 180°，保证文字不压弧、不上下颠倒。

公开 API：

- :func:`circular_layout`：通用环状布局（扇区 + 轨道），行 29–32 / 35 用；
- :func:`circular_points` / :func:`circular_rect` / :func:`circular_axis`：
  把数据列映射到 ``(θ, r)`` 与轨道里的矩形 / 刻度；
- :func:`chord_layout`：矩阵 / 边表 → 弦图（ribbon + 扇区 + 标签），行 27 / 28 / 33 / 34 / 36 用；
- :func:`link_ribbons`：手动指定「源扇区 x 区间 → 目标扇区 x 区间」的连线（行 33）；
- :func:`ribbon_deviation`：复算 ribbon 边界与理想 Bézier 的最大偏差（pt），
  验收/示例的 ``--check`` 用它打印实测数字。

已知边界：本组件不实现 circlize 的 ``circos.axis()`` 全部细节（minor tick 只做
等分、刻度值不做 R 的 ``pretty()``）；``canvas.xlim`` 那种「只显示圆的一部分」
用调用方的坐标范围裁剪（行 35），不在布局里做视口变换。
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from ggcore.data import ColumnTable
from ggcore.layout import LayoutResult, assemble_table, tessellate

__all__ = [
    "ARC_STEP_DEGREES",
    "ChordFlow",
    "CircularError",
    "chord_layout",
    "circular_axis",
    "circular_layout",
    "circular_points",
    "circular_rect",
    "link_ribbons",
    "ribbon_deviation",
]

#: 圆弧 / 扇区轮廓的采样步长（度）。0.5° 在 r=1 时的弦高约 1e-5 npc，
#: 远小于 0.05° 的端点门槛与 0.15 pt 的曲线门槛。
ARC_STEP_DEGREES = 0.5

#: 画布宽度 288 pt ↔ 2 个 npc 单位（``xlim = (-1, 1)``），所以 1 pt = 1/144。
_PT = 1.0 / 144.0

#: 验收口径：ribbon 边界与理想曲线偏差上限（pt）。
MAX_RIBBON_ERROR_PT = 0.15

#: 默认外半径与标签外推距离（npc）。
DEFAULT_RADIUS = 0.84
DEFAULT_LABEL_PAD = 0.05


class CircularError(ValueError):
    """环状 / 弦图布局的入参错误。"""


# ---------------------------------------------------------------------------
# 小工具：角度、圆弧、Bézier
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ChordFlow:
    """一条流量的角度区间（扇区 1 的出向弧 → 扇区 2 的入向弧）。"""

    source: str
    target: str
    value: float
    source_start: float
    source_end: float
    target_start: float
    target_end: float


def _direction_sign(direction: str) -> float:
    """``clockwise`` → -1，``counterclockwise`` / ``ccw`` → +1。"""
    key = str(direction).strip().lower()
    if key in ("clockwise", "cw"):
        return -1.0
    if key in ("counterclockwise", "anticlockwise", "ccw"):
        return 1.0
    raise CircularError(f"direction 只能是 'clockwise' 或 'counterclockwise'，收到 {direction!r}")


def _arc_points(angle0: float, angle1: float, radius: float, step: float = ARC_STEP_DEGREES):
    """从 ``angle0`` 到 ``angle1`` 的圆弧采样点，含两端。"""
    span = abs(angle1 - angle0)
    steps = max(1, math.ceil(span / step)) if span > 0 else 1
    angles = np.linspace(angle0, angle1, steps + 1, dtype=np.float64)
    radians = np.deg2rad(angles)
    return np.column_stack([radius * np.cos(radians), radius * np.sin(radians)])


def _link_control(point: np.ndarray[Any, Any], other: np.ndarray[Any, Any], height: float):
    """三次 Bézier 的四个控制点：``p``、``(1-h)·p``、``(1-h)·other``、``other``。"""
    keep = 1.0 - height
    return np.stack([point, point * keep, other * keep, other])


def _tessellate_curve(control: np.ndarray[Any, Any]) -> np.ndarray[Any, Any]:
    """三次 Bézier → 折线；弦高误差按 0.15 pt 折算。"""
    curve = np.asarray(control, dtype=np.float64).reshape(1, 4, 2)
    return tessellate(
        curve,
        max_chord_error=MAX_RIBBON_ERROR_PT * _PT,
        min_segments=16,
        max_segments=256,
    )


def _text_angle(theta: float) -> tuple[float, float]:
    """切向文字的角度与 ``hjust``（左上 / 右下两半翻转，文字永不倒置）。

    对应 circlize 的 ``facing = "clockwise" / "reverse.clockwise"``：
    ``θ = 0``（右侧）文字竖排，``θ = 90``（顶部）文字横排。
    """
    tangent = (float(theta) + 90.0 + 180.0) % 360.0 - 180.0
    if tangent > 90.0:
        return tangent - 180.0, 1.0
    if tangent <= -90.0:
        return tangent + 180.0, 0.0
    return tangent, 0.0


def _normalise(values: Any, label: str) -> np.ndarray[Any, Any]:
    """一维 float 数组；非有限值直接报错（布局不接受 NaN / Inf）。"""
    array = np.asarray(values, dtype=np.float64)
    if array.ndim != 1:
        raise CircularError(f"{label} 必须是一维序列，收到形状 {array.shape}")
    if not np.all(np.isfinite(array)):
        raise CircularError(f"{label} 含 NaN / Inf；环状布局不接受非有限值")
    return array


def _values(table: ColumnTable, name: str) -> np.ndarray[Any, Any]:
    return np.asarray(table.column(name).values)


def _stack(tables: Sequence[ColumnTable]) -> ColumnTable:
    """把若干同构 ``ColumnTable`` 纵向拼起来（跳过空表）。"""
    valid = [table for table in tables if table is not None and table.nrows]
    if not valid:
        raise CircularError("没有可拼接的布局表")
    names = valid[0].names
    columns: dict[str, list[np.ndarray[Any, Any]]] = {name: [] for name in names}
    for table in valid:
        missing = [name for name in names if name not in table.names]
        if missing:
            raise CircularError(f"拼接的布局表列不一致：缺 {missing}")
        for name in names:
            columns[name].append(_values(table, name))
    return assemble_table({name: np.concatenate(parts) for name, parts in columns.items()})


# ---------------------------------------------------------------------------
# 扇区的输入与分弧
# ---------------------------------------------------------------------------


def _sector_inputs(
    sectors: Mapping[str, Any] | Sequence[tuple[str, Any]],
    xlim: Mapping[str, tuple[float, float]] | None,
    order: Sequence[str] | None,
) -> list[tuple[str, np.ndarray[Any, Any], tuple[float, float]]]:
    """统一成 ``[(name, values, (xmin, xmax))]``，顺序即绘制顺序。"""
    if isinstance(sectors, Mapping):
        items = list(sectors.items())
    else:
        if isinstance(sectors, (str, bytes)):
            raise CircularError("sectors 必须是 {名字: 数据列} 或 [(名字, 数据列)]，不能是字符串")
        items = [tuple(item) for item in sectors]  # type: ignore[arg-type]
    if not items:
        raise CircularError("sectors 至少要有 1 个扇区")

    names = [str(item[0]) for item in items]
    if len(set(names)) != len(names):
        raise CircularError("扇区名不能重复")

    if order is not None:
        wanted = [str(name) for name in order]
        missing = [name for name in wanted if name not in names]
        if missing:
            raise CircularError(f"order 里的扇区不存在：{missing}")
        position = {name: index for index, name in enumerate(names)}
        # 未在 order 里点名的扇区按原顺序接在后面（与 venn/treemap 的稳定口径一致）。
        items = sorted(
            items,
            key=lambda item: (
                wanted.index(str(item[0]))
                if str(item[0]) in wanted
                else len(wanted) + position[str(item[0])]
            ),
        )

    out: list[tuple[str, np.ndarray[Any, Any], tuple[float, float]]] = []
    for name, values in items:
        key = str(name)
        array = _normalise(values, f"扇区 {key!r}")
        if array.size == 0:
            raise CircularError(f"扇区 {key!r} 没有数据")
        if xlim is not None and key in xlim:
            low, high = (float(xlim[key][0]), float(xlim[key][1]))
        else:
            low, high = float(np.min(array)), float(np.max(array))
            if not high > low:  # 常量列：给一个对称的 1 单位范围，避免零宽扇区
                low, high = low - 0.5, high + 0.5
        if not high > low:
            raise CircularError(f"扇区 {key!r} 的 xlim 必须满足 xmax > xmin")
        out.append((key, array, (low, high)))
    return out


def _sector_angles(
    widths: np.ndarray[Any, Any],
    *,
    start_degree: float,
    gap_degree: float,
    direction: str,
):
    """按 ``widths`` 分弧，返回 ``(start, end, span, mid)`` 四个数组。"""
    if widths.size == 0:
        raise CircularError("至少要有 1 个扇区")
    if not np.all(np.isfinite(widths)) or np.any(widths <= 0):
        raise CircularError(f"扇区宽度必须为正，收到 {widths.tolist()}")
    gaps = float(gap_degree)
    if gaps < 0:
        raise CircularError("gap_degree 不能为负")
    total_gap = gaps * widths.size
    if total_gap >= 360.0:
        raise CircularError(
            f"{widths.size} 个扇区 × gap {gaps}° 已经占满圆周（{total_gap}° ≥ 360°）"
        )
    free = 360.0 - total_gap
    spans = widths / float(np.sum(widths)) * free
    sign = _direction_sign(direction)

    starts = np.empty(widths.size, dtype=np.float64)
    ends = np.empty(widths.size, dtype=np.float64)
    cursor = float(start_degree)
    for index, span in enumerate(spans):
        starts[index] = cursor
        ends[index] = cursor + sign * span
        # 顺时针时角度递减，缝要把游标继续往负方向推（counterclockwise 反之）。
        cursor = ends[index] + sign * gaps
    mids = (starts + ends) / 2.0
    return starts, ends, spans, mids


def _angle_at(sector: Mapping[str, Any], x: Any, sign: float):
    """把扇区 ``x`` 值映射到角度（支持标量 / 数组）。"""
    xmin = float(sector["xmin"])
    xmax = float(sector["xmax"])
    span = float(sector["span"])
    fraction = (np.asarray(x, dtype=np.float64) - xmin) / (xmax - xmin)
    return float(sector["start"]) + sign * span * fraction


def _sector_records(layout: LayoutResult) -> dict[str, dict[str, float]]:
    """``regions`` → ``{扇区名: {start, end, span, xmin, xmax, mid}}``。"""
    regions = layout.regions
    if regions is None:
        raise CircularError("布局没有扇区表（regions）")
    names = _values(regions, "name").tolist()
    starts = _values(regions, "start")
    ends = _values(regions, "end")
    spans = _values(regions, "span")
    xmins = _values(regions, "xmin")
    xmaxs = _values(regions, "xmax")
    mids = _values(regions, "mid")
    return {
        str(name): {
            "start": float(starts[index]),
            "end": float(ends[index]),
            "span": float(spans[index]),
            "xmin": float(xmins[index]),
            "xmax": float(xmaxs[index]),
            "mid": float(mids[index]),
        }
        for index, name in enumerate(names)
    }


def _track_radii(radius: float, tracks: Any, gap: float):
    """轨道外 / 内半径列表（由外向内）；``tracks`` 是高度序列或轨道数。"""
    if isinstance(tracks, (int, np.integer)):
        if int(tracks) < 1:
            raise CircularError("tracks 至少要有 1 条")
        heights = tuple(float(radius) * 0.2 for _ in range(int(tracks)))
    else:
        heights = tuple(float(item) for item in tracks)
        if not heights:
            raise CircularError("tracks 至少要有 1 条")
        if any(height <= 0 for height in heights):
            raise CircularError(f"每条轨道的高度必须为正，收到 {heights}")
    gap = float(gap)
    if gap < 0:
        raise CircularError("track_gap 不能为负")
    total = sum(heights) + gap * (len(heights) - 1)
    if total >= radius - 0.02:
        raise CircularError(f"轨道总高度 {total:.3f} 超过外半径 {radius:.3f}（至少留 0.02 给圆心）")
    radii = []
    outer = float(radius)
    for height in heights:
        inner = outer - height
        radii.append((outer, inner))
        outer = inner - gap
    return tuple(radii)


# ---------------------------------------------------------------------------
# 通用环状布局
# ---------------------------------------------------------------------------


def circular_layout(
    sectors: Mapping[str, Any] | Sequence[tuple[str, Any]],
    *,
    start_degree: float = 0.0,
    gap_degree: float = 1.0,
    direction: str = "clockwise",
    radius: float = DEFAULT_RADIUS,
    tracks: int | Sequence[float] = (0.2,),
    track_gap: float = 0.02,
    order: Sequence[str] | None = None,
    xlim: Mapping[str, tuple[float, float]] | None = None,
    ylim: tuple[float, float] = (0.0, 1.0),
) -> LayoutResult:
    """环状布局：把每个扇区的 ``x`` 轴按范围铺到圆周上，并给每条轨道出环。

    Parameters
    ----------
    sectors:
        ``{扇区名: x 数据列}`` 或 ``[(扇区名, x 数据列)]``。扇区弧长 ∝
        ``xmax - xmin``（``xlim`` 可覆盖）。
    start_degree, gap_degree, direction:
        起始角、扇区间缝（度）、排布方向。
    radius:
        最外圈半径（npc）。
    tracks:
        轨道高度序列（npc，由外向内），或轨道条数（等分 ``0.2·radius``）。
    track_gap:
        轨道之间的径向缝（npc）。
    order:
        扇区绘制顺序（未点名的按输入顺序接在后面）。
    xlim:
        ``{扇区名: (xmin, xmax)}`` 覆盖数据范围。
    ylim:
        轨道内 ``y`` 的映射范围；``circular_points(y=...)`` 用它。

    Returns
    -------
    :class:`~ggcore.layout.LayoutResult`
        ``table`` 是各轨道的环多边形（列 ``x`` / ``y`` / ``group`` /
        ``track`` / ``label`` / ``value``）；``regions`` 是扇区表
        （``name`` / ``start`` / ``end`` / ``span`` / ``xmin`` / ``xmax`` /
        ``mid`` / ``value``）；``meta`` 存半径、轨道与方向。
    """
    inputs = _sector_inputs(sectors, xlim, order)
    names = [name for name, _values, _range in inputs]
    widths = np.array([high - low for _name, _values, (low, high) in inputs], dtype=np.float64)
    starts, ends, spans, mids = _sector_angles(
        widths, start_degree=start_degree, gap_degree=gap_degree, direction=direction
    )
    sign = _direction_sign(direction)
    radii = _track_radii(float(radius), tracks, track_gap)

    ring_x: list[np.ndarray[Any, Any]] = []
    ring_y: list[np.ndarray[Any, Any]] = []
    ring_group: list[np.ndarray[Any, Any]] = []
    ring_track: list[np.ndarray[Any, Any]] = []
    ring_label: list[np.ndarray[Any, Any]] = []
    ring_value: list[np.ndarray[Any, Any]] = []
    for track_index, (outer, inner) in enumerate(radii):
        for sector_index, name in enumerate(names):
            arc_outer = _arc_points(float(starts[sector_index]), float(ends[sector_index]), outer)
            arc_inner = _arc_points(float(ends[sector_index]), float(starts[sector_index]), inner)
            points = np.vstack([arc_outer, arc_inner, arc_outer[:1]])
            count = points.shape[0]
            ring_x.append(points[:, 0])
            ring_y.append(points[:, 1])
            ring_group.append(
                np.full(count, track_index * len(names) + sector_index, dtype=np.float64)
            )
            ring_track.append(np.full(count, track_index, dtype=np.float64))
            ring_label.append(np.full(count, name, dtype=object))
            ring_value.append(np.full(count, float(widths[sector_index]), dtype=np.float64))

    rings = assemble_table(
        {
            "x": np.concatenate(ring_x),
            "y": np.concatenate(ring_y),
            "group": np.concatenate(ring_group),
            "track": np.concatenate(ring_track),
            "label": np.concatenate(ring_label).astype(str),
            "value": np.concatenate(ring_value),
        }
    )
    regions = assemble_table(
        {
            "name": np.array(names, dtype=object).astype(str),
            "start": starts,
            "end": ends,
            "span": spans,
            "mid": mids,
            "value": widths,
            "xmin": np.array([low for _n, _v, (low, _high) in inputs], dtype=np.float64),
            "xmax": np.array([high for _n, _v, (_low, high) in inputs], dtype=np.float64),
        }
    )
    bound = float(radius) + 0.06
    return LayoutResult(
        table=rings,
        bounds=(-bound, -bound, bound, bound),
        order=tuple(range(len(names))),
        kind="circular",
        regions=regions,
        layers={"rings": rings},
        meta={
            "radius": float(radius),
            "tracks": radii,
            "track_gap": float(track_gap),
            "ylim": (float(ylim[0]), float(ylim[1])),
            "direction": "clockwise" if sign < 0 else "counterclockwise",
            "start_degree": float(start_degree),
            "gap_degree": float(gap_degree),
            "sectors": len(names),
            "total_width": float(np.sum(widths)),
            "kind": "circular",
        },
    )


def circular_points(
    layout: LayoutResult,
    sector: str,
    x: Any,
    *,
    y: Any | None = None,
    track: int = 0,
) -> ColumnTable:
    """把 ``(sector, x[, y])`` 映射到画布坐标。

    ``y`` 按布局的 ``ylim`` 归一化到轨道的「内 → 外」；``y=None`` 取轨道中线。
    """
    records = _sector_records(layout)
    key = str(sector)
    if key not in records:
        raise CircularError(f"扇区 {sector!r} 不存在；已有：{', '.join(sorted(records))}")
    record = records[key]
    sign = -1.0 if layout.meta["direction"] == "clockwise" else 1.0
    angles = np.atleast_1d(_angle_at(record, x, sign))
    radii = layout.meta["tracks"]
    if not 0 <= int(track) < len(radii):
        raise CircularError(f"track={track} 超出范围（共 {len(radii)} 条轨道）")
    outer, inner = radii[int(track)]
    if y is None:
        radius = np.full(angles.shape, (outer + inner) / 2.0)
    else:
        ymin, ymax = layout.meta["ylim"]
        if not ymax > ymin:
            raise CircularError("ylim 必须满足 ymax > ymin")
        fraction = (np.asarray(y, dtype=np.float64) - ymin) / (ymax - ymin)
        radius = inner + fraction * (outer - inner)
        radius = np.broadcast_to(radius, angles.shape)
    radians = np.deg2rad(angles)
    return assemble_table(
        {
            "x": radius * np.cos(radians),
            "y": radius * np.sin(radians),
            "theta": angles,
            "r": radius,
        }
    )


def circular_rect(
    layout: LayoutResult,
    sector: str,
    x0: Any,
    x1: Any,
    y0: Any,
    y1: Any,
    *,
    track: int = 0,
) -> ColumnTable:
    """轨道里的「矩形」（沿弧采样的四个角），每行一个闭合多边形。

    用来画柱状条 / 直方图箱 / 扇区里的白条等；半径按 ``y0`` / ``y1`` 经
    ``ylim`` 归一化，角度按 ``x0`` / ``x1`` 映射。行序即输入顺序。
    """
    records = _sector_records(layout)
    key = str(sector)
    if key not in records:
        raise CircularError(f"扇区 {sector!r} 不存在；已有：{', '.join(sorted(records))}")
    record = records[key]
    sign = -1.0 if layout.meta["direction"] == "clockwise" else 1.0
    radii = layout.meta["tracks"]
    if not 0 <= int(track) < len(radii):
        raise CircularError(f"track={track} 超出范围（共 {len(radii)} 条轨道）")
    outer, inner = radii[int(track)]
    ymin, ymax = layout.meta["ylim"]
    if not ymax > ymin:
        raise CircularError("ylim 必须满足 ymax > ymin")

    x0a, x1a, y0a, y1a = np.broadcast_arrays(
        np.asarray(x0, dtype=np.float64),
        np.asarray(x1, dtype=np.float64),
        np.asarray(y0, dtype=np.float64),
        np.asarray(y1, dtype=np.float64),
    )
    x0a = x0a.ravel()
    x1a = x1a.ravel()
    y0a = y0a.ravel()
    y1a = y1a.ravel()
    xs: list[np.ndarray[Any, Any]] = []
    ys: list[np.ndarray[Any, Any]] = []
    groups: list[np.ndarray[Any, Any]] = []
    for index in range(x0a.size):
        angle0 = float(_angle_at(record, x0a[index], sign))
        angle1 = float(_angle_at(record, x1a[index], sign))
        r0 = inner + (y0a[index] - ymin) / (ymax - ymin) * (outer - inner)
        r1 = inner + (y1a[index] - ymin) / (ymax - ymin) * (outer - inner)
        lower = _arc_points(angle0, angle1, float(r0))
        upper = _arc_points(angle1, angle0, float(r1))
        points = np.vstack([lower, upper, lower[:1]])
        xs.append(points[:, 0])
        ys.append(points[:, 1])
        groups.append(np.full(points.shape[0], index, dtype=np.float64))
    return assemble_table(
        {
            "x": np.concatenate(xs),
            "y": np.concatenate(ys),
            "group": np.concatenate(groups),
        }
    )


def circular_axis(
    layout: LayoutResult,
    *,
    track: int = 0,
    major: int | Sequence[float] = 4,
    minor: int = 1,
    length: float = 0.03,
    minor_length: float = 0.015,
    label_pad: float = 0.02,
    labels: bool = True,
    direction: str = "outside",
    only: Sequence[str] | None = None,
    label_format: Any | None = None,
) -> dict[str, ColumnTable]:
    """沿每个扇区画刻度线与刻度标签（circlize ``circos.axis()`` 的最小版）。

    ``direction="outside"`` 从轨道外缘向外画（circlize 的 ``h="top"``），
    ``"inside"`` 从轨道内缘向内画（``h="bottom"``，行 35 用）。

    Returns
    -------
    dict
        ``{"ticks": ColumnTable, "labels": ColumnTable}``；刻度是 ``segment`` 的
        列（``x`` / ``y`` / ``xend`` / ``yend`` / ``major`` / ``value`` /
        ``sector``），标签列是 ``x`` / ``y`` / ``label`` / ``angle`` /
        ``hjust`` / ``value`` / ``sector``。``sector`` / ``value`` 只给验收
        断言用（例如「每扇区最大 major 刻度」），不参与绘制。
    """
    records = _sector_records(layout)
    radii = layout.meta["tracks"]
    if not 0 <= int(track) < len(radii):
        raise CircularError(f"track={track} 超出范围（共 {len(radii)} 条轨道）")
    outer, inner = radii[int(track)]
    if direction not in ("outside", "inside"):
        raise CircularError(f"direction 只能是 'outside' 或 'inside'，收到 {direction!r}")
    if direction == "inside":
        outer = inner
        sign_tick = -1.0
    else:
        sign_tick = 1.0
    sign = -1.0 if layout.meta["direction"] == "clockwise" else 1.0
    tick_rows: list[tuple[float, float, float, float, float, float, str]] = []
    label_rows: list[tuple[float, float, str, float, float, float, str]] = []

    def _format(value: float) -> str:
        if label_format is not None:
            return str(label_format(value))
        return f"{value:g}"

    wanted = None if only is None else {str(item) for item in only}
    for name, record in records.items():
        if wanted is not None and name not in wanted:
            continue
        xmin = record["xmin"]
        xmax = record["xmax"]
        if isinstance(major, (int, np.integer)):
            if int(major) <= 0:
                continue
            major_values = np.linspace(xmin, xmax, int(major) + 1)
        else:
            major_values = np.asarray([float(item) for item in major], dtype=np.float64)
            keep = (major_values >= xmin - 1e-12) & (major_values <= xmax + 1e-12)
            major_values = major_values[keep]
        for value in major_values:
            angle = float(_angle_at(record, value, sign))
            radians = math.radians(angle)
            cos, sin = math.cos(radians), math.sin(radians)
            end_radius = outer + sign_tick * length
            tick_rows.append(
                (
                    outer * cos,
                    outer * sin,
                    end_radius * cos,
                    end_radius * sin,
                    1.0,
                    float(value),
                    name,
                )
            )
            if labels:
                radius = outer + sign_tick * (length + label_pad)
                label_angle, hjust = _text_angle(angle)
                label_rows.append(
                    (
                        radius * cos,
                        radius * sin,
                        _format(float(value)),
                        label_angle,
                        hjust,
                        float(value),
                        name,
                    )
                )
        if minor and len(major_values) >= 2:
            for index in range(len(major_values) - 1):
                left = float(major_values[index])
                right = float(major_values[index + 1])
                for step in range(1, int(minor) + 1):
                    value = left + (right - left) * step / (int(minor) + 1)
                    angle = float(_angle_at(record, value, sign))
                    radians = math.radians(angle)
                    cos, sin = math.cos(radians), math.sin(radians)
                    end_radius = outer + sign_tick * minor_length
                    tick_rows.append(
                        (
                            outer * cos,
                            outer * sin,
                            end_radius * cos,
                            end_radius * sin,
                            0.0,
                            float(value),
                            name,
                        )
                    )

    if not tick_rows:
        raise CircularError("没有生成任何刻度（检查 major / 扇区范围）")
    ticks = assemble_table(
        {
            "x": np.array([row[0] for row in tick_rows], dtype=np.float64),
            "y": np.array([row[1] for row in tick_rows], dtype=np.float64),
            "xend": np.array([row[2] for row in tick_rows], dtype=np.float64),
            "yend": np.array([row[3] for row in tick_rows], dtype=np.float64),
            "major": np.array([row[4] for row in tick_rows], dtype=np.float64),
            "value": np.array([row[5] for row in tick_rows], dtype=np.float64),
            "sector": np.array([row[6] for row in tick_rows], dtype=object).astype(str),
        }
    )
    if label_rows:
        label_table = assemble_table(
            {
                "x": np.array([row[0] for row in label_rows], dtype=np.float64),
                "y": np.array([row[1] for row in label_rows], dtype=np.float64),
                "label": np.array([row[2] for row in label_rows], dtype=object).astype(str),
                "angle": np.array([row[3] for row in label_rows], dtype=np.float64),
                "hjust": np.array([row[4] for row in label_rows], dtype=np.float64),
                "value": np.array([row[5] for row in label_rows], dtype=np.float64),
                "sector": np.array([row[6] for row in label_rows], dtype=object).astype(str),
            }
        )
    else:
        label_table = assemble_table(
            {
                "x": np.zeros(0),
                "y": np.zeros(0),
                "label": np.zeros(0, dtype=object).astype(str),
                "angle": np.zeros(0),
                "hjust": np.zeros(0),
                "value": np.zeros(0),
                "sector": np.zeros(0, dtype=object).astype(str),
            }
        )
    return {"ticks": ticks, "labels": label_table}


# ---------------------------------------------------------------------------
# 弦图
# ---------------------------------------------------------------------------


def _coerce_matrix(
    matrix: Any,
    *,
    names: Any | None,
) -> tuple[np.ndarray[Any, Any], tuple[str, ...], tuple[str, ...]]:
    """二维矩阵 / 映射的映射 → ``(values, row_names, col_names)``。"""
    if isinstance(matrix, Mapping):
        rows = [str(key) for key in matrix]
        col_names: list[str] = []
        for key in rows:
            inner = matrix[key]
            if not isinstance(inner, Mapping):
                raise CircularError(f"matrix[{key!r}] 必须是 {{列名: 数值}}")
            for column in inner:
                if str(column) not in col_names:
                    col_names.append(str(column))
        if not rows or not col_names:
            raise CircularError("matrix 映射不能为空")
        values = np.zeros((len(rows), len(col_names)), dtype=np.float64)
        for i, row in enumerate(rows):
            for j, column in enumerate(col_names):
                values[i, j] = float(matrix[row].get(column, 0.0))
        row_names = rows
    else:
        values = np.asarray(matrix, dtype=np.float64)
        if values.ndim != 2 or 0 in values.shape:
            raise CircularError(f"matrix 必须是二维非空数组，收到形状 {values.shape}")
        if values.shape[0] == values.shape[1]:
            # 未命名的方阵按一个扇区处理（行、列共用一份名字），否则会被
            # 当成「行名 ≠ 列名」的非方阵，凭空多出一倍的扇区。
            shared = [str(index + 1) for index in range(values.shape[0])]
            row_names = list(shared)
            col_names = list(shared)
        else:
            row_names = [f"row-{index + 1}" for index in range(values.shape[0])]
            col_names = [f"col-{index + 1}" for index in range(values.shape[1])]

    if names is not None:
        if isinstance(names, (str, bytes)):
            raise CircularError("names 不能是单个字符串")
        candidates = list(names)
        paired = len(candidates) == 2 and all(
            isinstance(item, (Sequence, np.ndarray)) and not isinstance(item, (str, bytes))
            for item in candidates
        )
        if paired:
            row_names = [str(item) for item in candidates[0]]
            col_names = [str(item) for item in candidates[1]]
        else:
            given = [str(item) for item in candidates]
            if not (len(given) == len(row_names) == len(col_names)):
                raise CircularError(
                    f"names 需要 {len(row_names)} 个名字（方阵），"
                    f"或 (行名, 列名) 一对，收到 {len(given)} 个"
                )
            row_names = given
            col_names = given

    if len(set(row_names)) != len(row_names) or len(set(col_names)) != len(col_names):
        raise CircularError("行名 / 列名各自不能重复")
    if not np.all(np.isfinite(values)):
        raise CircularError("matrix 含 NaN / Inf")
    if np.any(values < 0):
        raise CircularError("matrix 不能有负流量（chordDiagram 只收非负值）")
    if float(np.sum(values)) <= 0:
        raise CircularError("matrix 全为 0，没有可画的流量")
    return values, tuple(row_names), tuple(col_names)


def chord_layout(
    matrix: Any = None,
    *,
    edges: Iterable[Sequence[Any]] | None = None,
    names: Any | None = None,
    start_degree: float = 90.0,
    gap_degree: float = 1.0,
    direction: str = "clockwise",
    radius: float = DEFAULT_RADIUS,
    track_height: float = 0.1,
    link_height: float = 1.0,
    self_links: bool = True,
    reduce: float | None = None,
    link_order: str = "source",
    label_pad: float = DEFAULT_LABEL_PAD,
) -> LayoutResult:
    """从流量矩阵 / 边表画弦图。

    Parameters
    ----------
    matrix:
        二维非负矩阵（行 = 起点、列 = 终点），或 ``{起点: {终点: 值}}``。
        行名 / 列名相同（方阵）时两边共用一个扇区；否则行、列分别是扇区。
    edges:
        ``[(起点, 终点, 值)]``；与 ``matrix`` 二选一。重复边按 ``table()`` 的
        口径**求和**。
    names:
        方阵传名字序列；非方阵传 ``(行名, 列名)``。
    start_degree, gap_degree, direction:
        与 :func:`circular_layout` 同义。
    track_height:
        扇区轨道占用的径向宽度（npc）；ribbon 从轨道内缘出发。
    link_height:
        Bézier 控制点的「向心」程度：0 = 控制点在端点上（近直弦），
        1 = 控制点在圆心（默认，经典弦图）。
    self_links:
        是否画对角线上的自环。
    reduce:
        只画 ``≥ reduce`` 的流量；被丢掉的流量**不再占用**弧位（留出空档），
        与 circlize 先定扇区、后按阈值筛流量的口径一致。扇区大小不变。
    link_order:
        ``"source"``（矩阵行序）或 ``"value"``（流量降序 + 稳定，行 27 用）。
    label_pad:
        扇区标签锚点外推距离（npc）。

    Returns
    -------
    :class:`~ggcore.layout.LayoutResult`
        ``table`` 是 ribbon 多边形（``x`` / ``y`` / ``group`` / ``label`` /
        ``value`` / ``source`` / ``target`` / ``flow``）；``layers["sectors"]``
        是扇区环，``layers["flows"]`` 是每条流量的角度区间，
        ``layers["labels"]`` 是标签锚点。
    """
    if (matrix is None) == (edges is None):
        raise CircularError("matrix 与 edges 必须二选一")

    if edges is not None:
        edge_rows = [tuple(item) for item in edges]
        if not edge_rows:
            raise CircularError("edges 不能为空")
        row_names: list[str] = []
        col_names: list[str] = []
        for item in edge_rows:
            if len(item) != 3:
                raise CircularError(f"edges 的每一项必须是 (起点, 终点, 值)，收到 {item!r}")
            source, target = str(item[0]), str(item[1])
            if source not in row_names:
                row_names.append(source)
            if target not in col_names:
                col_names.append(target)
        if set(row_names) != set(col_names):
            missing = sorted(set(row_names) ^ set(col_names))
            raise CircularError(
                f"边表必须是同一批节点的方阵；只在起点/终点一侧出现的节点：{missing}"
            )
        # 边表是方阵：行、列共用同一份节点顺序（首次出现顺序），否则
        # ``row_names != col_names`` 会被误判成非方阵。
        union = list(dict.fromkeys([*row_names, *col_names]))
        row_names = union
        col_names = union
        values = np.zeros((len(union), len(union)), dtype=np.float64)
        index = {name: position for position, name in enumerate(union)}
        for source, target, value in edge_rows:
            number = float(value)
            if not math.isfinite(number) or number < 0:
                raise CircularError(f"边 {source!r} → {target!r} 的值必须是非负有限数")
            values[index[str(source)], index[str(target)]] += number
        if names is not None:
            _, row_names_t, col_names_t = _coerce_matrix(values, names=names)
            row_names = list(row_names_t)
            col_names = list(col_names_t)
    else:
        values, row_names, col_names = _coerce_matrix(matrix, names=names)

    square = tuple(row_names) == tuple(col_names)
    if not square and set(row_names) & set(col_names):
        overlap = sorted(set(row_names) & set(col_names))
        raise CircularError(
            f"非方阵里行名与列名不能重名（{overlap}）；否则一个扇区会同时代表起点和终点"
        )

    row_sums = values.sum(axis=1)
    col_sums = values.sum(axis=0)
    sector_names = list(dict.fromkeys([*row_names, *col_names]))
    row_index = {name: index for index, name in enumerate(row_names)}
    col_index = {name: index for index, name in enumerate(col_names)}
    row_sum_of = {
        name: float(row_sums[row_index[name]]) if name in row_index else 0.0
        for name in sector_names
    }
    col_sum_of = {
        name: float(col_sums[col_index[name]]) if name in col_index else 0.0
        for name in sector_names
    }
    totals = {name: row_sum_of[name] + col_sum_of[name] for name in sector_names}
    for name, total in totals.items():
        if total <= 0:
            raise CircularError(f"扇区 {name!r} 的总流量为 0，无法分弧")

    base = circular_layout(
        {name: np.array([0.0, totals[name]]) for name in sector_names},
        start_degree=start_degree,
        gap_degree=gap_degree,
        direction=direction,
        radius=radius,
        tracks=(track_height,),
        track_gap=0.0,
        xlim={name: (0.0, totals[name]) for name in sector_names},
    )
    record_map = _sector_records(base)
    sign = -1.0 if base.meta["direction"] == "clockwise" else 1.0
    inner_radius = float(base.meta["tracks"][0][1])

    # 先按矩阵序排流量，再按 link_order 重排；弧位仍按矩阵序累积（源/目标各自）。
    incoming = {name: 0.0 for name in sector_names}
    outgoing = {name: col_sum_of[name] for name in sector_names}
    flows: list[ChordFlow] = []
    for source in row_names:
        for target in col_names:
            value = float(values[row_index[source], col_index[target]])
            if value <= 0:
                continue
            if not self_links and source == target:
                continue
            if reduce is not None and value < float(reduce):
                continue
            source_sector = record_map[source]
            target_sector = record_map[target]
            source_start = float(_angle_at(source_sector, outgoing[source], sign))
            source_end = float(_angle_at(source_sector, outgoing[source] + value, sign))
            target_start = float(_angle_at(target_sector, incoming[target], sign))
            target_end = float(_angle_at(target_sector, incoming[target] + value, sign))
            outgoing[source] += value
            incoming[target] += value
            flows.append(
                ChordFlow(
                    source=source,
                    target=target,
                    value=value,
                    source_start=source_start,
                    source_end=source_end,
                    target_start=target_start,
                    target_end=target_end,
                )
            )
    if not flows:
        raise CircularError("没有满足条件的流量（检查 reduce / self_links）")
    if link_order not in ("source", "value"):
        raise CircularError("link_order 只能是 'source' 或 'value'")
    if link_order == "value":
        order_index = sorted(range(len(flows)), key=lambda index: (-flows[index].value, index))
        flows = [flows[index] for index in order_index]

    ribbon_x: list[np.ndarray[Any, Any]] = []
    ribbon_y: list[np.ndarray[Any, Any]] = []
    ribbon_group: list[np.ndarray[Any, Any]] = []
    ribbon_label: list[np.ndarray[Any, Any]] = []
    ribbon_value: list[np.ndarray[Any, Any]] = []
    ribbon_source: list[np.ndarray[Any, Any]] = []
    ribbon_target: list[np.ndarray[Any, Any]] = []
    for index, flow in enumerate(flows):
        arc_source = _arc_points(flow.source_start, flow.source_end, inner_radius)
        arc_target = _arc_points(flow.target_start, flow.target_end, inner_radius)
        control_out = _link_control(arc_source[-1], arc_target[0], float(link_height))
        control_back = _link_control(arc_target[-1], arc_source[0], float(link_height))
        edge_out = _tessellate_curve(control_out)
        edge_back = _tessellate_curve(control_back)
        points = np.vstack([arc_source, edge_out[1:], arc_target, edge_back[1:], arc_source[:1]])
        count = points.shape[0]
        ribbon_x.append(points[:, 0])
        ribbon_y.append(points[:, 1])
        ribbon_group.append(np.full(count, index, dtype=np.float64))
        ribbon_label.append(np.full(count, flow.source, dtype=object))
        ribbon_value.append(np.full(count, flow.value, dtype=np.float64))
        ribbon_source.append(np.full(count, flow.source, dtype=object))
        ribbon_target.append(np.full(count, flow.target, dtype=object))

    ribbons = assemble_table(
        {
            "x": np.concatenate(ribbon_x),
            "y": np.concatenate(ribbon_y),
            "group": np.concatenate(ribbon_group),
            "label": np.concatenate(ribbon_label).astype(str),
            "value": np.concatenate(ribbon_value),
            "source": np.concatenate(ribbon_source).astype(str),
            "target": np.concatenate(ribbon_target).astype(str),
            "flow": np.concatenate(ribbon_group),
        }
    )

    labels = assemble_table(
        {
            "x": np.array(
                [
                    (radius + label_pad) * math.cos(math.radians(record_map[name]["mid"]))
                    for name in sector_names
                ],
                dtype=np.float64,
            ),
            "y": np.array(
                [
                    (radius + label_pad) * math.sin(math.radians(record_map[name]["mid"]))
                    for name in sector_names
                ],
                dtype=np.float64,
            ),
            "label": np.array(sector_names, dtype=object).astype(str),
            "angle": np.array(
                [_text_angle(record_map[name]["mid"])[0] for name in sector_names],
                dtype=np.float64,
            ),
            "hjust": np.array(
                [_text_angle(record_map[name]["mid"])[1] for name in sector_names],
                dtype=np.float64,
            ),
            "mid": np.array([record_map[name]["mid"] for name in sector_names], dtype=np.float64),
        }
    )

    flows_table = assemble_table(
        {
            "source": np.array([flow.source for flow in flows], dtype=object).astype(str),
            "target": np.array([flow.target for flow in flows], dtype=object).astype(str),
            "value": np.array([flow.value for flow in flows], dtype=np.float64),
            "source_start": np.array([flow.source_start for flow in flows], dtype=np.float64),
            "source_end": np.array([flow.source_end for flow in flows], dtype=np.float64),
            "target_start": np.array([flow.target_start for flow in flows], dtype=np.float64),
            "target_end": np.array([flow.target_end for flow in flows], dtype=np.float64),
        }
    )

    sectors = base.table
    bound = float(radius) + float(label_pad) + 0.05
    total_flow = float(np.sum([flow.value for flow in flows]))
    return LayoutResult(
        table=ribbons,
        bounds=(-bound, -bound, bound, bound),
        order=tuple(range(len(sector_names))),
        kind="chord",
        regions=base.regions,
        layers={"sectors": sectors, "flows": flows_table, "labels": labels, "rings": sectors},
        meta={
            "kind": "chord",
            "radius": float(radius),
            "inner_radius": inner_radius,
            "tracks": base.meta["tracks"],
            "ylim": base.meta["ylim"],
            "track_height": float(track_height),
            "link_height": float(link_height),
            "direction": base.meta["direction"],
            "start_degree": float(start_degree),
            "gap_degree": float(gap_degree),
            "label_pad": float(label_pad),
            "sectors": len(sector_names),
            "flows": len(flows),
            "total_value": float(np.sum(values)),
            "drawn_value": total_flow,
            "links_total": int(np.count_nonzero(values)),
            "square": square,
        },
    )


def link_ribbons(
    layout: LayoutResult,
    links: Iterable[Any],
    *,
    link_height: float = 1.0,
    min_width: float = 0.5,
) -> ColumnTable:
    """手动连线：``(源扇区, 源 x0, 源 x1, 目标扇区, 目标 x0, 目标 x1[, 标签])``。

    ``x0 == x1`` 的「点连接」会按 ``min_width`` 度扩成一条细带（circlize 的
    ``circos.link()`` 也是这个视觉结果）。返回 ribbon 多边形表（``x`` / ``y`` /
    ``group`` / ``label``），行 33 用。
    """
    records = _sector_records(layout)
    inner_radius = float(layout.meta.get("inner_radius", layout.meta["radius"]))
    sign = -1.0 if layout.meta["direction"] == "clockwise" else 1.0
    items = list(links)
    if not items:
        raise CircularError("links 不能为空")

    xs: list[np.ndarray[Any, Any]] = []
    ys: list[np.ndarray[Any, Any]] = []
    groups: list[np.ndarray[Any, Any]] = []
    labels: list[np.ndarray[Any, Any]] = []
    for index, item in enumerate(items):
        if isinstance(item, Mapping):
            source = str(item["source"])
            target = str(item["target"])
            source_x = tuple(item["source_x"])
            target_x = tuple(item["target_x"])
            label = str(item.get("label", f"{source}->{target}"))
        else:
            row = list(item)
            if len(row) not in (6, 7):
                raise CircularError(f"links 的每一项必须是 6 / 7 元组，收到 {row!r}")
            source, source_x0, source_x1, target, target_x0, target_x1 = row[:6]
            source = str(source)
            target = str(target)
            source_x = (float(source_x0), float(source_x1))
            target_x = (float(target_x0), float(target_x1))
            label = str(row[6]) if len(row) == 7 else f"{source}->{target}"
        for name in (source, target):
            if name not in records:
                raise CircularError(f"扇区 {name!r} 不存在；已有：{', '.join(sorted(records))}")

        def _angles(record: Mapping[str, Any], span: tuple[float, float]) -> tuple[float, float]:
            low, high = (float(span[0]), float(span[1]))
            if high < low:
                low, high = high, low
            # circos.link 会把越界坐标收回扇区范围；这里同样 clamp，避免连线
            # 跨过扇区之间的缝。
            low = min(max(low, float(record["xmin"])), float(record["xmax"]))
            high = min(max(high, float(record["xmin"])), float(record["xmax"]))
            angle_low = float(_angle_at(record, low, sign))
            angle_high = float(_angle_at(record, high, sign))
            if abs(angle_high - angle_low) < min_width:
                middle = (angle_low + angle_high) / 2.0
                angle_low = middle - min_width / 2.0
                angle_high = middle + min_width / 2.0
            return angle_low, angle_high

        source_angle0, source_angle1 = _angles(records[source], source_x)
        target_angle0, target_angle1 = _angles(records[target], target_x)
        arc_source = _arc_points(source_angle0, source_angle1, inner_radius)
        arc_target = _arc_points(target_angle0, target_angle1, inner_radius)
        edge_out = _tessellate_curve(
            _link_control(arc_source[-1], arc_target[0], float(link_height))
        )
        edge_back = _tessellate_curve(
            _link_control(arc_target[-1], arc_source[0], float(link_height))
        )
        points = np.vstack([arc_source, edge_out[1:], arc_target, edge_back[1:], arc_source[:1]])
        count = points.shape[0]
        xs.append(points[:, 0])
        ys.append(points[:, 1])
        groups.append(np.full(count, index, dtype=np.float64))
        labels.append(np.full(count, label, dtype=object))
    return assemble_table(
        {
            "x": np.concatenate(xs),
            "y": np.concatenate(ys),
            "group": np.concatenate(groups),
            "label": np.concatenate(labels).astype(str),
        }
    )


# ---------------------------------------------------------------------------
# 验收：ribbon 边界偏差
# ---------------------------------------------------------------------------


def _point_to_polyline(points: np.ndarray[Any, Any], polyline: np.ndarray[Any, Any]) -> float:
    """点到折线的最短距离的最大值（``points`` 与 ``polyline`` 都是 ``(n, 2)``）。"""
    starts = polyline[:-1]
    ends = polyline[1:]
    deltas = ends - starts
    length_sq = np.sum(deltas * deltas, axis=1)
    length_sq = np.where(length_sq <= 0, 1e-30, length_sq)
    # (m 点, k 段)
    relative = points[:, None, :] - starts[None, :, :]
    t = np.sum(relative * deltas[None, :, :], axis=2) / length_sq[None, :]
    t = np.clip(t, 0.0, 1.0)
    projections = starts[None, :, :] + t[:, :, None] * deltas[None, :, :]
    distances = np.linalg.norm(points[:, None, :] - projections, axis=2)
    return float(np.min(distances, axis=1).max())


def ribbon_deviation(layout: LayoutResult, *, samples: int = 200) -> float:
    """复算每条 ribbon 的两条边界与理想 Bézier 的最大偏差（**pt**）。

    理想曲线 = 端点取自 ``layers["flows"]`` 的角度区间、控制点按
    ``link_height`` 生成的三次 Bézier；实际曲线 = ``table`` 里该 ``group`` 的
    多边形。偏差取「理想采样点到实际折线的最短距离」的最大值。
    """
    if layout.kind != "chord":
        raise CircularError("ribbon_deviation 只接受 chord_layout() 的输出")
    flows = layout.layer("flows")
    inner_radius = float(layout.meta["inner_radius"])
    height = float(layout.meta["link_height"])
    table = layout.table
    groups = _values(table, "group")
    xs = _values(table, "x")
    ys = _values(table, "y")
    sources = _values(flows, "source_start")
    sources_end = _values(flows, "source_end")
    targets = _values(flows, "target_start")
    targets_end = _values(flows, "target_end")
    worst = 0.0
    for index in range(flows.nrows):
        mask = groups == float(index)
        polyline = np.column_stack([xs[mask], ys[mask]])
        arc_source = _arc_points(float(sources[index]), float(sources_end[index]), inner_radius)
        arc_target = _arc_points(float(targets[index]), float(targets_end[index]), inner_radius)
        for start, end in (
            (arc_source[-1], arc_target[0]),
            (arc_target[-1], arc_source[0]),
        ):
            control = _link_control(start, end, height)
            t = np.linspace(0.0, 1.0, samples)
            u = 1.0 - t
            ideal = (
                (u**3)[:, None] * control[0]
                + (3.0 * u**2 * t)[:, None] * control[1]
                + (3.0 * u * t**2)[:, None] * control[2]
                + (t**3)[:, None] * control[3]
            )
            worst = max(worst, _point_to_polyline(ideal, polyline))
    return worst / _PT
