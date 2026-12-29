"""`gg4py.heatmap` — 复杂热图的高层 helper（骨架，SIL-1428）。

这是 `gg4py` 的**惰性子命名空间**，不进入 `gg4py.__all__`，因此不改变顶层
ggplot2 4.0.3 对等公开面。所有公共入口最终返回**标准 `ggplot` / `Patchwork`**
（色标 helper 返回标准 scale 对象），组件由 `ggcore.plot` 的普通图层与
`ggcore.composition` 的拼版能力组成：

- 不新增 layer 类型；
- 不改 IR / 渲染器 / 注册表语义；
- 不引入 grid 子系统，不做 ComplexHeatmap API 克隆。

口径、边界与阶段划分见 `docs/notes/heatmap.md`。本模块当前只有 stage 1 骨架：
公共入口与签名已经固定，调用一律抛出指向对应 stage 的 `NotImplementedError`。
"""

from __future__ import annotations

from typing import Any

__all__ = [
    "HeatmapError",
    "color_ramp2",
    "ggheatmap",
    "ggheatmap_list",
    "heatmap_annotation",
]


class HeatmapError(ValueError):
    """复杂热图 helper 的输入或参数冲突（例如切分与顺序、树与矩阵不匹配）。"""


def color_ramp2(
    colors: Any,
    values: Any = None,
    *,
    space: str = "Lab",
    na_color: str = "#DDDDDD",
) -> Any:
    """`colorRamp2` 等价 helper：由颜色停靠点构造可复用的连续色标。

    参数
    ----
    colors:
        颜色序列（长度 >= 2）。
    values:
        与 ``colors`` 等长的数值锚点；省略时按 ``0..1`` 等距。
    space:
        插值色彩空间（默认 ``"Lab"``，对齐 R ``colorRamp2``）。
    na_color:
        缺失值的显示颜色。

    返回
    ----
    可传入 :func:`ggheatmap` ``color=`` 与注释轨道色标的标准 scale / 色标对象，
    不是自定义绘图对象。

    状态
    ----
    stage 2（SIL-1432）实现；当前为占位。
    """
    raise NotImplementedError(
        "gg4py.heatmap.color_ramp2 在 stage 2（SIL-1432）实现；路线见 docs/notes/heatmap.md"
    )


def ggheatmap(
    data: Any,
    *,
    color: Any = None,
    na_color: str = "#DDDDDD",
    cluster_rows: Any = True,
    cluster_columns: Any = True,
    row_order: Any = None,
    column_order: Any = None,
    row_split: Any = None,
    column_split: Any = None,
    row_km: int | None = None,
    column_km: int | None = None,
    use_raster: bool | None = None,
    row_names: bool = True,
    column_names: bool = True,
    row_title: str | None = None,
    column_title: str | None = None,
    annotation: Any = None,
    legend: Any = None,
    width: Any = None,
    height: Any = None,
    **kwargs: Any,
) -> Any:
    """单张复杂热图的总入口（ggheatmap 式 helper）。

    参数
    ----
    data:
        矩阵或 DataFrame-like（pandas / Arrow / dict of arrays）。
    color, na_color:
        连续 / 离散色标与缺失值颜色；``color`` 可接受 :func:`color_ramp2`
        的返回值或标准 scale。
    cluster_rows, cluster_columns:
        是否画行 / 列树；调用方可传入预计算 linkage 或显式顺序。
    row_order, column_order:
        显式行列顺序；与聚类同时给出时以调用方顺序为准。
    row_split, column_split:
        切片规则（分组或 ``k`` / ``h``）；用 composition 子图拼装，不用 facet。
    row_km, column_km:
        k-means 切片数；默认聚类算法在 stage 7 接入。
    use_raster:
        tile 与 raster 两条绘制路径的选择；``None`` 表示按尺寸策略决定。
    row_names, column_names, row_title, column_title:
        行列标签与标题。
    annotation:
        注释轨道（:func:`heatmap_annotation` 的返回值或轨道列表）。
    legend, width, height:
        图例排布与热图尺寸。
    **kwargs:
        其他组件选项；保持 keyword-only，稳定参数清单随 stage 2–5 补充。

    返回
    ----
    标准 ``ggplot`` 或 ``Patchwork`` 对象，可继续 ``+ theme()`` / ``+ geom_*()``
    或与其他图拼接。

    状态
    ----
    stage 2（SIL-1432）实现单热图核心；stage 3–6 扩展注释、拼接、图例与装饰。
    当前为占位。
    """
    raise NotImplementedError(
        "gg4py.heatmap.ggheatmap 在 stage 2（SIL-1432）实现；路线见 docs/notes/heatmap.md"
    )


def heatmap_annotation(
    data: Any,
    *,
    type: str = "simple",
    name: str | None = None,
    side: str = "top",
    **kwargs: Any,
) -> Any:
    """单条注释轨道（`HeatmapAnnotation` 等价 helper）。

    参数
    ----
    data:
        轨道数据；与主热图共享行列顺序与 limits。
    type:
        轨道类型：``simple`` / ``points`` / ``lines`` / ``barplot`` /
        ``boxplot`` / ``histogram`` / ``density`` / ``text`` / ``numeric`` /
        ``image`` / ``block`` / ``empty`` / ``summary``。
    name:
        轨道名（图例与标题用）。
    side:
        挂接位置：``top`` / ``bottom`` / ``left`` / ``right``。
    **kwargs:
        轨道选项与主题覆盖。

    返回
    ----
    标准 ``ggplot`` 或 ``Patchwork`` 对象；通过 ``ggheatmap(annotation=...)``
    或 ``insert_left/right/top/bottom`` 与主热图拼装。

    状态
    ----
    stage 3（SIL-1430）实现；当前为占位。
    """
    raise NotImplementedError(
        "gg4py.heatmap.heatmap_annotation 在 stage 3（SIL-1430）实现；路线见 docs/notes/heatmap.md"
    )


def ggheatmap_list(
    *heatmaps: Any,
    direction: str = "horizontal",
    align_rows: bool = True,
    widths: Any = None,
    heights: Any = None,
    **kwargs: Any,
) -> Any:
    """多热图拼接与行对齐（`HeatmapList` 等价 helper）。

    参数
    ----
    *heatmaps:
        若干 :func:`ggheatmap` 返回值（``ggplot`` / ``Patchwork``）。
    direction:
        ``horizontal``（并排）或 ``vertical``（上下）。
    align_rows:
        是否对齐各热图的行顺序与面板尺寸。
    widths, heights:
        组件尺寸权重；省略时按行列数 / 标签宽度估算。
    **kwargs:
        图例收集与拼版选项（如 ``guides="collect"``）。

    返回
    ----
    标准 ``Patchwork`` 对象，可继续 ``+`` / ``|`` / ``/`` 或交给 ``ggsave()``。

    状态
    ----
    stage 4（SIL-1425）实现；当前为占位。
    """
    raise NotImplementedError(
        "gg4py.heatmap.ggheatmap_list 在 stage 4（SIL-1425）实现；路线见 docs/notes/heatmap.md"
    )
