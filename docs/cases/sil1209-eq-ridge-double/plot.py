"""SIL-1211 · 等价 geom 写法，行 12：双峰山脊图（每组两条密度错位叠加）。

自包含 case：几何只依赖 `docs/cases/_fixtures.py` 的纯函数（Pyodide 门禁会挂
这个文件），不 import `examples/` 下的任何东西。R 参考图见同目录 `expected.svg`。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from _fixtures import sil1209_normal, sil1209_ridge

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

BASE = {
    "A": sil1209_normal(22, 3.4, 0.62),
    "B": sil1209_normal(22, 4.8, 0.85),
    "C": sil1209_normal(22, 6.3, 0.70),
    "D": sil1209_normal(22, 7.6, 0.95),
}

YEAR_FILLS = {"2023": "#4C78A8", "2024": "#F58518"}


def _frame():
    import math

    rows = {"x": [], "y": [], "group": [], "year": []}
    x_low, x_high = math.inf, -math.inf
    y_low, y_high = math.inf, -math.inf
    for index, (name, values) in enumerate(BASE.items()):
        for year, shift in (("2023", -0.25), ("2024", 0.25)):
            part, xlim, ylim = sil1209_ridge(
                {name: [value + shift for value in values]},
                spacing=1.0,
                peak=0.80,
                grid_count=72,
                base_offsets={name: index * 1.0 + (0.0 if year == "2023" else 0.20)},
            )
            rows["x"].extend(part["x"])
            rows["y"].extend(part["y"])
            rows["group"].extend([f"{name}-{year}"] * len(part["x"]))
            rows["year"].extend([year] * len(part["x"]))
            x_low, x_high = min(x_low, xlim[0]), max(x_high, xlim[1])
            y_low, y_high = min(y_low, ylim[0]), max(y_high, ylim[1])
    return rows, (x_low, x_high), (y_low, y_high)


def build():
    rows, xlim, ylim = _frame()
    p = (
        ggplot(to_column_table(rows), aes(x="x", y="y", group="group", fill="year"))
        + geom_polygon(colour="black", linewidth=0.3)
        + scale_fill_manual(values=YEAR_FILLS)
        + scale_x_continuous(limits=xlim, expand=(0.0, 0.0))
        + scale_y_continuous(limits=ylim, expand=(0.0, 0.0))
        + theme_void()
        + theme(**{"legend.position": "none"})
    )
    return {"plot": p, "size": [4, 3]}
