"""SRplot 复刻：表达量配对连线图（Expression connection lines）。

源：https://www.bioinformatics.com.cn/plot_basic_expression_connection_lines_029_en
demo 数据 7 行 × 3 列（重复 / Normal / Cancer）；两组各 7 个点，同一条重复左右相连。
"""

from ggcore.plot import (
    aes,
    geom_line,
    geom_point,
    ggplot,
    labs,
    scale_colour_manual,
    scale_shape_manual,
    scale_x_discrete,
    scale_y_continuous,
    theme_classic,
)
from ggcore.theme import theme
from ggio.frame import to_column_table

NORMAL = [1.2, 2.2, 1.2, 2.2, 2.3, 2.4, 1.8]
CANCER = [8.5, 9.1, 11.2, 10.2, 14.5, 13.4, 11.5]

DATA = {
    "sample": ["Normal"] * 7 + ["Cancer"] * 7,
    "value": NORMAL + CANCER,
    "rep": [f"rep{i}" for i in range(1, 8)] * 2,
}

SIZE = [4, 5]


def build():
    p = (
        ggplot(to_column_table(DATA), aes(x="sample", y="value", group="rep"))
        + geom_line(colour="grey60", linewidth=0.5)
        + geom_point(aes(colour="sample", shape="sample"), size=2.4)
        + scale_colour_manual(values={"Normal": "#4C78A8", "Cancer": "#E64B35"})
        + scale_shape_manual(values={"Normal": 15, "Cancer": 16})
        + scale_x_discrete(limits=("Normal", "Cancer"))
        + scale_y_continuous(limits=(0, 16), expand=(0, 0))
        + labs(x=None, y="Expression of METTL3")
        + theme_classic()
        + theme(**{"legend.position": "none"})
    )
    return {"plot": p, "size": SIZE}
