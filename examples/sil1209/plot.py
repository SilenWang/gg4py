"""示例目录入口：SIL-1212 的 11 例 + SIL-1211 的 12 例 + 一张总览图。

`eq_anno.py` 是 SIL-1212（计划 §4.2）的 11 个等价标注例子，`eq_geoms.py` 是
SIL-1211（计划 §4.1）的 12 个等价 geom 例子；本文件是 `examples/<name>/` 画廊
契约要求的 `plot.py`（每个示例目录都要有 `plot.py` + `<name>.png|svg`）：

    pixi run examples:sil1209

先逐例写 `out/<行号>-<slug>.{svg,png}`（ANNO 11 例 + GEOM 12 例，行号都按
SIL-1196 的 158 行清单），再把 4 张 ANNO 代表图（行 4 / 8 / 18 / 113）与 12 张
GEOM 图拼成一张 4×4 的总览 `sil1209.svg` / `sil1209.png`（画廊卡片用）。逐例
`out/` 不入库，总览图入库。
"""

from __future__ import annotations

import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_SRC = _HERE.parents[1] / "src"
for _path in (str(_SRC), str(_HERE)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import eq_anno
import eq_geoms

from gg4py import ggsave, plot_layout, wrap_plots

SIZE_IN = (16.0, 12.0)

#: 总览图取哪几行 ANNO（4 张代表图；全量 11 张在 out/ 下）。
SHEET_ROWS = (4, 8, 18, 113)


def main() -> int:
    figures = []
    for row in sorted(eq_anno.FIGURES):
        eq_anno.render(row)
        if row in SHEET_ROWS:
            figure, _size = eq_anno.FIGURES[row]()
            figures.append(figure)
    for row in eq_geoms.ROWS:
        figure = eq_geoms.PLOTS[row]()
        slug = eq_geoms.SLUGS[row]
        for suffix in ("svg", "png"):
            ggsave(figure, _HERE / "out" / f"{row:03d}-{slug}.{suffix}", width=4, height=3)
        figures.append(figure)
    sheet = wrap_plots(*figures, ncol=4) + plot_layout(guides="collect")
    for suffix in ("svg", "png"):
        ggsave(sheet, _HERE / f"sil1209.{suffix}", width=SIZE_IN[0], height=SIZE_IN[1])
    print(
        f"wrote {_HERE.name}/sil1209.svg + sil1209.png"
        "（4 张 ANNO 代表图 + 12 张 GEOM 图），以及 out/ 下 11 + 12 例"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
