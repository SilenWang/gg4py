"""SIL-1217 · B2-TREEMAP：5 例矩形树图（行 101 / 102 / 103 / 104 / 134）。

行 104 是 SIL-1227（``B3-INTERACTIVE``）的静态首帧：源站 ``Interactive Treemap
in R``（R Graph Gallery #237，``treemap`` + ``d3treeR``）是一张 d3 交互图，
**交互本身不在本轮范围**；这里只取它的数据、Set2 配色与 group → subgroup 两层
嵌套，用同一套 ``treemapify()`` 布局画成静态首帧。

布局在 ``src/ggcore/layout/treemap.py``（纯 numpy，口径对齐 R ``treemapify``），
本文件只负责把 ``ColumnTable`` 交给现有的 ``geom_rect`` + ``geom_text`` 画出来，
**不改内核、不新增 geom、不改注册表**。

| 行号 | 函数 | 图形 | 布局 |
| ---: | --- | --- | --- |
| 101 | ``plot_101()`` | 最基础的矩形树图（单层） | squarified，8 个 tile |
| 102 | ``plot_102()`` | 带分组的矩形树图（两级嵌套） | squarified + ``subgroup="continent"`` |
| 103 | ``plot_103()`` | 自定义配色 / 起始角 / 数值标签 | squarified + ``start="topright"`` |
| 104 | ``plot_104()`` | 交互示例的静态首帧 | squarified + ``subgroup="group"`` |
| 134 | ``plot_134()`` | SRplot 风格：区域 → 条目两级 + 数值 | squarified 两级嵌套 |

命令：

```
pixi run examples:sil1209:treemap                # 逐例写 out/<行号>-<slug>.{svg,png}
pixi run examples:sil1209:treemap:check          # 几何 / 面积 / 不重叠 / IR 预算断言
pixi run examples:sil1209:treemap -- --emit-data .pixi/sil1209-data
```

参考图口径：``refs-ext-layout-treemapify``（treemapify 2.5.6）已解出，4 例的
tile 坐标对拍 ``max|Δ| ≤ 8.9e-16`` 是 **T3 补证**（不构成 T2，见 `docs/notes/layout.md` §8.3）；
参考 PNG 的像素腿 6.4–7.3%（103 因 R 侧裁切 48%），**没有过 2% 也不放宽**。
复跑：``pixi run examples:sil1209:t2-refs``；双渲染器：``pixi run examples:parity``。
"""

from __future__ import annotations

import argparse
import csv
import sys
import tempfile
from pathlib import Path

import numpy as np

from ggcore.data import Column
from ggcore.ir import encode
from ggcore.layout import assemble_table
from ggcore.layout.treemap import treemapify
from ggcore.plot import (
    aes,
    coord_fixed,
    geom_rect,
    geom_text,
    ggplot,
    labs,
    scale_fill_manual,
    scale_x_continuous,
    scale_y_continuous,
    theme_void,
)
from ggcore.plotspec import build_scene
from ggcore.theme import theme
from ggio.frame import to_column_table

SIZE_IN = (4.0, 4.0)
ROWS = (101, 102, 103, 104, 134)
IR_LIMIT = 512 * 1024
#: 验收门槛：面积误差 ≤ 0.5%（计划 §5.3）。
AREA_TOL = 0.005

SLUGS = {
    101: "treemap-basic",
    102: "treemap-subgroups",
    103: "treemap-custom",
    104: "treemap-interactive",
    134: "treemap-srplot",
}

#: G20 口径的迷你数据集（国家 / 大洲 / GDP，单位：万亿美元）。
G20 = {
    "country": [
        "China",
        "United States",
        "Japan",
        "Germany",
        "India",
        "United Kingdom",
        "France",
        "Brazil",
    ],
    "continent": [
        "Asia",
        "North America",
        "Asia",
        "Europe",
        "Asia",
        "Europe",
        "Europe",
        "South America",
    ],
    "gdp": [19.9, 19.4, 5.1, 4.5, 3.5, 3.3, 3.0, 2.1],
}

