"""SIL-1214：`geom_image()` / `annotation_raster()` 的放置与三条硬断言。

验收口径（SIL-1209 §4.4）要求这张图的三件事可断言：

1. **blob id == sha256(输入字节)**：IR 的 blob id 是内容地址
   （`sha256(mime + "\\0" + data)`），所以同一份 PNG 在任何机器上都得到同一个 id；
2. **解码像素与输入逐像素相等**：设备解码 IR 里的 blob 得到的就是输入像素，
   证明整条路径没有重编码 / 丢色；
3. **贴图 bbox ≤ 0.5 pt**：数据坐标 → 页面 pt 的映射与 `coord` 口径一致。

另外覆盖图层的构造契约（位置进数据与映射、不继承 plot 映射、不进图例）与
``interpolate`` 的两种取值。
"""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import pytest
import skia
from PIL import Image as PILImage

from ggcore import ir, registry
from ggcore.geom.base import GeomError
from ggcore.geom.image import Image, UnsupportedImageError, as_image, geom_image, probe_image
from ggcore.geom.scene import scene_from_plot
from ggcore.plot import (
    aes,
    annotate,
    annotation_raster,
    ggplot,
    scale_x_continuous,
    scale_y_continuous,
    theme_void,
)
from ggcore.plot import (
    geom_image as plot_geom_image,
)
from ggcore.png import encode_rgba
from ggio.frame import to_column_table

SIZE = dict(width_in=4.0, height_in=3.0)
#: 4×3 in @ 72 dpi = 288×216 pt；`theme_void()` 下面板就是整页。
PAGE = (288.0, 216.0)

PIXELS = np.array(
    [
        [[76, 120, 168, 255], [245, 133, 24, 255]],
        [[84, 162, 75, 255], [228, 87, 86, 255]],
    ],
    dtype=np.uint8,
)
PNG = encode_rgba(2, 2, PIXELS)


def _plot(
    xmin: float = 0.0,
    xmax: float = 1.0,
    ymin: float = 0.0,
    ymax: float = 1.0,
    *,
    image: object = PNG,
    **kwargs,
):
    return (
        ggplot(to_column_table({"x": [0.5], "y": [0.5]}), aes(x="x", y="y"))
        + geom_image(image, xmin=xmin, xmax=xmax, ymin=ymin, ymax=ymax, **kwargs)
        + scale_x_continuous(limits=(0, 1), expand=(0, 0))
        + scale_y_continuous(limits=(0, 1), expand=(0, 0))
        + theme_void()
    )


def _raster_node(scene: ir.Scene) -> ir.Node:
    found = [node for node in ir.walk(scene.root) if node.kind is ir.NodeKind.RASTER]
    assert len(found) == 1
    return found[0]


def _skia_rgba(payload: bytes) -> np.ndarray:
    image = skia.Image.MakeFromEncoded(payload)
    assert image is not None
    return np.asarray(image.toarray(), dtype=np.uint8)[:, :, [2, 1, 0, 3]]


# ---------------------------------------------------------------------------
# 图层构造
# ---------------------------------------------------------------------------


def test_entry_points_share_one_constructor() -> None:
    assert plot_geom_image is registry.geom_image


def test_layer_carries_bounds_as_data_and_mapping() -> None:
    layer = geom_image(PNG, 0.0, 4.0, 0.0, 3.0, interpolate=False)
    assert layer.geom.name == "image"
    assert layer.geom.required_aes == ("xmin", "xmax", "ymin", "ymax")
    assert layer.data is not None
    assert layer.data.names == ("xmin", "xmax", "ymin", "ymax")
    assert layer.data.nrows == 1
    assert dict(layer.mapping) == {
        "xmin": "xmin",
        "xmax": "xmax",
        "ymin": "ymin",
        "ymax": "ymax",
    }
    # 图片不是映射数据：不继承 plot 的 aes，也不进图例。
    assert layer.inherit_aes is False
    assert layer.show_legend is False
    assert layer.params["interpolate"] is False
    assert isinstance(layer.params["image"], Image)


def test_partial_bounds_are_an_error() -> None:
    with pytest.raises(GeomError, match="四个边界要一起给"):
        geom_image(PNG, 0.0, 1.0)


def test_image_accepts_path_and_rejects_unknown_types(tmp_path: Path) -> None:
    path = tmp_path / "bg.png"
    path.write_bytes(PNG)
    assert as_image(path) == as_image(PNG)
    with pytest.raises(TypeError, match="只接受"):
        as_image(object())


def test_annotation_raster_is_the_r_core_default() -> None:
    layer = annotation_raster(PNG, 0, 1, 0, 1)
    # R 的 `annotation_raster(interpolate = FALSE)` 是缺省值。
    assert layer.params["interpolate"] is False
    assert layer.geom.name == "image"
    assert layer.inherit_aes is False


