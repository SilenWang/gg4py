"""图片背景（SIL-1209 §4.4 / 行 6）：`annotation_raster()` + 数据图层。

`ggio.image.read_image()` 只认 PNG 容器头拿尺寸（16×12），像素解码交给设备；
`annotation_raster()` 把这张图铺到数据坐标的 0..4 × 0..3 上，图片范围参与标度
训练，所以面板边界就是图片边界。R 参考由 `tools/refs/image_case_ref.R` 用同一份
16×12 颜色矩阵 + `annotation_raster(interpolate = FALSE)` 生成：两边像素相同、
PNG 编码器不同，所以这个 case 比 PNG（2% / 均值 1%），不比 SVG 字节。
"""

from pathlib import Path

from ggcore.plot import (
    aes,
    annotation_raster,
    geom_line,
    geom_point,
    ggplot,
    scale_x_continuous,
    scale_y_continuous,
    theme_void,
)
from ggio.frame import to_column_table
from ggio.image import read_image

BG = Path(__file__).resolve().with_name("bg.png")

DATA = {
    "x": [0.4, 1.1, 1.8, 2.4, 3.1, 3.7],
    "y": [0.55, 0.95, 0.8, 1.6, 2.05, 2.5],
}

SIZE = [4, 3]


def build():
    p = (
        ggplot(to_column_table(DATA), aes(x="x", y="y"))
        + annotation_raster(read_image(BG), xmin=0, xmax=4, ymin=0, ymax=3)
        + geom_line(colour="#203040", linewidth=1.2)
        + geom_point(colour="#FFFFFF", fill="#203040", shape=21, size=3.2, stroke=0.8)
        + scale_x_continuous(limits=(0, 4), expand=(0, 0))
        + scale_y_continuous(limits=(0, 3), expand=(0, 0))
        + theme_void()
    )
    return {"plot": p, "size": SIZE}
