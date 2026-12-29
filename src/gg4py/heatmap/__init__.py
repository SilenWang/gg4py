"""`gg4py.heatmap` — 复杂热图的高层 helper。

这是 `gg4py` 的**惰性子命名空间**，不进入 `gg4py.__all__`，因此不改变顶层
ggplot2 4.0.3 对等公开面。所有公共入口最终返回**标准 `ggplot` / `Patchwork`**
（色标 helper 返回标准 scale 对象），组件由 `ggcore.plot` 的普通图层与
`ggcore.composition` 的拼版能力组成：

- 不新增 layer 类型；
- 不改 IR / 渲染器 / 注册表语义；
- 不引入 grid 子系统，不做 ComplexHeatmap API 克隆。

口径、边界与阶段划分见 `docs/notes/heatmap.md`。stage 2（SIL-1432）实现了单
热图核心：`ggheatmap()` 与 `color_ramp2()`；stage 3（SIL-1430）实现了注释轨道
`heatmap_annotation()` 与 :class:`AnnotationTrack`（13 种轨道类型，可挂到
`ggheatmap(annotation=...)` 或直接 `insert_left/right/top/bottom`）；
`ggheatmap_list()`（stage 4）仍是抛出 `NotImplementedError` 的占位。
"""

from __future__ import annotations

from typing import Any

from ._annotations import AnnotationTrack
from ._annotations import make_track as _make_track
from ._errors import HeatmapError
from ._scales import color_ramp2
from ._single import build_heatmap as _build_heatmap