DATA: dict[int, dict[str, list[object]]] = {
    101: G20,
    102: G20,
    103: {
        "sector": ["Energy", "Industry", "Transport", "Buildings", "Agriculture", "Other"],
        "share": [31.0, 24.0, 18.0, 12.0, 9.0, 6.0],
    },
    # 行 104：R Graph Gallery #237 的数据原样搬过来（group-1 四个、group-2 两个、
    # group-3 三个 subgroup，值 13/5/22/12/11/7/3/1/23）。源站的 subgroup 编号
    # 在每组里重新开始，所以「subgroup-1」会重复出现——分组键是 (group, subgroup)。
    104: {
        "group": ["group-1"] * 4 + ["group-2"] * 2 + ["group-3"] * 3,
        "subgroup": [f"subgroup-{index}" for index in (1, 2, 3, 4, 1, 2, 1, 2, 3)],
        "value": [13.0, 5.0, 22.0, 12.0, 11.0, 7.0, 3.0, 1.0, 23.0],
    },
    134: {
        "region": ["North", "North", "North", "South", "South", "East", "East", "West"],
        "item": ["N-1", "N-2", "N-3", "S-1", "S-2", "E-1", "E-2", "W-1"],
        "value": [18.0, 11.0, 7.0, 14.0, 6.0, 12.0, 8.0, 5.0],
    },
}

PALETTES: dict[int, dict[str, str]] = {
    101: {
        "Asia": "#4e79a7",
        "North America": "#f28e2b",
        "Europe": "#59a14f",
        "South America": "#e15759",
    },
    102: {
        "Asia": "#4e79a7",
        "North America": "#f28e2b",
        "Europe": "#59a14f",
        "South America": "#e15759",
    },
    103: {
        "Energy": "#264653",
        "Industry": "#2a9d8f",
        "Transport": "#e9c46a",
        "Buildings": "#f4a261",
        "Agriculture": "#e76f51",
        "Other": "#8d99ae",
    },
    134: {
        "North": "#5b8ff9",
        "South": "#5ad8a6",
        "East": "#f6bd16",
        "West": "#e8684a",
    },
    # 行 104：源站 ``palette = "Set2"`` + ``type = "index"``。组色是 Set2 的三个
    # 基色（#66C2A5 / #FC8D62 / #8DA0CB），组内色阶是 ``treemap`` 从基色派生的
    # 子树色；9 个值原样取自 d3tree2 导出的 JSON（不是重新插值猜的）。键是
    # ``group/subgroup``：subgroup 编号跨组重复，只有拼上组名才能唯一映射。
    104: {
        "group-1/subgroup-1": "#4baf7f",
        "group-1/subgroup-2": "#4baf8a",
        "group-1/subgroup-3": "#4baf95",
        "group-1/subgroup-4": "#4bafa0",
        "group-2/subgroup-1": "#e34f3c",
        "group-2/subgroup-2": "#e3873c",
        "group-3/subgroup-1": "#7493b7",
        "group-3/subgroup-2": "#7488b7",
        "group-3/subgroup-3": "#747db7",
    },
}


# ---------------------------------------------------------------------------
# 布局：5 例各自返回一张 ColumnTable
# ---------------------------------------------------------------------------


def layout_101():
    return treemapify(to_column_table(DATA[101]), "gdp")


def layout_102():
    return treemapify(to_column_table(DATA[102]), "gdp", subgroup="continent")


def layout_103():
    return treemapify(to_column_table(DATA[103]), "share", start="topright", layout="scol")


def layout_134():
    return treemapify(to_column_table(DATA[134]), "value", subgroup="region")


