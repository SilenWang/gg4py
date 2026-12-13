"""SIL-1231 · B3-STREAM：河流图 2 例（行 22、25）。

对应 SIL-1196 158 行清单的两行，两例都只用一个新 geom：`geom_stream()`
（`src/ggcore/geom/stream.py`，居中堆叠 + 平滑基线，离散成 `polygon`）。

| 行号 | 函数 | 原例 | 图形 |
| ---: | --- | --- | --- |
| 22 | `plot_22()` | Chris Claremont's X-Men comics exploration | 8 条河流，居中堆叠 |
| 25 | `plot_25()` | Stacked line chart with inline labels | 5 条河流 + 带内标签 |

验收口径：`refs-ext` 里没有 `r-ggstream`（见 `docs/notes/stream.md` 的 T3 一节），
所以两例走计划 §2.1 的 **T3**：几何夹具 + 双渲染器门槛 + 源站截图人工签收。
本脚本的 `--check` 负责几何那一半：

- 每条河一个 `polygon`，顶点数 = 2 × 平滑采样点数；
- `mirror` 的对称性：`max(ymax) + min(ymin) == 0`；相邻带严格相接；
- **基线曲线采样偏差 ≤ 0.15 pt**（与 8 倍网格的同一平滑曲线比，按面板 pt 换算）；
- 单图 IR ≤ 512 KiB、同进程两次构建 sha256 一致、带子不越出 y 范围。

命令：

```
pixi run examples:sil1231                 # 逐例写 out/<行号>-<slug>.svg|.png
pixi run examples:sil1231 -- --check      # 几何断言 + IR 预算 + 确定性
```
"""

from __future__ import annotations

import argparse
import hashlib
import math
import sys
from pathlib import Path

import numpy as np

from ggcore import ir
from ggcore.geom.stream import STREAM_BANDWIDTH, STREAM_N_GRID, stream_bands
from ggcore.ir import encode
from ggcore.plot import (
    aes,
    geom_stream,
    geom_text,
    ggplot,
    labs,
    scale_fill_manual,
    scale_x_continuous,
    scale_y_continuous,
    theme_minimal,
)
from ggcore.plotspec import build_scene
from ggcore.theme import theme
from ggio.frame import to_column_table

SIZE = (6.0, 4.0)
IR_LIMIT = 512 * 1024
#: 基线采样偏差门槛（计划 §6.10 / 本 issue 的验收）。
DEVIATION_PT = 0.15
#: 参考曲线用的网格倍数（8 × 缺省 256 = 2048 点）。
REFERENCE_FACTOR = 8
PALETTE = ["#4C78A8", "#F58518", "#54A24B", "#E45756", "#72B7B2", "#B279A2", "#FF9DA6", "#8C6D31"]

ROWS = (22, 25)
SLUGS = {22: "stream-xmen", 25: "stream-inline-labels"}


# ---------------------------------------------------------------------------
# 数据：都是固定表 / 固定公式，不用随机数（跨进程确定性）
# ---------------------------------------------------------------------------

#: 行 22：8 个 X-Men 角色的出场次数（每年一次统计，1975–2019）。
XMEN_YEARS = list(range(1975, 2020))
XMEN = {
    # 角色 → (峰值年, 峰值次数, 宽度)
    "Wolverine": (1988, 9.0, 9.0),
    "Storm": (1984, 7.0, 7.0),
    "Cyclops": (1980, 6.0, 8.0),
    "Colossus": (1982, 4.5, 6.5),
    "Nightcrawler": (1981, 4.0, 5.5),
    "Kitty Pryde": (1985, 5.0, 7.5),
    "Rogue": (1990, 6.0, 8.5),
    "Professor X": (1978, 4.0, 10.0),
}

