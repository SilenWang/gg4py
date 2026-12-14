"""SIL-1233 · B3-THEME 的 T2 视觉对拍（行 54）。

同一份预览图（6×4 in、同一数据 / geom / 标度，见
`examples/sil1209/theme_ggthemes.py`）：

- 参考：ggthemes 7.0.0 + ggplot2 4.0.3 + svglite，`pixi run -e refs-ext-theme
  refs:theme:png` 生成 `tests/fixtures/theme_png/<name>.{svg,png}`；
- 实测：ggcore 的 SVG 设备出图，`ggdiff.raster.rasterize_svg`（同一个 resvg）
  落成 PNG。

门槛是 issue 的 2% / 1%。字体是 issue 明确允许跳过的项，所以两侧都把文本叶子
`element_blank()`：图片只比背景 / 面板 / 网格 / 轴线 / 边距；字号与颜色由
`tests/test_theme_r_parity.py` 的 146×8 个元素逐项对拍。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "sil1209"
if str(EXAMPLES) not in sys.path:
    sys.path.insert(0, str(EXAMPLES))

import theme_ggthemes


@pytest.mark.parametrize("name", theme_ggthemes.NAMES)
def test_theme_png_matches_ggthemes_reference(name: str, tmp_path: Path) -> None:
    row = theme_ggthemes.compare_one(name, tmp_path)
    assert row["verdict"] == "pass", row
    assert row["image_diff_fraction"] <= 0.02
    assert row["mean_diff"] <= 0.01


def test_every_theme_has_a_reference_pair() -> None:
    fixtures = Path(__file__).resolve().parent / "fixtures" / "theme_png"
    for name in theme_ggthemes.NAMES:
        assert (fixtures / f"{name}.svg").is_file(), name
        assert (fixtures / f"{name}.png").is_file(), name
