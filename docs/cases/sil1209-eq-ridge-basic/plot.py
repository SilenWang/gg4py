"""SIL-1211 · 等价 geom 写法，行 11：山脊图（density 多边形按组加 y 偏移）。

自包含 case：几何只依赖 `docs/cases/_fixtures.py` 的纯函数（Pyodide 门禁会挂
这个文件），不 import `examples/` 下的任何东西。R 参考图见同目录 `expected.svg`。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from _fixtures import sil1209_normal, sil1209_palette_for, sil1209_ridge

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
    "setosa": sil1209_normal(20, 3.2, 0.55),
    "versicolor": sil1209_normal(20, 4.6, 0.75),
    "virginica": sil1209_normal(20, 6.1, 0.60),
    "other": sil1209_normal(20, 7.4, 0.85),
}

FILLS = sil1209_palette_for(GROUPS)


def build():
    rows, xlim, ylim = sil1209_ridge(GROUPS, spacing=1.0, peak=1.05)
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
