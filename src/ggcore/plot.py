"""`ggplot()` 对象、`+` 组合（`gg_add`）与克隆语义。

    p = ggplot(mpg, aes(x="displ", y="hwy"))
    p + geom_point()                 # 新对象；p 的 layers 仍是空
    p.geom_point()                   # 同一个注册表项的别名

三件事在这里落地：

1. **字段对齐 ggplot2 4.0.3 的 ggplot 对象**：`data / mapping / layers / scales /
   guides / theme / coordinates / facet / labels`（另加 `position`，见下）。构造
   时不认识的 kwarg 直接报错，避免拼错字段名后带着空字段一路走到深层。
2. **`gg_add(plot, component)` 双参数分派**：`functools.singledispatch` 只按第一
   个参数分派，所以这里叠了两层——外层按 plot（`gg_add.register(ggplot)`），内层
   按 component（layer / scale / theme / coord / facet / guide / labels 各一格，
   未登记的类型落到 `object` 的报错分支）。`ggplot.__add__` 只是它的糖。
3. **克隆语义**：`p + x` 永远返回新对象，可变容器（list / dict）复制，不可变值
   （data 引用、`Aes`、各组件对象）共享。

`position` 字段是 gg4py 保留的 plot 级默认位置调整（上游把 position 放在 layer
上）；M1-1 只保存它，语义由后续任务使用。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from functools import singledispatch
from typing import Any

from ggcore import registry
from ggcore.aes import Aes, as_aes, frozen_mapping
from ggcore.aes import aes as aes
from ggcore.aes import after_stat as after_stat
from ggcore.annotations import LogticksAnnotation as LogticksAnnotation
from ggcore.annotations import annotate as annotate
from ggcore.annotations import annotation_borders as annotation_borders
from ggcore.annotations import annotation_logticks as annotation_logticks
from ggcore.annotations import annotation_raster as annotation_raster
from ggcore.annotations import borders as borders
from ggcore.arrow import arrow as arrow
from ggcore.axis import dup_axis as dup_axis
from ggcore.axis import sec_axis as sec_axis
from ggcore.components import Coord, Facet, Guide, Guides, Labels, Scale, Theme
from ggcore.coord import coord_munch as coord_munch
from ggcore.facet import label_both as label_both
from ggcore.facet import label_context as label_context
from ggcore.facet import label_parsed as label_parsed
from ggcore.facet import label_value as label_value
from ggcore.facet import labeller as labeller
from ggcore.fills import linear_gradient as linear_gradient
from ggcore.fills import radial_gradient as radial_gradient
from ggcore.fills import tile_pattern as tile_pattern
from ggcore.geom.signif import annotate_signif as annotate_signif

# SIL-745：NAMESPACE 里这些导出不是「可加到图上的组件」（全局主题状态、4.0 的
# theme_sub_* 简写、guide 的协议钩子），所以不进注册表，也不该被
# `registered("theme")` 当成一套主题。它们在这里挂到公开命名空间，
# `tools/gates/api_coverage.py` 按 NAMESPACE 逐个核对名字。
from ggcore.guide import guide_colorbar as guide_colorbar
from ggcore.guide import guide_custom as guide_custom
from ggcore.guide import guide_gengrob as guide_gengrob
from ggcore.guide import guide_geom as guide_geom
from ggcore.guide import guide_merge as guide_merge
from ggcore.guide import guide_train as guide_train
from ggcore.guide import guide_transform as guide_transform
from ggcore.layer import Layer, LayerGroup, Position
from ggcore.legend_draw import KeyGlyph as KeyGlyph
from ggcore.legend_draw import draw_key_abline as draw_key_abline
from ggcore.legend_draw import draw_key_blank as draw_key_blank
from ggcore.legend_draw import draw_key_boxplot as draw_key_boxplot
from ggcore.legend_draw import draw_key_crossbar as draw_key_crossbar
from ggcore.legend_draw import draw_key_dotplot as draw_key_dotplot
from ggcore.legend_draw import draw_key_label as draw_key_label
from ggcore.legend_draw import draw_key_linerange as draw_key_linerange
from ggcore.legend_draw import draw_key_path as draw_key_path
from ggcore.legend_draw import draw_key_point as draw_key_point
from ggcore.legend_draw import draw_key_pointrange as draw_key_pointrange
from ggcore.legend_draw import draw_key_polygon as draw_key_polygon
from ggcore.legend_draw import draw_key_rect as draw_key_rect
from ggcore.legend_draw import draw_key_smooth as draw_key_smooth
from ggcore.legend_draw import draw_key_text as draw_key_text
from ggcore.legend_draw import draw_key_timeseries as draw_key_timeseries
from ggcore.legend_draw import draw_key_vline as draw_key_vline
from ggcore.legend_draw import draw_key_vpath as draw_key_vpath
from ggcore.scales import NewScale
from ggcore.scales import label_math as label_math
from ggcore.scales import new_scale as new_scale
from ggcore.scales import new_scale_colour as new_scale_colour
from ggcore.scales import new_scale_fill as new_scale_fill
from ggcore.scales import scale_type as scale_type
from ggcore.theme import merge_theme, theme_get
from ggcore.theme import theme_replace as theme_replace
from ggcore.theme import theme_set as theme_set
from ggcore.theme import theme_sub_axis as theme_sub_axis
from ggcore.theme import theme_sub_axis_bottom as theme_sub_axis_bottom
from ggcore.theme import theme_sub_axis_left as theme_sub_axis_left
from ggcore.theme import theme_sub_axis_right as theme_sub_axis_right
from ggcore.theme import theme_sub_axis_top as theme_sub_axis_top
from ggcore.theme import theme_sub_axis_x as theme_sub_axis_x
from ggcore.theme import theme_sub_axis_y as theme_sub_axis_y
from ggcore.theme import theme_sub_legend as theme_sub_legend
from ggcore.theme import theme_sub_panel as theme_sub_panel
from ggcore.theme import theme_sub_plot as theme_sub_plot
from ggcore.theme import theme_sub_strip as theme_sub_strip
from ggcore.theme import theme_update as theme_update

__all__: list[str] = []


class ggplot:
    """一张图的语法对象：数据 + 映射 + 组件列表。

    所有字段都可以直接读；改动走 `+`（返回克隆）而不是原地写入。
    """

    def __init__(
        self,
        data: Any = None,
        mapping: Aes | Mapping[str, Any] | None = None,
        *,
        layers: list[Layer] | None = None,
        scales: Mapping[str, Scale] | None = None,
        guides: Mapping[str, Guide] | None = None,
        theme: Theme | None = None,
        coordinates: Coord | None = None,
        facet: Facet | None = None,
        labels: Mapping[str, Any] | None = None,
        position: Position | None = None,
        annotations: tuple[Any, ...] | list[Any] | None = None,
        **kwargs: Any,
    ) -> None:
        if kwargs:
            unknown = ", ".join(sorted(kwargs))
            known = (
                "data, mapping, layers, scales, guides, theme, coordinates, facet, labels, "
                "position, annotations"
            )
            raise TypeError(f"ggplot() 不认识这些参数：{unknown}；可用字段：{known}")
        self.data = data
        self.mapping = as_aes(mapping)
        self.layers: list[Layer] = list(layers) if layers is not None else []
        self.scales: dict[str, Scale] = dict(scales) if scales is not None else {}
        self.guides: dict[str, Guide] = dict(guides) if guides is not None else {}
        # 默认主题是 `theme_get()`（初值 theme_grey()；`theme_set()` 之后是新的
        # 全局默认）。`p + theme_void()` 这类完整主题整份替换它（merge_theme
        # 的语义），局部 theme() 只合并元素。
        self.theme: Theme = theme if theme is not None else theme_get()
        self.coordinates: Coord = coordinates if coordinates is not None else Coord("cartesian")
        self.facet: Facet = facet if facet is not None else Facet("null")
        self.labels: dict[str, Any] = dict(frozen_mapping(labels)) if labels is not None else {}
        self.position: Position | None = position
        #: `annotation_*()` 的集合（M2-S2）：不参与图层流水线，scene 的轴阶段绘制。
        self.annotations: list[Any] = list(annotations or [])
        #: `+ new_scale_colour()` 的代次计数与历史 `(代次, 美学)`（SIL-1232）。
        #: 图层在加入时记下当时的代次（`Layer.scale_key`），流水线再按历史把
        #: 它解析成「这一层的美学属于哪一代标度」。不调用 `new_scale_*()` 时
        #: 两者都为空，图层 `scale_key == ""`，走原路径。
        self.scale_key_gen: int = 0
        self.scale_key_history: list[tuple[int, str]] = []

    # -- 克隆 ---------------------------------------------------------------

    def clone(self) -> ggplot:
        """复制一份：可变容器新开，不可变值原样共享。"""
        clone = type(self).__new__(type(self))
        clone.data = self.data
        clone.mapping = self.mapping
        clone.layers = list(self.layers)
        clone.scales = dict(self.scales)
        clone.guides = dict(self.guides)
        clone.theme = self.theme
        clone.coordinates = self.coordinates
        clone.facet = self.facet
        clone.labels = dict(self.labels)
        clone.position = self.position
        clone.annotations = list(self.annotations)
        clone.scale_key_gen = self.scale_key_gen
        clone.scale_key_history = list(self.scale_key_history)
        return clone

    def active_scale_key(self, aesthetic: str) -> str:
        """该美学当前那一代标度的后缀（`""` 是原路径，`"@1"` 是第 1 次 new_scale）。"""
        name = "colour" if aesthetic == "color" else aesthetic
        for generation, item in reversed(self.scale_key_history):
            if item == name:
                return f"@{generation}"
        return ""

    def __add__(self, component: Any) -> Any:
        return gg_add(self, component)

    # -- 多图组合（M3-1 / SIL-1001）------------------------------------------
    # `|` 并排、`/` 上下；Python 的优先级是 `/`/`*` > `+` > `|`，与 patchwork 的
    # 推荐写法 `(p1 | p2) / p3` 一致。`*` 未实现（见 Patchwork.__mul__）。

    def __or__(self, other: Any) -> Any:
        from ggcore.composition import wrap_plots

        return wrap_plots(self, other, nrow=1)

    def __truediv__(self, other: Any) -> Any:
        from ggcore.composition import wrap_plots

        return wrap_plots(self, other, ncol=1)

    def __mul__(self, other: Any) -> Any:
        from ggcore.composition import Patchwork

        return Patchwork.__mul__(self, other)  # type: ignore[arg-type]

    __rmul__ = __mul__

    # -- 调试摘要 -----------------------------------------------------------

    def __repr__(self) -> str:
        rows_cols = _data_shape(self.data)
        if self.data is None:
            data = "None"
        elif rows_cols is None:
            data = "?"
        else:
            data = f"{rows_cols[0]}×{rows_cols[1]}"
        keys = ", ".join(self.mapping)
        return f"<ggplot: data={data}, layers={len(self.layers)}, mapping=[{keys}]>"


def _data_shape(data: Any) -> tuple[int, int] | None:
    """data 的 (行数, 列数)。认 DataFrame 的 `shape`、`nrows`+`columns()`、dict。"""
    if data is None or isinstance(data, (str, bytes)):
        return None

    nrows = getattr(data, "nrows", None)
    columns = getattr(data, "columns", None)
    if isinstance(nrows, int) and columns is not None:
        try:
            names = columns() if callable(columns) else columns
            return (nrows, len(names))
        except TypeError:
            return None

    shape = getattr(data, "shape", None)
    if isinstance(shape, tuple) and len(shape) == 2 and all(isinstance(v, int) for v in shape):
        return (shape[0], shape[1])

    if isinstance(data, Mapping):
        count = len(data)
        if count == 0:
            return (0, 0)
        first = next(iter(data.values()), None)
        try:
            rows = len(first)
        except TypeError:
            rows = 1
        return (rows, count)

    return None


@singledispatch
def gg_add(plot: Any, component: Any) -> Any:
    """把 `component` 加到 `plot` 上，返回新对象。

    外层按 plot 类型分派；目前只有 `ggplot` 一格，其它类型直接报错。
    """
    raise TypeError(
        f"gg_add() 不支持 {type(plot).__name__} 作为 plot；第一个参数必须是 ggplot() 对象"
    )


@gg_add.register(ggplot)
def _gg_add_ggplot(plot: ggplot, component: Any) -> Any:
    if component is None:
        # ggplot2 的 `p + NULL` 是空操作；这里同样不改变 p，但仍返回新对象。
        return plot.clone()
    # M3-1：`p + p2` / `p + plot_layout(...)` / `p + plot_spacer()` 进组合层；
    # 其余组件（layer / scale / theme / coord / facet / guide）仍走单图分派。
    from ggcore.composition import PatchLayout, is_composable

    if isinstance(component, PatchLayout) or is_composable(component):
        from ggcore.composition import Patchwork

        return Patchwork(plots=(plot,)) + component
    return _add_component(component, plot)


@singledispatch
def _add_component(component: Any, plot: ggplot) -> ggplot:
    """内层按 component 类型分派（双参数分派的第二半）。"""
    raise TypeError(
        f"不能把 {type(component).__name__} 加到 ggplot 上；"
        "可加的类型：Layer / Scale / Theme / Coord / Facet / Guide / Labels / Position"
    )


@_add_component.register(Layer)
def _add_layer(component: Layer, plot: ggplot) -> ggplot:
    new = plot.clone()
    # SIL-1232：`+ new_scale_*()` 之后加入的图层记下当时的代次；解析成具体
    # 美学 → 标度 key 由 `ggcore.build.layer_scale_keys()` 做。没有 new_scale
    # 时 `scale_key_gen == 0`，图层原样加入（对象共享、`scale_key` 为空）。
    if new.scale_key_gen and not component.scale_key:
        component = replace(component, scale_key=str(new.scale_key_gen))
    new.layers.append(component)
    # `geom_sf()` 的返回值带 `coord_sf(default = TRUE)`（R/geom-sf.R）：
    # 当前坐标还是默认 cartesian 时自动换成 coord_sf；用户之后显式加 coord_*
    # 仍然覆盖它（`+` 的顺序就是 R 的添加顺序）。
    if (
        component.geom.name == "sf"
        and getattr(plot.coordinates, "name", "") == "cartesian"
        and not getattr(plot.coordinates, "params", {})
    ):
        new.coordinates = Coord("sf", {"default": True})
    return new


@_add_component.register(LayerGroup)
def _add_layer_group(component: LayerGroup, plot: ggplot) -> ggplot:
    """`p + group`：按顺序逐层追加（等价于 `p + layer1 + layer2 …`）。

    `annotate_signif()` 这类「一次调用给多图层」的标注用它交付；组本身不可变，
    所以同一组可以加到多张图上。
    """
    new = plot
    for layer in component.layers:
        new = _add_layer(layer, new)
    return new


@_add_component.register(Scale)
def _add_scale(component: Scale, plot: ggplot) -> ggplot:
    new = plot.clone()
    # SIL-1232：`new_scale_colour()` 之后再写的 `scale_colour_*()` 配置的是新
    # 一代色阶（键 `colour@<代>`），不会覆盖之前那一套。
    suffix = plot.active_scale_key(component.key)
    new.scales[component.key + suffix] = component
    return new


@_add_component.register(NewScale)
def _add_new_scale(component: NewScale, plot: ggplot) -> ggplot:
    """`p + new_scale_colour()`：给后续图层另起一代标度（不碰已有图层）。"""
    new = plot.clone()
    new.scale_key_gen += 1
    new.scale_key_history.append((new.scale_key_gen, component.aesthetic))
    return new


@_add_component.register(Theme)
def _add_theme(component: Theme, plot: ggplot) -> ggplot:
    new = plot.clone()
    new.theme = merge_theme(plot.theme, component)
    return new


@_add_component.register(Coord)
def _add_coord(component: Coord, plot: ggplot) -> ggplot:
    new = plot.clone()
    new.coordinates = component
    return new


@_add_component.register(Facet)
def _add_facet(component: Facet, plot: ggplot) -> ggplot:
    new = plot.clone()
    new.facet = component
    return new


@_add_component.register(Guide)
def _add_guide(component: Guide, plot: ggplot) -> ggplot:
    new = plot.clone()
    new.guides[component.key] = component
    return new


@_add_component.register(Guides)
def _add_guides(component: Guides, plot: ggplot) -> ggplot:
    """`p + guides(colour = "none", size = guide_legend(...))`。

    后加的条目替换先加的（与 `plot.scales` 同一口径）；值为 `None` 的条目表示
    「取消 plot 级设置、回落到 `scale_*(guide=)`」，与 R 的 `guides(colour = NULL)`
    一致。
    """
    new = plot.clone()
    new.guides.update(component.entries)
    return new


@_add_component.register(Labels)
def _add_labels(component: Labels, plot: ggplot) -> ggplot:
    new = plot.clone()
    new.labels.update(component.values)
    return new


@_add_component.register(LogticksAnnotation)
def _add_annotation(component: Any, plot: ggplot) -> ggplot:
    new = plot.clone()
    new.annotations.append(component)
    return new


@_add_component.register(Position)
def _add_position(component: Position, plot: ggplot) -> ggplot:
    """`p + position_dodge()`：记成 plot 级默认位置调整。

    上游 4.0.3 会直接报「Can't add `position_dodge()` to a <ggplot> object」；
    gg4py 的 ggplot 对象保留了 `position` 字段（M1-1），注册表的「两个入口」
    因此对 position 也成立。图层自己的 `Layer.position` 仍是流水线真正读取的
    那一份（见 docs/notes/position.md「差异面」）。
    """
    new = plot.clone()
    new.position = component
    return new


# 注册表 → ggplot 的方法（`p.geom_point()` 与 `p + geom_point()` 同一实现）。
registry.bind_plot(ggplot)


def guides(*args: Any, **kwargs: Any) -> Guides:
    """`guides(colour = "none", size = guide_legend(nrow = 2))`（M2-2）。

    对齐 ggplot2 4.0.3 的 `guides()`：

    - 键可以是**美学名**（`"colour"` / `"fill"` / `"size"` …），也可以是自定义
      guide 的自由名字（`guides(custom = guide_custom(...))`）；
    - 值可以是字符串（`"none"` / `"legend"` / `"colourbar"`）、注册表组件
      （`registry.guide_legend(...)`）或 `ggcore.guide` 的实现对象；
    - `guides(colour = None)` 取消 plot 级设置、回落到 `scale_*(guide = )`
      （R 的 `guides(colour = NULL)`）；`False` 是老写法，按 `"none"` 处理；
    - 也可以传一份 dict（R 的 `guides(list(colour = "none"))`）。
    """
    entries: dict[str, Any] = {}
    if len(args) > 1:
        raise TypeError(f"guides() 最多接受一个位置参数，收到 {len(args)} 个")
    if args:
        first = args[0]
        if isinstance(first, Guides):
            entries.update(first.entries)
        elif isinstance(first, Mapping):
            entries.update(first)
        else:
            raise TypeError(f"guides() 的位置参数必须是 dict / Guides，收到 {first!r}")
    entries.update(kwargs)
    normalised: dict[str, Any] = {}
    for key, value in entries.items():
        name = _rename_aesthetic(str(key))
        if value is False:
            # 3.3.4 起 `FALSE` 是 `"none"` 的弃用写法，语义保留。
            value = "none"
        normalised[name] = value
    return Guides(normalised)


# M3-2：sf 的文字 / 标签图层不是独立几何（内部是 text / label 图层），
# 注册表里没有它们的名字，这里显式转发。
geom_sf_text = registry.geom_sf_text
geom_sf_label = registry.geom_sf_label


def update_geom_defaults(geom: str, new: Any = None) -> None:
    """`update_geom_defaults("point", aes(colour = "blue"))`（M3-2）。"""
    registry.update_geom_defaults(geom, new)


def _rename_aesthetic(name: str) -> str:
    """`color` → `colour`（R 的 `rename_aes()` 对这两个别名同口径）。"""
    return "colour" if name == "color" else name


# --- 多图合并（M3-1，SIL-999 / SIL-1000）-----------------------------------
# 两者都在 `ggcore` 的合并层，不把 `build` / `gtable` 的重量级 import 拉进
# `ggcore.plot` 的模块级命名空间（`ggplot` 对象本身不需要它们）。
def plot_gtable(
    plot: Any,
    *,
    metrics: Any = None,
    width_in: float = 7.0,
    height_in: float = 7.0,
) -> Any:
    """`ggplotGrob()` 的对等物：一张可合并的 unit-based 整页 gtable（SIL-999）。

    实现与口径见 `ggcore.plot_gtable` 与 `docs/notes/gtable.md`。单图渲染仍走
    `ggcore.geom.scene` 的 `PlotLayout` 路径；这张表服务多图合并。
    """
    from ggcore.plot_gtable import plot_gtable as _plot_gtable

    return _plot_gtable(plot, metrics=metrics, width_in=width_in, height_in=height_in)


# 模块级函数与 registry 里的**同一个函数对象**（两个入口，一条注册表）。
# label 的入口叫 `labs`，没有前缀，其余形如 `geom_point` / `scale_x_log10`。
def _export_registry_entries() -> list[str]:
    # `sec_axis` / `dup_axis` 不是注册表项（没有 coord_/scale_ 前缀），
    # 但用户从 `ggcore.plot` 取它们最顺手，与 ggplot2 的用法一致（M2-1）。
    names = [
        "aes",
        "after_stat",
        "arrow",
        "ggplot",
        "gg_add",
        "plot_gtable",
        "guides",
        "new_scale",
        "new_scale_colour",
        "new_scale_fill",
        "coord_munch",
        "sec_axis",
        "dup_axis",
        "update_geom_defaults",
        "geom_sf_text",
        "geom_sf_label",
    ]
    for kind in registry.KINDS:
        for name in registry.registered(kind):
            entry = registry.entry_name(kind, name)
            globals()[entry] = getattr(registry, entry)
            names.append(entry)
    return names


__all__ = _export_registry_entries()

# SIL-1230（B3-SIGNIF）：`annotate_signif()` 与 `annotate()` 同层——把「括号 3 段
# segment + 1 个 text」作为一组图层一次加到图上。符号映射由调用方传入，这里只做
# 几何与文本排布，不引入任何统计检验。
__all__.append("annotate_signif")

# M3-1（SIL-1000）：`align_scales()` 是多图合并的 pre-IR 层入口，与 `ggplot()` /
# `gg_add()` 同层，所以挂在 `ggcore.plot` 的公开面上（顶层 `gg4py.align_scales`
# 由同一份 `__all__` 自动提升）。这里是模块末尾的延迟导入：`ggcore.align` 会
# import `ggcore.build`，放在顶部会让 `ggcore.build` 反向看到半初始化的本模块。
from ggcore.align import align_scales as align_scales  # noqa: E402

__all__.append("align_scales")

# M3-1（SIL-1001）：组合 API（`wrap_plots` / `plot_layout` / `plot_spacer`）与
# `Patchwork` 同层挂在 `ggcore.plot`，顶层 `gg4py.*` 由 `__all__` 自动提升。
from ggcore.composition import GuideArea as GuideArea  # noqa: E402
from ggcore.composition import GuideLayout as GuideLayout  # noqa: E402
from ggcore.composition import PatchLayout as PatchLayout  # noqa: E402
from ggcore.composition import Patchwork as Patchwork  # noqa: E402
from ggcore.composition import Spacer as Spacer  # noqa: E402
from ggcore.composition import guide_area as guide_area  # noqa: E402
from ggcore.composition import insert_bottom as insert_bottom  # noqa: E402
from ggcore.composition import insert_left as insert_left  # noqa: E402
from ggcore.composition import insert_right as insert_right  # noqa: E402
from ggcore.composition import insert_top as insert_top  # noqa: E402
from ggcore.composition import plot_layout as plot_layout  # noqa: E402
from ggcore.composition import plot_spacer as plot_spacer  # noqa: E402
from ggcore.composition import set_guide_area as set_guide_area  # noqa: E402
from ggcore.composition import set_guide_layout as set_guide_layout  # noqa: E402
from ggcore.composition import set_panel_spacing as set_panel_spacing  # noqa: E402
from ggcore.composition import wrap_plots as wrap_plots  # noqa: E402

__all__ += [
    "GuideArea",
    "GuideLayout",
    "PatchLayout",
    "Patchwork",
    "Spacer",
    "guide_area",
    "insert_bottom",
    "insert_left",
    "insert_right",
    "insert_top",
    "plot_layout",
    "plot_spacer",
    "set_guide_area",
    "set_guide_layout",
    "set_panel_spacing",
    "wrap_plots",
]
