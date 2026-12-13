"""SIL-1211 · B1-EQ-GEOM：12 例「等价 geom 写法」示例。

这些图在 R 侧只用 ggplot2 4.0.3 的核心 geom（`geom_polygon` / `geom_tile` /
`geom_point` / `geom_rect` / `geom_segment`）就能画出来，所以不需要新的内核
API：本文件把每个示例解析后的几何列（多边形顶点、网格 tile 中心、蜂群偏移后的
点坐标……）显式算好，再交给核心 geom 绘制。参考图由
`pixi run -e refs examples:sil1209:refs` 用 svglite 生成（数据同源：
`--emit-data` 写出的 CSV 就是 R 侧读的那一份）。

12 例与 SIL-1196 行号的对应：

| 行号 | 函数 | 图形 |
| ---: | --- | --- |
| 11 | `plot_11()` | 山脊图（单峰） |
| 12 | `plot_12()` | 双峰山脊图 |
| 131 | `plot_131()` | joyplot（重叠山脊） |
| 15 | `plot_15()` | 蜂群图（单分组） |
| 16 | `plot_16()` | 蜂群图（分组） |
| 80 | `plot_80()` | 华夫图（入门） |
| 81 | `plot_81()` | 华夫图（基础） |
| 82 | `plot_82()` | 华夫图（ggplot2 版） |
| 83 | `plot_83()` | 华夫图（组 / 子组） |
| 132 | `plot_132()` | 华夫图（SRplot） |
| 141 | `plot_141()` | 云雨图 |
| 144 | `plot_144()` | 半小提琴 |

命令：

```
pixi run examples:sil1209                     # 逐例构图、编码 IR，打印尺寸
pixi run examples:sil1209:check             # IR 预算 + 蜂群不重叠几何断言
pixi run examples:sil1209:data              # 给 R 参考图产线写 CSV 到 .pixi/sil1209-data
```

蜂群两例（15 / 16）在仓库里没有 `refs-ext`（r-ggbeeswarm）可用的参考环境，
按计划 §2.1 的兜底条款以 T3 口径交付：几何夹具 + 不重叠断言 + 双渲染器门槛，
参考图只作为「等价写法画出来是什么样」的视觉基线。细节见
`docs/notes/sil1209-examples.md`。
"""

from __future__ import annotations

import argparse
import csv
import math
import statistics
import sys
from pathlib import Path

from ggcore.ir import encode
from ggcore.plot import (
    aes,
    coord_fixed,
    geom_point,
    geom_polygon,
    geom_rect,
    geom_segment,
    geom_tile,
    ggplot,
    scale_colour_manual,
    scale_fill_manual,
    scale_x_continuous,
    scale_y_continuous,
    theme_void,
)
from ggcore.plotspec import build_scene
from ggcore.theme import theme
from ggio.frame import to_column_table

SIZE = (4.0, 3.0)
PAGE_PT = (72.0 * SIZE[0], 72.0 * SIZE[1])
#: 蜂群点直径（mm）。跨管线像素差几乎全在圆边缘（∝ 周长），点越大差得越多；
#: 1.6 mm + 12–14 点/组能把 15/16 稳定压在 2% 门槛内。
POINT_SIZE_MM = 1.6
SWARM_RADIUS_PT = POINT_SIZE_MM / 2.0 * 72.0 / 25.4

#: 12 例的行号 → case 目录名（`docs/cases/<slug>/`）。
SLUGS = {
    11: "sil1209-eq-ridge-basic",
    12: "sil1209-eq-ridge-double",
    131: "sil1209-eq-ridge-joy",
    15: "sil1209-eq-beeswarm-basic",
    16: "sil1209-eq-beeswarm-grouped",
    80: "sil1209-eq-waffle-intro",
    81: "sil1209-eq-waffle-basic",
    82: "sil1209-eq-waffle-ggplot2",
    83: "sil1209-eq-waffle-groups",
    132: "sil1209-eq-waffle-srplot",
    141: "sil1209-eq-raincloud",
    144: "sil1209-eq-half-violin",
}

#: 12 例的展示顺序（行号）。
ROWS = (11, 12, 131, 15, 16, 80, 81, 82, 83, 132, 141, 144)

PALETTE = ["#4C78A8", "#F58518", "#54A24B", "#E45756", "#72B7B2", "#B279A2", "#FF9DA6"]
SEQ_BLUES = ["#08306B", "#2171B5", "#4292C6", "#6BAED6", "#9ECAE1", "#C6DBEF"]


# ---------------------------------------------------------------------------
# 数据与几何
# ---------------------------------------------------------------------------


def _normal(n: int, mu: float, sd: float) -> list[float]:
    """确定性的正态分位点样本（无随机数，跨平台一致）。"""
    dist = statistics.NormalDist()
    return [mu + sd * dist.inv_cdf((index + 0.5) / n) for index in range(n)]


