"""显著性标注（SIL-1230 / B3-SIGNIF；计划 §6.9，SIL-1196 行 10、84）。

`annotate_signif(x1, x2, y, p, label)` 只负责**几何与文本排布**：把一对比较画成
一个三段括号（左竖 / 横 / 右竖）+ 一条文字，返回一个
:class:`~ggcore.layer.LayerGroup`，`p + annotate_signif(...)` 等价于

```python
p + annotate("segment", x=[x1, x1, x2], y=[y, top, top], xend=[x1, x2, x2],
             yend=[top, top, y])
  + annotate("text", x=(x1 + x2) / 2, y=top + text_offset, label=label, ...)
```

三点刻意收窄的范围（与扩展包 `ggsignif` / `ggstatsplot` 的分工一致）：

1. **不做统计检验、不做多重比较**：`p` 只校验范围并记进 `LayerGroup.meta`，
   绝不参与文案生成；
2. **符号映射由调用方传入**：`*` / `**` / `***` / `ns` 或 `p = 0.012` 这类文字
   全部由调用方决定 `label`。内核里没有显著性阈值表，示例里的 `_stars()` 是
   示例自己的策略；
3. **不新增 IR 图元、不改渲染器**：括号是 3 条现有 `segment`，文字是 1 个现有
   `text` 节点；`annotate_signif()` 输出与「手写核心 `geom_segment` + `annotate`」
   的图逐字节相同（`tests/test_geom_signif.py` 的 T1 就是拿这两张图比 SVG）。

坐标全部在**数据空间**，与 `annotate()` 同口径：`y` 是括号下端，`height` 是括号
竖直段的高度（数据单位），`text_offset` 是文字锚点相对括号横线的额外偏移。
刻意不提供 npc 单位：参考线在数据坐标里，跨图复用时才能跟数据一起缩放。

```python
from gg4py import annotate_signif, geom_col, ggplot, aes

p = (ggplot(df, aes(x="group", y="value"))
     + geom_col()
     + annotate_signif(1, 2, y=10.5, p=0.0004, label="***", height=0.8))
```
"""

from __future__ import annotations

import math
from numbers import Real
from typing import Any

from ggcore.annotations import annotate
from ggcore.layer import LayerGroup

__all__ = ["annotate_signif", "signif_segments"]


def _finite(name: str, value: Any) -> float:
    """把参数收敛成有限 float；非数值 / NaN / inf 都当场报错，不静默画错。"""
    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError(f"annotate_signif({name}=) 必须是数值，收到 {value!r}")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"annotate_signif({name}=) 必须是有限数值，收到 {value!r}")
    return number


def signif_segments(
    x1: float,
    x2: float,
    y: float,
    height: float,
) -> tuple[tuple[float, float, float, float], ...]:
    """括号的 3 段端点（数据坐标），顺序固定为「左竖 / 横 / 右竖」。

    每项是 ``(x, y, xend, yend)``，与 `geom_segment` 的美学同名。顺序固定是为了
    让「核心 `geom_segment` + `annotate` 手写的参考图」能逐字节复现——换顺序会
    换 IR 里 `segments` 缓冲的行序，视觉相同但字节不同。
    """
    x1v = _finite("x1", x1)
    x2v = _finite("x2", x2)
    yv = _finite("y", y)
    hv = _finite("height", height)
    if x1v == x2v:
        raise ValueError(f"annotate_signif() 的 x1 / x2 不能相等（都被 {x1v!r}）；括号宽度为 0")
    if hv <= 0:
        raise ValueError(f"annotate_signif(height=) 必须 > 0，收到 {height!r}")
    top = yv + hv
    return (
        (x1v, yv, x1v, top),
        (x1v, top, x2v, top),
        (x2v, top, x2v, yv),
    )


def annotate_signif(
    x1: float,
    x2: float,
    y: float,
    p: float,
    label: str,
    *,
    height: float = 0.1,
    text_offset: float = 0.0,
    colour: str = "black",
    color: str | None = None,
    linewidth: float = 0.5,
    linetype: int = 1,
    alpha: float = 1.0,
    size: float = 3.87,
    family: str = "",
    fontface: int | str = 1,
    hjust: float = 0.5,
    vjust: float = 0.0,
    angle: float = 0.0,
) -> LayerGroup:
    """一对比较的显著性括号 + 文本（详见模块 docstring）。

    参数
    ----
    x1, x2, y
        比较的两端与括号下端（**数据坐标**）。`x1 == x2` 直接报错：宽度为 0 的
        括号没有意义，也不会被静默修正成别的组。
    p
        调用方算好的 p 值（0..1）。**只校验、只记录**，不生成文案、不做检验。
    label
        括号上方要画的文字，由调用方给：`*` / `**` / `***` / `ns` 或
        `p = 0.012` 都行。符号映射不在内核里。
    height
        竖直段高度（data units，默认 0.1）；**必填语义**上由调用方按 y 轴量级给，
        大范围数据里请显式传值。
    text_offset
        文字锚点相对括号横线的额外偏移（data units）。
    colour / color, linewidth, linetype, alpha
        括号的线属性，与 `annotate("segment", ...)` 同名同义。
    size, family, fontface, hjust, vjust, angle
        文字的排版属性，与 `annotate("text", ...)` 同名同义（`size` 是 mm）。
    """

    if color is not None:
        colour = color
    if not isinstance(label, str) or not label:
        raise TypeError(
            "annotate_signif(label=) 必须是非空字符串；"
            "`*` / `**` / `***` / `ns` 等符号映射由调用方决定，内核不猜"
        )
    pv = _finite("p", p)
    if not 0.0 <= pv <= 1.0:
        raise ValueError(f"annotate_signif(p=) 必须落在 0..1，收到 {p!r}")

    height_v = _finite("height", height)
    offset_v = _finite("text_offset", text_offset)
    segments = signif_segments(x1, x2, y, height_v)
    top = segments[1][1]

    xs, ys, xends, yends = zip(*segments, strict=True)
    bracket = annotate(
        "segment",
        x=list(xs),
        y=list(ys),
        xend=list(xends),
        yend=list(yends),
        colour=colour,
        linewidth=linewidth,
        linetype=linetype,
        alpha=alpha,
    )
    text = annotate(
        "text",
        x=(segments[0][0] + segments[2][0]) / 2.0,
        y=top + offset_v,
        label=label,
        colour=colour,
        size=size,
        family=family,
        fontface=fontface,
        hjust=hjust,
        vjust=vjust,
        angle=angle,
        alpha=alpha,
    )
    return LayerGroup(
        (bracket, text),
        meta={
            "p": pv,
            "label": label,
            "x1": segments[0][0],
            "x2": segments[2][0],
            "y": segments[0][1],
            "top": top,
            "height": height_v,
            "text_offset": offset_v,
            "text_x": (segments[0][0] + segments[2][0]) / 2.0,
            "text_y": top + offset_v,
        },
    )
