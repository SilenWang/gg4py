"""示例：自定义散点图的标记外观（`geom_point()` 的 `color` / `fill` / `shape` / `alpha`）。

对应参考图 <https://r-graph-gallery.com/273-custom-your-scatterplot-ggplot2.html>。
数据是 R 内置的 `iris`（150 行），逐值内联；标记按参考图设成半透明的
橙色描边 + 蓝绿色填充多边形（`shape = 21`）。

参考图第二段用了 `hrbrthemes::theme_ipsum()`。`theme_ipsum` 不是 ggplot2 主包，
这里用本体主题 `theme_minimal()` 对齐它的白底 + 浅网格观感，不扩依赖。

    pixi run examples:scatterplot-custom    # 重画本目录下的 scatterplot-custom.png / .svg
"""

from __future__ import annotations

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from gg4py import aes, from_dict, geom_point, ggplot, labs, theme_minimal

SLUG = "scatterplot-custom"
SIZE_IN = (7.0, 5.2)

#: `datasets::iris` 的 `Sepal.Length,Sepal.Width`（150 行，按 R 的行序）。
SEPAL_ROWS = """\
5.1,3.5
4.9,3.0
4.7,3.2
4.6,3.1
5.0,3.6
5.4,3.9
4.6,3.4
5.0,3.4
4.4,2.9
4.9,3.1
5.4,3.7
4.8,3.4
4.8,3.0
4.3,3.0
5.8,4.0
5.7,4.4
5.4,3.9
5.1,3.5
5.7,3.8
5.1,3.8
5.4,3.4
5.1,3.7
4.6,3.6
5.1,3.3
4.8,3.4
5.0,3.0
5.0,3.4
5.2,3.5
5.2,3.4
4.7,3.2
4.8,3.1
5.4,3.4
5.2,4.1
5.5,4.2
4.9,3.1
5.0,3.2
5.5,3.5
4.9,3.6
4.4,3.0
5.1,3.4
5.0,3.5
4.5,2.3
4.4,3.2
5.0,3.5
5.1,3.8
4.8,3.0
5.1,3.8
4.6,3.2
5.3,3.7
5.0,3.3
7.0,3.2
6.4,3.2
6.9,3.1
5.5,2.3
6.5,2.8
5.7,2.8
6.3,3.3
4.9,2.4
6.6,2.9
5.2,2.7
5.0,2.0
5.9,3.0
6.0,2.2
6.1,2.9
5.6,2.9
6.7,3.1
5.6,3.0
5.8,2.7
6.2,2.2
5.6,2.5
5.9,3.2
6.1,2.8
6.3,2.5
6.1,2.8
6.4,2.9
6.6,3.0
6.8,2.8
6.7,3.0
6.0,2.9
5.7,2.6
5.5,2.4
5.5,2.4
5.8,2.7
6.0,2.7
5.4,3.0
6.0,3.4
6.7,3.1
6.3,2.3
5.6,3.0
5.5,2.5
5.5,2.6
6.1,3.0
5.8,2.6
5.0,2.3
5.6,2.7
5.7,3.0
5.7,2.9
6.2,2.9
5.1,2.5
5.7,2.8
6.3,3.3
5.8,2.7
7.1,3.0
6.3,2.9
6.5,3.0
7.6,3.0
4.9,2.5
7.3,2.9
6.7,2.5
7.2,3.6
6.5,3.2
6.4,2.7
6.8,3.0
5.7,2.5
5.8,2.8
6.4,3.2
6.5,3.0
7.7,3.8
7.7,2.6
6.0,2.2
6.9,3.2
5.6,2.8
7.7,2.8
6.3,2.7
6.7,3.3
7.2,3.2
6.2,2.8
6.1,3.0
6.4,2.8
7.2,3.0
7.4,2.8
7.9,3.8
6.4,2.8
6.3,2.8
6.1,2.6
7.7,3.0
6.3,3.4
6.4,3.1
6.0,3.0
6.9,3.1
6.7,3.1
6.9,3.1
5.8,2.7
6.8,3.2
6.7,3.3
6.7,3.0
6.3,2.5
6.5,3.0
6.2,3.4
5.9,3.0"""


def data():
    """`iris` 的花萼长宽两列（150 行，数值原样）。"""
    sepal_length: list[float] = []
    sepal_width: list[float] = []
    for line in SEPAL_ROWS.splitlines():
        length, width = line.split(",")
        sepal_length.append(float(length))
        sepal_width.append(float(width))
    return from_dict({"sepal_length": sepal_length, "sepal_width": sepal_width})


def plot() -> ggplot:
    return (
        ggplot(data(), aes(x="sepal_length", y="sepal_width"))
        + geom_point(
            colour="orange",
            fill="#69b3a2",
            shape=21,
            alpha=0.5,
            size=6,
            stroke=2,
        )
        + labs(x="Sepal length", y="Sepal width")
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
