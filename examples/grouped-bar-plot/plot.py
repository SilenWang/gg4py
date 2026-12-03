"""示例：多分组柱状图（`geom_col(position = "dodge")` + 误差线 + 数值标签）。

对应参考图 <https://www.bioinformatics.com.cn/plot_basic_group_vertical_barplots_073_en>
（SRplot）。六个通路 × 两组（野生型 / 突变型），柱高是富集分数、误差线是标准差。
数据手写，不下载任何外部文件，重跑得到逐字节相同的 PNG / SVG。

    pixi run examples:grouped-bar-plot      # 重画本目录下的 grouped-bar-plot.png / .svg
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
    geom_errorbar,
    geom_text,
    ggplot,
    labs,
    position_dodge,
    scale_fill_manual,
    theme_bw,
)
from ggcore.theme import element_blank, theme

SLUG = "grouped-bar-plot"
SIZE_IN = (7.4, 4.8)

CATEGORIES = ["PI3K", "MAPK", "JAK-STAT", "TGF-beta", "Wnt", "Notch"]
#: 两组按字母序排列：图例顺序、dodge 左右与色值绑定都跟着这个顺序走。
GROUPS = ["Control", "Treated"]
#: 两组 × 六个通路的柱高（富集分数）。
VALUES = [
    [68.4, 55.2, 47.8, 39.5, 31.2, 24.6],
    [82.1, 63.7, 58.9, 44.1, 41.8, 30.3],
]
#: 与 `VALUES` 同形的标准差。
SDS = [
    [4.1, 3.6, 3.2, 2.8, 2.4, 2.0],
    [5.0, 4.4, 3.9, 3.1, 3.0, 2.6],
]
FILLS = ["#4A90D9", "#E8743B"]
DODGE = 0.78


def data():
    """2 组 × 6 个通路；误差线用的 ymin / ymax 与标签文本一并算好。"""
    rows = {"category": [], "group": [], "value": [], "lower": [], "upper": [], "label": []}
    for group, values, sds in zip(GROUPS, VALUES, SDS, strict=True):
        for category, value, sd in zip(CATEGORIES, values, sds, strict=True):
            rows["category"].append(category)
            rows["group"].append(group)
            rows["value"].append(value)
            rows["lower"].append(round(value - sd, 2))
            rows["upper"].append(round(value + sd, 2))
            rows["label"].append(f"{value:.1f}")
    return from_dict(rows)


def plot() -> ggplot:
    dodge = position_dodge(width=DODGE)
    return (
        ggplot(data(), aes(x="category", y="value", fill="group"))
        + geom_col(position=dodge, width=0.7)
        + geom_errorbar(
            aes(ymin="lower", ymax="upper"),
            position=dodge,
            width=0.18,
            linewidth=0.6,
            colour="#333333",
        )
        + geom_text(
            aes(label="label", group="group"),
            position=dodge,
            vjust=-2.6,
            size=2.9,
            colour="#333333",
        )
        # `limits` 钉住图例顺序与色值绑定：Control 蓝、Treated 橙（与 `GROUPS` 同序）。
        + scale_fill_manual(values=FILLS, name=None, limits=GROUPS)
        + labs(title="Pathway enrichment score", x=None, y="Enrichment score")
        + theme_bw()
        # 分组柱之间不需要竖向网格线，图例放顶部一行更像参考页。
        + theme(**{"panel.grid.major.x": element_blank(), "legend.position": "top"})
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
