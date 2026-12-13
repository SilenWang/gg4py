"""SIL-1233 · B3-THEME：ggthemes 8 个主题的 API 契约与 T2 PNG 对拍。

数值口径（146 个元素逐项）在 `tests/test_theme_r_parity.py`；这里守三件事：

1. 注册表是纯增量：既有 10 个入口的登记顺序/构造器不变，8 个新名字只在末尾；
2. 上游的「局部主题」语义：`theme_hc()` 是 partial（画图时合并到 plot 主题），
   其余 7 个是 complete；`theme_tufte(ticks=False)` / `theme_solarized(light=False)`
   这类开关真的改元素；
3. 行 54 的 T2 PNG：同一份 R 参考图（`tests/fixtures/theme_png/`）与 ggcore
   渲染，2% / 1% 门槛。字体是 issue 明确允许的跳过项，所以参考图把文本叶子
   blank 掉；文本颜色/字号由参数表逐项对拍（见 `docs/notes/theme.md`）。
"""

from __future__ import annotations

import pytest

from gg4py import from_dict
from ggcore import registry
from ggcore.axis import margin_sides_cm
from ggcore.build import build_plot
from ggcore.components import Theme
from ggcore.plot import aes, geom_point, ggplot
from ggcore.theme import (
    ELEMENT_TREE,
    ElementBlank,
    ThemeError,
    merge_theme,
    resolve_theme,
    theme_economist,
    theme_excel,
    theme_fivethirtyeight,
    theme_grey,
    theme_hc,
    theme_solarized,
    theme_stata,
    theme_tufte,
    theme_wsj,
)
from ggcore.units import unit

NEW_THEMES = (
    "tufte",
    "economist",
    "fivethirtyeight",
    "wsj",
    "solarized",
    "excel",
    "stata",
    "hc",
)

BUILDERS = {
    "tufte": theme_tufte,
    "economist": theme_economist,
    "fivethirtyeight": theme_fivethirtyeight,
    "wsj": theme_wsj,
    "solarized": theme_solarized,
    "excel": theme_excel,
    "stata": theme_stata,
    "hc": theme_hc,
}

#: 4.0.3 的元素树元素数（`palette.*` 之外）；新增主题不允许增删元素名。
ELEMENT_COUNT = 146


def test_theme_tree_is_untouched() -> None:
    assert len(ELEMENT_TREE) == ELEMENT_COUNT
    assert "geom.point" not in ELEMENT_TREE  # 逐 geom 覆盖不是树上的名字


def test_new_themes_are_appended_after_the_builtin_ten() -> None:
    assert tuple(registry.THEME_NAMES[:10]) == (
        "grey",
        "gray",
        "bw",
        "classic",
        "light",
        "dark",
        "linedraw",
        "minimal",
        "test",
        "void",
    )
    assert tuple(registry.THEME_NAMES[10:]) == NEW_THEMES
    for name in NEW_THEMES:
        assert getattr(registry, f"theme_{name}") is not None


@pytest.mark.parametrize("name", NEW_THEMES)
def test_theme_name_and_completeness(name: str) -> None:
    theme = BUILDERS[name]()
    assert theme.name == name
    # `theme_hc()` 是上游的 partial 主题；其余 7 个由完整主题派生/自带 complete。
    assert theme.complete is (name != "hc")


def test_theme_hc_merges_onto_the_plot_theme() -> None:
    # partial 主题独立解析时没有 `spacing`；画图时以 theme_grey() 为底合并。
    standalone = resolve_theme(Theme(name="empty", complete=True))
    assert standalone.get("axis.ticks.length") is None
    assert resolve_theme(theme_hc()).get("axis.ticks.length") is not None


def test_theme_tufte_ticks_switch() -> None:
    with_ticks = resolve_theme(theme_tufte())
    without = resolve_theme(theme_tufte(ticks=False))
    assert isinstance(without["axis.ticks"], ElementBlank)
    assert not isinstance(with_ticks["axis.ticks"], ElementBlank)
    # tufte 的空白背景/网格不受 ticks 开关影响。
    assert isinstance(without["panel.grid"], ElementBlank)


def test_theme_solarized_dark_variant_swaps_backgrounds() -> None:
    light = resolve_theme(theme_solarized())
    dark = resolve_theme(theme_solarized(light=False))
    assert light["panel.background"].fill == "#FDF6E3"
    assert dark["panel.background"].fill == "#002B36"
    assert light["text"].colour == "#93A1A1"
    assert dark["text"].colour == "#586E75"


def test_theme_wsj_backgrounds() -> None:
    assert resolve_theme(theme_wsj())["plot.background"].fill == "#F8F2E4"
    assert resolve_theme(theme_wsj(color="blue"))["plot.background"].fill == "#D4DEE7"
    with pytest.raises(ThemeError):
        theme_wsj(color="pink")


def test_theme_stata_only_default_scheme_is_implemented() -> None:
    assert resolve_theme(theme_stata())["panel.grid.major"].colour == "#EAF2F3"
    with pytest.raises(ThemeError, match="s2color"):
        theme_stata(scheme="s1color")


def test_theme_hc_styles_are_partial_overrides() -> None:
    dark = resolve_theme(theme_hc(style="default_dark"))
    assert dark["rect"].fill == "#141414"
    assert dark["text"].colour == "#D0D0D0"
    with pytest.raises(ThemeError):
        theme_hc(style="nope")


def test_plot_margin_accepts_a_four_element_unit() -> None:
    # `theme_economist()` 的 plot.margin 是 `unit(c(12, 10, 12, 10), "pt")`；
    # R 侧同样把长度 4 的 unit 当四边边距。
    top, right, bottom, left = margin_sides_cm(unit([12, 10, 12, 10], "pt"))
    points_per_inch = 72.27  # ggplot2 的「big point」（`_MM_POINTS_PER_INCH`）
    assert top == pytest.approx(12 / points_per_inch * 2.54)
    assert right == pytest.approx(10 / points_per_inch * 2.54)
    assert bottom == pytest.approx(12 / points_per_inch * 2.54)
    assert left == pytest.approx(10 / points_per_inch * 2.54)


@pytest.mark.parametrize("name", NEW_THEMES)
def test_applying_a_theme_does_not_change_layer_data(name: str) -> None:
    data = {"x": [1.0, 2.0, 3.0], "y": [2.0, 4.0, 3.0]}
    base = ggplot(from_dict(data), aes(x="x", y="y")) + geom_point()
    themed = base + BUILDERS[name]()
    plain = build_plot(base).layers[0].data
    themed_data = build_plot(themed).layers[0].data
    assert plain.names == themed_data.names
    # 位置/映射列逐值不变；size/stroke 等 `from_theme()` 列会随 base_size 走
    # （4.0 的既定语义，`theme_bw(base_size=33)` 同一条路径）。
    for column in ("x", "y", "colour", "PANEL", "group"):
        assert plain.column(column).values.tolist() == themed_data.column(column).values.tolist()


def test_resolved_themes_are_repeatable() -> None:
    first = resolve_theme(merge_theme(theme_grey(), theme_economist()))
    second = resolve_theme(merge_theme(theme_grey(), theme_economist()))
    assert first.elements == second.elements


def test_png_parity_fixtures_cover_every_theme() -> None:
    from pathlib import Path

    fixtures = Path(__file__).parent / "fixtures" / "theme_png"
    for name in NEW_THEMES:
        assert (fixtures / f"{name}.png").is_file(), name
        assert (fixtures / f"{name}.svg").is_file(), name
