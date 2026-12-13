"""图片背景（SIL-1209 §4.4 / 行 6）：`annotation_raster()` + 数据图层。

`ggio.image.read_image()` 只认 PNG 容器头拿尺寸（16×12），像素解码交给设备；
`annotation_raster()` 把这张图铺到数据坐标的 0..4 × 0..3 上，图片范围参与标度
训练，所以面板边界就是图片边界。R 参考由 `tools/refs/image_case_ref.R` 用同一份
16×12 颜色矩阵 + `annotation_raster(interpolate = FALSE)` 生成：两边像素相同、
PNG 编码器不同，所以这个 case 比 PNG（2% / 均值 1%），不比 SVG 字节。

**PNG 以 base64 内联**：`gate:pyodide` 每个 case 只挂 `plot.py`（外加
`docs/cases/_fixtures.py`），不挂 case 目录的附属文件，浏览器侧没有
`bg.png` 这条路径。内联 137 B 的字节让 `build()` 完全不碰文件系统，同一条 case
在 CPython 与 Pyodide 上才会给出同一份 IR。`bg.png` 仍留在目录里，供
`tools/refs/image_case_ref.R` 的参考图产线与人工核对使用。
"""

import base64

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

#: `bg.png`（16×12、137 B）的逐字节副本：`base64.b64decode` 后与文件同字节。
BG_PNG_BASE64 = (
    "iVBORw0KGgoAAAANSUhEUgAAABAAAAAMCAYAAABr5z2BAAAAUElEQVR42mPY//jTf2S87MY7FNx/"
    "+gUKrtx3HwUzDAMD5pzp/4+M67fXoeCMxdkoOGhqDAoeDgY82NDwHxnfXJCGgo+1OaHglYXWKHgYGAA"
    "AN3coPxmXbnwAAAAASUVORK5CYII="
)

DATA = {
    "x": [0.4, 1.1, 1.8, 2.4, 3.1, 3.7],
    "y": [0.55, 0.95, 0.8, 1.6, 2.05, 2.5],
}

SIZE = [4, 3]


def build():
    image = read_image(base64.b64decode(BG_PNG_BASE64))
    p = (
        ggplot(to_column_table(DATA), aes(x="x", y="y"))
        + annotation_raster(image, xmin=0, xmax=4, ymin=0, ymax=3)
        + geom_line(colour="#203040", linewidth=1.2)
        + geom_point(colour="#FFFFFF", fill="#203040", shape=21, size=3.2, stroke=0.8)
        + scale_x_continuous(limits=(0, 4), expand=(0, 0))
        + scale_y_continuous(limits=(0, 3), expand=(0, 0))
        + theme_void()
    )
    return {"plot": p, "size": SIZE}
