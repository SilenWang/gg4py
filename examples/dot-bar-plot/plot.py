"""示例：点条图（dot bar plot，`geom_segment` + `geom_point` 双编码）。

对应参考图 <https://www.bioinformatics.com.cn/plot_basic_horizontal_dot_bar_plot_077_en>
（SRplot）。七条通路各有一个计数：一条从 0 拉起的细线 + 整数位置上的点，
线的长度与点的个数同时编码数值。数据手写，重跑得到逐字节相同的 PNG / SVG。

    pixi run examples:dot-bar-plot      # 重画本目录下的 dot-bar-plot.png / .svg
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
    geom_errorbarh,
    geom_point,
    ggplot,
    labs,
    scale_x_continuous,
    scale_y_discrete,
    theme_bw,
)
from ggcore.theme import element_blank, theme

SLUG = "dot-bar-plot"
SIZE_IN = (7.2, 4.6)

#: 7 行 × 2 列：通路 + 计数。
COUNTS = {
    "Apoptosis": 12,
    "Cell cycle": 10,
    "DNA repair": 9,
    "Immune response": 7,
    "Metabolism": 5,
    "Transport": 4,
    "Signaling": 2,
}
CATEGORIES = list(COUNTS)


def data():
    """横条的两端（0 → count），以及 1..count 的整数点。"""
    bars = {"category": [], "zero": [], "count": []}
    dots = {"category": [], "step": []}
    for name in CATEGORIES:
        count = COUNTS[name]
        bars["category"].append(name)
        bars["zero"].append(0.0)
        bars["count"].append(float(count))
        for step in range(1, count + 1):
            dots["category"].append(name)
            dots["step"].append(step)
    return from_dict(bars), from_dict(dots)


def plot() -> ggplot:
    bars, dots = data()
    return (
        # 横条与点阵两层各自带数据：层内 `aes()` 覆盖底图映射。
        ggplot(bars, aes(y="category"))
        + geom_errorbarh(
            aes(xmin="zero", xmax="count", y="category"),
            height=0,
            linewidth=0.7,
            colour="#B9C8D6",
        )
        + geom_point(mapping=aes(x="step", y="category"), data=dots, size=3.0, colour="#2C6E9B")
        + scale_y_discrete(limits=CATEGORIES)
        + scale_x_continuous(breaks=list(range(0, 14)))
        + labs(title="Gene count by pathway", x="Gene count", y=None)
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