def _linspace(low: float, high: float, count: int) -> list[float]:
    if count <= 1:
        return [low]
    step = (high - low) / (count - 1)
    return [low + step * index for index in range(count)]


def _kde(samples: list[float], grid: list[float], bandwidth: float) -> list[float]:
    """高斯核密度（固定带宽）；只用于把「山脊/小提琴的形状」变成显式顶点。"""
    count = len(samples)
    scale = 1.0 / (count * bandwidth * math.sqrt(2.0 * math.pi))
    out = []
    for point in grid:
        total = 0.0
        for sample in samples:
            z = (point - sample) / bandwidth
            total += math.exp(-0.5 * z * z)
        out.append(scale * total)
    return out


def _quantile(sorted_values: list[float], probability: float) -> float:
    """R `quantile(type = 7)` 的线性插值口径。"""
    count = len(sorted_values)
    position = (count - 1) * probability
    low = math.floor(position)
    high = min(low + 1, count - 1)
    fraction = position - low
    return sorted_values[low] + fraction * (sorted_values[high] - sorted_values[low])


def _ridge_polygons(
    groups: dict[str, list[float]],
    *,
    palette: list[str],
    spacing: float,
    peak: float,
    grid_count: int = 96,
    bandwidth_scale: float = 0.9,
    base_offsets: dict[str, float] | None = None,
) -> tuple[dict[str, list], tuple[float, float], tuple[float, float]]:
    low = min(min(values) for values in groups.values()) - 0.35
    high = max(max(values) for values in groups.values()) + 0.35
    grid = _linspace(low, high, grid_count)
    rows: dict[str, list] = {"x": [], "y": [], "group": [], "fill": []}
    for index, (name, values) in enumerate(groups.items()):
        speed = statistics.pstdev(values)
        bandwidth = max(0.18, bandwidth_scale * speed)
        density = _kde(values, grid, bandwidth)
        top = max(density)
        base = (base_offsets or {}).get(name, index * spacing)
        for point, value in zip(grid, density, strict=True):
            rows["x"].append(point)
            rows["y"].append(base + value / top * peak)
            rows["group"].append(name)
            rows["fill"].append(palette[index])
        for point in reversed(grid):
            rows["x"].append(point)
            rows["y"].append(base)
            rows["group"].append(name)
            rows["fill"].append(palette[index])
    y_low = min(rows["y"]) - 0.12
    y_high = max(rows["y"]) + 0.12
    # 端点留 1e-9：linspace 的最后一个点可能比 bounds 高 1 ulp，被 scale 当越界删掉。
    return rows, (low - 1e-9, high + 1e-9), (y_low, y_high)


def _swarm_columns(
    values: list[float],
    center: float,
    *,
    x_per_unit: float,
    y_per_unit: float,
    radius_pt: float,
    step_factor: float = 3.0,
) -> list[float]:
    """确定性的蜂群列偏移：按值排序贪心占位，保证中心距 ≥ 2×半径。

    `x_per_unit` / `y_per_unit` 是「1 个数据单位 = 多少 pt」的保守上界（按整页
    计）；占位步长取 `step_factor × 半径`，给面板边距留余量。返回数据坐标 x。
    """
    order = sorted(range(len(values)), key=lambda index: (values[index], index))
    step = step_factor * radius_pt
    placed: list[tuple[float, float]] = []
    x_pt = [0.0] * len(values)
    for index in order:
        y_pt = values[index] * y_per_unit
        chosen = 0.0
        for ring in range(0, 64):
            candidates = (0.0,) if ring == 0 else (ring * step, -ring * step)
            picked = None
            for offset in candidates:
                if all(
                    math.hypot(offset - px, y_pt - py) >= 2.0 * radius_pt - 1e-9
                    for px, py in placed
                ):
                    picked = offset
                    break
            if picked is not None:
                chosen = picked
                break
        placed.append((chosen, y_pt))
        x_pt[index] = center * x_per_unit + chosen
    return [value / x_per_unit for value in x_pt]


def _largest_remainder(counts: dict[str, float], total: int) -> dict[str, int]:
    """最大余数法取整：先取 floor，再按余数从大到小补到 `total`。"""
    names = list(counts)
    raw = {name: counts[name] * total / sum(counts.values()) for name in names}
    base = {name: math.floor(raw[name]) for name in names}
    missing = total - sum(base.values())
    order = sorted(names, key=lambda name: (-(raw[name] - base[name]), names.index(name)))
    for name in order[:missing]:
        base[name] += 1
    return base


