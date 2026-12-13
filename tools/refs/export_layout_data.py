#!/usr/bin/env python
"""SIL-1236：导出与 `refs-ext-layout` R 参考实现同源的输入 CSV。

    pixi run examples:sil1209:layout-data     # 写 .pixi/sil1209-layout-data/

导出的是**输入**（面积 / 点坐标 / 距离矩阵 + 注释），不是布局结果：R 侧必须
自己跑 treemapify / hclust / pheatmap，T2 才对得上「同一份数据、两套实现」的
口径。Python 侧与示例共用同一批函数（`examples/sil1209/*`），不复制数据。

产物（都不入库，落在 `.pixi/` 下）：

- `treemap-<行号>.csv`：`examples/sil1209/layout_treemap.py` 的 `DATA[行号]` 原表；
- `tree-points.csv`：`layout_tree.py` 的 4 组 × 6 个二维点（`label, x, y`）；
- `heatmap-matrix.csv` / `heatmap-annotations.csv`：`layout_heatmap.py` 的 36×10
  矩阵与行列注释。
"""

from __future__ import annotations

import csv
import importlib.util
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
EXAMPLES = REPO / "examples" / "sil1209"
sys.path.insert(0, str(REPO / "src"))


def _load(module: str) -> Any:
    path = EXAMPLES / f"{module}.py"
    spec = importlib.util.spec_from_file_location(f"sil1209_{module}", path)
    if spec is None or spec.loader is None:  # pragma: no cover - 文件不可读时才发生
        raise RuntimeError(f"无法加载 {path}")
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def _write(path: Path, names: Sequence[str], rows: Iterable[Sequence[object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(names)
        writer.writerows(rows)
    print(f"wrote {path}")


def _f(value: float) -> str:
    """17 位有效数字：R 侧 `read.csv` 读回后与 Python 逐位相同。"""
    return f"{value:.17g}"


def export(directory: Path) -> int:
    directory.mkdir(parents=True, exist_ok=True)

    treemap = _load("layout_treemap")
    for row in treemap.ROWS:
        columns = treemap.DATA[row]
        names = list(columns)
        _write(
            directory / f"treemap-{row}.csv",
            names,
            zip(*(columns[name] for name in names), strict=True),
        )
    _write(
        directory / "treemap-palettes.csv",
        ("row", "key", "colour"),
        (
            (row, key, colour)
            for row, palette in treemap.PALETTES.items()
            for key, colour in palette.items()
        ),
    )

    tree = _load("layout_tree")
    points, labels = tree._points()
    _write(
        directory / "tree-points.csv",
        ("label", "x", "y"),
        (
            (label, _f(float(point[0])), _f(float(point[1])))
            for label, point in zip(labels, points, strict=True)
        ),
    )

    heatmap = _load("layout_heatmap")
    matrix, gene_class, sample_group = heatmap._matrix()
    columns = [f"S{index + 1:02d}" for index in range(matrix.shape[1])]
    _write(
        directory / "heatmap-matrix.csv",
        ("gene", *columns),
        (
            (f"G{index + 1:02d}", *(_f(float(value)) for value in matrix[index]))
            for index in range(matrix.shape[0])
        ),
    )
    _write(
        directory / "heatmap-row-annotations.csv",
        ("gene", "Gene class", "Mean"),
        (
            (
                f"G{index + 1:02d}",
                heatmap.GENE_CLASSES[int(gene_class[index])],
                _f(float(matrix[index].mean())),
            )
            for index in range(matrix.shape[0])
        ),
    )
    _write(
        directory / "heatmap-col-annotations.csv",
        ("sample", "Group"),
        (
            (f"S{index + 1:02d}", heatmap.SAMPLE_GROUPS[int(sample_group[index])])
            for index in range(matrix.shape[1])
        ),
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("用法：export_layout_data.py <输出目录>", file=sys.stderr)
        return 2
    return export(Path(args[0]))


if __name__ == "__main__":
    raise SystemExit(main())
