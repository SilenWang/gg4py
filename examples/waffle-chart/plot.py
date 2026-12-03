"""示例：半圆华夫图（waffle chart，`geom_rect` 拼贴 + `coord_radial()`）。

对应参考图 <https://www.bioinformatics.com.cn/plot_basic_circle_waffle_plot_089_en>
（SRplot）。100 个格子 = 100%，按类别顺序从内圈往外铺在半圆上，每格 1%。
没有第三方拼贴包：格子就是极坐标里的矩形（`geom_rect` 的角度 × 半径），
`coord_radial()` 把它们卷成半圆。数据手写，重跑逐字节一致。

    pixi run examples:waffle-chart      # 重画本目录下的 waffle-chart.png / .svg
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from gg4py import (
    aes,
    coord_radial,
    from_dict,
    geom_rect,
    ggplot,
    labs,
    scale_fill_manual,
    theme_void,
)

SLUG = "waffle-chart"
SIZE_IN = (6.4, 4.4)

#: 4 行 × 2 列：类别 + 百分比（相加 = 100）。
CATEGORIES = ["Stable", "Moderate", "At risk", "Lost"]
PERCENT = [46, 28, 18, 8]
FILLS = ["#4A90D9", "#59A14F", "#F5B041", "#C0504D"]
#: 每圈 10 格，共 10 圈 = 100 格。
SECTORS = 10
RINGS = 10
#: 半圆的角度范围（弧度）与内半径（留出中心空洞）。
ARC = math.pi
#: 中心空洞占半径的比例（数据从 0 起步，`inner_radius` 负责挖空）。
INNER = 0.22


def data():
    """100 个格子：按百分比顺序给类别，从内圈往外、每圈逆时针铺开。"""
    cells: list[str] = []
    for name, share in zip(CATEGORIES, PERCENT, strict=True):
        cells.extend([name] * share)
    rows = {"a0": [], "a1": [], "r0": [], "r1": [], "group": []}
    for index, name in enumerate(cells):
        ring, sector = divmod(index, SECTORS)
        rows["a0"].append(sector * ARC / SECTORS)
        rows["a1"].append((sector + 1) * ARC / SECTORS)
        rows["r0"].append(ring / RINGS)
        rows["r1"].append((ring + 1) / RINGS)
        rows["group"].append(name)
    return from_dict(rows)


def plot() -> ggplot:
    return (
        ggplot(data(), aes(xmin="a0", xmax="a1", ymin="r0", ymax="r1", fill="group"))
        + geom_rect(colour="white", linewidth=0.5)
        + scale_fill_manual(values=FILLS, name=None)
        + coord_radial(theta="x", start=0.0, end=ARC, inner_radius=INNER, expand=False)
        + labs(title="Trial retention", subtitle="each cell = 1% of enrolled patients")
        + theme_void()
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
