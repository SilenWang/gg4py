"""`gg4py.heatmap` 的显式异常类型（stage 2 起）。"""

from __future__ import annotations


class HeatmapError(ValueError):
    """复杂热图 helper 的输入或参数冲突（例如切分与顺序、树与矩阵不匹配）。"""
