"""SIL-1220 · B2-HEATMAP：聚类热图 1 例（SIL-1196 清单行 124 `Cluster, heatmap`）。

源站（SRplot）那一张是 pheatmap 风格：**行/列各一棵树 + 切分留白 + 注释轨道 +
热图本体 + 色阶图例**。本示例只做手工图：

- 行/列顺序来自 :mod:`ggcore.layout.tree` 的 `hclust$order` 口径（`Tree.leaf_order()`），
  示例里的 complete linkage 只是**造数据**（pheatmap 默认 `clustering_method =
  "complete"`），布局层不做聚类；
- 切分与缝隙由 :func:`ggcore.layout.heatmap.heatmap_layout` 的
  `cutree_rows/cols` 给出，语义对齐 R `stats::cutree` + `pheatmap::find_gaps()`；
- 注释轨道（离散 `Gene class` / 连续 `Mean` 与列向 `Group`）的每一格边界与
  对应 tile 的列/行宽**严格相等**，`--check` 会把最大偏差打出来（≤ 0.1 pt）。

配色照 pheatmap 默认（`rev(brewer.pal(7, "RdYlBu"))` 的线性插值，低蓝高红），
NA 用 `#DDDDDD`（pheatmap 的 `na_col`）。轨道配色是固定表（pheatmap 用
`hue_pal()` 加 `set.seed(3453)` 随机取色，色值不参与验收）。

命令：

```
pixi run examples:sil1209:heatmap         # 写 out/124-sil1209-heatmap-cluster.{svg,png}
pixi run examples:sil1209:heatmap:check   # IR ≤ 512 KiB + 轨道/tile 对齐 ≤ 0.1 pt
```

T3 补证（R 数值腿，不构成 T2）：`r-pheatmap` 1.0.13 已解进
`refs-ext-layout-pheatmap`，行/列顺序与示例逐位一致（36/36、10/10），见
`docs/notes/layout.md` §8.3。**缝隙不比**：
pheatmap 1.0.13 不把 `cutree` 算出的 gaps 回传，缝隙仍由 base R 夹具
（`tests/fixtures/heatmap_cutree.json`）守。像素腿不适用（pheatmap 的 grid
版面与示例的手工 `theme_void` 版面不同源）；双渲染器在
`pixi run examples:parity -- --row 124`。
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
from ggcore.layout.heatmap import heatmap_layout
from ggcore.layout.tree import Tree, tree_from_linkage
from ggcore.plot import (
    aes,
    coord_equal,
    geom_rect,
    geom_segment,
    geom_text,
    ggplot,
    scale_fill_identity,
    scale_size_identity,
    scale_x_continuous,
    scale_y_continuous,
    theme_void,
)
from ggcore.plotspec import build_scene
from ggcore.theme import margin, theme
from ggio.frame import to_column_table

SIZE = (7.0, 7.0)
#: 本任务只有一例（SIL-1196 清单行 124）。
ROWS = (124,)
SLUGS = {124: "sil1209-heatmap-cluster"}

#: 热图本体（pt）。36 行 × 10 列，格子在 6 in 版面下约 2.4 mm。
BODY_WIDTH = 300.0
BODY_HEIGHT = 300.0
N_GENES = 36
N_SAMPLES = 10

#: 行注释的四个基因类别（每类 9 个基因）。
GENE_CLASSES = ("Kinase", "TF", "Receptor", "Other")
#: 列注释的两个样本组（每组 5 个）。
SAMPLE_GROUPS = ("Control", "Treated")

#: pheatmap 默认色板 `rev(brewer.pal(7, "RdYlBu"))` 的 7 个锚点（低 → 高）。
_HEAT_ANCHORS = (
    "#313695",
    "#4575B4",
    "#ABD9E9",
    "#FFFFBF",
    "#FEE090",
    "#F46D43",
    "#A50026",
)
#: 注释轨道配色（离散）：每类一个固定色。
_TRACK_COLORS = ("#1B9E77", "#D95F02", "#7570B3", "#E7298A", "#66A61E", "#E6AB02")
NA_COLOR = "#DDDDDD"
BORDER = "#9E9E9E"
INK = "#333333"


# ---------------------------------------------------------------------------
# 数据：4 个基因块 × 2 个样本组（只为示例服务；布局层不做聚类）
# ---------------------------------------------------------------------------


def _matrix() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(1220)
    gene_class = np.repeat(np.arange(len(GENE_CLASSES)), N_GENES // len(GENE_CLASSES))
    sample_group = np.repeat(np.arange(len(SAMPLE_GROUPS)), N_SAMPLES // len(SAMPLE_GROUPS))
    # 块均值：同一基因块内两组样本反向表达，块与块之间也不同。
    block = np.zeros((N_GENES, N_SAMPLES))
    for gene in range(N_GENES):
        for sample in range(N_SAMPLES):
            same = 1.0 if int(gene_class[gene]) == int(sample_group[sample]) else -1.0
            block[gene, sample] = 2.2 * same + 0.5 * int(gene_class[gene])
    noise = rng.normal(scale=0.55, size=(N_GENES, N_SAMPLES))
    return block + noise, gene_class, sample_group


def _complete_linkage(points: np.ndarray) -> np.ndarray:
    """complete linkage（pheatmap 默认），返回 scipy 风格 `(n−1)×3`。

    只为造示例数据：内核/布局层不做距离计算与 linkage 更新（见 `layout/tree.py`
    的模块说明）。并列距离按扫描顺序取先扫到的 `(i, j)`。
    """
    n = points.shape[0]
    diff = points[:, None, :] - points[None, :, :]
    distance = np.sqrt(np.sum(diff * diff, axis=2))
    members = {index: [index] for index in range(n)}
    active = list(range(n))
    rows: list[list[float]] = []
    while len(active) > 1:
        best = None
        for first in range(len(active)):
            for second in range(first + 1, len(active)):
                left, right = active[first], active[second]
                value = float(np.max(distance[np.ix_(members[left], members[right])]))
                if best is None or value < best[0]:
                    best = (value, left, right)
        assert best is not None
        value, left, right = best
        new_id = n + len(rows)
        rows.append([float(left), float(right), value])
        members[new_id] = members[left] + members[right]
        del members[left], members[right]
        active = [node for node in active if node not in (left, right)]
        active.append(new_id)
    return np.asarray(rows, dtype=np.float64)


def _tree(points: np.ndarray, labels: list[str] | tuple[str, ...]) -> Tree:
    return tree_from_linkage(_complete_linkage(points), labels=labels)


# ---------------------------------------------------------------------------
# 颜色
# ---------------------------------------------------------------------------


def _ramp(steps: int = 100) -> np.ndarray:
    """7 个锚点线性插值成 `steps` 档（pheatmap 用 colorRampPalette）。"""
    anchors = np.asarray(
        [[int(color[index : index + 2], 16) for index in (1, 3, 5)] for color in _HEAT_ANCHORS],
        dtype=np.float64,
    )
    positions = np.linspace(0.0, 1.0, anchors.shape[0])
    targets = np.linspace(0.0, 1.0, steps)
    rgb = np.stack([np.interp(targets, positions, anchors[:, channel]) for channel in range(3)])
    return np.asarray(
        [
            f"#{int(rgb[0, index]):02X}{int(rgb[1, index]):02X}{int(rgb[2, index]):02X}"
            for index in range(steps)
        ],
        dtype=object,
    )


def _colourise(values: np.ndarray, steps: int = 100) -> np.ndarray:
    ramp = _ramp(steps)
    finite = values[np.isfinite(values)]
    if finite.size == 0:
        return np.asarray([NA_COLOR] * values.size, dtype=object)
    breaks = np.linspace(float(np.min(finite)), float(np.max(finite)), steps + 1)
    index = np.clip(np.searchsorted(breaks, values, side="right") - 1, 0, steps - 1)
    colours = ramp[index]
    colours[~np.isfinite(values)] = NA_COLOR
    return colours


# ---------------------------------------------------------------------------
# 图
# ---------------------------------------------------------------------------


def _heatmap():
    matrix, gene_class, sample_group = _matrix()
    row_labels = [f"G{index + 1:02d}" for index in range(N_GENES)]
    col_labels = [f"S{index + 1:02d}" for index in range(N_SAMPLES)]
    row_tree = _tree(matrix, row_labels)
    col_tree = _tree(matrix.T, col_labels)
    layout = heatmap_layout(
        matrix,
        row_tree=row_tree,
        col_tree=col_tree,
        cutree_rows=len(GENE_CLASSES),
        cutree_cols=len(SAMPLE_GROUPS),
        row_annotation={
            "Gene class": [GENE_CLASSES[int(value)] for value in gene_class],
            "Mean": np.mean(matrix, axis=1),
        },
        col_annotation={"Group": [SAMPLE_GROUPS[int(value)] for value in sample_group]},
        body_width=BODY_WIDTH,
        body_height=BODY_HEIGHT,
    )
    return matrix, layout, row_tree, col_tree


def _tiles_frame(matrix: np.ndarray, layout) -> dict:
    table = layout.tiles.table
    values = table.column("value").values
    return {
        "xmin": table.column("xmin").values,
        "xmax": table.column("xmax").values,
        "ymin": table.column("ymin").values,
        "ymax": table.column("ymax").values,
        "fill": _colourise(values),
    }


def _tree_frame(layout) -> dict:
    frames = [result.table for result in (layout.row_tree, layout.col_tree) if result is not None]
    x, y, xend, yend = [], [], [], []
    for table in frames:
        x.append(table.column("x").values)
        y.append(table.column("y").values)
        xend.append(table.column("xend").values)
        yend.append(table.column("yend").values)
    return {
        "x": np.concatenate(x),
        "y": np.concatenate(y),
        "xend": np.concatenate(xend),
        "yend": np.concatenate(yend),
    }


def _track_frames(layout) -> tuple[dict, dict]:
    boxes: list[dict] = []
    fills: list[np.ndarray] = []
    for tracks in (layout.row_tracks, layout.col_tracks):
        for name in tracks:
            table = tracks[name].table
            kind = str(table.column("kind").values[0])
            values = table.column("value").values
            if kind == "continuous":
                colours = _colourise(values, steps=32)
            else:
                codes = np.nan_to_num(values, nan=-1.0).astype(np.int64)
                colours = np.asarray(
                    [
                        NA_COLOR if code < 0 else _TRACK_COLORS[code % len(_TRACK_COLORS)]
                        for code in codes
                    ],
                    dtype=object,
                )
            boxes.append(
                {
                    "xmin": table.column("xmin").values,
                    "xmax": table.column("xmax").values,
                    "ymin": table.column("ymin").values,
                    "ymax": table.column("ymax").values,
                }
            )
            fills.append(colours)
    return (
        {
            name: np.concatenate([box[name] for box in boxes])
            for name in ("xmin", "xmax", "ymin", "ymax")
        },
        {"fill": np.concatenate(fills)},
    )


def _label_frames(layout) -> tuple[dict, dict]:
    row_table = layout.row_labels.table
    col_table = layout.col_labels.table
    rows = {
        "x": row_table.column("x").values,
        "y": row_table.column("y").values,
        "label": row_table.column("label").values,
        "angle": row_table.column("angle").values,
        "size": np.full(row_table.nrows, 1.3),
    }
    cols = {
        "x": col_table.column("x").values,
        "y": col_table.column("y").values,
        "label": col_table.column("label").values,
        "angle": col_table.column("angle").values,
        "size": np.full(col_table.nrows, 1.6),
    }
    return rows, cols


def _legend_frame(layout, matrix: np.ndarray) -> tuple[dict, dict]:
    """右侧色阶条 + 刻度（pheatmap 把 legend 放在矩阵右边、高度上限 150 pt）。"""
    body = layout.body
    width = 9.0
    height = min(150.0, body[3] - body[1])
    left = body[2] + 45.0
    top = body[1] + 0.5 * (body[3] - body[1]) + 0.5 * height
    bottom = top - height
    steps = 64
    ramp = _ramp(steps)
    colours = ramp[::-1]  # 高值在上（RdYlBu 的 red 端）
    ys = np.linspace(bottom, top, steps + 1)
    boxes = {
        "xmin": np.full(steps, left),
        "xmax": np.full(steps, left + width),
        "ymin": ys[:-1],
        "ymax": ys[1:],
        "fill": colours,
    }
    finite = matrix[np.isfinite(matrix)]
    ticks = np.linspace(float(np.min(finite)), float(np.max(finite)), 5)
    tick_y = bottom + (ticks - ticks[0]) / (ticks[-1] - ticks[0]) * height
    scale_labels = {
        "x": np.full(5, left + width + 4.0),
        "y": tick_y,
        "label": np.asarray([f"{value:.1f}" for value in ticks], dtype=object),
        "size": np.full(5, 1.8),
    }
    # 注释轨道的图例条：色块 + 级别名（pheatmap 的 annotation_legend）。
    legend_boxes = {name: boxes[name].tolist() for name in boxes}
    legend_labels = {name: scale_labels[name].tolist() for name in scale_labels}
    y = bottom - 16.0
    for name in list(layout.row_tracks) + list(layout.col_tracks):
        table = (layout.row_tracks.get(name) or layout.col_tracks.get(name)).table
        if str(table.column("kind").values[0]) != "discrete":
            continue
        pairs = sorted(
            {
                (int(code), str(level))
                for code, level in zip(
                    table.column("value").values,
                    table.column("level").values,
                    strict=False,
                )
                if np.isfinite(code)
            }
        )
        for code, level in pairs:
            legend_boxes["xmin"].append(left)
            legend_boxes["xmax"].append(left + 9.0)
            legend_boxes["ymin"].append(y - 6.0)
            legend_boxes["ymax"].append(y)
            legend_boxes["fill"].append(_TRACK_COLORS[code % len(_TRACK_COLORS)])
            legend_labels["x"].append(left + 12.0)
            legend_labels["y"].append(y - 3.0)
            legend_labels["label"].append(level)
            legend_labels["size"].append(1.7)
            y -= 9.0
        y -= 3.0
    return (
        {
            name: np.asarray(values, dtype=object if name == "fill" else np.float64)
            for name, values in legend_boxes.items()
        },
        {
            "x": np.asarray(legend_labels["x"], dtype=np.float64),
            "y": np.asarray(legend_labels["y"], dtype=np.float64),
            "label": np.asarray(legend_labels["label"], dtype=object),
            "size": np.asarray(legend_labels["size"], dtype=np.float64),
        },
    )


def build_figure(row: int = 124) -> ggplot:
    matrix, layout, _row_tree, _col_tree = _heatmap()
    tiles = _tiles_frame(matrix, layout)
    segment = _tree_frame(layout)
    track_boxes, track_fills = _track_frames(layout)
    row_labels, col_labels = _label_frames(layout)
    legend_boxes, legend_labels = _legend_frame(layout, matrix)

    xmin, ymin, xmax, ymax = layout.bounds
    plot = (
        ggplot()
        + geom_rect(
            data=to_column_table(tiles),
            mapping=aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax", fill="fill"),
            colour=BORDER,
            linewidth=0.08,
        )
        + geom_rect(
            data=to_column_table({**track_boxes, **track_fills}),
            mapping=aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax", fill="fill"),
            colour=BORDER,
            linewidth=0.08,
        )
        + geom_segment(
            data=to_column_table(segment),
            mapping=aes(x="x", y="y", xend="xend", yend="yend"),
            linewidth=0.4,
            colour=INK,
            lineend="round",
        )
        + geom_text(
            data=to_column_table(row_labels),
            mapping=aes(x="x", y="y", label="label", angle="angle", size="size"),
            hjust=0.0,
            vjust=0.5,
            colour=INK,
        )
        + geom_text(
            data=to_column_table(col_labels),
            mapping=aes(x="x", y="y", label="label", angle="angle", size="size"),
            hjust=0.0,
            vjust=0.5,
            colour=INK,
        )
        + geom_rect(
            data=to_column_table(legend_boxes),
            mapping=aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax", fill="fill"),
            colour=NA_COLOR,
            linewidth=0.05,
        )
        + geom_text(
            data=to_column_table(legend_labels),
            mapping=aes(x="x", y="y", label="label", size="size"),
            hjust=0.0,
            vjust=0.5,
            colour=INK,
        )
        + scale_fill_identity()
        + scale_size_identity()
        + scale_x_continuous(
            limits=(xmin - 4.0, max(xmax + 10.0, layout.body[2] + 45.0 + 9.0 + 46.0)),
            expand=(0.0, 0.0),
        )
        + scale_y_continuous(limits=(ymin - 42.0, ymax + 6.0), expand=(0.0, 0.0))
        + coord_equal()
        + theme_void()
        + theme(**{"plot.margin": margin(4, 4, 4, 4)})
    )
    return plot


# ---------------------------------------------------------------------------
# 命令行
# ---------------------------------------------------------------------------


def _alignment_errors(layout) -> tuple[float, float]:
    """行/列注释轨道与对应 tile 边界的最大偏差（pt）。"""
    tiles = layout.tiles.table
    ord_row = tiles.column("ord_row").values
    ord_col = tiles.column("ord_col").values
    row_error = 0.0
    for name in layout.row_tracks:
        table = layout.row_tracks[name].table
        for ordinal in range(len(layout.row_order)):
            (index,) = np.flatnonzero(ord_row == ordinal)[:1]
            row_error = max(
                row_error,
                abs(
                    float(table.column("ymin").values[ordinal])
                    - float(tiles.column("ymin").values[index])
                ),
                abs(
                    float(table.column("ymax").values[ordinal])
                    - float(tiles.column("ymax").values[index])
                ),
            )
    col_error = 0.0
    for name in layout.col_tracks:
        table = layout.col_tracks[name].table
        for ordinal in range(len(layout.col_order)):
            (index,) = np.flatnonzero(ord_col == ordinal)[:1]
            col_error = max(
                col_error,
                abs(
                    float(table.column("xmin").values[ordinal])
                    - float(tiles.column("xmin").values[index])
                ),
                abs(
                    float(table.column("xmax").values[ordinal])
                    - float(tiles.column("xmax").values[index])
                ),
            )
    return row_error, col_error


def check() -> int:
    problems: list[str] = []
    limit = 512 * 1024
    for row in ROWS:
        figure = build_figure(row)
        size = len(encode(build_scene({"plot": figure, "size": list(SIZE)})))
        print(f"row {row:>3}  IR {size:>7} B")
        if size > limit:
            problems.append(f"行 {row}: IR {size} B > {limit} B")
    _matrix_data, layout, row_tree, col_tree = _heatmap()
    row_error, col_error = _alignment_errors(layout)
    print(
        f"order: rows={layout.row_order[:6]}… cols={layout.col_order[:4]}…"
        f"（叶序 {row_tree.n_leaves}/{col_tree.n_leaves}）"
    )
    print(
        f"cutree: row gaps={layout.gaps_row} col gaps={layout.gaps_col} "
        f"cell={layout.cell_width:.3f}×{layout.cell_height:.3f} pt gap_pt=4.0"
    )
    print(f"track↔tile 最大偏差: rows {row_error:.3e} pt, cols {col_error:.3e} pt")
    if max(row_error, col_error) > 0.1:
        problems.append(f"注释轨道与 tile 边界偏差 {max(row_error, col_error):.6f} pt > 0.1 pt")
    if problems:
        for problem in problems:
            print(f"FAIL {problem}", file=sys.stderr)
        return 1
    print("ok: 1 例 IR 在 512 KiB 内，轨道/tile 对齐 ≤ 0.1 pt")
    return 0


def render(directory: Path) -> int:
    from gg4py import ggsave

    directory.mkdir(parents=True, exist_ok=True)
    for row in ROWS:
        figure = build_figure(row)
        for suffix in ("svg", "png"):
            path = directory / f"{row:03d}-{SLUGS[row]}.{suffix}"
            ggsave(figure, path, width=SIZE[0], height=SIZE[1])
            print(f"wrote {path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--out", type=Path, default=_HERE / "out", metavar="DIR")
    options = parser.parse_args(argv)
    if options.check:
        return check()
    return render(options.out)


if __name__ == "__main__":
    raise SystemExit(main())
