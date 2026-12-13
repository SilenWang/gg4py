"""SIL-1211 · 等价 geom 写法，行 131：joyplot（6 组强重叠山脊）。

自包含 case：几何只依赖 `docs/cases/_fixtures.py` 的纯函数（Pyodide 门禁会挂
这个文件），不 import `examples/` 下的任何东西。R 参考图见同目录 `expected.svg`。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from _fixtures import SIL1209_SEQ_BLUES, sil1209_normal, sil1209_ridge

from ggcore.plot import (
    aes,
    geom_polygon,
    ggplot,
    scale_fill_manual,
    scale_x_continuous,
    scale_y_continuous,
    theme_void,
)
from ggcore.theme import theme
from ggio.frame import to_column_table

GROUPS = {
    "g1": sil1209_normal(24, 2.0, 0.55),
    "g2": sil1209_normal(24, 3.3, 0.65),
    "g3": sil1209_normal(24, 4.5, 0.60),
    "g4": sil1209_normal(24, 5.7, 0.70),
    "g5": sil1209_normal(24, 6.9, 0.60),
    "g6": sil1209_normal(24, 8.1, 0.75),
}

FILLS = {name: SIL1209_SEQ_BLUES[index] for index, name in enumerate(GROUPS)}


def build():
    rows, xlim, ylim = sil1209_ridge(
        GROUPS, spacing=0.72, peak=1.10, grid_count=80, bandwidth_scale=0.8
    )
    p = (
        ggplot(to_column_table(rows), aes(x="x", y="y", group="group", fill="group"))
        + geom_polygon(colour="black", linewidth=0.3)
        + scale_fill_manual(values=FILLS)
        + scale_x_continuous(limits=xlim, expand=(0.0, 0.0))
        + scale_y_continuous(limits=ylim, expand=(0.0, 0.0))
        + theme_void()
        + theme(**{"legend.position": "none"})
    )
    return {"plot": p, "size": [4, 3]}
