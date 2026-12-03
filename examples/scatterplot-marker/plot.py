"""示例：把变量映射到标记的外观（`aes(colour = )`）。

对应参考图 <https://r-graph-gallery.com/274-map-a-variable-to-ggplot2-scatterplot.html>。
三组鸢尾花按 `Species` 映射颜色，图例由标度自动生成。数据是 R 内置的 `iris`
（150 行），逐值内联。

参考图的 `theme_ipsum()` 来自 `hrbrthemes`，不在 ggplot2 主包里；这里用本体的
`theme_minimal()` 对齐白底 + 浅网格观感，不扩依赖。

    pixi run examples:scatterplot-marker    # 重画本目录下的 scatterplot-marker.png / .svg
"""

from __future__ import annotations

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from gg4py import aes, from_dict, geom_point, ggplot, labs, theme_minimal

SLUG = "scatterplot-marker"
SIZE_IN = (7.0, 5.2)

#: `datasets::iris` 的 `Sepal.Length,Sepal.Width,Species`（150 行，按 R 的行序）。
IRIS_ROWS = """\
5.1,3.5,setosa
4.9,3.0,setosa
4.7,3.2,setosa
4.6,3.1,setosa
5.0,3.6,setosa
5.4,3.9,setosa
4.6,3.4,setosa
5.0,3.4,setosa
4.4,2.9,setosa
4.9,3.1,setosa
5.4,3.7,setosa
4.8,3.4,setosa
4.8,3.0,setosa
4.3,3.0,setosa
5.8,4.0,setosa
5.7,4.4,setosa
5.4,3.9,setosa
5.1,3.5,setosa
5.7,3.8,setosa
5.1,3.8,setosa
5.4,3.4,setosa
5.1,3.7,setosa
4.6,3.6,setosa
5.1,3.3,setosa
4.8,3.4,setosa
5.0,3.0,setosa
5.0,3.4,setosa
5.2,3.5,setosa
5.2,3.4,setosa
4.7,3.2,setosa
4.8,3.1,setosa
5.4,3.4,setosa
5.2,4.1,setosa
5.5,4.2,setosa
4.9,3.1,setosa
5.0,3.2,setosa
5.5,3.5,setosa
4.9,3.6,setosa
4.4,3.0,setosa
5.1,3.4,setosa
5.0,3.5,setosa
4.5,2.3,setosa
4.4,3.2,setosa
5.0,3.5,setosa
5.1,3.8,setosa
4.8,3.0,setosa
5.1,3.8,setosa
4.6,3.2,setosa
5.3,3.7,setosa
5.0,3.3,setosa
7.0,3.2,versicolor
6.4,3.2,versicolor
6.9,3.1,versicolor
5.5,2.3,versicolor
6.5,2.8,versicolor
5.7,2.8,versicolor
6.3,3.3,versicolor
4.9,2.4,versicolor
6.6,2.9,versicolor
5.2,2.7,versicolor
5.0,2.0,versicolor
5.9,3.0,versicolor
6.0,2.2,versicolor
6.1,2.9,versicolor
5.6,2.9,versicolor
6.7,3.1,versicolor
5.6,3.0,versicolor
5.8,2.7,versicolor
6.2,2.2,versicolor
5.6,2.5,versicolor
5.9,3.2,versicolor
6.1,2.8,versicolor
6.3,2.5,versicolor
6.1,2.8,versicolor
6.4,2.9,versicolor
6.6,3.0,versicolor
6.8,2.8,versicolor
6.7,3.0,versicolor
6.0,2.9,versicolor
5.7,2.6,versicolor
5.5,2.4,versicolor
5.5,2.4,versicolor
5.8,2.7,versicolor
6.0,2.7,versicolor
5.4,3.0,versicolor
6.0,3.4,versicolor
6.7,3.1,versicolor
6.3,2.3,versicolor
5.6,3.0,versicolor
5.5,2.5,versicolor
5.5,2.6,versicolor
6.1,3.0,versicolor
5.8,2.6,versicolor
5.0,2.3,versicolor
5.6,2.7,versicolor
5.7,3.0,versicolor
5.7,2.9,versicolor
6.2,2.9,versicolor
5.1,2.5,versicolor
5.7,2.8,versicolor
6.3,3.3,virginica
5.8,2.7,virginica
7.1,3.0,virginica
6.3,2.9,virginica
6.5,3.0,virginica
7.6,3.0,virginica
4.9,2.5,virginica
7.3,2.9,virginica
6.7,2.5,virginica
7.2,3.6,virginica
6.5,3.2,virginica
6.4,2.7,virginica
6.8,3.0,virginica
5.7,2.5,virginica
5.8,2.8,virginica
6.4,3.2,virginica
6.5,3.0,virginica
7.7,3.8,virginica
7.7,2.6,virginica
6.0,2.2,virginica
6.9,3.2,virginica
5.6,2.8,virginica
7.7,2.8,virginica
6.3,2.7,virginica
6.7,3.3,virginica
7.2,3.2,virginica
6.2,2.8,virginica
6.1,3.0,virginica
6.4,2.8,virginica
7.2,3.0,virginica
7.4,2.8,virginica
7.9,3.8,virginica
6.4,2.8,virginica
6.3,2.8,virginica
6.1,2.6,virginica
7.7,3.0,virginica
6.3,3.4,virginica
6.4,3.1,virginica
6.0,3.0,virginica
6.9,3.1,virginica
6.7,3.1,virginica
6.9,3.1,virginica
5.8,2.7,virginica
6.8,3.2,virginica
6.7,3.3,virginica
6.7,3.0,virginica
6.3,2.5,virginica
6.5,3.0,virginica
6.2,3.4,virginica
5.9,3.0,virginica"""


def data():
    """`iris` 的花萼长宽 + 物种（150 行，数值原样）。"""
    sepal_length: list[float] = []
    sepal_width: list[float] = []
    species: list[str] = []
    for line in IRIS_ROWS.splitlines():
        length, width, name = line.split(",")
        sepal_length.append(float(length))
        sepal_width.append(float(width))
        species.append(name)
    return from_dict({"sepal_length": sepal_length, "sepal_width": sepal_width, "Species": species})


def plot() -> ggplot:
    return (
        ggplot(data(), aes(x="sepal_length", y="sepal_width", colour="Species"))
        + geom_point(size=6)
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
