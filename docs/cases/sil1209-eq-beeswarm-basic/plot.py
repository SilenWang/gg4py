"""SIL-1211 · 等价 geom 写法，行 15：蜂群图（确定性列偏移）。

自包含 case：几何只依赖 `docs/cases/_fixtures.py` 的纯函数（Pyodide 门禁会挂
这个文件），不 import `examples/` 下的任何东西。R 参考图见同目录 `expected.svg`。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from _fixtures import sil1209_normal, sil1209_palette_for, sil1209_swarm

from ggcore.plot import (
    aes,
    geom_point,
    ggplot,
    scale_colour_manual,
    scale_x_continuous,
    scale_y_continuous,
    theme_void,
)
from ggcore.theme import theme
from ggio.frame import to_column_table

GROUPS = {
    "setosa": sil1209_normal(12, 4.3, 0.55),
    "versicolor": sil1209_normal(12, 5.2, 0.70),
    "virginica": sil1209_normal(12, 6.1, 0.45),
    "other": sil1209_normal(12, 6.8, 0.85),
}

BOUNDS = {"x": [0.5, 4.5], "y": [0.0, 10.0]}


def build():
    frame = {"x": [], "y": [], "group": [], "colour": []}
    for index, (name, values) in enumerate(GROUPS.items()):
        frame["x"].extend(sil1209_swarm(values, float(index + 1)))
        frame["y"].extend(values)
        frame["group"].extend([name] * len(values))
        frame["colour"].extend([name] * len(values))
    fills = sil1209_palette_for({name: None for name in GROUPS})
    p = (
        ggplot(to_column_table(frame), aes(x="x", y="y", colour="colour"))
        + geom_point(size=1.6, shape=19)
        + scale_colour_manual(values=fills)
        + scale_x_continuous(limits=BOUNDS["x"], expand=(0.0, 0.0))
        + scale_y_continuous(limits=BOUNDS["y"], expand=(0.0, 0.0))
        + theme_void()
        + theme(**{"legend.position": "none"})
    )
    return {"plot": p, "size": [4, 3]}
