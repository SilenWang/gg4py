"""`ggio` 的图片读取（F 族 / SIL-1214）：路径 / 字节 → `Image`。

    from ggio.image import read_image
    from ggcore.plot import geom_image

    bg = read_image("bg.png")            # 只认容器头，不解像素
    p + geom_image(bg, xmin=0, xmax=4, ymin=0, ymax=3)

`read_image()` 是 `ggio` 这个「输入适配层」的图片入口：它把路径 / 文件对象 /
字节统一成 :class:`ggio.image.Image`（``data`` / ``mime`` / ``width_px`` /
``height_px``），像素解码留给设备（`skia.Image.MakeFromEncoded` 或浏览器）。

格式口径（与 SIL-1209 §4.4 一致）：PNG 读 IHDR、JPEG 读 SOF；JPEG 的渐进式 /
无损、CMYK/YCCK、带旋转的 EXIF 先不支持，报 :class:`UnsupportedImageError`。
头部解析与错误类型由内核的 :mod:`ggcore.geom.image` 提供（ggcore 不能 import
ggio，所以解析只有一份实现），本模块只补「路径 / 文件对象」这一层适配。
"""

from __future__ import annotations

from typing import Any

from ggcore.geom.image import (
    MAX_IMAGE_BYTES,
    Image,
    ImageError,
    ImageFormatError,
    UnsupportedImageError,
    as_image,
    probe_image,
)

__all__ = [
    "MAX_IMAGE_BYTES",
    "Image",
    "ImageError",
    "ImageFormatError",
    "UnsupportedImageError",
    "probe_image",
    "read_image",
]


def read_image(source: Any) -> Image:
    """读一张图：路径 / 文件对象 / ``bytes`` → :class:`Image`（只在头部取尺寸）。"""
    if hasattr(source, "read"):
        payload = source.read()
        if isinstance(payload, str):
            raise ImageError("文件对象要按二进制打开（'rb'）；收到文本内容")
        return as_image(payload)
    return as_image(source)
