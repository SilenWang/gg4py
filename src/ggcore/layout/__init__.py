"""布局算法公共出口（SIL-1209 第二批 A 族）。

本包只放**与具体图形无关**的布局基础设施；每种布局各占一个模块
（``treemap.py`` / ``venn.py`` / ``tree.py`` / …）。坐标契约、确定性与排序
规则见 ``docs/notes/layout.md``。

骨架由 SIL-1215 先落、同批 TREE / TREEMAP / PACK / PAIRS / HEATMAP 共用，
**只放三样东西**（不要再往这里堆通用工具，六路并行改同一个文件就是冲突源）：

- :class:`LayoutResult`：一次布局的返回值。基础字段是坐标表 + 占用矩形 + 行序；
  SIL-1215 追加了 ``kind`` / ``regions`` / ``layers`` / ``meta`` 四个可选字段
  （区域表、附加图层、布局参数），TREE / TREEMAP 不用它们时保持默认值即可；
- :func:`assemble_table`：numpy 列 → :class:`ggcore.data.ColumnTable`
  （:func:`column_table` 是同一函数的兼容别名）；
- :func:`tessellate`：三次 Bézier 链 → 折线点（弦高误差驱动采样数）。

具体组件（PACK 等）的公开名也从这里导出——但只在文件末尾加 import，不把工具
搬进来（SIL-1218 与 SIL-1215/1216 并行改过这个文件，冲突按「骨架留 main、
导出各自追加」处理）。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from ggcore.data import Column, ColumnTable
from ggcore.layout.pack import (
    DEFAULT_RELAX_ROUNDS,
    PackNode,
    PackResult,
    pack_circles,
    pack_hierarchy,
    relax_overlaps,
)

__all__ = [
    "DEFAULT_RELAX_ROUNDS",
    "LayoutResult",
    "PackNode",
    "PackResult",
    "assemble_table",
    "column_table",
    "pack_circles",
    "pack_hierarchy",
    "relax_overlaps",
    "tessellate",
]


@dataclass(frozen=True, slots=True)
class LayoutResult:
    """一次布局的返回值。

    Attributes
    ----------
    table:
        布局产出的 :class:`~ggcore.data.ColumnTable`；每一行一个图元（tile /
        多边形 / 文本锚点……），列名与现有 ``geom_*`` 对齐（``x`` / ``y`` /
        ``xmin`` / ``xmax`` / ``ymin`` / ``ymax`` …）。
    bounds:
        本次布局占用的矩形 ``(xmin, ymin, xmax, ymax)``，单位与 ``table`` 相同。
    order:
        输出行在输入里的下标，按布局的**放置顺序**排列。输入行序与放置顺序
        不同时（例如 squarify 降序排布），调用方靠它把标签 / 颜色映射回原行。
    kind:
        布局种类（``"venn"`` / ``"upset"`` / ``"tree"`` …）；不需要的组件留空。
    regions:
        区域表：``label`` / ``count`` / ``area`` 等，供验收断言与标签锚点。
    layers:
        附加图层，键是图层名（``"labels"`` / ``"matrix"`` …）；值同样是
        :class:`~ggcore.data.ColumnTable`。
    meta:
        布局参数与数值残差；只放标量 / 小数组，不放逐元素数据。
    """

    table: ColumnTable
    bounds: tuple[float, float, float, float] = ()
    order: tuple[int, ...] = ()
    kind: str = ""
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


def _column_from_array(array: np.ndarray[Any, Any], name: str) -> Column:
    """按 numpy dtype 建列；只覆盖布局会用到的标量类型。"""
    kind = array.dtype.kind
    if kind == "f":
        mask = np.isnan(array)
        if mask.any():
            array = array.copy()
            array[mask] = 0.0
        return Column("float", array, na_mask=mask)
    if kind in ("i", "u"):
        return Column("int", array.astype(np.float64))
    if kind == "b":
        return Column("bool", array)
    if kind == "M":
        ns = array.astype("datetime64[ns]")
        mask = np.isnat(ns)
        seconds = np.where(mask, 0, ns.view("i8")).astype(np.float64) / 1e9
        return Column("datetime", seconds, na_mask=mask)
    if kind == "m":
        ns = array.astype("timedelta64[ns]")
        mask = np.isnat(ns)
        seconds = np.where(mask, 0, ns.view("i8")).astype(np.float64) / 1e9
        return Column("timedelta", seconds, na_mask=mask)
    if kind in ("U", "S"):
        values = array.astype(str)
        return Column("str", values, levels=tuple(str(level) for level in np.unique(values)))
    raise TypeError(
        f"列 {name!r} 的 dtype {array.dtype} 暂不支持；布局表只收数值 / bool / 字符串 / 日期时间列"
    )


def assemble_table(columns: Mapping[str, Any], *, nrows: int | None = None) -> ColumnTable:
    """把 ``{列名: 一维数组或 Column}`` 装配成 :class:`~ggcore.data.ColumnTable`。

    ``Column`` 原样收下；numpy 数组 / 序列按 dtype 推断列类型。所有列必须一样长
    （或由 ``nrows`` 指定），否则 ``ColumnTable`` 自己会报错。
    """
    pairs: list[tuple[str, Column]] = []
    for name, values in columns.items():
        column = (
            values if isinstance(values, Column) else _column_from_array(np.asarray(values), name)
        )
        pairs.append((name, column))
    return ColumnTable(pairs, nrows=nrows)


def column_table(columns: Mapping[str, Any], *, nrows: int | None = None) -> ColumnTable:
    """:func:`assemble_table` 的兼容别名（SIL-1215 的命名，保留给并行组件与示例）。"""
    return assemble_table(columns, nrows=nrows)


def _cubic_point(control: np.ndarray[Any, Any], t: np.ndarray[Any, Any]) -> np.ndarray[Any, Any]:
    """一条三次 Bézier 在参数 ``t``（一维）处的点，返回 ``(len(t), 2)``。"""
    u = 1.0 - t
    return (
        (u**3)[:, None] * control[0]
        + (3.0 * u**2 * t)[:, None] * control[1]
        + (3.0 * u * t**2)[:, None] * control[2]
        + (t**3)[:, None] * control[3]
    )


def tessellate(
    control: Any,
    *,
    closed: bool = False,
    max_chord_error: float = 0.15,
    min_segments: int = 16,
    max_segments: int = 128,
) -> np.ndarray[Any, Any]:
    """把三次 Bézier 链离散成折线，返回 ``(n, 2)`` float64 点。

    Parameters
    ----------
    control:
        ``(k, 4, 2)``：k 段三次 Bézier（段尾即下段首）；或 ``(m, 2)``：
        已经是折线，原样返回副本。
    closed:
        末点是否连回首点（闭合多边形 / 环）。
    max_chord_error:
        允许的最大弦高误差（与坐标同单位）；每段采样数按这个误差自适应加倍，
        上限 ``max_segments``。

    采样数由弧长与曲率决定，同一输入跨进程结果一致（无随机数、无哈希序）。
    """
    points = np.asarray(control, dtype=np.float64)
    if points.ndim == 2 and points.shape[1] == 2:
        out = points.copy()
        if closed and out.size:
            out = np.vstack([out, out[0]])
        return out
    if points.ndim != 3 or points.shape[1:] != (4, 2):
        raise ValueError(f"tessellate 需要 (k, 4, 2) 或 (m, 2) 的控制点，收到 {points.shape}")
    if max_chord_error <= 0:
        raise ValueError("max_chord_error 必须为正")
    if min_segments < 1 or max_segments < min_segments:
        raise ValueError("需要 1 <= min_segments <= max_segments")

    chunks: list[np.ndarray[Any, Any]] = []
    for index, segment in enumerate(points):
        segments = min_segments
        # 折线近似：把参数区间对半，比较粗网格的中点与真实曲线点。
        while True:
            t = np.linspace(0.0, 1.0, segments + 1)
            coarse = _cubic_point(segment, t)
            fine = _cubic_point(segment, np.linspace(0.0, 1.0, 2 * segments + 1))
            midpoints = (coarse[:-1] + coarse[1:]) / 2.0
            error = float(np.max(np.linalg.norm(fine[1::2] - midpoints, axis=1)))
            if error <= max_chord_error or segments >= max_segments:
                break
            segments *= 2
        chunk = _cubic_point(segment, np.linspace(0.0, 1.0, segments + 1))
        chunks.append(chunk if index == 0 else chunk[1:])
    out = np.vstack(chunks)
    if closed:
        out = np.vstack([out, out[0]])
    return out


# B3-LABEL-AVOID（SIL-1228）：追加导出，不改上面的骨架。放在文件末尾是 B2 定下的
# 规矩——并行任务的冲突面只有下面几行 import，按字母序追加即可。
from ggcore.layout.label import DEFAULT_SIZE_PT as LABEL_DEFAULT_SIZE_PT  # noqa: E402
from ggcore.layout.label import LabelError as LabelError  # noqa: E402
from ggcore.layout.label import label_sizes as label_sizes  # noqa: E402
from ggcore.layout.label import repel_labels as repel_labels  # noqa: E402
from ggcore.layout.textpath import TextPathError as TextPathError  # noqa: E402
from ggcore.layout.textpath import textpath_layout as textpath_layout  # noqa: E402

__all__ += [
    "LABEL_DEFAULT_SIZE_PT",
    "LabelError",
    "TextPathError",
    "label_sizes",
    "repel_labels",
    "textpath_layout",
]

# B3-VORONOI（SIL-1226）：只追加导出，不改上面的骨架；放在文件末尾是 B2 定下的
# 规矩——并行任务的冲突面只有下面几行 import，按字母序追加即可。
from ggcore.layout.voronoi import DEFAULT_LLOYD_ROUNDS as VORONOI_DEFAULT_LLOYD_ROUNDS  # noqa: E402
from ggcore.layout.voronoi import VoronoiCells as VoronoiCells  # noqa: E402
from ggcore.layout.voronoi import VoronoiError as VoronoiError  # noqa: E402
from ggcore.layout.voronoi import delaunay as delaunay  # noqa: E402
from ggcore.layout.voronoi import lloyd_relax as lloyd_relax  # noqa: E402
from ggcore.layout.voronoi import voronoi_cells as voronoi_cells  # noqa: E402
from ggcore.layout.voronoi import voronoi_treemap as voronoi_treemap  # noqa: E402

__all__ += [
    "VORONOI_DEFAULT_LLOYD_ROUNDS",
    "VoronoiCells",
    "VoronoiError",
    "delaunay",
    "lloyd_relax",
    "voronoi_cells",
    "voronoi_treemap",
]

# SIL-1224 · B3-SANKEY：桑基 / 冲积布局。骨架保持原样，这里只追加导出
# （与 PACK / TREEMAP 同一种加法；`sankey.py` 反向 import 本模块的骨架，
# 所以放在文件末尾、不挪到顶部）。
from ggcore.layout.sankey import Ordering as Ordering  # noqa: E402
from ggcore.layout.sankey import SankeyError as SankeyError  # noqa: E402
from ggcore.layout.sankey import SankeyGraph as SankeyGraph  # noqa: E402
from ggcore.layout.sankey import alluvial_layout as alluvial_layout  # noqa: E402
from ggcore.layout.sankey import barycenter_order as barycenter_order  # noqa: E402
from ggcore.layout.sankey import link_crossings as link_crossings  # noqa: E402
from ggcore.layout.sankey import sankey_layout as sankey_layout  # noqa: E402

__all__ += [
    "Ordering",
    "SankeyError",
    "SankeyGraph",
    "alluvial_layout",
    "barycenter_order",
    "link_crossings",
    "sankey_layout",
]

# SIL-1222（B3-CHORD）：弦图 / 环状布局的公开名只在这里追加导出。
# 放在文件末尾是刻意的：``chord.py`` 反向 import ``LayoutResult`` / ``tessellate``，
# 骨架必须先定义完再导入组件，否则循环导入。与 SANKEY / EDGE / NETWORK 并行改
# 本文件时按「骨架留 main、导出各自追加」处理。
from ggcore.layout.chord import (  # noqa: E402
    ARC_STEP_DEGREES,
    ChordFlow,
    CircularError,
    chord_layout,
    circular_axis,
    circular_layout,
    circular_points,
    circular_rect,
    link_ribbons,
    ribbon_deviation,
)

__all__ += [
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
