"""示例：横向堆叠柱状图（`geom_col(position = "stack")` + `coord_flip()`）。

对应参考图 <https://www.bioinformatics.com.cn/plot_basic_horizontal_stack_bar_plot_076_en>
（SRplot）。七个样本 × 三种成分，横向堆叠；填充色带一点透明度，重叠处更柔和。
数据手写，不下载外部文件，重跑得到逐字节相同的 PNG / SVG。

    pixi run examples:horizontal-stack-bar      # 重画本目录下的 horizontal-stack-bar.png / .svg
"""

from __future__ import annotations

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from gg4py import (
    aes,
    coord_flip,
    from_dict,
    geom_col,
    ggplot,
    labs,
    position_stack,
    scale_fill_manual,
    theme_bw,
)
from ggcore.theme import element_blank, theme

SLUG = "horizontal-stack-bar"
SIZE_IN = (7.4, 4.6)

SAMPLES = ["S1", "S2", "S3", "S4", "S5", "S6", "S7"]
PARTS = ["Protein", "Lipid", "Carbohydrate"]
#: 三成分 × 七个样本的占比（每行相加为 100）。
SHARES = [
    [42, 38, 45, 36, 48, 40, 44],
    [33, 36, 30, 38, 28, 34, 31],
    [25, 26, 25, 26, 24, 26, 25],
]
FILLS = ["#E8743B", "#4A90D9", "#59A14F"]


def data():
    """3 种成分 × 7 个样本的长表。"""
    rows = {"sample": [], "part": [], "share": []}
    for part, shares in zip(PARTS, SHARES, strict=True):
        for sample, share in zip(SAMPLES, shares, strict=True):
            rows["sample"].append(sample)
            rows["part"].append(part)
            rows["share"].append(float(share))
    return from_dict(rows)


def plot() -> ggplot:
    return (
        ggplot(data(), aes(x="sample", y="share", fill="part"))
        + geom_col(position=position_stack(), width=0.68, alpha=0.85)
        + coord_flip()
        + scale_fill_manual(values=FILLS, name="Component")
        + labs(title="Sample composition", x=None, y="Share (%)")
        + theme_bw()
        + theme(**{"panel.grid.major.y": element_blank(), "legend.position": "right"})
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
