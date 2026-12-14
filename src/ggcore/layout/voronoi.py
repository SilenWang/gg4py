"""B3-VORONOI · Voronoi 树图布局（SIL-1226 / 计划 §6.5，SIL-1196 行 136）。

纯 numpy 的无权重 Voronoi 划分：Bowyer–Watson Delaunay 三角剖分 → 按 Delaunay
邻接把每个种子裁剪成 Voronoi 单元（父多边形是任意凸多边形）→ 固定轮数 Lloyd
松弛。层级树图把父单元继续递归划分，输出
:class:`~ggcore.layout.LayoutResult`：主几何表交给 ``geom_polygon``，标签图层交给
``geom_text``；不改 IR、不改渲染器、不新增 geom。

**这是无权版本**：单元面积只由种子位置决定，不保证与输入 ``value`` 严格成正比。
要严格成正比需要加权的 power diagram（乘性 / 加性加权 Voronoi）；本模块是纯质心
Lloyd，``value`` 只用于 ``target_area`` / ``area_error`` 的目标面积对照与误差统计，
不驱动几何。硬约束只有三条：单元凸、单元面积和 = 父区域、种子落在自己的单元内。
与源站加权版的差异见 ``docs/notes/layout.md`` §12.4；加权版不在 SIL-1226 范围内。

退化输入（计划 §6.5 的风险项）全部显式处理，且扰动是确定性的（固定种子）：

- 重合种子：按 ``seed`` 抽固定偏移（幅度 ``1e-3 × 父区域尺度``）把它们分开；
- 共线种子（n ≥ 4）：沿主轴的垂直方向做固定种子的扰动；
- n < 4：不跑 Delaunay，直接用全部两两垂直平分线裁剪（共线也精确定义）；
- 单父区域（n = 1）：单元就是父多边形本身。

Delaunay 仍可能因浮点退化失败：此时回退到「对所有点两两裁剪」——它不依赖
三角剖分，结果与 Delaunay 邻接裁剪一致，只是慢一点；回退次数进 ``meta``。
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from ggcore.data import ColumnTable
from ggcore.layout import LayoutResult, column_table

__all__ = [
    "DEFAULT_LLOYD_ROUNDS",
    "VoronoiCells",
    "VoronoiError",
    "delaunay",
    "lloyd_relax",
    "voronoi_cells",
    "voronoi_treemap",
]

#: 默认 Lloyd 轮数：固定值，跨进程一致；轮数越多单元越接近质心 VORONOI。
DEFAULT_LLOYD_ROUNDS = 12

#: 重合 / 共线的相对容差（以父区域跨度为尺度）。
_DUPLICATE_TOL = 1e-9
_COLLINEAR_TOL = 1e-10

#: 退化扰动幅度（相对父区域跨度）。1e-3 足够让 Bowyer–Watson 条件良好，又小到
#: 不改变「面积和 = 父区域」这条硬约束。
_JITTER_FRACTION = 1e-3

#: 半平面裁剪 / 几何判断的相对容差。
_EPS = 1e-12

#: Delaunay 内切圆判定的相对容差（det 的量纲是长度的四次方）。
_INCIRCLE_TOL = 1e-14


class VoronoiError(ValueError):
    """Voronoi 布局的入参错误或数值退化。"""


@dataclass(frozen=True, slots=True)
class VoronoiCells:
    """一次无权 Voronoi 划分的结果。

    Attributes
    ----------
    seeds:
        ``(n, 2)`` 实际参与计算的种子点（退化输入已按固定种子扰动过）。
    cells:
        每个种子的单元，``(k, 2)`` 的逆时针凸多边形（已裁剪到 ``boundary``）。
    areas:
        每个单元的面积（鞋带公式，正数）。
    boundary:
        父多边形 ``(m, 2)``，逆时针。
    neighbours:
        每个种子的 Delaunay 邻接（n < 4 或回退到两两裁剪时是全部其它点）。
    perturbed:
        种子是否被扰动过（重合 / 共线）。
    duplicate_count:
        被判定为重合、并做了扰动的种子个数。
    collinear:
        原始种子是否共线（仅 n ≥ 4 时检测）。
    fallback:
        Delaunay 邻接裁剪是否回退到了「两两裁剪」。
    jitter:
        实际使用的扰动幅度（未扰动为 0）。
    """

    seeds: np.ndarray[Any, Any]
    cells: tuple[np.ndarray[Any, Any], ...]
    areas: np.ndarray[Any, Any]
    boundary: np.ndarray[Any, Any]
    neighbours: tuple[tuple[int, ...], ...]
    perturbed: bool = False
    duplicate_count: int = 0
    collinear: bool = False
    fallback: bool = False
    jitter: float = 0.0

    @property
    def area_sum(self) -> float:
        """全部单元面积之和。"""
        return float(self.areas.sum())

    @property
    def boundary_area(self) -> float:
        """父多边形面积。"""
        return _polygon_area(self.boundary)


# ---------------------------------------------------------------------------
# 几何工具
# ---------------------------------------------------------------------------


def _rectangle(xlim: tuple[float, float], ylim: tuple[float, float]) -> np.ndarray[Any, Any]:
    xmin, xmax = _range(xlim, "xlim")
    ymin, ymax = _range(ylim, "ylim")
    return np.array([[xmin, ymin], [xmax, ymin], [xmax, ymax], [xmin, ymax]], dtype=np.float64)


def _range(bounds: tuple[float, float], name: str) -> tuple[float, float]:
    low, high = (float(bound) for bound in bounds)
    if not (math.isfinite(low) and math.isfinite(high)):
        raise VoronoiError(f"{name} 必须是有限数，收到 {bounds!r}")
    if not high > low:
        raise VoronoiError(f"{name} 必须满足下界 < 上界，收到 {bounds!r}")
    return low, high


def _boundary_array(boundary: Any) -> np.ndarray[Any, Any]:
    """把父多边形规整成 ``(m, 2)`` float64 逆时针数组。"""
    points = np.asarray(boundary, dtype=np.float64)
    if points.ndim != 2 or points.shape[1] != 2:
        raise VoronoiError(f"父多边形必须是 (m, 2)，收到 {points.shape}")
    points = _clean_polygon(points)
    if points.shape[0] < 3:
        raise VoronoiError("父多边形至少要有 3 个不重合顶点")
    if _polygon_area(points) < 0.0:
        points = points[::-1].copy()
    return points


def _polygon_area(polygon: np.ndarray[Any, Any]) -> float:
    x = polygon[:, 0]
    y = polygon[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def _polygon_centroid(polygon: np.ndarray[Any, Any]) -> np.ndarray[Any, Any]:
    x = polygon[:, 0]
    y = polygon[:, 1]
    cross = x * np.roll(y, -1) - np.roll(x, -1) * y
    double_area = float(cross.sum())
    if abs(double_area) <= 1e-300:
        return polygon.mean(axis=0)
    factor = 1.0 / (3.0 * double_area)
    cx = float(np.dot(x + np.roll(x, -1), cross)) * factor
    cy = float(np.dot(y + np.roll(y, -1), cross)) * factor
    return np.array([cx, cy], dtype=np.float64)


def _orientation(
    a: np.ndarray[Any, Any], b: np.ndarray[Any, Any], c: np.ndarray[Any, Any]
) -> float:
    """``(b - a) × (c - a)``；> 0 表示 a → b → c 逆时针。"""
    return float((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))


def _point_in_convex(point: np.ndarray[Any, Any], polygon: np.ndarray[Any, Any]) -> bool:
    """点是否在逆时针凸多边形内（含边界，带相对容差）。"""
    if polygon.shape[0] < 3:
        return False
    tolerance = _EPS * max(_polygon_scale(polygon) ** 2, 1e-300)
    for index in range(polygon.shape[0]):
        a = polygon[index]
        b = polygon[(index + 1) % polygon.shape[0]]
        if _orientation(a, b, point) < -tolerance:
            return False
    return True


def _polygon_scale(polygon: np.ndarray[Any, Any]) -> float:
    span = np.ptp(polygon, axis=0)
    return float(max(span[0], span[1], 1e-300))


def _clean_polygon(polygon: np.ndarray[Any, Any]) -> np.ndarray[Any, Any]:
    """去掉连续重复点与闭合重复点；不重排顶点。"""
    points = np.asarray(polygon, dtype=np.float64)
    if points.ndim != 2 or points.shape[1] != 2 or points.shape[0] == 0:
        return points.reshape((-1, 2))
    scale = _polygon_scale(points)
    tolerance = _EPS * max(scale, 1e-300)
    kept: list[np.ndarray[Any, Any]] = []
    for point in points:
        if not kept or float(np.hypot(*(point - kept[-1]))) > tolerance:
            kept.append(point)
    if len(kept) > 1 and float(np.hypot(*(kept[0] - kept[-1]))) <= tolerance:
        kept.pop()
    return np.asarray(kept, dtype=np.float64)


def _clip_halfplane(
    polygon: np.ndarray[Any, Any], normal: np.ndarray[Any, Any], offset: float
) -> np.ndarray[Any, Any]:
    """Sutherland–Hodgman：保留 ``normal · x <= offset`` 的一侧。"""
    count = polygon.shape[0]
    if count == 0:
        return polygon.reshape((0, 2))
    scale = _polygon_scale(polygon)
    tolerance = _EPS * max(scale, 1e-300)
    output: list[np.ndarray[Any, Any]] = []
    for index in range(count):
        current = polygon[index]
        following = polygon[(index + 1) % count]
        current_value = float(np.dot(normal, current)) - offset
        following_value = float(np.dot(normal, following)) - offset
        current_inside = current_value <= tolerance
        following_inside = following_value <= tolerance
        if current_inside:
            output.append(current)
        if current_inside != following_inside:
            denominator = current_value - following_value
            if abs(denominator) > 1e-300:
                fraction = current_value / denominator
                output.append(current + fraction * (following - current))
    if len(output) < 3:
        return np.empty((0, 2), dtype=np.float64)
    return _clean_polygon(np.asarray(output, dtype=np.float64))


def _bisector(
    site: np.ndarray[Any, Any], other: np.ndarray[Any, Any]
) -> tuple[np.ndarray[Any, Any], float]:
    """``site`` 与 ``other`` 的垂直平分线：单位法向 + 偏移。"""
    delta = other - site
    length = float(np.hypot(delta[0], delta[1]))
    if length <= 0.0:
        raise VoronoiError("两个种子点重合，无法定义垂直平分线")
    normal = delta / length
    offset = float(np.dot(normal, (site + other) * 0.5))
    return normal, offset


def _cell_by_clipping(
    index: int,
    prepared: np.ndarray[Any, Any],
    boundary: np.ndarray[Any, Any],
    neighbours: Sequence[int],
) -> np.ndarray[Any, Any]:
    polygon = boundary.copy()
    site = prepared[index]
    for other in neighbours:
        normal, offset = _bisector(site, prepared[other])
        polygon = _clip_halfplane(polygon, normal, offset)
        if polygon.shape[0] < 3:
            return np.empty((0, 2), dtype=np.float64)
    return _clean_polygon(polygon)


# ---------------------------------------------------------------------------
# Bowyer–Watson Delaunay
# ---------------------------------------------------------------------------


def _incircle(
    a: np.ndarray[Any, Any],
    b: np.ndarray[Any, Any],
    c: np.ndarray[Any, Any],
    point: np.ndarray[Any, Any],
) -> float:
    """逆时针三角形 abc 的外接圆内切判定（> 0 在圆内）。"""
    ax, ay = a - point
    bx, by = b - point
    cx, cy = c - point
    return float(
        (ax * ax + ay * ay) * (bx * cy - cx * by)
        - (bx * bx + by * by) * (ax * cy - cx * ay)
        + (cx * cx + cy * cy) * (ax * by - bx * ay)
    )


def _super_triangle(points: np.ndarray[Any, Any]) -> np.ndarray[Any, Any]:
    span = np.ptp(points, axis=0)
    extent = float(max(span[0], span[1], 1e-12))
    middle = (points.min(axis=0) + points.max(axis=0)) * 0.5
    # 逆时针（p1 → p3 → p2）：Bowyer–Watson 的内切圆判定依赖这个方向。
    return np.array(
        [
            [middle[0] - 20.0 * extent, middle[1] - extent],
            [middle[0] + 20.0 * extent, middle[1] - extent],
            [middle[0], middle[1] + 20.0 * extent],
        ],
        dtype=np.float64,
    )


def _bowyer_watson(points: np.ndarray[Any, Any]) -> np.ndarray[Any, Any]:
    """Bowyer–Watson 增量三角剖分，返回逆时针三角形下标 ``(m, 3)``。"""
    count = points.shape[0]
    super_triangle = _super_triangle(points)
    all_points = np.vstack([points, super_triangle])
    scale = _polygon_scale(points)
    tolerance = _INCIRCLE_TOL * max(scale, 1e-300) ** 4
    triangles: list[tuple[int, int, int]] = [(count, count + 1, count + 2)]

    for index in range(count):
        point = all_points[index]
        bad = [
            triangle
            for triangle in triangles
            if _incircle(
                all_points[triangle[0]], all_points[triangle[1]], all_points[triangle[2]], point
            )
            > tolerance
        ]
        if not bad:
            # 点落在已有边上 / 外接圆上：跳过它，后面用「是否所有点都有邻接」
            # 与面积和两条校验兜底，必要时回退到两两裁剪。
            continue
        edges: dict[tuple[int, int], tuple[int, int]] = {}
        for triangle in bad:
            for edge in (
                (triangle[0], triangle[1]),
                (triangle[1], triangle[2]),
                (triangle[2], triangle[0]),
            ):
                key = (min(edge), max(edge))
                # 内部边会在两个三角形里各出现一次：第二次见到就删掉；剩下的
                # 恰好是空腔边界。
                if key in edges:
                    del edges[key]
                else:
                    edges[key] = edge
        bad_set = set(bad)
        triangles = [triangle for triangle in triangles if triangle not in bad_set]
        for first, second in edges.values():
            if _orientation(all_points[first], all_points[second], point) < 0.0:
                first, second = second, first
            triangles.append((first, second, index))

    return np.array(
        [triangle for triangle in triangles if max(triangle) < count], dtype=np.int64
    ).reshape((-1, 3))


def _delaunay_neighbours(
    triangles: np.ndarray[Any, Any], count: int
) -> tuple[tuple[int, ...], ...]:
    neighbours: list[set[int]] = [set() for _ in range(count)]
    for triangle in triangles:
        a, b, c = (int(value) for value in triangle)
        neighbours[a].update((b, c))
        neighbours[b].update((a, c))
        neighbours[c].update((a, b))
    return tuple(tuple(sorted(item)) for item in neighbours)


def delaunay(points: Any) -> np.ndarray[Any, Any]:
    """对平面点集做 Bowyer–Watson Delaunay 三角剖分。

    返回逆时针三角形下标 ``(m, 3)``。调用方负责先处理退化输入（重合 / 共线 /
    ``n < 3``）；:func:`voronoi_cells` 已经替布局路径做了这些。这里对非法输入
    抛 :class:`VoronoiError`，不抛 numpy / 线性代数异常。
    """
    array = _validate_points(points)
    if array.shape[0] < 3:
        raise VoronoiError(f"Delaunay 至少需要 3 个点，收到 {array.shape[0]} 个")
    if _is_collinear(array):
        raise VoronoiError("Delaunay 的输入点共线；请先用 voronoi_cells() 或显式扰动")
    triangles = _bowyer_watson(array)
    if triangles.shape[0] == 0:
        raise VoronoiError("Delaunay 没有生成任何三角形（输入退化）")
    return triangles


def _validate_points(points: Any) -> np.ndarray[Any, Any]:
    array = np.asarray(points, dtype=np.float64)
    if array.ndim != 2 or array.shape[1] != 2:
        raise VoronoiError(f"种子点必须是 (n, 2)，收到 {array.shape}")
    if not np.all(np.isfinite(array)):
        raise VoronoiError("种子点必须全部是有限数")
    return array


def _is_collinear(points: np.ndarray[Any, Any]) -> bool:
    if points.shape[0] <= 2:
        return True
    centered = points - points.mean(axis=0)
    singular = np.linalg.svd(centered, compute_uv=False)
    scale = float(singular[0]) if singular.size else 0.0
    if scale <= 0.0:
        return True
    second = float(singular[1]) if singular.size > 1 else 0.0
    return second / scale <= _COLLINEAR_TOL


def _pull_inside(
    points: np.ndarray[Any, Any], boundary: np.ndarray[Any, Any], origin: np.ndarray[Any, Any]
) -> np.ndarray[Any, Any]:
    """把凸多边形外的点沿「形心 → 点」的线段拉回内部（凸性保证线段在内部）。"""
    adjusted = points.copy()
    for index in range(adjusted.shape[0]):
        if _point_in_convex(adjusted[index], boundary):
            continue
        low, high = 0.0, 1.0
        for _ in range(60):
            middle = (low + high) * 0.5
            candidate = origin + middle * (adjusted[index] - origin)
            if _point_in_convex(candidate, boundary):
                low = middle
            else:
                high = middle
        adjusted[index] = origin + (low * 0.999) * (adjusted[index] - origin)
    return adjusted


def _prepare_seeds(
    points: np.ndarray[Any, Any],
    boundary: np.ndarray[Any, Any],
    *,
    seed: int,
) -> tuple[np.ndarray[Any, Any], bool, int, bool, float]:
    """重合 / 共线种子的确定性扰动。

    返回 ``(prepared, perturbed, duplicate_count, collinear, jitter)``。
    """
    array = points.copy()
    count = array.shape[0]
    scale = _polygon_scale(boundary)
    jitter = _JITTER_FRACTION * scale
    perturbed = False
    duplicate_count = 0
    collinear = False
    if count < 2:
        return array, perturbed, duplicate_count, collinear, 0.0

    origin = _polygon_centroid(boundary)
    tolerance = _DUPLICATE_TOL * scale
    rng = np.random.default_rng(seed)

    # 1) 重合种子：同一位置上的第 k 个点按固定 seed 的随机方向错开。
    for index in range(count):
        group = [
            other
            for other in range(index + 1, count)
            if float(np.hypot(*(array[other] - array[index]))) <= tolerance
        ]
        for offset_index, other in enumerate(group, start=1):
            direction = rng.normal(size=2)
            length = float(np.hypot(*direction))
            if length <= 0.0:
                direction = np.array([1.0, 0.0])
                length = 1.0
            radius = jitter * (1.0 + 0.5 * offset_index)
            array[other] = array[index] + direction / length * radius
            duplicate_count += 1
            perturbed = True
    if perturbed:
        array = _pull_inside(array, boundary, origin)

    # 2) 共线种子（n ≥ 4）：沿主轴法向做固定 seed 的扰动。
    if count >= 4 and _is_collinear(array):
        centered = array - array.mean(axis=0)
        _values, vectors = np.linalg.eigh(centered.T @ centered)
        normal = vectors[:, 0] / (np.linalg.norm(vectors[:, 0]) or 1.0)
        offsets = rng.normal(scale=jitter, size=count)
        array = array + offsets[:, None] * normal
        collinear = True
        perturbed = True
        array = _pull_inside(array, boundary, origin)

    return array, perturbed, duplicate_count, collinear, jitter if perturbed else 0.0


# ---------------------------------------------------------------------------
# 公共入口：单元
# ---------------------------------------------------------------------------


def voronoi_cells(
    seeds: Any,
    boundary: Any | None = None,
    *,
    seed: int = 0,
) -> VoronoiCells:
    """把种子点裁剪成父多边形内的无权重 Voronoi 单元。

    Parameters
    ----------
    seeds:
        ``(n, 2)`` 种子点，必须在父多边形内（含边界）。
    boundary:
        父凸多边形 ``(m, 2)``；``None`` 表示单位正方形 ``[0, 1]²``。
    seed:
        退化扰动用的固定种子；同输入 + 同 seed 跨进程逐字节一致。

    Notes
    -----
    n ≥ 4 走 Delaunay 邻接裁剪；n < 4 或 Delaunay 退化时用两两裁剪兜底。
    结果恒满足：单元凸、面积和 = 父区域（浮点误差内）、种子在自己的单元里。
    """
    points = _validate_points(seeds)
    polygon = _boundary_array(_rectangle((0.0, 1.0), (0.0, 1.0)) if boundary is None else boundary)
    count = points.shape[0]
    if count == 0:
        raise VoronoiError("种子点不能为空")
    for index in range(count):
        if not _point_in_convex(points[index], polygon):
            raise VoronoiError(f"第 {index} 个种子点不在父多边形内：{points[index].tolist()}")

    prepared, perturbed, duplicate_count, collinear, jitter = _prepare_seeds(
        points, polygon, seed=seed
    )
    neighbours: tuple[tuple[int, ...], ...]
    fallback = False

    if count == 1:
        cells = (polygon.copy(),)
        neighbours = ((),)
    elif count <= 3:
        # n < 4：不跑 Delaunay；共线种子的 Voronoi 单元（平行条带）也精确定义。
        neighbours = tuple(
            tuple(other for other in range(count) if other != index) for index in range(count)
        )
        cells = tuple(
            _cell_by_clipping(index, prepared, polygon, neighbours[index]) for index in range(count)
        )
    else:
        try:
            triangles = _bowyer_watson(prepared)
            if triangles.shape[0] == 0:
                raise VoronoiError("Delaunay 没有生成三角形")
            neighbours = _delaunay_neighbours(triangles, count)
            missing = [index for index in range(count) if not neighbours[index]]
            if missing:
                raise VoronoiError(f"种子点 {missing} 没有 Delaunay 邻接")
        except (VoronoiError, FloatingPointError, np.linalg.LinAlgError):
            fallback = True
            neighbours = tuple(
                tuple(other for other in range(count) if other != index) for index in range(count)
            )
        cells = tuple(
            _cell_by_clipping(index, prepared, polygon, neighbours[index]) for index in range(count)
        )

    areas = np.array([_polygon_area(cell) for cell in cells], dtype=np.float64)
    parent_area = _polygon_area(polygon)
    invalid = any(cell.shape[0] < 3 or area <= 0.0 for cell, area in zip(cells, areas, strict=True))
    if invalid or abs(float(areas.sum()) - parent_area) > 1e-9 * parent_area:
        # Delaunay 邻接裁剪失败时用两两裁剪兜底；它不依赖三角剖分。
        if count > 1:
            fallback = True
            neighbours = tuple(
                tuple(other for other in range(count) if other != index) for index in range(count)
            )
            cells = tuple(
                _cell_by_clipping(index, prepared, polygon, neighbours[index])
                for index in range(count)
            )
            areas = np.array([_polygon_area(cell) for cell in cells], dtype=np.float64)
            invalid = any(
                cell.shape[0] < 3 or area <= 0.0 for cell, area in zip(cells, areas, strict=True)
            )
    if invalid:
        raise VoronoiError("至少一个 Voronoi 单元为空；种子点可能仍然重合")
    if abs(float(areas.sum()) - parent_area) > 1e-7 * parent_area:
        raise VoronoiError(
            f"单元面积和 {float(areas.sum()):.15f} 与父区域 {parent_area:.15f} 不一致"
        )

    return VoronoiCells(
        seeds=prepared,
        cells=cells,
        areas=areas,
        boundary=polygon,
        neighbours=neighbours,
        perturbed=perturbed,
        duplicate_count=duplicate_count,
        collinear=collinear,
        fallback=fallback,
        jitter=float(jitter),
    )


# ---------------------------------------------------------------------------
# Lloyd 松弛
# ---------------------------------------------------------------------------


def _initial_seeds(boundary: np.ndarray[Any, Any], count: int) -> np.ndarray[Any, Any]:
    """在凸多边形内放一圈确定性的 Vogel 螺旋初值（按面积均匀）。"""
    if count == 0:
        raise VoronoiError("父区域没有子节点")
    center = _polygon_centroid(boundary)
    if count == 1:
        return center.reshape((1, 2))
    golden = math.pi * (3.0 - math.sqrt(5.0))
    seeds = np.empty((count, 2), dtype=np.float64)
    for index in range(count):
        angle = index * golden
        direction = np.array([math.cos(angle), math.sin(angle)], dtype=np.float64)
        radius = _ray_extent(center, direction, boundary) * 0.92 * math.sqrt((index + 0.5) / count)
        seeds[index] = center + radius * direction
    return seeds


def _ray_extent(
    origin: np.ndarray[Any, Any], direction: np.ndarray[Any, Any], polygon: np.ndarray[Any, Any]
) -> float:
    """从凸多边形内一点沿方向到边界的距离（取最近的正交点）。"""
    best = math.inf
    count = polygon.shape[0]
    for index in range(count):
        start = polygon[index]
        end = polygon[(index + 1) % count]
        edge = end - start
        denominator = direction[0] * edge[1] - direction[1] * edge[0]
        if abs(denominator) <= 1e-300:
            continue
        offset = start - origin
        distance = (offset[0] * edge[1] - offset[1] * edge[0]) / denominator
        position = (offset[0] * direction[1] - offset[1] * direction[0]) / denominator
        if distance > 0.0 and -1e-12 <= position <= 1.0 + 1e-12:
            best = min(best, float(distance))
    if not math.isfinite(best):
        raise VoronoiError("无法从父多边形形心找到边界方向")
    return best


def lloyd_relax(
    seeds: Any,
    boundary: Any | None = None,
    *,
    rounds: int = DEFAULT_LLOYD_ROUNDS,
    seed: int = 0,
) -> VoronoiCells:
    """固定轮数的 Lloyd 松弛（质心 Voronoi）。

    每轮把每个种子移到它当前单元的质心，单元逐渐变得紧凑、面积趋于相等。
    **无权版本**不按 ``value`` 分配面积；需要面积 ∝ value 时要用加权 Voronoi
    （power diagram），不在 SIL-1226 范围内。轮数固定，跨进程结果一致。
    """
    points = _validate_points(seeds)
    polygon = _boundary_array(_rectangle((0.0, 1.0), (0.0, 1.0)) if boundary is None else boundary)
    if points.shape[0] == 0:
        raise VoronoiError("种子点不能为空")
    if rounds < 0:
        raise VoronoiError(f"rounds 必须是非负整数，收到 {rounds}")

    current = points
    center = _polygon_centroid(polygon)
    for _ in range(rounds):
        cells = voronoi_cells(current, polygon, seed=seed)
        centroids = np.array([_polygon_centroid(cell) for cell in cells.cells], dtype=np.float64)
        current = _pull_inside(centroids, polygon, center)

    return voronoi_cells(current, polygon, seed=seed)


# ---------------------------------------------------------------------------
# 层级树图
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class _Node:
    """层级树图的内部节点；叶子是最后一级。"""

    key: tuple[str, ...]
    label: str
    level: int
    children: list[_Node]
    rows: list[int]
    value: float = 0.0
    polygon: np.ndarray[Any, Any] | None = None
    seed: np.ndarray[Any, Any] | None = None
    area: float = 0.0
    target: float = 0.0
    centroid: np.ndarray[Any, Any] | None = None


def _column_values(table: ColumnTable, name: str) -> list[Any]:
    try:
        column = table.column(name)
    except KeyError as error:
        raise VoronoiError(f"找不到列 {name!r}；已有列：{', '.join(table.names)}") from error
    values = column.values.tolist()
    mask = column.na_mask
    if mask is not None and bool(np.any(mask)):
        values = [None if bool(flag) else value for value, flag in zip(values, mask, strict=True)]
    return values


def _build_tree(
    table: ColumnTable,
    value: str,
    levels: Sequence[str],
    labels: str | None,
) -> tuple[_Node, int]:
    """按 ``levels`` 建树；返回根与因非正 / 缺失值丢掉的行数。"""
    names = tuple(levels)
    if len(set(names)) != len(names):
        raise VoronoiError(f"levels 不能重复，收到 {names!r}")
    for name in names:
        if name not in table.names:
            raise VoronoiError(f"层级列 {name!r} 不存在；已有列：{', '.join(table.names)}")
    try:
        value_column = table.column(value)
    except KeyError as error:
        raise VoronoiError(f"找不到数值列 {value!r}；已有列：{', '.join(table.names)}") from error
    if value_column.kind not in ("float", "int"):
        raise VoronoiError(f"数值列 {value!r} 的类型是 {value_column.kind!r}；只接受 float / int")
    values = np.asarray(value_column.values, dtype=np.float64)
    value_mask = value_column.na_mask
    level_values = [_column_values(table, name) for name in names]
    label_values = _column_values(table, labels) if labels is not None else None
    root = _Node(key=(), label="", level=-1, children=[], rows=[])
    index: dict[tuple[str, ...], _Node] = {(): root}
    dropped = 0
    for row in range(table.nrows):
        weight = float(values[row])
        missing = value_mask is not None and bool(value_mask[row])
        if missing or not math.isfinite(weight) or weight <= 0.0:
            dropped += 1
            continue
        parent = root
        prefix: tuple[str, ...] = ()
        if not names:
            label = str(label_values[row]) if label_values is not None else str(row)
            leaf = _Node(
                key=(label,),
                label=label,
                level=0,
                children=[],
                rows=[row],
                value=weight,
            )
            parent.children.append(leaf)
        else:
            for depth, column_values in enumerate(level_values):
                cell = column_values[row]
                text = "" if cell is None else str(cell)
                prefix = (*prefix, text)
                child = index.get(prefix)
                if child is None:
                    child = _Node(key=prefix, label=text, level=depth, children=[], rows=[])
                    index[prefix] = child
                    parent.children.append(child)
                parent = child
            # 同一叶子键聚合多行时，标签取第一次出现的行（稳定、可复现）。
            if not parent.rows and label_values is not None:
                parent.label = str(label_values[row])
            parent.rows.append(row)
            parent.value += weight
        # 祖先的 value 在 _accumulate() 里后序求和，这里只记叶子权重。
    if names:
        _accumulate(root)
    if not root.children:
        raise VoronoiError("没有可布局的行（value 全部为 NA / 非正）")
    return root, dropped


def _accumulate(node: _Node) -> float:
    if not node.children:
        node.value = max(node.value, 0.0)
        if not node.rows and node.value == 0.0:
            raise VoronoiError(f"叶子 {node.key!r} 没有行")
        return node.value
    node.value = float(sum(_accumulate(child) for child in node.children))
    return node.value


def _leaf_nodes(root: _Node) -> list[_Node]:
    leaves: list[_Node] = []
    stack = [root]
    while stack:
        node = stack.pop()
        if not node.children:
            leaves.append(node)
        else:
            stack.extend(reversed(node.children))
    return leaves


def _internal_nodes(root: _Node) -> list[_Node]:
    nodes: list[_Node] = []
    stack = [root]
    while stack:
        node = stack.pop()
        if node.children:
            nodes.append(node)
            stack.extend(reversed(node.children))
    return nodes


def _subdivide(
    boundary: np.ndarray[Any, Any],
    children: Sequence[_Node],
    *,
    rounds: int,
    seed: int,
    stats: dict[str, int],
) -> None:
    """把父多边形递归划分给子节点；每个子节点分到自己的凸多边形。

    无权版本只用子节点**数量**放 Vogel 初值并做 Lloyd；``value`` 只用来记录
    ``target_area``（加权版应有的面积），不参与几何。
    """
    weights = np.array([child.value for child in children], dtype=np.float64)
    if np.any(weights <= 0.0):
        raise VoronoiError(f"子节点权重必须为正，收到 {weights.tolist()}")
    parent_area = _polygon_area(boundary)
    targets = parent_area * weights / weights.sum()
    initial = _initial_seeds(boundary, len(children))
    result = lloyd_relax(initial, boundary, rounds=rounds, seed=seed + _node_seed(children))
    if result.perturbed:
        stats["perturbed"] += 1
    if result.fallback:
        stats["fallback"] += 1
    for index, child in enumerate(children):
        child.polygon = result.cells[index]
        child.area = float(result.areas[index])
        child.target = float(targets[index])
        child.seed = result.seeds[index]
        child.centroid = _polygon_centroid(result.cells[index])
        if child.children:
            _subdivide(
                result.cells[index],
                child.children,
                rounds=rounds,
                seed=seed + 1,
                stats=stats,
            )


def _node_seed(children: Sequence[_Node]) -> int:
    """稳定的节点编号（不依赖哈希序）；用于给每个父区域不同的扰动种子。"""
    total = 0
    for child in children:
        for character in "".join(child.key):
            total = (total * 131 + ord(character)) % 1_000_003
    return total


def _labels_for(node: _Node, kind: str, rows: list[dict[str, Any]]) -> None:
    if node.centroid is None:
        return
    rows.append(
        {
            "x": float(node.centroid[0]),
            "y": float(node.centroid[1]),
            "label": node.label,
            "value": float(node.value),
            "area": float(node.area),
            "level": int(node.level),
            "kind": kind,
            "path": "/".join(node.key),
        }
    )


def voronoi_treemap(
    data: ColumnTable,
    value: str,
    levels: Sequence[str] = (),
    *,
    labels: str | None = None,
    xlim: tuple[float, float] = (0.0, 1.0),
    ylim: tuple[float, float] = (0.0, 1.0),
    rounds: int = DEFAULT_LLOYD_ROUNDS,
    seed: int = 0,
) -> LayoutResult:
    """层级 Voronoi 树图。

    Parameters
    ----------
    data:
        输入表；``value`` 是数值列，``levels`` 从粗到细给层级列（空 = 每行一个
        leaf）。
    labels:
        可选的叶子标签列；不给时用最后一级的键。
    xlim / ylim:
        根区域（矩形）范围，默认 ``(0, 1)²``。
    rounds:
        每个父区域的 Lloyd 轮数（固定值，跨进程一致）。

    Returns
    -------
    LayoutResult
        ``table`` 是叶子多边形（``x`` / ``y`` / ``group`` / ``label`` / ``value``
        / ``parent`` / ``level``），``regions`` 是逐叶子面积表，``layers["labels"]``
        与 ``layers["groups"]`` 是 ``geom_text`` 的锚点。
    """
    root_polygon = _rectangle(xlim, ylim)
    root, dropped = _build_tree(data, value, levels, labels)
    stats = {"perturbed": 0, "fallback": 0}
    _subdivide(
        root_polygon,
        root.children,
        rounds=rounds,
        seed=seed,
        stats=stats,
    )

    leaves = _leaf_nodes(root)
    groups = _internal_nodes(root)
    x_rows: list[float] = []
    y_rows: list[float] = []
    group_rows: list[str] = []
    label_rows: list[str] = []
    value_rows: list[float] = []
    parent_rows: list[str] = []
    path_rows: list[str] = []
    level_rows: list[int] = []
    region_rows: list[dict[str, Any]] = []
    label_layer: list[dict[str, Any]] = []
    group_layer: list[dict[str, Any]] = []
    order: list[int] = []

    for index, leaf in enumerate(leaves):
        assert leaf.polygon is not None
        group = f"v{index}"
        path = "/".join(leaf.key)
        parent = "/".join(leaf.key[:-1])
        for point in leaf.polygon:
            x_rows.append(float(point[0]))
            y_rows.append(float(point[1]))
            group_rows.append(group)
            label_rows.append(leaf.label)
            value_rows.append(float(leaf.value))
            parent_rows.append(parent)
            path_rows.append(path)
            level_rows.append(int(leaf.level))
        centroid = leaf.centroid if leaf.centroid is not None else leaf.polygon.mean(axis=0)
        area_error = abs(leaf.area / leaf.target - 1.0) if leaf.target > 0.0 else 0.0
        region_rows.append(
            {
                "group": group,
                "label": leaf.label,
                "value": float(leaf.value),
                "area": float(leaf.area),
                "target_area": float(leaf.target),
                "area_error": float(area_error),
                "x": float(centroid[0]),
                "y": float(centroid[1]),
                "parent": parent,
                "path": path,
                "seed_x": float(leaf.seed[0]) if leaf.seed is not None else 0.0,
                "seed_y": float(leaf.seed[1]) if leaf.seed is not None else 0.0,
                "level": int(leaf.level),
            }
        )
        label_layer.append(
            {
                "x": float(centroid[0]),
                "y": float(centroid[1]),
                "label": leaf.label,
                "value": float(leaf.value),
                "area": float(leaf.area),
                "level": int(leaf.level),
                "group": group,
                "path": path,
            }
        )
        order.append(int(leaf.rows[0]) if leaf.rows else index)

    for node in groups:
        if node.level < 0:
            continue
        _labels_for(node, "group", group_layer)

    table = column_table(
        {
            "x": np.asarray(x_rows, dtype=np.float64),
            "y": np.asarray(y_rows, dtype=np.float64),
            "group": np.asarray(group_rows, dtype="U"),
            "label": np.asarray(label_rows, dtype="U"),
            "value": np.asarray(value_rows, dtype=np.float64),
            "parent": np.asarray(parent_rows, dtype="U"),
            "path": np.asarray(path_rows, dtype="U"),
            "level": np.asarray(level_rows, dtype=np.int64),
        }
    )
    regions = column_table(
        {
            "group": np.asarray([row["group"] for row in region_rows], dtype="U"),
            "label": np.asarray([row["label"] for row in region_rows], dtype="U"),
            "value": np.asarray([row["value"] for row in region_rows], dtype=np.float64),
            "area": np.asarray([row["area"] for row in region_rows], dtype=np.float64),
            "target_area": np.asarray(
                [row["target_area"] for row in region_rows], dtype=np.float64
            ),
            "area_error": np.asarray([row["area_error"] for row in region_rows], dtype=np.float64),
            "x": np.asarray([row["x"] for row in region_rows], dtype=np.float64),
            "y": np.asarray([row["y"] for row in region_rows], dtype=np.float64),
            "parent": np.asarray([row["parent"] for row in region_rows], dtype="U"),
            "path": np.asarray([row["path"] for row in region_rows], dtype="U"),
            "seed_x": np.asarray([row["seed_x"] for row in region_rows], dtype=np.float64),
            "seed_y": np.asarray([row["seed_y"] for row in region_rows], dtype=np.float64),
            "level": np.asarray([row["level"] for row in region_rows], dtype=np.int64),
        }
    )
    label_table = column_table(
        {
            "x": np.asarray([row["x"] for row in label_layer], dtype=np.float64),
            "y": np.asarray([row["y"] for row in label_layer], dtype=np.float64),
            "label": np.asarray([row["label"] for row in label_layer], dtype="U"),
            "value": np.asarray([row["value"] for row in label_layer], dtype=np.float64),
            "area": np.asarray([row["area"] for row in label_layer], dtype=np.float64),
            "level": np.asarray([row["level"] for row in label_layer], dtype=np.int64),
            "group": np.asarray([row["group"] for row in label_layer], dtype="U"),
            "path": np.asarray([row["path"] for row in label_layer], dtype="U"),
        }
    )
    group_table = column_table(
        {
            "x": np.asarray([row["x"] for row in group_layer], dtype=np.float64),
            "y": np.asarray([row["y"] for row in group_layer], dtype=np.float64),
            "label": np.asarray([row["label"] for row in group_layer], dtype="U"),
            "value": np.asarray([row["value"] for row in group_layer], dtype=np.float64),
            "area": np.asarray([row["area"] for row in group_layer], dtype=np.float64),
            "level": np.asarray([row["level"] for row in group_layer], dtype=np.int64),
            "path": np.asarray([row["path"] for row in group_layer], dtype="U"),
        }
    )
    parent_ids = {row["path"]: f"g{index}" for index, row in enumerate(group_layer)}
    parent_x: list[float] = []
    parent_y: list[float] = []
    parent_group: list[str] = []
    parent_label: list[str] = []
    parent_path: list[str] = []
    parent_area: list[float] = []
    parent_level: list[int] = []
    for node in groups:
        if node.level < 0 or node.polygon is None:
            continue
        path = "/".join(node.key)
        for point in node.polygon:
            parent_x.append(float(point[0]))
            parent_y.append(float(point[1]))
            parent_group.append(parent_ids[path])
            parent_label.append(node.label)
            parent_path.append(path)
            parent_area.append(float(node.area))
            parent_level.append(int(node.level))
    parent_table = column_table(
        {
            "x": np.asarray(parent_x, dtype=np.float64),
            "y": np.asarray(parent_y, dtype=np.float64),
            "group": np.asarray(parent_group, dtype="U"),
            "label": np.asarray(parent_label, dtype="U"),
            "path": np.asarray(parent_path, dtype="U"),
            "area": np.asarray(parent_area, dtype=np.float64),
            "level": np.asarray(parent_level, dtype=np.int64),
        }
    )

    leaf_area = float(sum(leaf.area for leaf in leaves))
    root_area = _polygon_area(root_polygon)
    max_target_error = float(max(row["area_error"] for row in region_rows)) if region_rows else 0.0
    return LayoutResult(
        table=table,
        bounds=(xlim[0], ylim[0], xlim[1], ylim[1]),
        order=tuple(order),
        kind="voronoi",
        regions=regions,
        layers={"labels": label_table, "groups": group_table, "parents": parent_table},
        meta={
            "levels": list(levels),
            "n_levels": max(len(levels), 1),
            "n_leaves": len(leaves),
            "n_groups": sum(1 for node in groups if node.level >= 0),
            "root_area": root_area,
            "area_sum": leaf_area,
            "area_error": abs(leaf_area - root_area) / root_area if root_area else 0.0,
            "max_area_target_error": max_target_error,
            "lloyd_rounds": int(rounds),
            "seed": int(seed),
            "dropped_rows": int(dropped),
            "perturbed_parents": int(stats["perturbed"]),
            "fallback_parents": int(stats["fallback"]),
        },
    )
