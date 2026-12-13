"""示例（SIL-1209 §4.4 / 行 6）：图片背景 + 数据图层。

    PYTHONPATH=src python image_bg.py   # 在 pixi 环境里执行

`ggio.image.read_image()` 读 16×12 的 `bg.png`（只认容器头，不解像素），
`geom_image()` 把它铺到数据坐标的矩形上，再叠一条趋势线。图片范围参与标度
训练，所以它自己就把坐标轴撑到 0..4 × 0..3。

产物：`out/image_bg.png` / `out/image_bg.svg`（与 `examples:sil1209` 的逐例产物同目录，
`out/` 不入库）。
"""

from __future__ import annotations

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from gg4py import (
    aes,
    from_dict,
    geom_line,
    geom_point,
    ggplot,
    labs,
    scale_x_continuous,
    scale_y_continuous,
    theme_void,
)
from ggcore.plot import annotation_raster
from ggio.image import read_image

SLUG = "image_bg"
SIZE_IN = (4.0, 3.0)
ASSET = Path(__file__).resolve().parent / "bg.png"

#: 叠在背景图上的点：数据坐标与图片的 0..4 × 0..3 同一套。
DATA = {
    "x": [0.4, 1.1, 1.8, 2.4, 3.1, 3.7],
    "y": [0.55, 0.95, 0.8, 1.6, 2.05, 2.5],
}


def plot() -> ggplot:
    return (
        ggplot(from_dict(DATA), aes(x="x", y="y"))
        + annotation_raster(read_image(ASSET), xmin=0, xmax=4, ymin=0, ymax=3)
        + geom_line(colour="#203040", linewidth=1.2)
        + geom_point(colour="#FFFFFF", fill="#203040", shape=21, size=3.2, stroke=0.8)
        + scale_x_continuous(limits=(0, 4), expand=(0, 0))
        + scale_y_continuous(limits=(0, 3), expand=(0, 0))
        + theme_void()
        + labs(title="Plot with an image as background")
    )


def main() -> None:
    from gg4py import ggsave  # 顶层入口惰性加载 skia 后端（X1 约束不变）

    here = Path(__file__).resolve().parent / "out"
    here.mkdir(parents=True, exist_ok=True)
    width, height = SIZE_IN
    p = plot()
    result = ggsave(p, here / f"{SLUG}.png", width=width, height=height, dpi=150)
    ggsave(p, here / f"{SLUG}.svg", width=width, height=height)
    print(f"{result.path.name}: {result.size_px[0]}×{result.size_px[1]} px, {result.bytes} bytes")


if __name__ == "__main__":
    main()
