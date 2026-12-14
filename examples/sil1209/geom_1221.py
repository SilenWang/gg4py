"""SIL-1221 · B2-GEOM：8 例独立 geom（likert / bump / 圆 / 弧 / 饼图）。

对应 SIL-1196 158 行清单的行 95、107、108、109、122、123、128、156：

| 行号 | 函数 | 图形 | 组件 |
| ---: | --- | --- | --- |
| 95 | `plot_95()` | Likert 发散条形 | `geom_likert` |
| 107 | `plot_107()` | bump（基础） | `geom_bump` |
| 108 | `plot_108()` | bump（自定义 + 标签） | `geom_bump` |
| 109 | `plot_109()` | bump（高亮） | `geom_bump` |
| 122 | `plot_122()` | 比例圆面积图 | `geom_circle` |
| 123 | `plot_123()` | 比例半圆面积图 | `geom_arc`（填充弦） |
| 128 | `plot_128()` | 饼图矩阵 | `geom_pie` |
| 156 | `plot_156()` | 多类型 2D 饼 | `geom_pie` ×3 层 |

对拍口径：`r-ggforce` / `r-ggbump` / `r-ggstatsplot` / `r-scatterpie` /
`r-tastypie` 不在 SIL-1236 的 `refs-ext-layout` 清单里（清单只覆盖布局组件的
8 个包），8 例保持 **T3**：几何夹具 + 双渲染器门槛 +
源站截图人工签收（入口与尺寸见 `docs/notes/layout.md` §8.5）。双渲染器已补齐
（`pixi run examples:parity -- --component geom`，8/8 pass）；逐例残差数字写进
`docs/notes/sil1209-examples.md`。

命令：

```
pixi run examples:sil1221                  # 逐例写 out/<行号>-<slug>.svg|.png
pixi run examples:sil1221 -- --check       # 几何断言 + IR 预算 + 确定性
```
"""

from __future__ import annotations

import argparse
import hashlib
import math
import sys
from pathlib import Path

import numpy as np

from ggcore.build import build_plot
from ggcore.geom.bump import BUMP_SMOOTH, bump_curve
from ggcore.geom.likert import likert_axis_labels
from ggcore.geom.pie import pie_angles
from ggcore.ir import encode
from ggcore.plot import (
    aes,
    coord_fixed,
    geom_arc,
    geom_bump,
    geom_circle,
    geom_likert,
    geom_pie,
    geom_point,
    geom_segment,
    geom_text,
    ggplot,
    labs,
    scale_colour_manual,
    scale_fill_manual,
    scale_x_continuous,
    scale_y_continuous,
    scale_y_discrete,
    scale_y_reverse,
    sec_axis,
    theme_minimal,
    theme_void,
)
from ggcore.plotspec import build_scene
from ggio.frame import to_column_table

SIZE = (4.0, 3.0)
IR_LIMIT = 512 * 1024
PALETTE = ["#4C78A8", "#F58518", "#54A24B", "#E45756", "#72B7B2", "#B279A2", "#FF9DA6"]


def _palette(names: list[str]) -> dict[str, str]:
    return dict(zip(names, PALETTE[: len(names)], strict=True))


#: Likert 的 5 档响应（从最负到最正）。
LEVELS = ["Strongly disagree", "Disagree", "Neutral", "Agree", "Strongly agree"]
LEVEL_ORDER = {level: index + 1 for index, level in enumerate(LEVELS)}
LEVEL_COLOURS = {
    "Strongly disagree": "#B2182B",
    "Disagree": "#EF8A62",
    "Neutral": "#D9D9D9",
    "Agree": "#67A9CF",
    "Strongly agree": "#2166AC",
}
ITEMS = ["Q1", "Q2", "Q3", "Q4", "Q5", "Q6"]
#: 每个 item 的 5 档计数（行序 = LEVELS）。
LIKERT_COUNTS = [
    [8, 12, 20, 35, 25],
    [5, 9, 16, 38, 32],
    [18, 22, 25, 20, 15],
    [4, 7, 12, 40, 37],
    [12, 18, 28, 26, 16],
    [7, 11, 19, 33, 30],
]