def _waffle_cells(
    counts: dict[str, float], side: int
) -> tuple[dict[str, list], list[tuple[float, float, float, float]]]:
    """10×10 / 12×12 / 15×15 网格：按行从上到下、每行从左到右填 tile。"""
    per_category = _largest_remainder(counts, side * side)
    rows: dict[str, list] = {"x": [], "y": [], "fill": []}
    index = 0
    for name in counts:
        for _ in range(per_category[name]):
            row, column = divmod(index, side)
            rows["x"].append(column + 0.5)
            rows["y"].append(side - row - 0.5)
            rows["fill"].append(name)
            index += 1
    # 组（大块）边界：整行分组之间的水平线。
    boundaries = []
    index = 0
    for name in counts:
        index += per_category[name]
        if index % side == 0 and index < side * side:
            y = side - index // side
            boundaries.append((0.0, y, float(side), y))
    return rows, boundaries


def _waffle_frame(
    counts: dict[str, float], side: int, boundaries: bool = False
) -> dict[str, dict[str, list]]:
    rows, _ = _waffle_cells(counts, side)
    out = {"tile": rows, "segments": {"x": [], "y": [], "xend": [], "yend": []}}
    if boundaries:
        _, segments = _waffle_cells(counts, side)
        for x, y, xend, yend in segments:
            out["segments"]["x"].append(x)
            out["segments"]["y"].append(y)
            out["segments"]["xend"].append(xend)
            out["segments"]["yend"].append(yend)
    return out


def _raincloud_layers(
    groups: dict[str, list[float]], palette: list[str]
) -> dict[str, dict[str, list]]:
    """半小提琴（左）+ 箱线 + 确定性抖动点（右）。"""
    valleys = {name: min(values) for name, values in groups.items()}
    peaks = {name: max(values) for name, values in groups.items()}
    low = min(valleys.values()) - 0.35
    high = max(peaks.values()) + 0.35
    polygon: dict[str, list] = {"x": [], "y": [], "group": []}
    walls: dict[str, list] = {"xmin": [], "xmax": [], "ymin": [], "ymax": [], "group": []}
    segments: dict[str, list] = {"x": [], "y": [], "xend": [], "yend": []}
    points: dict[str, list] = {"x": [], "y": [], "group": []}
    for index, (name, values) in enumerate(groups.items()):
        center = float(index + 1)
        ordered = sorted(values)
        bandwidth = max(0.16, 0.55 * statistics.pstdev(values))
        grid = _linspace(ordered[0] - 0.08, ordered[-1] + 0.08, 64)
        density = _kde(ordered, grid, bandwidth)
        top = max(density)
        for point, value in zip(grid, density, strict=True):
            polygon["x"].append(center - 0.36 * value / top)
            polygon["y"].append(point)
            polygon["group"].append(name)
        for point in reversed(grid):
            polygon["x"].append(center)
            polygon["y"].append(point)
            polygon["group"].append(name)
        first = _quantile(ordered, 0.25)
        middle = _quantile(ordered, 0.5)
        third = _quantile(ordered, 0.75)
        walls["xmin"].append(center + 0.02)
        walls["xmax"].append(center + 0.12)
        walls["ymin"].append(first)
        walls["ymax"].append(third)
        walls["group"].append(name)
        # 下须 / 上须 / 中位线 / 两端帽
        for x0, y0, x1, y1 in (
            (center + 0.07, ordered[0], center + 0.07, first),
            (center + 0.07, third, center + 0.07, ordered[-1]),
            (center + 0.02, middle, center + 0.12, middle),
            (center + 0.01, ordered[0], center + 0.13, ordered[0]),
            (center + 0.01, ordered[-1], center + 0.13, ordered[-1]),
        ):
            segments["x"].append(x0)
            segments["y"].append(y0)
            segments["xend"].append(x1)
            segments["yend"].append(y1)
        for offset, value in zip(_deterministic_offsets(len(ordered)), ordered, strict=True):
            points["x"].append(center + 0.34 + offset)
            points["y"].append(value)
            points["group"].append(name)
    return {
        "polygon": polygon,
        "rect": walls,
        "segment": segments,
        "point": points,
        "bounds": {"x": [0.45, len(groups) + 0.55], "y": [low, high]},
    }


def _deterministic_offsets(count: int, width: float = 0.16) -> list[float]:
    """黄金比低差异序列：无随机数，点不叠在一起。"""
    golden = 0.6180339887498949
    return [((index * golden) % 1.0 - 0.5) * 2.0 * width for index in range(count)]


