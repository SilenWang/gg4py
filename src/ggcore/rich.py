"""富文本 runs：markdown / HTML 的最小子集（B3-RICH / SIL-1229）。

计划 §6.8 只要求最小的富文本能力，够 4 例（行 14 / 19 / 87 / 105）用即可：

===========  =====================================================  ==================
标记          行为                                                    样式落点
===========  =====================================================  ==================
``**粗体**``  或 ``<b>`` / ``<strong>``                               ``face = 2``
``*斜体*``    或 ``<i>`` / ``<em>``                                    ``face = 3``
`` `code` ``  或 ``<code>``                                           独立 run（见下）
``<span style="color: …">``  只认 ``color`` 声明；其它声明忽略          ``colour``
``<sup>`` / ``<sub>``        0.7 倍字号，基线 ±0.502em                 ``cex`` / ``rise_em``
===========  =====================================================  ==================

**未知标记按字面降级**：没见过的标签（``<foo>``）、配对不上的开/闭标记、
空内容的强调标记（``****``）都原样留在 run 文本里，不抛异常、不吞字符。这与
R 侧 ``ggtext`` 对未知 tag 的处理方向一致：宁可显示源码，也不静默改内容。

``code`` 没有等宽字面可换——受管字体目录（``ggcore.metrics.faces``）里没有
mono 族，所以 ``code`` 只切出独立 run、字族保持调用方的默认族；视觉上与正文
相同，这是有意的降级，写在 ``docs/notes/sil1209-examples.md`` 的 B3-RICH 小节。

**上下标口径**：与 plotmath（``ggcore.plotmath`` 的 ``a^b`` / ``a[b]``）同一套
数字——0.7 倍字号、基线偏移 0.502em（相对当前字号）。``rise_em`` 相对调用方
传进来的基准字号，嵌套时按父级 ``cex`` 逐级累加，所以 ``x<sup>2</sup>`` 的
``2`` 是 ``cex = 0.7`` / ``rise_em = 0.502``。一个 run 最终落到一个 ``text``
IR 节点，字号 = 基准字号 × ``cex``。

解析结果只描述样式，不碰度量与坐标：宽度由 ``ggcore.geom.text`` 用
``ggcore.units.Metrics`` 逐 run 量，坐标在那一层按累计 advance 排。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

__all__ = [
    "SCRIPT_CEX",
    "SCRIPT_SHIFT_EM",
    "RichRun",
    "has_markup",
    "parse",
    "plain_text",
]

#: 上标 / 下标字号倍率：与 `ggcore.plotmath.SUPERSCRIPT_CEX` 同值（R plotmath 0.7）。
SCRIPT_CEX = 0.7
#: 上标抬升 / 下标下沉（em，相对当前字号）：与 `ggcore.plotmath.SCRIPT_SHIFT_EM` 同值。
SCRIPT_SHIFT_EM = 0.502

#: 最多展开的嵌套层数；超过之后把开标记当字面文本，避免病态输入打爆递归栈。
MAX_DEPTH = 32
#: 单次解析的工作量预算（逐字符 + 每次尝试）。病态嵌套会按层重扫，预算把
#: 最坏情况钉在毫秒级，而不是指数级。
MAX_STEPS = 100_000

_FACE_PLAIN = 1
_FACE_BOLD = 2
_FACE_ITALIC = 3
_FACE_BOLD_ITALIC = 4

#: HTML 风格的 flag 标签（左闭右同名的 `</name>`）。
_FLAG_TAGS = {"b": "bold", "strong": "bold", "i": "italic", "em": "italic", "code": "code"}
#: 上标 / 下标标签 → 基线方向（向上为正）。
_SCRIPT_TAGS = {"sup": 1, "sub": -1}

_TAG_RE = re.compile(r"^\s*([A-Za-z][A-Za-z0-9]*)\b(.*)$", re.S)
_STYLE_ATTR_RE = re.compile(r"""style\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I)
_COLOR_RE = re.compile(r"(?:^|;)\s*color\s*:\s*([^;\"']+)", re.I)


@dataclass(frozen=True, slots=True)
class RichRun:
    """一段同样式的文本。``face`` 与 ``ggcore.geom.text.FONT_FACES`` 的整数一致。"""

    text: str
    face: int = _FACE_PLAIN
    colour: str | None = None
    cex: float = 1.0
    rise_em: float = 0.0
    code: bool = False

    @property
    def styled(self) -> bool:
        """这一段是否带任何样式（`has_markup()` 用）。"""
        return (
            self.face != _FACE_PLAIN
            or self.colour is not None
            or self.cex != 1.0
            or self.rise_em != 0.0
            or self.code
        )


@dataclass(frozen=True, slots=True)
class _Style:
    """解析过程中的当前样式（不可变，嵌套时 replace）。"""

    bold: bool = False
    italic: bool = False
    code: bool = False
    colour: str | None = None
    cex: float = 1.0
    rise_em: float = 0.0

    @property
    def face(self) -> int:
        if self.bold and self.italic:
            return _FACE_BOLD_ITALIC
        if self.bold:
            return _FACE_BOLD
        if self.italic:
            return _FACE_ITALIC
        return _FACE_PLAIN

    def run(self, text: str) -> RichRun:
        return RichRun(text, self.face, self.colour, self.cex, self.rise_em, self.code)