YEARS = [2019, 2020, 2021, 2022, 2023]
BUMP_TEAMS = ["Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta"]
#: 名次（1 = 第一）；每行一个年份、每列一个队伍。
BUMP_RANKS = [
    [1, 2, 3, 4, 5, 6],
    [1, 3, 2, 5, 4, 6],
    [2, 1, 3, 6, 4, 5],
    [2, 3, 1, 5, 6, 4],
    [3, 2, 4, 1, 5, 6],
]

CATEGORIES = ["A", "B", "C", "D", "E"]
CIRCLE_VALUES = [10.0, 22.0, 35.0, 48.0, 60.0]
PIE_CATEGORIES = ["North", "South", "East", "West"]


def _bump_rows() -> dict[str, list]:
    rows: dict[str, list] = {"year": [], "team": [], "rank": []}
    for row, ranks in enumerate(BUMP_RANKS):
        for team, rank in zip(BUMP_TEAMS, ranks, strict=True):
            rows["year"].append(float(YEARS[row]))
            rows["team"].append(team)
            rows["rank"].append(float(rank))
    return rows


def _bump_data() -> object:
    return to_column_table(_bump_rows())


def _likert_rows() -> dict[str, list]:
    rows: dict[str, list] = {"item": [], "n": [], "response": [], "order": []}
    for item, counts in zip(ITEMS, LIKERT_COUNTS, strict=True):
        for level, count in zip(LEVELS, counts, strict=True):
            rows["item"].append(item)
            rows["n"].append(float(count))
            rows["response"].append(level)
            rows["order"].append(float(LEVEL_ORDER[level]))
    return rows


# ---------------------------------------------------------------------------
# 行 95：Likert
# ---------------------------------------------------------------------------


def plot_95() -> ggplot:
    data = to_column_table(_likert_rows())
    return (
        ggplot(
            data,
            aes(x="n", y="item", fill="response", order="order"),
        )
        + geom_likert(width=0.82, colour="white", linewidth=0.3)
        + scale_fill_manual(values=LEVEL_COLOURS, name=None)
        + scale_y_discrete(limits=list(reversed(ITEMS)))
        + scale_x_continuous(
            limits=(-90, 90),
            breaks=[-80, -40, 0, 40, 80],
            expand=(0, 0),
            labels=likert_axis_labels,
            sec_axis=sec_axis(lambda value: value, breaks=[-80, -40, 0, 40, 80], name="count"),
        )
        + labs(
            title="Likert items",
            subtitle="diverging bars centred on the neutral category",
            x="share of responses",
            y=None,
        )
        + theme_minimal()
    )


# ---------------------------------------------------------------------------
# 行 107 / 108 / 109：bump
# ---------------------------------------------------------------------------


def plot_107() -> ggplot:
    return (
        ggplot(_bump_data(), aes(x="year", y="rank", colour="team"))
        + geom_bump(linewidth=1.1)
        + geom_point(size=2.6)
        + scale_x_continuous(breaks=YEARS, limits=(2018.7, 2023.3), expand=(0, 0))
        + scale_y_reverse(breaks=[1, 2, 3, 4, 5, 6])
        + scale_colour_manual(values=_palette(BUMP_TEAMS))
        + labs(title="Basic bump plot", x=None, y="rank", colour=None)
        + theme_minimal()
    )


def _last_year_labels(teams: list[str]) -> object:
    rows = {"year": [], "rank": [], "team": []}
    for team in teams:
        column = BUMP_TEAMS.index(team)
        rows["year"].append(2023.12)
        rows["rank"].append(float(BUMP_RANKS[-1][column]))
        rows["team"].append(team)
    return to_column_table(rows)


def plot_108() -> ggplot:
    labels = _last_year_labels(BUMP_TEAMS)
    return (
        ggplot(_bump_data(), aes(x="year", y="rank", colour="team"))
        + geom_bump(linewidth=1.7)
        + geom_point(size=3.0)
        + geom_text(
            data=labels,
            mapping=aes(x="year", y="rank", label="team", colour="team"),
            hjust=0,
            size=3.0,
            show_legend=False,
        )
        + scale_x_continuous(breaks=YEARS, limits=(2018.7, 2024.3), expand=(0, 0))
        + scale_y_reverse(breaks=[1, 2, 3, 4, 5, 6])
        + scale_colour_manual(values=_palette(BUMP_TEAMS))
        + labs(title="Customized bump plot", x=None, y="rank", colour=None)
        + theme_minimal()
    )


