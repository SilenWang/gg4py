"""B3-RICH（SIL-1229）：富文本 runs 的解析、度量与落字契约。

覆盖四组：

1. **解析**：`ggcore.rich.parse()` 的标记子集、嵌套、上下标、未知 / 未闭合标记的
   字面降级；
2. **度量**：run 累计 advance 与整段文本误差 ≤0.5%（计划 §6.8 的验收线），
   兜底表与设备侧（`ggshape`/skia）两套度量各量一遍——这就是 T3 的「双渲染器
   断言」腿之一；
3. **落字**：一个 run 一个 `text` IR 节点，横向按累计 advance 衔接，上/下标
   字号 0.7×、基线 ±0.502em；
4. **默认路径不受污染**：`rich` 没显式打开时 `rich_text_grobs()` 一次都不该被
   调用（用 monkeypatch 把它换成会抛异常的桩），默认 `geom_text` 的 IR 逐字节
   不变。
"""

from __future__ import annotations

import math

import pytest

from ggcore import plotmath
from ggcore.data import Column, ColumnTable
from ggcore.geom import text as text_module
from ggcore.geom.scene import scene_from_plot
from ggcore.ir import encode
from ggcore.plot import (
    aes,
    geom_text,
    ggplot,
    scale_x_continuous,
    scale_y_continuous,
    theme_void,
)
from ggcore.rich import (
    SCRIPT_CEX,
    SCRIPT_SHIFT_EM,
    has_markup,
    parse,
    plain_text,
)
from ggcore.theme import theme as local_theme

SIZE = dict(width_in=4.0, height_in=3.0)
TEXT_SIZE_PT = 10.0


class FakeMetrics:
    """稳定度量：0.5em/字符、cap height 0.75em、descent 0.22em（英寸）。"""

    def strwidth(self, text: str, *, fontsize: float, cex: float, font: str = "sans") -> float:
        del font
        lines = str(text).split("\n")
        return 0.5 * float(fontsize) * float(cex) * max(len(line) for line in lines) / 72.0

    def strheight(self, text: str, *, fontsize: float, cex: float, font: str = "sans") -> float:
        del font
        return 0.75 * float(fontsize) * float(cex) / 72.0

    def descent(self, *, fontsize: float, cex: float = 1.0, font: str = "sans") -> float:
        del font
        return 0.22 * float(fontsize) * float(cex) / 72.0


FAKE = FakeMetrics()


def fake_metrics() -> FakeMetrics:
    return FAKE


# ---------------------------------------------------------------------------
# 1. 解析
# ---------------------------------------------------------------------------


def styles(label: str) -> list[tuple[str, int, str | None, float, float]]:
    return [(run.text, run.face, run.colour, run.cex, run.rise_em) for run in parse(label)]


def test_plain_text_is_one_run() -> None:
    assert styles("hello") == [("hello", 1, None, 1.0, 0.0)]
    assert has_markup("hello") is False
    assert plain_text("hello") == "hello"


def test_bold_italic_and_code() -> None:
    assert styles("**bold**") == [("bold", 2, None, 1.0, 0.0)]
    assert styles("<b>bold</b>") == [("bold", 2, None, 1.0, 0.0)]
    assert styles("<strong>bold</strong>") == [("bold", 2, None, 1.0, 0.0)]
    assert styles("*it*") == [("it", 3, None, 1.0, 0.0)]
    assert styles("<em>it</em>") == [("it", 3, None, 1.0, 0.0)]
    assert styles("`x`") == [("x", 1, None, 1.0, 0.0)]
    assert parse("`x`")[0].code is True


def test_nested_markup_unions_styles() -> None:
    assert styles("**a *b* c**") == [
        ("a ", 2, None, 1.0, 0.0),
        ("b", 4, None, 1.0, 0.0),
        (" c", 2, None, 1.0, 0.0),
    ]


def test_span_colour_is_inherited() -> None:
    runs = parse('<span style="color:#e15759">**hot** and cold</span>')
    assert [(run.text, run.face, run.colour) for run in runs] == [
        ("hot", 2, "#e15759"),
        (" and cold", 1, "#e15759"),
    ]
    # 内层 span 覆盖外层颜色
    runs = parse('<span style="color:red">a<span style="color:blue">b</span>c</span>')
    assert [(run.text, run.colour) for run in runs] == [("a", "red"), ("b", "blue"), ("c", "red")]


def test_span_without_colour_is_a_noop_container() -> None:
    assert styles('<span class="x">plain</span>') == [("plain", 1, None, 1.0, 0.0)]


def test_super_and_subscript_offsets() -> None:
    assert styles("x<sup>2</sup>") == [
        ("x", 1, None, 1.0, 0.0),
        ("2", 1, None, SCRIPT_CEX, SCRIPT_SHIFT_EM),
    ]
    assert styles("x<sub>1</sub>") == [
        ("x", 1, None, 1.0, 0.0),
        ("1", 1, None, SCRIPT_CEX, -SCRIPT_SHIFT_EM),
    ]
    # 与 plotmath 的 `^` / `[` 同一口径（R 的 0.7 / 0.502em）。
    assert SCRIPT_CEX == plotmath.SUPERSCRIPT_CEX
    assert SCRIPT_SHIFT_EM == plotmath.SCRIPT_SHIFT_EM