def _half_violin_layers(
    groups: dict[str, list[float]], palette: list[str]
) -> dict[str, dict[str, list]]:
    """半小提琴（右半边）+ 中轴上的箱线。"""
    low = min(min(values) for values in groups.values()) - 0.35
    high = max(max(values) for values in groups.values()) + 0.35
    polygon: dict[str, list] = {"x": [], "y": [], "group": []}
    walls: dict[str, list] = {"xmin": [], "xmax": [], "ymin": [], "ymax": [], "group": []}
    segments: dict[str, list] = {"x": [], "y": [], "xend": [], "yend": []}
    for index, (name, values) in enumerate(groups.items()):
        center = float(index + 1)
        ordered = sorted(values)
        bandwidth = max(0.16, 0.55 * statistics.pstdev(values))
        grid = _linspace(ordered[0] - 0.08, ordered[-1] + 0.08, 64)
        density = _kde(ordered, grid, bandwidth)
        top = max(density)
        for point, value in zip(grid, density, strict=True):
            polygon["x"].append(center + 0.36 * value / top)
            polygon["y"].append(point)
            polygon["group"].append(name)
        for point in reversed(grid):
            polygon["x"].append(center)
            polygon["y"].append(point)
            polygon["group"].append(name)
        first = _quantile(ordered, 0.25)
        middle = _quantile(ordered, 0.5)
        third = _quantile(ordered, 0.75)
        walls["xmin"].append(center - 0.06)
        walls["xmax"].append(center + 0.06)
        walls["ymin"].append(first)
        walls["ymax"].append(third)
        walls["group"].append(name)
        # 下须 / 上须 / 中位线 / 两端帽
        for x0, y0, x1, y1 in (
            (center, ordered[0], center, first),
            (center, third, center, ordered[-1]),
            (center - 0.06, middle, center + 0.06, middle),
            (center - 0.06, ordered[0], center + 0.06, ordered[0]),
            (center - 0.06, ordered[-1], center + 0.06, ordered[-1]),
        ):
            segments["x"].append(x0)
            segments["y"].append(y0)
            segments["xend"].append(x1)
            segments["yend"].append(y1)
    return {
        "polygon": polygon,
        "rect": walls,
        "segment": segments,
        "bounds": {"x": [0.45, len(groups) + 0.55], "y": [low, high]},
    }


# --- 每例的几何数据 ---------------------------------------------------------

RIDGE_11_GROUPS = {
    "setosa": _normal(20, 3.2, 0.55),
    "versicolor": _normal(20, 4.6, 0.75),
    "virginica": _normal(20, 6.1, 0.60),
    "other": _normal(20, 7.4, 0.85),
}

RIDGE_12_GROUPS = {
    "A": _normal(22, 3.4, 0.62),
    "B": _normal(22, 4.8, 0.85),
    "C": _normal(22, 6.3, 0.70),
    "D": _normal(22, 7.6, 0.95),
}

RIDGE_131_GROUPS = {
    "g1": _normal(24, 2.0, 0.55),
    "g2": _normal(24, 3.3, 0.65),
    "g3": _normal(24, 4.5, 0.60),
    "g4": _normal(24, 5.7, 0.70),
    "g5": _normal(24, 6.9, 0.60),
    "g6": _normal(24, 8.1, 0.75),
}

SWARM_15_GROUPS = {
    "setosa": _normal(12, 4.3, 0.55),
    "versicolor": _normal(12, 5.2, 0.70),
    "virginica": _normal(12, 6.1, 0.45),
    "other": _normal(12, 6.8, 0.85),
}

SWARM_16_GROUPS = {
    ("A", "u"): _normal(12, 4.2, 0.45),
    ("A", "v"): _normal(12, 4.8, 0.55),
    ("B", "u"): _normal(12, 5.6, 0.60),
    ("B", "v"): _normal(12, 6.2, 0.50),
    ("C", "u"): _normal(12, 6.6, 0.55),
    ("C", "v"): _normal(12, 7.2, 0.65),
}

RAINCLOUD_GROUPS = {
    "A": _normal(30, 4.2, 0.85),
    "B": _normal(30, 5.6, 1.00),
    "C": _normal(30, 6.9, 0.75),
}

HALF_VIOLIN_GROUPS = {
    "A": _normal(30, 4.4, 0.80),
    "B": _normal(30, 5.8, 0.95),
    "C": _normal(30, 7.0, 0.70),
}


