"""单热图核心：矩阵 → 标准 `ggplot` / `Patchwork`（stage 2 · SIL-1432）。

坐标一律来自 :func:`ggcore.layout.heatmap.heatmap_layout`（叶序、缝隙、树、
标签锚点同一套；树用 :mod:`ggcore.layout.tree` 的三种投影），切片用
`ggcore.composition` 的子图网格拼装，**不用 facet**：

```
[列切片标题][列树] [列标签]        ← 每列一个子图 / spacer
[行切片标题][行树] [热图本体网格][行标签]
```

每个子图的坐标范围与它的 grid 行列权重都取同一段的 pt 范围（含切片后的
gap），所以同一列 / 同一行的 panel 在拼版后仍严格对齐；`theme_void()` + 零
panel margin 让 panel 精确占满格子。总体 `row_title` / `column_title` 作为
外侧一层条带拼进来（嵌套 Patchwork），不改变内部网格的比例。
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Any, Literal

import numpy as np

from ggcore.cluster import ClusterError
from ggcore.cluster import dist as _cluster_dist
from ggcore.cluster import hclust as _cluster_hclust
from ggcore.cluster import kmeans as _cluster_kmeans
from ggcore.components import Scale
from ggcore.layout import assemble_table
from ggcore.layout.heatmap import (
    DEFAULT_GAP_PT,
    DEFAULT_TREE_COL_HEIGHT_PT,
    DEFAULT_TREE_ROW_WIDTH_PT,
    TREE_HEIGHT_HEADROOM,
    HeatmapLayout,
    heatmap_layout,
)
from ggcore.layout.tree import Tree, tree_from_hclust, tree_from_linkage, tree_layout
from ggcore.plot import (
    aes,
    coord_cartesian,
    geom_raster,
    geom_segment,
    geom_text,
    geom_tile,
    ggplot,
    theme_void,
)
from ggcore.theme import margin, theme
from ggio.frame import to_column_table

from ._annotations import (
    AnnotationTrack,
    normalize_annotation,
    reorder_track,
    track_value_limits,
)
from ._annotations import (
    build_panel as _build_track_panel,
)
from ._decorations import DecorationSpec, apply_body_decorations, apply_track_decorations
from ._decorations import normalize_decorations as _normalize_decorations
from ._errors import HeatmapError
from ._legend import LegendPlan, apply_panel_legend, apply_scale_legend, plan_legend, resolve_legend
from ._matrix import (
    MatrixInput,
    apply_subset,
    coerce_input,
    resolve_order,
    select_indices,
)
from ._scales import continuous_limits, make_continuous_scale, make_discrete_scale

__all__ = ["GridSlot", "PreparedHeatmap", "build_heatmap", "rebuild_heatmap"]

#: 没给 width / height / cell_size 时的默认格子边长（pt）。
DEFAULT_CELL_PT = 20.0
#: `use_raster=None` 时的自动阈值：格子数 ≥ 该值走 `geom_raster`。
RASTER_THRESHOLD_CELLS = 2000
#: 文本 / 标签的默认留白（pt）。
DEFAULT_LABEL_PAD_PT = 3.0
#: 默认文字颜色（pheatmap 的 `#333333`）。
DEFAULT_INK = "#333333"
#: 估算文字宽度时的平均字符宽（相对字号），只用于版面条带的 pt 宽度。
_CHAR_WIDTH = 0.56

_TREE_STYLES = ("rectangular", "diagonal", "circular")


@dataclass(frozen=True, slots=True)
class Slice:
    """一个切片在显示序里的半开区间 ``[start, stop)``。"""

    start: int
    stop: int
    name: str | None = None

    @property
    def count(self) -> int:
        return self.stop - self.start


@dataclass(frozen=True, slots=True)
class CellSpec:
    """拼版网格中的一格（测试与审计用；不进公共 API）。"""

    kind: str
    plot: Any
    row_slice: int | None
    column_slice: int | None
    xlim: tuple[float, float]
    ylim: tuple[float, float]
    width: float
    height: float
    geom: str | None = None
    table: Any = None
    angle: float | None = None
    #: 注释轨道格的类型 / 名字 / 挂载位置（stage 3；非轨道格是 None）。
    track: str | None = None
    track_name: str | None = None
    track_side: str | None = None


@dataclass(frozen=True, slots=True)
class GridSlot:
    """热图拼版网格里的一列 / 一行（stage 4 的拼接配方）。

    ``key`` 是跨热图合并时的稳定标识（``("body", 切片号)`` /
    ``("annotation_top", 声明序)`` / ``("row_names_left", 0)`` 等）；``weight``
    是列宽 / 行高（pt）。
    """

    key: tuple[str, int]
    kind: str
    weight: float
    slice_index: int | None = None


@dataclass(frozen=True, slots=True)
class PreparedHeatmap:
    """`ggheatmap()` 一次调用的全部产物（图 + 坐标 + 切片元数据）。"""

    plot: Any
    layout: HeatmapLayout
    source: MatrixInput
    row_order: tuple[int, ...]
    column_order: tuple[int, ...]
    row_slices: tuple[Slice, ...]
    column_slices: tuple[Slice, ...]
    row_tree: Tree | None
    column_tree: Tree | None
    scale: Scale
    use_raster: bool
    cells: tuple[CellSpec, ...]
    grid_shape: tuple[int, int]
    grid_width: float
    grid_height: float
    plot_width: float
    plot_height: float
    na_color: str
    #: 挂载到这张热图的注释轨道（`ggheatmap(annotation=...)` 的输入，按声明序）。
    tracks: tuple[AnnotationTrack, ...] = ()
    #: 拼版网格本身（不含 `row_title` / `column_title` 外侧条带）；stage 4 的
    #: `ggheatmap_list()` 用它对合并共享行 / 列框架。
    grid_plot: Any = None
    grid_columns: tuple[GridSlot, ...] = ()
    grid_rows: tuple[GridSlot, ...] = ()
    grid_cells: tuple[tuple[Any, ...], ...] = ()
    #: 是否在网格外加了总体 `row_title` / `column_title` 条带。
    has_title_strips: bool = False
    #: 图例方位（`right` / `left` / `top` / `bottom` / `none`；stage 5）。
    legend_position: str = "right"
    #: 标签字号（pt），供 stage 4 用文本度量估标签宽。
    label_size: float = 10.0
    #: 标签旋转与显式尺寸（stage 4 估组件权重时与 `_single` 的版面口径一致）。
    row_names_rot: float = 0.0
    column_names_rot: float = 270.0
    row_names_width: float | None = None
    column_names_height: float | None = None
    #: 归一后的图层期装饰（`ggheatmap(decorations=...)`，stage 6 / SIL-1429）。
    decorations: tuple[DecorationSpec, ...] = ()
    #: 重建一次同参数热图所需的数据与参数（`rebuild_heatmap()` 用）。
    build_data: Any = None
    build_options: Mapping[str, Any] | None = None

    @property
    def numeric(self) -> bool:
        return self.source.numeric

    @property
    def levels(self) -> tuple[str, ...] | None:
        return self.source.levels

    @property
    def display_values(self) -> np.ndarray:
        """显示序（行 / 列都已按 `row_order` / `column_order` 重排）的值 / 码。"""
        return self.source.values[np.ix_(self.row_order, self.column_order)]

    def body_cell(self, row_slice: int, column_slice: int) -> CellSpec:
        for cell in self.cells:
            if (
                cell.kind == "body"
                and cell.row_slice == row_slice
                and cell.column_slice == column_slice
            ):
                return cell
        raise KeyError((row_slice, column_slice))


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------


def build_heatmap(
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
    decorations: Any = None,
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
    row_names_colour: str = DEFAULT_INK,
    column_names_colour: str = DEFAULT_INK,
    row_title_side: str = "left",
    column_title_side: str = "top",
    row_title_rot: float = 0.0,
    column_title_rot: float = 90.0,
    row_tree_style: str = "rectangular",
    column_tree_style: str = "rectangular",
    row_tree_width: float = DEFAULT_TREE_ROW_WIDTH_PT,
    column_tree_height: float = DEFAULT_TREE_COL_HEIGHT_PT,
    row_split_titles: Any = None,
    column_split_titles: Any = None,
    border: bool = False,
    border_colour: str = DEFAULT_INK,
    border_linewidth: float = 0.4,
    tree_colour: str = DEFAULT_INK,
    tree_linewidth: float = 0.4,
    gap_pt: float = DEFAULT_GAP_PT,
    cell_size: float | None = None,
    label_size: float = 10.0,
    title_size: float = 12.0,
    row_names_width: float | None = None,
    column_names_height: float | None = None,
    **kwargs: Any,
) -> PreparedHeatmap:
    """实现 `ggheatmap()` 的单热图核心（stage 2），并返回坐标 / 元数据。

    公共入口 :func:`gg4py.heatmap.ggheatmap` 只返回 ``prepared.plot``；本函数
    供仓库内测试与审计核对几何数字。
    """
    # 同参数重建所需的原始数据与全部关键字（stage 4 的 `ggheatmap_list()` 要
    # 按统一 row_order / 共享面板尺寸重建子热图）。必须在函数体最前面捕获：
    # `locals()` 此刻只有参数本身。
    _build_call = dict(locals())
    _build_data = _build_call.pop("data")
    _reject_unknown(kwargs)
    tracks = normalize_annotation(annotation)
    decoration_specs = _normalize_decorations(decorations, owner="ggheatmap", target="heatmap")
    _build_call["decorations"] = decoration_specs or None
    legend_spec = resolve_legend(legend, owner="ggheatmap")
    _validate_options(
        row_names=row_names,
        column_names=column_names,
        row_names_side=row_names_side,
        column_names_side=column_names_side,
        row_title_side=row_title_side,
        column_title_side=column_title_side,
        row_tree_style=row_tree_style,
        column_tree_style=column_tree_style,
        use_raster=use_raster,
        border=border,
        gap_pt=gap_pt,
        cell_size=cell_size,
        label_size=label_size,
        title_size=title_size,
        row_tree_width=row_tree_width,
        column_tree_height=column_tree_height,
        row_names_width=row_names_width,
        column_names_height=column_names_height,
        rotations=(row_names_rot, column_names_rot, row_title_rot, column_title_rot),
    )

    source = apply_subset(coerce_input(data), subset)
    row_text = _resolve_labels(row_labels, source.row_labels, "row_labels")
    column_text = _resolve_labels(column_labels, source.column_labels, "column_labels")
    source = replace(source, row_labels=row_text, column_labels=column_text)

    row_tree, row_explicit = _resolve_axis(
        cluster_rows,
        row_order,
        source.row_labels,
        "row",
        values=source.values,
        km=row_km,
        split=row_split,
    )
    column_tree, column_explicit = _resolve_axis(
        cluster_columns,
        column_order,
        source.column_labels,
        "column",
        values=source.values.T,
        km=column_km,
        split=column_split,
    )
    _check_tree_size(row_tree, source.nrow, "row")
    _check_tree_size(column_tree, source.ncol, "column")

    row_plan = (
        _km_plan(source.values, row_km, "row")
        if row_km is not None
        else _resolve_split(row_split, source.row_labels, "row", tree_present=row_tree is not None)
    )
    column_plan = (
        _km_plan(source.values.T, column_km, "column")
        if column_km is not None
        else _resolve_split(
            column_split,
            source.column_labels,
            "column",
            tree_present=column_tree is not None,
        )
    )

    if row_tree is None:
        row_perm, row_slices, row_gaps = _plan_no_tree_axis(row_plan, row_explicit, source.nrow)
    else:
        row_perm = tuple(range(source.nrow))
        row_slices = ()
        row_gaps = ()
    if column_tree is None:
        column_perm, column_slices, column_gaps = _plan_no_tree_axis(
            column_plan, column_explicit, source.ncol
        )
    else:
        column_perm = tuple(range(source.ncol))
        column_slices = ()
        column_gaps = ()

    matrix = source.values
    layout_row_labels = source.row_labels
    layout_column_labels = source.column_labels
    if row_tree is None:
        matrix = matrix[row_perm, :]
        layout_row_labels = tuple(source.row_labels[index] for index in row_perm)
    if column_tree is None:
        matrix = matrix[:, column_perm]
        layout_column_labels = tuple(source.column_labels[index] for index in column_perm)

    body_width, body_height, resolved_cell = _resolve_body_size(
        source, width=width, height=height, cell_size=cell_size
    )

    layout = heatmap_layout(
        matrix,
        row_tree=row_tree,
        col_tree=column_tree,
        cutree_rows=row_plan.k,
        cutree_rows_h=row_plan.h,
        cutree_cols=column_plan.k,
        cutree_cols_h=column_plan.h,
        gaps_row=row_gaps,
        gaps_col=column_gaps,
        row_labels=layout_row_labels,
        col_labels=layout_column_labels,
        body_width=body_width,
        body_height=body_height,
        cell_size=resolved_cell,
        gap_pt=gap_pt,
        tree_row_width=row_tree_width,
        tree_col_height=column_tree_height,
    )

    row_order = tuple(int(value) for value in (layout.row_order if row_tree else row_perm))
    column_order = tuple(int(value) for value in (layout.col_order if column_tree else column_perm))
    row_slices = _slices_from_layout(layout, row_tree, row_plan, row_slices, row_gaps, "row")
    column_slices = _slices_from_layout(
        layout, column_tree, column_plan, column_slices, column_gaps, "column"
    )

    resolved_raster = (
        source.nrow * source.ncol >= RASTER_THRESHOLD_CELLS
        if use_raster is None
        else bool(use_raster)
    )
    if source.numeric:
        scale = make_continuous_scale(
            color,
            na_color=na_color,
            limits=continuous_limits(source.values),
        )
    else:
        assert source.levels is not None
        scale = make_discrete_scale(color, na_color=na_color, levels=source.levels)
    scale = apply_scale_legend(scale, legend_spec, owner="ggheatmap")
    legend_plan = plan_legend(legend_spec, discrete=not source.numeric, owner="ggheatmap")

    row_titles = _resolve_split_titles(row_split_titles, row_slices, "row_split_titles")
    column_titles = _resolve_split_titles(
        column_split_titles,
        column_slices,
        "column_split_titles",
    )

    builder = _GridBuilder(
        layout=layout,
        source=source,
        row_slices=row_slices,
        column_slices=column_slices,
        row_tree=row_tree,
        column_tree=column_tree,
        scale=scale,
        gap_pt=gap_pt,
        use_raster=resolved_raster,
        row_names=bool(row_names),
        column_names=bool(column_names),
        row_names_side=row_names_side,
        column_names_side=column_names_side,
        row_names_rot=float(row_names_rot),
        column_names_rot=float(column_names_rot),
        row_names_colour=row_names_colour,
        column_names_colour=column_names_colour,
        row_tree_style=row_tree_style,
        column_tree_style=column_tree_style,
        row_tree_width=float(row_tree_width),
        column_tree_height=float(column_tree_height),
        row_titles=row_titles,
        column_titles=column_titles,
        row_title_rot=float(row_title_rot),
        column_title_rot=float(column_title_rot),
        border=border,
        border_colour=border_colour,
        border_linewidth=float(border_linewidth),
        tree_colour=tree_colour,
        tree_linewidth=float(tree_linewidth),
        label_size=float(label_size),
        title_size=float(title_size),
        row_names_width=row_names_width,
        column_names_height=column_names_height,
        legend=legend_plan,
        annotation=tracks,
        decorations=decoration_specs,
        row_order=row_order,
        column_order=column_order,
    )
    grid = builder.build()

    plot = grid.plot
    plot_width = grid.width
    plot_height = grid.height
    has_title_strips = False
    column_strip_height = 0.0
    if column_title is not None:
        has_title_strips = True
        text = _text_title(column_title, "column_title")
        column_strip_height = _column_title_thickness(
            (text,),
            float(column_title_rot),
            float(title_size),
        )
        strip = _text_strip(
            text,
            angle=float(column_title_rot),
            size=float(title_size),
            colour=DEFAULT_INK,
        )
        if column_title_side == "top":
            plot = _wrap(
                [strip, plot],
                ncol=1,
                nrow=2,
                heights=[column_strip_height, plot_height],
            )
        else:
            plot = _wrap(
                [plot, strip],
                ncol=1,
                nrow=2,
                heights=[plot_height, column_strip_height],
            )
        plot_height += column_strip_height

    if row_title is not None:
        has_title_strips = True
        text = _text_title(row_title, "row_title")
        row_strip_width = _row_title_thickness(
            (text,),
            float(row_title_rot),
            float(title_size),
        )
        strip = _text_strip(
            text,
            angle=float(row_title_rot),
            size=float(title_size),
            colour=DEFAULT_INK,
        )
        if row_title_side == "left":
            plot = _wrap(
                [strip, plot],
                ncol=2,
                widths=[row_strip_width, plot_width],
            )
        else:
            plot = _wrap(
                [plot, strip],
                ncol=2,
                widths=[plot_width, row_strip_width],
            )
        plot_width += row_strip_width

    if legend_plan.enabled and legend_plan.position != "right":
        # `guides="collect"` 的顶导 guide-box 摆位读 Patchwork 的注释主题；
        # 子面板的 `legend.position` 只决定每条图例的横 / 纵方向。
        # 主图例关闭时不写顶层 none，否则轨道自己的图例会被一起关掉。
        plot = plot + theme(**{"legend.position": legend_plan.position})

    prepared = PreparedHeatmap(
        plot=plot,
        layout=layout,
        source=source,
        row_order=row_order,
        column_order=column_order,
        row_slices=row_slices,
        column_slices=column_slices,
        row_tree=row_tree,
        column_tree=column_tree,
        scale=scale,
        use_raster=resolved_raster,
        cells=tuple(builder.cells),
        grid_shape=(grid.nrows, grid.ncols),
        grid_width=grid.width,
        grid_height=grid.height,
        plot_width=plot_width,
        plot_height=plot_height,
        na_color=na_color,
        tracks=tracks,
        decorations=decoration_specs,
        grid_plot=grid.plot,
        grid_columns=grid.columns,
        grid_rows=grid.rows,
        grid_cells=grid.cell_plots,
        has_title_strips=has_title_strips,
        legend_position=legend_plan.position if legend_plan.enabled else "right",
        label_size=float(label_size),
        row_names_rot=float(row_names_rot),
        column_names_rot=float(column_names_rot),
        row_names_width=None if row_names_width is None else float(row_names_width),
        column_names_height=None if column_names_height is None else float(column_names_height),
        build_data=_build_data,
        build_options=MappingProxyType(_build_call),
    )
    # `ggheatmap()` 只返回标准 ggplot / Patchwork；stage 4 的 `ggheatmap_list()`
    # 靠这个私有属性取回拼版配方（对象没有 `__slots__`，直接挂在对象上；不改
    # 公开类形态，也不进 IR）。
    try:
        object.__setattr__(plot, "_ggheatmap_prepared", prepared)
    except Exception:  # pragma: no cover - 仅当未来组合对象改 slots 时触发
        pass
    return prepared


def rebuild_heatmap(prepared: PreparedHeatmap, **overrides: Any) -> PreparedHeatmap:
    """按 :class:`PreparedHeatmap` 记录的原始参数重建一张热图（stage 4 内部用）。

    `ggheatmap_list()` 用它在保持其余参数不变的前提下统一 ``row_order`` /
    ``column_order`` 或共享本体尺寸。
    """
    options = dict(prepared.build_options or {})
    options.update(overrides)
    if prepared.tracks:
        options["annotation"] = list(prepared.tracks)
    extra = options.pop("kwargs", None) or {}
    options.pop("data", None)
    return build_heatmap(prepared.build_data, **options, **extra)


# ---------------------------------------------------------------------------
# 参数校验 / 输入辅助
# ---------------------------------------------------------------------------


def _reject_unknown(kwargs: Mapping[str, Any]) -> None:
    if kwargs:
        names = ", ".join(sorted(str(name) for name in kwargs))
        raise HeatmapError(f"ggheatmap() 不认识的参数：{names}")


def _validate_options(**options: Any) -> None:
    for name in ("row_names", "column_names", "border"):
        if not isinstance(options[name], bool):
            raise HeatmapError(f"{name} 必须是 bool，收到 {options[name]!r}")
    _choice(options["row_names_side"], ("right", "left"), "row_names_side")
    _choice(options["column_names_side"], ("bottom", "top"), "column_names_side")
    _choice(options["row_title_side"], ("left", "right"), "row_title_side")
    _choice(options["column_title_side"], ("top", "bottom"), "column_title_side")
    _choice(options["row_tree_style"], _TREE_STYLES, "row_tree_style")
    _choice(options["column_tree_style"], _TREE_STYLES, "column_tree_style")
    if options["use_raster"] is not None and not isinstance(options["use_raster"], bool):
        raise HeatmapError(f"use_raster 必须是 bool 或 None，收到 {options['use_raster']!r}")
    for name in (
        "gap_pt",
        "cell_size",
        "label_size",
        "title_size",
        "row_tree_width",
        "column_tree_height",
        "row_names_width",
        "column_names_height",
    ):
        value = options[name]
        if value is None:
            continue
        if not _is_number(value) or not math.isfinite(float(value)):
            raise HeatmapError(f"{name} 必须是有限数值，收到 {value!r}")
    if float(options["gap_pt"]) < 0:
        raise HeatmapError(f"gap_pt 不能为负，收到 {options['gap_pt']!r}")
    for name in (
        "cell_size",
        "label_size",
        "title_size",
        "row_tree_width",
        "column_tree_height",
        "row_names_width",
        "column_names_height",
    ):
        value = options[name]
        if value is not None and float(value) <= 0:
            raise HeatmapError(f"{name} 必须为正，收到 {value!r}")
    for value in options["rotations"]:
        if not _is_number(value) or not math.isfinite(float(value)):
            raise HeatmapError(f"角度必须是有限数值，收到 {value!r}")


def _choice(value: Any, choices: Sequence[str], name: str) -> str:
    if not isinstance(value, str) or value not in choices:
        raise HeatmapError(f"{name} 只能是 {' / '.join(choices)}，收到 {value!r}")
    return value


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float, np.integer, np.floating)) and not isinstance(
        value, (bool, np.bool_)
    )


def _resolve_labels(provided: Any, default: Sequence[str], name: str) -> tuple[str, ...]:
    if provided is None:
        return tuple(default)
    if isinstance(provided, (str, bytes)):
        raise HeatmapError(f"{name} 必须是序列，不能是单个字符串")
    try:
        labels = tuple(str(value) for value in provided)
    except TypeError as exc:
        raise HeatmapError(f"{name} 必须是字符串序列") from exc
    if len(labels) != len(default):
        raise HeatmapError(f"{name} 有 {len(labels)} 个，矩阵有 {len(default)} 个")
    return labels


def _resolve_axis(
    cluster: Any,
    order: Any,
    labels: Sequence[str],
    axis: str,
    *,
    values: np.ndarray,
    km: Any = None,
    split: Any = None,
) -> tuple[Tree | None, tuple[int, ...] | None]:
    """解析一个方向的「树 / 显式顺序 / k-means 分组」三选一。

    ``values`` 是**观测矩阵**（行方向是矩阵本身，列方向是转置），默认聚类在
    这里现算：``hclust(dist(values))``，即 R 4.5.3 的默认 ``euclidean`` +
    ``complete``。只有 1 个观测时不画树（无法聚类），直接自然顺序。

    ``km`` 给出时该方向改为 k-means 分组切片：不画整体树，行 / 列在切片内
    保持输入序；与显式顺序、调用方分组、linkage / Tree 都不兼容（两套分组
    口径不能并存），冲突显式报错。
    """
    axis_name = "row" if axis == "row" else "column"
    explicit = resolve_order(order, labels, axis_name)
    if km is not None:
        _validate_km(km, int(values.shape[0]), f"{axis_name}_km")
        if split is not None:
            raise HeatmapError(
                f"{axis_name}_km 与 {axis_name}_split 不能同时给；"
                "k-means 分组本身就是切片（docs/notes/heatmap.md §5.9）"
            )
        if explicit is not None:
            raise HeatmapError(
                f"{axis_name}_km 与 {axis_name}_order 不能同时给；"
                "k-means 会自己决定切片顺序（docs/notes/heatmap.md §5.9）"
            )
        if cluster is not None and not isinstance(cluster, (bool, np.bool_)):
            raise HeatmapError(
                f"{axis_name}_km 与调用方传入的 linkage / Tree 不能同时给；"
                "默认聚类与预计算入口只保留一个"
            )
        return None, None
    if isinstance(cluster, (bool, np.bool_)):
        if cluster:
            if explicit is None:
                return _default_tree(values, axis_name), None
            return None, explicit
        return None, explicit
    if cluster is None:
        return None, explicit
    tree = _tree_from_argument(cluster, axis_name)
    if explicit is not None:
        raise HeatmapError(
            f"cluster_{axis_name}s 传了树 / linkage 时不能再给 {axis_name}_order；"
            "两者只保留一个（显式顺序请设 cluster_* = False）"
        )
    return tree, None


def _default_tree(observations: np.ndarray, axis_name: str) -> Tree | None:
    """默认聚类：``hclust(dist(observations), method="complete")``（R 默认口径）。"""
    if observations.shape[0] < 2:
        # 单个观测无法聚类：与 pheatmap 的「一行/一列」退化面一致——不画树、
        # 用自然顺序，而不是让默认的 cluster_*=True 在退化输入上报错。
        return None
    distances = _cluster_dist(observations, "euclidean")
    if not np.all(np.isfinite(distances)):
        raise HeatmapError(
            f"{axis_name} 默认聚类需要有限的矩阵值（某对观测没有共同的有效坐标，如全缺失行）；"
            "请先处理缺失值、传入预计算 linkage / Tree，"
            f"或设 cluster_{axis_name}s=False（docs/notes/heatmap.md §5.9）"
        )
    try:
        result = _cluster_hclust(distances, "complete")
    except ClusterError as exc:  # pragma: no cover - 距离已校验，防御性兜底
        raise HeatmapError(f"{axis_name} 默认聚类失败：{exc}") from exc
    return tree_from_hclust(result["merge"], result["height"])


def _validate_km(km: Any, n: int, name: str) -> int:
    if isinstance(km, (bool, np.bool_)) or not isinstance(km, (int, np.integer)):
        raise HeatmapError(f"{name} 必须是正整数（簇数），收到 {km!r}")
    clusters = int(km)
    if not 1 <= clusters <= n:
        raise HeatmapError(f"{name} 必须在 1..{n} 之间，收到 {clusters}")
    return clusters


def _km_plan(observations: np.ndarray, km: Any, axis: str) -> _SplitPlan:
    """k-means 分组 → 切片计划（切片名 ``Cluster 1..k``，与 cutree 同口径）。"""
    axis_name = "row" if axis == "row" else "column"
    clusters = _validate_km(km, int(observations.shape[0]), f"{axis_name}_km")
    try:
        result = _cluster_kmeans(observations, clusters, seed=0)
    except ClusterError as exc:
        raise HeatmapError(f"{axis_name}_km 失败：{exc}") from exc
    labels = np.asarray(result["cluster"], dtype=np.int64)
    groups = tuple(
        (f"Cluster {cluster}", tuple(int(index) for index in np.flatnonzero(labels == cluster)))
        for cluster in range(1, clusters + 1)
    )
    return _SplitPlan("groups", groups=groups)


def _tree_from_argument(value: Any, axis: str) -> Tree:
    if isinstance(value, Tree):
        return value
    if isinstance(value, Mapping):
        if "merge" in value and "height" in value:
            return tree_from_hclust(value["merge"], value["height"])
        raise HeatmapError(
            f"cluster_{axis}s 的 dict 需要 'merge' / 'height'（R hclust 口径），"
            f"收到键 {sorted(str(key) for key in value)}"
        )
    array = np.asarray(value)
    if array.ndim == 2 and array.shape[1] == 3:
        return tree_from_linkage(array)
    raise HeatmapError(
        f"cluster_{axis}s 需要 bool / Tree / (n−1)×3 linkage / "
        f"dict(merge, height)，收到 {type(value).__name__}"
    )


def _check_tree_size(tree: Tree | None, n: int, axis: str) -> None:
    if tree is not None and tree.n_leaves != n:
        axis_name = "行" if axis == "row" else "列"
        raise HeatmapError(f"{axis_name}树有 {tree.n_leaves} 个叶，矩阵有 {n} 个{axis_name}")


# ---------------------------------------------------------------------------
# 切分
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _SplitPlan:
    kind: Literal["none", "k", "h", "groups"]
    k: int | None = None
    h: float | None = None
    groups: tuple[tuple[str, tuple[int, ...]], ...] = ()


def _resolve_split(
    split: Any,
    labels: Sequence[str],
    axis: str,
    *,
    tree_present: bool,
) -> _SplitPlan:
    n = len(labels)
    if split is None:
        return _SplitPlan("none")
    if isinstance(split, (bool, np.bool_)):
        raise HeatmapError(f"{axis}_split 不能是 bool；给 k / h 或分组序列")
    if isinstance(split, (int, np.integer)):
        k = int(split)
        if not 1 <= k <= n:
            raise HeatmapError(f"{axis}_split 的 k 必须在 1..{n}，收到 {k}")
        if not tree_present:
            raise HeatmapError(
                f"{axis}_split={k} 需要调用方传入 linkage / Tree"
                "（或设 cluster_*=True 现算默认聚类）；"
                "没有树时请给分组序列（见 docs/notes/heatmap.md §5.9）"
            )
        return _SplitPlan("k", k=k)
    if isinstance(split, (float, np.floating)):
        h = float(split)
        if not math.isfinite(h):
            raise HeatmapError(f"{axis}_split 的高度必须是有限数值，收到 {split!r}")
        if not tree_present:
            raise HeatmapError(
                f"{axis}_split={h} 需要调用方传入 linkage / Tree"
                "（或设 cluster_*=True 现算默认聚类）；"
                "没有树时请给分组序列（见 docs/notes/heatmap.md §5.9）"
            )
        return _SplitPlan("h", h=h)
    if isinstance(split, Mapping):
        if tree_present:
            raise HeatmapError(
                f"{axis}_split 按调用方分组在有树时本阶段不支持；"
                "请用 k / h 切分，或设 cluster_* = False 后按分组切分"
                "（见 docs/notes/heatmap.md §5.4 / §5.9）"
            )
        groups: list[tuple[str, tuple[int, ...]]] = []
        seen_names: set[str] = set()
        for raw_name, selector in split.items():
            name = str(raw_name)
            if name in seen_names:
                raise HeatmapError(f"{axis}_split 的分组名 {name!r} 重复")
            seen_names.add(name)
            members = select_indices(selector, n, labels, f"{axis}_split[{name!r}]")
            groups.append((name, tuple(int(index) for index in members)))
        return _groups_plan(groups, n, axis)
    try:
        items = list(split)
    except TypeError as exc:
        raise HeatmapError(
            f"{axis}_split 需要 k / h / dict / 分组序列，收到 {type(split).__name__}"
        ) from exc
    if not items:
        raise HeatmapError(f"{axis}_split 不能是空序列")
    if all(isinstance(item, (list, tuple, np.ndarray)) for item in items):
        if tree_present:
            raise HeatmapError(
                f"{axis}_split 按调用方分组在有树时本阶段不支持；"
                "请用 k / h 切分，或设 cluster_* = False 后按分组切分"
                "（见 docs/notes/heatmap.md §5.4 / §5.9）"
            )
        groups = []
        for index, selector in enumerate(items, start=1):
            members = select_indices(selector, n, labels, f"{axis}_split[{index}]")
            groups.append((str(index), tuple(int(value) for value in members)))
        return _groups_plan(groups, n, axis)
    if tree_present:
        raise HeatmapError(
            f"{axis}_split 按调用方分组在有树时本阶段不支持；"
            "请用 k / h 切分，或设 cluster_* = False 后按分组切分"
            "（见 docs/notes/heatmap.md §5.4 / §5.9）"
        )
    if len(items) != n:
        raise HeatmapError(
            f"{axis}_split 的分组序列应有 {n} 个值（每个行 / 列一个），收到 {len(items)} 个"
        )
    return _group_labels_plan(items, n, axis)


def _groups_plan(groups: Sequence[tuple[str, tuple[int, ...]]], n: int, axis: str) -> _SplitPlan:
    if not groups:
        raise HeatmapError(f"{axis}_split 至少需要一个分组")
    seen: dict[int, str] = {}
    for name, members in groups:
        if not members:
            raise HeatmapError(f"{axis}_split 的分组 {name!r} 是空的")
        for index in members:
            if index in seen:
                raise HeatmapError(
                    f"{axis}_split 的分组 {name!r} 与 {seen[index]!r} 都包含下标 {index}"
                )
            seen[index] = name
    missing = [index for index in range(n) if index not in seen]
    if missing:
        raise HeatmapError(
            f"{axis}_split 没有覆盖全部 {n} 个行 / 列；缺 {missing[:5]}（共 {len(missing)} 个）"
        )
    return _SplitPlan("groups", groups=tuple((str(name), tuple(m)) for name, m in groups))


def _group_labels_plan(items: Sequence[Any], n: int, axis: str) -> _SplitPlan:
    buckets: dict[str, tuple[str, list[int]]] = {}
    order_key: dict[str, tuple[int, float | str]] = {}
    for index, value in enumerate(items):
        if _group_missing(value):
            label = "NA"
            key = (2, 0.0)
        elif _is_group_numeric(value):
            number = float(value)
            label = str(int(number)) if number.is_integer() else str(number)
            key = (0, number)
        else:
            label = str(value)
            key = (1, label)
        if label not in buckets:
            buckets[label] = (label, [])
            order_key[label] = key
        buckets[label][1].append(index)
    names = sorted(buckets, key=lambda name: order_key[name])
    groups = [(name, tuple(buckets[name][1])) for name in names]
    return _groups_plan(groups, n, axis)


def _group_missing(value: Any) -> bool:
    if value is None:
        return True
    return isinstance(value, float) and math.isnan(value)


def _is_group_numeric(value: Any) -> bool:
    return isinstance(value, (int, float, np.integer, np.floating)) and not isinstance(
        value, (bool, np.bool_)
    )


def _plan_no_tree_axis(
    plan: _SplitPlan,
    explicit: tuple[int, ...] | None,
    n: int,
) -> tuple[tuple[int, ...], tuple[Slice, ...], tuple[int, ...]]:
    """无树轴的最终显示序 / 切片 / 缝隙（有树轴在 layout 之后另算）。"""
    base = tuple(range(n)) if explicit is None else tuple(explicit)
    if plan.kind in ("k", "h"):
        # 有树时不会走到这里；这里做防御，避免静默重排。
        raise HeatmapError("内部错误：无树轴不能按 k / h 切分")
    if plan.kind == "none":
        return base, (Slice(0, n, None),), ()
    counts: list[int] = []
    slices: list[Slice] = []
    final: list[int] = []
    cursor = 0
    for name, members in plan.groups:
        member_set = set(members)
        ordered = tuple(index for index in base if index in member_set)
        if len(ordered) != len(members):  # pragma: no cover - 分组已校验为划分
            raise HeatmapError("内部错误：切分后成员的显示序不完整")
        slices.append(Slice(cursor, cursor + len(ordered), name))
        final.extend(ordered)
        counts.append(len(ordered))
        cursor += len(ordered)
    gaps = tuple(int(value) for value in np.cumsum(counts)[:-1])
    return tuple(final), tuple(slices), gaps


def _slices_from_layout(
    layout: HeatmapLayout,
    tree: Tree | None,
    plan: _SplitPlan,
    planned: tuple[Slice, ...],
    planned_gaps: tuple[int, ...],
    axis: str,
) -> tuple[Slice, ...]:
    if tree is None:
        if tuple(layout.gaps_row if axis == "row" else layout.gaps_col) != planned_gaps:
            raise HeatmapError("内部错误：heatmap_layout 的缝隙与切分计划不一致")
        return planned
    gaps = tuple(layout.gaps_row if axis == "row" else layout.gaps_col)
    if plan.kind == "none":
        return (Slice(0, tree.n_leaves, None),)
    if plan.kind == "groups":  # pragma: no cover - 已在 _resolve_split 拒绝
        raise HeatmapError("内部错误：有树时按调用方分组切分未实现")
    clusters = layout.row_clusters if axis == "row" else layout.col_clusters
    assert clusters is not None
    order = layout.row_order if axis == "row" else layout.col_order
    boundaries = (0, *gaps, tree.n_leaves)
    slices: list[Slice] = []
    for start, stop in itertools.pairwise(boundaries):
        labels = {int(clusters[int(order[ordinal])]) for ordinal in range(start, stop)}
        if len(labels) != 1:
            raise HeatmapError("内部错误：cutree 簇在叶序上不连续")
        slices.append(Slice(start, stop, f"Cluster {labels.pop()}"))
    return tuple(slices)


def _resolve_split_titles(
    spec: Any,
    slices: Sequence[Slice],
    name: str,
) -> tuple[str, ...]:
    if spec is False or len(slices) <= 1:
        return ()
    if spec is None or spec is True:
        return tuple(slice_.name or "" for slice_ in slices)
    if isinstance(spec, (str, bytes)):
        raise HeatmapError(f"{name} 必须是序列，不能是单个字符串")
    try:
        titles = tuple(str(value) for value in spec)
    except TypeError as exc:
        raise HeatmapError(f"{name} 必须是字符串序列") from exc
    if len(titles) != len(slices):
        raise HeatmapError(f"{name} 有 {len(titles)} 个，切分后有 {len(slices)} 个切片")
    return titles


# ---------------------------------------------------------------------------
# 尺寸
# ---------------------------------------------------------------------------


def _resolve_body_size(
    source: MatrixInput,
    *,
    width: Any,
    height: Any,
    cell_size: float | None,
) -> tuple[float | None, float | None, float | None]:
    for name, value in (("width", width), ("height", height)):
        if value is not None:
            if not _is_number(value) or not math.isfinite(float(value)) or float(value) <= 0:
                raise HeatmapError(f"{name} 必须是正的有限数值（pt），收到 {value!r}")
    body_width = None if width is None else float(width)
    body_height = None if height is None else float(height)
    if cell_size is not None:
        return body_width, body_height, float(cell_size)
    if body_width is None and body_height is None:
        return None, None, DEFAULT_CELL_PT
    return body_width, body_height, None


# ---------------------------------------------------------------------------
# 子图网格
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Grid:
    plot: Any
    cells: tuple[CellSpec, ...]
    nrows: int
    ncols: int
    width: float
    height: float
    columns: tuple[GridSlot, ...] = ()
    rows: tuple[GridSlot, ...] = ()
    cell_plots: tuple[tuple[Any, ...], ...] = ()


@dataclass(frozen=True, slots=True)
class _ColumnSpec:
    kind: str
    weight: float
    slice_index: int | None = None
    track_spec: Any = None
    key: tuple[str, int] = ("", 0)


@dataclass(frozen=True, slots=True)
class _RowSpec:
    kind: str
    weight: float
    slice_index: int | None = None
    track_spec: Any = None
    key: tuple[str, int] = ("", 0)


@dataclass(frozen=True, slots=True)
class _TrackSpec:
    """一条挂好的轨道：轨道对象 + 显示序数据 + 厚度方向 limits。"""

    track: AnnotationTrack
    display: Any
    value_limits: tuple[float, float] | None


class _GridBuilder:
    def __init__(self, **options: Any) -> None:
        self.__dict__.update(options)
        self.cells: list[CellSpec] = []
        self._row_centres, self._row_bottoms, self._row_tops = _axis_geometry(self.layout, "row")
        self._column_centres, self._column_lefts, self._column_rights = _axis_geometry(
            self.layout, "column"
        )
        self._row_limits = _slice_limits(
            self.row_slices, self._row_bottoms, self._row_tops, self.gap_pt, axis="row"
        )
        self._column_limits = _slice_limits(
            self.column_slices,
            self._column_lefts,
            self._column_rights,
            self.gap_pt,
            axis="column",
        )
        self._tracks = _prepare_track_specs(
            getattr(self, "annotation", ()),
            source=self.source,
            row_order=self.row_order,
            column_order=self.column_order,
        )
        self.decorations = tuple(getattr(self, "decorations", ()))

    # -- 入口 -------------------------------------------------------------

    def build(self) -> _Grid:
        columns = self._columns()
        rows = self._rows()
        plots: list[Any] = []
        cell_plots: list[tuple[Any, ...]] = []
        for row in rows:
            row_plots: list[Any] = []
            for column in columns:
                cell = self._cell(row, column)
                plots.append(cell)
                row_plots.append(cell)
            cell_plots.append(tuple(row_plots))
        widths = [column.weight for column in columns]
        heights = [row.weight for row in rows]
        plot = _wrap(
            plots,
            ncol=len(columns),
            nrow=len(rows),
            byrow=True,
            widths=widths,
            heights=heights,
        )
        return _Grid(
            plot=plot,
            cells=tuple(self.cells),
            nrows=len(rows),
            ncols=len(columns),
            width=float(sum(widths)),
            height=float(sum(heights)),
            columns=tuple(
                GridSlot(
                    key=column.key,
                    kind=column.kind,
                    weight=column.weight,
                    slice_index=column.slice_index,
                )
                for column in columns
            ),
            rows=tuple(
                GridSlot(
                    key=row.key,
                    kind=row.kind,
                    weight=row.weight,
                    slice_index=row.slice_index,
                )
                for row in rows
            ),
            cell_plots=tuple(cell_plots),
        )

    # -- 行列定义 ---------------------------------------------------------

    def _columns(self) -> list[_ColumnSpec]:
        columns: list[_ColumnSpec] = []
        if self.row_titles:
            columns.append(
                _ColumnSpec(
                    "row_slice_title",
                    _row_title_thickness(self.row_titles, self.row_title_rot, self.title_size),
                    key=("row_slice_title", 0),
                )
            )
        if self.row_tree is not None:
            columns.append(_ColumnSpec("row_tree", self.row_tree_width, key=("row_tree", 0)))
        if self.row_names and self.row_names_side == "left":
            columns.append(
                _ColumnSpec(
                    "row_names",
                    self._row_names_extent(),
                    key=("row_names_left", 0),
                )
            )
        left_tracks = list(enumerate(self._tracks.get("left", ())))
        for ordinal, spec in reversed(left_tracks):
            columns.append(
                _ColumnSpec(
                    "annotation_left",
                    spec.track.size_pt,
                    track_spec=spec,
                    key=("annotation_left", ordinal),
                )
            )
        for index, _slice in enumerate(self.column_slices):
            left, right = self._column_limits[index]
            columns.append(
                _ColumnSpec(
                    "body",
                    right - left,
                    slice_index=index,
                    key=("body", index),
                )
            )
        for ordinal, spec in enumerate(self._tracks.get("right", ())):
            columns.append(
                _ColumnSpec(
                    "annotation_right",
                    spec.track.size_pt,
                    track_spec=spec,
                    key=("annotation_right", ordinal),
                )
            )
        if self.row_names and self.row_names_side == "right":
            columns.append(
                _ColumnSpec(
                    "row_names",
                    self._row_names_extent(),
                    key=("row_names_right", 0),
                )
            )
        return columns

    def _rows(self) -> list[_RowSpec]:
        rows: list[_RowSpec] = []
        if self.column_titles:
            rows.append(
                _RowSpec(
                    "column_slice_title",
                    _column_title_thickness(
                        self.column_titles, self.column_title_rot, self.title_size
                    ),
                    key=("column_slice_title", 0),
                )
            )
        if self.column_tree is not None:
            rows.append(_RowSpec("column_tree", self.column_tree_height, key=("column_tree", 0)))
        if self.column_names and self.column_names_side == "top":
            rows.append(
                _RowSpec(
                    "column_names",
                    self._column_names_extent(),
                    key=("column_names_top", 0),
                )
            )
        top_tracks = list(enumerate(self._tracks.get("top", ())))
        for ordinal, spec in reversed(top_tracks):
            rows.append(
                _RowSpec(
                    "annotation_top",
                    spec.track.size_pt,
                    track_spec=spec,
                    key=("annotation_top", ordinal),
                )
            )
        for index, _slice in enumerate(self.row_slices):
            bottom, top = self._row_limits[index]
            rows.append(
                _RowSpec(
                    "body",
                    top - bottom,
                    slice_index=index,
                    key=("body", index),
                )
            )
        for ordinal, spec in enumerate(self._tracks.get("bottom", ())):
            rows.append(
                _RowSpec(
                    "annotation_bottom",
                    spec.track.size_pt,
                    track_spec=spec,
                    key=("annotation_bottom", ordinal),
                )
            )
        if self.column_names and self.column_names_side == "bottom":
            rows.append(
                _RowSpec(
                    "column_names",
                    self._column_names_extent(),
                    key=("column_names_bottom", 0),
                )
            )
        return rows

    def _row_names_extent(self) -> float:
        if self.row_names_width is not None:
            return float(self.row_names_width)
        labels = self.layout.row_labels.table.column("label").values
        longest = max((len(str(label)) for label in labels), default=0)
        if _is_horizontal(self.row_names_rot):
            return max(
                DEFAULT_LABEL_PAD_PT * 2 + longest * self.label_size * _CHAR_WIDTH,
                self.label_size * 1.4,
            )
        return self.label_size * 1.4 + DEFAULT_LABEL_PAD_PT * 2

    def _column_names_extent(self) -> float:
        if self.column_names_height is not None:
            return float(self.column_names_height)
        labels = self.layout.col_labels.table.column("label").values
        longest = max((len(str(label)) for label in labels), default=0)
        if _is_horizontal(self.column_names_rot):
            return self.label_size * 1.4 + DEFAULT_LABEL_PAD_PT * 2
        return max(
            DEFAULT_LABEL_PAD_PT * 2 + longest * self.label_size * _CHAR_WIDTH,
            self.label_size * 1.4,
        )

    # -- 单格 -------------------------------------------------------------

    def _cell(self, row: _RowSpec, column: _ColumnSpec) -> Any:
        if row.kind == "body" and column.kind == "body":
            assert row.slice_index is not None and column.slice_index is not None
            return self._body(row.slice_index, column.slice_index)
        if row.kind == "body" and column.kind == "row_tree":
            assert row.slice_index is not None
            return self._row_tree(row.slice_index, column.weight)
        if row.kind == "body" and column.kind == "row_names":
            assert row.slice_index is not None
            return self._row_names(row.slice_index, column.weight)
        if row.kind == "body" and column.kind == "row_slice_title":
            assert row.slice_index is not None
            return self._row_slice_title(row.slice_index, column.weight)
        if row.kind == "column_tree" and column.kind == "body":
            assert column.slice_index is not None
            return self._column_tree(column.slice_index, row.weight)
        if row.kind == "column_names" and column.kind == "body":
            assert column.slice_index is not None
            return self._column_names(column.slice_index, row.weight)
        if row.kind == "column_slice_title" and column.kind == "body":
            assert column.slice_index is not None
            return self._column_slice_title(column.slice_index, row.weight)
        if row.kind in ("annotation_top", "annotation_bottom") and column.kind == "body":
            assert column.slice_index is not None
            return self._annotation(row.track_spec, column.slice_index)
        if column.kind in ("annotation_left", "annotation_right") and row.kind == "body":
            assert row.slice_index is not None
            return self._annotation(column.track_spec, row.slice_index)
        return _spacer()

    # -- 注释轨道 ---------------------------------------------------------

    def _annotation(self, spec: _TrackSpec, slice_index: int) -> Any:
        track = spec.track
        if track.axis == "column":
            axis_limits = self._column_limits[slice_index]
            centres = self._column_centres
            lows = self._column_lefts
            highs = self._column_rights
            cell_span = float(self.layout.cell_width)
            row_slice, column_slice = None, slice_index
        else:
            axis_limits = self._row_limits[slice_index]
            centres = self._row_centres
            lows = self._row_bottoms
            highs = self._row_tops
            cell_span = float(self.layout.cell_height)
            row_slice, column_slice = slice_index, None
        panel = _build_track_panel(
            track,
            display=spec.display,
            value_limits=spec.value_limits,
            centres=centres,
            lows=lows,
            highs=highs,
            axis_limits=axis_limits,
            cell_span=cell_span,
        )
        panel_plot = apply_track_decorations(
            panel.plot,
            track.decorations,
            axis=track.axis,
            n=track.n or 1,
            order=self.column_order if track.axis == "column" else self.row_order,
            centres=centres,
            lows=lows,
            highs=highs,
            axis_limits=axis_limits,
            thickness_limits=(
                spec.value_limits if spec.value_limits is not None else (0.0, float(track.size_pt))
            ),
            row_slice=row_slice,
            column_slice=column_slice,
        )
        if track.axis == "column":
            width = axis_limits[1] - axis_limits[0]
            height = track.size_pt
        else:
            width = track.size_pt
            height = axis_limits[1] - axis_limits[0]
        self.cells.append(
            CellSpec(
                kind=f"annotation_{track.side}",
                plot=panel_plot,
                row_slice=row_slice,
                column_slice=column_slice,
                xlim=panel.xlim,
                ylim=panel.ylim,
                width=width,
                height=height,
                geom=panel.geom,
                table=panel.table,
                track=track.type,
                track_name=track.name,
                track_side=track.side,
            )
        )
        return panel_plot

    # -- 本体 -------------------------------------------------------------

    def _body(self, row_index: int, column_index: int) -> Any:
        row_slice = self.row_slices[row_index]
        column_slice = self.column_slices[column_index]
        y_bottom, y_top = self._row_limits[row_index]
        x_left, x_right = self._column_limits[column_index]
        table = self.layout.tiles.table
        ord_row = table.column("ord_row").values
        ord_col = table.column("ord_col").values
        xmin = table.column("xmin").values
        xmax = table.column("xmax").values
        ymin = table.column("ymin").values
        ymax = table.column("ymax").values
        mask = (
            (ord_row >= row_slice.start)
            & (ord_row < row_slice.stop)
            & (ord_col >= column_slice.start)
            & (ord_col < column_slice.stop)
        )
        x = 0.5 * (xmin[mask] + xmax[mask])
        y = 0.5 * (ymin[mask] + ymax[mask])
        value_column = table.column("value")
        values = np.asarray(value_column.values, dtype=np.float64)[mask]
        if value_column.na_mask is not None:
            values = np.where(np.asarray(value_column.na_mask, dtype=bool)[mask], np.nan, values)
        fill = self._fill(values)
        data = to_column_table({"x": x, "y": y, "fill": fill})
        use_raster = self.use_raster and row_slice.count > 1 and column_slice.count > 1
        geom_name = "raster" if use_raster else "tile"
        plot = ggplot()
        if use_raster:
            plot = plot + geom_raster(data=data, mapping=aes(x="x", y="y", fill="fill"))
        else:
            plot = plot + geom_tile(
                data=data,
                mapping=aes(x="x", y="y", fill="fill"),
                width=self.layout.cell_width,
                height=self.layout.cell_height,
            )
        plot = _finish_panel(
            plot + replace(self.scale, aesthetic="fill"),
            xlim=(x_left, x_right),
            ylim=(y_bottom, y_top),
            legend=self.legend,
        )
        if self.border:
            box = _border_segments(
                x_left=float(self._column_lefts[column_slice.start]),
                x_right=float(self._column_rights[column_slice.stop - 1]),
                y_bottom=float(self._row_bottoms[row_slice.stop - 1]),
                y_top=float(self._row_tops[row_slice.start]),
                colour=self.border_colour,
                linewidth=self.border_linewidth,
            )
            plot = plot + box
        plot = apply_body_decorations(
            plot,
            self.decorations,
            row_slice=row_index,
            column_slice=column_index,
            row_order=self.row_order,
            column_order=self.column_order,
            row_centres=self._row_centres,
            row_lows=self._row_bottoms,
            row_highs=self._row_tops,
            column_centres=self._column_centres,
            column_lows=self._column_lefts,
            column_highs=self._column_rights,
            row_limits=self._row_limits,
            column_limits=self._column_limits,
        )
        cell = CellSpec(
            kind="body",
            plot=plot,
            row_slice=row_index,
            column_slice=column_index,
            xlim=(x_left, x_right),
            ylim=(y_bottom, y_top),
            width=x_right - x_left,
            height=y_top - y_bottom,
            geom=geom_name,
            table=data,
        )
        self.cells.append(cell)
        return plot

    def _fill(self, values: np.ndarray) -> np.ndarray:
        if self.source.numeric:
            return np.asarray(values, dtype=np.float64)
        levels = self.source.levels
        assert levels is not None
        out = np.empty(values.size, dtype=object)
        for index, code in enumerate(values.tolist()):
            if not math.isfinite(float(code)):
                out[index] = None
            else:
                out[index] = levels[int(code)]
        return out

    # -- 树 ---------------------------------------------------------------

    def _row_tree(self, index: int, width: float) -> Any:
        row_slice = self.row_slices[index]
        y_bottom, y_top = self._row_limits[index]
        body_bottom = float(self._row_bottoms[row_slice.stop - 1])
        body_top = float(self._row_tops[row_slice.start])
        x_right = float(self.layout.body[0])
        x_left = x_right - float(self.row_tree_width)
        segments = self._tree_segments(
            "row",
            index,
            xlim=(x_left, x_right),
            ylim=(y_bottom, y_top),
            body_low=body_bottom,
            body_high=body_top,
            slice_start=row_slice.start,
            slice_stop=row_slice.stop,
        )
        plot = _segment_plot(
            segments,
            xlim=(x_left, x_right),
            ylim=(y_bottom, y_top),
            colour=self.tree_colour,
            linewidth=self.tree_linewidth,
        )
        self.cells.append(
            CellSpec(
                kind="row_tree",
                plot=plot,
                row_slice=index,
                column_slice=None,
                xlim=(x_left, x_right),
                ylim=(y_bottom, y_top),
                width=width,
                height=y_top - y_bottom,
                table=segments,
            )
        )
        return plot

    def _column_tree(self, index: int, height: float) -> Any:
        column_slice = self.column_slices[index]
        x_left, x_right = self._column_limits[index]
        y_bottom = float(self.layout.body[3])
        y_top = y_bottom + float(self.column_tree_height)
        body_left = float(self._column_lefts[column_slice.start])
        body_right = float(self._column_rights[column_slice.stop - 1])
        segments = self._tree_segments(
            "column",
            index,
            xlim=(x_left, x_right),
            ylim=(y_bottom, y_top),
            body_low=body_left,
            body_high=body_right,
            slice_start=column_slice.start,
            slice_stop=column_slice.stop,
        )
        plot = _segment_plot(
            segments,
            xlim=(x_left, x_right),
            ylim=(y_bottom, y_top),
            colour=self.tree_colour,
            linewidth=self.tree_linewidth,
        )
        self.cells.append(
            CellSpec(
                kind="column_tree",
                plot=plot,
                row_slice=None,
                column_slice=index,
                xlim=(x_left, x_right),
                ylim=(y_bottom, y_top),
                width=x_right - x_left,
                height=height,
                table=segments,
            )
        )
        return plot

    def _tree_segments(
        self,
        axis: str,
        index: int,
        *,
        xlim: tuple[float, float],
        ylim: tuple[float, float],
        body_low: float,
        body_high: float,
        slice_start: int,
        slice_stop: int,
    ) -> Any | None:
        tree = self.row_tree if axis == "row" else self.column_tree
        assert tree is not None
        style = self.row_tree_style if axis == "row" else self.column_tree_style
        if style == "circular":
            if axis == "row":
                centre = (0.5 * (xlim[0] + xlim[1]), 0.5 * (body_low + body_high))
                cell_width = xlim[1] - xlim[0]
                cell_height = body_high - body_low
            else:
                centre = (0.5 * (body_low + body_high), 0.5 * (ylim[0] + ylim[1]))
                cell_width = body_high - body_low
                cell_height = ylim[1] - ylim[0]
            projected = _project_tree(
                tree,
                axis,
                "circular",
                cell_width=cell_width,
                cell_height=cell_height,
                centre=centre,
            )
            return _filter_by_leaf_span(projected, tree, slice_start, slice_stop)
        result = self.layout.row_tree if axis == "row" else self.layout.col_tree
        assert result is not None
        table = result.table
        if style == "diagonal":
            table = _project_tree(
                tree,
                axis,
                "diagonal",
                cell_width=self.layout.cell_width if axis == "column" else self.layout.cell_height,
                cell_height=self.layout.cell_height if axis == "row" else self.layout.cell_width,
                gaps=self.layout.gaps_row if axis == "row" else self.layout.gaps_col,
                gap_pt=self.gap_pt,
                origin=float(self.layout.body[3]) if axis == "row" else float(self.layout.body[0]),
                start=(
                    float(self.layout.body[0]) - float(self.row_tree_width)
                    if axis == "row"
                    else float(self.layout.body[3])
                ),
                extent=(
                    float(self.row_tree_width) if axis == "row" else float(self.column_tree_height)
                ),
            )
        return _filter_segments(table, axis, body_low, body_high)

    # -- 标签 / 标题 -------------------------------------------------------

    def _row_names(self, index: int, width: float) -> Any:
        row_slice = self.row_slices[index]
        y_bottom, y_top = self._row_limits[index]
        labels = self.layout.row_labels.table
        ordinals = np.arange(row_slice.start, row_slice.stop)
        y = labels.column("y").values[row_slice.start : row_slice.stop]
        text = labels.column("label").values[row_slice.start : row_slice.stop]
        horizontal = _is_horizontal(self.row_names_rot)
        if horizontal:
            if self.row_names_side == "right":
                x = np.full(text.size, DEFAULT_LABEL_PAD_PT)
                hjust = 0.0
            else:
                x = np.full(text.size, width - DEFAULT_LABEL_PAD_PT)
                hjust = 1.0
            vjust = 0.5
        else:
            x = np.full(text.size, 0.5 * width)
            hjust = 0.5
            vjust = 0.5
        data = to_column_table({"x": x, "y": y, "label": text, "ordinal": ordinals})
        plot = _text_panel(
            data,
            xlim=(0.0, width),
            ylim=(y_bottom, y_top),
            angle=self.row_names_rot,
            size=self.label_size,
            colour=self.row_names_colour,
            hjust=hjust,
            vjust=vjust,
        )
        self.cells.append(
            CellSpec(
                kind="row_names",
                plot=plot,
                row_slice=index,
                column_slice=None,
                xlim=(0.0, width),
                ylim=(y_bottom, y_top),
                width=width,
                height=y_top - y_bottom,
                table=data,
                angle=self.row_names_rot,
            )
        )
        return plot

    def _column_names(self, index: int, height: float) -> Any:
        column_slice = self.column_slices[index]
        x_left, x_right = self._column_limits[index]
        labels = self.layout.col_labels.table
        x = labels.column("x").values[column_slice.start : column_slice.stop]
        text = labels.column("label").values[column_slice.start : column_slice.stop]
        horizontal = _is_horizontal(self.column_names_rot)
        if horizontal:
            y = np.full(text.size, 0.5 * height)
            hjust = 0.5
            vjust = 0.5
        else:
            if self.column_names_side == "bottom":
                y = np.full(text.size, height - DEFAULT_LABEL_PAD_PT)
                hjust = 0.0
                vjust = 0.5
            else:
                y = np.full(text.size, DEFAULT_LABEL_PAD_PT)
                hjust = 1.0
                vjust = 0.5
        data = to_column_table({"x": x, "y": y, "label": text})
        plot = _text_panel(
            data,
            xlim=(x_left, x_right),
            ylim=(0.0, height),
            angle=self.column_names_rot,
            size=self.label_size,
            colour=self.column_names_colour,
            hjust=hjust,
            vjust=vjust,
        )
        self.cells.append(
            CellSpec(
                kind="column_names",
                plot=plot,
                row_slice=None,
                column_slice=index,
                xlim=(x_left, x_right),
                ylim=(0.0, height),
                width=x_right - x_left,
                height=height,
                table=data,
                angle=self.column_names_rot,
            )
        )
        return plot

    def _row_slice_title(self, index: int, width: float) -> Any:
        title = self.row_titles[index]
        row_slice = self.row_slices[index]
        y_bottom, y_top = self._row_limits[index]
        centre = 0.5 * (
            float(self._row_bottoms[row_slice.stop - 1]) + float(self._row_tops[row_slice.start])
        )
        data = to_column_table(
            {
                "x": [0.5 * width],
                "y": [centre],
                "label": [title],
            }
        )
        plot = _text_panel(
            data,
            xlim=(0.0, width),
            ylim=(y_bottom, y_top),
            angle=self.row_title_rot,
            size=self.title_size,
            colour=DEFAULT_INK,
            hjust=0.5,
            vjust=0.5,
        )
        self.cells.append(
            CellSpec(
                kind="row_slice_title",
                plot=plot,
                row_slice=index,
                column_slice=None,
                xlim=(0.0, width),
                ylim=(y_bottom, y_top),
                width=width,
                height=y_top - y_bottom,
                table=data,
                angle=self.row_title_rot,
            )
        )
        return plot

    def _column_slice_title(self, index: int, height: float) -> Any:
        title = self.column_titles[index]
        column_slice = self.column_slices[index]
        x_left, x_right = self._column_limits[index]
        centre = 0.5 * (
            float(self._column_lefts[column_slice.start])
            + float(self._column_rights[column_slice.stop - 1])
        )
        data = to_column_table(
            {
                "x": [centre],
                "y": [0.5 * height],
                "label": [title],
            }
        )
        plot = _text_panel(
            data,
            xlim=(x_left, x_right),
            ylim=(0.0, height),
            angle=self.column_title_rot,
            size=self.title_size,
            colour=DEFAULT_INK,
            hjust=0.5,
            vjust=0.5,
        )
        self.cells.append(
            CellSpec(
                kind="column_slice_title",
                plot=plot,
                row_slice=None,
                column_slice=index,
                xlim=(x_left, x_right),
                ylim=(0.0, height),
                width=x_right - x_left,
                height=height,
                table=data,
                angle=self.column_title_rot,
            )
        )
        return plot


def _prepare_track_specs(
    tracks: Sequence[AnnotationTrack],
    *,
    source: MatrixInput,
    row_order: Sequence[int],
    column_order: Sequence[int],
) -> dict[str, tuple[_TrackSpec, ...]]:
    """校验每一条轨道与主热图的轴位数量，并按显示序准备数据与 limits。"""
    grouped: dict[str, list[_TrackSpec]] = {"top": [], "bottom": [], "left": [], "right": []}
    for track in tracks:
        expected = source.nrow if track.axis == "row" else source.ncol
        if track.n is not None and track.n != expected:
            axis_name = "行" if track.axis == "row" else "列"
            raise HeatmapError(
                f"{track.type} 轨道有 {track.n} 个轴位，主热图有 {expected} {axis_name}"
            )
        order = row_order if track.axis == "row" else column_order
        display = reorder_track(track, order)
        grouped[track.side].append(
            _TrackSpec(
                track=track,
                display=display,
                value_limits=track_value_limits(track, display),
            )
        )
    return {side: tuple(specs) for side, specs in grouped.items()}


# ---------------------------------------------------------------------------
# 坐标辅助
# ---------------------------------------------------------------------------


def _axis_geometry(layout: HeatmapLayout, axis: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """每个显示位置的 (中心, 下/左边界, 上/右边界)，都从 tile 表归约。"""
    table = layout.tiles.table
    ord_values = np.asarray(
        table.column("ord_row" if axis == "row" else "ord_col").values,
        dtype=np.int64,
    )
    low_values = table.column("ymin" if axis == "row" else "xmin").values
    high_values = table.column("ymax" if axis == "row" else "xmax").values
    n = int(ord_values.max()) + 1
    low = np.full(n, np.inf, dtype=np.float64)
    high = np.full(n, -np.inf, dtype=np.float64)
    np.minimum.at(low, ord_values, low_values)
    np.maximum.at(high, ord_values, high_values)
    return 0.5 * (low + high), low, high


def _slice_limits(
    slices: Sequence[Slice],
    low: np.ndarray,
    high: np.ndarray,
    gap_pt: float,
    *,
    axis: str,
) -> list[tuple[float, float]]:
    limits: list[tuple[float, float]] = []
    for index, slice_ in enumerate(slices):
        gap_after = gap_pt if index < len(slices) - 1 else 0.0
        if axis == "row":
            # 行按显示序自上而下：low 是最下方边界，high 是最上方边界。
            bottom = float(low[slice_.stop - 1] - gap_after)
            top = float(high[slice_.start])
            limits.append((bottom, top))
        else:
            left = float(low[slice_.start])
            right = float(high[slice_.stop - 1] + gap_after)
            limits.append((left, right))
    return limits


def _filter_segments(
    table: Any,
    axis: str,
    low: float,
    high: float,
) -> Any:
    """把树段表裁到某一坐标轴区间（两端都在区间内才保留）。"""
    values = table.column("y" if axis == "row" else "x").values
    ends = table.column("yend" if axis == "row" else "xend").values
    epsilon = 1e-9
    mask = (values >= low - epsilon) & (values <= high + epsilon)
    mask &= (ends >= low - epsilon) & (ends <= high + epsilon)
    if not bool(mask.any()):
        return None
    columns = {name: np.asarray(table.column(name).values)[mask] for name in table.names}
    return assemble_table(columns)


def _filter_by_leaf_span(table: Any, tree: Tree, start: int, stop: int) -> Any | None:
    """圆形树按切片裁：只保留后代叶全落在 ``[start, stop)`` 里的节点段。"""
    n = tree.n_leaves
    if start == 0 and stop == n:
        return table
    low = np.empty(tree.n_nodes, dtype=np.int64)
    high = np.empty(tree.n_nodes, dtype=np.int64)
    low[:n] = np.arange(n)
    high[:n] = np.arange(n)
    for node in range(n, tree.n_nodes):
        left, right = (int(value) for value in tree.children[node])
        low[node] = min(low[left], low[right])
        high[node] = max(high[left], high[right])
    node_values = np.asarray(table.column("node").values, dtype=np.int64)
    child_values = np.asarray(table.column("child").values, dtype=np.int64)
    mask = (low[node_values] >= start) & (high[node_values] < stop)
    child_nodes = child_values >= 0
    mask[child_nodes] &= (low[child_values[child_nodes]] >= start) & (
        high[child_values[child_nodes]] < stop
    )
    if not bool(mask.any()):
        return None
    columns = {name: np.asarray(table.column(name).values)[mask] for name in table.names}
    return assemble_table(columns)


def _project_tree(
    tree: Tree,
    axis: str,
    projection: str,
    *,
    cell_width: float,
    cell_height: float,
    centre: tuple[float, float] | None = None,
    gaps: Sequence[int] = (),
    gap_pt: float = 0.0,
    origin: float = 0.0,
    start: float = 0.0,
    extent: float = 0.0,
) -> Any:
    """`layout/tree.py` 的投影 → 热图版面坐标（矩形 / 斜向 / 圆形）。"""
    result = tree_layout(tree, projection=projection)  # type: ignore[arg-type]
    table = result.table
    x = table.column("x").values
    y = table.column("y").values
    xend = table.column("xend").values
    yend = table.column("yend").values
    n = tree.n_leaves
    if projection == "circular":
        assert centre is not None
        scale = 0.5 * min(cell_width, cell_height)
        mapped_x = centre[0] + x * scale
        mapped_y = centre[1] + y * scale
        mapped_xend = centre[0] + xend * scale
        mapped_yend = centre[1] + yend * scale
    else:
        height_max = float(np.max(tree.height))
        scale = 0.0 if height_max <= 0.0 else extent / (height_max * TREE_HEIGHT_HEADROOM)
        if axis == "row":
            mapped_x = start + extent - y * scale
            mapped_xend = start + extent - yend * scale
            mapped_y = origin - _offset_at(x * n, cell_width, gaps, gap_pt)
            mapped_yend = origin - _offset_at(xend * n, cell_width, gaps, gap_pt)
        else:
            mapped_x = origin + _offset_at(x * n, cell_width, gaps, gap_pt)
            mapped_xend = origin + _offset_at(xend * n, cell_width, gaps, gap_pt)
            mapped_y = start + y * scale
            mapped_yend = start + yend * scale
    columns = {
        "node": table.column("node").values,
        "child": table.column("child").values,
        "kind": table.column("kind").values,
        "x": mapped_x,
        "y": mapped_y,
        "xend": mapped_xend,
        "yend": mapped_yend,
        "height": table.column("height").values,
        "heightend": table.column("heightend").values,
    }
    return assemble_table(columns)


def _offset_at(values: Any, cell: float, gaps: Sequence[int], gap_pt: float) -> np.ndarray:
    """与 `ggcore.layout.heatmap._offset_at` 同式：``m·cell + gap·#{g < m}``。"""
    array = np.asarray(values, dtype=np.float64)
    if not gaps:
        return array * cell
    edges = np.asarray(gaps, dtype=np.float64)
    return array * cell + gap_pt * np.sum(array[..., None] > edges, axis=-1)