def test_nested_script_accumulates_relative_to_parent_size() -> None:
    runs = parse("a<sup>b<sup>c</sup></sup>")
    assert [run.cex for run in runs] == [1.0, SCRIPT_CEX, SCRIPT_CEX**2]
    assert runs[2].rise_em == pytest.approx(SCRIPT_SHIFT_EM + SCRIPT_SHIFT_EM * SCRIPT_CEX)


def test_unknown_and_unclosed_markup_degrades_literally() -> None:
    assert styles("<foo>bar</foo>") == [("<foo>bar</foo>", 1, None, 1.0, 0.0)]
    assert styles("a <br> b") == [("a <br> b", 1, None, 1.0, 0.0)]
    assert styles("**unclosed") == [("**unclosed", 1, None, 1.0, 0.0)]
    assert styles("****") == [("****", 1, None, 1.0, 0.0)]
    assert styles("`unclosed") == [("`unclosed", 1, None, 1.0, 0.0)]
    assert has_markup("<foo>") is False


def test_plain_text_strips_recognised_markup_only() -> None:
    assert plain_text("**a** and *b* `c`<sup>2</sup>") == "a and b c2"
    assert plain_text("<foo>x</foo>") == "<foo>x</foo>"


def test_parser_never_raises_on_pathological_input() -> None:
    samples = [
        "",
        "*",
        "**",
        "***",
        "<",
        "<>",
        "<span",
        "<span>",
        "*<sup>*</sup>*",
        "<sup>" * 64 + "x",
    ]
    for sample in samples:
        runs = parse(sample)
        # 解析只会**去掉**已识别的标记，绝不凭空造字符。
        assert len("".join(run.text for run in runs)) <= len(sample)


# ---------------------------------------------------------------------------
# 2. 度量：run 累计 advance 与整段文本 ≤0.5%
# ---------------------------------------------------------------------------


def _whole_width(metrics, label: str, fontsize: float = TEXT_SIZE_PT) -> float:
    return float(metrics.strwidth(plain_text(label), fontsize=fontsize, cex=1.0, font=""))


def _run_width(metrics, label: str, fontsize: float = TEXT_SIZE_PT) -> float:
    return float(text_module.rich_text_width(label, fontsize=fontsize, metrics=metrics))


STYLE_ONLY_LABELS = (
    "**Bold** and *italic* tail",
    '<span style="color:#e15759">red</span> plain',
    "**a**`b`*c* plain",
    "all plain text",
)


@pytest.mark.parametrize("metrics", [FAKE, "table", "device"])
def test_cumulative_advance_matches_whole_text(metrics: object) -> None:
    if metrics == "table":
        from ggcore.metrics.fallback import default_metrics

        resolved = default_metrics()
    elif metrics == "device":
        from ggskia.text import ShaperMetrics

        resolved = ShaperMetrics()
    else:
        resolved = FAKE
    worst = 0.0
    for label in STYLE_ONLY_LABELS:
        whole = _whole_width(resolved, label)
        runs = _run_width(resolved, label)
        assert whole > 0.0
        worst = max(worst, abs(runs - whole) / whole)
    assert worst <= 0.005, f"run 累计 advance 与整段文本误差 {worst:.4%} > 0.5%"


def test_rich_width_equals_sum_of_run_widths() -> None:
    label = "a**b**c"
    runs = parse(label)
    expected = 0.0
    for run in runs:
        expected += float(
            FAKE.strwidth(
                run.text,
                fontsize=TEXT_SIZE_PT * run.cex,
                cex=1.0,
                font="",
            )
        )
    assert text_module.rich_text_width(label, fontsize=TEXT_SIZE_PT, metrics=FAKE) == pytest.approx(
        expected
    )


def test_script_runs_are_measured_at_scaled_size() -> None:
    plain = text_module.rich_text_width("x2", fontsize=TEXT_SIZE_PT, metrics=FAKE)
    script = text_module.rich_text_width("x<sup>2</sup>", fontsize=TEXT_SIZE_PT, metrics=FAKE)
    assert script == pytest.approx(plain - 0.3 * 0.5 * TEXT_SIZE_PT / 72.0)


# ---------------------------------------------------------------------------
# 3. 落字：一个 run 一个 text 节点
# ---------------------------------------------------------------------------


def _table(label: str, angle: float | None = None) -> ColumnTable:
    columns = [
        ("x", Column("float", [0.5])),
        ("y", Column("float", [0.5])),
        ("lab", Column("str", [label])),
    ]
    if angle is not None:
        columns.append(("angle", Column("float", [angle])))
    return ColumnTable(columns, nrows=1)


