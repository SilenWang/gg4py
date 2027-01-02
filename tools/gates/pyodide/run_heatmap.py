#!/usr/bin/env python
"""SIL-1431 · 复杂热图同一份代码在 CPython / Pyodide 各跑一遍，写出 IR 摘要。

这个文件**同时**被两个运行时执行（与 `run_cases.py` 同一套路）：

    CPython : PYTHONPATH=src pixi run python tools/gates/pyodide/run_heatmap.py --out a.json
    Pyodide : pixi run node tools/gates/pyodide/run_heatmap.mjs --out b.json

四组同源输入覆盖 stage 8 的验收面：单热图（聚类 + 切分 + 注释 + 图例 +
图层期装饰）、13 种注释轨道、多热图横拼、只拼注释。两端都用
`ggcore.metrics.fallback.TableMetrics`（浏览器里没有 skia / HarfBuzz），
比的是同一份版式 + 同一份几何；每条 case 记 sha256 / 字节数 / 节点数。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
import zlib
from pathlib import Path
from typing import Any

import numpy as np

from gg4py.heatmap import color_ramp2, ggheatmap, ggheatmap_list, heatmap_annotation
from ggcore import ir
from ggcore.composition import Patchwork
from ggcore.metrics.fallback import default_metrics
from ggcore.plot import annotate
from ggcore.plotspec import build_scene

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
SRC = REPO / "src"


def runtime_name() -> str:
    return "pyodide" if sys.platform == "emscripten" else "cpython"


def mat(rows: int, columns: int, *, seed: int, offset: float = 0.0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    matrix = rng.normal(0.0, 0.8, size=(rows, columns)) + offset
    matrix[: rows // 2] += 1.2
    return matrix


def png_bytes(rgb: tuple[int, int, int], size: int = 4) -> bytes:
    """最小 RGB PNG（不依赖 Pillow；Pyodide 里也必须可执行）。"""
    raw = b"".join(b"\x00" + bytes(rgb) * size for _ in range(size))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


def values() -> list[float]:
    return [1.0, 2.5, 1.2, 3.4]


def groups() -> list[list[float]]:
    return [
        [1.0, 2.5, 1.2, 3.4],
        [2.0, 0.8, 2.8, 1.6],
        [0.5, 1.5, 2.5, 3.5],
        [3.2, 2.4, 1.2, 2.0],
    ]


def tracks() -> list[Any]:
    discrete = ["g1", "g2", "g1", "g2"]
    images = [
        png_bytes((0xE4, 0x1A, 0x1C)),
        png_bytes((0x37, 0x7E, 0xB8)),
        png_bytes((0x4D, 0xAF, 0x4A)),
        png_bytes((0x98, 0x4E, 0xA3)),
    ]
    return [
        heatmap_annotation(discrete, type="simple", side="top", name="simple", size=14.0),
        heatmap_annotation(values(), type="points", side="top", name="points", size=14.0),
        heatmap_annotation(
            values(), type="lines", side="top", name="lines", size=14.0, points=True
        ),
        heatmap_annotation(values(), type="barplot", side="top", name="barplot", size=20.0),
        heatmap_annotation(groups(), type="boxplot", side="top", name="boxplot", size=20.0),
        heatmap_annotation(groups(), type="histogram", side="top", name="histogram", size=20.0),
        heatmap_annotation(groups(), type="density", side="top", name="density", size=20.0),
        heatmap_annotation(
            ["alpha", "beta", "gamma", "delta"], type="text", side="top", name="text", size=14.0
        ),
        heatmap_annotation(values(), type="numeric", side="top", name="numeric", size=14.0),
        heatmap_annotation(images, type="image", side="top", name="image", size=20.0),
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
            groups(),
            type="summary",
            side="top",
            name="summary",
            group=["a", "a", "b", "b"],
            size=34.0,
        ),
    ]


def cases() -> dict[str, Any]:
    single_matrix = mat(8, 6, seed=1431)
    annotations_matrix = np.asarray(
        [["a", "b", "c", "d"], ["b", "a", None, "d"], ["c", "d", "a", "b"], ["d", "c", "b", "a"]]
        * 2,
        dtype=object,
    )
    single = ggheatmap(
        single_matrix,
        color=color_ramp2(["#2166AC", "#F7F7F7", "#B2182B"], values=[-2.0, 0.0, 2.0]),
        cluster_rows=True,
        cluster_columns=True,
        row_split=2,
        column_split=2,
        gap_pt=4.0,
        row_names=False,
        column_names=False,
        width=120.0,
        height=120.0,
        annotation=[
            heatmap_annotation(
                ["A", "B", "A", "B", "A", "B"],
                type="simple",
                side="top",
                name="group",
                colors={"A": "#1B9E77", "B": "#D95F02"},
            ),
            heatmap_annotation([*values(), 2.0, 1.0], type="points", side="top", name="score"),
            heatmap_annotation(
                single_matrix.mean(axis=1), type="numeric", side="left", name="mean"
            ),
        ],
        legend={"title": "value", "position": "right"},
        decorations=[
            {
                "layer": annotate(
                    "rect", xmin=1.5, xmax=2.5, ymin=2.5, ymax=3.5, fill=None, colour="#FFD92F"
                ),
                "coords": "cell",
            }
        ],
    )
    annotation_figure = ggheatmap(
        annotations_matrix,
        color={"a": "#1B9E77", "b": "#D95F02", "c": "#7570B3", "d": "#E7298A"},
        na_color="#DDDDDD",
        cluster_rows=False,
        cluster_columns=False,
        row_names=False,
        column_names=False,
        width=80.0,
        height=80.0,
        annotation=tracks(),
        legend=False,
    )
    left = ggheatmap(
        mat(8, 4, seed=1432),
        color=color_ramp2(["#313695", "#FFFFBF", "#A50026"], values=[-2.0, 0.0, 2.0]),
        cluster_rows=False,
        cluster_columns=False,
        row_names=False,
        column_names=False,
        width=70.0,
        height=110.0,
        legend=False,
    )
    right = ggheatmap(
        mat(8, 4, seed=1433),
        color=color_ramp2(["#1B9E77", "#F7F7F7", "#D95F02"], values=[-2.0, 0.0, 2.0]),
        cluster_rows=False,
        cluster_columns=False,
        row_names=False,
        column_names=False,
        width=70.0,
        height=110.0,
        legend=False,
    )
    annotation_only = ggheatmap_list(
        heatmap_annotation(values(), type="points", side="top", name="points", size=14.0),
        heatmap_annotation(values(), type="barplot", side="top", name="barplot", size=24.0),
        heatmap_annotation(
            ["g1", "g2", "g1", "g2"], type="simple", side="top", name="group", size=18.0
        ),
        direction="vertical",
        heights=[1.0, 1.6, 1.2],
    )
    return {
        "heatmap-single": (single, 4.0, 4.0),
        "heatmap-annotations-13": (annotation_figure, 3.4, 5.2),
        "heatmap-list": (ggheatmap_list(left, right), 4.0, 2.4),
        "heatmap-annotation-list": (annotation_only, 3.0, 1.6),
    }


def scene_for(plot: Any, width_in: float, height_in: float) -> ir.Scene:
    metrics = default_metrics()
    if isinstance(plot, Patchwork):
        return plot.to_scene(metrics=metrics, width_in=width_in, height_in=height_in)
    return build_scene({"plot": plot, "size": [width_in, height_in]}, metrics=metrics)


def digest(scene: ir.Scene) -> tuple[str, int, int]:
    data = ir.encode(scene)
    return hashlib.sha256(data).hexdigest(), len(data), sum(1 for _ in ir.walk(scene.root))


def run() -> dict[str, Any]:
    entries: dict[str, Any] = {}
    for name, (plot, width, height) in cases().items():
        data = scene_for(plot, width, height)
        sha, size, nodes = digest(data)
        entries[name] = {"sha256": sha, "bytes": size, "nodes": nodes}
    return {
        "runtime": runtime_name(),
        "python": ".".join(str(part) for part in sys.version_info[:3]),
        "numpy": np.__version__,
        "cbor_backend": ir.CBOR_BACKEND,
        "metrics": type(default_metrics()).__name__,
        "cases": entries,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="复杂热图 → IR 摘要（一个运行时）。")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    report = run()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(
        f"{report['runtime']}: {len(report['cases'])} cases, "
        f"{sum(entry['bytes'] for entry in report['cases'].values())} B, "
        f"backend={report['cbor_backend']} metrics={report['metrics']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
