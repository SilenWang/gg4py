"""示例：线性拟合 + 置信区间（`geom_smooth(method = "lm", se = TRUE)`）。

对应参考图 <https://r-graph-gallery.com/50-51-52-scatter-plot-with-ggplot2.html>。
参考图把「散点 / 线性趋势 / 趋势 + 置信带」三张并排；这里取第三张（信息最全）。
数据按参考图的 `1:100 + rnorm(...)` 生成，固定种子保证重跑逐字节一致。

参考图的 `theme_ipsum()` 来自 `hrbrthemes`，不在 ggplot2 主包里；这里用本体的
`theme_minimal()` 对齐观感，不扩依赖。

    pixi run examples:scatterplot-smooth    # 重画本目录下的 scatterplot-smooth.png / .svg
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from gg4py import aes, from_dict, geom_point, geom_smooth, ggplot, labs, theme_minimal

SLUG = "scatterplot-smooth"
SIZE_IN = (7.6, 5.2)


def data():
    """`my_x = 1:100 + N(0, 9)`、`my_y = 1:100 + N(0, 16)`（固定种子）。"""
    rng = np.random.default_rng(42)
    base = np.arange(1.0, 101.0)
    my_x = base + rng.normal(0.0, 9.0, base.size)
    my_y = base + rng.normal(0.0, 16.0, base.size)
    return from_dict({"my_x": my_x, "my_y": my_y})


def plot() -> ggplot:
    return (
        ggplot(data(), aes(x="my_x", y="my_y"))
        + geom_point(colour="#69b3a2")
        + geom_smooth(method="lm", formula="y ~ x", colour="red", fill="#69b3a2", se=True)
        + labs(x="my_x", y="my_y")
        + theme_minimal()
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
