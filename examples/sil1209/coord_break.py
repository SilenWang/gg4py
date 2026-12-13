"""示例：`coord_break()` 单面板纵向断轴（SIL-1209 计划 §4.3，行 152）。

对应参考图「bar plot with truncation」：柱子数值跨两个量级时，把中间一段
y 区间挖掉、压缩成两段等高的面板，小柱子和大柱子同时可读。断口位置画在
y 轴外沿（两条平行斜线），刻度与网格线在断口里自动消失。

在本目录用 pixi 的 dev 环境运行该脚本即可（第一批统一任务 `examples:sil1209`
由 SIL-1211 引入）。输出 `coord-break.png` / `coord-break.svg`。断轴是 opt-in 能力：
不写 `coord_break()` 的图完全走原来的 `coord_cartesian()` 路径。
"""

from __future__ import annotations

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from gg4py import (
    aes,
    coord_break,
    from_dict,
    geom_col,
    ggplot,
    labs,
    scale_fill_manual,
    theme_minimal,
)

SLUG = "coord-break"
SIZE_IN = (6.4, 4.4)

#: 六个处理组的响应值：三组在低量级、三组在高量级；断口 (300, 900) 挖掉中间。
GROUPS = ["A", "B", "C", "D", "E", "F"]
VALUES = [120.0, 165.0, 240.0, 980.0, 1040.0, 1120.0]
BREAK = (300.0, 900.0)
COLORS = ["#4C78A8", "#4C78A8", "#4C78A8", "#F58518", "#F58518", "#F58518"]


def data():
    return from_dict({"group": GROUPS, "value": VALUES, "tier": ["low"] * 3 + ["high"] * 3})


def plot() -> ggplot:
    return (
        ggplot(data(), aes(x="group", y="value", fill="tier"))
        + geom_col(width=0.68)
        + coord_break(y=[BREAK])
        + scale_fill_manual(values={"low": COLORS[0], "high": COLORS[3]})
        + theme_minimal()
        + labs(
            title="Bar plot with truncation",
            subtitle="y 轴断口 (300, 900)：段内线性、断口内不画数据",
            x="Treatment",
            y="Response",
            fill=None,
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
