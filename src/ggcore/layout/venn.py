"""集合交集布局：Venn / Chow-Ruskey / 花瓣图 / UpSet 矩阵（计划 §5.1，行 106/119/126/129/147）。

输入统一是「若干命名集合」（``{名字: 元素}`` 或 ``[元素, …]`` 的序列），元素只要
可哈希；本模块只依赖 numpy，输出 :class:`~ggcore.layout.LayoutResult`（主几何表 +
区域表 + 附加图层），坐标直接交给现有 ``geom_polygon`` / ``geom_rect`` /
``geom_segment`` / ``geom_text`` 绘制——不改 IR、不改渲染器。

四种几何（口径见 ``docs/notes/layout.md``）：

- ``venn_layout()``：2 集合两圆解析解、3 集合三圆解析解（两两透镜面积反解圆心距、
  三边定位）、4 集合椭圆坐标下降；**> 4 集合转 UpSet 矩阵**。
- ``chow_ruskey_layout()``：Chow-Ruskey 式嵌套矩形划分，每个交集区域恰好一个矩形，
  面积严格正比于计数（行 147）。
- ``flower_layout()``：中心圆（全体交集）+ 一圈椭圆花瓣（各集合大小），花瓣面积
  正比于集合大小（行 129）。
- ``upset_layout()``：交集柱高 = 交集频次（严格相等）+ 集合/交集点阵（行 106/119）。

不承诺的东西（文档里写明）：4 集合椭圆解不唯一，**只承诺区域面积与标签一致**，
不承诺椭圆摆放位置；Chow-Ruskey 的矩形排布是本仓库固定的一种（按位递归切分，
不走 SRplot 的嵌套环），同样只承诺面积与标签。
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

import numpy as np

from ggcore.data import ColumnTable
from ggcore.layout import LayoutResult, column_table, tessellate

__all__ = [
    "VENN_MAX_SETS",
    "VennError",
    "chow_ruskey_layout",
    "flower_layout",
    "upset_layout",
    "venn_layout",
]

#: ``venn_layout()`` 用几何图形（圆 / 椭圆）画到几个集合；超过就转 UpSet。
VENN_MAX_SETS = 4

#: 圆 / 椭圆轮廓的采样段数（1° 一段）；多边形面积误差 < 0.01%。
_OUTLINE_STEPS = 360

#: 区域面积数值积分的网格边长（报告口径）。
_AREA_GRID = 640

#: 4 集合椭圆拟合用的网格边长与轮数（固定 = 跨进程可复现）。
_FIT_GRID = 320
_FIT_SWEEPS = 4
_FIT_SCAN = 4

#: 4 集合椭圆的固定初值：四个椭圆按 45° 风车摆放，缩放到目标总面积。
#: ``_CANONICAL_AREA`` 是这族椭圆（a=1.2 / b=0.6 / 圆心距 0.5 / 旋转 ±45°）
#: 在 4096×4096 网格上的区域面积总和；``tests/test_layout_venn.py`` 守住它。
_CANONICAL = np.array(
    [
        [0.5 * math.cos(math.pi / 4), 0.5 * math.sin(math.pi / 4), 1.2, 0.6, math.pi / 4],
        [
            0.5 * math.cos(3 * math.pi / 4),
            0.5 * math.sin(3 * math.pi / 4),
            1.2,
            0.6,
            3 * math.pi / 4,
        ],
        [
            0.5 * math.cos(5 * math.pi / 4),
            0.5 * math.sin(5 * math.pi / 4),
            1.2,
            0.6,
            5 * math.pi / 4,
        ],
        [
            0.5 * math.cos(7 * math.pi / 4),
            0.5 * math.sin(7 * math.pi / 4),
            1.2,
            0.6,
            7 * math.pi / 4,
        ],
    ],
    dtype=np.float64,
)
_CANONICAL_AREA = 5.484412838552033

#: 两圆透镜面积反解圆心距的二分次数（固定 = 结果只取决于输入）。
_LENS_STEPS = 200

#: 花瓣的长短轴比（固定；面积由 ``π·a·b`` 精确给出）。
_PETAL_ASPECT = 0.55


class VennError(ValueError):
    """集合交集布局的输入 / 可行性错误。"""


# ---------------------------------------------------------------------------
# 输入归一化与交集计数
# ---------------------------------------------------------------------------


def _normalise_sets(
    sets: Mapping[str, Iterable[Any]] | Sequence[Iterable[Any]],
) -> tuple[tuple[str, ...], tuple[frozenset[Any], ...]]:
    """``{名字: 元素}`` / ``[元素, …]`` → 名字元组 + 去重后的集合元组。"""
    if isinstance(sets, Mapping):
        items = list(sets.items())
    elif isinstance(sets, Sequence) and not isinstance(sets, (str, bytes)):
        items = [(chr(ord("A") + index), group) for index, group in enumerate(sets)]
        if len(items) > 26:
            raise VennError(f"最少要 2 个集合、最多 26 个，收到 {len(items)} 个")
    else:
        raise TypeError(f"sets 必须是 {{名字: 元素}} 或元素序列的序列，收到 {type(sets).__name__}")
    names: list[str] = []
    groups: list[frozenset[Any]] = []
    for index, (name, group) in enumerate(items):
        if not isinstance(name, str) or not name:
            raise VennError(f"第 {index + 1} 个集合的名字必须是非空字符串，收到 {name!r}")
        if name in names:
            raise VennError(f"集合名字重复：{name!r}")
        try:
            members = frozenset(group)
        except TypeError as error:
            raise VennError(f"集合 {name!r} 的元素不可哈希：{error}") from None
        names.append(name)
        groups.append(members)
    if len(names) < 2:
        raise VennError(f"集合交集布局至少要 2 个集合，收到 {len(names)} 个")
    return tuple(names), tuple(groups)


def _combinations(names: Sequence[str], groups: Sequence[frozenset[Any]]) -> dict[int, int]:
    """元素 → 成员掩码，再按掩码计数（只留出现过的交集组合）。"""
    codes: dict[Any, int] = {}
    for index, group in enumerate(groups):
        bit = 1 << index
        for item in group:
            codes[item] = codes.get(item, 0) | bit
    counts: dict[int, int] = {}
    for code in codes.values():
        counts[code] = counts.get(code, 0) + 1
    return counts


def _dense_counts(combos: Mapping[int, int], n: int) -> np.ndarray:
    """``{掩码: 计数}`` → 长度 ``2**n`` 的 int64 数组（缺的组合是 0）。"""
    counts = np.zeros(1 << n, dtype=np.int64)
    for mask, value in combos.items():
        counts[mask] = int(value)
    return counts


def _mask_label(mask: int, names: Sequence[str]) -> str:
    """区域标签：``A&B``（成员集合名按输入顺序用 ``&`` 连接）。"""
    parts = [names[index] for index in range(len(names)) if mask >> index & 1]
    return "&".join(parts) if parts else "none"


def _set_areas(counts: np.ndarray, n: int) -> np.ndarray:
    """每个集合的总数（独占 + 所有含它的交集）。"""
    masks = np.arange(counts.size)
    return np.array(
        [int(counts[(masks >> index & 1) == 1].sum()) for index in range(n)], dtype=np.float64
    )


def _pair_areas(counts: np.ndarray, bits: Sequence[int]) -> int:
    masks = np.arange(counts.size)
    selected = np.ones(counts.size, dtype=bool)
    for bit in bits:
        selected &= (masks >> bit & 1) == 1
    return int(counts[selected].sum())


# ---------------------------------------------------------------------------
# 圆 / 椭圆的区域面积
# ---------------------------------------------------------------------------


class _Raster:
    """``[-half, half]²`` 上的固定采样网格（重复评估不重建坐标）。

    ``codes`` 是每个采样点的成员掩码（``Σ inside_i << i``）；区域面积按掩码累加。
    """

    __slots__ = ("cell", "flat_x", "flat_y", "grid", "half")

    def __init__(self, half: float, grid: int) -> None:
        if grid < 2:
            raise ValueError(f"采样网格至少 2×2，收到 {grid!r}")
        self.half = float(half)
        self.grid = int(grid)
        axis = np.linspace(-self.half, self.half, self.grid, dtype=np.float64)
        x, y = np.meshgrid(axis, axis)
        self.flat_x = x.ravel()
        self.flat_y = y.ravel()
        step = 2.0 * self.half / (self.grid - 1)
        self.cell = step * step

    def codes(self, shapes: Sequence[tuple[float, float, float, float, float]]) -> np.ndarray:
        codes = np.zeros(self.flat_x.size, dtype=np.int32)
        for index, (cx, cy, a, b, theta) in enumerate(shapes):
            cos = math.cos(theta)
            sin = math.sin(theta)
            dx = self.flat_x - cx
            dy = self.flat_y - cy
            u = (dx * cos + dy * sin) / a
            v = (-dx * sin + dy * cos) / b
            codes |= (u * u + v * v <= 1.0).astype(np.int32) << index
        return codes

    def areas(self, shapes: Sequence[tuple[float, float, float, float, float]]) -> np.ndarray:
        """按掩码的区域面积（计数单位；第 0 项 = 谁都不在，置 0）。"""
        codes = self.codes(shapes)
        areas = np.bincount(codes, minlength=1 << len(shapes)).astype(np.float64) * self.cell
        areas[0] = 0.0
        return areas

    def summarise(
        self, shapes: Sequence[tuple[float, float, float, float, float]]
    ) -> tuple[np.ndarray, np.ndarray]:
        """一次采样同时给出区域面积与重心（``(areas, centroids)``）。"""
        codes = self.codes(shapes)
        size = 1 << len(shapes)
        weights = np.bincount(codes, minlength=size).astype(np.float64)
        areas = weights * self.cell
        areas[0] = 0.0
        centroids = np.full((size, 2), np.nan, dtype=np.float64)
        present = weights > 0
        for column, flat in enumerate((self.flat_x, self.flat_y)):
            sums = np.bincount(codes, weights=flat, minlength=size)
            centroids[present, column] = sums[present] / weights[present]
        return areas, centroids


def _area_bounds(
    shapes: Sequence[tuple[float, float, float, float, float]],
) -> float:
    """包住所有圆 / 椭圆的半边长（逐轴取真实外接框，留 6% 余量）。"""
    extent = 0.0
    for cx, cy, a, b, theta in shapes:
        cos = math.cos(theta)
        sin = math.sin(theta)
        half_x = math.sqrt((a * cos) ** 2 + (b * sin) ** 2)
        half_y = math.sqrt((a * sin) ** 2 + (b * cos) ** 2)
        extent = max(extent, abs(cx) + half_x, abs(cy) + half_y)
    return float(extent * 1.06)


# ---------------------------------------------------------------------------
# 2 / 3 集合：解析解
# ---------------------------------------------------------------------------


def _lens_area(r1: float, r2: float, distance: float) -> float:
    """两圆交叠面积（透镜）；``d`` 超出范围时按包含 / 相离截断。"""
    if distance >= r1 + r2:
        return 0.0
    if distance <= abs(r1 - r2):
        return math.pi * min(r1, r2) ** 2
    a1 = math.acos((distance * distance + r1 * r1 - r2 * r2) / (2.0 * distance * r1))
    a2 = math.acos((distance * distance + r2 * r2 - r1 * r1) / (2.0 * distance * r2))
    tri = 0.5 * math.sqrt(
        max(
            0.0,
            (-distance + r1 + r2)
            * (distance + r1 - r2)
            * (distance - r1 + r2)
            * (distance + r1 + r2),
        )
    )
    return r1 * r1 * a1 + r2 * r2 * a2 - tri


def _solve_distance(r1: float, r2: float, target: float) -> float:
    """反解两个圆心距，使透镜面积等于 ``target``（固定 200 次二分）。"""
    low = abs(r1 - r2)
    high = r1 + r2
    if target <= 0.0:
        return high
    if target >= math.pi * min(r1, r2) ** 2:
        return low
    for _ in range(_LENS_STEPS):
        middle = 0.5 * (low + high)
        if _lens_area(r1, r2, middle) > target:
            low = middle
        else:
            high = middle
    return 0.5 * (low + high)


def _circle_shapes(counts: np.ndarray) -> np.ndarray:
    """2 / 3 集合的圆心与半径（``(x, y, r, r, 0)``），面积单位 = 计数。"""
    n = round(math.log2(counts.size))
    areas = _set_areas(counts, n)
    radii = np.sqrt(areas / math.pi)
    distances = {
        (i, j): _solve_distance(radii[i], radii[j], _pair_areas(counts, (i, j)))
        for i in range(n)
        for j in range(i + 1, n)
    }
    if n == 2:
        distance = distances[(0, 1)]
        centers = np.array([[-distance / 2.0, 0.0], [distance / 2.0, 0.0]])
    else:
        d01, d02, d12 = distances[(0, 1)], distances[(0, 2)], distances[(1, 2)]
        floor = 1e-6 * math.sqrt(max(float(counts.sum()), 1.0))
        d01 = max(d01, floor)
        x = (d01 * d01 + d02 * d02 - d12 * d12) / (2.0 * d01)
        y = math.sqrt(max(0.0, d02 * d02 - x * x))
        centers = np.array([[0.0, 0.0], [d01, 0.0], [x, y]])
    return np.column_stack([centers, radii, radii, np.zeros(n)])


# ---------------------------------------------------------------------------
# 4 集合：椭圆迭代（固定初值 / 固定迭代顺序）
# ---------------------------------------------------------------------------


def _canonical_ellipses(total: float) -> np.ndarray:
    """固定初值：风车四椭圆，整体缩放到区域总面积 = ``total``。"""
    scale = math.sqrt(total / _CANONICAL_AREA) if total > 0 else 1.0
    shapes = _CANONICAL.copy()
    shapes[:, :4] *= scale
    return shapes


def _fit_half(total: float) -> float:
    """拟合网格的半边长：刚好包住固定初值那族椭圆（1.41 / √5.4844 ≈ 0.602）。"""
    return 1.41 * math.sqrt(total / _CANONICAL_AREA)


def _fit_objective(shapes: np.ndarray, targets: np.ndarray, raster: _Raster) -> float:
    areas = raster.areas(list(map(tuple, shapes)))
    total = float(targets.sum())
    return float(np.sum(((areas[1:] - targets[1:]) / total) ** 2))


def _fit_ellipses(targets: np.ndarray) -> tuple[np.ndarray, float]:
    """4 集合椭圆拟合：20 个参数按固定顺序坐标下降，无随机数。

    参数顺序写死：椭圆 0..3 × ``(cx, cy, a, b, theta)``；每轮 9 个候选值
    （``_FIT_SCAN = 4``，即 ±4 个等距步）、4 轮（``_FIT_SWEEPS = 4``），步长每轮
    ×0.7。椭圆始终被夹在采样网格内（否则越界部分会被裁掉、目标函数失真）。同一
    输入跨进程逐位一致，``tests/test_layout_venn.py`` 用 sha256 守。
    """
    total = float(targets.sum())
    half = _fit_half(total)
    raster = _Raster(half, _FIT_GRID)
    shapes = _canonical_ellipses(total)
    _clamp_shapes(shapes, half)
    best = _fit_objective(shapes, targets, raster)
    step = 1.0
    for _ in range(_FIT_SWEEPS):
        for index in range(shapes.shape[0]):
            for axis in range(5):
                base = float(shapes[index, axis])
                unit = math.sqrt(total / _CANONICAL_AREA)
                if axis == 4:
                    span = 0.2 * step
                elif axis in (2, 3):
                    span = 0.2 * abs(base) * step
                else:
                    span = 0.35 * unit * step
                chosen = base
                for offset in range(-_FIT_SCAN, _FIT_SCAN + 1):
                    shapes[index, axis] = base + offset * span / _FIT_SCAN
                    _clamp_shapes(shapes, half)
                    score = _fit_objective(shapes, targets, raster)
                    if score < best:
                        best = score
                        chosen = float(shapes[index, axis])
                    shapes[index, axis] = base
                shapes[index, axis] = chosen
        step *= 0.7
    _clamp_shapes(shapes, half)
    return shapes, best


def _clamp_shapes(shapes: np.ndarray, half: float) -> None:
    """把每个椭圆夹进采样网格：长短轴 ≤ 0.95·half，圆心按逐轴外接框收进来。"""
    limit = 0.95 * half
    for row in shapes:
        row[2] = min(max(row[2], 1e-6), limit)
        row[3] = min(max(row[3], 1e-6), limit)
        cos = math.cos(row[4])
        sin = math.sin(row[4])
        half_x = math.sqrt((row[2] * cos) ** 2 + (row[3] * sin) ** 2)
        half_y = math.sqrt((row[2] * sin) ** 2 + (row[3] * cos) ** 2)
        row[0] = min(max(row[0], -(half - half_x)), half - half_x)
        row[1] = min(max(row[1], -(half - half_y)), half - half_y)


# ---------------------------------------------------------------------------
# 公共装配
# ---------------------------------------------------------------------------


def _shape_polygons(
    shapes: Sequence[tuple[float, float, float, float, float]],
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """圆 / 椭圆的轮廓顶点：``(x, y, group)``。"""
    xs: list[np.ndarray] = []
    ys: list[np.ndarray] = []
    groups: list[np.ndarray] = []
    for index, (cx, cy, a, b, theta) in enumerate(shapes):
        cos = math.cos(theta)
        sin = math.sin(theta)

        def curve(t: np.ndarray, cx=cx, cy=cy, a=a, b=b, cos=cos, sin=sin) -> np.ndarray:
            u = a * np.cos(t)
            v = b * np.sin(t)
            return np.column_stack([cx + u * cos - v * sin, cy + u * sin + v * cos])

        points = tessellate(curve, t0=0.0, t1=2.0 * math.pi, steps=_OUTLINE_STEPS)
        xs.append(points[:, 0])
        ys.append(points[:, 1])
        groups.append(np.full(points.shape[0], index, dtype=np.int64))
    return np.concatenate(xs), np.concatenate(ys), np.concatenate(groups)


def _region_table(
    names: Sequence[str],
    counts: np.ndarray,
    areas: np.ndarray,
    *,
    masks: Sequence[int] | None = None,
) -> ColumnTable:
    """区域表：``label`` / ``count`` / ``area``（``mask`` 位掩码也一并带上）。"""
    chosen = list(range(1, counts.size)) if masks is None else list(masks)
    return column_table(
        {
            "label": [_mask_label(mask, names) for mask in chosen],
            "count": np.array([int(counts[mask]) for mask in chosen], dtype=np.int64),
            "area": np.array([float(areas[mask]) for mask in chosen], dtype=np.float64),
            "mask": np.array(chosen, dtype=np.int64),
        }
    )


def _label_layer(
    names: Sequence[str],
    counts: np.ndarray,
    centroids: np.ndarray,
    *,
    masks: Sequence[int] | None = None,
) -> ColumnTable:
    """区域计数标签的锚点（只给计数 > 0 的区域）。"""
    chosen = [
        mask
        for mask in (range(1, counts.size) if masks is None else masks)
        if counts[mask] > 0 and np.isfinite(centroids[mask]).all()
    ]
    return column_table(
        {
            "x": np.array([centroids[mask, 0] for mask in chosen], dtype=np.float64),
            "y": np.array([centroids[mask, 1] for mask in chosen], dtype=np.float64),
            "label": [str(int(counts[mask])) for mask in chosen],
            "region": [_mask_label(mask, names) for mask in chosen],
        }
    )


def _vector_errors(counts: np.ndarray, areas: np.ndarray) -> tuple[float, float, float]:
    """逐区域 ``|area - count|`` 的三个口径（不做「第 0 项是画布外」的假设）。"""
    total = float(counts.sum())
    diff = np.abs(areas - counts)
    max_area_error = float(diff.max() / total) if diff.size else 0.0
    total_area_error = float(diff.sum() / total) if diff.size else 0.0
    meaningful = counts >= max(1.0, 0.01 * total)
    if meaningful.any():
        max_region_error = float((diff[meaningful] / counts[meaningful]).max())
    else:
        max_region_error = 0.0
    return max_area_error, max_region_error, total_area_error


def _area_errors(counts: np.ndarray, areas: np.ndarray) -> tuple[float, float, float]:
    """区域面积的三个口径（见 ``docs/notes/layout.md``）。

    返回 ``(max_area_error, max_region_error, total_area_error)``：

    - ``max_area_error``：单个区域 ``|area - count| / 全集总数`` 的最大值（图级，恒 ≤1）；
    - ``max_region_error``：占全集 ≥1% 的区域里 ``|area - count| / count`` 的最大值
      （更小的区域低于数值积分的分辨率，单列出来没有意义）；
    - ``total_area_error``：``Σ|area - count| / 全集总数``。
    """
    return _vector_errors(counts[1:], areas[1:])


# ---------------------------------------------------------------------------
# Venn（2–4 集合）
# ---------------------------------------------------------------------------


def venn_layout(
    sets: Mapping[str, Iterable[Any]] | Sequence[Iterable[Any]],
) -> LayoutResult:
    """集合交集布局的总入口。

    2 / 3 集合走解析解（圆），4 集合走固定参数化的椭圆迭代；**超过 4 个集合**
    转 :func:`upset_layout`（Venn 在 5 集合以上不可面积正比且不可读）。

    Examples
    --------
    >>> result = venn_layout({"A": [1, 2, 3], "B": [3, 4]})
    >>> result.kind
    'venn'
    >>> result.regions.column("count").values.tolist()
    [2.0, 1.0, 1.0]
    """
    names, groups = _normalise_sets(sets)
    if len(names) > VENN_MAX_SETS:
        return upset_layout(sets)
    counts = _dense_counts(_combinations(names, groups), len(names))
    if counts.sum() == 0:
        raise VennError("所有集合都是空的，没法画集合交集图")
    shapes = _circle_shapes(counts) if len(names) < 4 else _fit_ellipses(counts)[0]
    spec = list(map(tuple, shapes))
    half = _area_bounds(spec)
    areas, centroids = _Raster(half, _AREA_GRID).summarise(spec)
    errors = _area_errors(counts, areas)
    x, y, group = _shape_polygons(list(map(tuple, shapes)))
    table = column_table(
        {
            "x": x,
            "y": y,
            "group": group,
            "label": [names[index] for index in group],
        }
    )
    shapes_table = column_table(
        {
            "label": list(names),
            "x": shapes[:, 0],
            "y": shapes[:, 1],
            "a": shapes[:, 2],
            "b": shapes[:, 3],
            "theta": shapes[:, 4],
        }
    )
    return LayoutResult(
        kind="venn",
        table=table,
        regions=_region_table(names, counts, areas),
        layers={
            "labels": _label_layer(names, counts, centroids),
            "shapes": shapes_table,
        },
        meta={
            "sets": len(names),
            "kind": "circles" if len(names) < 4 else "ellipses",
            "max_area_error": errors[0],
            "max_region_error": errors[1],
            "total_area_error": errors[2],
            "total": float(counts.sum()),
            "half": half,
        },
    )


# ---------------------------------------------------------------------------
# Chow-Ruskey：嵌套矩形划分
# ---------------------------------------------------------------------------


def chow_ruskey_layout(
    sets: Mapping[str, Iterable[Any]] | Sequence[Iterable[Any]],
) -> LayoutResult:
    """Chow-Ruskey 式矩形划分：每个非空交集恰好一个矩形，面积严格正比计数。

    做法：从整块正方形开始，按集合顺序逐位二分——第 k 位把当前每块矩形按
    「含 / 不含第 k 个集合」的计数比例切开，切分轴逐层交替（先竖后横）。固定
    顺序、无随机数；重复计数为 0 的区域不占面积。

    与 SRplot 的 ChowRuskey 的差异：它的矩形沿嵌套环排布，这里是按位递归切分
    （每层都把整块切开），所以**只承诺区域面积与标签**，不承诺排布与集合轮廓。
    """
    names, groups = _normalise_sets(sets)
    if len(names) > 5:
        raise VennError(
            f"Chow-Ruskey 划分最多 5 个集合（2**n 个区域），收到 {len(names)} 个；"
            "更多集合请用 upset_layout()"
        )
    counts = _dense_counts(_combinations(names, groups), len(names))
    if counts.sum() == 0:
        raise VennError("所有集合都是空的，没法画集合交集图")
    total = float(counts.sum())
    side = math.sqrt(total)
    # 每块 = (左上角 x, y, 宽, 高, 该块里还剩的区域掩码集合)
    blocks: list[tuple[float, float, float, float, np.ndarray]] = [
        (0.0, 0.0, side, side, np.arange(1, counts.size))
    ]
    for level in range(len(names)):
        next_blocks: list[tuple[float, float, float, float, np.ndarray]] = []
        for x0, y0, width, height, masks in blocks:
            inside = masks[(masks >> level & 1) == 1]
            outside = masks[(masks >> level & 1) == 0]
            inside_area = float(counts[inside].sum())
            outside_area = float(counts[outside].sum())
            area = inside_area + outside_area
            if area <= 0.0:
                continue
            share = inside_area / area
            if level % 2 == 0:  # 竖切：含该集合的一块在右
                split = width * share
                if inside.size:
                    next_blocks.append((x0 + width - split, y0, split, height, inside))
                if outside.size:
                    next_blocks.append((x0, y0, width - split, height, outside))
            else:  # 横切：含该集合的一块在上
                split = height * share
                if inside.size:
                    next_blocks.append((x0, y0 + height - split, width, split, inside))
                if outside.size:
                    next_blocks.append((x0, y0, width, height - split, outside))
        blocks = next_blocks
    rectangles = {int(masks[0]): (x0, y0, width, height) for x0, y0, width, height, masks in blocks}
    areas = np.zeros(counts.size, dtype=np.float64)
    for mask, (_x0, _y0, width, height) in rectangles.items():
        areas[mask] = width * height
    errors = _area_errors(counts, areas)
    order = sorted(rectangles)
    xs: list[float] = []
    ys: list[float] = []
    group: list[int] = []
    for mask in order:
        x0, y0, width, height = rectangles[mask]
        xs.extend([x0, x0 + width, x0 + width, x0])
        ys.extend([y0, y0, y0 + height, y0 + height])
        group.extend([mask] * 4)
    table = column_table(
        {
            "x": np.array(xs, dtype=np.float64),
            "y": np.array(ys, dtype=np.float64),
            "group": np.array(group, dtype=np.int64),
            "label": [_mask_label(mask, names) for mask in group],
        }
    )
    centroids = np.full((counts.size, 2), np.nan, dtype=np.float64)
    for mask, (x0, y0, width, height) in rectangles.items():
        centroids[mask] = (x0 + width / 2.0, y0 + height / 2.0)
    return LayoutResult(
        kind="chow-ruskey",
        table=table,
        regions=_region_table(names, counts, areas, masks=order),
        layers={
            "labels": _label_layer(names, counts, centroids, masks=order),
            "rectangles": column_table(
                {
                    "label": [_mask_label(mask, names) for mask in order],
                    "xmin": np.array([rectangles[m][0] for m in order], dtype=np.float64),
                    "ymin": np.array([rectangles[m][1] for m in order], dtype=np.float64),
                    "width": np.array([rectangles[m][2] for m in order], dtype=np.float64),
                    "height": np.array([rectangles[m][3] for m in order], dtype=np.float64),
                }
            ),
        },
        meta={
            "sets": len(names),
            "max_area_error": errors[0],
            "max_region_error": errors[1],
            "total_area_error": errors[2],
            "total": total,
            "side": side,
        },
    )


# ---------------------------------------------------------------------------
# 花瓣图（flower plot）
# ---------------------------------------------------------------------------


def _support_radius(a: float, b: float, theta: float, direction: float) -> float:
    """椭圆在单位方向 ``direction`` 上的支撑半径（中心到边界的有向距离）。"""
    phi = direction - theta
    return math.sqrt((a * math.cos(phi)) ** 2 + (b * math.sin(phi)) ** 2)


def _ring_scale(
    centers: np.ndarray,
    angles: np.ndarray,
    semi_major: Sequence[float],
    semi_minor: Sequence[float],
) -> float:
    """求「只放大环半径」的倍数，使任意两片花瓣互不重叠。

    两片花瓣的中心距随环半径等比例放大、方向不变；把方向 ``u`` 上两个椭圆的
    支撑半径之和当作需要的间距（各自落在一条垂直于 ``u`` 的分割线两侧，是
    不重叠的充分条件），对所有 ``i < j`` 取所需倍数，留 2% 余量。
    """
    scale = 1.0
    count = len(centers)
    for i in range(count):
        for j in range(i + 1, count):
            dx = float(centers[j, 0] - centers[i, 0])
            dy = float(centers[j, 1] - centers[i, 1])
            distance = math.hypot(dx, dy)
            if distance <= 0.0:
                continue
            direction = math.atan2(dy, dx)
            needed = 1.02 * (
                _support_radius(semi_major[i], semi_minor[i], float(angles[i]), direction)
                + _support_radius(semi_major[j], semi_minor[j], float(angles[j]), direction)
            )
            scale = max(scale, needed / distance)
    return scale


def flower_layout(
    sets: Mapping[str, Iterable[Any]] | Sequence[Iterable[Any]],
    *,
    core: int | None = None,
) -> LayoutResult:
    """花瓣图：中心圆 = 全体交集，外圈每集合一片椭圆花瓣。

    花瓣面积 ∝ 该集合的大小（`π·a·b`，半轴固定不变），中心圆面积 ∝ 交集大小；
    ``core`` 显式给定时用它（必须 ≤ 最小集合大小），否则取 ``|∩ sets|``。

    避让只**放大环半径**（圆心距），不缩放花瓣：用椭圆支撑半径之和作为两片之间
    需要的间距，对所有 ``i < j`` 求出环放大倍数 ``ring_scale``（≥1，留 2% 余量）。
    面积因此按构造成立，不依赖放大倍数；代价是环拉开后花瓣与中心圆之间会出现
    间隙，``layers["stems"]`` 给出从中心圆到花瓣内端的连接线段（只影响观感，
    不参与面积）。
    """
    names, groups = _normalise_sets(sets)
    sizes = np.array([len(group) for group in groups], dtype=np.float64)
    shared = len(frozenset.intersection(*groups)) if groups else 0
    core_count = shared if core is None else int(core)
    if core_count < 0:
        raise VennError(f"core 不能是负数，收到 {core_count!r}")
    if core_count > int(sizes.min()):
        raise VennError(f"core={core_count} 超过了最小集合 {names[int(sizes.argmin())]!r} 的大小")
    region_counts = np.concatenate([[core_count], sizes])
    total = float(region_counts.sum())

    petal_areas = np.array([max(float(size), 0.0) for size in sizes], dtype=np.float64)
    semi_major = np.sqrt(petal_areas / (math.pi * _PETAL_ASPECT))
    semi_minor = semi_major * _PETAL_ASPECT
    core_radius = math.sqrt(core_count / math.pi)
    count = len(names)
    angles = np.arange(count, dtype=np.float64) * 2.0 * math.pi / count + math.pi / 2.0
    ring = core_radius + semi_major
    centers = np.column_stack([ring * np.cos(angles), ring * np.sin(angles)])
    ring_scale = _ring_scale(centers, angles, semi_major, semi_minor)
    centers = centers * ring_scale

    shapes: list[tuple[float, float, float, float, float]] = []
    if core_count > 0:
        shapes.append((0.0, 0.0, core_radius, core_radius, 0.0))
    for index in range(count):
        shapes.append(
            (
                float(centers[index, 0]),
                float(centers[index, 1]),
                float(semi_major[index]),
                float(semi_minor[index]),
                float(angles[index]),
            )
        )
    x, y, group = _shape_polygons(shapes)
    shape_labels = (["core"] if core_count > 0 else []) + list(names)
    table = column_table(
        {
            "x": x,
            "y": y,
            "group": group,
            "label": [shape_labels[index] for index in group],
        }
    )
    # 面积口径 = 几何面积：半轴没被放大，花瓣 = π·a·b（= 计数），中心圆 = π·r²。
    areas = np.array(
        [math.pi * core_radius**2 if core_count > 0 else 0.0]
        + [math.pi * a * b for a, b in zip(semi_major, semi_minor, strict=True)],
        dtype=np.float64,
    )
    errors = _vector_errors(region_counts, areas)
    shapes_table = column_table(
        {
            "label": shape_labels,
            "x": np.array([shape[0] for shape in shapes], dtype=np.float64),
            "y": np.array([shape[1] for shape in shapes], dtype=np.float64),
            "a": np.array([shape[2] for shape in shapes], dtype=np.float64),
            "b": np.array([shape[3] for shape in shapes], dtype=np.float64),
            "theta": np.array([shape[4] for shape in shapes], dtype=np.float64),
        }
    )
    # 连接线：中心圆边缘 → 花瓣内端（环放大后两者之间会留缝）。
    stem_x: list[float] = []
    stem_y: list[float] = []
    stem_xend: list[float] = []
    stem_yend: list[float] = []
    stem_label: list[str] = []
    for index in range(count):
        start_x = core_radius * math.cos(angles[index])
        start_y = core_radius * math.sin(angles[index])
        end_x = float(centers[index, 0]) - semi_major[index] * math.cos(angles[index])
        end_y = float(centers[index, 1]) - semi_major[index] * math.sin(angles[index])
        if math.hypot(end_x - start_x, end_y - start_y) <= 1e-12:
            continue
        stem_x.append(start_x)
        stem_y.append(start_y)
        stem_xend.append(end_x)
        stem_yend.append(end_y)
        stem_label.append(names[index])
    labels = ["core", *list(names)]
    label_x = [0.0] + [float(centers[index, 0]) for index in range(count)]
    label_y = [0.0] + [float(centers[index, 1]) for index in range(count)]
    return LayoutResult(
        kind="flower",
        table=table,
        regions=column_table(
            {
                "label": labels,
                "count": region_counts.astype(np.int64),
                "area": areas,
            }
        ),
        layers={
            "labels": column_table(
                {
                    "x": np.array(label_x, dtype=np.float64),
                    "y": np.array(label_y, dtype=np.float64),
                    "label": [
                        f"core={core_count}" if index == 0 and core_count > 0 else str(int(value))
                        for index, value in enumerate(region_counts)
                    ],
                    "region": labels,
                }
            ),
            "shapes": shapes_table,
            "stems": column_table(
                {
                    "x": np.array(stem_x, dtype=np.float64),
                    "y": np.array(stem_y, dtype=np.float64),
                    "xend": np.array(stem_xend, dtype=np.float64),
                    "yend": np.array(stem_yend, dtype=np.float64),
                    "region": stem_label,
                }
            ),
        },
        meta={
            "sets": count,
            "ring_scale": float(ring_scale),
            "total": total,
            "max_area_error": errors[0],
            "max_region_error": errors[1],
            "total_area_error": errors[2],
        },
    )


# ---------------------------------------------------------------------------
# UpSet 矩阵
# ---------------------------------------------------------------------------


def upset_layout(
    sets: Mapping[str, Iterable[Any]] | Sequence[Iterable[Any]],
    *,
    top: int | None = None,
) -> LayoutResult:
    """UpSet 矩阵：交集按频次降序排列，柱高与交集频次严格相等。

    返回的主表是交集柱（``xmin`` / ``xmax`` / ``ymin`` / ``ymax`` / ``count``）；
    点阵在 ``layers["matrix"]``（空点 + 实点都给出），连接线在
    ``layers["segments"]``，集合大小条在 ``layers["set_sizes"]``。
    """
    names, groups = _normalise_sets(sets)
    n = len(names)
    combos = _combinations(names, groups)
    ordered = sorted(combos.items(), key=lambda item: (-item[1], item[0]))
    if top is not None:
        if isinstance(top, bool) or not isinstance(top, int) or top < 1:
            raise VennError(f"top 必须是正整数，收到 {top!r}")
        ordered = ordered[:top]
    if not ordered:
        raise VennError("所有集合都是空的，没有可画的交集")
    columns = len(ordered)
    x = np.arange(columns, dtype=np.float64)
    counts = np.array([value for _mask, value in ordered], dtype=np.int64)
    labels = [_mask_label(mask, names) for mask, _value in ordered]
    rows = np.array(list(range(n)), dtype=np.float64)
    bars = column_table(
        {
            "xmin": x - 0.38,
            "xmax": x + 0.38,
            "ymin": np.zeros(columns, dtype=np.float64),
            "ymax": counts.astype(np.float64),
            "label": labels,
            "count": counts,
        }
    )
    dots_x: list[float] = []
    dots_y: list[float] = []
    dots_set: list[str] = []
    dots_label: list[str] = []
    dots_filled: list[bool] = []
    segments_x: list[float] = []
    segments_y: list[float] = []
    segments_end: list[float] = []
    segments_label: list[str] = []
    for column, (mask, _value) in enumerate(ordered):
        members = [index for index in range(n) if mask >> index & 1]
        for index in range(n):
            dots_x.append(float(column))
            dots_y.append(float(n - 1 - index))
            dots_set.append(names[index])
            dots_label.append(labels[column])
            dots_filled.append(index in members)
        if len(members) >= 2:
            top_row = float(n - 1 - members[0])
            bottom_row = float(n - 1 - members[-1])
            segments_x.append(float(column))
            segments_y.append(bottom_row)
            segments_end.append(top_row)
            segments_label.append(labels[column])
    set_sizes = np.array([len(group) for group in groups], dtype=np.float64)
    set_table = column_table(
        {
            "label": list(names),
            "count": set_sizes.astype(np.int64),
            "y": (n - 1 - rows).astype(np.float64),
            "xmin": np.zeros(n, dtype=np.float64),
            "xmax": set_sizes,
            "ymin": (n - 1 - rows) - 0.3,
            "ymax": (n - 1 - rows) + 0.3,
        }
    )
    label_rows = column_table(
        {
            "x": x,
            "y": counts.astype(np.float64),
            "label": [str(int(value)) for value in counts],
            "region": labels,
        }
    )
    return LayoutResult(
        kind="upset",
        table=bars,
        regions=column_table(
            {
                "label": labels,
                "count": counts,
                "area": counts.astype(np.float64),
                "mask": np.array([mask for mask, _value in ordered], dtype=np.int64),
            }
        ),
        layers={
            "matrix": column_table(
                {
                    "x": np.array(dots_x, dtype=np.float64),
                    "y": np.array(dots_y, dtype=np.float64),
                    "set": dots_set,
                    "region": dots_label,
                    "filled": np.array(dots_filled, dtype=bool),
                }
            ),
            "segments": column_table(
                {
                    "x": np.array(segments_x, dtype=np.float64),
                    "y": np.array(segments_y, dtype=np.float64),
                    "xend": np.array(segments_x, dtype=np.float64),
                    "yend": np.array(segments_end, dtype=np.float64),
                    "region": segments_label,
                }
            ),
            "set_sizes": set_table,
            "labels": label_rows,
        },
        meta={
            "sets": n,
            "columns": columns,
            "total": float(counts.sum()),
            "order": "count desc, mask asc",
            # 柱高与计数逐位相等，没有积分误差；三项写 0 保持与其它布局同形。
            "max_area_error": 0.0,
            "max_region_error": 0.0,
            "total_area_error": 0.0,
        },
    )
