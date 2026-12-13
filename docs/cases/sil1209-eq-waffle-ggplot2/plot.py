"""SIL-1211 · 等价 geom 写法，行 82：华夫图 ggplot2 版（15×15、6 类）。

自包含 case：几何只依赖 `docs/cases/_fixtures.py` 的纯函数（Pyodide 门禁会挂
这个文件），不 import `examples/` 下的任何东西。R 参考图见同目录 `expected.svg`。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from _fixtures import sil1209_palette_for, sil1209_waffle

from ggcore.plot import (
    aes,
    coord_fixed,
    geom_tile,
    ggplot,
    scale_fill_manual,
    scale_x_continuous,
    scale_y_continuous,
    theme_void,
)
from ggcore.theme import theme
from ggio.frame import to_column_table

COUNTS = {
    "Alpha": 60,
    "Beta": 50,
    "Gamma": 40,
    "Delta": 35,
    "Epsilon": 25,
    "Zeta": 15,
}

SIDE = 15

FILLS = sil1209_palette_for(COUNTS)


def build():
    tile, _ = sil1209_waffle(COUNTS, SIDE)
    p = (
        ggplot(to_column_table(tile), aes(x="x", y="y", fill="fill"))
        + geom_tile(width=1.0, height=1.0, colour="white", linewidth=0.4)
        + scale_fill_manual(values=FILLS)
        + scale_x_continuous(limits=(0.0, float(SIDE)), expand=(0.0, 0.0))
        + scale_y_continuous(limits=(0.0, float(SIDE)), expand=(0.0, 0.0))
        + coord_fixed()
        + theme_void()
        + theme(**{"legend.position": "none"})
    )
    return {"plot": p, "size": [4, 3]}