def _scene(label: str, angle: float | None = None, **params: object):
    mapping = aes(x="x", y="y", label="lab")
    if angle is not None:
        mapping = aes(x="x", y="y", label="lab", angle="angle")
    figure = (
        ggplot(_table(label, angle), mapping)
        + geom_text(size=TEXT_SIZE_PT, **{"size.unit": "pt"}, **params)
        + scale_x_continuous(limits=(0.0, 1.0), expand=(0.0, 0.0))
        + scale_y_continuous(limits=(0.0, 1.0), expand=(0.0, 0.0))
        + theme_void()
        + local_theme(**{"legend.position": "none"})
    )
    return scene_from_plot(figure, metrics=FAKE, **SIZE)


def _text_nodes(scene) -> list:
    out: list = []

    def walk(node) -> None:
        if node.kind.value == "text":
            out.append(node)
        for child in node.children:
            walk(child)

    walk(scene.root)
    return out


def test_one_run_one_text_node() -> None:
    nodes = _text_nodes(_scene("a**B**c", rich=True))
    assert [node.texts for node in nodes] == [("a",), ("B",), ("c",)]
    sizes = [float(node.params["size"]) for node in nodes]
    assert sizes == [TEXT_SIZE_PT, TEXT_SIZE_PT, TEXT_SIZE_PT]
    # 粗体字面在 IR 里是 font key 的强调后缀（Arimo 的 bold 与 regular 同文件同 advance）。
    assert "bold" in str(nodes[1].params["font"])


def test_runs_are_laid_out_by_cumulative_advance() -> None:
    nodes = _text_nodes(_scene("a**B**c", rich=True))
    xs = [float(node.bufs["pos"][0][0]) for node in nodes]
    widths = [float(node.bufs["width"][0]) for node in nodes]
    # FakeMetrics：0.5em/字符。'a' 在 10pt 下 = 5pt，'B' 也是 5pt。
    assert widths == pytest.approx([5.0, 5.0, 5.0], abs=1e-3)
    assert xs[1] - xs[0] == pytest.approx(widths[0], abs=1e-3)
    assert xs[2] - xs[1] == pytest.approx(widths[1], abs=1e-3)


def test_superscript_size_and_baseline_shift() -> None:
    nodes = _text_nodes(_scene("x<sup>2</sup>", rich=True))
    assert [node.texts for node in nodes] == [("x",), ("2",)]
    base, sup = nodes
    assert float(base.params["size"]) == pytest.approx(TEXT_SIZE_PT)
    assert float(sup.params["size"]) == pytest.approx(TEXT_SIZE_PT * SCRIPT_CEX)
    # IR 的 y 向下；上标抬 0.502em（= 0.502 × 10pt = 5.02pt）。
    rise_pt = float(base.bufs["pos"][0][1]) - float(sup.bufs["pos"][0][1])
    assert rise_pt == pytest.approx(SCRIPT_SHIFT_EM * TEXT_SIZE_PT, abs=1e-3)
    base_sub, sub = _text_nodes(_scene("x<sub>2</sub>", rich=True))
    drop_pt = float(sub.bufs["pos"][0][1]) - float(base_sub.bufs["pos"][0][1])
    assert drop_pt == pytest.approx(SCRIPT_SHIFT_EM * TEXT_SIZE_PT, abs=1e-3)


def test_colour_span_reaches_ir_gpar() -> None:
    nodes = _text_nodes(_scene('<span style="color:#e15759">red</span>', rich=True))
    assert len(nodes) == 1
    assert tuple(nodes[0].gpar.col)[:3] == (225, 87, 89)


def test_rich_falls_back_to_literal_for_multiline_and_angle() -> None:
    multiline = _text_nodes(_scene("**a**\nb", rich=True))
    assert len(multiline) == 1
    assert multiline[0].texts == ("**a**\nb",)
    angled = _text_nodes(_scene("**a**", angle=90.0, rich=True))
    assert len(angled) == 1
    assert angled[0].texts == ("**a**",)


# ---------------------------------------------------------------------------
# 4. 默认 geom_text 走老路径（不被 helper 反向污染）
# ---------------------------------------------------------------------------


def test_default_geom_text_never_calls_the_rich_helper(monkeypatch) -> None:
    """没有 `rich = True` 时 helper 一次都不该被调用（显式回归门）。"""

    def boom(*args: object, **kwargs: object) -> object:
        raise AssertionError("默认 geom_text 路径调用了 rich_text_grobs")

    monkeypatch.setattr(text_module, "rich_text_grobs", boom)
    nodes = _text_nodes(_scene("**Bold** and *italic*"))
    assert len(nodes) == 1
    assert nodes[0].texts == ("**Bold** and *italic*",)


def test_rich_flag_is_off_by_default_and_byte_identical() -> None:
    implicit = encode(_scene("**Bold**"))
    explicit = encode(_scene("**Bold**", rich=False))
    assert implicit == explicit
    assert _text_nodes(_scene("**Bold**"))[0].texts == ("**Bold**",)


def test_rich_flag_is_opt_in() -> None:
    nodes = _text_nodes(_scene("**Bold**", rich=True))
    assert [node.texts for node in nodes] == [("Bold",)]
    assert math.isclose(float(nodes[0].params["size"]), TEXT_SIZE_PT)