# ---------------------------------------------------------------------------
# 图层辅助
# ---------------------------------------------------------------------------


def _finish_panel(
    plot: Any,
    *,
    xlim: tuple[float, float],
    ylim: tuple[float, float],
    legend: LegendPlan,
) -> Any:
    plot = plot + coord_cartesian(xlim=xlim, ylim=ylim, expand=(0.0, 0.0))
    plot = plot + theme_void() + theme(**{"plot.margin": margin(0, 0, 0, 0)})
    return apply_panel_legend(plot, legend)


def _segment_plot(
    table: Any | None,
    *,
    xlim: tuple[float, float],
    ylim: tuple[float, float],
    colour: str,
    linewidth: float,
) -> Any:
    plot = ggplot()
    if table is not None and table.nrows:
        plot = plot + geom_segment(
            data=table,
            mapping=aes(x="x", y="y", xend="xend", yend="yend"),
            colour=colour,
            linewidth=linewidth,
            lineend="round",
        )
    return _bare_panel(plot, xlim=xlim, ylim=ylim)


def _text_panel(
    data: Any,
    *,
    xlim: tuple[float, float],
    ylim: tuple[float, float],
    angle: float,
    size: float,
    colour: str,
    hjust: float,
    vjust: float,
) -> Any:
    plot = ggplot() + geom_text(
        data=data,
        mapping=aes(x="x", y="y", label="label"),
        angle=angle,
        size=size,
        colour=colour,
        hjust=hjust,
        vjust=vjust,
        **{"size.unit": "pt"},
    )
    return _bare_panel(plot, xlim=xlim, ylim=ylim)