def layout_104():
    """静态首帧：group → subgroup 两层。

    源站的 subgroup 编号在每组里重新开始，所以额外拼一列
    ``tile = "group/subgroup"`` 当配色键（数据列本身不动）。
    """
    data = DATA[104]
    frame = to_column_table(
        {
            **data,
            "tile": [
                f"{group}/{subgroup}"
                for group, subgroup in zip(data["group"], data["subgroup"], strict=True)
            ],
        }
    )
    return treemapify(frame, "value", subgroup="group")


LAYOUTS = {
    101: layout_101,
    102: layout_102,
    103: layout_103,
    104: layout_104,
    134: layout_134,
}


# ---------------------------------------------------------------------------
# 绘图
# ---------------------------------------------------------------------------


def _decorated(
    result,
    fill: str,
    label: str,
    value: str | None = None,
    *,
    min_side: float | None = None,
):
    """在布局表上补中心点与标签列；不改变 rects 本身。

    ``min_side`` 非空时只保留短边 ≥ 该值（npc 单位）的行——行 104 用它把
    放不下字的 tile 从**文字层**里剔掉（tile 本身仍照常画），免得标签越界。
    """
    xmin = result.column("xmin").values
    xmax = result.column("xmax").values
    ymin = result.column("ymin").values
    ymax = result.column("ymax").values
    columns = {name: result.column(name) for name in result.names}
    columns["cx"] = (xmin + xmax) / 2.0
    columns["cy"] = (ymin + ymax) / 2.0
    columns["fill_key"] = result.column(fill)
    if value is None:
        columns["lab"] = result.column(label)
    else:
        columns["lab"] = [
            f"{name}\n{amount:g}"
            for name, amount in zip(
                result.column(label).values.tolist(),
                result.column(value).values.tolist(),
                strict=True,
            )
        ]
    if min_side is not None:
        keep = np.minimum(xmax - xmin, ymax - ymin) >= min_side
        if not keep.all():
            for name, column in columns.items():
                if isinstance(column, Column):
                    columns[name] = Column(
                        column.kind,
                        column.values[keep],
                        levels=column.levels,
                        na_mask=column.na_mask[keep],
                    )
                else:
                    columns[name] = np.asarray(column)[keep]
    return assemble_table(columns)


def _corner_labels(groups):
    """把分组包围盒收缩成左上角锚点：嵌套关系的文字标注用。"""
    xmin = groups.column("xmin").values
    ymax = groups.column("ymax").values
    return assemble_table(
        {
            "x": xmin + 0.025,
            "y": ymax - 0.015,
            "lab": groups.column("group_0"),
        }
    )


def _group_rects(result, levels: tuple[str, ...]):
    """每一级分组的包围盒：子 tile 完全填满父矩形，所以 bbox 就是父矩形。"""
    tables = []
    xmin = result.column("xmin").values
    xmax = result.column("xmax").values
    ymin = result.column("ymin").values
    ymax = result.column("ymax").values
    keys = tuple(result.column(name).values for name in levels)
    if not keys:
        return tables
    combinations = list(zip(*keys, strict=True))
    order: dict[tuple[object, ...], None] = {}
    for row in combinations:
        order.setdefault(row, None)
    bounds = []
    for row in order:
        mask = [item == row for item in combinations]
        bounds.append(
            (
                float(xmin[mask].min()),
                float(ymin[mask].min()),
                float(xmax[mask].max()),
                float(ymax[mask].max()),
            )
        )
    columns = {f"group_{index}": [row[index] for row in order] for index in range(len(levels))}
    columns["xmin"] = [rect[0] for rect in bounds]
    columns["ymin"] = [rect[1] for rect in bounds]
    columns["xmax"] = [rect[2] for rect in bounds]
    columns["ymax"] = [rect[3] for rect in bounds]
    tables.append(assemble_table(columns))
    return tables


