"""SIL-1233：把 `tools/refs/theme_cases_ref.R` 产出的 8 张 SVG 落成 `expected.png`。

参考图与实测图必须走同一个光栅器（`docs/notes/diff.md`）：R 侧 svglite 的
`<text>` 与 ggcore SVG 设备的字形轮廓在 resvg 里才会落到同一套字体/抗锯齿上。

    pixi run -e refs-ext-theme refs:theme:png

产物 `tests/fixtures/theme_png/<name>.png` 入库；SVG 也一起入库，方便换字体或
换 resvg 版本时重新光栅化而不用重跑 R。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from ggdiff.raster import rasterize_svg, resvg_version  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures" / "theme_png"
NAMES = (
    "tufte",
    "economist",
    "fivethirtyeight",
    "wsj",
    "solarized",
    "excel",
    "stata",
    "hc",
)


def main() -> int:
    for name in NAMES:
        svg = FIXTURES / f"{name}.svg"
        if not svg.is_file():
            raise SystemExit(f"缺少 {svg}：先跑 `pixi run -e refs-ext-theme refs:theme:png`")
        # 白色底：`element_blank()` 的背景在 SVG 里是透明，Pillow 读成 RGB 时
        # 透明会变黑；两侧都按「白纸」消解 alpha（与 ggcore 设备的默认画布一致）。
        png = rasterize_svg(svg, FIXTURES / f"{name}.png", background="white")
        print(f"{name}: {png.name} {png.stat().st_size} bytes")
    print(json.dumps({"resvg": resvg_version(), "themes": len(NAMES)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
