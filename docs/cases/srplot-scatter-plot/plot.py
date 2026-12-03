"""SRplot 复刻：带线性拟合的散点图（Scatter plot）。

源：https://www.bioinformatics.com.cn/plot_basic_scatter_plot_053_en
demo 数据 10 行 × 3 列（gene / Y / X）；标记为带描边的实心点，叠加 lm 拟合线。
"""

from ggcore.plot import (
    aes,
    geom_point,
    geom_smooth,
    ggplot,
    labs,
    scale_x_continuous,
    scale_y_continuous,
    theme_classic,
)
from ggio.frame import to_column_table

DATA = {
    "gene": [
        "DAP3",
        "RHBG",
        "KHDC4",
        "ATP1A4",
        "NES",
        "BCAN",
        "CRP",
        "ARHGEF11",
        "RAB25",
        "HAPLN2",
    ],
    "y": [240, 260, 270, 230, 200, 190, 150, 120, 100, 80],
    "x": list(range(1, 11)),
}

SIZE = [4, 4]


def build():
    p = (
        ggplot(to_column_table(DATA), aes(x="x", y="y"))
        + geom_point(shape=21, size=2.8, fill="#4C78A8", colour="black", stroke=0.6)
        + geom_smooth(method="lm", formula="y ~ x", se=False, colour="#E64B35", linewidth=0.7)
        + scale_x_continuous(limits=(0, 11), expand=(0, 0))
        + scale_y_continuous(limits=(60, 290), expand=(0, 0))
        + labs(x="X", y="Y")
        + theme_classic()
    )
    return {"plot": p, "size": SIZE}
