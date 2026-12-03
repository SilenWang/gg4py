"""SRplot 复刻：基因上下调倍数条形图（gene fold change bar plot）。

源：https://www.bioinformatics.com.cn/plot_basic_gene_up_down_bar_plot_014_en
demo 数据 2 行 × 7 列（第一行基因名、第二行 log2FC）；红 = 上调、绿 = 下调。
"""

from ggcore.plot import (
    aes,
    geom_col,
    geom_hline,
    ggplot,
    labs,
    scale_fill_manual,
    scale_x_discrete,
    scale_y_continuous,
    theme_bw,
)
from ggcore.theme import element_blank, element_text, theme
from ggio.frame import to_column_table

DATA = {
    "gene": ["miR-1", "miR-2", "miR-3", "miR-4", "miR-5", "miR-6"],
    "fc": [3.3, 2.5, 2.3, -2.2, -3.4, -3.8],
    "direction": ["up", "up", "up", "down", "down", "down"],
}

SIZE = [4, 3]


def build():
    p = (
        ggplot(to_column_table(DATA), aes(x="gene", y="fc", fill="direction"))
        + geom_col(width=0.7)
        + geom_hline(yintercept=0, linewidth=0.4, colour="black")
        + scale_fill_manual(values={"up": "#E64B35", "down": "#00A087"})
        + scale_x_discrete(limits=tuple(DATA["gene"]))
        + scale_y_continuous(limits=(-4.5, 4.5), expand=(0, 0))
        + labs(x=None, y="log2 fold change")
        + theme_bw()
        + theme(
            **{
                "legend.position": "none",
                "axis.text.x": element_text(angle=45, hjust=1),
                "panel.grid.major.x": element_blank(),
                "panel.grid.minor": element_blank(),
            }
        )
    )
    return {"plot": p, "size": SIZE}