def plot_109() -> ggplot:
    highlight = ["Alpha", "Delta"]
    rows = _bump_rows()
    keep = [index for index, team in enumerate(rows["team"]) if team in highlight]
    highlighted = {name: [rows[name][index] for index in keep] for name in rows}
    labels = _last_year_labels(highlight)
    return (
        ggplot(_bump_data(), aes(x="year", y="rank", colour="team"))
        + geom_bump(colour="#CFCFCF", linewidth=1.4, show_legend=False)
        + geom_bump(data=to_column_table(highlighted), linewidth=2.0)
        + geom_point(
            data=to_column_table(highlighted),
            mapping=aes(x="year", y="rank", colour="team"),
            size=2.8,
        )
        + geom_text(
            data=labels,
            mapping=aes(x="year", y="rank", label="team", colour="team"),
            hjust=0,
            size=3.0,
            show_legend=False,
        )
        + scale_x_continuous(breaks=YEARS, limits=(2018.7, 2024.3), expand=(0, 0))
        + scale_y_reverse(breaks=[1, 2, 3, 4, 5, 6])
        + scale_colour_manual(values={"Alpha": PALETTE[0], "Delta": PALETTE[3]}, limits=highlight)
        + labs(title="Bump plot with highlights", x=None, y="rank", colour=None)
        + theme_minimal()
    )


# ---------------------------------------------------------------------------
# 行 122 / 123：比例圆 / 比例半圆
# ---------------------------------------------------------------------------


def _area_radius(value: float, *, maximum: float, largest: float) -> float:
    """半径按面积的平方根缩放（圆面积 ∝ r²）。"""
    return maximum * math.sqrt(value / largest)


def _circle_rows() -> dict[str, list]:
    if not CIRCLE_VALUES:
        return {"x": [], "y": [], "r": [], "category": [], "label": []}
    largest = max(CIRCLE_VALUES)
    rows: dict[str, list] = {"x": [], "y": [], "r": [], "category": [], "label": []}
    for index, (category, value) in enumerate(zip(CATEGORIES, CIRCLE_VALUES, strict=True)):
        rows["x"].append(float(index + 1))
        rows["y"].append(1.0)
        rows["r"].append(_area_radius(value, maximum=0.45, largest=largest))
        rows["category"].append(category)
        rows["label"].append(f"{value:.0f}")
    return rows


def plot_122() -> ggplot:
    data = to_column_table(_circle_rows())
    return (
        ggplot(data, aes(x="x", y="y", r="r", fill="category", label="label"))
        + geom_circle(colour="white", linewidth=0.6)
        + geom_text(size=2.8, show_legend=False)
        + coord_fixed()
        + scale_x_continuous(limits=(0.4, 5.6), expand=(0, 0))
        + scale_y_continuous(limits=(0.3, 1.7), expand=(0, 0))
        + scale_fill_manual(values=_palette(CATEGORIES), name=None)
        + labs(title="Proportional circle area", x=None, y=None)
        + theme_void()
    )


def _half_circle_rows() -> dict[str, list]:
    largest = max(CIRCLE_VALUES)
    rows: dict[str, list] = {
        "x": [],
        "y": [],
        "r": [],
        "category": [],
        "label": [],
        "xmin": [],
        "xmax": [],
    }
    for index, (category, value) in enumerate(zip(CATEGORIES, CIRCLE_VALUES, strict=True)):
        radius = _area_radius(value, maximum=0.45, largest=largest)
        rows["x"].append(float(index + 1))
        rows["y"].append(1.0)
        rows["r"].append(radius)
        rows["category"].append(category)
        rows["label"].append(f"{value:.0f}")
        rows["xmin"].append(float(index + 1) - radius)
        rows["xmax"].append(float(index + 1) + radius)
    return rows


