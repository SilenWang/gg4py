"""SIL-1232 · B3-SCALES：行 20 `Lineplot and Stacked area chart`（多色阶）。

原例用 ggnewscale 在一张图上叠两套色阶：堆叠面积图按系列取 `fill`，折线按
连续值取 `colour`。这里用同一个几何（`geom_area()` + `geom_line()`），两套
标度由 `new_scale_fill()` / `new_scale_colour()` 分开：

    ggplot(...) + geom_area(aes(fill = "series")) + scale_fill_brewer(...)
                + new_scale_colour() + scale_colour_gradient(...) + geom_line(aes(colour = "temp"))

`new_scale_*()` 是 **opt-in**：不调用它时图层的 `scale_key` 为空，走 M1-4 的
「一个美学一个标度」原路径（既有 case 逐字节不变）。

**档位是 T3，不是 T2**：`docs/cases/sil1209-newscale-two-scales/` 这个 case 从未
建过，conda-forge 的 ggnewscale 0.5.2 与钉住的 ggplot2 4.0.3 组合会把 `group`
映射打散（面积图变成 36 个组、36 个图例键），R 参考图不可信。按计划 §2.1 走
T3：几何 / 图例断言 + 双渲染器门槛（`viewer:parity` 的 549 例矩阵没有这张图，
所以有独立的 dual 入口，见下）。

```
pixi run examples:sil1209:newscale          # 写 out/020-new-scale.{svg,png}
pixi run examples:sil1209:newscale:check    # 两套标度 / 图例 / IR 预算 / 确定性
pixi run examples:sil1209:newscale:dual     # 行 20 的 dual（resvg vs Chromium）
```
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent
_SRC = _HERE.parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from ggcore import ir
from ggcore.build import build_plot
from ggcore.guide import build_guides
from ggcore.metrics.fallback import default_metrics
from ggcore.plot import (
    aes,
    geom_area,
    geom_line,
    geom_point,
    ggplot,
    guide_colourbar,
    guide_legend,
    labs,
    new_scale_colour,
    scale_colour_gradient,
    scale_fill_brewer,
    scale_x_continuous,
    theme_minimal,
)
from ggcore.plotspec import build_scene
from ggio.frame import to_column_table

OUT = _HERE / "out"
SIZE = (6.0, 4.0)
IR_LIMIT = 512 * 1024
ROW = 20
SLUG = "new-scale"
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

#: 三个系列每月的堆叠高度（确定性数据，与 R 参考脚本同值）。
SERIES = {
    "Essential": [2.1, 2.0, 2.3, 2.5, 2.9, 3.3, 3.6, 3.5, 3.1, 2.8, 2.4, 2.2],
    "Home": [1.4, 1.3, 1.5, 1.7, 2.0, 2.4, 2.7, 2.6, 2.2, 1.9, 1.6, 1.5],
    "Leisure": [0.8, 0.7, 0.9, 1.2, 1.6, 2.1, 2.4, 2.2, 1.7, 1.3, 0.9, 0.8],
}
#: 折线的连续值（平均气温）：走第二套 `colour` 标度。
TEMPERATURE = [3.9, 4.4, 6.1, 8.7, 12.3, 15.6, 17.8, 17.2, 14.0, 10.1, 6.4, 4.5]
#: 两套标度的显式配色：面积是 Brewer Set2，折线是蓝→红渐变。
FILL_PALETTE = "Set2"
GRADIENT = ("#2C7BB6", "#D7191C")


def _table():
    """长表：每行 (month, series, value, temp)；`temp` 在三个系列里重复。"""
    rows: list[tuple[int, str, float, float]] = []
    for index in range(len(MONTHS)):
        for series, values in SERIES.items():
            rows.append((index + 1, series, values[index], TEMPERATURE[index]))
    return to_column_table(
        {
            "x": [row[0] for row in rows],
            "series": [row[1] for row in rows],
            "value": [row[2] for row in rows],
            "temp": [row[3] for row in rows],
        }
    )


def plot_20() -> ggplot:
    """行 20：堆叠面积（fill 一套标度）+ 气温折线（new_scale_colour 另一套）。"""
    figure = (
        ggplot(_table(), aes(x="x"))
        + geom_area(
            aes(y="value", fill="series", group="series"),
            position="stack",
            colour="white",
            linewidth=0.3,
            alpha=0.9,
        )
        + scale_fill_brewer(palette=FILL_PALETTE, guide=guide_legend(order=1))
        + new_scale_colour()
        + geom_line(
            aes(y="temp", colour="temp", group="series"),
            linewidth=1.1,
            position="identity",
        )
        + geom_point(aes(y="temp", colour="temp"), size=1.8)
        + scale_colour_gradient(low=GRADIENT[0], high=GRADIENT[1], guide=guide_colourbar(order=2))
        + scale_x_continuous(breaks=list(range(1, 13)), labels=list(MONTHS))
        + labs(
            title="Lineplot and Stacked area chart",
            subtitle="two colour scales: stacked area fill + line colour",
            x=None,
            y="value",
            fill="Series",
            colour="Temperature (°C)",
        )
        + theme_minimal()
    )
    return figure


def _scene(figure: Any) -> ir.Scene:
    return build_scene({"plot": figure, "size": list(SIZE)}, metrics=default_metrics())


def check() -> int:
    problems: list[str] = []
    figure = plot_20()
    build = build_plot(figure)
    guides = build_guides(build)

    # 1) 两套标度各自训练：area 层是原路径（fill）、line 层是第 1 代 colour。
    keys = [dict(layer.scale_keys) for layer in build.layers]
    if keys[0] != {}:
        problems.append(f"面积层应走原路径，实际 scale_keys={keys[0]}")
    if keys[1] != {"colour": "1"}:
        problems.append(f"折线层应属于 colour@1，实际 scale_keys={keys[1]}")
    fill_scale = build.scales.scale("fill")
    colour_scale = build.scales.scale("colour", "1")
    if fill_scale is None or colour_scale is None:
        problems.append("两套标度没有都解析出来")
    elif fill_scale is colour_scale:
        problems.append("fill 与 colour@1 是同一个标度对象")
    if fill_scale is not None and not fill_scale.discrete:
        problems.append("fill 应是离散标度")
    if colour_scale is not None and colour_scale.discrete:
        problems.append("colour@1 应是连续标度")

    # 2) 两代图例各自存在，标题不同，且都进 IR 文本。
    by_key = {item.scale_key: item for item in guides}
    if set(by_key) != {"", "1"}:
        problems.append(f"应有 2 张图例（原路径 + @1），实际 {sorted(by_key)}")
    else:
        if by_key[""].aesthetics != ("fill",):
            problems.append(f"原路径图例应属 fill，实际 {by_key[''].aesthetics}")
        if by_key["1"].aesthetics != ("colour",):
            problems.append(f"@1 图例应属 colour，实际 {by_key['1'].aesthetics}")
        if by_key[""].title == by_key["1"].title:
            problems.append("两代图例标题相同，无法区分两套色阶")
    scene = _scene(figure)
    texts = [
        text for node in ir.walk(scene.root) if node.kind is ir.NodeKind.TEXT for text in node.texts
    ]
    for title in ("Series", "Temperature (°C)"):
        if title not in texts:
            problems.append(f"IR 里没有图例标题 {title!r}")

    # 3) 确定性 + IR 预算。
    payload = ir.encode(scene)
    again = ir.encode(_scene(plot_20()))
    if len(payload) > IR_LIMIT:
        problems.append(f"IR {len(payload)} B > {IR_LIMIT} B")
    if hashlib.sha256(payload).digest() != hashlib.sha256(again).digest():
        problems.append("同进程两次构建 sha256 不一致")

    if problems:
        for problem in problems:
            print(f"FAIL {problem}", file=sys.stderr)
        return 1
    print(
        f"ok: 2 套标度（fill 离散 {len(fill_scale.levels)} 水平 / colour@1 连续梯度）、"
        f"2 张图例（{by_key[''].title!r} + {by_key['1'].title!r}）、"
        f"IR {len(payload)} B ≤ {IR_LIMIT} B、构建确定"
    )
    return 0


def render(directory: Path) -> int:
    from gg4py import ggsave

    directory.mkdir(parents=True, exist_ok=True)
    figure = plot_20()
    for suffix in ("svg", "png"):
        path = directory / f"{ROW:03d}-{SLUG}.{suffix}"
        ggsave(figure, path, width=SIZE[0], height=SIZE[1])
        print(f"row {ROW:>3} → {directory}/{ROW:03d}-{SLUG}.{suffix}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--out", type=Path, default=OUT, metavar="DIR")
    options = parser.parse_args(argv)
    if options.check:
        return check()
    return render(options.out)


if __name__ == "__main__":
    raise SystemExit(main())
