"""示例：单变量密度曲线（`geom_density()`）。

对应参考图 <https://r-graph-gallery.com/21-distribution-plot-using-ggplot2.html>。
参考图从 GitHub 读 Airbnb 房价 CSV 并筛掉 `price >= 300`；这里不下载外部数据，
用一段固定种子的对数正态样本复刻同样的右偏分布（中位数约 90，长尾截到 300）。

参考图的 `theme_ipsum()` 来自 `hrbrthemes`，不在 ggplot2 主包里；这里用本体的
`theme_minimal()` 对齐观感，不扩依赖。

    pixi run examples:density-basic    # 重画本目录下的 density-basic.png / .svg
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from gg4py import aes, from_dict, geom_density, ggplot, labs, theme_minimal

SLUG = "density-basic"
SIZE_IN = (7.6, 5.0)


def data():
    """固定种子的对数正态房价样本，筛掉 300 以上的长尾（同参考图的 `price < 300`）。"""
    rng = np.random.default_rng(21)
    price = rng.lognormal(mean=4.5, sigma=0.5, size=1500)
    price = price[price < 300.0]
    return from_dict({"price": [float(item) for item in price]})


def plot() -> ggplot:
    return (
        ggplot(data(), aes(x="price"))
        + geom_density(fill="#69b3a2", colour="#e9ecef", alpha=0.8)
        + labs(title="Night price distribution of Airbnb apartments", x="price", y="density")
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
