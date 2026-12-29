"""复杂热图示例：`gg4py.heatmap` 的首期功能全量演示（SIL-1431 · stage 8）。

四张图，全部由标准 `ggplot` / `Patchwork` 组合而成（没有新的图层 / IR / 渲染器）：

- ``complex.png`` / ``complex.svg``：12×8 连续矩阵，默认行 / 列聚类 + 行 / 列
  各切 2 片、gap 与边框、行列标签 / 标题、连续色标图例、顶部 simple + points
  轨道、左侧 numeric + barplot 轨道，以及一个按输入序单元格定位的图层期装饰；
- ``annotations.png`` / ``annotations.svg``：离散 + NA 本体上的 13 种注释轨道
  （simple / points / lines / barplot / boxplot / histogram / density / text /
  numeric / image / block / empty / summary），覆盖路线功能清单 2；
- ``list.png`` / ``list.svg``：两张 8×4 热图横向拼接、共享行顺序与行框架，
  覆盖功能清单 3 的横拼 / 行对齐；
- ``annotation-list.png`` / ``annotation-list.svg``：三条顶部注释轨道纵向拼接
  （只拼注释），并给不同轨道厚度权重，覆盖功能清单 3 的只拼注释 / 尺寸权重。

命令：

```
pixi run examples:heatmap:complex          # 重画本目录四组 PNG / SVG
pixi run examples:heatmap:complex:check    # IR 预算 + 重跑逐字节确定性
```

像素 / 几何对拍与分支汇总见 ``docs/notes/heatmap-acceptance.md``。
"""

from __future__ import annotations

import argparse
import hashlib
import io
import sys
from pathlib import Path

import numpy as np

_HERE = Path(__file__).resolve().parent
_SRC = _HERE.parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from gg4py import ggsave
from gg4py.heatmap import (
    color_ramp2,
    ggheatmap,
    ggheatmap_list,
    heatmap_annotation,
)
from ggcore.composition import Patchwork
from ggcore.ir import encode
from ggcore.plot import annotate
from ggcore.plotspec import build_scene
from ggskia.text import ShaperMetrics

#: 单图 IR 预算（与 `examples/sil1209/*` 的既有口径一致）。
IR_LIMIT = 512 * 1024
#: 输出尺寸（in）；PNG 150 dpi 下四张都 ≤ 1100 px 宽 / 高。
SIZES = {
    "complex": (5.2, 4.4),
    "annotations": (3.4, 5.2),
    "list": (4.8, 3.4),
    "annotation-list": (3.6, 1.6),
}
DPI = 150


def _matrix() -> tuple[np.ndarray, list[str], list[str], list[str], np.ndarray]:
    """12×8 连续矩阵 + 行列分组，固定种子保证产物可复现。"""
    rng = np.random.default_rng(1431)
    rows, columns = 12, 8
    row_group = np.repeat(["A", "B", "C", "D"], 3)
    column_group = np.repeat(["Control", "Treated"], 4)
    matrix = rng.normal(0.0, 0.65, size=(rows, columns))
    for index in range(rows):
        block = {"A": 0, "B": 1, "C": 2, "D": 3}[row_group[index]]
        matrix[index] += 1.15 * block - 1.7
        for column in range(columns):
            if (block % 2 == 0) == (column_group[column] == "Treated"):
                matrix[index, column] += 1.35
    labels = [f"G{index + 1:02d}" for index in range(rows)]
    column_labels = [f"S{index + 1:02d}" for index in range(columns)]
    return matrix, labels, column_labels, list(column_group), row_group


def _discrete_matrix() -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(1432)
    matrix = rng.choice(["a", "b", "c", "d"], size=(8, 4), replace=True).astype(object)
    matrix[1, 1] = None
    return matrix, np.asarray(matrix)


