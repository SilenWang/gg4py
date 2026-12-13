"""`ggcore.layout` — 布局算法包（计划 §5 的 A 族）。

布局只做一件事：把「节点 + 值」变成一组图元坐标（目前是圆与矩形），不碰 IR、
不碰设备、不依赖 pandas。输出统一走 :class:`ggcore.data.ColumnTable`，交给现有
geom 绘制；坐标契约（npci、数据空间、顺序与确定性）见 `docs/notes/layout.md`。

本包是 SIL-1209 第二批新增的骨架：`pack.py` 先落地（SIL-1218），其余模块
（venn / tree / treemap / pairs / heatmap）复用它建立的 `ColumnTable` 装配口径。
"""

from __future__ import annotations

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
    "PackNode",
    "PackResult",
    "pack_circles",
    "pack_hierarchy",
    "relax_overlaps",
]
