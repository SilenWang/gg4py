"""示例：给散点加文字标签与单个标注（`geom_text()` / `geom_label()`）。

对应参考图 <https://r-graph-gallery.com/275-add-text-labels-with-ggplot2.html>。
`mtcars` 前 30 行：散点 + 车名文字（`nudge_x` / `nudge_y` 让文字离开点，
`check_overlap` 丢掉互相重叠的标签），右下再放一个 `geom_label` 标注框。
数据是 R 内置的 `mtcars`，逐值内联（只保留车名、`wt`、`mpg`）。

    pixi run examples:scatterplot-labels    # 重画本目录下的 scatterplot-labels.png / .svg
"""

from __future__ import annotations

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from gg4py import aes, annotate, from_dict, geom_point, geom_text, ggplot, labs

SLUG = "scatterplot-labels"
SIZE_IN = (7.6, 5.2)

#: `datasets::mtcars` 的前 30 行：`name,wt,mpg`（R 的行序与行名）。
MTCARS_ROWS = """\
Mazda RX4,2.62,21
Mazda RX4 Wag,2.875,21
Datsun 710,2.32,22.8
Hornet 4 Drive,3.215,21.4
Hornet Sportabout,3.44,18.7
Valiant,3.46,18.1
Duster 360,3.57,14.3
Merc 240D,3.19,24.4
Merc 230,3.15,22.8
Merc 280,3.44,19.2
Merc 280C,3.44,17.8
Merc 450SE,4.07,16.4
Merc 450SL,3.73,17.3
Merc 450SLC,3.78,15.2
Cadillac Fleetwood,5.25,10.4
Lincoln Continental,5.424,10.4
Chrysler Imperial,5.345,14.7
Fiat 128,2.2,32.4
Honda Civic,1.615,30.4
Toyota Corolla,1.835,33.9
Toyota Corona,2.465,21.5
Dodge Challenger,3.52,15.5
AMC Javelin,3.435,15.2
Camaro Z28,3.84,13.3
Pontiac Firebird,3.845,19.2
Fiat X1-9,1.935,27.3
Porsche 914-2,2.14,26
Lotus Europa,1.513,30.4
Ford Pantera L,3.17,15.8
Ferrari Dino,2.77,19.7
"""


def data():
    """`mtcars` 前 30 行的车名、重量与油耗（32 行里取 30 行，同参考图）。"""
    car: list[str] = []
    wt: list[float] = []
    mpg: list[float] = []
    for line in MTCARS_ROWS.splitlines():
        name, weight, mileage = line.rsplit(",", 2)
        car.append(name)
        wt.append(float(weight))
        mpg.append(float(mileage))
    return from_dict({"car": car, "wt": wt, "mpg": mpg})


def plot() -> ggplot:
    return (
        ggplot(data(), aes(x="wt", y="mpg"))
        + geom_point()
        + geom_text(
            aes(label="car"),
            nudge_x=0.25,
            nudge_y=0.25,
            check_overlap=True,
            size=3.0,
        )
        + annotate(
            "label",
            x=4.1,
            y=20,
            label="Look at this!",
            fill="#69b3a2",
            colour="black",
            size=4,
        )
        + labs(x="Weight (1000 lbs)", y="Miles per gallon")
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
