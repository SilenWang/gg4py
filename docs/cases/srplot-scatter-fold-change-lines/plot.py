"""SRplot 复刻：带倍数变化线的散点图（Scatter plot with fold change lines）。

源：https://www.bioinformatics.com.cn/plot_basic_scatter_plot_with_fc_lines_044_en
demo 数据 12500 行 × 2 列。为避免把整表写进 gallery.json，点按确定性整数公式生成
（与 R 参考脚本同一公式、同一伪随机序列），两条 y = x ± 1 的倍数变化线分色。
"""

import numpy as np

from ggcore.plot import (
    aes,
    geom_abline,
    geom_point,
    ggplot,
    labs,
    scale_colour_manual,
    scale_x_continuous,
    scale_y_continuous,
    theme_classic,
)
from ggcore.theme import theme
from ggio.frame import to_column_table

N = 12500
_INDEX = np.arange(N, dtype=np.int64)
_U = ((_INDEX * 2654435761) % 1000003) / 1000003
_V = ((_INDEX * 40503 + 12345) % 65521) / 65521
_X = 0.5 + 9 * _U
_Y = _X + (_V - 0.55) * 6
_GRP = np.where(_Y > _X + 1, "Up regulated", np.where(_Y < _X - 1, "Down regulated", "Not changed"))

DATA = {"x": _X.tolist(), "y": _Y.tolist(), "grp": _GRP.tolist()}

SIZE = [4, 4]


def build():
    p = (
        ggplot(to_column_table(DATA), aes(x="x", y="y", colour="grp"))
        + geom_point(shape=15, size=1.2, alpha=0.55)
        + geom_abline(slope=1, intercept=1, colour="#E64B35", linewidth=0.6)
        + geom_abline(slope=1, intercept=-1, colour="#00A087", linewidth=0.6)
        + scale_colour_manual(
            values={
                "Up regulated": "#E64B35",
                "Not changed": "#B0B0B0",
                "Down regulated": "#00A087",
            }
        )
        + scale_x_continuous(limits=(0.5, 9.5), expand=(0, 0))
        + scale_y_continuous(limits=(-4, 13), expand=(0, 0))
        + labs(x="Control", y="Treat", colour=None)
        + theme_classic()
        + theme(**{"legend.position": "top"})
    )
    return {"plot": p, "size": SIZE}
