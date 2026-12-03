"""示例：竖向堆叠柱状图（`geom_col(position = "stack")`）。

对应参考图 <https://www.bioinformatics.com.cn/plot_basic_vertical_stack_bar_plot_075_en>
（SRplot）。八种细胞类型 × 三个细胞周期相位（G1 / S / G2），柱高按相位堆叠。
数据手写，不下载外部文件，重跑得到逐字节相同的 PNG / SVG。

    pixi run examples:vertical-stack-bar      # 重画本目录下的 vertical-stack-bar.png / .svg
"""

from __future__ import annotations

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from gg4py import (
    aes,
    from_dict,
    geom_col,
    ggplot,
    labs,
    position_stack,
    scale_fill_manual,
    theme_bw,
)
from ggcore.theme import element_blank, element_text, theme

SLUG = "vertical-stack-bar"
SIZE_IN = (7.6, 4.8)

CELL_TYPES = [
    "T cell",
    "B cell",
    "NK cell",
    "Monocyte",
    "Macrophage",
    "Dendritic",
    "Neutrophil",
    "Platelet",
]
PHASES = ["G1", "S", "G2"]
#: 三相位 × 八种细胞的占比（每组三值相加约等于 100）。
SHARES = [
    [58, 62, 55, 64, 51, 60, 66, 57],
    [26, 23, 29, 22, 31, 25, 21, 27],
    [16, 15, 16, 14, 18, 15, 13, 16],
]
FILLS = ["#7FB3D5", "#F5B041", "#58D68D"]


def data():
    """3 个相位 × 8 种细胞类型的长表。"""
    rows = {"cell": [], "phase": [], "share": []}
    for phase, shares in zip(PHASES, SHARES, strict=True):
        for cell, share in zip(CELL_TYPES, shares, strict=True):
            rows["cell"].append(cell)
            rows["phase"].append(phase)
            rows["share"].append(float(share))
    return from_dict(rows)


def plot() -> ggplot:
    return (
        ggplot(data(), aes(x="cell", y="share", fill="phase"))
        + geom_col(position=position_stack(), width=0.66)
        + scale_fill_manual(values=FILLS, name="Phase")
        + labs(title="Cell cycle phase composition", x=None, y="Share of cells (%)")
        + theme_bw()
        + theme(
            **{
                "panel.grid.major.x": element_blank(),
                "legend.position": "right",
                # 八种细胞类型横向排不下，旋转 35° 并右对齐。
                "axis.text.x": element_text(angle=35, hjust=1.0),
            }
        )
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
