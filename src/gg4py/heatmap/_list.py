"""多热图拼接与行对齐（stage 4 · SIL-1425）。

本模块把多张 :func:`ggheatmap` 产物拼成一个标准 :class:`ggcore.composition.Patchwork`，
只做**拼版 / 顺序 / 权重**，不新增图层、不改 IR / 渲染器 / 注册表：

- **横向拼接（`direction="horizontal"`）**：各热图保留自己的行侧条带（行树 / 行标签 /
  左右注释），共享一张**行框架**——同一套行槽位（列切片标题 / 列树 / 顶部注释 /
  本体切片 / 底部注释）按最大权重合并，缺的槽位补 spacer。于是各热图的本体落在同一
  组拼版行上：行顺序一致时逐行对齐（共享 y limits），行数不同时面板上下沿对齐。
- **纵向拼接（`direction="vertical"`）**：对列框架做同样的事，各热图保留自己的列侧
  条带，本体落在同一组拼版列上。
- **只拼注释（所有位置参数都是 :class:`AnnotationTrack`）**：直接复用 §5.5.4 的载体
  ——`track.plot` 的轴位索引坐标 + `size_pt`：列轨道用 ``wrap_plots(..., ncol=1,
  heights=[size_pt, ...])`` 纵向堆叠，行轨道用 ``nrow=1, widths=[size_pt, ...]``
  横向并排，`guides="collect"` 收集图例。
- **组件尺寸权重**：省略 `widths` / `heights` 时，行 / 列标签槽位的宽度 / 高度用
  `ggcore.axis.text_width_cm()` + `ggcore.metrics.fallback.default_metrics()`（仓库
  现有 ggshape 文本度量兜底表，CPython / Pyodide 同源）实测，其余槽位沿用
  `ggcore.layout.heatmap` 给出的 pt 权重。

口径与稳定参数表见 `docs/notes/heatmap.md` §5.6。
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from ggcore.axis import text_width_cm
from ggcore.composition import (
    ComposeError,
    Patchwork,
    plot_spacer,
    set_guide_area,
    set_guide_layout,
    wrap_plots,
)
from ggcore.metrics.fallback import default_metrics
from ggcore.plot import ggplot
from ggcore.theme import theme as theme_spec

from ._annotations import AnnotationTrack
from ._errors import HeatmapError
from ._matrix import resolve_order
from ._single import GridSlot, PreparedHeatmap, rebuild_heatmap

__all__ = ["MergedSlot", "PreparedHeatmapList", "build_heatmap_list"]

_DIRECTIONS = ("horizontal", "vertical")
_GUIDE_MODES = ("auto", "collect", "keep")
_GUIDE_AREAS = (
    "top-right",
    "top-left",
    "bottom-right",
    "bottom-left",
    "right",
    "left",
    "bottom",
    "top",
)
_GUIDE_LAYOUT_KEYS = frozenset(
    {
        "legend_ncol",
        "legend_byrow",
        "legend_title_position",
        "legend_direction",
        "legend_keywidth",
        "legend_keyheight",
        "legend_spacing_x",
        "legend_spacing_y",
        "guides_ncol",
        "guides_byrow",
        "guides_direction",
    }
)
_GUIDE_KEYS = frozenset({"mode", "area", "layout", *_GUIDE_LAYOUT_KEYS})
#: cm → pt（与 `ggcore.units` 的 72 pt/in 同口径）。
_PT_PER_CM = 72.0 / 2.54
#: 标签留白（pt），与 `_single.DEFAULT_LABEL_PAD_PT` 一致。
_LABEL_PAD_PT = 3.0

#: 合并共享框架时的稳定槽位顺序：`(类别, ordinal 方向)`。
_ROW_CATEGORIES: Mapping[str, tuple[int, bool]] = {
    "column_slice_title": (0, False),
    "column_tree": (1, False),
    "column_names_top": (2, False),
    "annotation_top": (3, True),  # 声明序 inner=0；视觉上由外向内 = ordinal 降序
    "body": (4, False),
    "annotation_bottom": (5, False),
    "column_names_bottom": (6, False),
}
_COLUMN_CATEGORIES: Mapping[str, tuple[int, bool]] = {
    "row_slice_title": (0, False),
    "row_tree": (1, False),
    "row_names_left": (2, False),
    "annotation_left": (3, True),
    "body": (4, False),
    "annotation_right": (5, False),
    "row_names_right": (6, False),
}

#: 用文本度量覆盖权重的标签槽位。
_ROW_LABEL_KEYS = frozenset({"row_names_left", "row_names_right"})
_COLUMN_LABEL_KEYS = frozenset({"column_names_top", "column_names_bottom"})


@dataclass(frozen=True, slots=True)
class MergedSlot:
    """合并后拼版网格的一列 / 一行（测试与审计核对几何用）。"""

    key: tuple[str, int]
    weight: float
    source: int | None = None  # 横向是热图下标；纵向是热图下标；共享框架为 None


@dataclass(frozen=True, slots=True)
class PreparedHeatmapList:
    """`ggheatmap_list()` 一次调用的全部产物（图 + 拼版配方）。"""

    plot: Any
    direction: str
    kind: str  # "heatmaps" | "annotations"
    items: tuple[Any, ...]
    aligned: bool
    shared_order: tuple[str, ...] | None
    rows: tuple[MergedSlot, ...]
    columns: tuple[MergedSlot, ...]
    body_rows: int = 0
    body_columns: int = 0
    prepared: tuple[PreparedHeatmap, ...] = ()
    body_cells: tuple[tuple[Any, ...], ...] = ()


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------


def build_heatmap_list(
    *items: Any,
    direction: str = "horizontal",
    align_rows: bool = True,
    widths: Any = None,
    heights: Any = None,
    guides: str | Mapping[str, Any] | None = None,
    row_order: Any = None,
    column_order: Any = None,
    **kwargs: Any,
) -> PreparedHeatmapList:
    """实现 `ggheatmap_list()`（stage 4 · SIL-1425；stage 5 扩展 guides 选项）。"""
    if kwargs:
        names = ", ".join(sorted(kwargs))
        raise HeatmapError(f"ggheatmap_list() 不认识的参数：{names}")
    if direction not in _DIRECTIONS:
        raise HeatmapError(f"direction 只能是 'horizontal' / 'vertical'，收到 {direction!r}")
    if not isinstance(align_rows, bool):
        raise HeatmapError(f"align_rows 必须是 bool，收到 {align_rows!r}")
    resolved_guides, area, guide_layout = _parse_guides(guides)
    if not items:
        raise HeatmapError("ggheatmap_list() 至少需要一张热图或一条注释轨道")

    if all(isinstance(item, AnnotationTrack) for item in items):
        result = _build_annotation_list(
            items,
            direction=direction,
            widths=widths,
            heights=heights,
            guides=resolved_guides,
            row_order=row_order,
            column_order=column_order,
        )
    elif any(isinstance(item, AnnotationTrack) for item in items):
        raise HeatmapError(
            "ggheatmap_list() 不能把注释轨道与热图混在同一列表里："
            "只拼注释时全部位置参数都必须是 AnnotationTrack；挂到主热图上用 "
            "ggheatmap(annotation=...)"
        )
    else:
        prepared = tuple(_resolve_prepared(item) for item in items)
        if align_rows:
            aligned, shared = _align_prepared(
                prepared,
                direction=direction,
                row_order=row_order,
                column_order=column_order,
            )
            result = _merge_aligned(
                aligned,
                direction=direction,
                widths=widths,
                heights=heights,
                guides=resolved_guides,
                shared_order=shared,
            )
        else:
            if row_order is not None or column_order is not None:
                raise HeatmapError(
                    "align_rows=False 时不做顺序统一，不接受 row_order / column_order；"
                    "需要统一顺序请用 align_rows=True"
                )
            result = _merge_opaque(
                prepared,
                direction=direction,
                widths=widths,
                heights=heights,
                guides=resolved_guides,
            )
        plot = _apply_merged_legend_theme(result.plot, prepared)
        result = replace(result, plot=plot)
    if area is not None or guide_layout:
        plot = _apply_guide_controls(result.plot, area=area, layout=guide_layout)
        result = replace(result, plot=plot)
    return result


def _parse_guides(
    value: Any,
) -> tuple[str, str | None, dict[str, Any]]:
    """`guides=` → (模式, guide_area 方位, set_guide_layout 参数)。

    `guides` 既可以是 stage 4 的 ``None`` / ``"auto"`` / ``"collect"`` /
    ``"keep"``，也可以是选项 dict（``mode`` / ``area`` / ``layout`` 与
    `set_guide_layout()` 的 ``guides_*`` / ``legend_*`` 键）。紫外层只做
    **组合层**设置：`area` 走 `set_guide_area()`，`layout` 走
    `set_guide_layout()`，不新造图例布局模型。
    """
    if value is None:
        return "collect", None, {}
    if isinstance(value, str):
        if value not in _GUIDE_MODES:
            raise HeatmapError(
                "guides 只能是 None / 'auto' / 'collect' / 'keep' 或选项 dict，收到 " + repr(value)
            )
        return value, None, {}
    if not isinstance(value, Mapping):
        raise HeatmapError(
            "guides 只能是 None / 'auto' / 'collect' / 'keep' 或选项 dict，收到 "
            + type(value).__name__
        )
    unknown = set(value) - _GUIDE_KEYS
    if unknown:
        raise HeatmapError("guides 选项不认识：" + ", ".join(sorted(str(item) for item in unknown)))
    mode = value.get("mode", "collect")
    if mode not in _GUIDE_MODES:
        raise HeatmapError("guides['mode'] 只能是 'auto' / 'collect' / 'keep'，收到 " + repr(mode))
    area = value.get("area")
    if area is not None:
        if not isinstance(area, str) or area not in _GUIDE_AREAS:
            raise HeatmapError(
                "guides['area'] 只能是 " + " / ".join(_GUIDE_AREAS) + f"，收到 {area!r}"
            )
        if mode != "collect":
            raise HeatmapError("guides['area'] 需要 guides='collect'（或 mode='collect'）")
    layout: dict[str, Any] = {}
    nested = value.get("layout")
    if nested is not None:
        if not isinstance(nested, Mapping):
            raise HeatmapError("guides['layout'] 必须是 dict")
        extra = set(nested) - _GUIDE_LAYOUT_KEYS
        if extra:
            raise HeatmapError(
                "guides['layout'] 不认识：" + ", ".join(sorted(str(item) for item in extra))
            )
        layout.update(nested)
    for key in _GUIDE_LAYOUT_KEYS:
        if key in value:
            layout[key] = value[key]
    return mode, area, layout


def _apply_guide_controls(
    plot: Any,
    *,
    area: str | None,
    layout: Mapping[str, Any],
) -> Any:
    try:
        if layout:
            plot = set_guide_layout(plot, **dict(layout))
        if area is not None:
            plot = set_guide_area(plot, area)
    except ComposeError as exc:
        raise HeatmapError(f"ggheatmap_list(guides=...) 的组合层图例设置无效：{exc}") from exc
    return plot


def _apply_merged_legend_theme(plot: Any, prepared: Sequence[PreparedHeatmap]) -> Any:
    """把各热图共同的图例方位带到合并后的顶层组合（收集后的 guide-box 读它）。"""
    positions = {prepared_item.legend_position for prepared_item in prepared}
    if len(positions) != 1:
        return plot
    position = next(iter(positions))
    if position == "right":
        return plot
    return plot + theme_spec(**{"legend.position": position})


# ---------------------------------------------------------------------------
# 输入解析
# ---------------------------------------------------------------------------


def _resolve_prepared(item: Any) -> PreparedHeatmap:
    if isinstance(item, PreparedHeatmap):
        return item
    if isinstance(item, (ggplot, Patchwork)):
        prepared = getattr(item, "_ggheatmap_prepared", None)
        if isinstance(prepared, PreparedHeatmap):
            return prepared
    raise HeatmapError(
        "ggheatmap_list() 只接受 ggheatmap() 直接返回的 ggplot / Patchwork"
        "（或 gg4py.heatmap._single.PreparedHeatmap）；对象经 `+` / `|` / `/` "
        "修改后不再携带拼版配方，请直接传入 ggheatmap() 的返回值"
    )


def _resolve_weights(
    value: Any,
    count: int,
    name: str,
) -> tuple[float, ...] | None:
    if value is None:
        return None
    if isinstance(value, (str, bytes)):
        raise HeatmapError(f"{name} 必须是数值序列，收到 {value!r}")
    try:
        values = list(value)
    except TypeError as exc:
        raise HeatmapError(f"{name} 必须是长度为 {count} 的数值序列，收到 {value!r}") from exc
    if len(values) != count:
        raise HeatmapError(f"{name} 的长度必须等于列表项数 {count}，收到 {len(values)}")
    out: list[float] = []
    for raw in values:
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            raise HeatmapError(f"{name} 只能包含数值，收到 {raw!r}")
        number = float(raw)
        if not math.isfinite(number) or number <= 0:
            raise HeatmapError(f"{name} 必须是正的有限数值，收到 {raw!r}")
        out.append(number)
    return tuple(out)


def _reject_irrelevant_weights(
    direction: str,
    widths: Any,
    heights: Any,
    *,
    annotation_axis: str | None = None,
) -> None:
    if annotation_axis is not None:
        wants = "heights" if annotation_axis == "column" else "widths"
        other = "widths" if wants == "heights" else "heights"
        if (heights if other == "heights" else widths) is not None:
            raise HeatmapError(
                f"只拼注释（axis={annotation_axis!r}）时只接受 {wants}（轨道厚度权重）；"
                f"不接受 {other}"
            )
        return
    if direction == "horizontal" and heights is not None:
        raise HeatmapError(
            "direction='horizontal' 时只接受 widths（各热图横向权重），不接受 heights"
        )
    if direction == "vertical" and widths is not None:
        raise HeatmapError("direction='vertical' 时只接受 heights（各热图纵向权重），不接受 widths")


# ---------------------------------------------------------------------------
# 只拼注释
# ---------------------------------------------------------------------------


def _build_annotation_list(
    items: Sequence[AnnotationTrack],
    *,
    direction: str,
    widths: Any,
    heights: Any,
    guides: str,
    row_order: Any,
    column_order: Any,
) -> PreparedHeatmapList:
    if row_order is not None or column_order is not None:
        raise HeatmapError(
            "只拼注释时轨道已按轴位索引对齐，不接受 row_order / column_order；"
            "要按主热图显示序重排请挂到 ggheatmap(annotation=...)"
        )
    axes = {track.axis for track in items}
    if len(axes) != 1:
        raise HeatmapError(
            "只拼注释时所有轨道的 side / axis 必须相同（列轨道 top/bottom 或行轨道 left/right），"
            f"收到 {sorted(axes)}"
        )
    axis = next(iter(axes))
    counts = {track.n for track in items if track.n is not None}
    if len(counts) > 1:
        raise HeatmapError(
            "只拼注释时所有轨道的轴位数 n 必须相同，收到 "
            + ", ".join(str(v) for v in sorted(counts))
        )
    _reject_irrelevant_weights(direction, widths, heights, annotation_axis=axis)
    tracks = tuple(items)
    plots = [track.plot for track in tracks]
    if axis == "column":
        weights = _resolve_weights(heights, len(tracks), "heights") or tuple(
            float(track.size_pt) for track in tracks
        )
        plot = wrap_plots(plots, ncol=1, heights=list(weights), guides=guides)
        rows = tuple(
            MergedSlot(("track", index), weight, source=index)
            for index, weight in enumerate(weights)
        )
        n = next(iter(counts), 0)
        columns = (MergedSlot(("axis_column", 0), float(max(n, 1)), source=None),)
        body_rows, body_columns = 0, 0
    else:
        weights = _resolve_weights(widths, len(tracks), "widths") or tuple(
            float(track.size_pt) for track in tracks
        )
        plot = wrap_plots(plots, nrow=1, widths=list(weights), guides=guides)
        columns = tuple(
            MergedSlot(("track", index), weight, source=index)
            for index, weight in enumerate(weights)
        )
        n = next(iter(counts), 0)
        rows = (MergedSlot(("axis_row", 0), float(max(n, 1)), source=None),)
        body_rows, body_columns = 0, 0
    positions = {
        track.legend_plan.position
        for track in tracks
        if track.legend_plan is not None and track.legend_plan.enabled
    }
    if len(positions) == 1:
        position = next(iter(positions))
        if position != "right":
            plot = plot + theme_spec(**{"legend.position": position})
    return PreparedHeatmapList(
        plot=plot,
        direction="vertical" if axis == "column" else "horizontal",
        kind="annotations",
        items=tracks,
        aligned=True,
        shared_order=None,
        rows=rows,
        columns=columns,
        body_rows=body_rows,
        body_columns=body_columns,
    )


# ---------------------------------------------------------------------------
# 顺序 / 尺寸统一（align_rows=True）
# ---------------------------------------------------------------------------


def _body_height(prepared: PreparedHeatmap) -> float:
    body = prepared.layout.body
    return float(body[3] - body[1])


def _body_width(prepared: PreparedHeatmap) -> float:
    body = prepared.layout.body
    return float(body[2] - body[0])


def _displayed_labels(prepared: PreparedHeatmap, axis: str) -> tuple[str, ...]:
    if axis == "row":
        labels = prepared.source.row_labels
        return tuple(labels[index] for index in prepared.row_order)
    labels = prepared.source.column_labels
    return tuple(labels[index] for index in prepared.column_order)


def _shared_axis(direction: str) -> str:
    return "row" if direction == "horizontal" else "column"


def _align_prepared(
    prepared: tuple[PreparedHeatmap, ...],
    *,
    direction: str,
    row_order: Any,
    column_order: Any,
) -> tuple[tuple[PreparedHeatmap, ...], tuple[str, ...] | None]:
    axis = _shared_axis(direction)
    if direction == "horizontal":
        if column_order is not None:
            raise HeatmapError(
                "direction='horizontal' 时共享轴是行，请用 row_order（不接受 column_order）"
            )
        explicit = row_order
    else:
        if row_order is not None:
            raise HeatmapError(
                "direction='vertical' 时共享轴是列，请用 column_order（不接受 row_order）"
            )
        explicit = column_order

    source_labels = [
        prepared_item.source.row_labels if axis == "row" else prepared_item.source.column_labels
        for prepared_item in prepared
    ]
    canonical = tuple(source_labels[0])
    compatible = all(tuple(labels) == canonical for labels in source_labels)
    if explicit is not None and not compatible:
        raise HeatmapError(
            f"各热图的 {axis} 标签不一致，无法应用共享 {axis}_order；请先让各热图使用同一组行列标签"
        )
    shared: tuple[str, ...] | None = None
    if compatible:
        if explicit is not None:
            indices = resolve_order(explicit, canonical, axis)
            assert indices is not None
            shared = tuple(canonical[index] for index in indices)
        else:
            shared = _displayed_labels(prepared[0], axis)

    rebuilt = list(prepared)
    # 1) 统一共享轴顺序：需要重排的热图用显式 order 重建，并去掉自己的树
    #    （显式 order 与树冲突；第一张保持原顺序时保留自己的树）。
    if compatible and shared is not None:
        for index, prepared_item in enumerate(prepared):
            if _displayed_labels(prepared_item, axis) == shared:
                continue
            if axis == "row":
                overrides = {"row_order": list(shared), "cluster_rows": False}
            else:
                overrides = {"column_order": list(shared), "cluster_columns": False}
            rebuilt[index] = _rebuild_or_raise(prepared_item, overrides)

    # 1b) 共享轴上各热图的切片结构必须一致：否则本体网格的行 / 列对不上，
    #     逐行对齐无从谈起（不同 nrow / ncol 时切片数相同即可，按面板对齐）。
    slice_lists = [(item.row_slices if axis == "row" else item.column_slices) for item in rebuilt]
    if len({len(slices) for slices in slice_lists}) > 1:
        raise HeatmapError(
            f"ggheatmap_list(align_rows=True) 要求各热图在共享轴（{axis}）上的切片数一致；"
            "当前切片数不同，请统一 row_split / column_split，或改用 align_rows=False"
        )
    if compatible:
        signatures = {tuple((s.start, s.stop) for s in slices) for slices in slice_lists}
        if len(signatures) > 1:
            raise HeatmapError(
                f"ggheatmap_list(align_rows=True) 要求各热图在共享轴（{axis}）上的切片结构"
                "（start / stop）一致，才能逐行 / 逐列对齐；当前 row_split / column_split "
                "不同，请统一后重试，或改用 align_rows=False"
            )

    # 2) 统一共享轴上的本体尺寸：行数 / 列数相同时让 y / x limits 逐位一致，
    #    从而逐行 / 逐列对齐。不同行数 / 列数只做面板上下沿 / 左右沿对齐
    #    （合并框架里本体槽位取最大权重）。
    dims = {
        prepared_item.source.nrow if axis == "row" else prepared_item.source.ncol
        for prepared_item in rebuilt
    }
    if len(dims) == 1:
        if axis == "row":
            target = max(_body_height(item) for item in rebuilt)
            for index, prepared_item in enumerate(rebuilt):
                if abs(_body_height(prepared_item) - target) > 1e-9:
                    rebuilt[index] = _rebuild_or_raise(prepared_item, {"height": target})
        else:
            target = max(_body_width(item) for item in rebuilt)
            for index, prepared_item in enumerate(rebuilt):
                if abs(_body_width(prepared_item) - target) > 1e-9:
                    rebuilt[index] = _rebuild_or_raise(prepared_item, {"width": target})
    return tuple(rebuilt), shared


def _rebuild_or_raise(prepared: PreparedHeatmap, overrides: Mapping[str, Any]) -> PreparedHeatmap:
    try:
        return rebuild_heatmap(prepared, **overrides)
    except HeatmapError as exc:
        raise HeatmapError(
            "ggheatmap_list() 对齐时重建热图失败（例如带基于树的切分 k/h 的热图"
            f"无法按共享顺序重排）：{exc}"
        ) from exc


# ---------------------------------------------------------------------------
# 权重估算（ggshape 文本度量）
# ---------------------------------------------------------------------------


def _text_width_pt(text: str, size_pt: float) -> float:
    """一段文字宽（pt）：走仓库现有 ggshape 文本度量兜底表（两端同源）。"""
    return float(text_width_cm(str(text), float(size_pt), default_metrics())) * _PT_PER_CM


def _is_horizontal_angle(angle: float) -> bool:
    return abs(math.fmod(float(angle), 180.0)) < 1e-9


def _estimate_row_names_extent(prepared: PreparedHeatmap) -> float:
    if prepared.row_names_width is not None:
        return float(prepared.row_names_width)
    labels = prepared.source.row_labels
    widest = max((_text_width_pt(label, prepared.label_size) for label in labels), default=0.0)
    if _is_horizontal_angle(prepared.row_names_rot):
        return max(_LABEL_PAD_PT * 2 + widest, prepared.label_size * 1.4)
    return prepared.label_size * 1.4 + _LABEL_PAD_PT * 2


def _estimate_column_names_extent(prepared: PreparedHeatmap) -> float:
    if prepared.column_names_height is not None:
        return float(prepared.column_names_height)
    labels = prepared.source.column_labels
    widest = max((_text_width_pt(label, prepared.label_size) for label in labels), default=0.0)
    if _is_horizontal_angle(prepared.column_names_rot):
        return prepared.label_size * 1.4 + _LABEL_PAD_PT * 2
    return max(_LABEL_PAD_PT * 2 + widest, prepared.label_size * 1.4)


def _slot_weight(prepared: PreparedHeatmap, slot: GridSlot, axis: str) -> float:
    kind = slot.kind
    if axis == "column" and kind == "row_names":
        return _estimate_row_names_extent(prepared)
    if axis == "row" and kind == "column_names":
        return _estimate_column_names_extent(prepared)
    return float(slot.weight)


def _scaled_column_weights(
    prepared: PreparedHeatmap,
    target_width: float | None,
) -> list[GridSlot]:
    raw = [
        GridSlot(
            key=slot.key,
            kind=slot.kind,
            weight=_slot_weight(prepared, slot, "column"),
        )
        for slot in prepared.grid_columns
    ]
    total = sum(slot.weight for slot in raw) or 1.0
    factor = 1.0 if target_width is None else float(target_width) / total
    return [GridSlot(slot.key, slot.kind, slot.weight * factor, slot.slice_index) for slot in raw]


def _scaled_row_weights(
    prepared: PreparedHeatmap,
    target_height: float | None,
) -> list[GridSlot]:
    raw = [
        GridSlot(
            key=slot.key,
            kind=slot.kind,
            weight=_slot_weight(prepared, slot, "row"),
        )
        for slot in prepared.grid_rows
    ]
    total = sum(slot.weight for slot in raw) or 1.0
    factor = 1.0 if target_height is None else float(target_height) / total
    return [GridSlot(slot.key, slot.kind, slot.weight * factor, slot.slice_index) for slot in raw]


# ---------------------------------------------------------------------------
# 合并共享框架（align_rows=True）
# ---------------------------------------------------------------------------


def _category_order(
    key: tuple[str, int],
    categories: Mapping[str, tuple[int, bool]],
) -> tuple[int, int]:
    kind, ordinal = key
    rank, descending = categories.get(kind, (99, False))
    return (rank, -ordinal if descending else ordinal)


def _merge_shared_slots(
    per_prepared: Sequence[Sequence[GridSlot]],
    categories: Mapping[str, tuple[int, bool]],
) -> tuple[list[tuple[str, int]], list[float]]:
    """合并共享框架的槽位：键取并集，顺序按类别，权重取各热图最大值。"""
    keys: set[tuple[str, int]] = set()
    weights: dict[tuple[str, int], float] = {}
    for slots in per_prepared:
        for slot in slots:
            keys.add(slot.key)
            weights[slot.key] = max(weights.get(slot.key, 0.0), float(slot.weight))
    ordered = sorted(keys, key=lambda key: _category_order(key, categories))
    return ordered, [weights[key] for key in ordered]


def _merge_aligned(
    prepared: tuple[PreparedHeatmap, ...],
    *,
    direction: str,
    widths: Any,
    heights: Any,
    guides: str,
    shared_order: tuple[str, ...] | None,
) -> PreparedHeatmapList:
    for prepared_item in prepared:
        if prepared_item.has_title_strips:
            raise HeatmapError(
                "ggheatmap_list(align_rows=True) 按拼版网格合并各热图，stage 4 不支持带总体 "
                "row_title / column_title 条带的热图（条带在各图网格之外）；"
                "请去掉 row_title / column_title，或用 align_rows=False 做不合并框架的拼接"
            )
    _reject_irrelevant_weights(direction, widths, heights)
    count = len(prepared)
    if direction == "horizontal":
        target_widths = _resolve_weights(widths, count, "widths")
        columns: list[MergedSlot] = []
        for index, prepared_item in enumerate(prepared):
            slots = _scaled_column_weights(
                prepared_item,
                None if target_widths is None else target_widths[index],
            )
            for slot in slots:
                columns.append(MergedSlot(slot.key, float(slot.weight), source=index))
        row_specs = [
            _scaled_row_weights(
                prepared_item,
                None,
            )
            for prepared_item in prepared
        ]
        row_keys, row_weights = _merge_shared_slots(row_specs, _ROW_CATEGORIES)
        row_maps = [
            {slot.key: slot_index for slot_index, slot in enumerate(specs)} for specs in row_specs
        ]
        grid_plots: list[Any] = []
        for row_key in row_keys:
            for index, prepared_item in enumerate(prepared):
                source_row = row_maps[index].get(row_key)
                if source_row is None:
                    for _ in prepared_item.grid_columns:
                        grid_plots.append(plot_spacer())
                    continue
                source_cells = prepared_item.grid_cells[source_row]
                for column_plot in source_cells:
                    grid_plots.append(column_plot)
        plot = wrap_plots(
            grid_plots,
            ncol=len(columns),
            nrow=len(row_keys),
            byrow=True,
            widths=[slot.weight for slot in columns],
            heights=row_weights,
            guides=guides,
        )
        body_rows = sum(1 for key in row_keys if key[0] == "body")
        body_columns = sum(1 for slot in columns if slot.key[0] == "body")
        rows = tuple(
            MergedSlot(key, weight, source=None)
            for key, weight in zip(row_keys, row_weights, strict=True)
        )
        body_cells = _collect_body_cells_horizontal(prepared, row_keys, row_maps)
        return PreparedHeatmapList(
            plot=plot,
            direction=direction,
            kind="heatmaps",
            items=prepared,
            aligned=True,
            shared_order=shared_order,
            rows=rows,
            columns=tuple(columns),
            body_rows=body_rows,
            body_columns=body_columns,
            prepared=prepared,
            body_cells=body_cells,
        )

    target_heights = _resolve_weights(heights, count, "heights")
    rows: list[MergedSlot] = []
    row_maps_vertical: list[dict[tuple[str, int], int]] = []
    for index, prepared_item in enumerate(prepared):
        slots = _scaled_row_weights(
            prepared_item,
            None if target_heights is None else target_heights[index],
        )
        mapping = {}
        for slot in slots:
            mapping[slot.key] = len(rows)
            rows.append(MergedSlot(slot.key, float(slot.weight), source=index))
        row_maps_vertical.append(mapping)
    column_specs = [_scaled_column_weights(prepared_item, None) for prepared_item in prepared]
    column_keys, column_weights = _merge_shared_slots(column_specs, _COLUMN_CATEGORIES)
    # key → 该热图自己的列号（取 cell 用），与合并后的列号无关。
    column_source_maps = [
        {slot.key: slot_index for slot_index, slot in enumerate(specs)} for specs in column_specs
    ]
    grid_plots = []
    for index, prepared_item in enumerate(prepared):
        for source_cells in prepared_item.grid_cells:
            for column_key in column_keys:
                source_column = column_source_maps[index].get(column_key)
                if source_column is None:
                    grid_plots.append(plot_spacer())
                else:
                    grid_plots.append(source_cells[source_column])
    plot = wrap_plots(
        grid_plots,
        ncol=len(column_keys),
        nrow=len(rows),
        byrow=True,
        widths=column_weights,
        heights=[slot.weight for slot in rows],
        guides=guides,
    )
    body_rows = sum(1 for slot in rows if slot.key[0] == "body")
    body_columns = sum(1 for key in column_keys if key[0] == "body")
    body_cells = _collect_body_cells_vertical(prepared)
    columns = tuple(
        MergedSlot(key, weight, source=None)
        for key, weight in zip(column_keys, column_weights, strict=True)
    )
    return PreparedHeatmapList(
        plot=plot,
        direction=direction,
        kind="heatmaps",
        items=prepared,
        aligned=True,
        shared_order=shared_order,
        rows=tuple(rows),
        columns=columns,
        body_rows=body_rows,
        body_columns=body_columns,
        prepared=prepared,
        body_cells=body_cells,
    )


def _collect_body_cells_horizontal(
    prepared: tuple[PreparedHeatmap, ...],
    row_keys: Sequence[tuple[str, int]],
    row_maps: Sequence[Mapping[tuple[str, int], int]],
) -> tuple[tuple[Any, ...], ...]:
    out = []
    for index, prepared_item in enumerate(prepared):
        body_row_indices = [
            row_maps[index][key] for key in row_keys if key[0] == "body" and key in row_maps[index]
        ]
        body_column_indices = [
            column_index
            for column_index, slot in enumerate(prepared_item.grid_columns)
            if slot.kind == "body"
        ]
        out.append(
            tuple(
                prepared_item.grid_cells[row_index][column_index]
                for row_index in body_row_indices
                for column_index in body_column_indices
            )
        )
    return tuple(out)


def _collect_body_cells_vertical(
    prepared: tuple[PreparedHeatmap, ...],
) -> tuple[tuple[Any, ...], ...]:
    out = []
    for prepared_item in prepared:
        body_row_indices = [
            row_index
            for row_index, slot in enumerate(prepared_item.grid_rows)
            if slot.kind == "body"
        ]
        body_column_indices = [
            column_index
            for column_index, slot in enumerate(prepared_item.grid_columns)
            if slot.kind == "body"
        ]
        out.append(
            tuple(
                prepared_item.grid_cells[row_index][column_index]
                for row_index in body_row_indices
                for column_index in body_column_indices
            )
        )
    return tuple(out)


# ---------------------------------------------------------------------------
# 不合并框架的普通拼接（align_rows=False）
# ---------------------------------------------------------------------------


def _merge_opaque(
    prepared: tuple[PreparedHeatmap, ...],
    *,
    direction: str,
    widths: Any,
    heights: Any,
    guides: str,
) -> PreparedHeatmapList:
    _reject_irrelevant_weights(direction, widths, heights)
    count = len(prepared)
    plots = [prepared_item.plot for prepared_item in prepared]
    if direction == "horizontal":
        weights = _resolve_weights(widths, count, "widths") or tuple(
            float(prepared_item.plot_width) for prepared_item in prepared
        )
        plot = wrap_plots(plots, nrow=1, widths=list(weights), guides=guides)
        columns = tuple(
            MergedSlot(("item", index), weight, source=index)
            for index, weight in enumerate(weights)
        )
        rows = (
            MergedSlot(
                ("item_height", 0),
                max(float(prepared_item.plot_height) for prepared_item in prepared),
                source=None,
            ),
        )
        body_rows, body_columns = 0, count
    else:
        weights = _resolve_weights(heights, count, "heights") or tuple(
            float(prepared_item.plot_height) for prepared_item in prepared
        )
        plot = wrap_plots(plots, ncol=1, heights=list(weights), guides=guides)
        rows = tuple(
            MergedSlot(("item", index), weight, source=index)
            for index, weight in enumerate(weights)
        )
        columns = (
            MergedSlot(
                ("item_width", 0),
                max(float(prepared_item.plot_width) for prepared_item in prepared),
                source=None,
            ),
        )
        body_rows, body_columns = count, 0
    return PreparedHeatmapList(
        plot=plot,
        direction=direction,
        kind="heatmaps",
        items=tuple(prepared),
        aligned=False,
        shared_order=None,
        rows=rows,
        columns=columns,
        body_rows=body_rows,
        body_columns=body_columns,
        prepared=prepared,
    )