def plot_101():
    result = layout_101()
    decorated = _decorated(result, "continent", "country")
    return (
        ggplot(
            decorated,
            aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax", fill="fill_key"),
        )
        + geom_rect(colour="white", linewidth=0.8)
        + geom_text(mapping=aes(x="cx", y="cy", label="lab"), size=2.6, colour="white")
        + scale_fill_manual(values=PALETTES[101])
        + scale_x_continuous(limits=(0.0, 1.0), expand=(0.0, 0.0))
        + scale_y_continuous(limits=(0.0, 1.0), expand=(0.0, 0.0))
        + coord_fixed()
        + labs(title="Most basic treemap with R")
        + theme_void(base_size=10)
        + theme(**{"legend.position": "none"})
    )


def plot_102():
    result = layout_102()
    decorated = _decorated(result, "continent", "country")
    borders = _group_rects(result, ("continent",))
    figure = (
        ggplot(
            decorated,
            aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax", fill="fill_key"),
        )
        + geom_rect(colour="grey35", linewidth=0.3)
        + geom_text(mapping=aes(x="cx", y="cy", label="lab"), size=2.4, colour="white")
        + scale_fill_manual(values=PALETTES[102])
        + scale_x_continuous(limits=(0.0, 1.0), expand=(0.0, 0.0))
        + scale_y_continuous(limits=(0.0, 1.0), expand=(0.0, 0.0))
        + coord_fixed()
        + labs(title="Treemap with subgroups")
        + theme_void(base_size=10)
        + theme(**{"legend.position": "none"})
    )
    for groups in borders:
        figure = figure + geom_rect(
            data=groups,
            mapping=aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax"),
            fill=None,
            colour="white",
            linewidth=1.4,
            inherit_aes=False,
        )
    return figure


def plot_103():
    result = layout_103()
    decorated = _decorated(result, "sector", "sector", value="share")
    return (
        ggplot(
            decorated,
            aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax", fill="fill_key"),
        )
        + geom_rect(colour="white", linewidth=1.0)
        + geom_text(mapping=aes(x="cx", y="cy", label="lab"), size=2.5, colour="white")
        + scale_fill_manual(values=PALETTES[103])
        + scale_x_continuous(limits=(0.0, 1.0), expand=(0.0, 0.0))
        + scale_y_continuous(limits=(0.0, 1.0), expand=(0.0, 0.0))
        + coord_fixed()
        + labs(title="Customize your R treemap")
        + theme_void(base_size=10)
        + theme(**{"legend.position": "none"})
    )


def plot_134():
    result = layout_134()
    decorated = _decorated(result, "region", "item", value="value")
    borders = _group_rects(result, ("region",))
    figure = (
        ggplot(
            decorated,
            aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax", fill="fill_key"),
        )
        + geom_rect(colour="white", linewidth=0.8)
        + geom_text(mapping=aes(x="cx", y="cy", label="lab"), size=2.3, colour="white")
        + scale_fill_manual(values=PALETTES[134])
        + scale_x_continuous(limits=(0.0, 1.0), expand=(0.0, 0.0))
        + scale_y_continuous(limits=(0.0, 1.0), expand=(0.0, 0.0))
        + coord_fixed()
        + labs(title="treemap")
        + theme_void(base_size=10)
        + theme(**{"legend.position": "none"})
    )
    for groups in borders:
        figure = figure + geom_rect(
            data=groups,
            mapping=aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax"),
            fill=None,
            colour="white",
            linewidth=1.4,
            inherit_aes=False,
        )
    return figure