def plot_123() -> ggplot:
    data = to_column_table(_half_circle_rows())
    return (
        ggplot(data, aes(x="x", y="y", r="r", fill="category", label="label"))
        + geom_arc(start=0.0, end=math.pi, colour="white", linewidth=0.6, key_glyph="polygon")
        + geom_segment(
            data=data,
            mapping=aes(x="xmin", y="y", xend="xmax", yend="y"),
            colour="#4D4D4D",
            linewidth=0.4,
            inherit_aes=False,
        )
        + geom_text(size=2.8, show_legend=False)
        + coord_fixed()
        + scale_x_continuous(limits=(0.4, 5.6), expand=(0, 0))
        + scale_y_continuous(limits=(0.3, 1.7), expand=(0, 0))
        + scale_fill_manual(values=_palette(CATEGORIES), name=None)
        + labs(title="Proportional half circle area", x=None, y=None)
        + theme_void()
    )


# ---------------------------------------------------------------------------
# 行 128：饼图矩阵
# ---------------------------------------------------------------------------

PIE_GRID = [(float(x), float(y)) for y in (1.0, 2.0) for x in (1.0, 2.0, 3.0)]
#: 每个饼的 4 个扇区权重（行序 = PIE_CATEGORIES）。
PIE_WEIGHTS = [
    [4.0, 3.0, 2.0, 1.0],
    [2.0, 4.0, 3.0, 1.0],
    [3.0, 2.0, 4.0, 1.0],
    [1.0, 3.0, 2.0, 4.0],
    [2.0, 1.0, 4.0, 3.0],
    [4.0, 2.0, 1.0, 3.0],
]


def _pie_matrix_rows() -> dict[str, list]:
    rows: dict[str, list] = {"x": [], "y": [], "value": [], "category": []}
    for (x, y), weights in zip(PIE_GRID, PIE_WEIGHTS, strict=True):
        for category, weight in zip(PIE_CATEGORIES, weights, strict=True):
            rows["x"].append(x)
            rows["y"].append(y)
            rows["value"].append(weight)
            rows["category"].append(category)
    return rows


def plot_128() -> ggplot:
    data = to_column_table(_pie_matrix_rows())
    return (
        ggplot(data, aes(x="x", y="y", value="value", fill="category"))
        + geom_pie(radius=0.42, colour="white", linewidth=0.3)
        + coord_fixed()
        + scale_x_continuous(limits=(0.4, 3.6), expand=(0, 0))
        + scale_y_continuous(limits=(0.4, 2.6), expand=(0, 0))
        + scale_fill_manual(values=_palette(PIE_CATEGORIES), name=None)
        + labs(title="Pie matrix", x=None, y=None)
        + theme_void()
    )


# ---------------------------------------------------------------------------
# 行 156：多类型 2D 饼
# ---------------------------------------------------------------------------


def _pie_types_rows() -> dict[str, list]:
    rows: dict[str, list] = {
        "x": [],
        "y": [],
        "value": [],
        "category": [],
        "radius": [],
        "inner_radius": [],
        "sweep": [],
    }
    shapes = (
        (1.0, 0.0, 2.0 * math.pi),
        (2.0, 0.2, 2.0 * math.pi),
        (3.0, 0.0, math.pi),
    )
    for x, inner, sweep in shapes:
        for category, weight in zip(PIE_CATEGORIES, PIE_WEIGHTS[0], strict=True):
            rows["x"].append(x)
            rows["y"].append(1.0)
            rows["value"].append(weight)
            rows["category"].append(category)
            rows["radius"].append(0.42)
            rows["inner_radius"].append(inner)
            rows["sweep"].append(sweep)
    return rows


