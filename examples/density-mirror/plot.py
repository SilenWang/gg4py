"""示例：镜像密度图 + 标签（`geom_density()` 取负的 `after_stat("density")`）。

对应参考图 <https://r-graph-gallery.com/density_mirror_ggplot2.html>。两组分布共用
一条 y = 0 的基线：一组画在基线上方，另一组把同一列密度取负后画在下方，组名用
`geom_label()` 写在各自的色块里。数据是固定种子的两段正态样本。

本页与 `examples/mirrored-density` 同源：那例用 `annotate("text")` 标组名，这例
按参考图补上 `geom_label()` 的矩形标签；gallery 若只留一条，可任选其一。

    pixi run examples:density-mirror    # 重画本目录下的 density-mirror.png / .svg
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from gg4py import aes, after_stat, annotate, from_dict, geom_density, ggplot, labs, theme_minimal

SLUG = "density-mirror"
SIZE_IN = (7.0, 5.0)

UPPER = "#69b3a2"
LOWER = "#404080"


def data():
    """两段固定种子的正态样本：`var1` 在上、`var2`（均值 +2）在下。"""
    rng = np.random.default_rng(9)
    return (
        from_dict({"var1": rng.normal(0.0, 1.0, 1000)}),
        from_dict({"var2": rng.normal(2.0, 1.0, 1000)}),
    )


def plot() -> ggplot:
    first, second = data()
    return (
        ggplot(first, aes(x="var1", y=after_stat("density")))
        + geom_density(fill=UPPER, colour=UPPER)
        + annotate("label", x=4.5, y=0.25, label="variable1", colour=UPPER)
        + geom_density(
            data=second,
            mapping=aes(x="var2", y=after_stat("-density")),
            fill=LOWER,
            colour=LOWER,
        )
        + annotate("label", x=4.5, y=-0.25, label="variable2", colour=LOWER)
        + labs(x="value of x", y="density")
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