__all__ = [
    "AnnotationTrack",
    "HeatmapError",
    "color_ramp2",
    "ggheatmap",
    "ggheatmap_list",
    "heatmap_annotation",
]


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
    row_labels: Any = None,
    column_labels: Any = None,
    subset: Any = None,
    row_names_side: str = "right",
    column_names_side: str = "bottom",
    row_names_rot: float = 0.0,
    column_names_rot: float = 270.0,
    row_names_colour: str = "#333333",
    column_names_colour: str = "#333333",
    row_title_side: str = "left",
    column_title_side: str = "top",
    row_title_rot: float = 0.0,
    column_title_rot: float = 90.0,
    row_tree_style: str = "rectangular",
    column_tree_style: str = "rectangular",
    row_tree_width: float = 50.0,
    column_tree_height: float = 50.0,
    row_split_titles: Any = None,
    column_split_titles: Any = None,
    border: bool = False,
    border_colour: str = "#333333",
    border_linewidth: float = 0.4,
    tree_colour: str = "#333333",
    tree_linewidth: float = 0.4,
    gap_pt: float = 4.0,
    cell_size: float | None = None,
    label_size: float = 10.0,
    title_size: float = 12.0,
    row_names_width: float | None = None,
    column_names_height: float | None = None,
    **kwargs: Any,
) -> Any:
    """单张复杂热图的总入口（ggheatmap 式 helper）。

    参数
    ----
    data:
        矩阵或 DataFrame-like（numpy 二维数组 / dict of arrays / pandas /
        Arrow）。连续数据走连续色标，字符串 / 布尔等离散数据走离散色标。
    color, na_color:
        连续 / 离散色标与缺失值颜色；``color`` 可接受 :func:`color_ramp2`
        的返回值、标准 ``scale_fill_*``、颜色序列或（离散时）水平 → 颜色 dict。
    cluster_rows, cluster_columns:
        是否画行 / 列树。stage 2 **只接受调用方传入** 预计算 linkage
        （``(n−1)×3`` 数组 / R ``hclust`` 的 ``{"merge", "height"}``）或
        :class:`ggcore.layout.tree.Tree`；默认的自动聚类由 stage 7（SIL-1427）
        接入。纯 ``True`` 且没有显式顺序时会报错。
    row_order, column_order:
        显式行列顺序（索引或标签的完整排列）；与 ``cluster_*=True`` 同时给出
        时以调用方顺序为准（不画树）。与 linkage / Tree 同时给出会报错。
    row_split, column_split:
        切片规则：``k`` / ``h``（需要树，按 `stats::cutree`）或调用方分组
        （标签序列 / 顺序分组列表 / 分组名 → 成员 dict；无树时可用，**有树时
        本阶段不支持按调用方分组**）。切片用 composition 子图拼装，不用 facet；
        缝隙与 `ggcore.layout.heatmap` 的 `find_gaps` 口径一致。
    row_km, column_km:
        k-means 切片数；默认聚类在 stage 7 接入，本阶段给出即抛
        ``NotImplementedError``。
    use_raster:
        ``True`` 走 `geom_raster`、``False`` 走 `geom_tile`；``None`` 表示按
        格子数自动决定（≥ 2000 格走 raster）。切片内单行 / 单列的格子自动回落
        tile（`geom_raster` 的等距像素在单格上无法定尺寸）。
    row_names, column_names, row_title, column_title:
        行列标签与标题；另见 ``row_names_side`` / ``column_names_side`` /
        ``*_rot`` / ``row_split_titles`` 等。
    annotation:
        注释轨道（stage 3 / SIL-1430）：一个 :class:`AnnotationTrack` 或它的
        序列（:func:`heatmap_annotation` 的返回值）。每条轨道按自身的 ``side``
        挂到主热图的对应侧，并**按主热图的最终行列顺序与 limits 重新编译**
        （轨道不自己聚类）；多条同类轨道按声明序由内向外排列。
    legend:
        图例开关；本阶段只接受 ``None`` / ``True`` / ``False``（排布在 stage 5
        / SIL-1426 实现）。
    width, height, cell_size:
        热图**本体**尺寸（pt，与 `ggcore.layout.heatmap` 同单位）；图幅尺寸
        在 `ggsave()` / `to_scene()` 时给。都省略时按 20 pt 见方格子。
    row_labels, column_labels:
        覆盖矩阵自带的标签文本。
    subset:
        ``{"rows": ..., "columns": ...}``，值可为标签 / 索引 / 布尔掩码 /
        slice；先 subset 再按顺序 / 切分处理。
    row_names_side, column_names_side:
        行列标签位置：``right`` / ``left``、``bottom`` / ``top``。
    row_names_rot, column_names_rot, row_title_rot, column_title_rot:
        标签与标题旋转角度（度）。列标签默认 270、行标题默认 0、列标题默认 90。
    row_tree_style, column_tree_style:
        树投影：``rectangular`` / ``diagonal`` / ``circular``；坐标来自
        `ggcore.layout.tree` 的三种投影。
    row_tree_width, column_tree_height:
        行树宽 / 列树高（pt），默认 50（与 `layout/heatmap.py` 一致）。
    row_split_titles, column_split_titles:
        切片标题：``None`` / ``True`` 自动（分组名或 ``Cluster k``）、
        ``False`` 不画、或与切片等长的字符串序列。
    border:
        是否给每个切片（无切分时为整个本体）画边框。
    gap_pt:
        切片之间的缝隙（pt），默认 4 pt（与 `layout/heatmap.py` 一致）。
    label_size, title_size:
        标签 / 标题字号（pt）。
    **kwargs:
        不接受未知参数（拼错会抛 ``HeatmapError``）。

    返回
    ----
    标准 ``ggplot`` 或 ``Patchwork`` 对象（带标签 / 标题时是嵌套 Patchwork），
    可继续 ``+ theme()`` / ``+ geom_*()`` 或与其他图拼接。

    状态
    ----
    stage 2（SIL-1432）实现单热图核心；stage 3（SIL-1430）接入注释轨道
    `annotation=...`（13 种轨道类型）；stage 4–6 扩展拼接、图例与装饰。
    """
    prepared = _build_heatmap(
        data,
        color=color,
        na_color=na_color,
        cluster_rows=cluster_rows,
        cluster_columns=cluster_columns,
        row_order=row_order,
        column_order=column_order,
        row_split=row_split,
        column_split=column_split,
        row_km=row_km,
        column_km=column_km,
        use_raster=use_raster,
        row_names=row_names,
        column_names=column_names,
        row_title=row_title,
        column_title=column_title,
        annotation=annotation,
        legend=legend,
        width=width,
        height=height,
        row_labels=row_labels,
        column_labels=column_labels,
        subset=subset,
        row_names_side=row_names_side,
        column_names_side=column_names_side,
        row_names_rot=row_names_rot,
        column_names_rot=column_names_rot,
        row_names_colour=row_names_colour,
        column_names_colour=column_names_colour,
        row_title_side=row_title_side,
        column_title_side=column_title_side,
        row_title_rot=row_title_rot,
        column_title_rot=column_title_rot,
        row_tree_style=row_tree_style,
        column_tree_style=column_tree_style,
        row_tree_width=row_tree_width,
        column_tree_height=column_tree_height,
        row_split_titles=row_split_titles,
        column_split_titles=column_split_titles,
        border=border,
        border_colour=border_colour,
        border_linewidth=border_linewidth,
        tree_colour=tree_colour,
        tree_linewidth=tree_linewidth,
        gap_pt=gap_pt,
        cell_size=cell_size,
        label_size=label_size,
        title_size=title_size,
        row_names_width=row_names_width,
        column_names_height=column_names_height,
        **kwargs,
    )
    return prepared.plot


