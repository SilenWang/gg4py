"""SIL-1211 · 等价 geom 写法，行 83：华夫图（组与子组）。

自包含 case：几何只依赖 `docs/cases/_fixtures.py` 的纯函数（Pyodide 门禁会挂
这个文件），不 import `examples/` 下的任何东西。R 参考图见同目录 `expected.svg`。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from _fixtures import sil1209_palette_for, sil1209_waffle

from ggcore.plot import (
    aes,
    coord_fixed,
    geom_segment,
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
    "G1-a": 10,
    "G1-b": 10,
    "G1-c": 10,
    "G2-a": 12,
    "G2-b": 10,
    "G2-c": 8,
    "G3-a": 8,
    "G3-b": 6,
    "G3-c": 6,
    "G4-a": 6,
    "G4-b": 8,
    "G4-c": 6,
}

SIDE = 10

_TILE, _BOUNDARIES = sil1209_waffle(COUNTS, SIDE)

FILLS = sil1209_palette_for(sorted(set(_TILE["fill"])))


def build():
    tile, boundaries = _TILE, _BOUNDARIES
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
    if boundaries:
        segments = {
            "x": [row[0] for row in boundaries],
            "y": [row[1] for row in boundaries],
            "xend": [row[2] for row in boundaries],
            "yend": [row[3] for row in boundaries],
        }
        p = p + geom_segment(
            data=to_column_table(segments),
            mapping=aes(x="x", y="y", xend="xend", yend="yend"),
            inherit_aes=False,
            colour="#333333",
            linewidth=1.2,
        )
    return {"plot": p, "size": [4, 3]}