def _figures() -> dict[str, object]:
    matrix, row_labels, column_labels, column_groups, _row_groups = _matrix()
    _rows, columns = matrix.shape
    top_simple = heatmap_annotation(
        column_groups,
        type="simple",
        side="top",
        name="Group",
        colors={"Control": "#1B9E77", "Treated": "#D95F02"},
    )
    top_points = heatmap_annotation(
        np.linspace(0.0, 1.0, columns),
        type="points",
        side="top",
        name="Score",
        colour="#333333",
        size=14.0,
    )
    left_numeric = heatmap_annotation(
        matrix.mean(axis=1),
        type="numeric",
        side="left",
        name="Mean",
        colors=["#FFFFFF", "#7570B3"],
        size=14.0,
    )
    left_bar = heatmap_annotation(
        matrix.std(axis=1),
        type="barplot",
        side="left",
        name="SD",
        fill="#E6AB02",
        size=14.0,
    )
    complex_figure = ggheatmap(
        matrix,
        row_labels=row_labels,
        column_labels=column_labels,
        color=color_ramp2(["#2166AC", "#F7F7F7", "#B2182B"], values=[-2.5, 0.0, 2.5], space="Lab"),
        cluster_rows=True,
        cluster_columns=True,
        row_split=2,
        column_split=2,
        row_split_titles=True,
        column_split_titles=True,
        gap_pt=5.0,
        border=True,
        border_colour="#333333",
        border_linewidth=0.5,
        row_names_side="left",
        column_names_side="bottom",
        row_names_rot=0.0,
        column_names_rot=270.0,
        row_title="Genes",
        column_title="Samples",
        width=140.0,
        height=180.0,
        annotation=[top_simple, top_points, left_numeric, left_bar],
        legend={"title": "Expression", "position": "right", "direction": "vertical"},
        decorations=[
            {
                "layer": annotate(
                    "rect",
                    xmin=2.5,
                    xmax=3.5,
                    ymin=4.5,
                    ymax=5.5,
                    fill=None,
                    colour="#FFD92F",
                    linewidth=1.4,
                ),
                "coords": "cell",
            }
        ],
    )

    discrete, _ = _discrete_matrix()
    values = [1.0, 2.5, 1.2, 3.4]
    groups = [
        [1.0, 2.5, 1.2, 3.4],
        [2.0, 0.8, 2.8, 1.6],
        [0.5, 1.5, 2.5, 3.5],
        [3.2, 2.4, 1.2, 2.0],
    ]
    image_bytes = []
    for colour in ("#E41A1C", "#377EB8", "#4DAF4A", "#984EA3"):
        from PIL import Image

        buffer = io.BytesIO()
        Image.new("RGB", (8, 8), colour).save(buffer, format="PNG")
        image_bytes.append(buffer.getvalue())
    tracks = [
        heatmap_annotation(
            ["g1", "g2", "g1", "g2"],
            type="simple",
            side="top",
            name="simple",
            colors={"g1": "#FF0000", "g2": "#0000FF"},
            size=14.0,
        ),
        heatmap_annotation(values, type="points", side="top", name="points", size=14.0),
        heatmap_annotation(values, type="lines", side="top", name="lines", size=14.0, points=True),
        heatmap_annotation(
            values, type="barplot", side="top", name="barplot", fill="#FF7F00", size=20.0
        ),
        heatmap_annotation(
            groups, type="boxplot", side="top", name="boxplot", fill="#B2DF8A", size=20.0
        ),
        heatmap_annotation(
            groups, type="histogram", side="top", name="histogram", fill="#A6CEE3", size=20.0
        ),
        heatmap_annotation(
            groups, type="density", side="top", name="density", fill="#FB9A99", size=20.0
        ),
        heatmap_annotation(
            ["alpha", "beta", "gamma", "delta"],
            type="text",
            side="top",
            name="text",
            size=14.0,
            font_size=7.0,
        ),
        heatmap_annotation(values, type="numeric", side="top", name="numeric", size=14.0),
        heatmap_annotation(image_bytes, type="image", side="top", name="image", size=20.0),
        heatmap_annotation(
            ["A", "A", "B", "B"],
            type="block",
            side="top",
            name="block",
            colors={"A": "#FBB4AE", "B": "#B3CDE3"},
            size=14.0,
        ),
        heatmap_annotation(None, type="empty", side="top", name="empty", size=8.0),
        heatmap_annotation(
            [[1.0, 2.0], [3.0, 4.0], [5.0, 6.0], [7.0, 8.0]],
            type="summary",
            side="top",
            name="summary",
            group=["a", "a", "b", "b"],
            size=34.0,
        ),
    ]
    annotation_figure = ggheatmap(
        discrete,
        color={
            "a": "#1B9E77",
            "b": "#D95F02",
            "c": "#7570B3",
            "d": "#E7298A",
        },
        na_color="#DDDDDD",
        cluster_rows=False,
        cluster_columns=False,
        row_names=False,
        column_names=False,
        width=80.0,
        height=80.0,
        annotation=tracks,
        legend=False,
    )

    rng = np.random.default_rng(1433)
    left_matrix = rng.normal(size=(8, 4))
    right_matrix = left_matrix + rng.normal(0.0, 0.35, size=(8, 4))
    left_labels = [f"R{index + 1:02d}" for index in range(8)]
    list_left = ggheatmap(
        left_matrix,
        row_labels=left_labels,
        color=color_ramp2(["#313695", "#FFFFBF", "#A50026"], values=[-2.0, 0.0, 2.0]),
        cluster_rows=False,
        cluster_columns=False,
        row_names_side="left",
        column_names=False,
        width=70.0,
        height=140.0,
        legend={"title": "left", "position": "right"},
    )
    list_right = ggheatmap(
        right_matrix,
        color=color_ramp2(["#1B9E77", "#F7F7F7", "#D95F02"], values=[-2.0, 0.0, 2.0]),
        cluster_rows=False,
        cluster_columns=False,
        row_names=False,
        column_names=False,
        width=70.0,
        height=140.0,
        legend={"title": "right", "position": "right"},
    )
    list_figure = ggheatmap_list(list_left, list_right, align_rows=True)

    annotation_only = ggheatmap_list(
        heatmap_annotation(values, type="points", side="top", name="points", size=14.0),
        heatmap_annotation(values, type="barplot", side="top", name="barplot", size=24.0),
        heatmap_annotation(
            ["g1", "g2", "g1", "g2"], type="simple", side="top", name="group", size=18.0
        ),
        direction="vertical",
        heights=[1.0, 1.6, 1.2],
    )

    return {
        "complex": complex_figure,
        "annotations": annotation_figure,
        "list": list_figure,
        "annotation-list": annotation_only,
    }


