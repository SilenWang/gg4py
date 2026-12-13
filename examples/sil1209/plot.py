"""示例：SIL-1211 的 12 例「等价 geom 写法」索引图。

目录约定（`docs/cases/README.md` / `tools/gallery/links.py`）要求
`examples/<name>/` 有一张可重画的 `plot.py` 与 `<name>.png|svg` 资产；12 个
示例本身定义在 `eq_geoms.py`（每例一个 `plot_<行号>()`），这里把它们排成
4 × 3 的索引图，方便一眼看全：

    pixi run examples:sil1209      # 重画本目录下的 sil1209.png / sil1209.svg

逐例的参考图与验收在 `docs/cases/sil1209-eq-*`，口径见
`docs/notes/sil1209-examples.md`。
"""

from __future__ import annotations

import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE.parent) not in sys.path:
    sys.path.insert(0, str(_HERE.parent))

from sil1209.eq_geoms import PLOTS, ROWS

SLUG = "sil1209"
SIZE_IN = (16.0, 9.0)


def index_plot():
    """12 例排成 4 × 3；顺序与 `ROWS` 一致。"""
    from gg4py import wrap_plots

    return wrap_plots(*[PLOTS[row]() for row in ROWS], ncol=4)


def main() -> int:
    from gg4py import ggsave

    here = _HERE
    width, height = SIZE_IN
    plot = index_plot()
    png = ggsave(plot, here / f"{SLUG}.png", width=width, height=height, dpi=100)
    ggsave(plot, here / f"{SLUG}.svg", width=width, height=height)
    print(f"{png.path.name}: {png.size_px[0]}×{png.size_px[1]} px, {png.bytes} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
