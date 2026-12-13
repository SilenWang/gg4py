"""共享夹具：R `datasets::mtcars` / `ggplot2::mpg` 的列。

上游快照的复刻图大量用这两份数据集。整份数据已经逐值内联在若干历史 case 的
`plot.py` 里；这里按文件路径读回那几份 DATA，避免在十几个新 case 里再抄一遍
234 行 / 32 行（口径仍是 R 4.5.3 的 `datasets::mtcars` 与 `ggplot2::mpg`）。

只给 case 资产用；`ggio` / `ggcore` 的公开 API 不依赖它。
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load(relative: str):
    path = ROOT / relative
    spec = importlib.util.spec_from_file_location(f"case_fixture_{abs(hash(path))}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


#: `mtcars` 全量列（mpg / cyl / disp / hp / drat / wt / qsec / vs / am / gear / carb）。
mtcars = _load("docs/cases/upstream-guide-axis-thick-axis-lines/plot.py").DATA
#: `ggplot2::mpg` 的 class / cty / hwy / displ 四列（`class` 在 4.0.3 里是 character）。
_mpg = _load("docs/cases/upstream-coord-transform-basic/plot.py").DATA
mpg = {"class": _mpg["cls"], "cty": _mpg["cty"], "hwy": _mpg["hwy"], "displ": _mpg["displ"]}

#: `ggplot2::mpg` 的 manufacturer / model / hwy 三列，外加 R 的
#: `levels(reorder(model, hwy))`（38 个水平，均值升序）。
#: 由 `pixi run -e refs Rscript` 逐值导出，见 `tools/upstream/fixtures/mpg_models.json`。
_models = json.loads(
    (ROOT / "tools" / "upstream" / "fixtures" / "mpg_models.json").read_text(encoding="utf-8")
)
mpg_models = {name: _models[name] for name in ("manufacturer", "model", "hwy")}
mpg_model_levels = _models["model_levels"]


def factor_column(values, levels):
    """`factor(values, levels = levels)`：categorical 列（缓冲是 levels 下标）。

    上游快照里大量用 `reorder(x, y)` 定轴序；R 的 `reorder()` 只改 factor 的
    **levels**，不改标度的 limits——`facet_grid(scales = "free", space = "free")`
    因此仍逐面板收缩范围。写成 `scale_*_discrete(limits = …)` 会把每个面板都钉到
    全量水平，`space = "free"` 就失效了（SIL-817）。
    """
    import numpy as np

    from ggcore.data import Column

    index = {level: position for position, level in enumerate(levels)}
    codes = np.asarray([index[value] for value in values], dtype=np.int32)
    return Column("categorical", codes, levels=tuple(levels))


def replace_column(table, name, column):
    """换掉 `ColumnTable` 里的一列（其余列原样保留）。"""
    from ggcore.data import ColumnTable

    return ColumnTable(
        [(item, column if item == name else table.column(item)) for item in table.names]
    )


# --- SIL-1211 · sil1209 12 例等价 geom 的几何夹具 ------------------------------
#
# 12 条 `docs/cases/sil1209-eq-*` 的 plot.py 都要在 Pyodide 门禁里跑，而门禁的
# 挂载树只有 `src/ggcore`、`src/ggio`、`docs/cases/<case>/plot.py` 与本文件，
# 没有 `examples/`。所以「山脊 / 蜂群 / 华夫 / 云雨 / 半小提琴」的纯几何函数
# 放在这里，case 自带数据与图层。全部是函数定义，模块导入时不跑几何；每条
# case 只算自己那一份（比之前 import `examples.sil1209.eq_geoms` 触发全部 12
# 份几何更省）。

SIL1209_PALETTE = ["#4C78A8", "#F58518", "#54A24B", "#E45756", "#72B7B2", "#B279A2", "#FF9DA6"]
SIL1209_SEQ_BLUES = ["#08306B", "#2171B5", "#4292C6", "#6BAED6", "#9ECAE1", "#C6DBEF"]


def sil1209_normal(n: int, mu: float, sd: float) -> list[float]:
    """确定性的正态分位点样本（无随机数，跨平台一致）。"""
    import statistics

    dist = statistics.NormalDist()
    return [mu + sd * dist.inv_cdf((index + 0.5) / n) for index in range(n)]


def sil1209_palette_for(keys) -> dict[str, str]:
    """按给定顺序发色；超过调色板长度时循环（与参考图产线同规则）。"""
    ordered = list(keys)
    return {key: SIL1209_PALETTE[index % len(SIL1209_PALETTE)] for index, key in enumerate(ordered)}


def _sil1209_linspace(low: float, high: float, count: int) -> list[float]:
    if count <= 1:
        return [low]
    step = (high - low) / (count - 1)
    return [low + step * index for index in range(count)]


def _sil1209_kde(samples: list[float], grid: list[float], bandwidth: float) -> list[float]:
    """高斯核密度（固定带宽）。"""
    import math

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


def _sil1209_quantile(sorted_values: list[float], probability: float) -> float:
    """R `quantile(type = 7)` 的线性插值口径。"""
    import math

    count = len(sorted_values)
    position = (count - 1) * probability
    low = math.floor(position)
    high = min(low + 1, count - 1)
    fraction = position - low
    return sorted_values[low] + fraction * (sorted_values[high] - sorted_values[low])


def sil1209_ridge(
    groups: dict[str, list[float]],
    *,
    spacing: float,
    peak: float,
    grid_count: int = 96,
    bandwidth_scale: float = 0.9,
    base_offsets: dict[str, float] | None = None,
):
    """每组密度多边形（正向密度 + 反向基线），按组加 y 偏移。"""
    import statistics

    low = min(min(values) for values in groups.values()) - 0.35
    high = max(max(values) for values in groups.values()) + 0.35
    grid = _sil1209_linspace(low, high, grid_count)
    rows: dict[str, list] = {"x": [], "y": [], "group": []}
    for index, (name, values) in enumerate(groups.items()):
        bandwidth = max(0.18, bandwidth_scale * statistics.pstdev(values))
        density = _sil1209_kde(values, grid, bandwidth)
        top = max(density)
        base = (base_offsets or {}).get(name, index * spacing)
        for point, value in zip(grid, density, strict=True):
            rows["x"].append(point)
            rows["y"].append(base + value / top * peak)
            rows["group"].append(name)
        for point in reversed(grid):
            rows["x"].append(point)
            rows["y"].append(base)
            rows["group"].append(name)
    y_low = min(rows["y"]) - 0.12
    y_high = max(rows["y"]) + 0.12
    # 端点留 1e-9：linspace 的最后一个点可能比 bounds 高 1 ulp，被 scale 当越界删掉。
    return rows, (low - 1e-9, high + 1e-9), (y_low, y_high)


def sil1209_swarm(
    values: list[float],
    center: float,
    *,
    x_per_unit: float = 72.0,
    y_per_unit: float = 21.6,
    radius_pt: float = 1.6 / 2.0 * 72.0 / 25.4,
) -> list[float]:
    """确定性蜂群列偏移：按值排序贪心占位，保证任两点中心距 ≥ 2×半径。"""
    import math

    step = 3.0 * radius_pt
    order = sorted(range(len(values)), key=lambda index: (values[index], index))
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


def sil1209_largest_remainder(counts: dict[str, float], total: int) -> dict[str, int]:
    """最大余数法取整：先 floor，再按余数从大到小补到 `total`。"""
    import math

    names = list(counts)
    raw = {name: counts[name] * total / sum(counts.values()) for name in names}
    base = {name: math.floor(raw[name]) for name in names}
    missing = total - sum(base.values())
    order = sorted(names, key=lambda name: (-(raw[name] - base[name]), names.index(name)))
    for name in order[:missing]:
        base[name] += 1
    return base


def sil1209_waffle(counts: dict[str, float], side: int):
    """华夫网格：按行从上到下、每行从左到右填 tile；返回（tile, 组边界线）。"""
    per_category = sil1209_largest_remainder(counts, side * side)
    rows: dict[str, list] = {"x": [], "y": [], "fill": []}
    index = 0
    for name in counts:
        for _ in range(per_category[name]):
            row, column = divmod(index, side)
            rows["x"].append(column + 0.5)
            rows["y"].append(side - row - 0.5)
            rows["fill"].append(name)
            index += 1
    boundaries = []
    index = 0
    for name in counts:
        index += per_category[name]
        if index % side == 0 and index < side * side:
            y = side - index // side
            boundaries.append((0.0, y, float(side), y))
    return rows, boundaries


def _sil1209_offsets(count: int, width: float = 0.16) -> list[float]:
    """黄金比低差异序列：无随机数，点不叠在一起。"""
    golden = 0.6180339887498949
    return [((index * golden) % 1.0 - 0.5) * 2.0 * width for index in range(count)]


def sil1209_raincloud(groups: dict[str, list[float]]) -> dict[str, dict[str, list]]:
    """半小提琴（左）+ 箱线 + 确定性抖动点（右）。"""
    import statistics

    low = min(min(values) for values in groups.values()) - 0.35
    high = max(max(values) for values in groups.values()) + 0.35
    polygon: dict[str, list] = {"x": [], "y": [], "group": []}
    walls: dict[str, list] = {"xmin": [], "xmax": [], "ymin": [], "ymax": [], "group": []}
    segments: dict[str, list] = {"x": [], "y": [], "xend": [], "yend": []}
    points: dict[str, list] = {"x": [], "y": [], "group": []}
    for index, (name, values) in enumerate(groups.items()):
        center = float(index + 1)
        ordered = sorted(values)
        bandwidth = max(0.16, 0.55 * statistics.pstdev(values))
        grid = _sil1209_linspace(ordered[0] - 0.08, ordered[-1] + 0.08, 64)
        density = _sil1209_kde(ordered, grid, bandwidth)
        top = max(density)
        for point, value in zip(grid, density, strict=True):
            polygon["x"].append(center - 0.36 * value / top)
            polygon["y"].append(point)
            polygon["group"].append(name)
        for point in reversed(grid):
            polygon["x"].append(center)
            polygon["y"].append(point)
            polygon["group"].append(name)
        first = _sil1209_quantile(ordered, 0.25)
        middle = _sil1209_quantile(ordered, 0.5)
        third = _sil1209_quantile(ordered, 0.75)
        walls["xmin"].append(center + 0.02)
        walls["xmax"].append(center + 0.12)
        walls["ymin"].append(first)
        walls["ymax"].append(third)
        walls["group"].append(name)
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
        for offset, value in zip(_sil1209_offsets(len(ordered)), ordered, strict=True):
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


def sil1209_half_violin(groups: dict[str, list[float]]) -> dict[str, dict[str, list]]:
    """右半密度多边形 + 中轴箱线。"""
    import statistics

    low = min(min(values) for values in groups.values()) - 0.35
    high = max(max(values) for values in groups.values()) + 0.35
    polygon: dict[str, list] = {"x": [], "y": [], "group": []}
    walls: dict[str, list] = {"xmin": [], "xmax": [], "ymin": [], "ymax": [], "group": []}
    segments: dict[str, list] = {"x": [], "y": [], "xend": [], "yend": []}
    for index, (name, values) in enumerate(groups.items()):
        center = float(index + 1)
        ordered = sorted(values)
        bandwidth = max(0.16, 0.55 * statistics.pstdev(values))
        grid = _sil1209_linspace(ordered[0] - 0.08, ordered[-1] + 0.08, 64)
        density = _sil1209_kde(ordered, grid, bandwidth)
        top = max(density)
        for point, value in zip(grid, density, strict=True):
            polygon["x"].append(center + 0.36 * value / top)
            polygon["y"].append(point)
            polygon["group"].append(name)
        for point in reversed(grid):
            polygon["x"].append(center)
            polygon["y"].append(point)
            polygon["group"].append(name)
        first = _sil1209_quantile(ordered, 0.25)
        middle = _sil1209_quantile(ordered, 0.5)
        third = _sil1209_quantile(ordered, 0.75)
        walls["xmin"].append(center - 0.06)
        walls["xmax"].append(center + 0.06)
        walls["ymin"].append(first)
        walls["ymax"].append(third)
        walls["group"].append(name)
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