def plot_156() -> ggplot:
    return (
        ggplot(
            to_column_table(_pie_types_rows()),
            aes(
                x="x",
                y="y",
                value="value",
                fill="category",
                radius="radius",
                inner_radius="inner_radius",
                sweep="sweep",
            ),
        )
        + geom_pie(start=0.0, direction=-1, colour="white", linewidth=0.3)
        + geom_segment(
            data=to_column_table({"xmin": [2.58], "xmax": [3.42], "y": [1.0]}),
            mapping=aes(x="xmin", y="y", xend="xmax", yend="y"),
            colour="#4D4D4D",
            linewidth=0.4,
            inherit_aes=False,
        )
        + geom_text(
            data=to_column_table(
                {"x": [1.0, 2.0, 3.0], "y": [0.35, 0.35, 0.35], "label": ["full", "donut", "half"]}
            ),
            mapping=aes(x="x", y="y", label="label"),
            size=3.0,
            show_legend=False,
            inherit_aes=False,
        )
        + coord_fixed()
        + scale_x_continuous(limits=(0.4, 3.6), expand=(0, 0))
        + scale_y_continuous(limits=(0.2, 1.8), expand=(0, 0))
        + scale_fill_manual(values=_palette(PIE_CATEGORIES), name=None)
        + labs(title="Multi types of 2D pie", x=None, y=None)
        + theme_void()
    )


PLOTS = {
    95: plot_95,
    107: plot_107,
    108: plot_108,
    109: plot_109,
    122: plot_122,
    123: plot_123,
    128: plot_128,
    156: plot_156,
}
ROWS = (95, 107, 108, 109, 122, 123, 128, 156)
SLUGS = {
    95: "sil1221-likert",
    107: "sil1221-bump-basic",
    108: "sil1221-bump-custom",
    109: "sil1221-bump-highlight",
    122: "sil1221-circle-area",
    123: "sil1221-half-circle-area",
    128: "sil1221-pie-matrix",
    156: "sil1221-pie-types",
}


# ---------------------------------------------------------------------------
# 验收
# ---------------------------------------------------------------------------


def _nodes(scene: object, kind: object) -> list:
    from ggcore import ir

    return [node for node in ir.walk(scene.root) if node.kind is kind]


def _scene(row: int) -> object:
    return build_scene({"plot": PLOTS[row](), "size": list(SIZE)})


