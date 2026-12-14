"""SIL-1218 · B2-PACK：8 例圆装箱布局示例（计划 §5.4，SIL-1196 行 88–94、157）。

布局在 `ggcore.layout.pack`，本文件只负责把 `PackResult` 变成核心 geom 能画的
几何列：每个圆离散成 `segments` 个顶点的 `geom_polygon`，标签走 `geom_text`，
坐标用 `coord_fixed()` 锁住比例，所以圆不会被拉成椭圆。内核零改动。

| 行号 | 函数 | 图形 | 数据 |
| ---: | --- | --- | --- |
| 88 | `plot_88()` | 单层基础圆装箱 + 根圆 | 15 个命名圆 |
| 89 | `plot_89()` | 按类别上色（自定义配色） | 18 项 / 4 类 |
| 90 | `plot_90()` | 按值分箱上色 + 粗描边 | 同 89 |
| 91 | `plot_91()` | 三层层级（组 → 子组 → 叶子） | 3 组 / 7 子组 / 16 叶 |
| 92 | `plot_92()` | 层级 + 全部叶子标签 | 同 91 |
| 93 | `plot_93()` | 隐去第一层（只画叶子 + 组标签） | 同 91 |
| 94 | `plot_94()` | zoomable 示例的静态首帧（只画前两层） | 同 91 |
| 157 | `plot_157()` | circle packing（SRplot 风格） | 20 项单层 |

命令：

```
pixi run examples:sil1209:pack          # 逐例写 out/<行号>-<slug>.{svg,png}
pixi run examples:sil1209:pack -- --only 91
pixi run examples:sil1209:pack:check    # IR 预算 + 包含 / 不重叠 / 半径比断言
```

行 94 是「zoomable」交互示例，本轮只画首帧（最外两层），交互不在范围内。
计划 §5.4 的 T2 口径没有共同像素基准，8 例记 **T3**；`r-packcircles` 0.3.7 已解进
`refs-ext-layout-packcircles`，R 数值腿只作 **T3 补证**（只比包含 / 半径），由
`--check` 的数值断言承担；位置是迭代解、不唯一，仍走 T3 视觉签收。口径见
`docs/notes/layout.md` §6.5 / §8.3。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_SRC = _HERE.parents[1] / "src"
for _path in (str(_SRC), str(_HERE)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import numpy as np

from ggcore.ir import encode
from ggcore.layout.pack import PackNode, PackResult, pack_circles, pack_hierarchy
from ggcore.plot import (
    aes,
    coord_fixed,
    geom_polygon,
    geom_text,
    ggplot,
    scale_fill_manual,
    theme_void,
)
from ggcore.plotspec import build_scene
from ggcore.theme import theme
from ggio.frame import to_column_table

SIZE = (4.0, 3.0)
SEGMENTS = 72
#: 逐例的行号 → case 目录名（`examples/sil1209/out/<行号>-<slug>.{svg,png}`）。
SLUGS = {
    88: "pack-basic-one-level",
    89: "pack-custom-flat",
    90: "pack-custom-flat-twins",
    91: "pack-hierarchy",
    92: "pack-custom-hierarchy",
    93: "pack-hidden-first-level",
    94: "pack-zoomable-first-frame",
    157: "pack-srplot",
}
ROWS = tuple(sorted(SLUGS))

PALETTE = (
    "#4C72B0",
    "#DD8452",
    "#55A868",
    "#C44E52",
    "#8172B3",
    "#937860",
    "#DA8BC3",
    "#B07AA1",
    "#59A14F",
    "#CCB974",
    "#64B5CD",
    "#8C8C8C",
)
#: 层级示例的叶子 / 子组 / 组底色（由内到外逐层变浅）。
LEAF_COLOURS = ("#4C72B0", "#DD8452", "#55A868", "#C44E52")
SUB_FILL = "#D9D9D9"
GROUP_FILL = "#F0F0F0"
ROOT_FILL = "#FFFFFF"


# ---------------------------------------------------------------------------
# 数据：行 88–90 / 157 单层，行 91–94 三层
# ---------------------------------------------------------------------------

FLAT_88 = [
    ("Alpha", 42.0),
    ("Beta", 30.0),
    ("Gamma", 24.0),
    ("Delta", 18.0),
    ("Epsilon", 15.0),
    ("Zeta", 12.0),
    ("Eta", 10.0),
    ("Theta", 8.0),
    ("Iota", 7.0),
    ("Kappa", 6.0),
    ("Lambda", 5.0),
    ("Mu", 4.0),
    ("Nu", 3.0),
    ("Xi", 2.2),
    ("Omicron", 1.5),
]

#: 行 89 / 90 共用同一份 18 项数据；两例同名（SIL-1196 表里重名），按不同定制
#: 口径分开展示：89 按类别上色，90 按值分箱 + 粗描边。
FLAT_89 = [
    ("A1", 30.0, "A"),
    ("A2", 18.0, "A"),
    ("A3", 11.0, "A"),
    ("A4", 6.0, "A"),
    ("B1", 26.0, "B"),
    ("B2", 16.0, "B"),
    ("B3", 9.0, "B"),
    ("C1", 22.0, "C"),
    ("C2", 14.0, "C"),
    ("C3", 10.0, "C"),
    ("C4", 5.0, "C"),
    ("D1", 20.0, "D"),
    ("D2", 13.0, "D"),
    ("D3", 8.0, "D"),
    ("D4", 4.0, "D"),
    ("D5", 2.5, "D"),
    ("D6", 1.8, "D"),
    ("D7", 1.2, "D"),
]

FLAT_157 = [
    ("A", 28.0),
    ("B", 24.0),
    ("C", 21.0),
    ("D", 18.0),
    ("E", 16.0),
    ("F", 14.0),
    ("G", 12.0),
    ("H", 10.0),
    ("I", 9.0),
    ("J", 8.0),
    ("K", 7.0),
    ("L", 6.0),
    ("M", 5.0),
    ("N", 4.5),
    ("O", 4.0),
    ("P", 3.5),
    ("Q", 3.0),
    ("R", 2.5),
    ("S", 2.0),
    ("T", 1.5),
]

#: 行 91–94 的三层数据：组 → 子组 → 叶子。
TREE_SPEC = [
    (
        "group A",
        [
            ("sub A1", [("A1a", 9.0), ("A1b", 6.0), ("A1c", 4.0)]),
            ("sub A2", [("A2a", 7.0), ("A2b", 3.0)]),
            ("sub A3", [("A3a", 2.0)]),
        ],
    ),
    (
        "group B",
        [
            ("sub B1", [("B1a", 8.0), ("B1b", 5.0)]),
            ("sub B2", [("B2a", 6.0), ("B2b", 4.0), ("B2c", 2.5)]),
        ],
    ),
    (
        "group C",
        [
            ("sub C1", [("C1a", 10.0), ("C1b", 6.5)]),
            ("sub C2", [("C2a", 5.0), ("C2b", 3.5), ("C2c", 2.0)]),
        ],
    ),
]


def _tree(spec: list) -> list[PackNode]:
    """`(label, value)` → 叶子，`(label, [children])` → 内部节点。"""
    nodes: list[PackNode] = []
    for label, payload in spec:
        if isinstance(payload, (int, float)):
            nodes.append(PackNode(float(payload), label))
        else:
            nodes.append(PackNode(label=label, children=tuple(_tree(payload))))
    return nodes


TREE = _tree(TREE_SPEC)


def _layout(row: int) -> PackResult:
    """逐行构图一次（模块级缓存，确定性且避免重复打包）。"""
    if row == 88:
        return pack_circles([value for _, value in FLAT_88], labels=[name for name, _ in FLAT_88])
    if row in (89, 90):
        return pack_circles(
            [value for _, value, _ in FLAT_89], labels=[name for name, _, _ in FLAT_89]
        )
    if row == 157:
        return pack_circles([value for _, value in FLAT_157], labels=[name for name, _ in FLAT_157])
    return pack_hierarchy(TREE, padding=0.03)


LAYOUTS = {row: _layout(row) for row in ROWS}


# ---------------------------------------------------------------------------
# PackResult → 几何列
# ---------------------------------------------------------------------------


def _top_label(result: PackResult, index: int) -> str:
    node = index
    while int(result.parent[node]) >= 0:
        node = int(result.parent[node])
    return result.label[node]


def _value_bin(result: PackResult, index: int) -> int:
    """按值把圆分到 4 档（行 90 的「按值上色」）。"""
    values = result.value
    cuts = np.quantile(values, [0.25, 0.5, 0.75])
    return int(np.searchsorted(cuts, float(values[index]), side="right"))


def _circle_rows(
    result: PackResult,
    fill_of: dict[int, str],
    *,
    keep: set[int] | None = None,
    segments: int = SEGMENTS,
) -> dict[str, list]:
    """把圆离散成 `geom_polygon` 的多边形行；父圆在前，保证子圆画在上面。"""
    rows: dict[str, list] = {"x": [], "y": [], "group": [], "fill": []}
    order = sorted(range(result.n), key=lambda index: (int(result.depth[index]), index))
    theta = np.linspace(0.0, 2.0 * np.pi, segments, endpoint=False)
    cos, sin = np.cos(theta), np.sin(theta)
    for index in order:
        if keep is not None and index not in keep:
            continue
        radius = float(result.r[index])
        rows["x"].extend((float(result.x[index]) + radius * cos).tolist())
        rows["y"].extend((float(result.y[index]) + radius * sin).tolist())
        rows["group"].extend([f"circle-{index}"] * segments)
        rows["fill"].extend([fill_of[index]] * segments)
    return rows


def _root_rows(result: PackResult, *, segments: int = SEGMENTS) -> dict[str, list]:
    theta = np.linspace(0.0, 2.0 * np.pi, segments, endpoint=False)
    radius = float(result.root_radius)
    return {
        "x": (radius * np.cos(theta)).tolist(),
        "y": (radius * np.sin(theta)).tolist(),
        "group": ["root"] * segments,
        "fill": [ROOT_FILL] * segments,
    }


def _merge_frames(*frames: dict[str, list]) -> dict[str, list]:
    merged: dict[str, list] = {"x": [], "y": [], "group": [], "fill": []}
    for frame in frames:
        for key in merged:
            merged[key].extend(frame[key])
    return merged


def _label_frame(result: PackResult, indices, *, min_radius: float = 0.0) -> dict[str, list]:
    frame: dict[str, list] = {"x": [], "y": [], "label": []}
    for index in indices:
        if float(result.r[index]) < min_radius:
            continue
        frame["x"].append(float(result.x[index]))
        frame["y"].append(float(result.y[index]))
        frame["label"].append(result.label[index])
    return frame


def _pack_plot(
    result: PackResult,
    fill_of: dict[int, str],
    fills: dict[str, str],
    *,
    keep: set[int] | None = None,
    labels: dict[str, list] | None = None,
    label_colour: str = "white",
    label_size: float = 2.0,
    show_root: bool = True,
    linewidth: float = 0.25,
) -> ggplot:
    """圆 + 根圆 + 标签的一层图；所有坐标由布局给出，geom 只负责画。"""
    used = {fill_of[index] for index in range(result.n) if keep is None or index in keep}
    if show_root:
        used.add(ROOT_FILL)
    values = {key: colour for key, colour in fills.items() if key in used}
    frames = [_circle_rows(result, fill_of, keep=keep)]
    if show_root:
        frames.insert(0, _root_rows(result))
    data = _merge_frames(*frames)
    plot = (
        ggplot(to_column_table(data), aes(x="x", y="y", group="group", fill="fill"))
        + geom_polygon(colour="#555555", linewidth=linewidth)
        + scale_fill_manual(values=values)
        + coord_fixed()
        + theme_void()
        + theme(**{"legend.position": "none"})
    )
    if labels is not None and labels["x"]:
        plot = plot + geom_text(
            data=to_column_table(labels),
            mapping=aes(x="x", y="y", label="label"),
            inherit_aes=False,
            size=label_size,
            colour=label_colour,
            fontface="bold",
        )
    return plot


def _flat_fills(
    result: PackResult, colours: tuple[str, ...]
) -> tuple[dict[int, str], dict[str, str]]:
    fill_of = {index: colours[index % len(colours)] for index in range(result.n)}
    return fill_of, {colour: colour for colour in set(fill_of.values())}


# ---------------------------------------------------------------------------
# 8 个 plot_<行号>()
# ---------------------------------------------------------------------------


def plot_88() -> ggplot:
    """行 88 · Basic circle packing with one level：单色圆 + 标签 + 根圆。"""
    result = LAYOUTS[88]
    fill_of, fills = _flat_fills(result, ("#4C72B0",))
    fills[ROOT_FILL] = ROOT_FILL
    labels = _label_frame(result, range(result.n), min_radius=0.075)
    return _pack_plot(result, fill_of, fills, labels=labels, label_size=1.7, show_root=True)


def plot_89() -> ggplot:
    """行 89 · Circle packing customization：按类别上色。"""
    result = LAYOUTS[89]
    categories = {}
    for name, _, category in FLAT_89:
        categories[name] = category
    colours = {
        category: PALETTE[index] for index, category in enumerate(sorted(set(categories.values())))
    }
    fill_of = {index: colours[categories[result.label[index]]] for index in range(result.n)}
    # `scale_fill_manual(values=...)` 的键是**填充值本身**，不是类别名。
    fills = {colour: colour for colour in colours.values()}
    fills[ROOT_FILL] = ROOT_FILL
    labels = _label_frame(result, range(result.n), min_radius=0.06)
    return _pack_plot(result, fill_of, fills, labels=labels, label_size=1.6, show_root=True)


def plot_90() -> ggplot:
    """行 90 · Circle packing customization（同名第二例）：按值分箱 + 粗描边。"""
    result = LAYOUTS[90]
    bins = {index: _value_bin(result, index) for index in range(result.n)}
    colours = {f"bin-{bin_index}": PALETTE[bin_index] for bin_index in range(4)}
    fill_of = {index: colours[f"bin-{bins[index]}"] for index in range(result.n)}
    fills = {colour: colour for colour in colours.values()}
    fills[ROOT_FILL] = ROOT_FILL
    labels = _label_frame(result, range(result.n), min_radius=0.05)
    return _pack_plot(
        result, fill_of, fills, labels=labels, label_size=1.6, show_root=False, linewidth=0.6
    )


def _hierarchy_fills(
    result: PackResult, *, leaves_only: bool
) -> tuple[dict[int, str], dict[str, str]]:
    groups = sorted({_top_label(result, index) for index in range(result.n)})
    colours = {group: LEAF_COLOURS[index % len(LEAF_COLOURS)] for index, group in enumerate(groups)}
    fill_of: dict[int, str] = {}
    for index in range(result.n):
        depth = int(result.depth[index])
        if depth == 0:
            fill_of[index] = GROUP_FILL
        elif depth == 1:
            fill_of[index] = SUB_FILL
        else:
            fill_of[index] = colours[_top_label(result, index)]
    fills = {GROUP_FILL: GROUP_FILL, SUB_FILL: SUB_FILL, ROOT_FILL: ROOT_FILL}
    fills.update({colour: colour for colour in colours.values()})
    return fill_of, fills


def plot_91() -> ggplot:
    """行 91 · Basic circle packing with several hierarchy levels：三层全画。"""
    result = LAYOUTS[91]
    fill_of, fills = _hierarchy_fills(result, leaves_only=False)
    labels = _label_frame(result, (index for index in range(result.n) if result.depth[index] == 0))
    return _pack_plot(
        result,
        fill_of,
        fills,
        labels=labels,
        label_colour="#333333",
        label_size=1.9,
        show_root=True,
    )


def plot_92() -> ggplot:
    """行 92 · Customized circle packing：三层 + 全部叶子标签。"""
    result = LAYOUTS[92]
    fill_of, fills = _hierarchy_fills(result, leaves_only=False)
    leaves = [index for index in range(result.n) if result.depth[index] >= 2]
    labels = _label_frame(result, leaves, min_radius=0.02)
    return _pack_plot(result, fill_of, fills, labels=labels, label_colour="white", label_size=1.3)


def plot_93() -> ggplot:
    """行 93 · Circular packing with hidden first level：只画叶子 + 组标签。"""
    result = LAYOUTS[93]
    fill_of, fills = _hierarchy_fills(result, leaves_only=True)
    leaves = {index for index in range(result.n) if result.depth[index] >= 2}
    groups = [index for index in range(result.n) if result.depth[index] == 0]
    leaf_labels = _label_frame(result, leaves, min_radius=0.02)
    group_labels = _label_frame(result, groups)
    merged = {
        "x": leaf_labels["x"] + group_labels["x"],
        "y": leaf_labels["y"] + group_labels["y"],
        "label": leaf_labels["label"] + group_labels["label"],
    }
    return _pack_plot(
        result, fill_of, fills, keep=leaves, labels=merged, label_colour="white", label_size=1.3
    )


def plot_94() -> ggplot:
    """行 94 · Zoomable circle packing 的静态首帧：只画最外两层。"""
    result = LAYOUTS[94]
    fill_of, fills = _hierarchy_fills(result, leaves_only=False)
    shown = {index for index in range(result.n) if result.depth[index] <= 1}
    labels = _label_frame(result, sorted(shown), min_radius=0.03)
    return _pack_plot(
        result,
        fill_of,
        fills,
        keep=shown,
        labels=labels,
        label_colour="#333333",
        label_size=1.9,
    )


def plot_157() -> ggplot:
    """行 157 · circle packing（SRplot）：20 项单层 + 浅色 5 类。"""
    result = LAYOUTS[157]
    pale = ("#A6CEE3", "#FDBF6F", "#B2DF8A", "#FB9A99", "#CAB2D6")
    fill_of = {index: pale[index % len(pale)] for index in range(result.n)}
    fills = {colour: colour for colour in pale}
    fills[ROOT_FILL] = ROOT_FILL
    labels = _label_frame(result, range(result.n), min_radius=0.05)
    return _pack_plot(result, fill_of, fills, labels=labels, label_colour="#222222", label_size=1.6)


PLOTS = {
    88: plot_88,
    89: plot_89,
    90: plot_90,
    91: plot_91,
    92: plot_92,
    93: plot_93,
    94: plot_94,
    157: plot_157,
}


# ---------------------------------------------------------------------------
# 几何审计 / 渲染 / CLI
# ---------------------------------------------------------------------------


def _lens_area(r1: float, r2: float, distance: float) -> float:
    if distance >= r1 + r2:
        return 0.0
    if distance <= abs(r1 - r2):
        return float(np.pi * min(r1, r2) ** 2)
    c1 = np.clip((distance**2 + r1**2 - r2**2) / (2.0 * distance * r1), -1.0, 1.0)
    c2 = np.clip((distance**2 + r2**2 - r1**2) / (2.0 * distance * r2), -1.0, 1.0)
    product = (
        (r1 + r2 - distance) * (distance + r1 - r2) * (distance - r1 + r2) * (distance + r1 + r2)
    )
    return float(
        r1 * r1 * np.arccos(c1) + r2 * r2 * np.arccos(c2) - 0.5 * np.sqrt(max(product, 0.0))
    )


def _ancestors(result: PackResult, index: int) -> set[int]:
    found: set[int] = set()
    parent = int(result.parent[index])
    while parent >= 0:
        found.add(parent)
        parent = int(result.parent[parent])
    return found


def audit(result: PackResult) -> list[str]:
    """三条硬约束：包含于根圆、非祖先不重叠、叶子的半径比 ∝ √value。"""
    problems: list[str] = []
    extent = float(np.max(np.hypot(result.x, result.y) + result.r))
    if extent > result.root_radius + 1e-9:
        problems.append(f"包含失败：max(|c|+r)={extent:.15f} > {result.root_radius}")

    lineage = [_ancestors(result, index) for index in range(result.n)]
    worst = 0.0
    for i in range(result.n):
        for j in range(i + 1, result.n):
            if i in lineage[j] or j in lineage[i]:
                continue
            distance = float(np.hypot(result.x[i] - result.x[j], result.y[i] - result.y[j]))
            worst = max(worst, _lens_area(float(result.r[i]), float(result.r[j]), distance))
    if worst > 1e-6:
        problems.append(f"重叠失败：最大交叠面积 {worst:.3e} > 1e-6")

    internal = {int(value) for value in result.parent if value >= 0}
    leaves = [index for index in range(result.n) if index not in internal]
    if leaves:
        ratios = result.r[leaves] / np.sqrt(result.value[leaves])
        error = float(np.max(np.abs(ratios / ratios[0] - 1.0)))
        if error > 1e-6:
            problems.append(f"半径比失败：max 相对误差 {error:.3e} > 1e-6")
    return problems


def check() -> int:
    problems: list[str] = []
    limit = 512 * 1024
    for row in ROWS:
        scene = build_scene({"plot": PLOTS[row](), "size": list(SIZE)})
        size = len(encode(scene))
        print(f"row {row:>3}  IR {size:>7} B")
        if size > limit:
            problems.append(f"行 {row}: IR {size} B > {limit} B（单图 IR 预算）")
        for problem in audit(LAYOUTS[row]):
            problems.append(f"行 {row}: {problem}")
    if problems:
        for problem in problems:
            print(f"FAIL {problem}", file=sys.stderr)
        return 1
    print("ok: 8 例 IR 均在 512 KiB 内；包含 / 不重叠 / 半径比三条几何断言全过")
    return 0


def render(directory: Path, rows: tuple[int, ...] = ROWS) -> int:
    from gg4py import ggsave

    directory.mkdir(parents=True, exist_ok=True)
    for row in rows:
        figure = PLOTS[row]()
        for suffix in ("svg", "png"):
            target = directory / f"{row:03d}-{SLUGS[row]}.{suffix}"
            ggsave(figure, target, width=SIZE[0], height=SIZE[1])
            print(f"row {row:>3}  → {target}")
    return 0


def sheet(directory: Path) -> int:
    """把 8 例拼成一张 4×2 总览（PR / issue 里的视觉签收用，不入库）。"""
    from gg4py import ggsave, plot_layout, wrap_plots

    figures = [PLOTS[row]() for row in ROWS]
    combined = wrap_plots(*figures, ncol=4) + plot_layout(guides="collect")
    target = directory / "pack-sheet.png"
    directory.mkdir(parents=True, exist_ok=True)
    ggsave(combined, target, width=16.0, height=6.5)
    print(f"→ {target}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--sheet", action="store_true")
    parser.add_argument("--only", type=int, nargs="+", default=None, metavar="ROW")
    parser.add_argument(
        "--out", type=Path, default=_HERE / "out", metavar="DIR", help="逐例产物目录"
    )
    options = parser.parse_args(argv)
    if options.check:
        return check()
    if options.sheet:
        return sheet(options.out)
    rows = ROWS if options.only is None else tuple(sorted(options.only))
    unknown = [row for row in rows if row not in PLOTS]
    if unknown:
        parser.error(f"未知行号：{unknown}（可用：{', '.join(str(row) for row in ROWS)}）")
    return render(options.out, rows)


if __name__ == "__main__":
    raise SystemExit(main())