def _script(style: _Style, direction: int) -> _Style:
    """进入上标 / 下标：字号乘 0.7，基线按**父级**字号偏移 ±0.502em。"""
    return replace(
        style,
        cex=style.cex * SCRIPT_CEX,
        rise_em=style.rise_em + direction * SCRIPT_SHIFT_EM * style.cex,
    )


def _span_colour(attributes: str) -> str | None:
    match = _STYLE_ATTR_RE.search(attributes)
    if match is None:
        return None
    declared = match.group(1) if match.group(1) is not None else match.group(2)
    colour = _COLOR_RE.search(declared or "")
    if colour is None:
        return None
    value = colour.group(1).strip()
    return value or None


def _opener(text: str, index: int) -> tuple[str, str, int] | None:
    """识别一个**开**标记，返回 `(样式键, 闭合字面, 开标记长度)`。"""
    if text.startswith("**", index):
        return "b", "**", 2
    char = text[index]
    if char == "*":
        return "i", "*", 1
    if char == "`":
        return "code", "`", 1
    if char != "<":
        return None
    end = text.find(">", index + 1)
    if end < 0:
        return None
    inner = text[index + 1 : end]
    if inner.startswith("/"):
        return None  # 闭合标记只在递归里消费，顶层出现就是字面文本
    match = _TAG_RE.match(inner)
    if match is None:
        return None
    name = match.group(1).lower()
    if name in _FLAG_TAGS or name in _SCRIPT_TAGS:
        return name, f"</{name}>", end - index + 1
    if name == "span":
        return "span", "</span>", end - index + 1
    return None


def _styled(style: _Style, kind: str, attributes: str = "") -> _Style:
    if kind == "span":
        colour = _span_colour(attributes)
        return style if colour is None else replace(style, colour=colour)
    if kind in _FLAG_TAGS:
        return replace(style, **{_FLAG_TAGS[kind]: True})
    return _script(style, _SCRIPT_TAGS[kind])


def _flush(out: list[RichRun], style: _Style, text: str) -> None:
    if not text:
        return
    run = style.run(text)
    if out and (
        out[-1].face,
        out[-1].colour,
        out[-1].cex,
        out[-1].rise_em,
        out[-1].code,
    ) == (run.face, run.colour, run.cex, run.rise_em, run.code):
        out[-1] = replace(out[-1], text=out[-1].text + text)
        return
    out.append(run)


class _Parser:
    """一次性解析器：持有文本与工作量预算，避免病态嵌套把递归放大成指数级。"""

    def __init__(self, text: str) -> None:
        self.text = text
        self.steps = 0
        self.exhausted = False

    def run(self) -> list[RichRun]:
        out: list[RichRun] = []
        self._into(0, None, _Style(), out, 0)
        return out

    def _into(
        self,
        start: int,
        close: str | None,
        style: _Style,
        out: list[RichRun],
        depth: int,
    ) -> int | None:
        """解析到 `close` 为止；成功返回闭合之后的位置，失败返回 None。

        失败时调用方按快照截断 `out`，再把开标记当字面文本写回，所以「未闭合」
        不会吞字符；工作量一旦超预算就整段按字面处理，不再尝试嵌套。
        """
        text = self.text
        index = start
        chunk_start = start
        while index < len(text):
            self.steps += 1
            if self.steps > MAX_STEPS:
                self.exhausted = True
            if close is not None and text.startswith(close, index):
                _flush(out, style, text[chunk_start:index])
                return index + len(close)
            opener = None
            if not self.exhausted and depth < MAX_DEPTH:
                opener = _opener(text, index)
            if opener is None:
                index += 1
                continue
            kind, closer, length = opener
            _flush(out, style, text[chunk_start:index])
            snapshot = len(out)
            attributes = text[index : index + length] if kind == "span" else ""
            result = self._into(
                index + length,
                closer,
                _styled(style, kind, attributes),
                out,
                depth + 1,
            )
            if result is not None and len(out) > snapshot:
                index = result
                chunk_start = index
                continue
            # 未闭合 / 空内容：撤掉这次尝试，开标记按字面文本继续。
            del out[snapshot:]
            literal = text[index : index + length]
            _flush(out, style, literal)
            index += length
            chunk_start = index
        if close is not None:
            return None
        _flush(out, style, text[chunk_start:])
        return len(text)


def parse(text: str) -> tuple[RichRun, ...]:
    """把一段标记文本拆成 runs；未知 / 未配对的标记原样保留在文本里。"""
    source = "" if text is None else str(text)
    return tuple(run for run in _Parser(source).run() if run.text)


def plain_text(text: str) -> str:
    """去掉**已识别**标记后的纯文本（未知标记按字面保留）。"""
    return "".join(run.text for run in parse(text))


def has_markup(text: str) -> bool:
    """这段文本里是否有会被解析成样式的标记。"""
    return any(run.styled for run in parse(text))
