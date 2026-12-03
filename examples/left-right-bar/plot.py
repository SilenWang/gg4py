"""示例：左右双向条形图（`geom_col` 正负方向 + `coord_flip()`）。

对应参考图 <https://www.bioinformatics.com.cn/plot_basic_left_right_bar_plot_100_en>
（SRplot）。九个基因的 log2 倍数变化：正值向右、负值向左，方向本身决定填充色。
数据手写，不下载外部文件，重跑得到逐字节相同的 PNG / SVG。

    pixi run examples:left-right-bar      # 重画本目录下的 left-right-bar.png / .svg
"""

from __future__ import annotations

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from gg4py import (
    aes,
    coord_flip,
    from_dict,
    geom_col,
    geom_hline,
    ggplot,
    labs,
    scale_fill_manual,
    scale_x_discrete,
    theme_bw,
)
from ggcore.theme import element_blank, theme

SLUG = "left-right-bar"
SIZE_IN = (7.2, 4.8)

#: 9 行 × 2 列：基因 + log2 fold change（正上、负下）。
GENES = ["IL6", "TNF", "CXCL8", "MYC", "STAT3", "JUN", "FOS", "SOCS3", "DUSP1"]
FOLD_CHANGE = [3.4, 2.8, 2.1, 1.5, 0.9, -0.7, -1.4, -2.2, -3.1]
FILLS = {"Up": "#C0504D", "Down": "#4A90D9"}


def data():
    """方向列由数值符号派生，图例直接给「上调 / 下调」。"""
    rows = {"gene": [], "fold_change": [], "direction": []}
    for gene, change in zip(GENES, FOLD_CHANGE, strict=True):
        rows["gene"].append(gene)
        rows["fold_change"].append(change)
        rows["direction"].append("Up" if change > 0 else "Down")
    return from_dict(rows)


def plot() -> ggplot:
    return (
        ggplot(data(), aes(x="gene", y="fold_change", fill="direction"))
        + geom_col(width=0.68)
        + coord_flip()
        + geom_hline(yintercept=0.0, linewidth=0.6, colour="#555555")
        + scale_fill_manual(values=FILLS, name=None)
        # `coord_flip()` 之前基因在 x 轴上，类别顺序由 x 标度决定（翻转后渲染在 y 轴）。
        + scale_x_discrete(limits=GENES)
        + labs(title="Differential expression", x=None, y="log2 fold change")
        + theme_bw()
        + theme(**{"panel.grid.major.y": element_blank(), "legend.position": "top"})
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
