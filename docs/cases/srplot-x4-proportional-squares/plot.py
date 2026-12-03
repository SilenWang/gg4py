"""SRplot 复刻：x4 比例方块面积图（x4 proportional square area chart）。

源：https://www.bioinformatics.com.cn/plot_basic_x4_proportional_squre_area_chart_030_en
demo 数据 4 行 × 5 列（时间点 + geneA..geneD）。每个方块面积 ∝ 该基因四个时间点之和，
边长取 √(value/max)，四个方块按 2×2 网格排布。
"""

from ggcore.plot import (
    aes,
    geom_rect,
    geom_text,
    ggplot,
    scale_fill_manual,
    scale_x_continuous,
    scale_y_continuous,
    theme_void,
)
from ggcore.theme import theme
from ggio.frame import to_column_table

DATA = {
    "gene": ["geneA", "geneB", "geneC", "geneD"],
    "total": [26.6, 33.0, 23.0, 15.0],
    "xmin": [0.1005, 0.52, 0.1130, 0.5850],
    "xmax": [0.4595, 0.92, 0.4470, 0.8550],
    "ymin": [0.5405, 0.52, 0.1130, 0.1450],
    "ymax": [0.8995, 0.92, 0.4470, 0.4150],
    "xc": [0.28, 0.72, 0.28, 0.72],
    "yc": [0.72, 0.72, 0.28, 0.28],
    "label": ["geneA 26.6", "geneB 33.0", "geneC 23.0", "geneD 15.0"],
}

SIZE = [4, 4]


def build():
    p = (
        ggplot(to_column_table(DATA))
        + geom_rect(aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax", fill="gene"))
        + geom_text(aes(x="xc", y="yc", label="label"), size=3.4, colour="white")
        + scale_fill_manual(
            values={
                "geneA": "#E64B35",
                "geneB": "#4DBBD5",
                "geneC": "#00A087",
                "geneD": "#3C5488",
            }
        )
        + scale_x_continuous(limits=(0, 1), expand=(0, 0))
        + scale_y_continuous(limits=(0, 1), expand=(0, 0))
        + theme_void()
        + theme(**{"legend.position": "right"})
    )
    return {"plot": p, "size": SIZE}
