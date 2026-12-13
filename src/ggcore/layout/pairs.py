"""B2-PAIRS · n×n 散点矩阵布局（纯 numpy；计划 §5.5，1 例）。

对 ``n`` 个变量铺一张 **n×n 等分格**：第 ``i`` 行第 ``j`` 列画「变量 j 为 x、
变量 i 为 y」的散点，对角线画变量名。本模块只算**几何与共享范围**，不构造
ggplot、不 import ``ggcore.composition``：组合接线由调用方复用 #163 已合入的
``wrap_plots`` / ``plot_layout`` / ``align_scales``（与 SIL-1212 的边际图同一套
辅助函数，不另写一套）。

坐标契约（与 ``docs/notes/layout.md`` §8 一致）：

- 默认在 ``xlim = ylim = (0, 1)`` 的归一化画布上等分；行 0 在最上方，列 0 在
  最左方（与阅读顺序、``wrap_plots(byrow=True)`` 一致）。
- 每个格子一行：``row`` / ``col``（0 起） + ``xmin`` / ``xmax`` / ``ymin`` /
  ``ymax`` + 中心 ``x`` / ``y`` + ``is_diagonal`` + ``label``（对角线是变量名，
  其余为空串）。
- **共享范围**：第 ``j`` 列的 x 范围与第 ``j`` 行的 y 范围是同一个变量的
  :func:`pairs_ranges` 结果，所以 ``(i, j)`` 的 x 范围恒等于 ``(j, i)`` 的 y
  范围；``pairs_limits()`` 把这条约束直接给组合层用。
- 边距（``gap``）只影响格子之间的缝，不影响「等分」：所有格子宽高严格相等。

确定性：没有随机数、没有依赖哈希顺序的遍历；同一输入跨进程结果逐位相同。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from ggcore.data import ColumnTable
from ggcore.layout import LayoutResult, assemble_table

__all__ = ["PairsError", "pairs_layout", "pairs_limits", "pairs_ranges"]


class PairsError(ValueError):
    """散点矩阵布局的入参错误。"""


# ---------------------------------------------------------------------------
# 变量名 / 范围
# ---------------------------------------------------------------------------


def _feature_names(features: Sequence[str]) -> tuple[str, ...]:
    """校验变量名：非空、唯一、字符串，并固定顺序。"""
    if isinstance(features, (str, bytes)):
        raise PairsError("features 必须是变量名序列，不能是单个字符串")
    names = tuple(features)
    if not names:
        raise PairsError("features 至少要有 1 个变量")
    seen: set[str] = set()
    for name in names:
        if not isinstance(name, str):
            raise PairsError(f"变量名必须是 str，收到 {type(name).__name__}")
        if not name:
            raise PairsError("变量名不能是空字符串")
        if name in seen:
            raise PairsError(f"变量名重复：{name!r}（对角线标签必须唯一）")
        seen.add(name)
    return names


def _numeric_values(values: Any, name: str) -> np.ndarray[Any, Any]:
    """把一列变成 float64 一维数组；非数值列直接报错。"""
    array = np.asarray(values)
    if array.ndim != 1:
        raise PairsError(f"变量 {name!r} 必须是一维序列，收到形状 {array.shape}")
    if array.dtype.kind not in ("f", "i", "u"):
        raise PairsError(f"变量 {name!r} 不是数值列（dtype={array.dtype}）")
    return array.astype(np.float64, copy=False)


def _range_of(values: Any, name: str) -> tuple[float, float]:
    """一个变量的 ``(min, max)``；非有限值忽略，常量列按 5% 对称撑开。"""
    numeric = _numeric_values(values, name)
    finite = numeric[np.isfinite(numeric)]
    if finite.size == 0:
        raise PairsError(f"变量 {name!r} 没有有限数值，无法确定范围")
    low = float(finite.min())
    high = float(finite.max())
    if low == high:
        # 常量列若直接 limits=(c, c)，面板范围会塌成一个点、坐标轴退化；
        # 固定按 5% 对称撑开（0 用 0.5），保证确定性且与 ggplot2 的直觉一致。
        pad = 0.05 * abs(low) if low != 0.0 else 0.5
        low, high = low - pad, high + pad
    return (low, high)


def _column_of(data: Any, name: str) -> Any:
    if isinstance(data, ColumnTable):
        column = data.column(name)  # KeyError 的消息已列出已有列名
        if column.kind not in ("float", "int"):
            raise PairsError(f"变量 {name!r} 不是数值列（kind={column.kind!r}）")
        return column.values
    if isinstance(data, Mapping):
        try:
            return data[name]
        except KeyError:
            raise PairsError(f"数据里没有变量 {name!r}") from None
    raise PairsError(
        f"data 只接受 ColumnTable 或 {{列名: 一维数组}} 的映射，收到 {type(data).__name__}"
    )


def pairs_ranges(
    data: Any,
    features: Sequence[str] | None = None,
) -> tuple[tuple[float, float], ...]:
    """每个变量的 ``(min, max)``，顺序与 ``features`` 一致。

    返回的元组同时是**第 j 列的 x 范围**和**第 j 行的 y 范围**——这正是
    「行/列共享范围」的定义。``features`` 省略时用数据自己的列序
    （``ColumnTable.names`` / 映射的迭代顺序）。

    非有限值（NaN / ±inf）忽略；整列没有有限值、非数值列、缺列都抛
    :class:`PairsError`。常量列按 5% 对称撑开（0 用 ±0.5），见 :func:`_range_of`。
    """
    if isinstance(data, ColumnTable):
        available = data.names
    elif isinstance(data, Mapping):
        available = tuple(data)
    else:
        raise PairsError(
            f"data 只接受 ColumnTable 或 {{列名: 一维数组}} 的映射，收到 {type(data).__name__}"
        )
    if features is None:
        names = _feature_names(tuple(available))
    else:
        names = _feature_names(features)
        missing = [name for name in names if name not in available]
        if missing:
            raise PairsError("数据里没有这些变量：" + ", ".join(repr(name) for name in missing))
    return tuple(_range_of(_column_of(data, name), name) for name in names)


def pairs_limits(
    ranges: Sequence[tuple[float, float]],
    row: int,
    col: int,
) -> tuple[tuple[float, float], tuple[float, float]]:
    """第 ``(row, col)`` 格的 ``(xlim, ylim)``：``(ranges[col], ranges[row])``。

    组合层把它直接交给 ``align_scales(..., axis="x", limits="explicit", x=…)``
    与 ``axis="y"``；两个方向都只读同一个 ``pairs_ranges()`` 结果，就不会出现
    「同一变量的 x 范围与 y 范围不一致」。
    """
    n = len(ranges)
    if not 0 <= row < n or not 0 <= col < n:
        raise IndexError(f"(row, col) = ({row}, {col}) 越界；矩阵是 {n}×{n}")
    xlim = tuple(float(value) for value in ranges[col])
    ylim = tuple(float(value) for value in ranges[row])
    return (xlim, ylim)


# ---------------------------------------------------------------------------
# 等分格几何
# ---------------------------------------------------------------------------


def _interval(values: Sequence[float], name: str) -> tuple[float, float]:
    try:
        low, high = (float(value) for value in values)
    except (TypeError, ValueError):
        raise PairsError(f"{name} 必须是 (low, high) 两元数值") from None
    if not (np.isfinite(low) and np.isfinite(high)):
        raise PairsError(f"{name} 必须是有限数值，收到 {(low, high)!r}")
    if not low < high:
        raise PairsError(f"{name} 需要 low < high，收到 {(low, high)!r}")
    return (low, high)


def pairs_layout(
    features: Sequence[str],
    *,
    xlim: Sequence[float] = (0.0, 1.0),
    ylim: Sequence[float] = (0.0, 1.0),
    gap: float = 0.0,
) -> LayoutResult:
    """铺 n×n 等分格，返回 :class:`~ggcore.layout.LayoutResult`。

    Parameters
    ----------
    features:
        变量名序列（顺序即矩阵的行列顺序）。第 ``row`` 行第 ``col`` 列对应
        ``(x=特征[col], y=特征[row])``。
    xlim, ylim:
        归一化画布范围（默认 ``(0, 1)``）；顺序是 ``(low, high)``。
    gap:
        格子之间的缝（与 xlim / ylim 同单位），默认 0。缝只从总宽高里扣，
        扣完仍等分，所以每格宽高严格相等。

    返回的 ``table`` 每个格子一行，列见模块 docstring；``bounds`` 是整个矩阵
    占用的矩形 ``(xmin, ymin, xmax, ymax)``；``order`` 是行优先的格子顺序
    （等价于恒等映射，保留它是为了让调用方拿到统一契约）。
    """
    names = _feature_names(features)
    x_low, x_high = _interval(xlim, "xlim")
    y_low, y_high = _interval(ylim, "ylim")
    if isinstance(gap, bool) or not isinstance(gap, (int, float)):
        raise PairsError(f"gap 必须是数值，收到 {type(gap).__name__}")
    gap = float(gap)
    if not np.isfinite(gap) or gap < 0:
        raise PairsError(f"gap 必须是非负有限数值，收到 {gap!r}")

    n = len(names)
    span_x = (x_high - x_low) - gap * (n - 1)
    span_y = (y_high - y_low) - gap * (n - 1)
    if span_x <= 0 or span_y <= 0:
        raise PairsError(f"gap={gap!r} 太大，{n}×{n} 的格子已经放不下")
    cell_w = span_x / n
    cell_h = span_y / n

    index = np.arange(n, dtype=np.int64)
    rows = np.repeat(index, n)
    cols = np.tile(index, n)
    # 行 0 在最上方；列 0 在最左方。
    xmin = x_low + cols * (cell_w + gap)
    xmax = xmin + cell_w
    ymax = y_high - rows * (cell_h + gap)
    ymin = ymax - cell_h
    diagonal = rows == cols
    labels = np.asarray(names, dtype=str)[cols]
    label = np.where(diagonal, labels, "").astype(str)

    table = assemble_table(
        {
            "row": rows,
            "col": cols,
            "xmin": xmin,
            "xmax": xmax,
            "ymin": ymin,
            "ymax": ymax,
            "x": xmin + cell_w / 2.0,
            "y": ymin + cell_h / 2.0,
            "is_diagonal": diagonal,
            "label": label,
        }
    )
    return LayoutResult(
        table=table,
        bounds=(x_low, y_low, x_high, y_high),
        order=tuple(range(n * n)),
    )
