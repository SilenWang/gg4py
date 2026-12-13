"""河流图（streamgraph）几何（SIL-1231 / 计划 §6.10）：`geom_stream()`。

河流图 = **居中堆叠 + 平滑基线**：每个 `x` 上把各组的 `y` 平滑成一条高度曲线，
再以 `y = 0` 为对称中心把这些高度累加成带状区间，最后离散成 `polygon` 图元。
对应 SIL-1196 158 行清单的行 22、25。

```python
ggplot(df, aes(x="year", y="n", fill="character")) + geom_stream()
```

三条与 `geom_area` + `position_stack` 的**语义差别**（详见 `docs/notes/stream.md`）：

- **stream 是 geom，不是 position。** 堆叠发生在这一层的绘制期（`draw()`），
  图层默认的 `position` 仍是 `identity`；`geom_area(position="stack")` 的堆叠是
  `PositionStack$compute_panel()` 在 stat 之后做的，它只累加、不平滑、不居中。
  因此 `geom_stream(position="stack")` 不会「再叠一次」，位置调整保持惰性。
- **基线是平滑出来的，不是原始累计和。** 每一组先被核平滑成一条高度曲线，
  再累加成边界，所以带子的上下沿都是平滑曲线；`position_stack` 的 `ymin/ymax`
  逐点等于原始 `y` 的累计和，点是折点不是曲线。
- **中心线固定在 0。** `mirror` 取 `init = -Σh/2`，堆叠后整体关于 `y = 0`
  严格对称（`max(ymax) + min(ymin) == 0`）；`position_stack` 永远从 0 往上铺。

参数口径（固定默认值，见 `docs/notes/stream.md`）：

- `bandwidth`：高斯核的标准差，**以 x 数据跨度的比例表示**（无量纲，缺省
  :data:`STREAM_BANDWIDTH`）。注意它**不是** `ggstream::geom_stream(bw =)`：
  后者的 `bw` 是 `stats::smooth.spline(spar =)`，两者不可换算，所以这里换了
  名字，也不承诺与 ggstream 逐像素一致（理由见 notes 的 T3 兜底一节）。
- `n_grid`：平滑曲线在 x 上的采样点数（缺省 :data:`STREAM_N_GRID`），同时决定
  每个带状多边形的顶点数（2 × `n_grid`）。
- 网格恰好铺满 ``[min(x), max(x)]``，不做平滑外扩（ggstream 的 `extra_span` /
  `true_range` 在本实现里不存在）：边界用核回归归一化处理，所以结果不随
  `n_grid` 变，`n_grid` 只控制折线密度。
- `type`：`"mirror"`（缺省，关于 0 对称）或 `"ridge"`（从 0 往上堆）。

平滑分两步：先在网格上把每组的高度**线性插值**，再做**归一化的高斯核回归**
（Nadaraya–Watson）。核回归只按网格内权重归一化，所以结果与 `n_grid` 无关，
两端也不会被当成 0 拉低。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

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

__all__ = [
    "STREAM_BANDWIDTH",
    "STREAM_N_GRID",
    "StreamBands",
    "StreamRenderer",
    "kernel_smooth",
    "stack_heights",
    "stream_bands",
    "stream_grid",
]

#: 高斯核的缺省带宽，单位是 **x 数据跨度的比例**（0.06 × 跨度）。
#: `ggstream` 的 `bw = 0.75` 是 `smooth.spline(spar =)`，语义不同，见模块 docstring。
STREAM_BANDWIDTH = 0.06
#: 平滑曲线的缺省采样点数（每个带状多边形 2 × 该值 个顶点）。
STREAM_N_GRID = 256

#: 支持的堆叠方向：`mirror` 关于 0 对称，`ridge` 从 0 往上。
STREAM_TYPES = ("mirror", "ridge")


@dataclass(frozen=True, slots=True)
class StreamBands:
    """一个面板里所有组的高度与上下边界（形状都是 `组数 × 网格点数`）。"""

    x: np.ndarray
    #: 堆叠顺序 = 各组在输入里**首次出现**的顺序（`geom_stream` 传升序的 `group`）。
    groups: tuple[Any, ...]
    heights: np.ndarray
    ymin: np.ndarray
    ymax: np.ndarray


def _as_vector(values: Any, name: str) -> np.ndarray:
    array = np.asarray(values, dtype=np.float64).reshape(-1)
    if array.size == 0:
        raise GeomError(f"geom_stream 的 {name} 不能为空")
    return array


def stream_grid(
    x: Any,
    *,
    n_grid: int = STREAM_N_GRID,
) -> np.ndarray:
    """平滑曲线在 x 上的均匀采样网格：**恰好铺满 `[min(x), max(x)]`**。

    两端就是数据的两个端点——网格外的值按 0 处理，所以边界正好落在离散卷积的
    数组端上，结果不随 `n_grid` 变（没有「外扩再裁剪」那一步的量化误差）。
    `n_grid` 是总点数，索引 0 / -1 分别是 `min(x)` / `max(x)`。
    """
    xs = _as_vector(x, "x")
    finite = xs[np.isfinite(xs)]
    if finite.size < 2:
        raise GeomError("geom_stream 的 x 至少要有一个以上的有限取值")
    if isinstance(n_grid, bool) or not float(n_grid).is_integer() or n_grid < 2:
        raise GeomError(f"geom_stream 的 n_grid 必须是 ≥2 的整数，收到 {n_grid!r}")
    low = float(finite.min())
    high = float(finite.max())
    if high - low <= 0.0:
        raise GeomError("geom_stream 的 x 必须有两个以上不同的取值（跨度 > 0）")
    return np.linspace(low, high, int(n_grid), dtype=np.float64)


def kernel_smooth(
    grid: np.ndarray,
    x: Any,
    y: Any,
    *,
    bandwidth: float,
) -> np.ndarray:
    """一组的 `(x, y)` 样本 → 网格上的高斯核平滑曲线（单位与 `y` 相同）。

    两步，都是确定性的：

    1. **成表**：同一个 `x` 上的多行相加（与 `stat` 的同一个 x 求和同口径），
       再在网格上**线性插值**。
    2. **核回归**（Nadaraya–Watson）：先与标准差 `bandwidth` 的高斯核卷积，再除以
       「1 与同一个核的卷积」——即用**落在网格内的核权重之和**归一化。核截断在
       ±4σ。这样两端不会被当成 0 拉低（不是零填充），而且归一化只依赖网格内的
       权重，所以结果与 `n_grid` 无关：`n_grid` 只决定折线多密。
       `ggstream` 用的是 `smooth.spline(spar =)` 加零填充外扩，语义不同，见
       `docs/notes/stream.md`。
    """
    xs = _as_vector(x, "x")
    ys = _as_vector(y, "y")
    if xs.size != ys.size:
        raise GeomError(f"geom_stream 的 x / y 长度必须一致，收到 {xs.size} / {ys.size}")
    points = np.asarray(grid, dtype=np.float64).reshape(-1)
    if points.size < 2:
        raise GeomError("geom_stream 的网格至少要有 2 个点")
    if not math.isfinite(float(bandwidth)) or float(bandwidth) <= 0.0:
        raise GeomError(f"geom_stream 的 bandwidth 必须是 >0 的有限数，收到 {bandwidth!r}")
    keep = np.isfinite(xs) & np.isfinite(ys)
    xs = xs[keep]
    ys = ys[keep]
    if xs.size == 0:
        return np.zeros(points.size, dtype=np.float64)

    order = np.argsort(xs, kind="stable")
    unique_x, inverse = np.unique(xs[order], return_inverse=True)
    totals = np.bincount(inverse, weights=ys[order], minlength=unique_x.size)
    series = np.interp(points, unique_x, totals, left=0.0, right=0.0)

    step = float(points[1] - points[0])
    sigma_steps = float(bandwidth) / step
    radius = max(1, math.ceil(4.0 * sigma_steps))
    offsets = np.arange(-radius, radius + 1, dtype=np.float64)
    kernel = np.exp(-0.5 * (offsets / sigma_steps) ** 2)
    kernel /= kernel.sum()
    # 梯形法则：两个端点的格宽只有半格，分子 / 分母同步折半（否则边界值会
    # 随网格步长线性漂移，折线误差就不收敛了）。
    support = np.ones_like(series)
    series[0] *= 0.5
    series[-1] *= 0.5
    support[0] *= 0.5
    support[-1] *= 0.5
    # `np.convolve(..., mode="same")` 在核比数据长时会返回核的长度，这里统一
    # 先做 full 再按中心切片，保证输出长度恒等于网格点数。
    offset = (kernel.size - 1) // 2

    def _centred(values: np.ndarray) -> np.ndarray:
        return np.convolve(values, kernel, mode="full")[offset : offset + values.size]

    numerator = _centred(series)
    # 核回归的归一化：除以「网格内的权重之和」（= 常数 1 的同一卷积）。
    weights = _centred(support)
    return numerator / weights


def stack_heights(heights: Any, *, center: str = "mirror") -> tuple[np.ndarray, np.ndarray]:
    """`组数 × 点数` 的高度 → 堆叠后的 `(ymin, ymax)`（同形状）。

    第 1 组在最上面，依次往下；`mirror` 的起始基线是 `-Σh/2`（关于 0 对称），
    `ridge` 从 0 起。相邻两带严格相接：`ymax[i + 1] == ymin[i]`。
    """
    values = np.asarray(heights, dtype=np.float64)
    if values.ndim != 2:
        raise GeomError(f"geom_stream 的高度表必须是二维，收到 {values.ndim} 维")
    if not np.all(np.isfinite(values)):
        raise GeomError("geom_stream 的高度必须是有限数")
    if np.any(values < 0.0):
        raise GeomError("geom_stream 的高度不能为负")
    if center not in STREAM_TYPES:
        raise GeomError(f"geom_stream 的 type 只能是 {STREAM_TYPES}，收到 {center!r}")
    totals = values.sum(axis=0)
    init = -totals / 2.0 if center == "mirror" else np.zeros_like(totals)
    # suffix[j] = Σ_{k≥j} h_k；第 j 组的下界 = init + Σ_{k>j} h_k。
    suffix = np.cumsum(values[::-1], axis=0)[::-1]
    ymin = init[np.newaxis, :] + (suffix - values)
    ymax = ymin + values
    return ymin, ymax


def stream_bands(
    x: Any,
    y: Any,
    group: Any,
    *,
    bandwidth: float = STREAM_BANDWIDTH,
    n_grid: int = STREAM_N_GRID,
    type: str = "mirror",
) -> StreamBands:
    """把一个面板的数据算成各组的高度与上下边界。

    - `x` / `y` / `group` 等长；缺失值（非有限）整行丢弃。
    - `group` 的升序就是堆叠顺序：第一组在最上面。
    - `bandwidth` 是**x 跨度的比例**（无量纲），乘以数据的 x 跨度得到核的标准差。
    - 网格恰好铺满 `[min(x), max(x)]`：本实现没有 ggstream 的 `extra_span` /
      `true_range` / `trim` 三个参数，两端由核回归的归一化收口（见
      `docs/notes/stream.md` §3）。
    """
    xs = _as_vector(x, "x")
    ys = _as_vector(y, "y")
    keys = np.asarray(group).reshape(-1)
    if not (xs.size == ys.size == keys.size):
        raise GeomError(
            f"geom_stream 的 x / y / group 长度必须一致，收到 {xs.size} / {ys.size} / {keys.size}"
        )
    if not math.isfinite(float(bandwidth)) or float(bandwidth) <= 0.0:
        raise GeomError(f"geom_stream 的 bandwidth 必须是 >0 的有限数，收到 {bandwidth!r}")
    if type not in STREAM_TYPES:
        raise GeomError(f"geom_stream 的 type 只能是 {STREAM_TYPES}，收到 {type!r}")
    keep = np.isfinite(xs) & np.isfinite(ys)
    if not np.all(keep):
        xs, ys, keys = xs[keep], ys[keep], keys[keep]
    if xs.size == 0:
        raise GeomError("geom_stream 在删掉缺失值之后没有数据")
    grid = stream_grid(xs, n_grid=n_grid)
    span = float(xs.max() - xs.min())
    sigma = float(bandwidth) * span

    # 堆叠顺序是首次出现顺序：渲染器先把行按 `group` 升序排好，所以它就是
    # ggplot2 的层序（第 1 组在最上面）；独立调用时传什么顺序就按什么顺序叠。
    ordered = tuple(dict.fromkeys(keys.tolist()))
    heights = np.zeros((len(ordered), grid.size), dtype=np.float64)
    for position, key in enumerate(ordered):
        mask = keys == key
        heights[position] = kernel_smooth(grid, xs[mask], ys[mask], bandwidth=sigma)
    heights = np.maximum(heights, 0.0)
    ymin, ymax = stack_heights(heights, center=type)
    return StreamBands(x=grid, groups=ordered, heights=heights, ymin=ymin, ymax=ymax)


def _stream_params(params: Any) -> tuple[float, int, str]:
    """图层参数 → `(bandwidth, n_grid, type)`，并逐项校验。"""
    bandwidth = float(params.get("bandwidth", STREAM_BANDWIDTH))
    n_grid = int(params.get("n_grid", STREAM_N_GRID))
    kind = str(params.get("type", "mirror"))
    if not math.isfinite(bandwidth) or bandwidth <= 0.0:
        raise GeomError(f"geom_stream 的 bandwidth 必须是 >0 的有限数，收到 {bandwidth!r}")
    if isinstance(params.get("n_grid", STREAM_N_GRID), bool) or n_grid < 2:
        raise GeomError(f"geom_stream 的 n_grid 必须是 ≥2 的整数，收到 {n_grid!r}")
    if kind not in STREAM_TYPES:
        raise GeomError(f"geom_stream 的 type 只能是 {STREAM_TYPES}，收到 {kind!r}")
    return bandwidth, n_grid, kind


class StreamRenderer(GeomRenderer):
    """`geom_stream`：每组一条居中堆叠、基线平滑的带状多边形。"""

    name = "stream"
    non_missing_aes = ("x", "y")

    def draw(self, geom: Any, build: Any, panel: Any, coord: Any, theme: Any, metrics: Any) -> Any:
        data = build.data
        if data.nrows == 0:
            return null_grob(name="geom_stream")
        bandwidth, n_grid, kind = _stream_params(build.params)
        # 行按 `group` 升序排一遍：`stream_bands()` 的堆叠顺序是首次出现顺序，
        # 排序后即 ggplot2 的第 1 组在最上面（与 `position_stack` 的层序同向）。
        raw_groups = table_numeric(data, "group", default=0.0)
        order = np.argsort(raw_groups, kind="stable")
        x = table_numeric(data, "x")[order]
        y = table_numeric(data, "y")[order]
        groups = raw_groups[order]
        bands = stream_bands(
            x,
            y,
            groups,
            bandwidth=bandwidth,
            n_grid=n_grid,
            type=kind,
        )
        fills = table_values(data, "fill", "grey20")
        colours = table_values(data, "colour", None)
        linewidth = table_numeric(data, "linewidth", default=0.5)
        linetype = table_values(data, "linetype", 1)
        alpha = table_numeric(data, "alpha", default=math.nan)

        # 每组取**原行序**里的第一行来读颜色 / 线型（排序只服务堆叠顺序）。
        first_row: dict[float, int] = {}
        for index in range(data.nrows):
            first_row.setdefault(float(raw_groups[index]), index)

        grid = bands.x
        back_x = grid[::-1]
        grobs: list[Any] = []
        for position, key in enumerate(bands.groups):
            if key not in first_row:
                continue
            band_y = np.concatenate((bands.ymin[position], bands.ymax[position][::-1]))
            band_x = np.concatenate((grid, back_x))
            qx, qy, ids = munch_xy(panel, band_x, band_y, [key] * band_x.size)
            row = first_row[key]
            grobs.append(
                polygon_grob(
                    unit(qx.tolist(), "native"),
                    unit(qy.tolist(), "native"),
                    id=ids,
                    default_units="native",
                    name="geom_stream",
                    gp={
                        "col": alpha_colour(colours[row], alpha[row]),
                        "fill": alpha_colour(fills[row], alpha[row]),
                        "lwd": float(linewidth[row]) * POINT_PER_MM,
                        "lty": lty_value(linetype[row]),
                    },
                )
            )
        if not grobs:
            return null_grob(name="geom_stream")
        if len(grobs) == 1:
            return grobs[0]
        return g_tree(*grobs, name="geom_stream")
