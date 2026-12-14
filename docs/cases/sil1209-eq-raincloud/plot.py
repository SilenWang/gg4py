"""SIL-1211 · 等价 geom 写法，行 141：云雨图（半小提琴 + 箱线 + 抖动点）。

自包含 case：几何只依赖 `docs/cases/_fixtures.py` 的纯函数（Pyodide 门禁会挂
这个文件），不 import `examples/` 下的任何东西。R 参考图见同目录 `expected.svg`。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from _fixtures import sil1209_normal, sil1209_palette_for, sil1209_raincloud

from ggcore.plot import (
    aes,
    geom_point,
    geom_polygon,
    geom_rect,
    geom_segment,
    ggplot,
    scale_colour_manual,
    scale_fill_manual,
    scale_x_continuous,
    scale_y_continuous,
    theme_void,
)
from ggcore.theme import theme
from ggio.frame import to_column_table

GROUPS = {
    "A": sil1209_normal(30, 4.2, 0.85),
    "B": sil1209_normal(30, 5.6, 1.00),
    "C": sil1209_normal(30, 6.9, 0.75),
}

FILLS = sil1209_palette_for(GROUPS)


def build():
    layers = sil1209_raincloud(GROUPS)
    bounds = layers["bounds"]
    p = (
        ggplot()
        + geom_polygon(
            data=to_column_table(layers["polygon"]),
            mapping=aes(x="x", y="y", group="group", fill="group"),
            colour="black",
            linewidth=0.4,
        )
        + geom_rect(
            data=to_column_table(layers["rect"]),
            mapping=aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax"),
            fill="white",
            colour="black",
            linewidth=0.4,
        )
        + geom_segment(
            data=to_column_table(layers["segment"]),
            mapping=aes(x="x", y="y", xend="xend", yend="yend"),
            colour="black",
            linewidth=0.4,
        )
        + geom_point(
            data=to_column_table(layers["point"]),
            mapping=aes(x="x", y="y", colour="group"),
            size=1.2,
            shape=19,
        )
        + scale_fill_manual(values=FILLS)
        + scale_colour_manual(values=FILLS)
        + scale_x_continuous(limits=tuple(bounds["x"]), expand=(0.0, 0.0))
        + scale_y_continuous(limits=tuple(bounds["y"]), expand=(0.0, 0.0))
        + theme_void()
        + theme(**{"legend.position": "none"})
    )
    return {"plot": p, "size": [4, 3]}
