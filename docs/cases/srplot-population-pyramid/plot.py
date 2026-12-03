"""SRplot 复刻：双 Y 轴人口金字塔（dual Y bars / population pyramids）。

源：https://www.bioinformatics.com.cn/plot_basic_dual_y_axis_horizontal_bar_plot_037_en
18 个年龄组 × 2 组数据；右侧为女性正值、左侧为男性负值，coord_flip 后横向排列，
负半轴的刻度标签取绝对值（等价于双轴）。
"""

from ggcore.plot import (
    aes,
    coord_flip,
    geom_col,
    ggplot,
    labs,
    scale_fill_manual,
    scale_x_discrete,
    scale_y_continuous,
    theme_classic,
)
from ggcore.theme import theme
from ggio.frame import to_column_table

AGES = [
    "0-4",
    "5-9",
    "10-14",
    "15-19",
    "20-24",
    "25-29",
    "30-34",
    "35-39",
    "40-44",
    "45-49",
    "50-54",
    "55-59",
    "60-64",
    "65-69",
    "70-74",
    "75-79",
    "80-84",
    "85+",
]
MALE = [4.1, 4.3, 4.2, 4.0, 3.9, 3.8, 3.7, 3.6, 3.4, 3.2, 2.9, 2.6, 2.2, 1.8, 1.4, 1.0, 0.6, 0.3]
FEMALE = [3.9, 4.1, 4.0, 3.9, 3.8, 3.7, 3.6, 3.5, 3.4, 3.3, 3.1, 2.9, 2.6, 2.3, 1.9, 1.5, 1.1, 0.7]

DATA = {
    "age": AGES * 2,
    "sex": ["Men"] * len(AGES) + ["Women"] * len(AGES),
    "pop": MALE + [-value for value in FEMALE],
}

SIZE = [6, 7]


def build():
    p = (
        ggplot(to_column_table(DATA), aes(x="age", y="pop", fill="sex"))
        + geom_col(width=0.8)
        + coord_flip()
        + scale_fill_manual(values={"Men": "#4DBBD5", "Women": "#E64B35"})
        + scale_x_discrete(limits=tuple(AGES))
        + scale_y_continuous(
            breaks=(-4, -2, 0, 2, 4),
            labels=("4", "2", "0", "2", "4"),
            limits=(-5, 5),
            expand=(0, 0),
        )
        + labs(x="Age", y="Population in millions", fill=None)
        + theme_classic()
        + theme(**{"legend.position": "top"})
    )
    return {"plot": p, "size": SIZE}