def test_annotate_image_uses_the_same_layer() -> None:
    p = (
        ggplot(to_column_table({"x": [0.5], "y": [0.5]}), aes(x="x", y="y"))
        + annotate("image", xmin=0, xmax=1, ymin=0, ymax=1, image=PNG, interpolate=False)
        + scale_x_continuous(limits=(0, 1), expand=(0, 0))
        + scale_y_continuous(limits=(0, 1), expand=(0, 0))
        + theme_void()
    )
    node = _raster_node(scene_from_plot(p, **SIZE))
    assert node.params["blob"] == ir.blob_id(PNG, "image/png")
    assert node.params["interpolate"] is False


def test_annotation_raster_accepts_pixel_matrix_free_image_objects(
    tmp_path: Path,
) -> None:
    # `ggio.image.read_image()` 的返回值（同形对象）也能直接用。
    from ggio.image import read_image

    path = tmp_path / "bg.png"
    path.write_bytes(PNG)
    image = read_image(path)
    assert isinstance(image, Image)
    layer = annotation_raster(image, 0, 1, 0, 1)
    assert layer.params["image"] == image


# ---------------------------------------------------------------------------
# 硬断言 1：blob id == 输入字节的内容地址
# ---------------------------------------------------------------------------


def test_blob_id_is_the_content_address_of_the_input_bytes() -> None:
    scene = scene_from_plot(_plot(), **SIZE)
    node = _raster_node(scene)
    blob_id = node.params["blob"]
    assert blob_id == ir.blob_id(PNG, "image/png")
    assert blob_id.startswith("sha256:")
    # 表里的字节与输入逐字节相等：整条路径没有重编码。
    assert scene.blobs[blob_id].data == PNG
    assert node.params["width"] == 2
    assert node.params["height"] == 2


# ---------------------------------------------------------------------------
# 硬断言 2：解码像素与输入逐像素相等
# ---------------------------------------------------------------------------


def test_decoded_blob_pixels_equal_the_input_pixels() -> None:
    scene = scene_from_plot(_plot(), **SIZE)
    blob = scene.blobs[_raster_node(scene).params["blob"]]
    decoded = _skia_rgba(blob.data)
    reference = np.asarray(PILImage.open(io.BytesIO(PNG)).convert("RGBA"), dtype=np.uint8)
    np.testing.assert_array_equal(reference, PIXELS)
    np.testing.assert_array_equal(decoded, reference)


# ---------------------------------------------------------------------------
# 硬断言 3：贴图 bbox ≤ 0.5 pt
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("bounds", "expected"),
    [
        ((0.0, 1.0, 0.0, 1.0), (0.0, 0.0, 288.0, 216.0)),
        # IR 的 y 向下：`ymin=0.1` 落在页面底部（216 × (1 − 0.1)）。
        ((0.2, 0.8, 0.1, 0.7), (57.6, 64.8, 230.4, 194.4)),
    ],
)
def test_raster_bbox_matches_the_data_mapping(
    bounds: tuple[float, float, float, float], expected: tuple[float, float, float, float]
) -> None:
    scene = scene_from_plot(_plot(*bounds), **SIZE)
    rect = np.asarray(_raster_node(scene).bufs["rect"][0], dtype=np.float64)
    # 页面 pt 的映射误差 ≤ 0.5 pt（实测为 0：映射走 `coord$transform()` 的同一条路）。
    np.testing.assert_allclose(rect, np.asarray(expected), atol=0.5)


# ---------------------------------------------------------------------------
# interpolate / 确定性
# ---------------------------------------------------------------------------


def test_interpolate_flag_reaches_the_ir() -> None:
    nearest = _raster_node(scene_from_plot(_plot(interpolate=False), **SIZE))
    smooth = _raster_node(scene_from_plot(_plot(interpolate=True), **SIZE))
    assert nearest.params["interpolate"] is False
    assert smooth.params["interpolate"] is True


def test_encoding_is_byte_stable_and_round_trips() -> None:
    scene = scene_from_plot(_plot(), **SIZE)
    first = ir.encode(scene)
    assert first == ir.encode(scene_from_plot(_plot(), **SIZE))
    decoded = ir.decode(first)
    blob_id = _raster_node(decoded).params["blob"]
    assert decoded.blobs[blob_id].data == PNG


def test_jpeg_is_passed_through_with_its_mime() -> None:
    buffer = io.BytesIO()
    PILImage.fromarray(PIXELS[..., :3], mode="RGB").save(buffer, format="JPEG")
    payload = buffer.getvalue()
    image = probe_image(payload)
    scene = scene_from_plot(_plot(image=image), **SIZE)
    node = _raster_node(scene)
    assert scene.blobs[node.params["blob"]].mime == "image/jpeg"
    assert node.params["blob"] == ir.blob_id(payload, "image/jpeg")


def test_oversized_image_is_rejected_before_encoding() -> None:
    payload = b"\x89PNG\r\n\x1a\n" + b"\x00" * (600 * 1024)
    with pytest.raises(UnsupportedImageError, match="IR 单图预算"):
        as_image(Image(payload))
