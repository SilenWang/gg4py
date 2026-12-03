"""SRplot 复刻：多组散点 + 回归线（multi-group scatter plots with regressions）。

源：https://www.bioinformatics.com.cn/plot_basic_multi_group_scatter_plot_041_en
demo 数据 10 行 × 3 列（X / Y / group）；两组各自 lm 拟合，颜色与形状按组区分。
"""

from ggcore.plot import (
    aes,
    geom_point,
    geom_smooth,
    ggplot,
    labs,
    scale_colour_manual,
    scale_shape_manual,
    scale_x_continuous,
    theme_classic,
)
from ggcore.theme import theme
from ggio.frame import to_column_table

DATA = {
    "x": list(range(1, 11)),
    "y": [240, 260, 270, 230, 200, 190, 150, 120, 100, 80],
    "group": ["g1"] * 4 + ["g2"] * 6,
}

SIZE = [4, 4]


def build():
    p = (
        ggplot(to_column_table(DATA), aes(x="x", y="y", colour="group", shape="group"))
        + geom_point(size=2.4)
        + geom_smooth(method="lm", formula="y ~ x", se=False, linewidth=0.7)
        + scale_colour_manual(values={"g1": "#E64B35", "g2": "#4DBBD5"})
        + scale_shape_manual(values={"g1": 16, "g2": 17})
        + scale_x_continuous(limits=(0, 11), expand=(0, 0))
        + labs(x="X", y="Y", colour=None, shape=None)
        + theme_classic()
        + theme(**{"legend.position": "top"})
    )
    return {"plot": p, "size": SIZE}
