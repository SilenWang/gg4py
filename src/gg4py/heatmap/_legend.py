"""热图图例（stage 5 · SIL-1426）：把图例选项映射到现有 guide 体系。

本模块不新造 guide，只做三件事：

1. **归一**：把 ``ggheatmap(legend=...)`` / ``heatmap_annotation(legend=...)`` 能
   接受的形态（bool / 方位字符串 / :class:`ggcore.guide.Guide` / 选项 dict）
   归一成 :class:`LegendSpec`；
2. **映射**：连续色标 → :func:`ggcore.guide.guide_colourbar`，离散色标 →
   :func:`ggcore.guide.guide_legend`，覆盖不到的（自定义 / 组合 / 轨道图例）→
   :func:`ggcore.guide.guide_custom` 兜底；
3. **落到标度 / 面板**：``breaks`` / ``labels`` 写进已有的 ``Scale.params``，
   方向 / 标题 / 刻度写进 guide 对象，面板只加 ``guides(fill=...)`` 与
   ``theme(legend.position=...)``。

口径见 ``docs/notes/heatmap.md`` §5.7。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any

from ggcore.components import Scale
from ggcore.guide import (
    Guide,
    GuideColourbar,
    GuideCustom,
    GuideNone,
    guide_bins,
    guide_colourbar,
    guide_coloursteps,
    guide_custom,
    guide_legend,
)
from ggcore.plot import guides

from ._errors import HeatmapError

__all__ = [
    "LEGEND_POSITIONS",
    "LegendPlan",
    "LegendSpec",
    "apply_panel_legend",
    "apply_scale_legend",
    "plan_legend",
    "resolve_legend",
]

#: 图例方位；``none`` 与 ``False`` 同义。
LEGEND_POSITIONS: tuple[str, ...] = ("right", "left", "top", "bottom", "none")
_DIRECTIONS: tuple[str, ...] = ("horizontal", "vertical")
_SPEC_KEYS = frozenset(
    {"position", "direction", "title", "guide", "custom", "ticks", "nbin", "breaks", "labels"}
)
_GUIDE_NAMES: Mapping[str, str] = {
    "legend": "legend",
    "colourbar": "colourbar",
    "colorbar": "colourbar",
    "bins": "bins",
    "coloursteps": "coloursteps",
    "colorsteps": "coloursteps",
    "steps": "coloursteps",
    "none": "none",
}
#: 自定义 guide 在面板 ``plot.guides`` 里的自由名字（不占 fill 美学）。
_CUSTOM_GUIDE_KEY = "__heatmap_custom__"

#: 「没给」与「显式给 None」要区分：``title=None`` 表示去掉标题，
#: 省略表示沿用默认标题（标度名 / 轨道 name）。
MISSING: Any = object()


@dataclass(frozen=True, slots=True)
class LegendSpec:
    """一次图例参数的归一结果（测试与审计可读；不进公共 API）。"""

    enabled: bool = True
    position: str = "right"
    direction: str | None = None
    title: Any = MISSING
    guide: Guide | None = None
    custom: GuideCustom | None = None
    ticks: bool | None = None
    nbin: int | None = None
    breaks: tuple[Any, ...] | None = None
    labels: tuple[str, ...] | None = None
    explicit_guide: bool = False


@dataclass(frozen=True, slots=True)
class LegendPlan:
    """已经落到具体 guide 的图例方案；面板只照它加图层 / 主题。"""

    enabled: bool
    position: str
    guide: Guide | None = None
    custom: bool = False

    @property
    def theme_position(self) -> str:
        return self.position if self.enabled else "none"


def _fail(owner: str, message: str) -> None:
    raise HeatmapError(f"{owner}: {message}")


def _as_sequence(value: Any, name: str, owner: str) -> tuple[Any, ...]:
    if isinstance(value, (str, bytes)):
        _fail(owner, f"{name} 需要序列，不是单个字符串")
    try:
        return tuple(value)
    except TypeError as exc:
        raise HeatmapError(f"{owner}: {name} 需要序列，收到 {type(value).__name__}") from exc


def resolve_legend(
    value: Any,
    *,
    owner: str = "ggheatmap",
    default_position: str = "right",
) -> LegendSpec:
    """把 ``legend=`` / ``legend_spec=`` 的输入归一成 :class:`LegendSpec`。

    接受：

    - ``None`` / ``True``：默认图例（连续 colourbar、离散 legend）；
    - ``False``：不画图例；
    - ``"right" / "left" / "top" / "bottom" / "none"``：方位（``none`` = 关闭）；
    - 任意 :class:`ggcore.guide.Guide`（含 ``guide_custom()``）；
    - 选项 dict：``position`` / ``direction`` / ``title`` / ``guide`` / ``custom`` /
      ``ticks`` / ``nbin`` / ``breaks`` / ``labels``。
    """
    if value is None or value is True:
        return LegendSpec(enabled=True, position=default_position)
    if value is False:
        return LegendSpec(enabled=False, position="none")

    if isinstance(value, str):
        text = value.strip()
        if text == "none":
            return LegendSpec(enabled=False, position="none")
        if text not in LEGEND_POSITIONS:
            _fail(
                owner,
                "legend 方位只能是 " + " / ".join(LEGEND_POSITIONS) + f"，收到 {value!r}",
            )
        return LegendSpec(enabled=True, position=text)

    if isinstance(value, Guide):
        return _from_guide(value, LegendSpec(), owner=owner, default_position=default_position)

    if isinstance(value, Mapping):
        unknown = set(value) - _SPEC_KEYS
        if unknown:
            _fail(owner, f"legend 选项不认识：{', '.join(sorted(str(item) for item in unknown))}")
        return _from_mapping(value, owner=owner, default_position=default_position)

    _fail(
        owner,
        f"legend 需要 None / bool / 方位字符串 / Guide / 选项 dict，收到 {type(value).__name__}",
    )
    raise AssertionError("unreachable")


def _from_guide(
    guide: Guide,
    spec: LegendSpec,
    *,
    owner: str,
    default_position: str,
) -> LegendSpec:
    if isinstance(guide, GuideNone):
        return LegendSpec(enabled=False, position="none")
    if isinstance(guide, GuideCustom):
        return replace(
            spec,
            enabled=True,
            position=spec.position if spec.position != "none" else default_position,
            custom=guide,
            explicit_guide=True,
        )
    return replace(spec, guide=guide, explicit_guide=True, enabled=True)


def _from_mapping(
    value: Mapping[str, Any],
    *,
    owner: str,
    default_position: str,
) -> LegendSpec:
    raw_position = value.get("position", default_position)
    if not isinstance(raw_position, str) or raw_position not in LEGEND_POSITIONS:
        _fail(
            owner,
            "legend['position'] 只能是 "
            + " / ".join(LEGEND_POSITIONS)
            + f"，收到 {raw_position!r}",
        )
    if raw_position == "none":
        return LegendSpec(enabled=False, position="none")

    direction = value.get("direction")
    if direction is not None and direction not in _DIRECTIONS:
        _fail(owner, "legend['direction'] 只能是 horizontal / vertical，收到 " + repr(direction))

    title = value["title"] if "title" in value else MISSING
    if title is not MISSING and title is not None and not isinstance(title, str):
        _fail(owner, "legend['title'] 必须是字符串或 None，收到 " + type(title).__name__)

    guide_value = value.get("guide", MISSING)
    custom_value = value.get("custom", MISSING)
    if guide_value is not MISSING and custom_value is not MISSING:
        _fail(owner, "legend 不能同时给 'guide' 与 'custom'")

    spec = LegendSpec(enabled=True, position=raw_position, direction=direction, title=title)
    if custom_value is not MISSING:
        custom = _coerce_custom(custom_value, owner=owner)
        return replace(spec, custom=custom, explicit_guide=True)
    if guide_value is not MISSING and guide_value is not None:
        if isinstance(guide_value, str):
            name = _GUIDE_NAMES.get(guide_value.strip().lower())
            if name is None:
                _fail(
                    owner,
                    "legend['guide'] 只支持 "
                    + " / ".join(sorted(set(_GUIDE_NAMES.values())))
                    + f"，收到 {guide_value!r}",
                )
            if name == "none":
                return LegendSpec(enabled=False, position="none")
            guide_value = {
                "legend": guide_legend,
                "colourbar": guide_colourbar,
                "bins": guide_bins,
                "coloursteps": guide_coloursteps,
            }[name]()
        if not isinstance(guide_value, Guide):
            _fail(
                owner,
                "legend['guide'] 需要 Guide（guide_colourbar / guide_legend / "
                f"guide_custom）或名字，收到 {type(guide_value).__name__}",
            )
        if isinstance(guide_value, GuideCustom):
            return replace(spec, custom=guide_value, explicit_guide=True)
        if isinstance(guide_value, GuideNone):
            return LegendSpec(enabled=False, position="none")
        spec = replace(spec, guide=guide_value, explicit_guide=True)

    ticks = value.get("ticks", MISSING)
    if ticks is not MISSING:
        if not isinstance(ticks, bool):
            _fail(owner, "legend['ticks'] 必须是 bool，收到 " + repr(ticks))
        spec = replace(spec, ticks=ticks)
    nbin = value.get("nbin", MISSING)
    if nbin is not MISSING:
        if isinstance(nbin, bool) or not isinstance(nbin, int) or nbin < 2:
            _fail(owner, "legend['nbin'] 必须是 ≥ 2 的整数，收到 " + repr(nbin))
        spec = replace(spec, nbin=int(nbin))

    breaks = value.get("breaks", MISSING)
    labels = value.get("labels", MISSING)
    if breaks is not MISSING:
        items = _as_sequence(breaks, "legend['breaks']", owner)
        if any(item is None for item in items):
            _fail(owner, "legend['breaks'] 不能含 None")
        spec = replace(spec, breaks=items)
    if labels is not MISSING:
        items = _as_sequence(labels, "legend['labels']", owner)
        if any(item is None for item in items):
            _fail(owner, "legend['labels'] 不能含 None")
        spec = replace(spec, labels=tuple(str(item) for item in items))
    if spec.labels is not None and spec.breaks is not None and len(spec.labels) != len(spec.breaks):
        _fail(
            owner,
            f"legend['labels'] 有 {len(spec.labels)} 个，breaks 有 {len(spec.breaks)} 个",
        )
    return spec


def _coerce_custom(value: Any, *, owner: str) -> GuideCustom:
    if isinstance(value, GuideCustom):
        return value
    if isinstance(value, Guide):
        _fail(owner, "legend['custom'] 需要 guide_custom() 或 grob，收到别的 Guide")
    try:
        return guide_custom(value)
    except Exception as exc:  # GuideError 的父类是 ValueError
        raise HeatmapError(f"{owner}: legend['custom'] 不能转成 guide_custom：{exc}") from exc


def plan_legend(spec: LegendSpec, *, discrete: bool, owner: str = "ggheatmap") -> LegendPlan:
    """把 :class:`LegendSpec` 落成具体 guide（默认类型由连续 / 离散决定）。"""
    if not spec.enabled:
        return LegendPlan(enabled=False, position="none")
    if spec.custom is not None:
        custom = spec.custom
        if spec.title is not MISSING:
            custom = replace(custom, title=spec.title)
        return LegendPlan(enabled=True, position=spec.position, guide=custom, custom=True)

    guide = spec.guide
    if guide is None:
        if spec.ticks is not None or spec.nbin is not None:
            if discrete:
                _fail(
                    owner,
                    "离散热图的图例是 guide_legend，不支持 ticks / nbin"
                    "（这两个是 guide_colourbar 的参数）",
                )
        guide = guide_legend() if discrete else guide_colourbar()
    else:
        if isinstance(guide, GuideColourbar):
            if discrete:
                _fail(owner, "guide_colourbar 只能用于连续色标；离散色标请用 guide_legend")
            guide = replace(guide, ticks=spec.ticks) if spec.ticks is not None else guide
            guide = replace(guide, nbin=spec.nbin) if spec.nbin is not None else guide
        elif spec.ticks is not None or spec.nbin is not None:
            _fail(owner, "ticks / nbin 只能与 guide_colourbar（连续色标）一起用")

    if spec.direction is not None and hasattr(guide, "direction"):
        guide = replace(guide, direction=spec.direction)
    if spec.title is not MISSING and hasattr(guide, "title"):
        guide = replace(guide, title=spec.title)
    return LegendPlan(enabled=True, position=spec.position, guide=guide)


def apply_scale_legend(scale: Scale, spec: LegendSpec, *, owner: str = "ggheatmap") -> Scale:
    """把 ``breaks`` / ``labels`` 写进已有 ``Scale.params``（不改标度类型）。"""
    if spec.breaks is None and spec.labels is None:
        return scale
    params = dict(scale.params)
    discrete = scale.name == "fill_manual"
    if spec.breaks is not None:
        if discrete:
            _fail(
                owner,
                "离散热图的图例键来自离散水平，不接受 legend['breaks']；"
                "要改键标签请用 legend['labels']",
            )
        try:
            numeric_breaks = tuple(float(item) for item in spec.breaks)
        except (TypeError, ValueError) as exc:
            raise HeatmapError(
                f"{owner}: legend['breaks'] 只能是数值序列，收到 {spec.breaks!r}"
            ) from exc
        params["breaks"] = numeric_breaks
    if spec.labels is not None:
        if discrete:
            limits = params.get("limits", ())
            if len(spec.labels) != len(limits):
                _fail(
                    owner,
                    f"legend['labels'] 有 {len(spec.labels)} 个，离散水平有 {len(limits)} 个",
                )
        elif spec.breaks is None:
            _fail(owner, "连续色标的 legend['labels'] 需要与 legend['breaks'] 一起给")
        params["labels"] = spec.labels
    return replace(scale, params=params)


def apply_panel_legend(plot: Any, plan: LegendPlan) -> Any:
    """在单张面板上加图例：位置走 theme，guide 走 ``guides()``。

    自定义 / 组合图例走 ``guide_custom()``：它是**不绑标度**的独立 guide，所以
    同时把 ``fill`` 的默认图例关掉，避免同一张面板出现两条图例。
    """
    from ggcore.theme import theme as theme_spec

    plot = plot + theme_spec(**{"legend.position": plan.theme_position})
    if not plan.enabled or plan.guide is None:
        return plot
    if plan.custom:
        return plot + guides(fill="none", **{_CUSTOM_GUIDE_KEY: plan.guide})
    return plot + guides(fill=plan.guide)
