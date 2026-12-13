"""SIL-1211 · 等价 geom 写法，行 16：分组蜂群图（3 组 × 2 子组）。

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
    ("A", "u"): sil1209_normal(12, 4.2, 0.45),
    ("A", "v"): sil1209_normal(12, 4.8, 0.55),
    ("B", "u"): sil1209_normal(12, 5.6, 0.60),
    ("B", "v"): sil1209_normal(12, 6.2, 0.50),
    ("C", "u"): sil1209_normal(12, 6.6, 0.55),
    ("C", "v"): sil1209_normal(12, 7.2, 0.65),
}

BOUNDS = {"x": [0.5, 3.5], "y": [0.0, 10.0]}


def build():
    frame = {"x": [], "y": [], "group": [], "colour": []}
    for index, name in enumerate(("A", "B", "C")):
        for sub_index, subgroup in enumerate(("u", "v")):
            values = GROUPS[(name, subgroup)]
            center = float(index + 1) + (-0.28 if sub_index == 0 else 0.28)
            frame["x"].extend(sil1209_swarm(values, center))
            frame["y"].extend(values)
            frame["group"].extend([name] * len(values))
            frame["colour"].extend([subgroup] * len(values))
    fills = sil1209_palette_for(["u", "v"])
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
