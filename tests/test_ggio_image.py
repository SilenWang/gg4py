"""SIL-1214：`ggio.image.read_image()` 的容器头口径。

只认 PNG IHDR / JPEG SOF，**不解像素**；换来的是一份 `Image`
（`data` / `mime` / `width_px` / `height_px`），像素解码留给设备。这里用真实
PNG（`ggcore.png.encode_rgba`）与 Pillow 产出的真 JPEG 覆盖三条路径：

1. 正常路径：PNG / 基线 JPEG 的尺寸与 mime；
2. 输入形态：路径 / bytes / 文件对象 → 同一份 `Image`；
3. 刻意不支持的：渐进式 JPEG、CMYK JPEG、带旋转 EXIF 的 JPEG、超大图，
   以及坏容器头（截断 / 不认识）。
"""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import pytest
from PIL import Image as PILImage

from ggcore.geom.image import MAX_IMAGE_BYTES
from ggcore.png import encode_rgba
from ggio.image import (
    Image,
    ImageError,
    ImageFormatError,
    UnsupportedImageError,
    probe_image,
    read_image,
)


def _rgba(width: int, height: int, seed: int = 2026) -> np.ndarray:
    rng = np.random.default_rng(seed)
    pixels = rng.integers(0, 256, size=(height, width, 4), dtype=np.uint8)
    pixels[..., 3] = 255
    return pixels


def _png(width: int = 8, height: int = 6) -> tuple[bytes, np.ndarray]:
    pixels = _rgba(width, height)
    return encode_rgba(width, height, pixels), pixels


def _jpeg(width: int = 24, height: int = 16, **kwargs: object) -> bytes:
    buffer = io.BytesIO()
    PILImage.fromarray(_rgba(width, height)[..., :3], mode="RGB").save(
        buffer, format="JPEG", **kwargs
    )
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# 1. 正常路径
# ---------------------------------------------------------------------------


def test_png_ihdr_gives_mime_and_pixel_size() -> None:
    payload, _ = _png(16, 12)
    image = read_image(payload)
    assert isinstance(image, Image)
    assert image.mime == "image/png"
    assert (image.width_px, image.height_px) == (16, 12)
    # 原字节原样保留：不重新编码，所以 blob id 就是输入字节的内容地址。
    assert image.data == payload


def test_baseline_jpeg_sof_gives_pixel_size() -> None:
    payload = _jpeg(24, 16)
    image = probe_image(payload)
    assert image.mime == "image/jpeg"
    assert (image.width_px, image.height_px) == (24, 16)
    assert image.data == payload


def test_read_image_accepts_path_bytes_and_file_object(tmp_path: Path) -> None:
    payload, _ = _png(10, 4)
    path = tmp_path / "bg.png"
    path.write_bytes(payload)
    from_path = read_image(path)
    from_str = read_image(str(path))
    from_bytes = read_image(payload)
    from_file = read_image(io.BytesIO(payload))
    for image in (from_path, from_str, from_bytes, from_file):
        assert image == from_bytes
    assert from_path.width_px == 10


# ---------------------------------------------------------------------------
# 2. 刻意不支持的格式
# ---------------------------------------------------------------------------


def test_progressive_jpeg_is_rejected() -> None:
    payload = _jpeg(progressive=True)
    with pytest.raises(UnsupportedImageError, match="渐进式"):
        probe_image(payload)


def test_cmyk_jpeg_is_rejected() -> None:
    buffer = io.BytesIO()
    PILImage.new("CMYK", (8, 8), (0, 128, 255, 0)).save(buffer, format="JPEG")
    with pytest.raises(UnsupportedImageError, match="CMYK"):
        probe_image(buffer.getvalue())


def test_display_rotated_jpeg_is_rejected() -> None:
    exif = PILImage.Exif()
    exif[274] = 6  # Orientation: rotate 90° CW
    payload = _jpeg(exif=exif.tobytes())
    with pytest.raises(UnsupportedImageError, match="EXIF 旋转"):
        probe_image(payload)


def test_jpeg_without_rotation_exif_is_accepted() -> None:
    exif = PILImage.Exif()
    exif[274] = 1  # Orientation: normal
    image = probe_image(_jpeg(exif=exif.tobytes()))
    assert (image.width_px, image.height_px) == (24, 16)


def test_oversized_image_hits_the_ir_budget() -> None:
    pixels = _rgba(512, 512, seed=7)
    payload = encode_rgba(512, 512, pixels)
    assert len(payload) > MAX_IMAGE_BYTES
    with pytest.raises(UnsupportedImageError, match="IR 单图预算"):
        read_image(payload)
    # 同一条预算也守直接构造的 Image。
    with pytest.raises(UnsupportedImageError, match="IR 单图预算"):
        read_image(Image(payload))


# ---------------------------------------------------------------------------
# 3. 坏容器头 / 参数
# ---------------------------------------------------------------------------


def test_truncated_png_header_is_rejected() -> None:
    payload, _ = _png()
    with pytest.raises(ImageFormatError, match="IHDR"):
        probe_image(payload[:16])


def test_unknown_signature_is_rejected() -> None:
    with pytest.raises(ImageFormatError, match="格式不认识"):
        probe_image(b"\x00\x01\x02\x03 not an image")


def test_truncated_jpeg_is_rejected() -> None:
    payload = _jpeg()
    with pytest.raises(ImageFormatError):
        probe_image(payload[:20])


def test_image_dataclass_validates_its_fields() -> None:
    payload, _ = _png()
    with pytest.raises(ImageError, match="mime"):
        Image(payload, "image/gif")
    with pytest.raises(ImageError, match="width_px"):
        Image(payload, width_px=0)
    with pytest.raises(ImageError, match="data"):
        Image("not bytes")  # type: ignore[arg-type]


def test_read_image_rejects_text_file_objects() -> None:
    with pytest.raises(ImageError, match="二进制"):
        read_image(io.StringIO("nope"))
