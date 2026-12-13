"""凹凸图（bump chart）几何（SIL-1221 / 计划 §5.7）：`geom_bump()`。

参考实现是 `ggbump::geom_bump()`：`StatBump$compute_group()` 先按 `x` 排序，再对
相邻两个控制点调用 `rank_sigmoid()` → `sigmoid()`，因此曲线是**逐段 logistic
S 曲线**，不是样条：

```r
sigmoid <- function(x_from, x_to, y_from, y_to, smooth = 5, n = 100) {
  x <- seq(-smooth, smooth, length = n)
  y <- exp(x) / (exp(x) + 1)
  data.frame(x = (x + smooth) / (smooth * 2) * (x_to - x_from) + x_from,
             y = y * (y_to - y_from) + y_from)
}
```

`ggbump::geom_bump()` 的默认参数是 `smooth = 8`、`n = 100`（`rank_sigmoid()` 内部
固定 100 点/段）。本模块用同一份数学写成纯 numpy 实现，常量
:data:`BUMP_SMOOTH` / :data:`SAMPLES_PER_SEGMENT` **写死**并在
`docs/notes/sil1209-examples.md` 记档。

两条与 ggbump 一致的细节：

- **控制点只是渐近经过**：`s == ±smooth` 时 logistic 取值为
  `1 / (1 + exp(±8))`，即端点离控制点还有段差的 0.000335；名次差 ≤ 5 时约
  0.0017 个名次（4×3 in 面板 36 pt/单位下 ≈ 0.06 pt）。这是参考包的行为，
  不做端点修正。
- **段与段之间保留重复端点**：`sigmoid()` 每段都含 `s = ±smooth` 两端，
  `rank_sigmoid()` 直接按段拼接，所以控制点 `x` 上会出现两个顶点（y 相差
  0.000335 个段差）。折线渲染没有影响，顶点数与 ggbump 相同。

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

#: `ggbump::geom_bump(smooth =)` 的缺省值；logistic 的 `seq(-smooth, smooth)` 端点。
BUMP_SMOOTH = 8.0
#: `ggbump::rank_sigmoid()` 每段的点数（`sigmoid(n = 100)`）。
SAMPLES_PER_SEGMENT = 100


def _as_vector(values: Any, name: str) -> np.ndarray:
    array = np.asarray(values, dtype=np.float64).reshape(-1)
    if array.size == 0:
        raise GeomError(f"bump_curve() 的 {name} 不能为空")
    if not np.all(np.isfinite(array)):
        raise GeomError(f"bump_curve() 的 {name} 必须是有限数")
    return array


def _logistic_segment(
    x_from: float,
    x_to: float,
    y_from: float,
    y_to: float,
    *,
    smooth: float,
    samples: int,
) -> tuple[np.ndarray, np.ndarray]:
    """一段 ggbump `sigmoid()`（数据坐标，含两端）。"""
    s = np.linspace(-smooth, smooth, samples, dtype=np.float64)
    weight = np.exp(s) / (np.exp(s) + 1.0)
    xs = (s + smooth) / (smooth * 2.0) * (x_to - x_from) + x_from
    ys = weight * (y_to - y_from) + y_from
    return xs, ys


def bump_curve(
    x: Any,
    y: Any,
    *,
    smooth: float = BUMP_SMOOTH,
    samples: int = SAMPLES_PER_SEGMENT,
) -> tuple[np.ndarray, np.ndarray]:
    """把一组 `(x, y)` 控制点连成 ggbump 的逐段 logistic 曲线（数据坐标）。

    返回的顶点按 `x` 非降序；点数 = `(控制点数 − 1) × samples`。段与段之间
    控制点处的两个端点都会保留（与 `rank_sigmoid()` 的拼接方式一致）。
    `smooth` 是 logistic 的取值半宽（越大越陡），`samples` 是每段点数；
    两者都必须有限且为正。
    """
    xs = _as_vector(x, "x")
    ys = _as_vector(y, "y")
    if xs.size != ys.size:
        raise GeomError(f"bump_curve() 的 x / y 长度必须一致，收到 {xs.size} / {ys.size}")
    if xs.size < 2:
        raise GeomError("bump_curve() 至少需要 2 个控制点")
    if not math.isfinite(float(smooth)) or float(smooth) <= 0.0:
        raise GeomError(f"bump_curve() 的 smooth 必须是 >0 的有限数，收到 {smooth!r}")
    if isinstance(samples, bool) or int(samples) != samples or int(samples) < 2:
        raise GeomError(f"bump_curve() 的 samples 必须是 ≥2 的整数，收到 {samples!r}")

    order = np.argsort(xs, kind="stable")
    xs = xs[order]
    ys = ys[order]
    if np.any(np.diff(xs) <= 0.0):
        raise GeomError(
            "geom_bump 要求同一组里的 x 互不相同（bump 图每个时间点只有一个名次）；"
            "重复的 x 没有唯一解"
        )

    out_x: list[np.ndarray] = []
    out_y: list[np.ndarray] = []
    for index in range(xs.size - 1):
        segment_x, segment_y = _logistic_segment(
            float(xs[index]),
            float(xs[index + 1]),
            float(ys[index]),
            float(ys[index + 1]),
            smooth=float(smooth),
            samples=int(samples),
        )
        out_x.append(segment_x)
        out_y.append(segment_y)
    return np.concatenate(out_x), np.concatenate(out_y)


def _group_values(data: ColumnTable) -> np.ndarray:
    if "group" in data:
        return np.asarray(data.column("group").values, dtype=np.float64)
    return np.zeros(data.nrows, dtype=np.float64)


class BumpRenderer(GeomRenderer):
    """`geom_bump`：每组一条 ggbump 逐段 logistic 曲线。"""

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
