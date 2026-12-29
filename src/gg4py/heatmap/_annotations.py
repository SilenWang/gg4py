"""注释轨道（stage 3 · SIL-1430）：:class:`AnnotationTrack` 与 13 种轨道类型。

轨道是**标准 `ggplot` 小图 + 元数据**，不是新的绘图对象：`AnnotationTrack.plot`
可以直接交给 `insert_left/right/top/bottom()`，也可以在 `ggheatmap(annotation=...)`
里按主热图的最终行列顺序 / limits 重新编译到网格里。这里只做**数据准备与摆位**
（tile / 点 / 线 / 矩形 / 多边形 / 文本的坐标），不做统计推断：

- `histogram` / `density` 的分箱与核密度只是描述性变换；密度走
  `ggcore.stat_longtail` 的 `stats::density()` 复刻（与 `stat_density` 同一条
  路径、同一个 `bw.nrd0` 口径）。
- 轨道不做聚类；行列顺序与 limits 由主热图给出（`ggheatmap(annotation=...)`）。

口径与契约见 `docs/notes/heatmap.md` §5.5。
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

import numpy as np

from ggcore.components import Scale
from ggcore.plot import (
    aes,
    coord_cartesian,
    geom_image,
    geom_path,
    geom_point,
    geom_polygon,
    geom_rect,
    geom_segment,
    geom_text,
    geom_tile,
    ggplot,
    labs,
    theme_void,
)
from ggcore.stat_longtail import _compute_density
from ggcore.theme import margin, theme
from ggio.frame import to_column_table

from ._decorations import DecorationSpec
from ._decorations import apply_track_decorations as _apply_track_decorations
from ._decorations import normalize_decorations as _normalize_decorations
from ._errors import HeatmapError
from ._legend import (
    LegendPlan,
    LegendSpec,
    apply_panel_legend,
    apply_scale_legend,
    plan_legend,
    resolve_legend,
)
from ._matrix import _encode_discrete, _is_missing, coerce_input
from ._scales import continuous_limits, make_continuous_scale, make_discrete_scale

__all__ = [
    "DEFAULT_TRACK_SIZE_PT",
    "TRACK_TYPES",
    "AnnotationTrack",
    "build_panel",
    "make_track",
    "normalize_annotation",
    "reorder_track",
    "track_value_limits",
]

#: 首期 13 种轨道类型（与 issue 清单逐字一致；`horizon` / `zoom` / `link` /
#: `textbox` 在 `docs/notes/heatmap.md` §2 登记后置原因）。
TRACK_TYPES: tuple[str, ...] = (
    "simple",
    "points",
    "lines",
    "barplot",
    "boxplot",
    "histogram",
    "density",
    "text",
    "numeric",
    "image",
    "block",
    "empty",
    "summary",
)

#: 挂载位置 → 所注释的主热图轴。`top` / `bottom` 注释列，`left` / `right` 注释行。
SIDE_AXIS: Mapping[str, str] = {
    "top": "column",
    "bottom": "column",
    "left": "row",
    "right": "row",
}

#: 每种轨道的默认厚度（pt，与 `ggheatmap()` 的 width / height 同单位）。`empty`
#: 只占位，单独给一个更薄的默认值。
DEFAULT_TRACK_SIZE_PT: Mapping[str, float] = {
    "simple": 14.0,
    "points": 14.0,
    "lines": 14.0,
    "barplot": 20.0,
    "boxplot": 20.0,
    "histogram": 20.0,
    "density": 20.0,
    "text": 14.0,
    "numeric": 14.0,
    "image": 20.0,
    "block": 14.0,
    "empty": 8.0,
    "summary": 20.0,
}

#: 连续 / 离散色块类轨道（接受 `colors` / `na_color`）。
_COLOURED_TYPES = frozenset({"simple", "numeric", "block"})
#: 有独立「数值轴」的轨道（轨道厚度方向映射数据值；其余轨道的厚度方向是分类带）。
_VALUE_TYPES = frozenset({"points", "lines", "barplot", "boxplot", "histogram", "density"})
_VALUE_LIMIT_TYPES = frozenset({"simple", "numeric", *_VALUE_TYPES})
#: 每个轴位是一个分布（一行 / 一列观测）的轨道。
_DISTRIBUTION_TYPES = frozenset({"boxplot", "histogram", "density"})
#: 轨道自带图例的类型（有映射的美学）。
_LEGEND_TYPES = frozenset({"simple", "numeric", "block"})

_DEFAULT_INK = "#333333"
_DEFAULT_FILL = "#BEBEBE"

_OPTION_DEFAULTS: Mapping[str, Mapping[str, Any]] = {
    "simple": {},
    "points": {"point_size": 1.5, "colour": _DEFAULT_INK, "alpha": 1.0},
    "lines": {
        "colour": _DEFAULT_INK,
        "linewidth": 0.5,
        "points": False,
        "point_size": 1.5,
    },
    "barplot": {"fill": _DEFAULT_FILL, "colour": None, "baseline": 0.0},
    "boxplot": {
        "fill": "#FFFFFF",
        "colour": _DEFAULT_INK,
        "linewidth": 0.5,
        "width": 0.6,
        "coef": 1.5,
        "outlier_size": 1.5,
    },
    "histogram": {
        "bins": 10,
        "fill": _DEFAULT_FILL,
        "colour": None,
        "height_fraction": 0.9,
        "normalize": "global",
    },
    "density": {
        "fill": _DEFAULT_FILL,
        "colour": None,
        "linewidth": 0.5,
        "bw": "nrd0",
        "adjust": 1.0,
        "n": 64,
        "height_fraction": 0.9,
    },
    "text": {"font_size": 8.0, "colour": _DEFAULT_INK, "angle": 0.0},
    "numeric": {
        "format": "{:.2f}",
        "font_size": 8.0,
        "text_colour": _DEFAULT_INK,
        "show_value": True,
    },
    "image": {"interpolate": True},
    "block": {
        "show_label": True,
        "font_size": 8.0,
        "text_colour": _DEFAULT_INK,
        "border": None,
    },
    "empty": {},
    "summary": {
        "group": None,
        "stat": "mean_sd",
        "font_size": 8.0,
        "colour": _DEFAULT_INK,
        "digits": 2,
        "sep": "\n",
    },
}

#: 每种轨道允许的额外关键字（拼错会抛 `HeatmapError`，不静默忽略）。
_ALLOWED_OPTIONS: Mapping[str, frozenset[str]] = {
    "simple": frozenset({"colors", "na_color"}),
    "points": frozenset({"point_size", "colour", "alpha"}),
    "lines": frozenset({"colour", "linewidth", "points", "point_size"}),
    "barplot": frozenset({"fill", "colour", "baseline"}),
    "boxplot": frozenset({"fill", "colour", "linewidth", "width", "coef", "outlier_size"}),
    "histogram": frozenset({"bins", "fill", "colour", "height_fraction", "normalize"}),
    "density": frozenset({"fill", "colour", "linewidth", "bw", "adjust", "n", "height_fraction"}),
    "text": frozenset({"font_size", "colour", "angle"}),
    "numeric": frozenset(
        {"colors", "na_color", "format", "font_size", "text_colour", "show_value"}
    ),
    "image": frozenset({"interpolate"}),
    "block": frozenset({"colors", "na_color", "show_label", "font_size", "text_colour", "border"}),
    "empty": frozenset(),
    "summary": frozenset({"group", "stat", "font_size", "colour", "digits", "sep"}),
}

_SUMMARY_STATS = frozenset({"mean_sd", "mean", "median", "median_iqr", "count"})


# ---------------------------------------------------------------------------
# 公共对象
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AnnotationTrack:
    """一条注释轨道：标准 `ggplot` 小图 + 与主热图对齐所需的元数据。

    轨道对象是 stage 3 写死的公开契约（stage 4 的「只拼注释」与行对齐按它实现）：

    Attributes
    ----------
    type:
        13 种轨道类型之一（:data:`TRACK_TYPES`）。
    name:
        轨道名；有色标图例的轨道用它作图例标题。
    side:
        挂载位置：`top` / `bottom` 注释列，`left` / `right` 注释行。
    axis:
        由 `side` 推出的轴：`column`（top / bottom）或 `row`（left / right）。
    size_pt:
        轨道厚度（pt，与 `ggheatmap()` 的 width / height 同单位）。
    n:
        轴位个数（列轨道的列数 / 行轨道的行数）；`empty` 为 `None`（不限）。
    values:
        归一后的数据。分类 / 数值轨道是一维数组；`boxplot` / `histogram` /
        `density` / `summary` 是 ``(n, k)`` 的 float64（每轴位 k 个观测）；
        `image` 是图片源元组；`empty` 是 `None`。
    numeric, levels:
        分类 / 数值轨道的信息；`simple` / `block` 用 `levels` 做水平顺序。
    scale:
        轨道自己的 `fill` 标度（`simple` / `numeric` / `block`），其余为 `None`。
    labels:
        调用方给的轴位标签（元数据，默认 `None`）。
    options:
        轨道类型选项（已校验、已填默认值）。
    legend:
        轨道图例：``True`` / ``False``（stage 3 口径）或 stage 5 的图例选项
        （方位字符串 / ``Guide`` / dict，见 ``docs/notes/heatmap.md`` §5.7）；
        ``guides="collect"`` / ``guide_area()`` 能收集它。
    plot:
        标准 `ggplot`；独立使用时坐标是**轴位索引**（列轨道 x = 0..n-1，行轨道
        自顶向下 y = n-1..0），厚度方向是 `0..size_pt`（数值轨道是数据值域）。

    Notes
    -----
    `.plot` 可以直接 `insert_left/right/top/bottom(data, track.plot,
    width=track.size_pt)`；挂到主热图时用 `ggheatmap(annotation=track)`，后者按
    主热图的最终行列顺序与 limits 重新编译轨道。
    """

    type: str
    name: str | None
    side: str
    axis: str
    size_pt: float
    n: int | None
    values: Any
    numeric: bool | None
    levels: tuple[str, ...] | None
    scale: Scale | None
    labels: tuple[str, ...] | None
    options: Mapping[str, Any]
    legend: bool
    plot: Any
    #: 归一后的图例参数（stage 5；`None` = 旧 bool 口径，按默认图例处理）。
    legend_spec: LegendSpec | None = None
    #: 已落到具体 guide 的图例方案（stage 5；面板照它加 `guides()` / 主题）。
    legend_plan: LegendPlan | None = None
    #: 归一后的图层期装饰（stage 6 / SIL-1429；随轨道重编译与重排）。
    decorations: tuple[DecorationSpec, ...] = ()

    # -- 小工具 -----------------------------------------------------------

    def with_size(self, size_pt: float) -> AnnotationTrack:
        """换一个厚度（pt），返回新轨道（`.plot` 从轨道定义重编译）。

        注意：重编译只保留轨道定义；之前通过 `track + theme()/geom_*()` 追加的
        修改不会带过去。
        """
        track = replace(self, size_pt=_positive_number(size_pt, "size"))
        return replace(track, plot=_build_standalone(track))

    def with_side(self, side: str) -> AnnotationTrack:
        """换一个挂载位置（同时换轴），返回新轨道（`.plot` 从轨道定义重编译）。

        与 :meth:`with_size` 一样，之前通过 `+` 追加的修改不会带过去。
        """
        if side not in SIDE_AXIS:
            raise HeatmapError(f"side 只能是 {' / '.join(SIDE_AXIS)}，收到 {side!r}")
        track = replace(self, side=side, axis=SIDE_AXIS[side])
        return replace(track, plot=_build_standalone(track))

    def __add__(self, other: Any) -> Any:
        """`track + theme()/geom_*()`：作用在标准 `ggplot` 上，返回新轨道。"""
        if isinstance(other, AnnotationTrack):
            return NotImplemented
        try:
            result = self.plot + other
        except TypeError:
            return NotImplemented
        if result is NotImplemented:
            return NotImplemented
        return replace(self, plot=result)


@dataclass(frozen=True, slots=True)
class TrackPanel:
    """一格里编译好的轨道面板（测试 / 审计用；不进公共 API）。"""

    plot: Any
    geom: str | None
    table: Any
    xlim: tuple[float, float]
    ylim: tuple[float, float]


# ---------------------------------------------------------------------------
# 构造
# ---------------------------------------------------------------------------


def make_track(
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
    decorations: Any = None,
    **kwargs: Any,
) -> AnnotationTrack:
    """`heatmap_annotation()` 的实现：校验输入并编译独立坐标系的 `.plot`。"""
    if type not in TRACK_TYPES:
        raise HeatmapError(
            f"轨道类型只能是 {' / '.join(TRACK_TYPES)}，收到 {type!r}"
            "（horizon / zoom / link / textbox 已在 docs/notes/heatmap.md §2 登记后置）"
        )
    if side not in SIDE_AXIS:
        raise HeatmapError(f"side 只能是 {' / '.join(SIDE_AXIS)}，收到 {side!r}")
    if name is not None and not isinstance(name, str):
        raise HeatmapError(f"name 必须是字符串，收到 {type(name).__name__}")
    legend_spec = resolve_legend(legend, owner="heatmap_annotation")
    decoration_specs = _normalize_decorations(
        decorations,
        owner="heatmap_annotation",
        target="track",
        axis=SIDE_AXIS[side],
    )

    options = _resolve_options(
        type,
        colors=colors,
        na_color=na_color,
        limits=limits,
        kwargs=kwargs,
    )
    thickness = _positive_number(DEFAULT_TRACK_SIZE_PT[type] if size is None else size, "size")

    values, n, numeric, levels, scale = _normalize_values(
        type,
        data,
        options=options,
        colors=colors,
        na_color=na_color,
        limits=limits,
    )
    if scale is not None:
        scale = apply_scale_legend(scale, legend_spec, owner="heatmap_annotation")
    legend_enabled = legend_spec.enabled and type in _LEGEND_TYPES
    legend_plan = plan_legend(
        legend_spec,
        discrete=bool(scale is not None and scale.name == "fill_manual"),
        owner="heatmap_annotation",
    )
    if not legend_enabled:
        legend_plan = LegendPlan(enabled=False, position="none")
    axis_labels = _resolve_labels(labels, n, type)
    track = AnnotationTrack(
        type=type,
        name=name,
        side=side,
        axis=SIDE_AXIS[side],
        size_pt=thickness,
        n=n,
        values=values,
        numeric=numeric,
        levels=levels,
        scale=scale,
        labels=axis_labels,
        options=dict(options),
        legend=legend_enabled,
        plot=None,
        legend_spec=legend_spec,
        legend_plan=legend_plan,
        decorations=decoration_specs,
    )
    return replace(track, plot=_build_standalone(track))


def normalize_annotation(annotation: Any) -> tuple[AnnotationTrack, ...]:
    """把 `ggheatmap(annotation=...)` 的输入归一成轨道元组。"""
    if annotation is None:
        return ()
    if isinstance(annotation, AnnotationTrack):
        return (annotation,)
    if isinstance(annotation, (str, bytes, Mapping)):
        raise HeatmapError(
            "annotation 需要 heatmap_annotation() 的返回值（AnnotationTrack）或它的序列，"
            f"收到 {type(annotation).__name__}"
        )
    try:
        items = tuple(annotation)
    except TypeError as exc:
        raise HeatmapError(
            "annotation 需要 heatmap_annotation() 的返回值（AnnotationTrack）或它的序列，"
            f"收到 {type(annotation).__name__}"
        ) from exc
    tracks: list[AnnotationTrack] = []
    for item in items:
        if not isinstance(item, AnnotationTrack):
            raise HeatmapError(
                f"annotation 序列里只能是 AnnotationTrack，收到 {type(item).__name__}"
            )
        tracks.append(item)
    return tuple(tracks)


def _resolve_options(
    type: str,
    *,
    colors: Any,
    na_color: Any,
    limits: Any,
    kwargs: Mapping[str, Any],
) -> dict[str, Any]:
    allowed = _ALLOWED_OPTIONS[type]
    unknown = set(kwargs) - allowed
    if unknown:
        raise HeatmapError(
            f"{type} 轨道不认识这些参数：{', '.join(sorted(str(item) for item in unknown))}；"
            f"可用：{', '.join(sorted(allowed)) or '（无）'}"
        )
    options = dict(_OPTION_DEFAULTS[type])
    options.update(kwargs)
    if type in _COLOURED_TYPES:
        options["colors"] = colors
        options["na_color"] = na_color
    else:
        if colors is not None:
            raise HeatmapError(f"{type} 轨道不接受 colors（只有 simple / numeric / block 有色标）")
        if na_color != "#DDDDDD":
            raise HeatmapError(
                f"{type} 轨道不接受 na_color（只有 simple / numeric / block 有色标）"
            )
    if type in _VALUE_LIMIT_TYPES:
        options["limits"] = limits
    elif limits is not None:
        raise HeatmapError(
            f"{type} 轨道不接受 limits（可给 limits 的：{', '.join(sorted(_VALUE_LIMIT_TYPES))}）"
        )
    _validate_options(type, options)
    return options


def _validate_options(type: str, options: dict[str, Any]) -> None:
    if "limits" in options and options["limits"] is not None:
        options_limits = _limit_pair(options["limits"], "limits")
        options["limits"] = options_limits
    if type in ("simple", "numeric", "block") and options.get("na_color") is None:
        raise HeatmapError("na_color 不能是 None")
    if type in ("points", "lines"):
        options["point_size"] = _positive_number(options["point_size"], "point_size")
    if "alpha" in options:
        options["alpha"] = _unit_interval(options["alpha"], "alpha")
    if type in ("lines", "boxplot"):
        options["linewidth"] = _non_negative_number(options["linewidth"], "linewidth")
    if type == "lines" and not isinstance(options["points"], bool):
        raise HeatmapError(f"points 必须是 bool，收到 {options['points']!r}")
    if type == "barplot":
        if not _is_number(options["baseline"]):
            raise HeatmapError(f"baseline 必须是数值，收到 {options['baseline']!r}")
    if type == "boxplot":
        options["width"] = _positive_number(options["width"], "width")
        options["coef"] = _non_negative_number(options["coef"], "coef")
        options["outlier_size"] = _positive_number(options["outlier_size"], "outlier_size")
    if type == "histogram":
        bins = options["bins"]
        if isinstance(bins, bool) or not isinstance(bins, (int, np.integer)) or int(bins) < 1:
            raise HeatmapError(f"bins 必须是 >= 1 的整数，收到 {bins!r}")
        options["bins"] = int(bins)
        if options["normalize"] not in ("global", "group"):
            raise HeatmapError(
                f"histogram 的 normalize 只能是 global / group，收到 {options['normalize']!r}"
            )
    if type == "density":
        if not isinstance(options["bw"], (str, int, float, np.integer, np.floating)):
            raise HeatmapError(f"bw 必须是 'nrd0' / 'nrd' 或正数，收到 {options['bw']!r}")
        if isinstance(options["bw"], str) and options["bw"].lower() not in ("nrd0", "nrd"):
            raise HeatmapError(
                f"density 的 bw 只接受 'nrd0' / 'nrd' 或正数，收到 {options['bw']!r}"
            )
        options["bw"] = (
            options["bw"].lower() if isinstance(options["bw"], str) else float(options["bw"])
        )
        options["adjust"] = _positive_number(options["adjust"], "adjust")
        n_grid = options["n"]
        if isinstance(n_grid, bool) or not isinstance(n_grid, (int, np.integer)) or int(n_grid) < 2:
            raise HeatmapError(f"n 必须是 >= 2 的整数，收到 {n_grid!r}")
        options["n"] = int(n_grid)
    if type == "text":
        options["font_size"] = _positive_number(options["font_size"], "font_size")
        if not _is_number(options["angle"]) or not math.isfinite(float(options["angle"])):
            raise HeatmapError(f"angle 必须是有限数值，收到 {options['angle']!r}")
        options["angle"] = float(options["angle"])
    if type == "numeric":
        options["font_size"] = _positive_number(options["font_size"], "font_size")
        if not isinstance(options["format"], str):
            raise HeatmapError(f"format 必须是字符串，收到 {options['format']!r}")
        if not isinstance(options["show_value"], bool):
            raise HeatmapError(f"show_value 必须是 bool，收到 {options['show_value']!r}")
    if type == "block":
        options["font_size"] = _positive_number(options["font_size"], "font_size")
        if not isinstance(options["show_label"], bool):
            raise HeatmapError(f"show_label 必须是 bool，收到 {options['show_label']!r}")
    if type == "summary":
        options["font_size"] = _positive_number(options["font_size"], "font_size")
        if options["stat"] not in _SUMMARY_STATS:
            raise HeatmapError(
                f"summary 的 stat 只能是 {' / '.join(sorted(_SUMMARY_STATS))}，"
                f"收到 {options['stat']!r}"
            )
        digits = options["digits"]
        if isinstance(digits, bool) or not isinstance(digits, (int, np.integer)) or int(digits) < 0:
            raise HeatmapError(f"digits 必须是 >= 0 的整数，收到 {digits!r}")
        options["digits"] = int(digits)
        if not isinstance(options["sep"], str):
            raise HeatmapError(f"sep 必须是字符串，收到 {options['sep']!r}")
    if "height_fraction" in options:
        options["height_fraction"] = _positive_number(options["height_fraction"], "height_fraction")
        if options["height_fraction"] > 1.0:
            raise HeatmapError(
                f"height_fraction 必须在 (0, 1]，收到 {options['height_fraction']!r}"
            )
    if "interpolate" in options and not isinstance(options["interpolate"], bool):
        raise HeatmapError(f"interpolate 必须是 bool，收到 {options['interpolate']!r}")
    if "border" in options and options["border"] is not None:
        if not isinstance(options["border"], str):
            raise HeatmapError(f"border 必须是颜色字符串或 None，收到 {options['border']!r}")


# ---------------------------------------------------------------------------
# 数据归一
# ---------------------------------------------------------------------------


def _normalize_values(
    type: str,
    data: Any,
    *,
    options: Mapping[str, Any],
    colors: Any,
    na_color: str,
    limits: Any,
) -> tuple[Any, int | None, bool | None, tuple[str, ...] | None, Scale | None]:
    if type == "empty":
        if data is not None:
            raise HeatmapError("empty 轨道不接数据；只给 size 即可")
        return None, None, None, None, None
    if type == "image":
        sources = _image_sources(data)
        return tuple(sources), len(sources), None, None, None
    if type == "simple":
        return _simple_values(data, colors=colors, na_color=na_color, limits=limits)
    if type == "numeric":
        return _numeric_values(data, colors=colors, na_color=na_color, limits=limits)
    if type == "block":
        return _block_values(data, colors=colors, na_color=na_color)
    if type == "text":
        return _text_values(data)
    if type == "summary":
        values = _distribution_data(data, "summary")
        return values, int(values.shape[0]), None, None, None
    if type in _DISTRIBUTION_TYPES:
        values = _distribution_data(data, type)
        return values, int(values.shape[0]), None, None, None
    # points / lines / barplot
    values = _float_vector(data, type)
    return values, int(values.size), None, None, None


def _simple_values(
    data: Any,
    *,
    colors: Any,
    na_color: str,
    limits: Any,
) -> tuple[np.ndarray, int, bool, tuple[str, ...] | None, Scale]:
    source = _column_input(data, "simple")
    values = source.values[:, 0].astype(np.float64, copy=True)
    if source.numeric:
        resolved = continuous_limits(values) if limits is None else _limit_pair(limits, "limits")
        scale = make_continuous_scale(colors, na_color=na_color, limits=resolved)
    else:
        assert source.levels is not None
        if limits is not None:
            raise HeatmapError("离散热块轨道不接受 limits（limits 只用于连续色标）")
        scale = make_discrete_scale(colors, na_color=na_color, levels=source.levels)
    return values, source.nrow, source.numeric, source.levels, scale


def _numeric_values(
    data: Any,
    *,
    colors: Any,
    na_color: str,
    limits: Any,
) -> tuple[np.ndarray, int, bool, None, Scale]:
    values = _float_vector(data, "numeric")
    resolved = continuous_limits(values) if limits is None else _limit_pair(limits, "limits")
    scale = make_continuous_scale(colors, na_color=na_color, limits=resolved)
    return values, int(values.size), True, None, scale


def _block_values(
    data: Any,
    *,
    colors: Any,
    na_color: str,
) -> tuple[np.ndarray, int, bool, tuple[str, ...], Scale]:
    if isinstance(data, Mapping):
        raise HeatmapError("block 轨道接一维分组序列（一个轴位一个标签），不是 dict")
    items = _as_sequence(data, "block")
    if not items:
        raise HeatmapError("block 轨道至少需要一个值")
    raw = np.asarray(items).reshape(-1, 1)
    numeric, codes, levels = _encode_discrete(raw)
    assert levels is not None
    labels = np.empty(len(items), dtype=object)
    for index, code in enumerate(np.asarray(codes, dtype=np.float64).ravel().tolist()):
        labels[index] = None if not math.isfinite(code) else levels[int(code)]
    scale = make_discrete_scale(colors, na_color=na_color, levels=levels)
    return labels, labels.size, numeric, levels, scale


def _text_values(data: Any) -> tuple[np.ndarray, int, None, None, None]:
    if isinstance(data, (str, bytes)):
        raise HeatmapError("text 轨道需要标签序列，不能是单个字符串")
    items = _as_sequence(data, "text")
    labels = np.empty(len(items), dtype=object)
    for index, value in enumerate(items):
        labels[index] = "" if _is_missing(value) else str(value)
    return labels, len(items), None, None, None


def _image_sources(data: Any) -> list[Any]:
    if isinstance(data, (str, bytes)) or (hasattr(data, "data") and hasattr(data, "mime")):
        return [data]
    items = _as_sequence(data, "image")
    for item in items:
        if item is None:
            continue
        if not (
            isinstance(item, (str, bytes)) or (hasattr(item, "data") and hasattr(item, "mime"))
        ):
            raise HeatmapError(
                "image 轨道的每一项必须是图片路径 / bytes / ggio.image.Image，"
                f"收到 {type(item).__name__}"
            )
    return items


def _column_input(data: Any, type: str) -> Any:
    if isinstance(data, Mapping):
        raise HeatmapError(f"{type} 轨道接一维序列（一个轴位一个值），不是 dict")
    items = _as_sequence(data, type)
    column = np.asarray(items)
    if column.ndim != 1:
        raise HeatmapError(f"{type} 轨道接一维序列，收到 {column.ndim} 维")
    if column.size < 1:
        raise HeatmapError(f"{type} 轨道至少需要一个值")
    return coerce_input(column.reshape(-1, 1))


def _float_vector(data: Any, type: str) -> np.ndarray:
    items = _as_sequence(data, type)
    if not items:
        raise HeatmapError(f"{type} 轨道至少需要一个值")
    out = np.empty(len(items), dtype=np.float64)
    for index, value in enumerate(items):
        out[index] = _float_value(value, type)
    return out


def _distribution_data(data: Any, type: str) -> np.ndarray:
    """把 (轴位, 观测) 数据归一成 float64 矩阵；不等长样本按 NaN 补齐。"""
    if isinstance(data, Mapping):
        raise HeatmapError(f"{type} 轨道接 (轴位, 观测) 的二维数据，不是 dict")
    if isinstance(data, np.ndarray) and data.ndim == 2:
        rows: list[Any] = [list(row) for row in data]
    elif isinstance(data, np.ndarray) and data.ndim == 1:
        items = list(data)
        if items and all(isinstance(item, (list, tuple, np.ndarray)) for item in items):
            rows = list(items)
        else:
            rows = [[item] for item in items]
    else:
        items = _as_sequence(data, type)
        if not items:
            raise HeatmapError(f"{type} 轨道至少需要一个轴位")
        if all(isinstance(item, (list, tuple, np.ndarray)) for item in items):
            rows = list(items)
        else:
            rows = [[item] for item in items]
    if not rows:
        raise HeatmapError(f"{type} 轨道至少需要一个轴位")
    width = max(len(row) for row in rows)
    if width < 1:
        raise HeatmapError(f"{type} 轨道每个轴位至少需要一个观测")
    out = np.full((len(rows), width), math.nan, dtype=np.float64)
    for row_index, row in enumerate(rows):
        for column_index, value in enumerate(row):
            out[row_index, column_index] = _float_value(value, type)
    return out


def _float_value(value: Any, type: str) -> float:
    if _is_missing(value):
        return math.nan
    if isinstance(value, (bool, np.bool_)):
        raise HeatmapError(f"{type} 轨道需要数值数据，收到 bool")
    if not _is_number(value):
        raise HeatmapError(f"{type} 轨道需要数值数据，收到 {value!r}")
    number = float(value)
    if not math.isfinite(number):
        raise HeatmapError(f"{type} 轨道的数据必须是有限数值或缺失值，收到 {value!r}")
    return number


def _as_sequence(data: Any, type: str) -> list[Any]:
    if isinstance(data, (str, bytes)):
        raise HeatmapError(f"{type} 轨道需要序列，收到单个字符串")
    try:
        return list(data)
    except TypeError as exc:
        raise HeatmapError(f"{type} 轨道需要序列，收到 {type_name(data)}") from exc


def _resolve_labels(labels: Any, n: int | None, type: str) -> tuple[str, ...] | None:
    if labels is None:
        return None
    if n is None:
        raise HeatmapError(f"{type} 轨道不接数据，也不接受 labels")
    if isinstance(labels, (str, bytes)):
        raise HeatmapError("labels 必须是序列，不能是单个字符串")
    items = list(labels)
    if n is not None and len(items) != n:
        raise HeatmapError(f"labels 有 {len(items)} 个，{type} 轨道有 {n} 个轴位")
    return tuple(str(item) for item in items)


# ---------------------------------------------------------------------------
# 独立坐标系的轨道图
# ---------------------------------------------------------------------------


def _standalone_geometry(
    track: AnnotationTrack,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, tuple[float, float], float]:
    n = 1 if track.n is None else track.n
    if track.axis == "column":
        centres = np.arange(n, dtype=np.float64)
        axis_limits = (-0.5, n - 0.5)
    else:
        centres = (n - 1) - np.arange(n, dtype=np.float64)
        axis_limits = (-0.5, n - 0.5)
    lows = centres - 0.5
    highs = centres + 0.5
    return centres, lows, highs, axis_limits, 1.0


def _build_standalone(track: AnnotationTrack) -> Any:
    centres, lows, highs, axis_limits, cell_span = _standalone_geometry(track)
    display = track.values
    value_limits = track_value_limits(track, display)
    panel = build_panel(
        track,
        display=display,
        value_limits=value_limits,
        centres=centres,
        lows=lows,
        highs=highs,
        axis_limits=axis_limits,
        cell_span=cell_span,
    )
    n = 1 if track.n is None else track.n
    if track.axis == "column":
        row_slice, column_slice = None, 0
    else:
        row_slice, column_slice = 0, None
    return _apply_track_decorations(
        panel.plot,
        track.decorations,
        axis=track.axis,
        n=n,
        order=range(n),
        centres=centres,
        lows=lows,
        highs=highs,
        axis_limits=axis_limits,
        thickness_limits=value_limits if value_limits is not None else (0.0, float(track.size_pt)),
        row_slice=row_slice,
        column_slice=column_slice,
    )


# ---------------------------------------------------------------------------
# 对齐 / 顺序
# ---------------------------------------------------------------------------


def reorder_track(track: AnnotationTrack, order: Sequence[int]) -> Any:
    """把轨道数据按主热图的显示序重排（`order[显示位] = 源轴位`）。"""
    if track.values is None:
        return None
    indices = np.asarray(order, dtype=np.int64)
    if track.n is not None and (indices.size != track.n or int(indices.max(initial=-1)) >= track.n):
        raise HeatmapError(f"轨道有 {track.n} 个轴位，主热图的显示序有 {indices.size} 个")
    if isinstance(track.values, tuple):
        return tuple(track.values[int(index)] for index in indices.tolist())
    return np.asarray(track.values)[indices]


def track_value_limits(track: AnnotationTrack, display: Any) -> tuple[float, float] | None:
    """轨道厚度方向的 limits：分类带是 ``(0, size_pt)``，数值轨道是数据值域。"""
    if track.type not in _VALUE_TYPES:
        return None
    explicit = track.options.get("limits")
    if explicit is not None:
        return _limit_pair(explicit, "limits")
    if track.type == "barplot":
        finite = _finite_values(np.asarray(display, dtype=np.float64))
        baseline = float(track.options["baseline"])
        low = min(baseline, float(np.min(finite))) if finite.size else baseline
        high = max(baseline, float(np.max(finite))) if finite.size else baseline
        if low == high:
            return (low, low + 1.0) if low == baseline else (low - 1.0, high)
        return (low, high)
    finite = _finite_values(display)
    if finite.size == 0:
        return (0.0, 1.0)
    low = float(np.min(finite))
    high = float(np.max(finite))
    if track.type == "histogram" or track.type == "density":
        if low == high:
            return (low - 0.5, high + 0.5)
        return (low, high)
    span = high - low
    if span == 0:
        return (low - 0.5, high + 0.5)
    pad = 0.05 * span
    return (low - pad, high + pad)


def _finite_values(values: Any) -> np.ndarray:
    array = np.asarray(values, dtype=np.float64).ravel()
    return array[np.isfinite(array)]


# ---------------------------------------------------------------------------
# 面板编译
# ---------------------------------------------------------------------------


def build_panel(
    track: AnnotationTrack,
    *,
    display: Any,
    value_limits: tuple[float, float] | None,
    centres: np.ndarray,
    lows: np.ndarray,
    highs: np.ndarray,
    axis_limits: tuple[float, float],
    cell_span: float,
) -> TrackPanel:
    """把轨道编译成某一格（某个切片）里的标 `ggplot` 面板。

    `centres` / `lows` / `highs` 是显示序上每个轴位的中心与半格边界（pt，来自
    `ggcore.layout.heatmap`）；`axis_limits` 是这一格沿轴方向的 limits（与主热图
    同一切片严格一致）；`cell_span` 是格子在轴方向的物理宽度 / 高度（用于
    boxplot 宽度与 histogram / density 的频数高度）。
    """
    centres = np.asarray(centres, dtype=np.float64)
    lows = np.asarray(lows, dtype=np.float64)
    highs = np.asarray(highs, dtype=np.float64)
    along_x = track.axis == "column"
    thickness = track.size_pt
    thickness_limits = value_limits if value_limits is not None else (0.0, thickness)
    xlim, ylim = (axis_limits, thickness_limits) if along_x else (thickness_limits, axis_limits)

    builder = _PANEL_BUILDERS[track.type]
    plot, geom, table = builder(
        track,
        display,
        centres=centres,
        lows=lows,
        highs=highs,
        along_x=along_x,
        thickness=thickness,
        cell_span=float(cell_span),
        value_limits=value_limits,
    )
    plan = track.legend_plan
    if plan is None:
        plan = LegendPlan(enabled=track.legend and track.type in _LEGEND_TYPES, position="right")
    plot = _finish_panel(plot, xlim=xlim, ylim=ylim, legend=plan)
    return TrackPanel(plot=plot, geom=geom, table=table, xlim=xlim, ylim=ylim)


def _finish_panel(
    plot: Any, *, xlim: tuple[float, float], ylim: tuple[float, float], legend: LegendPlan
) -> Any:
    plot = plot + coord_cartesian(xlim=xlim, ylim=ylim, expand=(0.0, 0.0))
    plot = plot + theme_void() + theme(**{"plot.margin": margin(0, 0, 0, 0)})
    return apply_panel_legend(plot, legend)


def _attach_scale(plot: Any, track: AnnotationTrack) -> Any:
    if track.scale is None:
        return plot
    plot = plot + replace(track.scale, aesthetic="fill")
    if track.name is not None:
        plot = plot + labs(fill=track.name)
    return plot


# -- simple ----------------------------------------------------------------


def _panel_simple(track: AnnotationTrack, display: Any, **geometry: Any) -> tuple[Any, str, Any]:
    along_x = geometry["along_x"]
    thickness = geometry["thickness"]
    centres = geometry["centres"]
    cell_span = geometry["cell_span"]
    fill = _fill_values(track, display)
    if along_x:
        data = {"x": centres, "y": np.full(centres.size, 0.5 * thickness), "fill": fill}
        table = to_column_table(data)
        plot = ggplot() + geom_tile(
            data=table,
            mapping=aes(x="x", y="y", fill="fill"),
            width=cell_span,
            height=thickness,
        )
    else:
        data = {"x": np.full(centres.size, 0.5 * thickness), "y": centres, "fill": fill}
        table = to_column_table(data)
        plot = ggplot() + geom_tile(
            data=table,
            mapping=aes(x="x", y="y", fill="fill"),
            width=thickness,
            height=cell_span,
        )
    return _attach_scale(plot, track), "tile", table


# -- numeric ---------------------------------------------------------------


def _panel_numeric(track: AnnotationTrack, display: Any, **geometry: Any) -> tuple[Any, str, Any]:
    along_x = geometry["along_x"]
    thickness = geometry["thickness"]
    centres = geometry["centres"]
    cell_span = geometry["cell_span"]
    values = np.asarray(display, dtype=np.float64)
    if along_x:
        table = to_column_table(
            {
                "x": centres,
                "y": np.full(centres.size, 0.5 * thickness),
                "fill": values,
                "label": [_format_value(value, track.options["format"]) for value in values],
            }
        )
        plot = ggplot() + geom_tile(
            data=table, mapping=aes(x="x", y="y", fill="fill"), width=cell_span, height=thickness
        )
        if track.options["show_value"]:
            plot = plot + geom_text(
                data=table,
                mapping=aes(x="x", y="y", label="label"),
                size=track.options["font_size"],
                colour=track.options["text_colour"],
                **{"size.unit": "pt"},
            )
    else:
        table = to_column_table(
            {
                "x": np.full(centres.size, 0.5 * thickness),
                "y": centres,
                "fill": values,
                "label": [_format_value(value, track.options["format"]) for value in values],
            }
        )
        plot = ggplot() + geom_tile(
            data=table, mapping=aes(x="x", y="y", fill="fill"), width=thickness, height=cell_span
        )
        if track.options["show_value"]:
            plot = plot + geom_text(
                data=table,
                mapping=aes(x="x", y="y", label="label"),
                size=track.options["font_size"],
                colour=track.options["text_colour"],
                **{"size.unit": "pt"},
            )
    return _attach_scale(plot, track), "tile", table


# -- points / lines --------------------------------------------------------


def _value_coordinates(
    centres: np.ndarray, values: np.ndarray, *, along_x: bool
) -> dict[str, np.ndarray]:
    if along_x:
        return {"x": centres, "y": values}
    return {"x": values, "y": centres}


def _panel_points(track: AnnotationTrack, display: Any, **geometry: Any) -> tuple[Any, str, Any]:
    along_x = geometry["along_x"]
    data = _value_coordinates(
        geometry["centres"], np.asarray(display, dtype=np.float64), along_x=along_x
    )
    table = to_column_table(data)
    plot = ggplot() + geom_point(
        data=table,
        mapping=aes(x="x", y="y"),
        size=track.options["point_size"],
        colour=track.options["colour"],
        alpha=track.options["alpha"],
    )
    return plot, "point", table


def _panel_lines(track: AnnotationTrack, display: Any, **geometry: Any) -> tuple[Any, str, Any]:
    along_x = geometry["along_x"]
    data = _value_coordinates(
        geometry["centres"], np.asarray(display, dtype=np.float64), along_x=along_x
    )
    table = to_column_table(data)
    plot = ggplot() + geom_path(
        data=table,
        mapping=aes(x="x", y="y"),
        colour=track.options["colour"],
        linewidth=track.options["linewidth"],
    )
    if track.options["points"]:
        plot = plot + geom_point(
            data=table,
            mapping=aes(x="x", y="y"),
            size=track.options["point_size"],
            colour=track.options["colour"],
        )
    return plot, "path", table


# -- barplot ---------------------------------------------------------------


def _panel_barplot(track: AnnotationTrack, display: Any, **geometry: Any) -> tuple[Any, str, Any]:
    along_x = geometry["along_x"]
    values = np.asarray(display, dtype=np.float64)
    baseline = float(track.options["baseline"])
    lows = geometry["lows"]
    highs = geometry["highs"]
    if along_x:
        data = {"xmin": lows, "xmax": highs, "ymin": np.full(values.size, baseline), "ymax": values}
    else:
        data = {"xmin": np.full(values.size, baseline), "xmax": values, "ymin": lows, "ymax": highs}
    table = to_column_table(data)
    params: dict[str, Any] = {"fill": track.options["fill"]}
    if track.options["colour"] is not None:
        params["colour"] = track.options["colour"]
    plot = ggplot() + geom_rect(
        data=table, mapping=aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax"), **params
    )
    return plot, "rect", table


# -- boxplot ---------------------------------------------------------------


def _panel_boxplot(track: AnnotationTrack, display: Any, **geometry: Any) -> tuple[Any, str, Any]:
    """箱线图：五数（R quantile type 7）+ 1.5×IQR 须线 + 离群点，横纵通用。

    口径与 `stat_boxplot` 一致（同 `ggcore.stat._stat_boxplot`）：`lower` / `upper`
    是 type 7 的四分位，`ymin` / `ymax` 是 `coef × IQR` 栅栏内的最远观测，栅栏外
    的点画成离群点。这里在数据准备阶段算好，用 `geom_rect` / `geom_segment` /
    `geom_point` 直接画，横向（行轨道）与纵向（列轨道）同一套几何。
    """
    along_x = geometry["along_x"]
    values = np.asarray(display, dtype=np.float64)
    centres = geometry["centres"]
    cell_span = geometry["cell_span"]
    width = float(track.options["width"]) * cell_span
    half = 0.5 * width
    cap = 0.25 * width
    coef = float(track.options["coef"])
    box_xmin: list[float] = []
    box_xmax: list[float] = []
    box_ymin: list[float] = []
    box_ymax: list[float] = []
    seg_x: list[float] = []
    seg_y: list[float] = []
    seg_xend: list[float] = []
    seg_yend: list[float] = []
    point_x: list[float] = []
    point_y: list[float] = []
    for ordinal in range(values.shape[0]):
        sample = values[ordinal][np.isfinite(values[ordinal])]
        if sample.size == 0:
            continue
        stats = _box_stats(sample, coef)
        lower, q1, median, q3, upper = (
            stats["lower"],
            stats["q1"],
            stats["median"],
            stats["q3"],
            stats["upper"],
        )
        centre = float(centres[ordinal])
        if along_x:
            box_xmin.append(centre - half)
            box_xmax.append(centre + half)
            box_ymin.append(q1)
            box_ymax.append(q3)
            seg_x.extend([centre, centre, centre, centre - cap, centre + cap])
            seg_y.extend([lower, upper, q1, lower, upper])
            seg_xend.extend([centre, centre, centre, centre - cap, centre + cap])
            seg_yend.extend([q1, q3, median, lower, upper])
            for outlier in stats["outliers"]:
                point_x.append(centre)
                point_y.append(float(outlier))
        else:
            box_xmin.append(q1)
            box_xmax.append(q3)
            box_ymin.append(centre - half)
            box_ymax.append(centre + half)
            seg_x.extend([lower, upper, q1, lower, upper])
            seg_y.extend([centre, centre, centre, centre - cap, centre + cap])
            seg_xend.extend([q1, q3, median, lower, upper])
            seg_yend.extend([centre, centre, centre, centre - cap, centre + cap])
            for outlier in stats["outliers"]:
                point_x.append(float(outlier))
                point_y.append(centre)
    if not box_xmin:
        return ggplot(), None, None
    box_table = to_column_table(
        {
            "xmin": np.asarray(box_xmin, dtype=np.float64),
            "xmax": np.asarray(box_xmax, dtype=np.float64),
            "ymin": np.asarray(box_ymin, dtype=np.float64),
            "ymax": np.asarray(box_ymax, dtype=np.float64),
        }
    )
    plot = ggplot() + geom_rect(
        data=box_table,
        mapping=aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax"),
        fill=track.options["fill"],
        colour=track.options["colour"],
        linewidth=track.options["linewidth"],
    )
    if seg_x:
        segment_table = to_column_table(
            {
                "x": np.asarray(seg_x, dtype=np.float64),
                "y": np.asarray(seg_y, dtype=np.float64),
                "xend": np.asarray(seg_xend, dtype=np.float64),
                "yend": np.asarray(seg_yend, dtype=np.float64),
            }
        )
        plot = plot + geom_segment(
            data=segment_table,
            mapping=aes(x="x", y="y", xend="xend", yend="yend"),
            colour=track.options["colour"],
            linewidth=track.options["linewidth"],
        )
    if point_x:
        point_table = to_column_table(
            {
                "x": np.asarray(point_x, dtype=np.float64),
                "y": np.asarray(point_y, dtype=np.float64),
            }
        )
        plot = plot + geom_point(
            data=point_table,
            mapping=aes(x="x", y="y"),
            size=track.options["outlier_size"],
            colour=track.options["colour"],
        )
    return plot, "boxplot", box_table


def _box_stats(sample: np.ndarray, coef: float) -> dict[str, Any]:
    """`stats::boxplot.stats()` / `stat_boxplot` 的五数与离群点（quantile type 7）。"""
    quantiles = np.quantile(sample, [0.0, 0.25, 0.5, 0.75, 1.0], method="linear")
    iqr = float(quantiles[3] - quantiles[1])
    low_fence = float(quantiles[1] - coef * iqr)
    high_fence = float(quantiles[3] + coef * iqr)
    outliers = sample[(sample < low_fence) | (sample > high_fence)]
    if outliers.size:
        inliers = sample[(sample >= low_fence) & (sample <= high_fence)]
        lower = float(np.min(inliers))
        upper = float(np.max(inliers))
    else:
        lower = float(quantiles[0])
        upper = float(quantiles[4])
    return {
        "lower": lower,
        "q1": float(quantiles[1]),
        "median": float(quantiles[2]),
        "q3": float(quantiles[3]),
        "upper": upper,
        "outliers": outliers,
    }


# -- histogram -------------------------------------------------------------


def _panel_histogram(track: AnnotationTrack, display: Any, **geometry: Any) -> tuple[Any, str, Any]:
    along_x = geometry["along_x"]
    values = np.asarray(display, dtype=np.float64)
    bins = int(track.options["bins"])
    cell_span = geometry["cell_span"]
    fraction = float(track.options["height_fraction"])
    limits = geometry["value_limits"]
    low, high = float(limits[0]), float(limits[1])
    if not math.isfinite(low) or not math.isfinite(high) or high <= low:
        return ggplot(), None, None
    edges = np.linspace(low, high, bins + 1)
    counts = np.zeros((values.shape[0], bins), dtype=np.float64)
    for ordinal in range(values.shape[0]):
        finite = values[ordinal][np.isfinite(values[ordinal])]
        if finite.size == 0:
            continue
        counts[ordinal] = np.histogram(finite, bins=edges)[0]
    if track.options["normalize"] == "group":
        peak = np.max(counts, axis=1, keepdims=True)
        peak[peak == 0] = 1.0
    else:
        overall = float(np.max(counts)) if counts.size else 0.0
        peak = np.full((values.shape[0], 1), overall if overall > 0 else 1.0)
    rect: dict[str, list[float]] = {"xmin": [], "xmax": [], "ymin": [], "ymax": []}
    for ordinal in range(values.shape[0]):
        centre = float(geometry["centres"][ordinal])
        for index in range(bins):
            count = float(counts[ordinal, index])
            if count <= 0:
                continue
            half = 0.5 * fraction * cell_span * count / float(peak[ordinal, 0])
            if along_x:
                rect["xmin"].append(centre - half)
                rect["xmax"].append(centre + half)
                rect["ymin"].append(float(edges[index]))
                rect["ymax"].append(float(edges[index + 1]))
            else:
                rect["xmin"].append(float(edges[index]))
                rect["xmax"].append(float(edges[index + 1]))
                rect["ymin"].append(centre - half)
                rect["ymax"].append(centre + half)
    if not rect["xmin"]:
        return ggplot(), None, None
    table = to_column_table(
        {name: np.asarray(values_, dtype=np.float64) for name, values_ in rect.items()}
    )
    params: dict[str, Any] = {"fill": track.options["fill"]}
    if track.options["colour"] is not None:
        params["colour"] = track.options["colour"]
    plot = ggplot() + geom_rect(
        data=table, mapping=aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax"), **params
    )
    return plot, "rect", table


# -- density ---------------------------------------------------------------


def _panel_density(track: AnnotationTrack, display: Any, **geometry: Any) -> tuple[Any, str, Any]:
    along_x = geometry["along_x"]
    values = np.asarray(display, dtype=np.float64)
    cell_span = geometry["cell_span"]
    fraction = float(track.options["height_fraction"])
    limits = geometry["value_limits"]
    low, high = float(limits[0]), float(limits[1])
    if not math.isfinite(low) or not math.isfinite(high) or high <= low:
        return ggplot(), None, None
    curves: list[tuple[int, np.ndarray, np.ndarray]] = []
    for ordinal in range(values.shape[0]):
        finite = values[ordinal][np.isfinite(values[ordinal])]
        if finite.size < 2:
            continue
        evaluated = _compute_density(
            finite,
            None,
            from_=low,
            to=high,
            bw=track.options["bw"],
            adjust=float(track.options["adjust"]),
            kernel="gaussian",
            n=int(track.options["n"]),
            bounds=(-math.inf, math.inf),
            stat="density",
        )
        grid = np.asarray(evaluated["x"], dtype=np.float64)
        density = np.asarray(evaluated["density"], dtype=np.float64)
        inside = np.isfinite(grid) & np.isfinite(density) & (grid >= low) & (grid <= high)
        if int(np.count_nonzero(inside)) < 2:
            continue
        curves.append((ordinal, grid[inside], density[inside]))
    if not curves:
        return ggplot(), None, None
    peak = max(float(np.max(density)) for _, _, density in curves)
    if peak <= 0.0:
        return ggplot(), None, None
    xs: list[float] = []
    ys: list[float] = []
    groups: list[str] = []
    for ordinal, grid, density in curves:
        centre = float(geometry["centres"][ordinal])
        half = 0.5 * fraction * cell_span * (density / peak)
        if along_x:
            forward_x = centre + half
            backward_x = centre - half
            polygon_x = np.concatenate([forward_x, backward_x[::-1]])
            polygon_y = np.concatenate([grid, grid[::-1]])
        else:
            forward_y = centre + half
            backward_y = centre - half
            polygon_x = np.concatenate([grid, grid[::-1]])
            polygon_y = np.concatenate([forward_y, backward_y[::-1]])
        xs.extend(polygon_x.tolist())
        ys.extend(polygon_y.tolist())
        groups.extend([str(ordinal)] * int(polygon_x.size))
    table = to_column_table({"x": xs, "y": ys, "group": groups})
    params: dict[str, Any] = {"fill": track.options["fill"]}
    if track.options["colour"] is not None:
        params["colour"] = track.options["colour"]
        params["linewidth"] = track.options["linewidth"]
    plot = ggplot() + geom_polygon(data=table, mapping=aes(x="x", y="y", group="group"), **params)
    return plot, "polygon", table


# -- text ------------------------------------------------------------------


def _panel_text(track: AnnotationTrack, display: Any, **geometry: Any) -> tuple[Any, str, Any]:
    along_x = geometry["along_x"]
    thickness = geometry["thickness"]
    centres = geometry["centres"]
    labels = [str(value) for value in np.asarray(display, dtype=object).tolist()]
    if along_x:
        data = {"x": centres, "y": np.full(centres.size, 0.5 * thickness), "label": labels}
    else:
        data = {"x": np.full(centres.size, 0.5 * thickness), "y": centres, "label": labels}
    table = to_column_table(data)
    plot = ggplot() + geom_text(
        data=table,
        mapping=aes(x="x", y="y", label="label"),
        size=track.options["font_size"],
        colour=track.options["colour"],
        angle=track.options["angle"],
        **{"size.unit": "pt"},
    )
    return plot, "text", table


# -- image -----------------------------------------------------------------


def _panel_image(track: AnnotationTrack, display: Any, **geometry: Any) -> tuple[Any, str, Any]:
    along_x = geometry["along_x"]
    lows = geometry["lows"]
    highs = geometry["highs"]
    thickness = geometry["thickness"]
    sources = display if display is not None else ()
    plot = ggplot()
    for ordinal, source in enumerate(sources):
        if source is None:
            continue
        if along_x:
            bounds = {
                "xmin": float(lows[ordinal]),
                "xmax": float(highs[ordinal]),
                "ymin": 0.0,
                "ymax": float(thickness),
            }
        else:
            bounds = {
                "xmin": 0.0,
                "xmax": float(thickness),
                "ymin": float(lows[ordinal]),
                "ymax": float(highs[ordinal]),
            }
        plot = plot + geom_image(source, interpolate=track.options["interpolate"], **bounds)
    return plot, "image", None


# -- block -----------------------------------------------------------------


def _panel_block(track: AnnotationTrack, display: Any, **geometry: Any) -> tuple[Any, str, Any]:
    along_x = geometry["along_x"]
    labels = np.asarray(display, dtype=object)
    lows = geometry["lows"]
    highs = geometry["highs"]
    thickness = geometry["thickness"]
    runs = _label_runs(labels)
    xmin: list[float] = []
    xmax: list[float] = []
    ymin: list[float] = []
    ymax: list[float] = []
    centres: list[float] = []
    run_labels: list[str] = []
    for start, stop, label in runs:
        if along_x:
            xmin.append(float(lows[start]))
            xmax.append(float(highs[stop - 1]))
            ymin.append(0.0)
            ymax.append(float(thickness))
            centres.append(0.5 * float(lows[start] + highs[stop - 1]))
        else:
            xmin.append(0.0)
            xmax.append(float(thickness))
            ymin.append(float(lows[start]))
            ymax.append(float(highs[stop - 1]))
            centres.append(0.5 * float(lows[start] + highs[stop - 1]))
        run_labels.append(label)
    table = to_column_table(
        {
            "xmin": np.asarray(xmin, dtype=np.float64),
            "xmax": np.asarray(xmax, dtype=np.float64),
            "ymin": np.asarray(ymin, dtype=np.float64),
            "ymax": np.asarray(ymax, dtype=np.float64),
            "block": run_labels,
        }
    )
    plot = ggplot() + geom_rect(
        data=table,
        mapping=aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax", fill="block"),
    )
    if track.options["border"] is not None:
        plot = plot + geom_rect(
            data=table,
            mapping=aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax"),
            colour=track.options["border"],
            fill=None,
        )
    if track.options["show_label"] and run_labels:
        if along_x:
            text = {"x": np.asarray(centres), "y": np.full(len(centres), 0.5 * thickness)}
        else:
            text = {"x": np.full(len(centres), 0.5 * thickness), "y": np.asarray(centres)}
        text["label"] = run_labels
        text_table = to_column_table(text)
        plot = plot + geom_text(
            data=text_table,
            mapping=aes(x="x", y="y", label="label"),
            size=track.options["font_size"],
            colour=track.options["text_colour"],
            **{"size.unit": "pt"},
        )
    return _attach_scale(plot, track), "rect", table


# -- empty -----------------------------------------------------------------


def _panel_empty(track: AnnotationTrack, display: Any, **geometry: Any) -> tuple[Any, None, None]:
    del track, display, geometry
    return ggplot(), None, None


# -- summary ---------------------------------------------------------------


def _panel_summary(track: AnnotationTrack, display: Any, **geometry: Any) -> tuple[Any, str, Any]:
    along_x = geometry["along_x"]
    thickness = geometry["thickness"]
    lows = geometry["lows"]
    highs = geometry["highs"]
    values = np.asarray(display, dtype=np.float64)
    n = values.shape[0]
    groups = track.options["group"]
    blocks = _summary_blocks(groups, n)
    xs: list[float] = []
    ys: list[float] = []
    labels: list[str] = []
    for start, stop, label in blocks:
        sample = values[start:stop].ravel()
        text = _summary_text(sample, track)
        if label:
            text = f"{label}{track.options['sep']}{text}"
        centre = 0.5 * float(lows[start] + highs[stop - 1])
        if along_x:
            xs.append(centre)
            ys.append(0.5 * thickness)
        else:
            xs.append(0.5 * thickness)
            ys.append(centre)
        labels.append(text)
    table = to_column_table({"x": np.asarray(xs), "y": np.asarray(ys), "label": labels})
    plot = ggplot() + geom_text(
        data=table,
        mapping=aes(x="x", y="y", label="label"),
        size=track.options["font_size"],
        colour=track.options["colour"],
        **{"size.unit": "pt"},
    )
    return plot, "text", table


_PANEL_BUILDERS: Mapping[str, Any] = {
    "simple": _panel_simple,
    "points": _panel_points,
    "lines": _panel_lines,
    "barplot": _panel_barplot,
    "boxplot": _panel_boxplot,
    "histogram": _panel_histogram,
    "density": _panel_density,
    "text": _panel_text,
    "numeric": _panel_numeric,
    "image": _panel_image,
    "block": _panel_block,
    "empty": _panel_empty,
    "summary": _panel_summary,
}


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------


def _fill_values(track: AnnotationTrack, display: Any) -> np.ndarray:
    values = np.asarray(display, dtype=np.float64)
    if track.numeric:
        return values
    levels = track.levels
    assert levels is not None
    out = np.empty(values.size, dtype=object)
    for index, code in enumerate(values.tolist()):
        out[index] = None if not math.isfinite(float(code)) else levels[int(code)]
    return out


def _label_runs(labels: np.ndarray) -> list[tuple[int, int, str]]:
    runs: list[tuple[int, int, str]] = []
    if labels.size == 0:
        return runs
    start = 0
    current = _label_text(labels[0])
    for index in range(1, labels.size):
        value = _label_text(labels[index])
        if value != current:
            runs.append((start, index, current))
            start = index
            current = value
    runs.append((start, labels.size, current))
    return runs


def _label_text(value: Any) -> str:
    if value is None:
        return "NA"
    return str(value)


def _summary_blocks(group: Any, n: int) -> list[tuple[int, int, str]]:
    if group is None:
        return [(0, n, "")]
    if isinstance(group, str):
        if group != "index":
            raise HeatmapError(
                f"summary 的 group 只能是 None / 'index' / 长度与轴位相同的分组序列，收到 {group!r}"
            )
        return [(index, index + 1, "") for index in range(n)]
    try:
        items = list(group)
    except TypeError as exc:
        raise HeatmapError("summary 的 group 只能是 None / 'index' / 分组序列") from exc
    if len(items) != n:
        raise HeatmapError(f"summary 的 group 有 {len(items)} 个，轨道有 {n} 个轴位")
    runs: list[tuple[int, int, str]] = []
    start = 0
    current = _label_text(items[0])
    for index in range(1, n):
        value = _label_text(items[index])
        if value != current:
            runs.append((start, index, current))
            start = index
            current = value
    runs.append((start, n, current))
    return runs


def _summary_text(values: np.ndarray, track: AnnotationTrack) -> str:
    stat = track.options["stat"]
    digits = int(track.options["digits"])
    finite = _finite_values(values)
    if finite.size == 0:
        return "NA"
    count = int(finite.size)
    mean = float(np.mean(finite))
    median = float(np.median(finite))
    sd = float(np.std(finite, ddof=1)) if count > 1 else math.nan
    q1, q3 = (float(value) for value in np.quantile(finite, [0.25, 0.75], method="linear"))
    if stat == "count":
        return f"n = {count}"
    if stat == "mean":
        return f"mean = {_format_number(mean, digits)}"
    if stat == "median":
        return f"median = {_format_number(median, digits)}"
    if stat == "median_iqr":
        return (
            f"median = {_format_number(median, digits)}"
            f"{track.options['sep']}IQR = [{_format_number(q1, digits)}, "
            f"{_format_number(q3, digits)}]"
        )
    spread = "NA" if not math.isfinite(sd) else _format_number(sd, digits)
    return f"mean = {_format_number(mean, digits)}{track.options['sep']}sd = {spread}"


def _format_number(value: float, digits: int) -> str:
    if not math.isfinite(value):
        return "NA"
    return f"{value:.{digits}f}"


def _format_value(value: float, template: str) -> str:
    if not math.isfinite(value):
        return "NA"
    try:
        return template.format(value)
    except (IndexError, KeyError, ValueError) as exc:  # pragma: no cover - 已校验 str
        raise HeatmapError(f"numeric 轨道的 format 无法格式化 {value!r}：{template!r}") from exc


# -- 数值校验 ---------------------------------------------------------------


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float, np.integer, np.floating)) and not isinstance(
        value, (bool, np.bool_)
    )


def _positive_number(value: Any, name: str) -> float:
    if not _is_number(value):
        raise HeatmapError(f"{name} 必须是数值，收到 {value!r}")
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise HeatmapError(f"{name} 必须是正的有限数值，收到 {value!r}")
    return number


def _non_negative_number(value: Any, name: str) -> float:
    if not _is_number(value):
        raise HeatmapError(f"{name} 必须是数值，收到 {value!r}")
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise HeatmapError(f"{name} 必须是非负的有限数值，收到 {value!r}")
    return number


def _unit_interval(value: Any, name: str) -> float:
    if not _is_number(value):
        raise HeatmapError(f"{name} 必须是数值，收到 {value!r}")
    number = float(value)
    if not math.isfinite(number) or not 0.0 <= number <= 1.0:
        raise HeatmapError(f"{name} 必须在 [0, 1]，收到 {value!r}")
    return number


def _limit_pair(value: Any, name: str) -> tuple[float, float]:
    if isinstance(value, (str, bytes)):
        raise HeatmapError(f"{name} 必须是长度 2 的数值序列，收到 {value!r}")
    try:
        items = list(value)
    except TypeError as exc:
        raise HeatmapError(f"{name} 必须是长度 2 的数值序列，收到 {value!r}") from exc
    if len(items) != 2:
        raise HeatmapError(f"{name} 必须是长度 2 的数值序列，收到 {len(items)} 个")
    numbers = []
    for item in items:
        if not _is_number(item):
            raise HeatmapError(f"{name} 的每一项必须是数值，收到 {item!r}")
        number = float(item)
        if not math.isfinite(number):
            raise HeatmapError(f"{name} 必须是有限数值，收到 {item!r}")
        numbers.append(number)
    low, high = numbers
    if low >= high:
        raise HeatmapError(f"{name} 必须严格递增（low < high），收到 {value!r}")
    return (low, high)


def type_name(value: Any) -> str:
    """错误信息里的类型名（`module.qualname`）。"""
    kind = type(value)
    return f"{kind.__module__}.{kind.__qualname__}"
