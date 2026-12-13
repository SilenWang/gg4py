"""示例目录入口：`examples:sil1209` 的 11 例 + 一张总览图。

`eq_anno.py` 是 SIL-1212 的 11 个例子本体；本文件是 `examples/<name>/` 画廊契约
要求的 `plot.py`（每个示例目录都要有 `plot.py` + `<name>.png` + `<name>.svg`）：

    pixi run examples:sil1209

先逐例写 `out/<行号>-<slug>.{svg,png}`，再把 4 张代表图（行 4 / 8 / 18 / 113）
拼成一张 2×2 的总览 `sil1209.svg` / `sil1209.png`（画廊卡片用）。11 张全量
`out/` 不入库；总览图入库。只取 4 张是为了资产体积：11 张全拼的 SVG 是
3.4 MB，4 张代表图约 1/6。
"""

from __future__ import annotations

import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_SRC = _HERE.parents[1] / "src"
for _path in (str(_SRC), str(_HERE)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from gg4py import ggsave, plot_layout, wrap_plots  # noqa: E402

import eq_anno  # noqa: E402

SIZE_IN = (8.0, 6.0)

#: 总览图取哪几行（4 张代表图；全量 11 张在 out/ 下）。
SHEET_ROWS = (4, 8, 18, 113)


def main() -> int:
    figures = []
    for row in sorted(eq_anno.FIGURES):
        eq_anno.render(row)
        if row in SHEET_ROWS:
            figure, _size = eq_anno.FIGURES[row]()
            figures.append(figure)
    sheet = wrap_plots(*figures, ncol=2) + plot_layout(guides="collect")
    for suffix in ("svg", "png"):
        ggsave(sheet, _HERE / f"sil1209.{suffix}", width=SIZE_IN[0], height=SIZE_IN[1])
    print(f"wrote {_HERE.name}/sil1209.svg + sil1209.png（4 张代表图），以及 out/ 下 11 例")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
