"""示例：竖向点图（vertical dot plot，`geom_point` 整数点堆叠）。

对应参考图 <https://www.bioinformatics.com.cn/plot_basic_vertical_dot_bar_plot_074_en>
（SRplot）。六条通路各有一个富集基因计数，计数展开成 1、2、3… 的整数点，
y 轴是离散类别 —— 点在哪里结束，计数就是多少。数据手写，重跑逐字节一致。

    pixi run examples:vertical-dot-plot      # 重画本目录下的 vertical-dot-plot.png / .svg
"""

from __future__ import annotations

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from gg4py import (
    aes,
    from_dict,
    geom_point,
    ggplot,
    labs,
    scale_x_continuous,
    scale_y_discrete,
    theme_bw,
)
from ggcore.theme import element_blank, theme

SLUG = "vertical-dot-plot"
SIZE_IN = (7.0, 4.4)

#: 通路 → 富集基因数（1 行样例里是 6 个计数）。
COUNTS = {
    "Apoptosis": 8,
    "Cell cycle": 7,
    "DNA repair": 6,
    "Immune response": 5,
    "Metabolism": 4,
    "Transport": 3,
}
CATEGORIES = list(COUNTS)


def data():
    """把每个计数展开成 `1..count` 的整数点。"""
    category: list[str] = []
    step: list[int] = []
    for name in CATEGORIES:
        for position in range(1, COUNTS[name] + 1):
            category.append(name)
            step.append(position)
    return from_dict({"category": category, "step": step})


def plot() -> ggplot:
    return (
        ggplot(data(), aes(x="step", y="category"))
        + geom_point(size=3.0, colour="#2C6E9B")
        # `limits` 自上而下列出类别，保持参考页的顺序。
        + scale_y_discrete(limits=CATEGORIES)
        + scale_x_continuous(breaks=list(range(0, 10)))
        + labs(title="Enriched genes per pathway", x="Gene count", y=None)
        + theme_bw()
        + theme(**{"panel.grid.major.y": element_blank(), "panel.grid.minor": element_blank()})
    )


def main() -> None:
    from gg4py import ggsave  # 顶层入口惰性加载 skia 后端（X1 约束不变）

    here = Path(__file__).resolve().parent
    width, height = SIZE_IN
    p = plot()
    result = ggsave(p, here / f"{SLUG}.png", width=width, height=height, dpi=150)
    ggsave(p, here / f"{SLUG}.svg", width=width, height=height)
    print(f"{result.path.name}: {result.size_px[0]}×{result.size_px[1]} px, {result.bytes} bytes")


if __name__ == "__main__":
    main()
