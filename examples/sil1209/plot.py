"""`examples/sil1209/` 的画廊入口（SIL-1209 第一批示例）。

`docs:links` 要求每个 `examples/<name>/` 都有 `plot.py` + `<name>.png` +
`<name>.svg`，所以这里把本目录的示例合成一张代表作：图片背景
（`image_bg.py`，SIL-1214 / 行 6）。

    PYTHONPATH=src python plot.py   # 在 pixi 环境里执行

产物写本目录的 `sil1209.png` / `sil1209.svg`（入库，供文档引用）。
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_SRC = _ROOT / "src"
for _path in (_SRC, _ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from examples.sil1209.image_bg import SIZE_IN, plot

SLUG = "sil1209"


def main() -> None:
    from gg4py import ggsave  # 顶层入口惰性加载 skia 后端（X1 约束不变）

    here = Path(__file__).resolve().parent
    width, height = SIZE_IN
    p = plot()
    result = ggsave(p, here / f"{SLUG}.png", width=width, height=height, dpi=150)
    ggsave(p, here / f"{SLUG}.svg", width=width, height=height)
    print(f"{result.path.name}: {result.size_px[0]}×{result.size_px[1]} px, {result.bytes} bytes")


if __name__ == "__main__":
    main()
