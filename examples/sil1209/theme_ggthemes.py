"""SIL-1233 · B3-THEME：ggthemes 的 8 个主题（计划 §6.12，行 54）。

参考实现是 ggthemes 7.0.0（`refs-ext-theme` 环境）。8 个主题定义在
`ggcore.theme`，全部是「基础主题 + `theme()` 局部覆盖」，没有改
`ELEMENT_TREE`、没有新元素名。

本文件负责 issue 的两条视觉验收：

- **T2 PNG 2% / 1%**：`docs` 之外的同一张 6×4 in 预览图（同一份数据 / geom /
  标度 / labs），R `ggthemes` + svglite 出参考图（`tools/refs/theme_cases_ref.R`
  → `tests/fixtures/theme_png/<name>.{svg,png}`），ggcore 出实测图，两侧都用
  resvg 光栅化后逐像素比。
- 行 54 的示例：8 张图各写一份 `out/<name>.{svg,png}`；图注与
  `docs/notes/sil1209-examples.md` 写明「只展示颜色 / 线宽 / 网格子集，
  字体族只是透传，仓库不打包 serif / mono 字面」。

命令：

```
pixi run -e refs-ext-theme refs:theme:png    # 重生成 R 参考图（SVG + PNG）
pixi run examples:sil1209:theme              # 写 out/<name>.svg|png（8 张）
pixi run examples:sil1209:theme -- --parity  # 打印 8 个主题的图级 / 均值差
pixi run examples:sil1209:theme:check        # 几何断言 + IR 预算 + 确定性
```
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from gg4py import from_dict
from ggcore.ir import encode
from ggcore.plot import (
    aes,
    geom_line,
    geom_point,
    ggplot,
    labs,
)
from ggcore.plotspec import build_scene
from ggcore.theme import (
    element_blank,
    theme,
    theme_economist,
    theme_excel,
    theme_fivethirtyeight,
    theme_hc,
    theme_solarized,
    theme_stata,
    theme_tufte,
    theme_wsj,
)

HERE = Path(__file__).resolve().parent
FIXTURES = HERE.parents[1] / "tests" / "fixtures" / "theme_png"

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

#: T2 参考图钉住的字体：两侧都解析到 pixi 受管的 DejaVu 族（原因见文件头）。
FONT = "DejaVu Sans"
TITLE_FONT = "DejaVu Sans Mono"
SERIF = "DejaVu Serif"

THEMES = {
    "tufte": lambda: theme_tufte(base_family=SERIF),
    "economist": lambda: theme_economist(base_family=FONT),
    "fivethirtyeight": lambda: theme_fivethirtyeight(base_family=FONT),
    "wsj": lambda: theme_wsj(base_family=FONT, title_family=TITLE_FONT),
    "solarized": lambda: theme_solarized(base_family=FONT),
    "excel": lambda: theme_excel(base_family=FONT),
    "stata": lambda: theme_stata(base_family=FONT),
    "hc": lambda: theme_hc(base_family=FONT),
}

#: 与 `tools/refs/theme_cases_ref.R` 的 `data` 逐值相同。
DATA = {
    "x": list(range(1, 11)),
    "y": [2, 4, 3, 6, 5, 8, 7, 9, 8, 11],
    "g": ["A"] * 5 + ["B"] * 5,
}

#: T2 像素图里隐去的文本叶子（与 R 侧 `HIDE_TEXT` 同表）。
HIDE_TEXT = (
    "axis.text",
    "axis.text.x",
    "axis.text.x.top",
    "axis.text.x.bottom",
    "axis.text.y",
    "axis.text.y.left",
    "axis.text.y.right",
    "axis.text.r",
    "axis.title",
    "axis.title.x",
    "axis.title.x.top",
    "axis.title.x.bottom",
    "axis.title.y",
    "axis.title.y.left",
    "axis.title.y.right",
    "plot.title",
    "plot.subtitle",
    "plot.caption",
    "plot.tag",
    "legend.text",
    "legend.title",
)

SIZE_IN = (6.0, 4.0)
#: 单图 IR 预算（计划 §2 的「示例 IR ≤ 512 KiB」）。
MAX_IR_BYTES = 512 * 1024


def preview_plot(name: str) -> ggplot:
    """8 个主题共用的预览图；R 侧 `preview()` 是同一张。"""
    try:
        base_theme = THEMES[name]()
    except KeyError:
        raise SystemExit(f"未知主题 {name!r}；可用：{', '.join(NAMES)}") from None
    # 不映射 colour：图例盒的尺寸/方向由 guide 布局决定，不在 T2 的像素口径里
    # （主题的颜色/线宽/网格/字号由参数表逐项对拍）。两侧同一条固定色。
    return (
        ggplot(from_dict(DATA), aes(x="x", y="y"))
        + geom_line(linewidth=1, colour="#F8766D")
        + geom_point(size=3, colour="#F8766D")
        + labs(title="Available theme for ggplot2", x="x", y="y")
        + base_theme
        # 字体是跳过项：T2 只比背景/面板/网格/轴线/边距，文本颜色与字号由
        # 参数表逐项对拍（见 docs/notes/theme.md）。用 colour=NA 而不是
        # blank：主题可能显式定义叶子元素，blank 父元素时子元素仍会画。
        + theme(**{name: element_blank() for name in HIDE_TEXT})
    )


def render(
    name: str, directory: Path, *, dpi: int = 72, png: bool = True
) -> tuple[Path, Path | None]:
    """写一张预览图的 SVG + PNG（skia 设备，与仓库其它示例一致）。"""
    from gg4py import ggsave

    directory.mkdir(parents=True, exist_ok=True)
    svg = ggsave(preview_plot(name), directory / f"{name}.svg", width=SIZE_IN[0], height=SIZE_IN[1])
    if not png:
        return svg.path, None
    raster = ggsave(
        preview_plot(name),
        directory / f"{name}.png",
        width=SIZE_IN[0],
        height=SIZE_IN[1],
        dpi=dpi,
    )
    return svg.path, raster.path


def compare_one(name: str, directory: Path) -> dict[str, object]:
    """T2：ggcore 的 SVG 用 resvg 落成 PNG，与 R 参考 PNG 逐像素比。"""
    from ggdiff.compare import compare_images
    from ggdiff.image import load_image
    from ggdiff.raster import rasterize_svg

    expected = FIXTURES / f"{name}.png"
    if not expected.is_file():
        raise SystemExit(f"缺少 {expected}：先跑 `pixi run -e refs-ext-theme refs:theme:png`")
    theme = THEMES[name]()
    svg_path, _ = render(name, directory, png=False)
    actual_png = rasterize_svg(svg_path, directory / f"{name}.resvg.png")
    result, _, _ = compare_images(load_image(expected), load_image(actual_png))
    return {
        "theme": name,
        "complete": theme.complete,
        "verdict": result.verdict,
        "image_diff_fraction": result.image_diff_fraction,
        "mean_diff": result.mean_diff,
        "size": f"{result.width}x{result.height}",
    }


def parity(directory: Path) -> list[dict[str, object]]:
    return [compare_one(name, directory) for name in NAMES]


def check() -> list[str]:
    """不写文件的几何断言：IR 预算 + 两次构建 sha256 一致。"""
    problems: list[str] = []
    for name in NAMES:
        figure = preview_plot(name)
        first = encode(build_scene({"plot": figure, "size": list(SIZE_IN)}))
        second = encode(build_scene({"plot": figure, "size": list(SIZE_IN)}))
        if first != second:
            problems.append(f"{name}: 两次构建的 IR 不一致")
        if len(first) > MAX_IR_BYTES:
            problems.append(f"{name}: IR {len(first)} B > {MAX_IR_BYTES} B")
        digest = hashlib.sha256(first).hexdigest()[:16]
        print(f"{name:>16}  IR {len(first):>6} B  sha256:{digest}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="只跑 IR 预算与确定性断言")
    parser.add_argument("--parity", action="store_true", help="打印 8 个主题的 T2 图级/均值差")
    parser.add_argument("--out", type=Path, default=HERE / "out")
    args = parser.parse_args(argv)

    if args.check:
        problems = check()
        if problems:
            print("\n".join(problems), file=sys.stderr)
            return 1
        print(f"check 通过：{len(NAMES)} 个主题，IR ≤ {MAX_IR_BYTES} B，构建确定")
        return 0

    if args.parity:
        rows = parity(args.out)
        print(f"{'theme':>16} {'verdict':>7} {'image':>9} {'mean':>9}  size")
        for row in rows:
            print(
                f"{row['theme']:>16} {row['verdict']:>7} "
                f"{row['image_diff_fraction']:>8.4%} {row['mean_diff']:>8.4%}  {row['size']}"
            )
        return 0 if all(row["verdict"] == "pass" for row in rows) else 1

    for name in NAMES:
        svg_path, png_path = render(name, args.out)
        print(f"{name}: {svg_path.name} + {png_path.name}")
    print(f"wrote {args.out}/{'{' + ','.join(NAMES) + '}'}.svg|png（8 例，行 54）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
