"""SIL-1231 · T3 视觉签收：行 25 河流图的同一份 IR，resvg 与 Chromium 各出一张图。

    pixi run examples:sil1231:dual            # → .pixi/sil1231/dual/
    pixi run examples:sil1231:dual -- --out DIR

两条腿与 `pixi run viewer:parity` 同口径（复用
`examples/sil1209/treemap_dual_render.py` 的取图函数，避免第二套截图实现）：

1. **resvg**：IR → ``SkiaSvgDevice`` 的 SVG（文字已轮廓化）→ resvg 以 72 dpi 栅格化；
2. **Chromium**：IR → 浏览器查看器（``web/viewer`` 的 DOM SVG）→ Chromium 把
   ``#stage svg.gg-svg`` 按 1 px = 1 pt 截图。

两张 PNG 都是 6 × 4 in 页面在 72 dpi 下的 432 × 288 px，可以直接逐像素比。脚本打印
墨迹包围盒 / 重心差与二值墨迹对称差，并把两张图并排拼成 ``side-by-side.png``。
几何断言（对称 / 相接 / 采样偏差）不在这里复算，见 ``examples:sil1231:check``。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
for _path in (str(REPO / "src"), str(REPO / "tools" / "viewer"), str(HERE)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import geom_stream
import treemap_dual_render as dual

from ggcore import ir
from ggcore.plotspec import build_scene
from ggdiff.raster import resvg_version

SIZE_IN = geom_stream.SIZE
DPI = 72
#: 标题带：两端的标题 / 副标题基线差是既有已知差异（`docs/notes/viewer.md` §11），
#: 几何比对时剔掉这一段；河流图本体在 y ≥ 48 px。
TITLE_BAND = 48


def _compose(resvg: Path, chromium: Path, out: Path, *, chromium_version: str) -> None:
    from PIL import Image, ImageDraw

    left = Image.open(resvg).convert("RGB")
    right = Image.open(chromium).convert("RGB")
    if left.size != right.size:
        right = right.resize(left.size, Image.Resampling.LANCZOS)
    gap, margin, caption = 18, 18, 30
    width = left.width + right.width + gap + 2 * margin
    height = left.height + caption + 2 * margin
    sheet = Image.new("RGB", (width, height), "#ffffff")
    sheet.paste(left, (margin, margin + caption))
    sheet.paste(right, (margin + left.width + gap, margin + caption))
    draw = ImageDraw.Draw(sheet)
    draw.text(
        (margin, margin // 2),
        "SIL-1231 · 行 25 河流图 · 同一份 IR 的两端出图",
        fill="#1d1d1b",
        font=dual._font(caption - 12),
    )
    small = dual._font(11)
    draw.text(
        (margin, margin + caption - 16),
        f"resvg {resvg_version()} · skia SVG 设备",
        fill="#555555",
        font=small,
    )
    draw.text(
        (margin + left.width + gap, margin + caption - 16),
        f"{chromium_version} · 查看器 DOM SVG",
        fill="#555555",
        font=small,
    )
    sheet.save(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--out", type=Path, default=REPO / ".pixi" / "sil1231" / "dual", metavar="DIR"
    )
    options = parser.parse_args(argv)
    options.out.mkdir(parents=True, exist_ok=True)

    scene = build_scene({"plot": geom_stream.plot_25(), "size": list(SIZE_IN)})
    scene_bytes = ir.encode(scene)
    print(
        f"IR {len(scene_bytes)} B，页面 {scene.size[0]:g} × {scene.size[1]:g} pt，"
        f"resvg {resvg_version()}"
    )
    resvg_png = dual._resvg_leg(scene, scene_bytes, options.out)
    chromium_png, chromium_version = dual._chromium_leg(scene, scene_bytes, options.out)

    left, right = dual._load(resvg_png), dual._load(chromium_png)
    if left.shape != right.shape:
        raise SystemExit(f"两端 PNG 尺寸不一致：{left.shape} vs {right.shape}")
    left_ink, right_ink = dual._ink(left), dual._ink(right)
    left_bbox, right_bbox = dual._bbox(left_ink), dual._bbox(right_ink)
    left_centre, right_centre = dual._centroid(left_ink), dual._centroid(right_ink)
    if left_bbox is None or right_bbox is None or left_centre is None or right_centre is None:
        raise SystemExit("有一端整页没有墨迹")
    bbox_delta = [abs(a - b) for a, b in zip(left_bbox, right_bbox, strict=True)]
    centre_delta = [abs(a - b) for a, b in zip(left_centre, right_centre, strict=True)]
    diff = float(np.abs(left.astype(np.float64) - right.astype(np.float64)).mean() / 255.0)
    ink = dual._symmetric_ink(left_ink, right_ink)
    body_ink = dual._symmetric_ink(left_ink[TITLE_BAND:], right_ink[TITLE_BAND:])
    body_diff = float(
        np.abs(left[TITLE_BAND:].astype(np.float64) - right[TITLE_BAND:].astype(np.float64)).mean()
        / 255.0
    )
    numbers = {
        "ir_bytes": len(scene_bytes),
        "resvg": resvg_version(),
        "chromium": chromium_version,
        "size_px": [int(left.shape[1]), int(left.shape[0])],
        "ink_bbox_resvg": left_bbox,
        "ink_bbox_chromium": right_bbox,
        "ink_bbox_max_delta_pt": max(bbox_delta),
        "ink_centroid_max_delta_pt": max(centre_delta),
        "ink_symmetric_difference": ink,
        "mean_abs_diff": diff,
        "ink_symmetric_difference_body": body_ink,
        "mean_abs_diff_body": body_diff,
    }
    side = options.out / "side-by-side.png"
    _compose(resvg_png, chromium_png, side, chromium_version=chromium_version)
    numbers["side_by_side_png"] = str(side)
    (options.out / "dual.json").write_text(
        json.dumps(numbers, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        f"全图：墨迹包围盒差 {max(bbox_delta):.0f} pt，重心差 {max(centre_delta):.2f} pt，"
        f"二值墨迹对称差 {ink:.3%}，全通道均值差 {diff:.3%}"
    )
    print(
        f"标题带以外（y ≥ {TITLE_BAND} px）：二值墨迹对称差 {body_ink:.3%}，"
        f"全通道均值差 {body_diff:.3%}"
    )
    print(f"并排图：{side.relative_to(REPO) if side.is_relative_to(REPO) else side}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
