"""凹凸图（bump chart）几何（SIL-1221 / 计划 §5.7）：`geom_bump()`。

`ggbump::geom_bump()` 在 R 侧用 `grid::xsplineGrob(shape = 1)` 把「名次随时间
变化」的点连成一条穿过所有控制点的平滑曲线。`shape = 1` 的 xspline 是
**cardinal spline**，等价于以控制点为节点的三次 Hermite 插值；本模块用同一份
数学写成纯 numpy 实现：

- 控制点按 `x` 稳定排序；同一组里 `x` 重复没有唯一解，直接报
  :class:`~ggcore.geom.base.GeomError`（bump 图每个 x 只有一个名次）。
- 节点切向量取居中的差商
  `m_i = (y[i+1] - y[i-1]) / (x[i+1] - x[i-1])`，端点用单侧差商；再乘
  :data:`BUMP_SMOOTH`（对应 xspline 的张力，`0` 退化成折线）。
- 每段固定采样 :data:`SAMPLES_PER_SEGMENT` 个点（含左端点、不含右端点），
  最后补上终点的最后一个控制点。

两个常量**写死**并在 `docs/notes/sil1209-examples.md` 记档：平滑
`BUMP_SMOOTH = 1.0`、采样 `SAMPLES_PER_SEGMENT = 32`。采样步长固定意味着
同一份数据在任何进程里都得到同一串顶点，IR 的 sha256 跨进程一致
（`tests/test_geom_bump.py` 有子进程对拍）。

绘制与其它 geom 同口径：数据坐标先经 `munch_xy()` 投影到面板 npc（非线性
坐标会自动细分），再交给 `polyline_grob`；`gp` 取每组第一行。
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
from ggcore.grobs import g_tree, null_grob, polyline_grob
from ggcore.units import unit

__all__ = ["BUMP_SMOOTH", "SAMPLES_PER_SEGMENT", "BumpRenderer", "bump_curve"]

#: xspline `shape = 1` 的张力。`1.0` = 标准 cardinal spline；`0.0` = 折线。
BUMP_SMOOTH = 1.0
#: 每段（相邻两个控制点之间）的采样点数；含左端点、不含右端点。
SAMPLES_PER_SEGMENT = 32


def _as_vector(values: Any, name: str) -> np.ndarray:
    array = np.asarray(values, dtype=np.float64).reshape(-1)
    if array.size == 0:
        raise GeomError(f"bump_curve() 的 {name} 不能为空")
    if not np.all(np.isfinite(array)):
        raise GeomError(f"bump_curve() 的 {name} 必须是有限数")
    return array


def _hermite(
    x0: np.ndarray,
    x1: np.ndarray,
    y0: np.ndarray,
    y1: np.ndarray,
    m0: np.ndarray,
    m1: np.ndarray,
    samples: int,
) -> tuple[np.ndarray, np.ndarray]:
    """逐段三次 Hermite；`t = (i + k/samples) / i` 的固定步长。"""
    t = np.arange(samples, dtype=np.float64) / float(samples)
    t = t[:, None]
    h = (x1 - x0)[None, :]
    h00 = 2.0 * t**3 - 3.0 * t**2 + 1.0
    h10 = t**3 - 2.0 * t**2 + t
    h01 = -2.0 * t**3 + 3.0 * t**2
    h11 = t**3 - t**2
    xs = x0[None, :] + t * h
    ys = h00 * y0[None, :] + h10 * h * m0[None, :] + h01 * y1[None, :] + h11 * h * m1[None, :]
    # 逐段展开（不是逐 t 展开）：顶点必须按 x 递增排列，折线才不会来回跳。
    return xs.T.reshape(-1), ys.T.reshape(-1)


def bump_curve(
    x: Any,
    y: Any,
    *,
    smooth: float = BUMP_SMOOTH,
    samples: int = SAMPLES_PER_SEGMENT,
) -> tuple[np.ndarray, np.ndarray]:
    """把一组 `(x, y)` 控制点插值成穿过所有点的平滑折线（数据坐标）。

    返回的顶点按 `x` 升序；点数 = `(n - 1) * samples + 1`。`smooth` 缩放节点
    切向量（0 = 折线），`samples` 是每段采样数，两者都必须有限且为正（`smooth`
    允许 0）。
    """
    xs = _as_vector(x, "x")
    ys = _as_vector(y, "y")
    if xs.size != ys.size:
        raise GeomError(f"bump_curve() 的 x / y 长度必须一致，收到 {xs.size} / {ys.size}")
    if xs.size < 2:
        raise GeomError("bump_curve() 至少需要 2 个控制点")
    if not math.isfinite(float(smooth)) or float(smooth) < 0.0:
        raise GeomError(f"bump_curve() 的 smooth 必须是 ≥0 的有限数，收到 {smooth!r}")
    if isinstance(samples, bool) or int(samples) != samples or int(samples) < 1:
        raise GeomError(f"bump_curve() 的 samples 必须是 ≥1 的整数，收到 {samples!r}")

    order = np.argsort(xs, kind="stable")
    xs = xs[order]
    ys = ys[order]
    if np.any(np.diff(xs) <= 0.0):
        raise GeomError(
            "geom_bump 要求同一组里的 x 互不相同（bump 图每个时间点只有一个名次）；"
            "重复的 x 没有唯一解"
        )

    # 节点切向量：内部点用居中差商，端点单侧差商。
    slopes = np.diff(ys) / np.diff(xs)
    tangents = np.empty_like(ys)
    tangents[0] = slopes[0]
    tangents[-1] = slopes[-1]
    if xs.size > 2:
        tangents[1:-1] = (ys[2:] - ys[:-2]) / (xs[2:] - xs[:-2])
    else:
        tangents[1] = slopes[0]
    tangents *= float(smooth)

    dense_x, dense_y = _hermite(
        xs[:-1],
        xs[1:],
        ys[:-1],
        ys[1:],
        tangents[:-1],
        tangents[1:],
        int(samples),
    )
    return np.append(dense_x, xs[-1]), np.append(dense_y, ys[-1])


def _group_values(data: ColumnTable) -> np.ndarray:
    if "group" in data:
        return np.asarray(data.column("group").values, dtype=np.float64)
    return np.zeros(data.nrows, dtype=np.float64)


class BumpRenderer(GeomRenderer):
    """`geom_bump`：每组一条穿过控制点的平滑折线。"""

    name = "bump"
    non_missing_aes = ("x", "y")

    def draw(self, geom: Any, build: Any, panel: Any, coord: Any, theme: Any, metrics: Any) -> Any:
        data = build.data
        if data.nrows < 2:
            return null_grob(name="geom_bump")
        smooth = float(build.params.get("smooth", BUMP_SMOOTH))
        samples = int(build.params.get("samples", SAMPLES_PER_SEGMENT))
        x = table_numeric(data, "x")
        y = table_numeric(data, "y")
        groups = _group_values(data)
        colours = table_values(data, "colour", "black")
        linewidth = table_numeric(data, "linewidth", default=0.5)
        linetype = table_values(data, "linetype", 1)
        alpha = table_numeric(data, "alpha", default=math.nan)

        grobs: list[Any] = []
        for key in dict.fromkeys(groups.tolist()):
            rows = np.flatnonzero(groups == key)
            if rows.size < 2:
                continue
            curve_x, curve_y = bump_curve(x[rows], y[rows], smooth=smooth, samples=samples)
            px, py, _ids = munch_xy(
                panel,
                curve_x,
                curve_y,
                [0.0] * curve_x.size,
                closed=False,
            )
            first = int(rows[0])
            grobs.append(
                polyline_grob(
                    unit(px.tolist(), "native"),
                    unit(py.tolist(), "native"),
                    default_units="native",
                    name="geom_bump",
                    gp={
                        "col": alpha_colour(colours[first], alpha[first]),
                        "lwd": float(linewidth[first]) * POINT_PER_MM,
                        "lty": lty_value(linetype[first]),
                    },
                )
            )
        if not grobs:
            return null_grob(name="geom_bump")
        if len(grobs) == 1:
            return grobs[0]
        return g_tree(*grobs, name="geom_bump")
