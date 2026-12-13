"""示例目录入口：SIL-1212 的 11 例 + SIL-1211 的 12 例 + SIL-1216 的 6 例
+ SIL-1220 的 1 例 + 总览图。

`eq_anno.py` 是 SIL-1212（计划 §4.2）的 11 个等价标注例子，`eq_geoms.py` 是
SIL-1211（计划 §4.1）的 12 个等价 geom 例子，`layout_tree.py` 是 SIL-1216
（计划 §5.2）的 6 个聚类树例子，`layout_heatmap.py` 是 SIL-1220（计划 §5.6）
的 1 个聚类热图例子；本文件是 `examples/<name>/` 画廊契约要求的
`plot.py`（每个示例目录都要有 `plot.py` + `<name>.png|svg`）：

    pixi run examples:sil1209

先逐例写 `out/<行号>-<slug>.{svg,png}`（ANNO 11 例 + GEOM 12 例 + TREE 6 例 +
HEATMAP 1 例，行号都按 SIL-1196 的 158 行清单），再把 4 张 ANNO 代表图（行
4 / 8 / 18 / 113）与 12 张 GEOM 图、6 张 TREE 图、1 张 HEATMAP 图拼成一张 5 列
的总览 `sil1209.svg` / `sil1209.png`
（画廊卡片用）。逐例 `out/` 不入库，总览图入库。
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
import layout_heatmap
import layout_tree

from gg4py import ggsave, plot_layout, wrap_plots

SIZE_IN = (16.0, 12.0)

#: 总览图取哪几行 ANNO（4 张代表图；全量 11 张在 out/ 下）。
SHEET_ROWS = (4, 8, 18, 113)
#: 总览图的列数：23 张（4 ANNO + 12 GEOM + 6 TREE + 1 HEATMAP）。
SHEET_COLS = 5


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
    for row in layout_tree.ROWS:
        figure = layout_tree.build_figure(row)
        slug = layout_tree.SLUGS[row]
        for suffix in ("svg", "png"):
            ggsave(figure, _HERE / "out" / f"{row:03d}-{slug}.{suffix}", width=4, height=3)
        figures.append(figure)
    for row in layout_heatmap.ROWS:
        figure = layout_heatmap.build_figure(row)
        slug = layout_heatmap.SLUGS[row]
        for suffix in ("svg", "png"):
            ggsave(figure, _HERE / "out" / f"{row:03d}-{slug}.{suffix}", width=6, height=6)
        figures.append(figure)
    sheet = wrap_plots(*figures, ncol=SHEET_COLS) + plot_layout(guides="collect")
    for suffix in ("svg", "png"):
        ggsave(sheet, _HERE / f"sil1209.{suffix}", width=SIZE_IN[0], height=SIZE_IN[1])
    print(
        f"wrote {_HERE.name}/sil1209.svg + sil1209.png"
        "（4 张 ANNO 代表图 + 12 张 GEOM 图 + 6 张 TREE 图 + 1 张 HEATMAP 图），"
        "以及 out/ 下 11 + 12 + 6 + 1 例"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
