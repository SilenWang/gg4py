"""图片几何（F 族 / SIL-1214）：`geom_image()` / `annotation_raster()` 的绘制实现。

位图 IR 节点（`NodeKind.RASTER`）、`RasterGrob`、两个渲染器的图片路径都已存在，
本模块只补「把一张图片放到数据坐标里的矩形上」这一段：

1. :func:`probe_image` 认容器头（PNG IHDR / JPEG SOF），拿到 ``mime`` 与像素尺寸，
   **不解像素**——像素解码交给设备（`skia.Image.MakeFromEncoded` / 浏览器）；
2. :func:`geom_image` 把图片做成一个图层：图层数据只有一行
   ``xmin / xmax / ymin / ymax``，映射指向同名列，所以图片范围会参与标度训练
   （与 R 的 `annotation_raster()` 一致：背景图能撑开坐标轴）；
3. :class:`ImageRenderer` 在绘制期把这一行换成一个
   :func:`ggcore.grobs.raster_grob`：IR 只带 blob id + 目标矩形 + ``interpolate``。

口径与 SIL-1209 §4.4 一致：

- PNG 走 IHDR 的宽高；JPEG 走 SOF 段。渐进式 / 无损 JPEG、CMYK/YCCK、带旋转的
  EXIF 先不支持，报 :class:`UnsupportedImageError`；
- 单张图片原始字节 ≤ :data:`MAX_IMAGE_BYTES`（IR 单图预算），超过同样按
  :class:`UnsupportedImageError` 报错；
- ``interpolate=True`` 直接把原图字节交给设备；``False`` 走 svglite 的
  cell-aligned 最近邻（`ggskia` 的 SVG 路径已有实现）。

`ggio.image.read_image()` 是给用户读文件 / 字节的公开入口（返回同一个
:class:`Image`）。头部解析放在内核侧、ggio 只做路径 / 文件对象适配，是因为
ggcore 不能 import ggio（X1 门禁）；两边共用这一份实现，不各写一套。
"""

from __future__ import annotations

import os
import struct
from dataclasses import dataclass
from typing import Any

import numpy as np

from ggcore.aes import as_aes
from ggcore.data import Column, ColumnTable
from ggcore.geom.base import GeomError, GeomRenderer, npc_values
from ggcore.grobs import null_grob, raster_grob
from ggcore.layer import Geom, Layer

__all__ = [
    "MAX_IMAGE_BYTES",
    "Image",
    "ImageError",
    "ImageFormatError",
    "ImageRenderer",
    "UnsupportedImageError",
    "as_image",
    "geom_image",
    "probe_image",
]

#: PNG 的 8 字节签名（`\\x89PNG\\r\\n\\x1a\\n`）。
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
#: JPEG 的文件头：SOI 标记。
JPEG_SIGNATURE = b"\xff\xd8"
PNG_MIME = "image/png"
JPEG_MIME = "image/jpeg"
#: IR 单张图片的字节预算（SIL-1209 §4.4：「IR 单图 ≤ 512 KiB」）。
MAX_IMAGE_BYTES = 512 * 1024

