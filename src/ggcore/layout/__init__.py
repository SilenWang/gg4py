"""`ggcore.layout` — 布局层公共骨架（只做几何，不碰 IR / 设备）。

布局算法统一走同一套输出契约：一张**节点表**（每个节点一行：坐标、高度、是否
叶、叶序位置）加一张**段表**（每行一个可画的直线段，交给现有 `geom_segment` /
`geom_path` 绘制）。坐标一律是数据坐标（`x` / `y`），投影特有的字段（角度等）
另加列，列的语义写在各个布局模块的 docstring 里。

    from ggcore.layout import LayoutResult, layout_table

    result = LayoutResult(
        kind="example",
        nodes=layout_table({"x": xs, "y": ys}),
        segments=layout_table({"x": x0, "y": y0, "xend": x1, "yend": y1}),
    )

设计约束（与计划 §5 一致）：

- 只依赖标准库 + numpy；不 import pandas / 绘图库（`gate:imports` 白名单）；
- 同一输入重复构建必须逐位相同（不依赖 dict 顺序 / 哈希种子），
  :meth:`LayoutResult.digest` 给出可跨进程比较的 sha256；
- 下游（HEATMAP / EDGE）只读表，不读布局算法内部状态。

本文件与 `tessellate.py` 是先行任务共用的骨架：新增布局模块只往
`ggcore.layout.<module>` 里加自己的函数，不要另立一套 `LayoutResult` /
`ColumnTable`。
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from ggcore.data import Column, ColumnTable

__all__ = ["Column", "ColumnTable", "LayoutResult", "layout_table"]


def _column_of(values: Any) -> Column:
    """按 numpy dtype 推断列类型：float64 / int / bool / str 四种。"""
    array = np.asarray(values)
    if array.ndim != 1:
        raise ValueError(f"布局列必须是一维数组，实际是 {array.shape}")
    kind = array.dtype.kind
    if kind == "f":
        return Column("float", array.astype(np.float64, copy=False))
    if kind in ("i", "u"):
        return Column("int", array.astype(np.float64, copy=False))
    if kind == "b":
        return Column("bool", array)
    if kind in ("U", "S", "O"):
        return Column("str", array.astype(str, copy=False))
    raise TypeError(f"布局列不支持 dtype={array.dtype!r}（只收 float / int / bool / str）")


def layout_table(
    columns: Mapping[str, Any] | Iterable[tuple[str, Any]],
    *,
    nrows: int | None = None,
) -> ColumnTable:
    """由「列名 → numpy 数组」装配一张 :class:`ColumnTable`。

    布局模块只产出 numpy 数组，统一在这里推断 `Column.kind`，避免每个布局模块
    各写一套装配代码。
    """
    pairs = list(columns.items()) if isinstance(columns, Mapping) else list(columns)
    built = [(_check_name(name), _column_of(values)) for name, values in pairs]
    return ColumnTable(built, nrows=nrows)


def _check_name(name: Any) -> str:
    if not isinstance(name, str):
        raise TypeError(f"列名必须是 str，收到 {type(name).__name__}")
    return name


@dataclass(frozen=True)
class LayoutResult:
    """一张布局结果：节点表 + 段表 + 元信息。

    Parameters
    ----------
    kind:
        布局名（`"tree.rectangular"` 这类点分名），供下游分派与日志使用。
    nodes:
        每个节点一行。约定列：`node`（节点 id）、`parent`（父 id，根为 -1）、
        `leaf`（叶的原始编号，内部节点为 -1）、`height`、`is_leaf`、`x`、`y`。
        投影特有的列（如 `angle`）由各布局追加并在 docstring 里写明。
    segments:
        每行一个直线段，约定列 `x` / `y` / `xend` / `yend`，可直接喂
        `geom_segment`；`node` / `child` / `kind` 说明段属于哪条边。
    bounds:
        `(xmin, xmax, ymin, ymax)`，四元组，供下游设 scale limits。
    meta:
        可 JSON 序列化的附加信息（叶序、投影参数、圆半径等）。
    """

    kind: str
    nodes: ColumnTable
    segments: ColumnTable
    bounds: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    meta: Mapping[str, Any] = field(default_factory=dict)

    def digest(self) -> str:
        """节点表 + 段表 + meta 的 sha256（跨进程 / 跨哈希种子可比）。"""
        digest = hashlib.sha256()
        for table in (self.nodes, self.segments):
            for name in table.names:
                column = table.column(name)
                digest.update(name.encode("utf-8"))
                digest.update(column.kind.encode("ascii"))
                digest.update(np.ascontiguousarray(column.values).tobytes())
                digest.update(np.ascontiguousarray(column.na_mask).tobytes())
        digest.update(repr(_canonical(self.meta)).encode("utf-8"))
        digest.update(repr(_canonical(self.bounds)).encode("ascii"))
        return digest.hexdigest()

    def __repr__(self) -> str:
        return (
            f"LayoutResult(kind={self.kind!r}, nodes={self.nodes.nrows}, "
            f"segments={self.segments.nrows})"
        )


def _canonical(value: Any) -> Any:
    """把 meta 递归成可比较 / 可哈希的元组（不写 JSON，见 `gate:ir-json`）。

    浮点统一走 `repr`（最短往返表示），所以同一输入在不同进程里编码一致；
    dict 按 key 排序，list / tuple 保序。
    """
    if isinstance(value, Mapping):
        return tuple(sorted((str(key), _canonical(item)) for key, item in value.items()))
    if isinstance(value, (list, tuple)):
        return tuple(_canonical(item) for item in value)
    if isinstance(value, float):
        if math.isnan(value):
            return "nan"
        return repr(value)
    return value
