"""SIL-1234 · T3 双渲染器证据：4 例的同一份 IR，resvg 与 Chromium 各出一张 PNG。

    pixi run examples:sil1234:dual              # → examples/sil1209/out/dual/
    pixi run examples:sil1234:dual -- --out DIR

两条腿（与 `pixi run viewer:parity` 同一套口径）：

1. **resvg**：IR → `SkiaSvgDevice` 的 SVG（图案已被 SIL-833 重写成 `<pattern>`）→
   resvg 以 72 dpi 栅格化；
2. **Chromium**：IR → 浏览器查看器（`web/viewer` 的 DOM SVG）→ 元素截图，1 px = 1 pt。

两张图都是 4×4 in 页面在 72 dpi 下的 288×288 px。脚本打印每例的图级像素差、墨迹
对称差、墨迹包围盒偏移与重心偏移，并把并排图写到 `out/dual/<行号>-side-by-side.png`。

这是 **T3 兜底** 的证据腿（仓库还没有 `refs-ext-geom` 的 r-ggpattern / r-ggradar
环境，见 `docs/notes/sil1209-examples.md`）；数值不写进 `docs/cases` 基线。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
for _path in (str(REPO / "src"), str(REPO / "tools" / "viewer"), str(HERE)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import geom_1234
import numpy as np
from PIL import Image, ImageDraw
from treemap_dual_render import (
    _bbox,
    _centroid,
    _chromium_leg,
    _font,
    _ink,
    _load,
    _resvg_leg,
    _symmetric_ink,
)

from ggcore.ir import encode

ROWS = (23, 111, 118, 133)


def _grey_diff(left: np.ndarray, right: np.ndarray) -> float:
    luma_left = left.astype(np.float64).mean(axis=2)
    luma_right = right.astype(np.float64).mean(axis=2)
    return float(np.abs(luma_left - luma_right).mean() / 255.0 * 100.0)


def _best_shift(left: np.ndarray, right: np.ndarray) -> tuple[float, int, int]:
    """在 ±2 px 里找最佳平移后的墨迹差：相位差是整数像素步进（notes §6.1）。"""
    best = (float("inf"), 0, 0)
    for dy in range(-2, 3):
        for dx in range(-2, 3):
            shifted = np.roll(np.roll(right, dy, axis=0), dx, axis=1)
            value = _symmetric_ink(left, shifted) * 100.0
            if value < best[0]:
                best = (value, dx, dy)
    return best


def _bbox_shift(left: np.ndarray, right: np.ndarray) -> float:
    first, second = _bbox(left), _bbox(right)
    if first is None or second is None:
        return 0.0
    return float(max(abs(a - b) for a, b in zip(first, second, strict=True)))


def _compose(left: Path, right: Path, out: Path, *, title: str) -> None:
    first = Image.open(left).convert("RGB")
    second = Image.open(right).convert("RGB")
    if first.size != second.size:
        second = second.resize(first.size, Image.Resampling.LANCZOS)
    gap, margin, caption = 18, 18, 30
    sheet = Image.new(
        "RGB",
        (first.width + second.width + gap + 2 * margin, first.height + caption + 2 * margin),
        "#ffffff",
    )
    sheet.paste(first, (margin, margin + caption))
    sheet.paste(second, (margin + first.width + gap, margin + caption))
    draw = ImageDraw.Draw(sheet)
    draw.text((margin, margin // 2), title, fill="#1d1d1b", font=_font(caption - 12))
    sheet.save(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERE / "out" / "dual", metavar="DIR")
    options = parser.parse_args(argv)
    options.out.mkdir(parents=True, exist_ok=True)
    print(
        f"{'row':>4} {'图级差':>8} {'墨迹差':>8} {'最佳平移':>10} "
        f"{'(dx,dy)':>8} {'bbox':>8} {'重心':>8}"
    )
    for row in ROWS:
        scene = geom_1234._scene(row)
        payload = encode(scene)
        directory = options.out / str(row)
        directory.mkdir(parents=True, exist_ok=True)
        resvg = _resvg_leg(scene, payload, directory)
        chromium, _ = _chromium_leg(scene, payload, directory)
        left, right = _load(resvg), _load(chromium)
        grey = _grey_diff(left, right)
        ink = _symmetric_ink(_ink(left), _ink(right)) * 100.0
        shifted_ink, dx, dy = _best_shift(_ink(left), _ink(right))
        bbox = _bbox_shift(_ink(left), _ink(right))
        centroid_left = _centroid(_ink(left))
        centroid_right = _centroid(_ink(right))
        centre = 0.0
        if centroid_left is not None and centroid_right is not None:
            centre = float(
                np.hypot(centroid_left[0] - centroid_right[0], centroid_left[1] - centroid_right[1])
            )
        _compose(
            resvg,
            chromium,
            options.out / f"{row}-side-by-side.png",
            title=f"SIL-1234 · 行 {row} · resvg（左） vs Chromium（右）",
        )
        print(
            f"{row:>4} {grey:>7.4f}% {ink:>7.4f}% {shifted_ink:>9.4f}% "
            f"({dx:>+d},{dy:>+d}) {bbox:>6.0f}pt {centre:>6.3f}pt"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