def plot_104():
    result = layout_104()
    decorated = _decorated(result, "tile", "subgroup", value="value")
    # 源站最小的 subgroup-2 只有 1/97 的面积，字放不下；treemap 也省略放不下的
    # 标签。这里把短边 < 0.12 npc 的 tile 从文字层剔掉，tile 本身照画。
    labels = _decorated(result, "tile", "subgroup", value="value", min_side=0.12)
    borders = _group_rects(result, ("group",))
    figure = (
        ggplot(
            decorated,
            aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax", fill="fill_key"),
        )
        + geom_rect(colour="white", linewidth=0.6)
        + geom_text(
            data=labels,
            mapping=aes(x="cx", y="cy", label="lab"),
            size=2.2,
            colour="white",
            inherit_aes=False,
        )
        + scale_fill_manual(values=PALETTES[104])
        + scale_x_continuous(limits=(0.0, 1.0), expand=(0.0, 0.0))
        + scale_y_continuous(limits=(0.0, 1.0), expand=(0.0, 0.0))
        + coord_fixed()
        + labs(title="Interactive Treemap in R")
        + theme_void(base_size=10)
        + theme(**{"legend.position": "none"})
    )
    for groups in borders:
        figure = figure + geom_rect(
            data=groups,
            mapping=aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax"),
            fill=None,
            colour="white",
            linewidth=1.4,
            inherit_aes=False,
        )
        figure = figure + geom_text(
            data=_corner_labels(groups),
            mapping=aes(x="x", y="y", label="lab"),
            size=1.9,
            colour="white",
            hjust=0.0,
            vjust=1.0,
            inherit_aes=False,
        )
    return figure


PLOTS = {101: plot_101, 102: plot_102, 103: plot_103, 104: plot_104, 134: plot_134}


# ---------------------------------------------------------------------------
# 验收
# ---------------------------------------------------------------------------


def _rects(result):
    return np.column_stack(
        [result.column(name).values for name in ("xmin", "ymin", "xmax", "ymax")]
    )


AREA_COLUMN = {101: "gdp", 102: "gdp", 103: "share", 104: "value", 134: "value"}


def _metrics(result, area_column: str):
    rects = _rects(result)
    areas = (rects[:, 2] - rects[:, 0]) * (rects[:, 3] - rects[:, 1])
    weights = np.asarray(result.column(area_column).values, dtype=np.float64)
    expected = weights / weights.sum()
    area_error = float(np.max(np.abs(areas - expected) / expected))
    overlap = 0.0
    for i in range(rects.shape[0]):
        for j in range(i + 1, rects.shape[0]):
            dx = min(rects[i, 2], rects[j, 2]) - max(rects[i, 0], rects[j, 0])
            dy = min(rects[i, 3], rects[j, 3]) - max(rects[i, 1], rects[j, 1])
            overlap = max(overlap, max(0.0, dx) * max(0.0, dy))
    inside = bool(
        np.all(np.isfinite(rects))
        and np.all(rects[:, 0] >= -1e-12)
        and np.all(rects[:, 1] >= -1e-12)
        and np.all(rects[:, 2] <= 1.0 + 1e-12)
        and np.all(rects[:, 3] <= 1.0 + 1e-12)
    )
    return area_error, overlap, inside


def _level_containment(result, levels: tuple[str, ...]) -> bool:
    """子 tile 必须完全落在每一级分组的包围盒里。"""
    rects = _rects(result)
    for level in levels:
        groups = result.column(level).values
        for group in dict.fromkeys(groups.tolist()):
            rows = groups == group
            bounds = (
                rects[rows, 0].min(),
                rects[rows, 1].min(),
                rects[rows, 2].max(),
                rects[rows, 3].max(),
            )
            if (
                np.any(rects[rows, 0] < bounds[0] - 1e-12)
                or np.any(rects[rows, 1] < bounds[1] - 1e-12)
                or np.any(rects[rows, 2] > bounds[2] + 1e-12)
                or np.any(rects[rows, 3] > bounds[3] + 1e-12)
            ):
                return False
    return True


FILL_COLUMN = {
    101: "continent",
    102: "continent",
    103: "sector",
    104: "tile",
    134: "region",
}


