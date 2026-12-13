"""生成 SIL-1214 的图片资产 `bg.png`（16×12，≤ 20 KiB）。

    PYTHONPATH=src python make_bg.py   # 在 pixi 环境里执行

像素规则与 `tools/refs/image_case_ref.R` 的 `bg_pixels()` 同值：16×12，每 4×4
一个纯色块，从上到下三行、从左到右四列共 12 个颜色。产物写两处：
`examples/sil1209/bg.png`（示例用）与 `docs/cases/sil1209-image-bg/bg.png`
（case 用）。两边的 PNG 字节完全相同，所以 `blob id == sha256(输入字节)`
这条硬断言对两份文件都成立。
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from ggcore.png import encode_rgba

WIDTH_PX = 16
HEIGHT_PX = 12

#: 12 个纯色块，按「从上到下三行、从左到右四列」排列。
PALETTE = (
    "#BFE3F2",
    "#A6D8EE",
    "#8FCBE8",
    "#79BEDF",
    "#9CCC8F",
    "#7FB77E",
    "#68A36B",
    "#52955C",
    "#E0B080",
    "#D9A066",
    "#C68642",
    "#A9713B",
)

TARGETS = (
    Path(__file__).resolve().parent / "bg.png",
    Path(__file__).resolve().parents[2] / "docs" / "cases" / "sil1209-image-bg" / "bg.png",
)


def pixels() -> np.ndarray:
    """`(12, 16, 4)` 的 RGBA 像素（首行在上）。"""
    rgba = np.zeros((HEIGHT_PX, WIDTH_PX, 4), dtype=np.uint8)
    for row in range(HEIGHT_PX):
        for col in range(WIDTH_PX):
            colour = PALETTE[(row // 4) * 4 + (col // 4)]
            rgba[row, col] = (*bytes.fromhex(colour[1:]), 255)
    return rgba


def main() -> None:
    payload = encode_rgba(WIDTH_PX, HEIGHT_PX, pixels())
    for target in TARGETS:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload)
        print(f"{target.name}: {len(payload)} bytes ({WIDTH_PX}×{HEIGHT_PX})")


if __name__ == "__main__":
    main()
