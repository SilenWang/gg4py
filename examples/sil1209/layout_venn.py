"""SIL-1215 · B2-VENN：5 例集合交集布局（行 106 / 119 / 126 / 129 / 147）。

计划 §5.1 的 5 个例子，全部由 `ggcore.layout.venn` 的布局表 + 现有
`geom_polygon` / `geom_rect` / `geom_point` / `geom_segment` / `geom_text` 画出，
不新增内核 API、不改 IR / 渲染器：

| 行号 | 函数 | 图形 | 参考实现 |
| ---: | --- | --- | --- |
| 106 | `plot_106()` | UpSet plot（4 集合） | R Graph Gallery · UpSetR |
| 119 | `plot_119()` | UpSet plot（7 集合，> 6 组） | SRplot · UpSetR |
| 126 | `plot_126()` | 比例 Venn 图（3 集合圆） | SRplot · VennDiagram / eulerr |
| 129 | `plot_129()` | 花瓣图（8 个样本 + core） | SRplot · plotrix |
| 147 | `plot_147()` | Chow-Ruskey 矩形划分（4 集合） | SRplot |

数据都是**确定性的**合成元素集合：`_sets_from_regions()` 按「每个交集组合有多少
元素」铺出元素 id，这样布局算出来的计数与输入逐位可核对（`--check` 就是干这个）。
参考图口径：`r-VennDiagram` 1.8.2 / `r-UpSetR` 1.4.1 已解进
`refs-ext-layout-venn` / `refs-ext-layout-upset`，但两套包的几何不是面积比例
（UpSetR 自己的柱位、VennDiagram 的 Euler 近似），像素参考不可比，5 例保持
T3：几何 / 面积 / 计数夹具 + 双渲染器门槛 + 人工视觉签收（
`docs/notes/layout.md` §5.8 / §8.3）。

命令：

```
pixi run examples:sil1209:venn          # 逐例出 SVG / PNG 到 out/，打印布局指标
pixi run examples:sil1209:venn:check   # 计数一致 / 面积误差 / IR ≤ 512 KiB 断言
```
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

import numpy as np

from gg4py import (
    aes,
    coord_fixed,
    geom_point,
    geom_polygon,
    geom_rect,
    geom_segment,
    geom_text,
    ggplot,
    ggsave,
    labs,
    scale_fill_manual,
    scale_x_continuous,
    scale_y_continuous,
    theme_void,
)
from ggcore.ir import encode
from ggcore.layout import LayoutResult, column_table
from ggcore.layout.venn import (
    chow_ruskey_layout,
    flower_layout,
    upset_layout,
    venn_layout,
)
from ggcore.plotspec import build_scene
from ggcore.theme import element_text, rel, theme

SIZE_IN = (4.4, 3.6)
IR_BUDGET = 512 * 1024
PALETTE = [
    "#4C78A8",
    "#F58518",
    "#54A24B",
    "#E45756",
    "#72B7B2",
    "#B279A2",
    "#FF9DA6",
    "#9D755D",
]

#: 5 例的行号 → 产物名。
SLUGS = {
    106: "layout-upset-4sets",
    119: "layout-upset-7sets",
    126: "layout-venn-3sets",
    129: "layout-flower",
    147: "layout-chow-ruskey",
}
ROWS = (106, 119, 126, 129, 147)


# ---------------------------------------------------------------------------
# 数据：按交集组合铺元素
# ---------------------------------------------------------------------------


def _sets_from_regions(names: tuple[str, ...], regions: dict[int, int]) -> dict[str, list[str]]:
    """``{掩码: 计数}`` → ``{集合名: 元素 id}``（同一元素出现在掩码里的每个集合）。"""
    members: dict[str, list[str]] = {name: [] for name in names}
    for mask, count in regions.items():
        for index in range(int(count)):
            item = f"g{mask}-{index}"
            for bit, name in enumerate(names):
                if mask >> bit & 1:
                    members[name].append(item)
    return members


#: 行 106 · UpSetR 的 `movies` 风格：4 个类型集合，交集频次不等。
UP_SET_4: dict[int, int] = {
    0b0001: 120,
    0b0010: 90,
    0b0100: 60,
    0b1000: 40,
    0b0011: 55,
    0b0101: 35,
    0b0110: 30,
    0b0111: 25,
    0b1001: 12,
    0b1010: 8,
    0b1011: 6,
    0b1100: 5,
    0b1111: 18,
}

#: 行 119 · SRplot「more than 6 data sets」：7 个癌种集合，共享一个小核心。
UP_SET_7: dict[int, int] = {
    0b0000001: 36,
    0b0000010: 31,
    0b0000100: 27,
    0b0001000: 24,
    0b0010000: 21,
    0b0100000: 18,
    0b1000000: 15,
    0b0000011: 9,
    0b0000110: 8,
    0b0001100: 7,
    0b0011000: 6,
    0b0110000: 5,
    0b1100000: 4,
    0b0001001: 3,
    0b0010001: 2,
    0b0100001: 2,
    0b1111111: 11,
}

#: 行 126 · 3 集合比例 Venn：计数取自一组可实现的圆排布（面积误差 ≤1%）。
VENN_3: dict[int, int] = {
    0b001: 722,
    0b010: 722,
    0b011: 140,
    0b100: 572,
    0b101: 290,
    0b110: 290,
    0b111: 263,
}

#: 行 147 · SRplot ChowRuskey 示例的 15 个区域（含 0，对应图上画不出的空交集）。
CHOW_4: dict[int, int] = {
    0b0001: 500,
    0b0010: 188,
    0b0100: 31,
    0b1000: 189,
    0b0011: 146,
    0b0101: 18,
    0b1001: 31,
    0b0110: 1,
    0b1010: 2,
    0b1100: 2,
    0b0111: 0,
    0b1011: 2,
    0b1101: 0,
    0b1110: 0,
    0b1111: 304,
}

#: 行 129 · SRplot flower plot 风格：8 个样本，核心 58 个共有元素。
FLOWER_LABELS = ("S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8")
FLOWER_SIZES = (1300, 1180, 940, 880, 760, 640, 520, 410)
FLOWER_CORE = 58


def flower_sets() -> dict[str, list[str]]:
    """花瓣图数据：每个样本自有元素 + 所有样本共有的 core。"""
    core = [f"core-{index}" for index in range(FLOWER_CORE)]
    members: dict[str, list[str]] = {}
    for name, size in zip(FLOWER_LABELS, FLOWER_SIZES, strict=True):
        members[name] = list(core) + [f"{name}-{index}" for index in range(size - FLOWER_CORE)]
    return members


def case_106() -> dict[str, list[str]]:
    return _sets_from_regions(("Action", "Comedy", "Drama", "Romance"), UP_SET_4)


def case_119() -> dict[str, list[str]]:
    return _sets_from_regions(("BRCA", "LUAD", "COAD", "PRAD", "HNSC", "LIHC", "KIRC"), UP_SET_7)


def case_126() -> dict[str, list[str]]:
    return _sets_from_regions(("DESeq", "RPKM", "FQ"), VENN_3)


def case_129() -> dict[str, list[str]]:
    return flower_sets()


def case_147() -> dict[str, list[str]]:
    return _sets_from_regions(("DESeq", "RPKM", "FQ", "TC"), CHOW_4)


# ---------------------------------------------------------------------------
# 画法
# ---------------------------------------------------------------------------


def _no_legend() -> dict[str, str]:
    return {"legend.position": "none"}


def _fills(result: LayoutResult, key: str) -> dict[str, str]:
    labels = result.layer("shapes").column("label").values.tolist()
    return {label: PALETTE[index % len(PALETTE)] for index, label in enumerate(labels)}


def _bounds(result: LayoutResult) -> dict[str, float]:
    table = result.table
    x = table.column("x").values
    y = table.column("y").values
    return {
        "xmin": float(np.min(x)),
        "xmax": float(np.max(x)),
        "ymin": float(np.min(y)),
        "ymax": float(np.max(y)),
    }


def _outline_plot(result: LayoutResult, title: str) -> ggplot:
    """圆 / 椭圆轮廓（半透明叠色）+ 区域计数 + 集合名。"""
    bounds = _bounds(result)
    pad_x = (bounds["xmax"] - bounds["xmin"]) * 0.08
    pad_y = (bounds["ymax"] - bounds["ymin"]) * 0.08
    fills = _fills(result, "label")
    shapes = result.layer("shapes")
    names = shapes.column("label").values.tolist()
    # 集合名放在每个圆 / 椭圆的外侧（沿「圆心 → 外」的方向再外推一点）。
    name_x: list[float] = []
    name_y: list[float] = []
    name_labels: list[str] = []
    for index, name in enumerate(names):
        if name == "core":
            continue
        cx = float(shapes.column("x").values[index])
        cy = float(shapes.column("y").values[index])
        a = float(shapes.column("a").values[index])
        b = float(shapes.column("b").values[index])
        theta = float(shapes.column("theta").values[index])
        norm = math.hypot(cx, cy)
        angle = math.atan2(cy, cx) if norm > 1e-9 else -math.pi / 2
        name_x.append(cx + (a + b) * 0.55 * math.cos(angle))
        name_y.append(cy + (a + b) * 0.55 * math.sin(angle))
        name_labels.append(name)
        del theta
    names_table = column_table(
        {
            "x": np.array(name_x, dtype=np.float64),
            "y": np.array(name_y, dtype=np.float64),
            "label": name_labels,
        }
    )
    plot = (
        ggplot(result.table, aes(x="x", y="y", group="group", fill="label"))
        + geom_polygon(alpha=0.45, colour="#333333", linewidth=0.6)
        + geom_text(
            data=result.layer("labels"),
            mapping=aes(x="x", y="y", label="label"),
            size=2.8,
            inherit_aes=False,
        )
        + geom_text(
            data=names_table,
            mapping=aes(x="x", y="y", label="label"),
            size=3.2,
            fontface="bold",
            inherit_aes=False,
        )
        + scale_fill_manual(values=fills)
        + scale_x_continuous(limits=(bounds["xmin"] - pad_x, bounds["xmax"] + pad_x))
        + scale_y_continuous(limits=(bounds["ymin"] - pad_y, bounds["ymax"] + pad_y))
        + coord_fixed()
        + theme_void()
        + theme(**_no_legend())
        + labs(title=title)
    )
    stems = result.layers.get("stems")
    if stems is not None:
        # 花瓣图只放大环半径，花瓣与中心圆之间会留缝；用细线把两者连起来。
        plot = plot + geom_segment(
            data=stems,
            mapping=aes(x="x", y="y", xend="xend", yend="yend"),
            colour="#8A8A8A",
            linewidth=0.7,
            inherit_aes=False,
        )
    return plot


def _chow_plot(result: LayoutResult, title: str) -> ggplot:
    """Chow-Ruskey：每个区域一个矩形，填色按区域编号，中心写计数。"""
    regions = result.layer("rectangles")
    labels = result.layer("labels")
    fills = {
        label: PALETTE[index % len(PALETTE)]
        for index, label in enumerate(regions.column("label").values.tolist())
    }
    bounds = _bounds(result)
    return (
        ggplot(result.table, aes(x="x", y="y", group="group", fill="label"))
        + geom_polygon(colour="#333333", linewidth=0.6, alpha=0.85)
        + geom_text(
            data=labels,
            mapping=aes(x="x", y="y", label="label"),
            size=2.2,
            colour="#111111",
            inherit_aes=False,
        )
        + scale_fill_manual(values=fills, name="region")
        + scale_x_continuous(limits=(bounds["xmin"], bounds["xmax"]))
        + scale_y_continuous(limits=(bounds["ymin"], bounds["ymax"]))
        + coord_fixed()
        + theme_void()
        + theme(
            **{
                "legend.position": "right",
                "legend.text": element_text(size=5.5),
                "legend.title": element_text(size=6.0),
                "legend.key.size": rel(0.55),
            }
        )
        + labs(title=title)
    )


def _upset_plot(result: LayoutResult, title: str) -> ggplot:
    """单面板 UpSet：上半是交集柱（柱高 = 频次），下半是集合 / 交集点阵。"""
    bars = result.table
    matrix = result.layer("matrix")
    segments = result.layer("segments")
    count = float(bars.column("count").values.max())
    sets = int(result.meta["sets"])
    row_gap = count * 0.42 / max(sets - 1, 1)
    offset = -count * 0.42 - count * 0.10
    filled = matrix.column("filled").values
    columns = matrix.names
    dot_table = column_table({name: matrix.column(name).values[filled] for name in columns})
    dot_y = dot_table.column("y").values * row_gap + offset
    dots = column_table(
        {
            "x": dot_table.column("x").values,
            "y": dot_y,
            "set": dot_table.column("set").values,
        }
    )
    seg = column_table(
        {
            "x": segments.column("x").values,
            "y": segments.column("y").values * row_gap + offset,
            "xend": segments.column("xend").values,
            "yend": segments.column("yend").values * row_gap + offset,
        }
    )
    names_table = result.layer("set_sizes")
    name_y = names_table.column("y").values * row_gap + offset
    names_draw = column_table(
        {"x": np.full(name_y.size, -0.95), "y": name_y, "label": names_table.column("label").values}
    )
    size_draw = column_table(
        {
            "x": np.full(name_y.size, -1.45),
            "y": name_y,
            "label": [str(int(value)) for value in names_table.column("count").values],
        }
    )
    n_cols = int(result.meta["columns"])
    return (
        ggplot()
        + geom_rect(
            data=bars,
            mapping=aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax"),
            fill="#4C78A8",
            colour="#2F4B66",
            linewidth=0.3,
            inherit_aes=False,
        )
        + geom_segment(
            data=seg,
            mapping=aes(x="x", y="y", xend="xend", yend="yend"),
            colour="#555555",
            linewidth=0.8,
            inherit_aes=False,
        )
        + geom_point(
            data=dots,
            mapping=aes(x="x", y="y"),
            size=2.6,
            colour="#111111",
            inherit_aes=False,
        )
        + geom_text(
            data=result.layer("labels"),
            mapping=aes(x="x", y="y", label="label"),
            size=2.4,
            vjust=-0.4,
            inherit_aes=False,
        )
        + geom_text(
            data=names_draw,
            mapping=aes(x="x", y="y", label="label"),
            size=2.7,
            hjust=1.0,
            inherit_aes=False,
        )
        + geom_text(
            data=size_draw,
            mapping=aes(x="x", y="y", label="label"),
            size=2.4,
            colour="#666666",
            hjust=1.0,
            inherit_aes=False,
        )
        + scale_x_continuous(limits=(-1.9, n_cols - 0.2))
        + scale_y_continuous(limits=(offset - row_gap * 0.9, count * 1.12))
        + theme_void()
        + theme(**_no_legend())
        + labs(title=title)
    )


# ---------------------------------------------------------------------------
# 5 个例子
# ---------------------------------------------------------------------------


def plot_106() -> ggplot:
    """行 106 · Upset plot（R Graph Gallery）：4 集合、13 个非空交集。"""
    return _upset_plot(upset_layout(case_106()), "Upset plot · 4 sets")


def plot_119() -> ggplot:
    """行 119 · upset plot for more than 6 data sets（SRplot）：7 集合。"""
    return _upset_plot(upset_layout(case_119()), "Upset plot · 7 sets")


def plot_126() -> ggplot:
    """行 126 · venn diagram（SRplot）：3 集合比例圆。"""
    return _outline_plot(venn_layout(case_126()), "Venn diagram · 3 sets")


def plot_129() -> ggplot:
    """行 129 · flower plot（SRplot）：8 个样本 + core 中心圆。"""
    result = flower_layout(case_129())
    return _outline_plot(result, "Flower plot · 8 samples")


def plot_147() -> ggplot:
    """行 147 · ChowRuskey venn diagram（SRplot）：4 集合矩形划分。"""
    return _chow_plot(chow_ruskey_layout(case_147()), "ChowRuskey venn · 4 sets")


PLOTS = {
    106: plot_106,
    119: plot_119,
    126: plot_126,
    129: plot_129,
    147: plot_147,
}


# ---------------------------------------------------------------------------
# 断言（T3 口径：计数 / 面积 / IR 预算）
# ---------------------------------------------------------------------------


def _membership_counts(members: dict[str, list[str]]) -> dict[str, int]:
    """独立的交集计数（不复用布局代码）：``"A&B" -> 数量``。"""
    names = list(members)
    codes: dict[str, int] = {}
    for bit, name in enumerate(names):
        for item in set(members[name]):
            codes[item] = codes.get(item, 0) | (1 << bit)
    out: dict[str, int] = {}
    for code in codes.values():
        label = "&".join(names[bit] for bit in range(len(names)) if code >> bit & 1)
        out[label] = out.get(label, 0) + 1
    return out


def _petal_overlap(result: LayoutResult, grid: int = 1200) -> tuple[list[float], float]:
    """花瓣两两重叠面积 / 花瓣总面积：``(相邻各对, 总重叠)``（网格积分）。"""
    shapes = result.layer("shapes")
    labels = shapes.column("label").values.tolist()
    petals = [index for index, label in enumerate(labels) if label != "core"]
    cx = np.array([shapes.column("x").values[index] for index in petals])
    cy = np.array([shapes.column("y").values[index] for index in petals])
    a = np.array([shapes.column("a").values[index] for index in petals])
    b = np.array([shapes.column("b").values[index] for index in petals])
    theta = np.array([shapes.column("theta").values[index] for index in petals])
    half = float(np.max(np.hypot(cx, cy) + np.maximum(a, b))) * 1.05
    axis = np.linspace(-half, half, grid)
    gx, gy = np.meshgrid(axis, axis)
    flat_x, flat_y = gx.ravel(), gy.ravel()
    inside = []
    for index in range(len(petals)):
        cos, sin = math.cos(theta[index]), math.sin(theta[index])
        u = ((flat_x - cx[index]) * cos + (flat_y - cy[index]) * sin) / a[index]
        v = (-(flat_x - cx[index]) * sin + (flat_y - cy[index]) * cos) / b[index]
        inside.append(u * u + v * v <= 1.0)
    step = 2.0 * half / (grid - 1)
    total = float(np.sum(math.pi * a * b))
    stacked = np.stack(inside)
    overlap = float(np.sum(stacked.sum(axis=0) > 1)) * step * step / total
    pairs: list[float] = []
    for index in range(len(petals)):
        other = (index + 1) % len(petals)
        both = inside[index] & inside[other]
        pairs.append(float(np.count_nonzero(both)) * step * step / total)
    return pairs, overlap


def _check_result(row: int, result: LayoutResult, members: dict[str, list[str]]) -> str | None:
    expected = _membership_counts(members)
    got = dict(
        zip(
            result.regions.column("label").values.tolist(),
            result.regions.column("count").values.tolist(),
            strict=True,
        )
    )
    if row == 129:  # 花瓣图的区域名是 core + 样本名，不是交集组合
        core = "&".join(FLOWER_LABELS)
        if got.get("core") != expected[core]:
            raise AssertionError(f"行 {row}: core 计数 {got.get('core')} != {expected[core]}")
        for name in FLOWER_LABELS:
            if got.get(name) != len(set(members[name])):
                raise AssertionError(f"行 {row}: 花瓣 {name!r} 计数与集合大小不一致")
        expected = {
            "core": expected[core],
            **{name: len(set(members[name])) for name in FLOWER_LABELS},
        }
    for label, count in expected.items():
        if got.get(label) != count:
            raise AssertionError(f"行 {row}: 区域 {label!r} 计数 {got.get(label)} != {count}")
    if row in (126, 147):
        error = result.meta.get("max_region_error", 0.0)
        if error > 0.01:
            raise AssertionError(f"行 {row}: 区域面积误差 {error:.3%} > 1%")
    if row in (106, 119):
        bars = result.table
        height = bars.column("ymax").values - bars.column("ymin").values
        if not np.array_equal(height, bars.column("count").values.astype(np.float64)):
            raise AssertionError(f"行 {row}: UpSet 柱高与交集频次不严格相等")
    note = None
    if row == 129:
        total = sum(FLOWER_SIZES)
        if int(result.regions.column("count").values[0]) != FLOWER_CORE:
            raise AssertionError(f"行 {row}: core 计数不对")
        if abs(float(result.regions.column("count").values[1:].sum()) - total) > 1e-9:
            raise AssertionError(f"行 {row}: 花瓣计数和 != 样本总数")
        if result.meta["ring_scale"] <= 1.0:
            raise AssertionError(f"行 {row}: 8 片示例没有触发环放大（ring_scale=1）")
        counts = result.regions.column("count").values
        areas = result.regions.column("area").values
        nonzero = counts > 0
        ratio_error = float(np.max(np.abs(areas[nonzero] - counts[nonzero]) / counts[nonzero]))
        if ratio_error > 1e-9:
            raise AssertionError(f"行 {row}: 区域面积不再 ∝ 计数（相对误差 {ratio_error:.2e}）")
        pairs, overlap = _petal_overlap(result)
        if max(pairs) > 0.005 or overlap > 0.005:
            raise AssertionError(
                f"行 {row}: 相邻花瓣重叠 {max(pairs):.3%} / 总 {overlap:.3%} 超过 0.5%"
            )
        note = (
            f"129 重叠实测：ring_scale={result.meta['ring_scale']:.4f}，"
            f"相邻 8 对 "
            + " ".join(f"{value:.4%}" for value in pairs)
            + f"，总重叠 {overlap:.4%}（阈值 0.5%），面积∝计数误差 {ratio_error:.1e}"
        )
    return note


def _ir_size(plot: ggplot) -> int:
    scene = build_scene({"plot": plot, "size": list(SIZE_IN)})
    return len(encode(scene))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SIL-1215 · B2-VENN 5 例")
    parser.add_argument("--check", action="store_true", help="跑 T3 断言（不出图）")
    args = parser.parse_args(argv)

    members = {
        106: case_106(),
        119: case_119(),
        126: case_126(),
        129: case_129(),
        147: case_147(),
    }
    results = {
        106: upset_layout(members[106]),
        119: upset_layout(members[119]),
        126: venn_layout(members[126]),
        129: flower_layout(members[129]),
        147: chow_ruskey_layout(members[147]),
    }
    notes = []
    for row in ROWS:
        note = _check_result(row, results[row], members[row])
        if note:
            notes.append(note)

    out = Path(__file__).resolve().parent / "out"
    failures = 0
    for row in ROWS:
        figure = PLOTS[row]()
        size = _ir_size(figure)
        meta = results[row].meta
        if args.check:
            for note in notes:
                print(note)
            notes = []
        print(
            f"行 {row}: kind={results[row].kind} 区域={results[row].regions.nrows} "
            f"IR={size / 1024:.1f} KiB max_region_error={meta.get('max_region_error', 0.0):.3%}"
        )
        if size > IR_BUDGET:
            print(f"  !! 行 {row}: 单图 IR {size} > {IR_BUDGET} 字节", file=sys.stderr)
            failures += 1
        if args.check:
            continue
        out.mkdir(parents=True, exist_ok=True)
        slug = SLUGS[row]
        ggsave(figure, out / f"{row:03d}-{slug}.svg", width=SIZE_IN[0], height=SIZE_IN[1])
        ggsave(figure, out / f"{row:03d}-{slug}.png", width=SIZE_IN[0], height=SIZE_IN[1])
    if failures:
        return 1
    if args.check:
        print("T3 断言全过：5 例计数一致、面积误差 ≤1%、UpSet 柱高严格相等、IR ≤ 512 KiB")
    else:
        print(f"wrote {len(ROWS)} 例 × 2 种格式到 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