def _rendered_tiles(row: int, result) -> dict[str, tuple[int, int]]:
    """渲染成 SVG 后数每个调色板颜色的 rect：期望数 vs 实际数。

    只验布局表不够：``scale_*_continuous(limits=...)`` 会把 1 ULP 越界的行
    censor 成 NA，``geom_rect`` 静默丢行，表里仍然是 6 行。这里把真正落盘的
    SVG 数一遍，保证「画的 tile 数 == 布局行数」。
    """
    from gg4py import ggsave

    expected: dict[str, int] = {}
    for key in result.column(FILL_COLUMN[row]).values.tolist():
        color = PALETTES[row][str(key)].lower()
        expected[color] = expected.get(color, 0) + 1
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / f"{row:03d}.svg"
        ggsave(PLOTS[row](), path, width=SIZE_IN[0], height=SIZE_IN[1])
        svg = path.read_text(encoding="utf-8").lower()
    return {color: (count, svg.count(f'fill="{color}"')) for color, count in expected.items()}


def check() -> int:
    problems: list[str] = []
    for row in ROWS:
        result = LAYOUTS[row]()
        area_error, overlap, inside = _metrics(result, AREA_COLUMN[row])
        levels = tuple(name for name in ("continent", "region", "group") if name in result.names)
        nested_ok = _level_containment(result, levels)
        rendered = _rendered_tiles(row, result)
        drawn = sum(actual for _expected, actual in rendered.values())
        rendered_ok = drawn == result.nrows and all(
            expected == actual for expected, actual in rendered.values()
        )
        scene = build_scene({"plot": PLOTS[row](), "size": list(SIZE_IN)})
        size = len(encode(scene))
        print(
            f"row {row:>3}  tiles {result.nrows:>2}  rendered {drawn:>2}/{result.nrows:<2}  "
            f"area_err {area_error:.3e}  overlap {overlap:.3e}  "
            f"inside {'yes' if inside else 'NO'}  nested {'ok' if nested_ok else 'NO'}  "
            f"IR {size:>6} B"
        )
        if not rendered_ok:
            problems.append(
                f"行 {row}: 渲染出的 tile 数与布局行数不一致（{drawn} != {result.nrows}）"
                f"：{ {color: pair for color, pair in rendered.items() if pair[0] != pair[1]} }"
            )
        if area_error > AREA_TOL:
            problems.append(f"行 {row}: 面积误差 {area_error:.3e} > {AREA_TOL:.3f}")
        if overlap > 1e-12:
            problems.append(f"行 {row}: tile 重叠 {overlap:.3e}")
        if not inside:
            problems.append(f"行 {row}: 有 tile 跑出 [0, 1]")
        if not nested_ok:
            problems.append(f"行 {row}: 子 tile 跑出分组矩形")
        if size > IR_LIMIT:
            problems.append(f"行 {row}: IR {size} B > {IR_LIMIT} B")
    if problems:
        for problem in problems:
            print(f"FAIL {problem}", file=sys.stderr)
        return 1
    print(
        "ok: 5 例面积误差 ≤ 0.5%、无重叠、分组包含成立、渲染 tile 数 == 布局行数、单图 IR ≤ 512 KiB"
    )
    return 0


def render(directory: Path) -> int:
    from gg4py import ggsave

    directory.mkdir(parents=True, exist_ok=True)
    for row in ROWS:
        for suffix in ("svg", "png"):
            path = directory / f"{row:03d}-{SLUGS[row]}.{suffix}"
            ggsave(PLOTS[row](), path, width=SIZE_IN[0], height=SIZE_IN[1])
            print(f"row {row:>3} → {path}")
    return 0


def emit_data(directory: Path) -> int:
    directory.mkdir(parents=True, exist_ok=True)
    for row in ROWS:
        columns = DATA[row]
        names = list(columns)
        path = directory / f"row-{row}.csv"
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(names)
            for index in range(len(columns[names[0]])):
                writer.writerow([columns[name][index] for name in names])
        print(f"wrote {path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--emit-data", type=Path, default=None, metavar="DIR")
    parser.add_argument("--out", type=Path, default=Path("examples/sil1209/out"), metavar="DIR")
    options = parser.parse_args(argv)
    if options.emit_data is not None:
        return emit_data(options.emit_data)
    if options.check:
        return check()
    return render(options.out)


if __name__ == "__main__":
    raise SystemExit(main())
