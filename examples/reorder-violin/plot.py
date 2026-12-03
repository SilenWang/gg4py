"""示例：按数值重排离散轴的小提琴图（`reorder()` 的等价写法）。

对应参考图 <https://r-graph-gallery.com/267-reorder-a-variable-in-ggplot2.html> 最后一节：
`mpg$class = with(mpg, reorder(class, hwy, median))` 之后画 `geom_violin()`。
这里把类别按 `hwy` 中位数升序写成 factor 的 levels（`Column("categorical", ...)`），
效果同 `reorder()`。数据是 R 内置的 `ggplot2::mpg`，逐值内联（只保留类别与高速油耗两列）。

    pixi run examples:reorder-violin    # 重画本目录下的 reorder-violin.png / .svg
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from gg4py import aes, geom_violin, ggplot, labs, theme_bw
from ggcore.data import Column, ColumnTable
from ggcore.theme import theme

SLUG = "reorder-violin"
SIZE_IN = (7.6, 5.0)

#: `reorder(class, hwy, median)` 之后的水平顺序（升序；同中位数保持原水平顺序）。
CLASS_ORDER = ["pickup", "suv", "minivan", "2seater", "subcompact", "compact", "midsize"]

#: `ggplot2::mpg` 的 `class` → `hwy` 全部观测（234 行，数值原样）。
HWY_BY_CLASS = {
    "pickup": [
        19,
        18,
        17,
        17,
        19,
        19,
        12,
        17,
        15,
        16,
        12,
        17,
        17,
        16,
        12,
        15,
        16,
        17,
        15,
        17,
        17,
        16,
        16,
        17,
        15,
        17,
        20,
        20,
        22,
        17,
        19,
        18,
        20,
    ],
    "suv": [
        20,
        15,
        20,
        17,
        17,
        19,
        14,
        15,
        17,
        17,
        17,
        12,
        17,
        16,
        18,
        15,
        17,
        17,
        18,
        17,
        19,
        17,
        19,
        19,
        17,
        22,
        19,
        20,
        17,
        12,
        19,
        18,
        14,
        15,
        18,
        18,
        15,
        17,
        16,
        18,
        17,
        19,
        19,
        17,
        17,
        17,
        20,
        18,
        25,
        24,
        27,
        25,
        26,
        23,
        20,
        20,
        19,
        17,
        20,
        17,
        15,
        18,
    ],
    "minivan": [24, 24, 22, 22, 24, 24, 17, 22, 21, 23, 23],
    "2seater": [26, 23, 26, 25, 24],
    "subcompact": [
        26,
        25,
        26,
        24,
        21,
        22,
        23,
        22,
        20,
        33,
        32,
        32,
        29,
        32,
        34,
        36,
        36,
        29,
        26,
        29,
        28,
        27,
        24,
        24,
        24,
        26,
        26,
        26,
        26,
        44,
        41,
        29,
        26,
        28,
        29,
    ],
    "compact": [
        29,
        29,
        31,
        30,
        26,
        26,
        27,
        26,
        25,
        28,
        27,
        25,
        25,
        25,
        25,
        29,
        27,
        25,
        27,
        25,
        27,
        27,
        29,
        31,
        31,
        26,
        26,
        27,
        30,
        33,
        35,
        37,
        35,
        29,
        26,
        29,
        29,
        24,
        44,
        29,
        26,
        29,
        29,
        29,
        29,
        23,
        24,
    ],
    "midsize": [
        24,
        25,
        23,
        27,
        30,
        26,
        29,
        26,
        26,
        27,
        30,
        31,
        26,
        26,
        28,
        31,
        32,
        27,
        26,
        26,
        25,
        25,
        26,
        26,
        27,
        28,
        25,
        29,
        27,
        31,
        31,
        26,
        26,
        28,
        29,
        29,
        28,
        29,
        26,
        26,
        26,
    ],
}


def data():
    """`mpg` 的 234 条 `(class, hwy)` 观测。"""
    codes: list[int] = []
    hwy: list[float] = []
    for code, name in enumerate(CLASS_ORDER):
        for value in HWY_BY_CLASS[name]:
            codes.append(code)
            hwy.append(float(value))
    return ColumnTable(
        [
            (
                "class",
                Column("categorical", np.asarray(codes, dtype=np.int32), levels=tuple(CLASS_ORDER)),
            ),
            ("hwy", Column("float", np.asarray(hwy, dtype=np.float64))),
        ]
    )


def plot() -> ggplot:
    return (
        ggplot(data(), aes(x="class", y="hwy", fill="class"))
        + geom_violin()
        + labs(x="class", y="hwy")
        + theme_bw()
        + theme(**{"legend.position": "none"})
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