def heatmap_annotation(
    data: Any,
    *,
    type: str = "simple",
    name: str | None = None,
    side: str = "top",
    colors: Any = None,
    size: float | None = None,
    labels: Any = None,
    na_color: str = "#DDDDDD",
    limits: Any = None,
    legend: bool = True,
    **kwargs: Any,
) -> AnnotationTrack:
    """单条注释轨道（`HeatmapAnnotation` 等价 helper）。

    轨道是**标准 ggplot + 元数据**：返回的 :class:`AnnotationTrack` 里的
    ``.plot`` 是一张标准 ``ggplot``，可以直接
    ``insert_left/right/top/bottom(data, track.plot, width=track.size_pt)``；
    挂到主热图时用 ``ggheatmap(annotation=track)``，由热图按最终行列顺序与
    limits 重新编译（轨道不自己聚类）。轨道图例可被 ``guides="collect"`` /
    ``guide_area()`` 收集（二维排布是 stage 5 / SIL-1426）。

    参数
    ----
    data:
        轨道数据。``simple`` / ``points`` / ``lines`` / ``barplot`` /
        ``text`` / ``numeric`` / ``block`` 接一维序列（一个轴位一个值）；
        ``boxplot`` / ``histogram`` / ``density`` / ``summary`` 接
        ``(轴位, 观测)`` 的二维数据；``image`` 接图片路径 / bytes / `Image`
        的序列；``empty`` 不接数据。
    type:
        轨道类型：``simple`` / ``points`` / ``lines`` / ``barplot`` /
        ``boxplot`` / ``histogram`` / ``density`` / ``text`` / ``numeric`` /
        ``image`` / ``block`` / ``empty`` / ``summary``。
    name:
        轨道名（色标图例的标题用）。
    side:
        挂载位置：``top`` / ``bottom``（注释列）或 ``left`` / ``right``
        （注释行）。
    colors, na_color:
        ``simple`` / ``numeric`` / ``block`` 的色标；键含义与
        :func:`color_ramp2` / :func:`ggheatmap` 的 ``color`` 一致。
    size:
        轨道厚度（pt，默认按轨道类型给；见 ``docs/notes/heatmap.md`` §5.5）。
    labels:
        轴位标签（元数据；长度必须与轴位数一致）。
    limits:
        数值轨道的值域（``simple`` / ``numeric`` / 数值轨道的 ``(low, high)``）。
    legend:
        是否保留轨道图例。
    **kwargs:
        类型选项（如 ``point_size`` / ``bins`` / ``bw`` / ``group`` / ``stat``）；
        拼错会抛 :class:`HeatmapError`。

    返回
    ----
    :class:`AnnotationTrack`（``.plot`` 是标准 ``ggplot``）。

    状态
    ----
    stage 3（SIL-1430）实现全部 13 种轨道；``horizon`` / ``zoom`` / ``link`` /
    ``textbox`` 已在 ``docs/notes/heatmap.md`` §2 登记后置原因。
    """
    return _make_track(
        data,
        type=type,
        name=name,
        side=side,
        colors=colors,
        size=size,
        labels=labels,
        na_color=na_color,
        limits=limits,
        legend=legend,
        **kwargs,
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