def _logistic_reference(grid: np.ndarray, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """解析 ggbump logistic：逐段把 x 映射回 `s ∈ [-smooth, smooth]`。"""
    values = np.empty_like(grid)
    for index in range(x.size - 1):
        mask = (grid >= x[index]) & (grid <= x[index + 1])
        ratio = (grid[mask] - x[index]) / (x[index + 1] - x[index])
        s = ratio * 2.0 * BUMP_SMOOTH - BUMP_SMOOTH
        values[mask] = np.exp(s) / (np.exp(s) + 1.0) * (y[index + 1] - y[index]) + y[index]
    return values


def _bump_deviation_pt() -> float:
    """bump 的 100 点/段折线 vs 2000 点/段解析 logistic，按 36 pt/单位折算。"""
    largest = 0.0
    for column in range(len(BUMP_TEAMS)):
        y = np.array([row[column] for row in BUMP_RANKS], dtype=np.float64)
        x = np.asarray(YEARS, dtype=np.float64)
        grid = np.linspace(x[0], x[-1], 2000)
        sampled_x, sampled_y = bump_curve(x, y)
        error = np.max(
            np.abs(np.interp(grid, sampled_x, sampled_y) - _logistic_reference(grid, x, y))
        )
        largest = max(largest, float(error) * 36.0)
    return largest


def _geometry_failures() -> list[str]:
    from ggcore import ir

    problems: list[str] = []
    deviation = _bump_deviation_pt()
    if deviation > 0.15:
        problems.append(f"bump 对 logistic 参考偏差 {deviation:.6f} pt > 0.15 pt")

    # 行 95：每个 item 的条宽之和 = 该 item 的计数之和；中性类别中点在 0。
    build = build_plot(plot_95())
    table = build.layers[0].data
    xmin = np.asarray(table.column("xmin").values)
    xmax = np.asarray(table.column("xmax").values)
    ys = np.asarray(table.column("y").values)
    # `scale_y_discrete(limits = reversed(ITEMS))`：y 最大的位置是第一个 item。
    positions = sorted(np.unique(ys), reverse=True)
    for position, counts in zip(positions, LIKERT_COUNTS, strict=True):
        widths = (xmax - xmin)[ys == position]
        expected = float(sum(counts))
        if abs(float(np.sum(widths)) - expected) > 1e-9:
            problems.append(
                f"行 95 y={position}: 条宽 {float(np.sum(widths))} != 计数和 {expected}"
            )
        if not np.allclose(np.sort(widths), np.sort(np.asarray(counts, dtype=float)), atol=1e-9):
            problems.append(f"行 95 y={position}: 各区间的条宽与计数不一致")
    if not any(abs((xmin[index] + xmax[index]) / 2.0) < 1e-9 for index in range(len(xmin))):
        problems.append("行 95: 没有以 0 为中心的中性类别")

    # 行 122：半径按 sqrt(value) 缩放（面积 ∝ value）。
    rows = _circle_rows()
    areas = [value for value in CIRCLE_VALUES]
    radii = rows["r"]
    if abs((radii[-1] ** 2) / (radii[0] ** 2) - areas[-1] / areas[0]) > 1e-9:
        problems.append("行 122: 圆面积比与数值比不一致")

    # 行 123：半圆 = π 的总张角。
    angles = pie_angles([1.0], start=0.0, direction=-1, sweep=math.pi)
    if abs(abs(angles[0][1] - angles[0][0]) - math.pi) > 1e-12:
        problems.append("行 123: 半圆张角不是 π")

    # 行 128：6 个饼 × 4 个扇区 = 24 个 polygon，图例 4 个键。
    matrix = _scene(128)
    polygons = _nodes(matrix, ir.NodeKind.POLYGON)
    if len(polygons) != 24:
        problems.append(f"行 128: polygon 数 {len(polygons)} != 24")
    if len(_nodes(matrix, ir.NodeKind.RECT)) != len(PIE_CATEGORIES):
        problems.append("行 128: 图例键不是合并后的 4 个")

    # 行 156：3 种饼 × 4 个扇区 = 12 个 polygon，图例同样合并。
    types = _scene(156)
    polygon_count = len(_nodes(types, ir.NodeKind.POLYGON))
    if polygon_count != 12:
        problems.append(f"行 156: polygon 数 {polygon_count} != 12")
    if len(_nodes(types, ir.NodeKind.RECT)) != len(PIE_CATEGORIES):
        problems.append("行 156: 图例键不是合并后的 4 个")
    return problems


def check() -> int:
    problems: list[str] = []
    for row in ROWS:
        scene = _scene(row)
        payload = encode(scene)
        if len(payload) > IR_LIMIT:
            problems.append(f"行 {row}: IR {len(payload)} B > {IR_LIMIT} B")
        again = encode(_scene(row))
        if hashlib.sha256(payload).hexdigest() != hashlib.sha256(again).hexdigest():
            problems.append(f"行 {row}: 同进程两次构建 sha256 不一致")
        digest = hashlib.sha256(payload).hexdigest()[:12]
        print(f"row {row:>3}  IR {len(payload):>7} B  sha256 {digest}")
    problems.extend(_geometry_failures())
    print(f"bump 对 logistic 参考最大偏差: {_bump_deviation_pt():.6f} pt（门槛 0.15 pt）")
    if problems:
        for problem in problems:
            print(f"FAIL {problem}", file=sys.stderr)
        return 1
    print("ok: 8 例 IR 均在 512 KiB 内、构建确定；几何断言全过")
    return 0


def render(directory: Path) -> int:
    from gg4py import ggsave

    directory.mkdir(parents=True, exist_ok=True)
    for row in ROWS:
        figure = PLOTS[row]()
        for suffix in ("svg", "png"):
            path = directory / f"{row}-{SLUGS[row]}.{suffix}"
            ggsave(figure, path, width=SIZE[0], height=SIZE[1])
        print(f"row {row:>3} → {directory.name}/{row}-{SLUGS[row]}.svg|.png")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--out", type=Path, default=Path(".pixi/sil1221"), metavar="DIR")
    options = parser.parse_args(argv)
    if options.check:
        return check()
    return render(options.out)


if __name__ == "__main__":
    raise SystemExit(main())