def _build_data() -> dict[str, dict[str, list]]:
    data: dict[str, dict[str, list]] = {}

    ridge, xlim, ylim = _ridge_polygons(RIDGE_11_GROUPS, palette=PALETTE, spacing=1.0, peak=1.05)
    data["11-poly"] = ridge
    data["11-bounds"] = {"x": list(xlim), "y": list(ylim)}

    double: dict[str, list] = {"x": [], "y": [], "group": [], "year": []}
    x_low, x_high = math.inf, -math.inf
    y_low, y_high = math.inf, -math.inf
    for index, (name, values) in enumerate(RIDGE_12_GROUPS.items()):
        for year, shift in (("2023", -0.25), ("2024", 0.25)):
            samples = [value + shift for value in values]
            rows, xlim, ylim = _ridge_polygons(
                {name: samples},
                palette=[PALETTE[0] if year == "2023" else PALETTE[1]],
                spacing=1.0,
                peak=0.80,
                grid_count=72,
                base_offsets={name: index * 1.0 + (0.0 if year == "2023" else 0.20)},
            )
            double["x"].extend(rows["x"])
            double["y"].extend(rows["y"])
            double["group"].extend([f"{name}-{year}"] * len(rows["x"]))
            double["year"].extend([year] * len(rows["x"]))
            x_low, x_high = min(x_low, xlim[0]), max(x_high, xlim[1])
            y_low, y_high = min(y_low, ylim[0]), max(y_high, ylim[1])
    data["12-poly"] = double
    data["12-bounds"] = {"x": [x_low, x_high], "y": [y_low, y_high]}

    joy, xlim, ylim = _ridge_polygons(
        RIDGE_131_GROUPS,
        palette=SEQ_BLUES,
        spacing=0.72,
        peak=1.10,
        grid_count=80,
        bandwidth_scale=0.8,
    )
    data["131-poly"] = joy
    data["131-bounds"] = {"x": list(xlim), "y": list(ylim)}

    # 蜂群：按整页 pt / 数据单位换算，占位步长 3×半径。
    x_per_unit = PAGE_PT[0] / 4.0
    y_per_unit = PAGE_PT[1] / 10.0
    radius_pt = SWARM_RADIUS_PT
    swarm: dict[str, list] = {"x": [], "y": [], "group": []}
    for index, (name, values) in enumerate(SWARM_15_GROUPS.items()):
        xs = _swarm_columns(
            values,
            float(index + 1),
            x_per_unit=x_per_unit,
            y_per_unit=y_per_unit,
            radius_pt=radius_pt,
        )
        swarm["x"].extend(xs)
        swarm["y"].extend(values)
        swarm["group"].extend([name] * len(values))
    data["15-point"] = swarm
    data["15-bounds"] = {"x": [0.5, len(SWARM_15_GROUPS) + 0.5], "y": [0.0, 10.0]}

    grouped: dict[str, list] = {"x": [], "y": [], "group": [], "subgroup": []}
    for index, name in enumerate(("A", "B", "C")):
        for sub_index, subgroup in enumerate(("u", "v")):
            values = SWARM_16_GROUPS[(name, subgroup)]
            center = float(index + 1) + (-0.28 if sub_index == 0 else 0.28)
            xs = _swarm_columns(
                values,
                center,
                x_per_unit=x_per_unit,
                y_per_unit=y_per_unit,
                radius_pt=radius_pt,
            )
            grouped["x"].extend(xs)
            grouped["y"].extend(values)
            grouped["group"].extend([name] * len(values))
            grouped["subgroup"].extend([subgroup] * len(values))
    data["16-point"] = grouped
    data["16-bounds"] = {"x": [0.5, 3.5], "y": [0.0, 10.0]}

    waffle_intro = _waffle_frame({"Alpha": 35, "Beta": 35, "Gamma": 30}, 10)
    data["80-tile"] = waffle_intro["tile"]
    data["80-bounds"] = {"x": [0.0, 10.0], "y": [0.0, 10.0]}

    waffle_basic = _waffle_frame(
        {"Alpha": 30, "Beta": 25, "Gamma": 20, "Delta": 15, "Epsilon": 10}, 10
    )
    data["81-tile"] = waffle_basic["tile"]
    data["81-bounds"] = {"x": [0.0, 10.0], "y": [0.0, 10.0]}

    waffle_gg = _waffle_frame(
        {"Alpha": 60, "Beta": 50, "Gamma": 40, "Delta": 35, "Epsilon": 25, "Zeta": 15}, 15
    )
    data["82-tile"] = waffle_gg["tile"]
    data["82-bounds"] = {"x": [0.0, 15.0], "y": [0.0, 15.0]}

    waffle_groups = _waffle_frame(
        {
            "G1-a": 10,
            "G1-b": 10,
            "G1-c": 10,
            "G2-a": 12,
            "G2-b": 10,
            "G2-c": 8,
            "G3-a": 8,
            "G3-b": 6,
            "G3-c": 6,
            "G4-a": 6,
            "G4-b": 8,
            "G4-c": 6,
        },
        10,
        boundaries=True,
    )
    data["83-tile"] = waffle_groups["tile"]
    data["83-segment"] = waffle_groups["segments"]
    data["83-bounds"] = {"x": [0.0, 10.0], "y": [0.0, 10.0]}

    waffle_sr = _waffle_frame(
        {"One": 40, "Two": 30, "Three": 22, "Four": 18, "Five": 14, "Six": 10}, 12
    )
    data["132-tile"] = waffle_sr["tile"]
    data["132-bounds"] = {"x": [0.0, 12.0], "y": [0.0, 12.0]}

    rain = _raincloud_layers(RAINCLOUD_GROUPS, PALETTE)
    for key in ("polygon", "rect", "segment", "point"):
        data[f"141-{key}"] = rain[key]
    data["141-bounds"] = rain["bounds"]

    half = _half_violin_layers(HALF_VIOLIN_GROUPS, PALETTE)
    for key in ("polygon", "rect", "segment"):
        data[f"144-{key}"] = half[key]
    data["144-bounds"] = half["bounds"]

    return data