#: 行 25：5 个发行渠道的年度营收（亿美元），2012–2022，显式表。
INLINE_YEARS = list(range(2012, 2023))
INLINE = {
    "Streaming": [6.0, 8.0, 11.0, 15.0, 20.0, 26.0, 32.0, 37.0, 42.0, 46.0, 50.0],
    "Cable": [34.0, 34.5, 35.0, 35.5, 35.0, 34.0, 33.0, 31.0, 29.0, 27.0, 25.0],
    "Broadcast": [22.0, 21.5, 21.0, 20.5, 20.0, 19.0, 18.0, 17.0, 16.0, 15.0, 14.0],
    "Physical": [14.0, 12.0, 10.0, 8.5, 7.0, 6.0, 5.0, 4.2, 3.6, 3.0, 2.6],
    "Other": [4.0, 4.2, 4.4, 4.6, 4.8, 5.0, 5.2, 5.4, 5.6, 5.8, 6.0],
}


def _xmen_rows() -> dict[str, list]:
    rows: dict[str, list] = {"year": [], "character": [], "appearances": []}
    for name, (peak_year, peak, width) in XMEN.items():
        for year in XMEN_YEARS:
            value = peak * math.exp(-0.5 * ((year - peak_year) / width) ** 2)
            # 出场次数取整，并且「不存在」的年份真的为 0（河流从 0 长出来）。
            count = float(round(value - 0.6))
            rows["year"].append(float(year))
            rows["character"].append(name)
            rows["appearances"].append(max(0.0, count))
    return rows


def _inline_rows() -> dict[str, list]:
    rows: dict[str, list] = {"year": [], "channel": [], "revenue": []}
    for channel, values in INLINE.items():
        for year, value in zip(INLINE_YEARS, values, strict=True):
            rows["year"].append(float(year))
            rows["channel"].append(channel)
            rows["revenue"].append(float(value))
    return rows


def _table(rows: dict[str, list]) -> object:
    return to_column_table(rows)


def _limits(x, y, groups) -> tuple[float, float]:
    """`mirror` 是对称的：上下界取同一绝对值，再留 6% 余量，保证不裁带子。"""
    bands = stream_bands(x, y, groups)
    span = float(np.max(np.abs(np.concatenate((bands.ymin.ravel(), bands.ymax.ravel())))))
    edge = span * 1.06
    return -edge, edge


def plot_22() -> ggplot:
    rows = _xmen_rows()
    low, high = _limits(rows["year"], rows["appearances"], rows["character"])
    return (
        ggplot(_table(rows), aes(x="year", y="appearances", fill="character"))
        + geom_stream(linewidth=0.3, colour="white")
        + scale_fill_manual(values=dict(zip(XMEN, PALETTE[: len(XMEN)], strict=True)), name=None)
        + scale_x_continuous(limits=(1974.5, 2019.5), expand=(0, 0))
        + scale_y_continuous(limits=(low, high), expand=(0, 0))
        + labs(
            title="Chris Claremont's X-Men comics exploration",
            subtitle="appearances per year, centred streamgraph (geom_stream)",
            x=None,
            y="appearances",
        )
        + theme_minimal()
        + theme(**{"legend.position": "none"})
    )


def _inline_labels() -> object:
    """行 25 的带内标签：每个渠道放在它最厚的那一点，但夹在版心之内。

    最厚点若落在最右端，文字会有一半跑到面板外；所以把 x 夹到
    `[lo + 10% 跨度, hi - 18% 跨度]`，y 取该 x 上带中心（线性插值）。
    """
    rows = _inline_rows()
    bands = stream_bands(rows["year"], rows["revenue"], rows["channel"])
    span = float(bands.x[-1] - bands.x[0])
    low_limit = float(bands.x[0]) + 0.10 * span
    high_limit = float(bands.x[-1]) - 0.18 * span
    label_rows: dict[str, list] = {"year": [], "revenue": [], "channel": []}
    for position, channel in enumerate(bands.groups):
        thickness = bands.ymax[position] - bands.ymin[position]
        index = int(np.argmax(thickness))
        where = float(np.clip(bands.x[index], low_limit, high_limit))
        centre = (
            float(np.interp(where, bands.x, bands.ymin[position]))
            + float(np.interp(where, bands.x, bands.ymax[position]))
        ) / 2.0
        label_rows["year"].append(where)
        label_rows["revenue"].append(centre)
        label_rows["channel"].append(str(channel))
    return to_column_table(label_rows)


