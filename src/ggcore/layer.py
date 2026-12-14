"""图层对象：`Layer` 与 `Geom` / `Stat` / `Position` 的骨架。

M1-1 的图层只是**结构化数据**：`geom_point(...)` 这类构造器（由
`ggcore.registry` 生成）返回一个 :class:`Layer`，**不画图**。真正把它们变成
IR 的六阶段流水线是 M1-3，`Geom.draw()` 的实现是 M1-7。

约定：

- 所有对象都不可变（frozen dataclass + 冻结的映射），所以图层列表里的元素
  可以在 `p + q` 的克隆之间安全共享；
- `Layer.params` 存几何参数（`size=3`、`bins=30` 等）的原始值，交给后续阶段
  解释，这里不校验；
- `show_legend=None` 表示「自动」（对应 ggplot2 的 `NA`）；也可以给逐美学的
  `Mapping[str, bool | None]`（`{"colour": None, "alpha": False}`）。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType, MemberDescriptorType
from typing import Any, ClassVar

from ggcore.aes import Aes, as_aes, frozen_mapping

__all__ = [
    "Geom",
    "Layer",
    "LayerGroup",
    "Position",
    "Stat",
    "as_geom",
    "as_position",
    "as_stat",
]

_MISSING = object()


def _declared_attr(obj: Any, name: str, base: type[Any]) -> Any:
    """在 `base` 的子类上找用户显式写的类属性（跳过 slots 描述符）。"""
    for cls in type(obj).__mro__:
        if cls is base:
            return _MISSING
        if name in cls.__dict__:
            value = cls.__dict__[name]
            if isinstance(value, MemberDescriptorType):
                continue
            return value
    return _MISSING


@dataclass(frozen=True, slots=True)
class Stat:
    """统计变换（`stat = "count"` 这类名字 + 参数）。

    M2-9 起它也是扩展基类：子类可以覆写 :meth:`compute_panel` 并用
    `register_stat()` 登记。``required_aes`` / ``non_missing_aes`` 与上游
    ``Stat`` 的同名字段对应；``geom`` 是 ``stat_*()`` 的缺省几何。
    """

    name: str = "identity"
    params: dict[str, Any] = field(default_factory=dict)
    required_aes: ClassVar[tuple[str, ...]] = ()
    non_missing_aes: ClassVar[tuple[str, ...]] = ()
    default_aes: ClassVar[Mapping[str, Any]] = {}
    geom: ClassVar[str] = "point"

    def __post_init__(self) -> None:
        for attribute in ("name", "required_aes", "non_missing_aes", "geom", "default_aes"):
            value = _declared_attr(self, attribute, Stat)
            if value is not _MISSING:
                object.__setattr__(self, attribute, value)
        object.__setattr__(self, "params", frozen_mapping(self.params))

    def compute_panel(self, data: Any, scales: Any = None) -> Any:
        """`Stat$compute_panel()` 的扩展点；子类覆写后由 `compute_stat()` 调用。"""
        raise NotImplementedError(
            f"stat_{self.name} 没有实现 compute_panel(data, scales=None)"
            "（自定义 stat 子类需要覆写它，见 docs/notes/extension.md）"
        )


@dataclass(frozen=True, slots=True)
class Position:
    """位置调整（`identity` / `dodge` / `stack` / `jitter` / `jitterdodge` / `nudge`）。

    子类覆写 :meth:`compute_layer`（或继承
    :class:`ggcore.position.PanelPosition` 只覆写 `compute_panel`）后用
    `register_position()` 登记。

    `required_aes` / `default_aes` 对应上游 `Position` 的字段：
    `default_aes`（`nudge_x = 0` / `nudge_y = 0`）由流水线在
    `compute_position()` 里补缺，位置实现再据此读列。
    """

    name: str = "identity"
    params: dict[str, Any] = field(default_factory=dict)
    required_aes: ClassVar[tuple[str, ...]] = ()
    default_aes: ClassVar[Mapping[str, Any]] = MappingProxyType({})

    def __post_init__(self) -> None:
        name = _declared_attr(self, "name", Position)
        if name is not _MISSING:
            object.__setattr__(self, "name", name)
        object.__setattr__(self, "params", frozen_mapping(self.params))

    def aesthetics(self) -> tuple[str, ...]:
        """`Position$aesthetics()`：`required_aes`（`|` 备选写法拆开）+ `default_aes`。"""
        names: list[str] = []
        for group in self.required_aes:
            names.extend(group.split("|"))
        names.extend(self.default_aes)
        return tuple(dict.fromkeys(names))

    def compute_layer(self, data: Any, params: Mapping[str, Any] | None = None) -> Any:
        """`Position$compute_layer()` 的扩展点。"""
        raise NotImplementedError(
            f"position_{self.name} 没有实现 compute_layer(data, params=None)"
            "（自定义 position 子类需要覆写它）"
        )


@dataclass(frozen=True, slots=True)
class Geom:
    """几何对象：名字 + aes 契约 + 绘制入口。

    `required_aes` / `default_aes` 照抄 ggplot2 4.0.3 的 geom 定义，供 M1-3 的
    流水线决定哪些列必须存在、缺省美学取什么值。`non_missing_aes` /
    `optional_aes` 与上游同名（`docs/notes/build.md` §2、`Geom$handle_na()`）。

    绘制实现在 :mod:`ggcore.geom`（M1-7），这里只按名字转发——构造路径
    （`as_geom()` / `geom_*()` 注册表）不变，`Geom` 仍是不可变数据对象。

    M2-9 起它也是**扩展基类**：子类用类属性写 ``name`` / ``required_aes`` /
    ``default_aes``，覆写 :meth:`draw`（以及可选的 :meth:`setup_params` /
    :meth:`setup_data` / :meth:`handle_na`），然后 ``register_geom(name, cls)``。
    子类的 ``default_aes`` 会与父类合并，父类的字典不会被原地修改。
    """

    name: str = ""
    required_aes: tuple[str, ...] = ()
    default_aes: dict[str, Any] = field(default_factory=dict)
    #: `Geom$non_missing_aes`：`handle_na()` 也看这些列（`NA` 值删行）。
    non_missing_aes: tuple[str, ...] = ()
    #: `Geom$optional_aes`：可以映射但不必需的美学（如 smooth 的 `ymin`/`ymax`）。
    optional_aes: tuple[str, ...] = ()
    #: `geom_*()` 的缺省 stat / position（自定义 geom 可覆盖）。
    stat: ClassVar[str] = "identity"
    position: ClassVar[str] = "identity"

    def __init_subclass__(cls, **kwargs: Any) -> None:
        """把继承链上的 `default_aes` 浅合并到子类（不改父类那本字典）。"""
        del kwargs
        own = cls.__dict__.get("default_aes")
        if not isinstance(own, Mapping):
            return
        merged: dict[str, Any] = {}
        for parent in reversed(cls.__mro__[1:]):
            inherited = getattr(parent, "default_aes", None)
            if isinstance(inherited, Mapping):
                merged.update(inherited)
        merged.update(own)
        cls.default_aes = frozen_mapping(merged)  # type: ignore[assignment]

    def __post_init__(self) -> None:
        for attribute in (
            "name",
            "required_aes",
            "default_aes",
            "non_missing_aes",
            "optional_aes",
        ):
            value = _declared_attr(self, attribute, Geom)
            if value is not _MISSING:
                object.__setattr__(self, attribute, value)
        object.__setattr__(self, "required_aes", tuple(self.required_aes))
        object.__setattr__(self, "default_aes", frozen_mapping(self.default_aes))
        object.__setattr__(self, "non_missing_aes", tuple(self.non_missing_aes))
        object.__setattr__(self, "optional_aes", tuple(self.optional_aes))

    # -- 绘制契约（M1-7）：按名字查 ggcore.geom 的实现 --------------------

    def _renderer(self) -> Any:
        from ggcore.geom import GeomError, GeomRenderer, renderer_for

        try:
            return renderer_for(self.name)
        except GeomError:
            # 自定义 geom 没在 ggcore.geom 的内置绘制表里：用无状态的基类实现
            # 提供 setup_params / setup_data / handle_na 的缺省行为。
            return GeomRenderer()

    def setup_params(
        self, data: Any, params: Mapping[str, Any] | None = None, *, raw: Any = None
    ) -> dict[str, Any]:
        """`Geom$setup_params()`：解析 `flipped_aes`（横向 geom 的朝向）。"""
        return self._renderer().setup_params(data, params or {}, raw=raw)

    def setup_data(self, data: Any, params: Mapping[str, Any] | None = None) -> Any:
        """`Geom$setup_data()`：派生坐标列与行序（列序与 R 一致）。"""
        return self._renderer().setup_data(data, params or {})

    def handle_na(self, data: Any, na_rm: bool = False) -> Any:
        """`Geom$handle_na()`：绘制期删行并发出 "Removed N rows" 警告。"""
        return self._renderer().handle_na(self, data, bool(na_rm))

    def draw(
        self,
        build: Any,
        panel: Any,
        coord: Any,
        theme: Any,
        metrics: Any,
    ) -> Any:
        """绘制一个面板的图层数据，返回 grob / gTree（M1-7）。

        `build` 是这一面板的 :class:`ggcore.build.LayerBuild`（`data` 已按
        `PANEL` 切好、已过 `handle_na()`），`panel` 是该面板的
        :class:`ggcore.coord.PanelParams`。
        """
        return self._renderer().draw(self, build, panel, coord, theme, metrics)


@dataclass(frozen=True, slots=True)
class Layer:
    """一个图层：geom + stat + position + 映射 + 数据 + 参数。

    与 ggplot2 的 `layer()` 一一对应；`inherit_aes` / `show_legend` 的语义也照
    上游（`show_legend=None` 即 `NA`，表示按 geom 的默认规则决定）。
    """

    geom: Geom
    stat: Stat = field(default_factory=Stat)
    position: Position = field(default_factory=Position)
    mapping: Aes = field(default_factory=Aes)
    data: Any = None
    params: dict[str, Any] = field(default_factory=dict)
    inherit_aes: bool = True
    show_legend: bool | Mapping[str, bool | None] | None = None
    #: 映射**不参与轴标题**（上游 `aes_all()` 的 `class "unlabelled"`）。
    #: `annotate()` 用它：位置美学进 mapping，但 `ggplot() + annotate(...)` 不该
    #: 凭空长出 "x" / "y" 轴标题（SIL-825）。
    unlabelled: bool = False
    #: 这一层属于第几代多色阶（SIL-1232）：`""` 是原路径（一个美学一个标度），
    #: 数字字符串是 `+ new_scale_*()` 之后加入的层记下的代次。它是内部的
    #: opt-in 标记，不参与 `aes()`；具体「美学 → 标度 key」的解析在
    #: `ggcore.build.layer_scale_keys()`。
    scale_key: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "mapping", as_aes(self.mapping))
        object.__setattr__(self, "params", frozen_mapping(self.params))
        object.__setattr__(self, "scale_key", "" if self.scale_key is None else str(self.scale_key))


@dataclass(frozen=True, slots=True)
class LayerGroup:
    """按顺序追加的一组图层（`p + group` 等价于 `p + layer1 + layer2 …`）。

    多图层标注（`annotate_signif()`：括号 3 段 + 标签 1 个文本）用一个对象交付，
    调用方不必先加括号再加文字。组本身不可变（元组 + 冻结映射），所以可以在
    `+` 的克隆之间安全共享，和 :class:`Layer` 一样。

    `meta` 只记录**不参与绘制**的元数据（例如 `annotate_signif()` 的 p 值），
    用来在调试 / 测试里确认「调用方给的值没有被偷偷解释成别的语义」。
    """

    layers: tuple[Layer, ...]
    meta: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        layers = tuple(self.layers)
        if not layers:
            raise ValueError("LayerGroup.layers 不能为空")
        for layer in layers:
            if not isinstance(layer, Layer):
                raise TypeError(f"LayerGroup.layers 只能放 Layer，收到 {type(layer).__name__}")
        object.__setattr__(self, "layers", layers)
        object.__setattr__(self, "meta", frozen_mapping(self.meta))


def as_stat(value: Stat | str | None, default: str = "identity") -> Stat:
    """`None` / 名字 / `Stat` 统一成 `Stat`。"""
    if value is None:
        return Stat(default)
    if isinstance(value, Stat):
        return value
    if isinstance(value, str):
        return Stat(value)
    raise TypeError(f"stat 必须是 Stat 或名字，得到 {type(value).__name__}")


def as_position(value: Position | str | None, default: str = "identity") -> Position:
    """`None` / 名字 / `Position` 统一成 `Position`。"""
    if value is None:
        return Position(default)
    if isinstance(value, Position):
        return value
    if isinstance(value, str):
        return Position(value)
    raise TypeError(f"position 必须是 Position 或名字，得到 {type(value).__name__}")


def as_geom(
    value: Geom | str | None,
    default: str,
    required_aes: tuple[str, ...] = (),
    default_aes: dict[str, Any] | None = None,
    non_missing_aes: tuple[str, ...] = (),
    optional_aes: tuple[str, ...] = (),
) -> Geom:
    """`None` / 名字 / `Geom` 统一成 `Geom`；用名字时按给定契约补齐。"""

    def build(name: str) -> Geom:
        return Geom(
            name=name,
            required_aes=required_aes,
            default_aes=default_aes or {},
            non_missing_aes=non_missing_aes,
            optional_aes=optional_aes,
        )

    if value is None:
        return build(default)
    if isinstance(value, Geom):
        return value
    if isinstance(value, str):
        return build(value)
    raise TypeError(f"geom 必须是 Geom 或名字，得到 {type(value).__name__}")