DATA = _build_data()

GROUPS_REF = {
    11: list(RIDGE_11_GROUPS),
    12: sorted({f"{name}-{year}" for name in RIDGE_12_GROUPS for year in ("2023", "2024")}),
    131: list(RIDGE_131_GROUPS),
    15: list(SWARM_15_GROUPS),
    16: [f"{name}-{subgroup}" for name in ("A", "B", "C") for subgroup in ("u", "v")],
    80: ["Alpha", "Beta", "Gamma"],
    81: ["Alpha", "Beta", "Gamma", "Delta", "Epsilon"],
    82: ["Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta"],
    83: sorted({cell for cell in DATA["83-tile"]["fill"]}),
    132: ["One", "Two", "Three", "Four", "Five", "Six"],
    141: list(RAINCLOUD_GROUPS),
    144: list(HALF_VIOLIN_GROUPS),
}


def _fill_values(keys: list[str]) -> dict[str, str]:
    """按出现顺序发色；超过调色板长度时循环（同名同色）。"""
    return {key: PALETTE[index % len(PALETTE)] for index, key in enumerate(keys)}


def _no_legend() -> dict[str, str]:
    return {"legend.position": "none"}


# ---------------------------------------------------------------------------
# 12 个 plot_<行号>()
# ---------------------------------------------------------------------------


def _polygon_plot(
    frame: dict[str, list],
    bounds: dict[str, list],
    fill_key: str = "group",
    fills: dict[str, str] | None = None,
) -> ggplot:
    plot = (
        ggplot(to_column_table(frame), aes(x="x", y="y", group="group", fill=fill_key))
        + geom_polygon(colour="black", linewidth=0.3)
        + scale_fill_manual(values=fills or {})
        + scale_x_continuous(limits=tuple(bounds["x"]), expand=(0.0, 0.0))
        + scale_y_continuous(limits=tuple(bounds["y"]), expand=(0.0, 0.0))
        + theme_void()
        + theme(**_no_legend())
    )
    return plot


def plot_11() -> ggplot:
    """行 11 · Basic ridgeline plot：4 组密度的多边形按组加 y 偏移。"""
    return _polygon_plot(DATA["11-poly"], DATA["11-bounds"], fills=_fill_values(GROUPS_REF[11]))


def plot_12() -> ggplot:
    """行 12 · Double ridgeline plot：每组两条（2023 / 2024）错位叠加。"""
    frame = DATA["12-poly"]
    return (
        ggplot(
            to_column_table(frame),
            aes(x="x", y="y", group="group", fill="year"),
        )
        + geom_polygon(colour="black", linewidth=0.3)
        + scale_fill_manual(values={"2023": PALETTE[0], "2024": PALETTE[1]})
        + scale_x_continuous(limits=tuple(DATA["12-bounds"]["x"]), expand=(0.0, 0.0))
        + scale_y_continuous(limits=tuple(DATA["12-bounds"]["y"]), expand=(0.0, 0.0))
        + theme_void()
        + theme(**_no_legend())
    )


def plot_131() -> ggplot:
    """行 131 · joyplot：6 组山脊强重叠，填充走顺序蓝。"""
    return _polygon_plot(
        DATA["131-poly"],
        DATA["131-bounds"],
        fills={name: SEQ_BLUES[index] for index, name in enumerate(GROUPS_REF[131])},
    )


def _swarm_plot(frame: dict[str, list], bounds: dict[str, list], colour_key: str) -> ggplot:
    frame = dict(frame)
    frame.setdefault("colour", frame[colour_key])
    keys = list(dict.fromkeys(frame[colour_key]))
    return (
        ggplot(to_column_table(frame), aes(x="x", y="y", colour="colour"))
        + geom_point(size=POINT_SIZE_MM, shape=19)
        + scale_colour_manual(values=_fill_values(keys))
        + scale_x_continuous(limits=tuple(bounds["x"]), expand=(0.0, 0.0))
        + scale_y_continuous(limits=tuple(bounds["y"]), expand=(0.0, 0.0))
        + theme_void()
        + theme(**_no_legend())
    )


def plot_15() -> ggplot:
    """行 15 · Basic beeswarm：分箱列偏移，点按组着色。"""
    return _swarm_plot(DATA["15-point"], DATA["15-bounds"], "group")


def plot_16() -> ggplot:
    """行 16 · Grouped beeswarm：3 组 × 2 子组，子组各占一列。"""
    return _swarm_plot(DATA["16-point"], DATA["16-bounds"], "subgroup")