#: JPEG 的 SOF 标记（0xC0..0xCF 里排除 DHT/JPG/DAC）。这些段带帧头（精度/宽/高/分量数）。
_SOF_MARKERS = frozenset(
    {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
)
#: 渐进式 / 无损 JPEG：先不支持（计划 §4.4 的「注意」）。
_UNSUPPORTED_SOF = frozenset({0xC2, 0xC3, 0xC6, 0xC7, 0xCA, 0xCB, 0xCE, 0xCF})
#: 没有载荷长度的独立标记。
_STANDALONE_MARKERS = frozenset({0xD8, 0xD9, 0x01}) | frozenset(range(0xD0, 0xD8))


class ImageError(ValueError):
    """图片读取 / 放置的口径错误。"""


class ImageFormatError(ImageError):
    """容器头不合法（截断、签名不认识、SOF 丢失）。"""


class UnsupportedImageError(ImageError):
    """认得格式，但这一版刻意不支持（渐进式 JPEG / CMYK / EXIF 旋转 / 超大图）。"""


@dataclass(frozen=True, slots=True)
class Image:
    """一张待放置的位图：原始字节 + mime + 像素尺寸（**不含**解码后的像素）。

    `ggio.image.read_image()` 返回的就是它；`geom_image()` / `annotation_raster()`
    直接收这个对象（也收裸 ``bytes`` 或路径，见 :func:`as_image`）。
    """

    data: bytes
    mime: str = PNG_MIME
    width_px: int = 1
    height_px: int = 1

    def __post_init__(self) -> None:
        if not isinstance(self.data, (bytes, bytearray, memoryview)):
            raise ImageError(f"Image.data 必须是 bytes，收到 {type(self.data).__name__}")
        object.__setattr__(self, "data", bytes(self.data))
        if self.mime not in (PNG_MIME, JPEG_MIME):
            raise ImageError(f"Image.mime 只支持 {PNG_MIME} / {JPEG_MIME}，收到 {self.mime!r}")
        for label, value in (("width_px", self.width_px), ("height_px", self.height_px)):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ImageError(f"Image.{label} 必须是 ≥1 的整数，收到 {value!r}")


# ---------------------------------------------------------------------------
# 容器头
# ---------------------------------------------------------------------------


def _png_size(data: bytes) -> tuple[int, int, str]:
    if len(data) < 24 or data[12:16] != b"IHDR":
        raise ImageFormatError("PNG 缺少 IHDR 段，读不出像素尺寸")
    width, height = struct.unpack(">II", data[16:24])
    if width < 1 or height < 1:
        raise ImageFormatError(f"PNG 的像素尺寸不合法：{width}×{height}")
    return width, height, PNG_MIME


def _jpeg_orientation(segment: bytes) -> int | None:
    """APP1 Exif 里的 Orientation（tag 0x0112）；没有 / 解析不了返回 None。"""
    if not segment.startswith(b"Exif\x00\x00"):
        return None
    tiff = segment[6:]
    if len(tiff) < 8 or tiff[:2] not in (b"II", b"MM"):
        return None
    endian = "<" if tiff[:2] == b"II" else ">"
    try:
        offset = struct.unpack(endian + "I", tiff[4:8])[0]
        if offset + 2 > len(tiff):
            return None
        count = struct.unpack(endian + "H", tiff[offset : offset + 2])[0]
        for index in range(count):
            entry = offset + 2 + index * 12
            if entry + 12 > len(tiff):
                return None
            tag, kind, amount = struct.unpack(endian + "HHI", tiff[entry : entry + 8])
            if tag != 0x0112:
                continue
            if kind != 3 or amount != 1:
                return None
            return struct.unpack(endian + "H", tiff[entry + 8 : entry + 10])[0]
    except struct.error:  # pragma: no cover - 截断的 Exif 段按「没有旋转」处理
        return None
    return None


def _jpeg_size(data: bytes) -> tuple[int, int, str]:
    index = 2
    end = len(data)
    while index + 1 < end:
        if data[index] != 0xFF:
            raise ImageFormatError("JPEG 段标记不合法（缺少 0xFF 前缀）")
        marker = data[index + 1]
        index += 2
        while marker == 0xFF:  # 填充字节
            if index >= end:
                raise ImageFormatError("JPEG 在段标记处截断")
            marker = data[index]
            index += 1
        if marker in _STANDALONE_MARKERS:
            continue
        if index + 2 > end:
            raise ImageFormatError("JPEG 在段长度处截断")
        length = struct.unpack(">H", data[index : index + 2])[0]
        if length < 2 or index + length > end:
            raise ImageFormatError("JPEG 段长度越界")
        segment = data[index + 2 : index + length]
        if marker == 0xE1:
            orientation = _jpeg_orientation(segment)
            if orientation not in (None, 1):
                raise UnsupportedImageError(
                    f"JPEG 带 EXIF 旋转（Orientation = {orientation}），这一版先不支持；"
                    "请先把图片按显示方向转正再读入"
                )
        if marker in _SOF_MARKERS:
            if marker in _UNSUPPORTED_SOF:
                raise UnsupportedImageError(
                    "渐进式 / 无损 JPEG 这一版先不支持；请导出为基线 JPEG 或 PNG"
                )
            if len(segment) < 6:
                raise ImageFormatError("JPEG 的 SOF 段截断")
            height, width = struct.unpack(">HH", segment[1:5])
            components = segment[5]
            if components == 4:
                raise UnsupportedImageError(
                    "CMYK / YCCK 的 JPEG 这一版先不支持；请先转成 RGB 或 PNG"
                )
            if width < 1 or height < 1:
                raise ImageFormatError(f"JPEG 的像素尺寸不合法：{width}×{height}")
            return width, height, JPEG_MIME
        if marker == 0xDA:  # SOS：还没见到 SOF，说明是坏文件
            break
        index += length
    raise ImageFormatError("JPEG 缺少 SOF 段，读不出像素尺寸")


def probe_image(data: bytes) -> Image:
    """认容器头，返回 :class:`Image`（不解像素）。"""
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise ImageError(f"probe_image() 只收 bytes，收到 {type(data).__name__}")
    payload = bytes(data)
    if payload.startswith(PNG_SIGNATURE):
        width, height, mime = _png_size(payload)
    elif payload.startswith(JPEG_SIGNATURE):
        width, height, mime = _jpeg_size(payload)
    else:
        raise ImageFormatError(
            "图片格式不认识：只支持 PNG（IHDR）与基线 JPEG（SOF）；可以把图片先转成 PNG 再读入"
        )
    return Image(payload, mime, width, height)


# ---------------------------------------------------------------------------
# 输入归一
# ---------------------------------------------------------------------------


def _read_source(source: Any) -> bytes:
    if isinstance(source, (bytes, bytearray, memoryview)):
        return bytes(source)
    if isinstance(source, (str, os.PathLike)):
        try:
            with open(os.fspath(source), "rb") as handle:
                return handle.read()
        except OSError as exc:
            raise ImageError(f"读不到图片文件 {os.fspath(source)!r}：{exc}") from exc
    raise TypeError(
        "图片只接受 Image / bytes / 路径；"
        f"收到 {type(source).__module__}.{type(source).__qualname__}"
    )


def as_image(value: Any) -> Image:
    """把 ``Image`` / ``bytes`` / 路径 / 同形对象统一成 :class:`Image`。

    同形对象指带 ``data`` / ``mime`` / ``width_px`` / ``height_px`` 四个字段的
    对象——`ggio.image.read_image()` 的返回值就是（也不限于）这种形状。
    """
    if isinstance(value, Image):
        image = value
    elif isinstance(value, (bytes, bytearray, memoryview, str, os.PathLike)):
        image = probe_image(_read_source(value))
    elif isinstance(value, ImageError):
        raise value
    elif all(hasattr(value, name) for name in ("data", "mime", "width_px", "height_px")):
        image = Image(
            bytes(value.data),
            str(value.mime),
            int(value.width_px),
            int(value.height_px),
        )
    else:
        raise TypeError(
            "geom_image / annotation_raster 的图片参数只接受 Image / bytes / 路径；"
            f"收到 {type(value).__module__}.{type(value).__qualname__}"
        )
    if len(image.data) > MAX_IMAGE_BYTES:
        raise UnsupportedImageError(
            f"单张图片 {len(image.data)} 字节，超过 IR 单图预算 {MAX_IMAGE_BYTES} 字节；"
            "请先缩小图片"
        )
    return image


# ---------------------------------------------------------------------------
# 构造图层
# ---------------------------------------------------------------------------


def _scalar(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise GeomError(f"geom_image() 的 {label} 必须是数值标量，收到 {value!r}")
    number = float(value)
    if not np.isfinite(number):
        raise GeomError(f"geom_image() 的 {label} 必须是有限数，收到 {value!r}")
    return number


def _image_geom() -> Geom:
    # 延迟 import：`ggcore.registry` 在 import 期就会调 `_register_defaults()`，
    # 这里再模块级反向依赖它会在「先 import geom」的顺序下拿到半初始化的模块。
    from ggcore.registry import GEOM_SPECS

    spec = GEOM_SPECS["image"]
    return Geom(
        name="image",
        required_aes=spec.required_aes,
        default_aes=spec.default_aes,
        non_missing_aes=spec.non_missing_aes,
        optional_aes=spec.optional_aes,
    )


def geom_image(
    image: Any,
    xmin: Any = None,
    xmax: Any = None,
    ymin: Any = None,
    ymax: Any = None,
    *,
    interpolate: bool = True,
    **params: Any,
) -> Layer:
    """把一张图片放到 ``(xmin, xmax) × (ymin, ymax)`` 的矩形上。

    位置是**数据坐标**，与 R 的 `annotation_raster()` 同口径：图片范围参与标度
    训练，所以背景图会把坐标轴撑到自己的边界。图片可以是
    :class:`Image`（`ggio.image.read_image()` 的返回值）、裸 ``bytes`` 或路径。

    图层自身不继承 plot 的映射（``inherit_aes = False``）、不进图例，与上游
    `annotation_raster()` 的语义一致；放在 ``+`` 链的最前面就是「背景图」。

    四个边界可以都不给——那是 `annotate("image", ...)` 的用法：位置列由
    `annotate()` 写进图层数据与映射，这里只登记图片与 ``interpolate``。
    """
    resolved = as_image(image)
    if not isinstance(interpolate, bool):
        raise GeomError(f"geom_image() 的 interpolate 必须是布尔值，收到 {interpolate!r}")
    bounds = {"xmin": xmin, "xmax": xmax, "ymin": ymin, "ymax": ymax}
    given = [name for name, value in bounds.items() if value is not None]
    if given and len(given) != 4:
        missing = [name for name, value in bounds.items() if value is None]
        raise GeomError(
            f"geom_image() 的四个边界要一起给，缺 {', '.join(missing)}；"
            "只画背景时用 annotation_raster() 或把边界写全"
        )
    if len(given) == 4:
        values = {name: _scalar(value, name) for name, value in bounds.items()}
        table = ColumnTable(
            [
                (name, Column("float", np.array([value], dtype=np.float64)))
                for name, value in values.items()
            ]
        )
        mapping = as_aes({name: name for name in values})
        inherit_aes = False
    else:
        table = None
        mapping = as_aes({})
        inherit_aes = False
    return Layer(
        geom=_image_geom(),
        mapping=mapping,
        data=table,
        params={"image": resolved, "interpolate": interpolate, **params},
        inherit_aes=inherit_aes,
        show_legend=False,
        unlabelled=True,
    )


class ImageRenderer(GeomRenderer):
    """`geom_image` / `annotation_raster`：一行数据 → 一个位图节点。"""

    name = "image"

    def draw(self, geom: Any, build: Any, panel: Any, coord: Any, theme: Any, metrics: Any) -> Any:
        data = build.data
        if data.nrows == 0:
            return null_grob(name="geom_image")
        if data.nrows != 1:
            raise GeomError(
                f"geom_image 一次只放一张图，图层数据有 {data.nrows} 行；"
                "多张图请拆成多个 geom_image() 图层"
            )
        image = as_image(build.params.get("image"))
        xmin = npc_values(panel, data, "xmin", "x")
        xmax = npc_values(panel, data, "xmax", "x")
        ymin = npc_values(panel, data, "ymin", "y")
        ymax = npc_values(panel, data, "ymax", "y")
        return raster_grob(
            image.data,
            image.width_px,
            image.height_px,
            mime=image.mime,
            x=(float(xmin[0]) + float(xmax[0])) / 2.0,
            y=(float(ymin[0]) + float(ymax[0])) / 2.0,
            width=float(xmax[0]) - float(xmin[0]),
            height=float(ymax[0]) - float(ymin[0]),
            just="centre",
            interpolate=bool(build.params.get("interpolate", True)),
            default_units="native",
            name="geom_image",
        )