def plot_25() -> ggplot:
    rows = _inline_rows()
    low, high = _limits(rows["year"], rows["revenue"], rows["channel"])
    return (
        ggplot(_table(rows), aes(x="year", y="revenue", fill="channel"))
        + geom_stream(linewidth=0.3, colour="white")
        + geom_text(
            data=_inline_labels(),
            mapping=aes(x="year", y="revenue", label="channel"),
            size=2.9,
        )
        + scale_fill_manual(
            values=dict(zip(INLINE, PALETTE[: len(INLINE)], strict=True)), name=None
        )
        + scale_x_continuous(limits=(2011.5, 2022.5), expand=(0, 0))
        + scale_y_continuous(limits=(low, high), expand=(0, 0))
        + labs(
            title="Stacked line chart with inline labels",
            subtitle="band-centre labels on a centred streamgraph",
            x=None,
            y="revenue (100M USD)",
        )
        + theme_minimal()
        + theme(**{"legend.position": "none"})
    )


PLOTS = {22: plot_22, 25: plot_25}


# ---------------------------------------------------------------------------
# 断言
# ---------------------------------------------------------------------------


def _nodes(scene: ir.Scene, kind: ir.NodeKind) -> list[ir.Node]:
    return [node for node in ir.walk(scene.root) if node.kind is kind]


def _scene(row: int) -> ir.Scene:
    return build_scene({"plot": PLOTS[row](), "size": list(SIZE)})


def _series(row: int) -> tuple[list, list, list]:
    """`(x, y, group)`：两例的原始三列（固定表，不依赖随机数）。"""
    if row == 22:
        rows = _xmen_rows()
        return rows["year"], rows["appearances"], rows["character"]
    rows = _inline_rows()
    return rows["year"], rows["revenue"], rows["channel"]


def _bands_of(row: int, **kwargs) -> object:
    x, y, group = _series(row)
    return stream_bands(x, y, group, **kwargs)


def _pt_per_unit(row: int) -> float:
    """固定 y 范围 + 4 in 高 → 每个数据单位多少 pt（断言用）。"""
    height_pt = SIZE[1] * 72.0
    low, high = _limits(*_series(row))
    return height_pt / (high - low)


def _deviation_pt(row: int) -> float:
    """基线曲线采样偏差：缺省网格的折线 vs 8 倍网格的同一平滑曲线。

    两个网格用的是同一份核平滑与同一套堆叠，所以差值只剩「把曲线采样成折线」
    这一步（弦高）：把缺省网格的顶点线性插值到 8 倍网格的 x 上，逐点取最大
    |Δy|，再按面板的 pt/单位 折算。
    """
    coarse = _bands_of(row)
    dense = _bands_of(row, n_grid=STREAM_N_GRID * REFERENCE_FACTOR)
    # 只比折线真正画到的那段 x：折线两端之外没有几何，拿端点值外推没有意义。
    inside = (dense.x >= coarse.x[0]) & (dense.x <= coarse.x[-1])
    worst = 0.0
    for position in range(len(coarse.groups)):
        for emitted, ideal in (
            (coarse.ymin[position], dense.ymin[position]),
            (coarse.ymax[position], dense.ymax[position]),
        ):
            reference = np.interp(dense.x, coarse.x, emitted)
            worst = max(worst, float(np.max(np.abs(reference[inside] - ideal[inside]))))
    return worst * _pt_per_unit(row)