def _waffle_plot(
    frame: dict[str, list],
    bounds: dict[str, list],
    fills: dict[str, str],
    *,
    colour: str,
    linewidth: float,
    segments: dict[str, list] | None = None,
) -> ggplot:
    plot = (
        ggplot(to_column_table(frame), aes(x="x", y="y", fill="fill"))
        + geom_tile(width=1.0, height=1.0, colour=colour, linewidth=linewidth)
        + scale_fill_manual(values=fills)
        + scale_x_continuous(limits=tuple(bounds["x"]), expand=(0.0, 0.0))
        + scale_y_continuous(limits=tuple(bounds["y"]), expand=(0.0, 0.0))
        + coord_fixed()
        + theme_void()
        + theme(**_no_legend())
    )
    if segments is not None:
        plot = plot + geom_segment(
            data=to_column_table(segments),
            mapping=aes(x="x", y="y", xend="xend", yend="yend"),
            inherit_aes=False,
            colour="#333333",
            linewidth=1.2,
        )
    return plot


def plot_80() -> ggplot:
    """行 80 · Introduction to waffle charts：10×10、3 类。"""
    return _waffle_plot(
        DATA["80-tile"],
        DATA["80-bounds"],
        _fill_values(GROUPS_REF[80]),
        colour="white",
        linewidth=0.5,
    )


def plot_81() -> ggplot:
    """行 81 · Basic waffle chart：10×10、5 类，最大余数取整。"""
    return _waffle_plot(
        DATA["81-tile"],
        DATA["81-bounds"],
        _fill_values(GROUPS_REF[81]),
        colour="white",
        linewidth=0.5,
    )


def plot_82() -> ggplot:
    """行 82 · Waffle chart with waffle and ggplot2：15×15、6 类。"""
    return _waffle_plot(
        DATA["82-tile"],
        DATA["82-bounds"],
        _fill_values(GROUPS_REF[82]),
        colour="white",
        linewidth=0.4,
    )


def plot_83() -> ggplot:
    """行 83 · Waffle chart with groups and subgroups：子组上色 + 组边界粗线。"""
    return _waffle_plot(
        DATA["83-tile"],
        DATA["83-bounds"],
        _fill_values(GROUPS_REF[83]),
        colour="white",
        linewidth=0.4,
        segments=DATA["83-segment"],
    )


def plot_132() -> ggplot:
    """行 132 · waffle chart（SRplot）：12×12、6 类，深色描边。"""
    return _waffle_plot(
        DATA["132-tile"],
        DATA["132-bounds"],
        _fill_values(GROUPS_REF[132]),
        colour="#F2F2F2",
        linewidth=0.6,
    )


def plot_141() -> ggplot:
    """行 141 · raincloud plot：半小提琴 + 箱线 + 抖动点。"""
    frames = {key: dict(DATA[f"141-{key}"]) for key in ("polygon", "rect", "segment", "point")}
    fills = _fill_values(GROUPS_REF[141])
    bounds = DATA["141-bounds"]
    return (
        ggplot()
        + geom_polygon(
            data=to_column_table(frames["polygon"]),
            mapping=aes(x="x", y="y", group="group", fill="group"),
            colour="black",
            linewidth=0.4,
        )
        + geom_rect(
            data=to_column_table(frames["rect"]),
            mapping=aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax"),
            fill="white",
            colour="black",
            linewidth=0.4,
        )
        + geom_segment(
            data=to_column_table(frames["segment"]),
            mapping=aes(x="x", y="y", xend="xend", yend="yend"),
            colour="black",
            linewidth=0.4,
        )
        + geom_point(
            data=to_column_table(frames["point"]),
            mapping=aes(x="x", y="y", colour="group"),
            size=1.2,
            shape=19,
        )
        + scale_fill_manual(values=fills)
        + scale_colour_manual(values=fills)
        + scale_x_continuous(limits=tuple(bounds["x"]), expand=(0.0, 0.0))
        + scale_y_continuous(limits=tuple(bounds["y"]), expand=(0.0, 0.0))
        + theme_void()
        + theme(**_no_legend())
    )


def plot_144() -> ggplot:
    """行 144 · half violin：右半密度 + 中轴箱线。"""
    fills = _fill_values(GROUPS_REF[144])
    bounds = DATA["144-bounds"]
    return (
        ggplot()
        + geom_polygon(
            data=to_column_table(DATA["144-polygon"]),
            mapping=aes(x="x", y="y", group="group", fill="group"),
            colour="black",
            linewidth=0.4,
        )
        + geom_rect(
            data=to_column_table(DATA["144-rect"]),
            mapping=aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax"),
            fill="white",
            colour="black",
            linewidth=0.4,
        )
        + geom_segment(
            data=to_column_table(DATA["144-segment"]),
            mapping=aes(x="x", y="y", xend="xend", yend="yend"),
            colour="black",
            linewidth=0.4,
        )
        + scale_fill_manual(values=fills)
        + scale_x_continuous(limits=tuple(bounds["x"]), expand=(0.0, 0.0))
        + scale_y_continuous(limits=tuple(bounds["y"]), expand=(0.0, 0.0))
        + theme_void()
        + theme(**_no_legend())
    )