def _bare_panel(plot: Any, *, xlim: tuple[float, float], ylim: tuple[float, float]) -> Any:
    return (
        plot
        + coord_cartesian(xlim=xlim, ylim=ylim, expand=(0.0, 0.0))
        + theme_void()
        + theme(**{"plot.margin": margin(0, 0, 0, 0), "legend.position": "none"})
    )


def _text_strip(text: str, *, angle: float, size: float, colour: str) -> Any:
    data = to_column_table({"x": [0.5], "y": [0.5], "label": [text]})
    return _text_panel(
        data,
        xlim=(0.0, 1.0),
        ylim=(0.0, 1.0),
        angle=angle,
        size=size,
        colour=colour,
        hjust=0.5,
        vjust=0.5,
    )


def _border_segments(
    *,
    x_left: float,
    x_right: float,
    y_bottom: float,
    y_top: float,
    colour: str,
    linewidth: float,
) -> Any:
    xmin, xmax = x_left, x_right
    ymin, ymax = y_bottom, y_top
    data = to_column_table(
        {
            "x": [xmin, xmax, xmin, xmin],
            "y": [ymin, ymin, ymax, ymin],
            "xend": [xmax, xmax, xmax, xmin],
            "yend": [ymin, ymax, ymax, ymax],
        }
    )
    return geom_segment(
        data=data,
        mapping=aes(x="x", y="y", xend="xend", yend="yend"),
        colour=colour,
        linewidth=linewidth,
        lineend="square",
    )