def _geometry_failures() -> list[str]:
    problems: list[str] = []
    for row in ROWS:
        bands = _bands_of(row)
        scene = _scene(row)
        polygons = _nodes(scene, ir.NodeKind.POLYGON)
        if len(polygons) != len(bands.groups):
            problems.append(f"行 {row}: polygon 数 {len(polygons)} != 组数 {len(bands.groups)}")
        expected = 2 * bands.x.size
        for polygon in polygons:
            points = np.asarray(polygon.bufs["points"])
            if points.shape[0] != expected:
                problems.append(f"行 {row}: polygon 顶点 {points.shape[0]} != {expected}")
                break
        # 居中：整体关于 0 对称；相邻带严格相接。
        top = float(np.max(bands.ymax))
        bottom = float(np.min(bands.ymin))
        scale = max(top, -bottom)
        if abs(top + bottom) > 1e-9 * max(scale, 1.0):
            problems.append(f"行 {row}: 不居中（top {top:.6f} + bottom {bottom:.6f} != 0）")
        for position in range(len(bands.groups) - 1):
            if not np.allclose(
                bands.ymax[position + 1], bands.ymin[position], atol=1e-12, rtol=0.0
            ):
                problems.append(f"行 {row}: 第 {position + 2} 带与上一带之间有缝")
                break
        heights = bands.ymax - bands.ymin
        if float(heights.min()) < 0.0:
            problems.append(f"行 {row}: 出现负带宽 {float(heights.min()):.3e}")
        # 覆盖：折线要盖住整个数据范围（两端各差不超过一个网格步长）。
        x, _, _ = _series(row)
        step = float(bands.x[1] - bands.x[0])
        low_x, high_x = float(min(x)), float(max(x))
        if bands.x[0] - low_x > step or high_x - bands.x[-1] > step:
            problems.append(
                f"行 {row}: 折线没有盖住数据范围（{bands.x[0]:.3f}..{bands.x[-1]:.3f} vs "
                f"{low_x:.3f}..{high_x:.3f}，步长 {step:.3f}）"
            )
        low, high = _limits(*_series(row))
        if top > high or bottom < low:
            problems.append(
                f"行 {row}: 带子越出 y 范围（{bottom:.3f}..{top:.3f} ⊄ {low:.3f}..{high:.3f}）"
            )
    for row in ROWS:
        deviation = _deviation_pt(row)
        if deviation > DEVIATION_PT:
            problems.append(f"行 {row}: 基线采样偏差 {deviation:.6f} pt > {DEVIATION_PT} pt")
    return problems


def check() -> int:
    problems = _geometry_failures()
    for row in ROWS:
        payload = encode(_scene(row))
        if len(payload) > IR_LIMIT:
            problems.append(f"行 {row}: IR {len(payload)} B > {IR_LIMIT} B")
        again = encode(_scene(row))
        if hashlib.sha256(payload).hexdigest() != hashlib.sha256(again).hexdigest():
            problems.append(f"行 {row}: 同进程两次构建 sha256 不一致")
        bands = _bands_of(row)
        print(
            f"row {row:>3}  组 {len(bands.groups)}  网格 {bands.x.size}  "
            f"顶点/带 {2 * bands.x.size}  IR {len(payload):>6} B  "
            f"sha256 {hashlib.sha256(payload).hexdigest()[:12]}"
        )
    for row in ROWS:
        print(f"row {row:>3}  基线采样偏差 {_deviation_pt(row):.6f} pt（门槛 {DEVIATION_PT} pt）")
    print(f"参数：bandwidth = {STREAM_BANDWIDTH}（x 跨度比例）、n_grid = {STREAM_N_GRID}")
    if problems:
        for problem in problems:
            print(f"FAIL {problem}", file=sys.stderr)
        return 1
    print("ok: 2 例居中堆叠 / 基线平滑 / IR 预算 / 确定性全过")
    return 0


def render(directory: Path) -> int:
    from gg4py import ggsave

    directory.mkdir(parents=True, exist_ok=True)
    for row in ROWS:
        figure = PLOTS[row]()
        for suffix in ("svg", "png"):
            path = directory / f"{row:03d}-{SLUGS[row]}.{suffix}"
            ggsave(figure, path, width=SIZE[0], height=SIZE[1])
        print(f"row {row:>3} → {directory.name}/{row:03d}-{SLUGS[row]}.svg|.png")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--out", type=Path, default=Path(".pixi/sil1231"), metavar="DIR")
    options = parser.parse_args(argv)
    if options.check:
        return check()
    return render(options.out)


if __name__ == "__main__":
    raise SystemExit(main())