PLOTS = {
    11: plot_11,
    12: plot_12,
    131: plot_131,
    15: plot_15,
    16: plot_16,
    80: plot_80,
    81: plot_81,
    82: plot_82,
    83: plot_83,
    132: plot_132,
    141: plot_141,
    144: plot_144,
}


# ---------------------------------------------------------------------------
# 命令行：IR 预算 / 蜂群几何断言 / 给 R 产线导出 CSV
# ---------------------------------------------------------------------------


def _swarm_overlap_failures() -> list[str]:
    """「任两点中心距 ≥ 2×半径 − 0.05 pt」断言。"""
    failures: list[str] = []
    radius_pt = SWARM_RADIUS_PT
    cases = (
        (15, DATA["15-point"], PAGE_PT[0] / 4.0, PAGE_PT[1] / 10.0),
        (16, DATA["16-point"], PAGE_PT[0] / 3.0, PAGE_PT[1] / 10.0),
    )
    for row, frame, x_per_unit, y_per_unit in cases:
        groups = list(dict.fromkeys(frame["group"]))
        for name in groups:
            chosen = [
                (x * x_per_unit, y * y_per_unit)
                for x, y, group in zip(frame["x"], frame["y"], frame["group"], strict=True)
                if group == name
            ]
            for first in range(len(chosen)):
                for second in range(first + 1, len(chosen)):
                    distance = math.dist(chosen[first], chosen[second])
                    if distance < 2.0 * radius_pt - 0.05:
                        failures.append(
                            f"行 {row} · {name}: 第 {first}/{second} 点中心距 "
                            f"{distance:.3f} pt < {2.0 * radius_pt - 0.05:.3f} pt"
                        )
    return failures


def emit_data(directory: Path) -> int:
    """把每层几何写成 CSV（R 侧读同一份数据，保证参考图与示例同源）。"""
    directory.mkdir(parents=True, exist_ok=True)
    written = 0
    for stem, frame in DATA.items():
        if stem.endswith("-bounds"):
            path = directory / f"{stem}.csv"
            with path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(["xlo", "xhi", "ylo", "yhi"])
                writer.writerow([repr(float(v)) for v in (*frame["x"], *frame["y"])])
            written += 1
            continue
        path = directory / f"{stem}.csv"
        columns = list(frame)
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(columns)
            for index in range(len(frame[columns[0]])):
                writer.writerow(
                    [
                        repr(float(frame[column][index]))
                        if not isinstance(frame[column][index], str)
                        else frame[column][index]
                        for column in columns
                    ]
                )
        written += 1
    print(f"wrote {written} CSV files to {directory}")
    return 0


def check() -> int:
    problems: list[str] = []
    for row in ROWS:
        scene = build_scene({"plot": PLOTS[row](), "size": list(SIZE)})
        size = len(encode(scene))
        limit = 512 * 1024
        print(f"row {row:>3}  IR {size:>7} B")
        if size > limit:
            problems.append(f"行 {row}: IR {size} B > {limit} B（docs/notes 的示例 IR 预算）")
    problems.extend(_swarm_overlap_failures())
    if problems:
        for problem in problems:
            print(f"FAIL {problem}", file=sys.stderr)
        return 1
    print("ok: 12 例 IR 均在 512 KiB 内；蜂群两例满足中心距 ≥ 2×半径 − 0.05 pt")
    return 0


def render(directory: Path) -> int:
    """把 12 例的 IR 落到 `directory`（仅用于本地体检，不入库）。"""
    from ggskia import device_for

    directory.mkdir(parents=True, exist_ok=True)
    for row in ROWS:
        scene = build_scene({"plot": PLOTS[row](), "size": list(SIZE)})
        payload = encode(scene)
        scene_path = directory / f"row-{row}.ggir.cbor"
        scene_path.write_bytes(payload)
        device = device_for("svg")
        svg_path = directory / f"row-{row}.svg"
        device.render(scene, svg_path)
        print(f"row {row:>3}  {len(payload):>7} B IR → {svg_path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--emit-data", type=Path, default=None, metavar="DIR")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--out", type=Path, default=Path(".pixi/sil1209"), metavar="DIR")
    options = parser.parse_args(argv)
    if options.emit_data is not None:
        return emit_data(options.emit_data)
    if options.check:
        return check()
    return render(options.out)


if __name__ == "__main__":
    raise SystemExit(main())
