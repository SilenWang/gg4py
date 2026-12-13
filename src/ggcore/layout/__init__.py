"""布局层骨架：`LayoutResult`、`ColumnTable` 装配、`tessellate()`。

第二批（计划 §5）的所有布局组件（`venn` / `tree` / `treemap` / `pack` / `pairs` /
`heatmap` …）共用这三样东西；除此之外本模块**不**放通用工具——布局算法在各自的
子模块里，六路并行改同一个文件时公共面越小冲突越少。

- :class:`LayoutResult`：布局输出。``table`` 是主几何表（直接喂现有 geom）；
  ``regions`` 是区域表（标签 / 计数 / 面积，供断言）；``layers`` 是附加图层
  （UpSet 的矩阵与柱、标签锚点……）；``meta`` 是布局参数与残差。
- :func:`column_table`：numpy 缓冲 → :class:`ggcore.data.ColumnTable`。
- :func:`tessellate`：参数曲线 / 三次贝塞尔 → 顶点数组（弧线、ribbon 用）。

布局只输出坐标，不碰 IR / 设备 / 渲染器：示例用现有 ``geom_polygon`` /
``geom_segment`` / ``geom_tile`` / ``geom_text`` 绘制（见 ``docs/notes/layout.md``）。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from ggcore.data import Column, ColumnTable

__all__ = ["LayoutResult", "column_table", "tessellate"]


@dataclass(frozen=True, slots=True)
class LayoutResult:
    """一个布局组件的输出（与具体组件无关）。

    Parameters
    ----------
    kind:
        布局种类（``"venn"`` / ``"upset"`` / …），示例与测试按它分派画法。
    table:
        主几何表；列名由组件决定（``x`` / ``y`` / ``group`` …），能直接作为
        ``geom_*()`` 的 ``data``。
    regions:
        区域表：``label`` / ``count`` / 其它（面积、掩码）。区域标签与计数以它
        为准——验收要求「区域标签集合与计数完全一致」。
    layers:
        附加图层，键是图层名（``"labels"`` / ``"matrix"`` …）；值同样是
        :class:`~ggcore.data.ColumnTable`。
    meta:
        布局参数与数值残差；只放标量 / 小数组，不放逐元素数据。
    """

    kind: str
    table: ColumnTable
    regions: ColumnTable | None = None
    layers: Mapping[str, ColumnTable] = field(default_factory=dict)
    meta: Mapping[str, Any] = field(default_factory=dict)

    def layer(self, name: str) -> ColumnTable:
        """按名字取附加图层；没有就 KeyError（消息里列出已有图层）。"""
        try:
            return self.layers[name]
        except KeyError:
            known = ", ".join(sorted(self.layers)) if self.layers else "（无）"
            raise KeyError(f"布局 {self.kind!r} 没有图层 {name!r}；已有：{known}") from None


def column_table(columns: Mapping[str, Any]) -> ColumnTable:
    """按 numpy 缓冲装配一张 :class:`ColumnTable`（布局输出只用到四类列）。

    ``float`` / ``int`` / ``bool`` / ``str`` 由数组 dtype 推断；其余（复数、
    日期、多维）一律报错——布局表是几何坐标与标签，不该出现别的类型。

    >>> column_table({"x": np.array([0.0, 1.0]), "label": ["a", "b"]}).names
    ('x', 'label')
    """
    pairs: list[tuple[str, Column]] = []
    for name, values in columns.items():
        if not isinstance(name, str):
            raise TypeError(f"列名必须是 str，收到 {type(name).__name__}")
        array = np.asarray(values)
        if array.ndim != 1:
            raise ValueError(f"列 {name!r} 必须是一维数组，实际是 {array.shape} 维")
        kind = _column_kind(name, array)
        pairs.append((name, Column(kind, array)))
    return ColumnTable(pairs, nrows=pairs[0][1].size if pairs else 0)


def _column_kind(name: str, array: np.ndarray[Any, Any]) -> str:
    """数组 dtype → ``Column`` 的 kind（只认四类，别的显式报错）。"""
    kind = array.dtype.kind
    if kind == "f":
        return "float"
    if kind in ("i", "u"):
        return "int"
    if kind == "b":
        return "bool"
    if kind in ("U", "S"):
        return "str"
    if kind == "O":
        items = array.tolist()
        if all(isinstance(item, str) for item in items):
            return "str"
    raise TypeError(f"列 {name!r} 的 dtype {array.dtype} 不是布局表支持的 float / int / bool / str")


def tessellate(
    curve: Callable[[np.ndarray], Any] | np.ndarray[Any, Any],
    *,
    t0: float = 0.0,
    t1: float = 1.0,
    steps: int = 64,
) -> np.ndarray:
    """把参数曲线或三次贝塞尔离散成 ``(steps + 1, 2)`` 的 float64 顶点数组。

    ``curve`` 有两种写法：

    - 可调用对象：``f(t) -> (m, 2)``，``t`` 是长度 m 的参数数组；
    - 三次贝塞尔的控制点 ``(4, 2)``（等价于 ``f(t) = B(t)``）。

    采样点在 ``[t0, t1]`` 上等距，含两端。闭合曲线传 ``t0=0, t1=2π``；最后一点
    与首点重合时由 ``geom_polygon`` 自己闭合，不需要去掉。

    >>> tessellate(np.array([[0.0, 0.0], [0.0, 2.0], [2.0, 2.0], [2.0, 0.0]]), steps=4)[-1]
    array([2., 0.])
    """
    if isinstance(steps, bool) or not isinstance(steps, int) or steps < 1:
        raise ValueError(f"steps 必须是正整数，收到 {steps!r}")
    if not np.isfinite([t0, t1]).all():
        raise ValueError(f"t0 / t1 必须是有限数，收到 {t0!r} / {t1!r}")
    t = np.linspace(float(t0), float(t1), steps + 1, dtype=np.float64)
    if callable(curve):
        points = np.asarray(curve(t), dtype=np.float64)
    else:
        control = np.asarray(curve, dtype=np.float64)
        if control.shape != (4, 2):
            raise ValueError(f"贝塞尔控制点必须是 (4, 2)，收到 {control.shape}")
        u = t[:, None]
        points = (
            (1.0 - u) ** 3 * control[0]
            + 3.0 * (1.0 - u) ** 2 * u * control[1]
            + 3.0 * (1.0 - u) * u**2 * control[2]
            + u**3 * control[3]
        )
    if points.shape != (t.size, 2):
        raise ValueError(f"曲线应返回 ({t.size}, 2) 的顶点，收到 {points.shape}")
    return points
