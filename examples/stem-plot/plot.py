"""示例：火柴杆图（stem plot，`geom_segment` + `geom_point`）。

对应参考图 <https://www.bioinformatics.com.cn/plot_basic_stem_plot_071_en>（SRplot）。
每个基因一条从基线 y = 0 拉到数值的线段，末端一个点；数据是手写的突变负荷，
不下载任何外部数据，所以重跑得到逐字节相同的 PNG / SVG。

    pixi run examples:stem-plot      # 重画本目录下的 stem-plot.png / stem-plot.svg
"""

from __future__ import annotations

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from gg4py import aes, from_dict, geom_linerange, geom_point, ggplot, labs, theme_bw

SLUG = "stem-plot"
SIZE_IN = (7.2, 4.6)

GENES = ["TP53", "EGFR", "MYC", "KRAS", "BRCA1", "PTEN", "RB1", "CDKN2A"]
#: 每个基因的突变负荷（每 Mb）。
VALUES = [42.5, 38.1, 33.7, 29.4, 25.8, 21.2, 16.6, 11.3]


def data():
    """8 个基因 × 1 个数值；`zero` 列是每根杆的固定起点（基线 0）。"""
    return from_dict({"gene": GENES, "value": VALUES, "zero": [0.0] * len(GENES)})


def plot() -> ggplot:
    return (
        ggplot(data(), aes(x="gene", y="value"))
        # 杆用 `geom_linerange`：ymin / ymax 两端都走美学映射，0 → 数值。
        + geom_linerange(aes(ymin="zero", ymax="value"), linewidth=0.9, colour="#4A6FA5")
        + geom_point(size=3.0, colour="#1F3B57")
        + labs(title="Mutation burden by gene", x=None, y="Mutations per Mb")
        + theme_bw()
    )


def main() -> None:
    from gg4py import ggsave  # 顶层入口惰性加载 skia 后端（X1 约束不变）

    here = Path(__file__).resolve().parent
    width, height = SIZE_IN
    p = plot()
    result = ggsave(p, here / f"{SLUG}.png", width=width, height=height, dpi=150)
    ggsave(p, here / f"{SLUG}.svg", width=width, height=height)
    print(f"{result.path.name}: {result.size_px[0]}×{result.size_px[1]} px, {result.bytes} bytes")


if __name__ == "__main__":
    main()
