"""SRplot 复刻：哑铃图（Dumbbell chart）。

源：https://www.bioinformatics.com.cn/plot_basic_dumbbell_chart_032_en
demo 数据 23 行 × 3 列（gene / Deletion / Amplification）；左右点独立配色，中间灰色连线。
"""

from ggcore.plot import (
    aes,
    geom_point,
    geom_segment,
    ggplot,
    labs,
    scale_colour_manual,
    scale_x_continuous,
    scale_y_discrete,
    theme_classic,
)
from ggcore.theme import element_text, theme
from ggio.frame import to_column_table

GENES = [
    "BMPER",
    "SLC26A4",
    "DDC",
    "ORM2",
    "TNNC2",
    "KCNS1",
    "ACTN2",
    "ACTA1",
    "SAA2",
    "POU2F1",
    "KRT75",
    "KRT6B",
    "KRT6A",
    "KRT5",
    "KCNJ15",
    "RDH16",
    "PGC",
    "MYOT",
    "SERPINA3",
    "SLC6A14",
    "KRT16",
    "COL17A1",
    "AQP9",
]
DELETION = [
    1.0163,
    2.6423,
    2.2358,
    2.2358,
    2.6423,
    2.4390,
    7.9268,
    8.9431,
    2.6423,
    5.2846,
    4.2683,
    4.2683,
    4.2683,
    4.2683,
    5.4878,
    4.2683,
    5.0813,
    6.0976,
    8.1301,
    6.7073,
    9.9593,
    16.0569,
    11.5854,
]
AMPLIFICATION = [
    20.7317,
    20.3252,
    19.7154,
    11.9919,
    7.5203,
    7.5203,
    6.3008,
    5.8943,
    5.6911,
    5.6911,
    5.0813,
    5.0813,
    5.0813,
    5.0813,
    4.8780,
    4.6748,
    4.2683,
    4.0650,
    3.2520,
    2.8455,
    1.6260,
    1.6260,
    1.2195,
]

DATA = {
    "gene": GENES * 2,
    "value": DELETION + AMPLIFICATION,
    "series": ["Deletion"] * len(GENES) + ["Amplification"] * len(GENES),
}
SEGMENTS = {"gene": GENES, "deletion": DELETION, "amplification": AMPLIFICATION}

SIZE = [10, 12]


def build():
    p = (
        ggplot()
        + geom_segment(
            aes(y="gene", yend="gene", x="deletion", xend="amplification"),
            data=to_column_table(SEGMENTS),
            colour="grey75",
            linewidth=0.7,
        )
        + geom_point(
            aes(x="value", y="gene", colour="series"),
            data=to_column_table(DATA),
            size=2.4,
        )
        + scale_colour_manual(values={"Deletion": "#E64B35", "Amplification": "#4DBBD5"})
        + scale_x_continuous(limits=(0, 22), expand=(0, 0))
        + scale_y_discrete(limits=tuple(reversed(GENES)))
        + labs(x="CNV frequency", y=None, colour=None)
        + theme_classic()
        + theme(
            **{
                "legend.position": "right",
                "axis.text.y": element_text(size=8),
            }
        )
    )
    return {"plot": p, "size": SIZE}