def _ir_bytes(plot: object, width_in: float, height_in: float) -> int:
    metrics = ShaperMetrics()
    if isinstance(plot, Patchwork):
        scene = plot.to_scene(metrics=metrics, width_in=width_in, height_in=height_in)
    else:
        scene = build_scene({"plot": plot, "size": [width_in, height_in]}, metrics=metrics)
    return len(encode(scene))


def render(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, figure in _figures().items():
        width, height = SIZES[name]
        for suffix in ("svg", "png"):
            path = out_dir / f"{name}.{suffix}"
            ggsave(
                figure,
                path,
                width=width,
                height=height,
                dpi=DPI if suffix == "png" else 72,
            )
            print(f"wrote {path.relative_to(_HERE)}")


def check() -> int:
    problems: list[str] = []
    for name, figure in _figures().items():
        width, height = SIZES[name]
        size = _ir_bytes(figure, width, height)
        print(f"{name:<16} IR {size:>7} B / 上限 {IR_LIMIT} B")
        if size > IR_LIMIT:
            problems.append(f"{name}: IR {size} B > {IR_LIMIT} B")
        # 逐字节确定性：同一份代码渲染两次的 PNG / SVG 必须相同。
        with __import__("tempfile").TemporaryDirectory() as temp:
            first = Path(temp) / f"{name}-a"
            second = Path(temp) / f"{name}-b"
            for suffix in ("png", "svg"):
                ggsave(
                    figure,
                    first.with_suffix(f".{suffix}"),
                    width=width,
                    height=height,
                    dpi=DPI if suffix == "png" else 72,
                )
                ggsave(
                    figure,
                    second.with_suffix(f".{suffix}"),
                    width=width,
                    height=height,
                    dpi=DPI if suffix == "png" else 72,
                )
                left = hashlib.sha256(first.with_suffix(f".{suffix}").read_bytes()).hexdigest()
                right = hashlib.sha256(second.with_suffix(f".{suffix}").read_bytes()).hexdigest()
                if left != right:
                    problems.append(f"{name}.{suffix}: 两次渲染不是逐字节相同")
                print(f"  {suffix}: sha256 {left[:16]}… deterministic={left == right}")
    if problems:
        for problem in problems:
            print(f"FAIL {problem}", file=sys.stderr)
        return 1
    print("ok: 四组示例 IR 均在 512 KiB 内，PNG / SVG 两次渲染逐字节相同")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="IR 预算 + 逐字节确定性")
    parser.add_argument("--out", type=Path, default=_HERE, metavar="DIR")
    options = parser.parse_args(argv)
    if options.check:
        return check()
    render(options.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
