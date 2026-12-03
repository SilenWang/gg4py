"""示例：散点图 + 轴边地毯（`geom_rug()`）。

对应参考图 <https://r-graph-gallery.com/276-scatterplot-with-rug-ggplot2.html>。
`geom_rug()` 在两条轴上各画一道短刻度，用点的密度展示单变量分布。数据是 R 内置的
`iris`（150 行），逐值内联；只保留 `Sepal.Length` / `Petal.Length` 两列。

    pixi run examples:scatterplot-rug    # 重画本目录下的 scatterplot-rug.png / .svg
"""

from __future__ import annotations

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from gg4py import aes, from_dict, geom_point, geom_rug, ggplot, labs

SLUG = "scatterplot-rug"
SIZE_IN = (7.0, 5.2)

#: `datasets::iris` 的 `Sepal.Length,Petal.Length`（150 行，按 R 的行序）。
LENGTH_ROWS = """\
5.1,1.4
4.9,1.4
4.7,1.3
4.6,1.5
5.0,1.4
5.4,1.7
4.6,1.4
5.0,1.5
4.4,1.4
4.9,1.5
5.4,1.5
4.8,1.6
4.8,1.4
4.3,1.1
5.8,1.2
5.7,1.5
5.4,1.3
5.1,1.4
5.7,1.7
5.1,1.5
5.4,1.7
5.1,1.5
4.6,1.0
5.1,1.7
4.8,1.9
5.0,1.6
5.0,1.6
5.2,1.5
5.2,1.4
4.7,1.6
4.8,1.6
5.4,1.5
5.2,1.5
5.5,1.4
4.9,1.5
5.0,1.2
5.5,1.3
4.9,1.4
4.4,1.3
5.1,1.5
5.0,1.3
4.5,1.3
4.4,1.3
5.0,1.6
5.1,1.9
4.8,1.4
5.1,1.6
4.6,1.4
5.3,1.5
5.0,1.4
7.0,4.7
6.4,4.5
6.9,4.9
5.5,4.0
6.5,4.6
5.7,4.5
6.3,4.7
4.9,3.3
6.6,4.6
5.2,3.9
5.0,3.5
5.9,4.2
6.0,4.0
6.1,4.7
5.6,3.6
6.7,4.4
5.6,4.5
5.8,4.1
6.2,4.5
5.6,3.9
5.9,4.8
6.1,4.0
6.3,4.9
6.1,4.7
6.4,4.3
6.6,4.4
6.8,4.8
6.7,5.0
6.0,4.5
5.7,3.5
5.5,3.8
5.5,3.7
5.8,3.9
6.0,5.1
5.4,4.5
6.0,4.5
6.7,4.7
6.3,4.4
5.6,4.1
5.5,4.0
5.5,4.4
6.1,4.6
5.8,4.0
5.0,3.3
5.6,4.2
5.7,4.2
5.7,4.2
6.2,4.3
5.1,3.0
5.7,4.1
6.3,6.0
5.8,5.1
7.1,5.9
6.3,5.6
6.5,5.8
7.6,6.6
4.9,4.5
7.3,6.3
6.7,5.8
7.2,6.1
6.5,5.1
6.4,5.3
6.8,5.5
5.7,5.0
5.8,5.1
6.4,5.3
6.5,5.5
7.7,6.7
7.7,6.9
6.0,5.0
6.9,5.7
5.6,4.9
7.7,6.7
6.3,4.9
6.7,5.7
7.2,6.0
6.2,4.8
6.1,4.9
6.4,5.6
7.2,5.8
7.4,6.1
7.9,6.4
6.4,5.6
6.3,5.1
6.1,5.6
7.7,6.1
6.3,5.6
6.4,5.5
6.0,4.8
6.9,5.4
6.7,5.6
6.9,5.1
5.8,5.1
6.8,5.9
6.7,5.7
6.7,5.2
6.3,5.0
6.5,5.2
6.2,5.4
5.9,5.1"""


def data():
    """`iris` 的花萼长与花瓣长两列（150 行，数值原样）。"""
    sepal_length: list[float] = []
    petal_length: list[float] = []
    for line in LENGTH_ROWS.splitlines():
        sepal, petal = line.split(",")
        sepal_length.append(float(sepal))
        petal_length.append(float(petal))
    return from_dict({"sepal_length": sepal_length, "petal_length": petal_length})


def plot() -> ggplot:
    return (
        ggplot(data(), aes(x="sepal_length", y="petal_length"))
        + geom_point()
        + geom_rug(colour="steelblue", alpha=0.1, length=0.04)
        + labs(x="Sepal length", y="Petal length")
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