def _spacer() -> Any:
    from ggcore.composition import plot_spacer

    return plot_spacer()


def _wrap(
    plots: Sequence[Any],
    *,
    ncol: int | None = None,
    nrow: int | None = None,
    byrow: bool = False,
    widths: Sequence[float] | None = None,
    heights: Sequence[float] | None = None,
) -> Any:
    from ggcore.composition import wrap_plots

    return wrap_plots(
        list(plots),
        ncol=ncol,
        nrow=nrow,
        byrow=byrow,
        widths=widths,
        heights=heights,
        guides="collect",
    )


# ---------------------------------------------------------------------------
# 文字尺寸估算
# ---------------------------------------------------------------------------


def _is_horizontal(angle: float) -> bool:
    return abs(math.fmod(float(angle), 180.0)) < 1e-9


def _row_title_thickness(titles: Sequence[str], angle: float, size: float) -> float:
    """行标题条带的宽度（pt）：水平文字看长度，竖排看字高。"""
    longest = max((len(title) for title in titles), default=0)
    if _is_horizontal(angle):
        return max(
            DEFAULT_LABEL_PAD_PT * 2 + longest * size * _CHAR_WIDTH,
            size * 1.4,
        )
    return size * 1.4 + DEFAULT_LABEL_PAD_PT * 2


def _column_title_thickness(titles: Sequence[str], angle: float, size: float) -> float:
    """列标题条带的高度（pt）：水平文字看字高，竖排看长度。"""
    longest = max((len(title) for title in titles), default=0)
    if _is_horizontal(angle):
        return size * 1.4 + DEFAULT_LABEL_PAD_PT * 2
    return max(
        DEFAULT_LABEL_PAD_PT * 2 + longest * size * _CHAR_WIDTH,
        size * 1.4,
    )


def _text_title(value: str, name: str) -> str:
    if isinstance(value, (str, bytes)):
        return str(value)
    raise HeatmapError(f"{name} 必须是字符串，收到 {type(value).__name__}")
