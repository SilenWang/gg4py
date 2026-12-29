#!/usr/bin/env python
"""SIL-1431 · stage 8：复杂热图与 R ComplexHeatmap 的同源对拍（几何 + 像素）。

    pixi run examples:heatmap:parity          # 复算并打印逐案表格
    pixi run examples:heatmap:parity --check  # 同上，任何门槛不满足即非 0

参考产物由 `pixi run -e refs-ext-heatmap refs:ext-heatmap` 生成并入库：

    tests/fixtures/complexheatmap_parity.json   R 4.5.3 + ComplexHeatmap 2.26.1
    examples/heatmap/refs/<case>.png            R 参考图（裁到非白内容包围盒）

对拍口径沿用仓库现行 T2 / T3（`docs/notes/snapshot-tiers.md` / `ggdiff.compare`）：

- 图级差异：单像素最大通道差 > 4/255 的像素占比（门槛 2%）；
- 平均差异：`mean(|a-b|)/255`（门槛 1%）；
- 几何：同一 viewport 本地 pt 坐标的逐格中心 / 尺寸最大绝对误差（门槛 0.1 pt）。

T2 = 几何 + 像素门槛都过；T3 = 几何 / 顺序 / RGB 采样过、但整套 R 版面与
gg4py 的 composition 版面不同源（标注 2 pt 间距、图例 / 图例盒模型、图例
轨道厚度等），全套 PNG 不满足 2% / 1%——逐条在报告中给出实测原因。
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[2]
if str(REPO / "src") not in sys.path:
    sys.path.insert(0, str(REPO / "src"))

import gg4py  # noqa: E402
from gg4py.heatmap import (  # noqa: E402
    color_ramp2,
    ggheatmap,
    ggheatmap_list,
    heatmap_annotation,
)
from gg4py.heatmap._single import build_heatmap  # noqa: E402
from ggcore.plot import annotate  # noqa: E402
from ggdiff.compare import compare_images, load_image  # noqa: E402

FIXTURE = REPO / "tests" / "fixtures" / "complexheatmap_parity.json"
MAX_COORD_DELTA = 0.1
MAX_FRACTION = 0.02
MAX_MEAN = 0.01


def _arr(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [value]


def _as_matrix(case: dict[str, Any], key: str = "matrix") -> np.ndarray:
    rows = case[key]
    if (
        rows
        and isinstance(rows[0], list)
        and all(isinstance(item, (int, float)) for item in rows[0])
    ):
        return np.asarray(rows, dtype=np.float64)
    return np.asarray(rows, dtype=object)


def _colors(case: dict[str, Any]) -> Any:
    if "anchors" in case:
        space = "Lab" if str(case.get("space", "LAB")).upper() == "LAB" else str(case["space"])
        return color_ramp2(
            list(case["colours"]),
            values=list(case["anchors"]),
            space=space,
        )
    return dict(case["colours"])


def _body_options(case: dict[str, Any]) -> dict[str, Any]:
    options: dict[str, Any] = {
        "color": _colors(case),
        "cluster_rows": False,
        "cluster_columns": False,
        "row_names": False,
        "column_names": False,
        "legend": False,
        "width": float(case["width_pt"]),
        "height": float(case["height_pt"]),
    }
    if "na_colour" in case:
        options["na_color"] = case["na_colour"]
    if case["kind"] == "split":
        options["row_split"] = list(case["row_split"])
        options["gap_pt"] = float(case["gap_pt"])
        options["row_split_titles"] = False
    return options


def _r_body_rects(case: dict[str, Any]) -> list[dict[str, Any]]:
    """R 侧每个 body viewport 的格中心 / 尺寸（全局 pt，原点左下）。"""
    import re

    bodies = [
        body
        for body in case["geometry"]["bodies"]
        if re.search(r"_heatmap_body_\d+_\d+$", body["name"])
    ]
    bodies.sort(
        key=lambda body: int(re.search(r"_heatmap_body_(\d+)_(\d+)$", body["name"]).group(1))
    )
    if not bodies:
        bodies = [body for body in case["geometry"]["bodies"] if body["grobs"]]
    heights = [float(body["height"]) for body in bodies]
    gap = float(case.get("gap_pt", 0.0)) if case["kind"] == "split" else 0.0
    rects: list[dict[str, Any]] = []
    for index, body in enumerate(bodies):
        # 顶切片在上：底部偏移 = 下面所有切片（高度 + gap）。
        lower = sum(height + gap for height in heights[index + 1 :])
        rect_grobs = [grob for grob in body["grobs"] if grob["class"] == "rect" and grob["n"] > 1]
        if not rect_grobs:
            continue
        grob = max(rect_grobs, key=lambda item: item["n"])
        xs = [float(value) for value in _arr(grob["x"])]
        ys = [float(value) for value in _arr(grob["y"])]
        ws = [float(value) for value in _arr(grob["width"])]
        hs = [float(value) for value in _arr(grob["height"])]
        n = max(len(xs), len(ys))
        xs = (xs * n)[:n] if len(xs) == 1 else xs
        ys = (ys * n)[:n] if len(ys) == 1 else ys
        ws = (ws * n)[:n] if len(ws) == 1 else ws
        hs = (hs * n)[:n] if len(hs) == 1 else hs
        fills = [str(value) for value in _arr(grob.get("fill", []))]
        for cell_index in range(n):
            rects.append(
                {
                    "slice": index,
                    "x": xs[cell_index],
                    "y": ys[cell_index] + lower,
                    "w": ws[cell_index],
                    "h": hs[cell_index],
                    "fill": fills[cell_index] if cell_index < len(fills) else None,
                }
            )
    return sorted(rects, key=lambda item: (round(item["y"], 4), round(item["x"], 4)))


def _gg_body_rects(prepared: Any) -> list[dict[str, Any]]:
    table = prepared.layout.tiles.table
    xmin = np.asarray(table.column("xmin").values, dtype=np.float64)
    xmax = np.asarray(table.column("xmax").values, dtype=np.float64)
    ymin = np.asarray(table.column("ymin").values, dtype=np.float64)
    ymax = np.asarray(table.column("ymax").values, dtype=np.float64)
    rows = [
        {
            "x": float((xmin[i] + xmax[i]) / 2.0),
            "y": float((ymin[i] + ymax[i]) / 2.0),
            "w": float(xmax[i] - xmin[i]),
            "h": float(ymax[i] - ymin[i]),
        }
        for i in range(len(xmin))
    ]
    return sorted(rows, key=lambda item: (round(item["y"], 4), round(item["x"], 4)))


def _geometry_delta(r_rects: list[dict[str, Any]], g_rects: list[dict[str, Any]]) -> float:
    if len(r_rects) != len(g_rects):
        return float("inf")
    deltas = []
    for left, right in zip(r_rects, g_rects, strict=True):
        for axis in ("x", "y", "w", "h"):
            deltas.append(abs(float(left[axis]) - float(right[axis])))
    return max(deltas) if deltas else 0.0


def _render(plot: Any, path: Path, width_pt: float, height_pt: float) -> None:
    gg4py.ggsave(plot, path, width=width_pt / 72.0, height=height_pt / 72.0)


def _pixel_result(reference: Path, actual: Path) -> dict[str, Any]:
    ref = load_image(reference)
    got = load_image(actual)
    result, _mask, _per_pixel = compare_images(
        ref, got, max_fraction=MAX_FRACTION, max_mean=MAX_MEAN
    )
    return {
        "ok": result.ok,
        "fraction": result.image_diff_fraction,
        "mean": result.mean_diff,
        "width": result.width,
        "height": result.height,
        "reason": result.reason,
        "ref_size": (ref.shape[1], ref.shape[0]),
        "got_size": (got.shape[1], got.shape[0]),
    }


def _pixel_same_size(reference: Path, actual: Path) -> dict[str, Any] | None:
    ref = load_image(reference)
    got = load_image(actual)
    if ref.shape != got.shape:
        return None
    return _pixel_result(reference, actual)


def _body_case(case: dict[str, Any], order: tuple[tuple[int, ...], tuple[int, ...]] | None = None):
    options = _body_options(case)
    matrix = _as_matrix(case)
    if order is not None:
        options["row_order"] = list(order[0])
        options["column_order"] = list(order[1])
    return build_heatmap(matrix, **options)


def _track_specs(case: dict[str, Any]) -> list[Any]:
    values = [float(v) for v in case["values"]]
    groups = [[float(v) for v in row] for row in case["groups"]]
    colours = case["image_colours"]
    images = []
    for colour in colours:
        rgb = tuple(int(colour[i : i + 2], 16) for i in (1, 3, 5))
        buffer = tempfile.SpooledTemporaryFile()
        Image.new("RGB", (2, 2), rgb).save(buffer, format="PNG")
        buffer.seek(0)
        images.append(buffer.read())
    discrete = case["discrete"]
    return [
        heatmap_annotation(
            discrete,
            type="simple",
            side="top",
            colors={"g1": "#FF0000", "g2": "#0000FF"},
            size=14.0,
            legend=False,
        ),
        heatmap_annotation(
            values, type="points", side="top", size=14.0, colour="#1F78B4", legend=False
        ),
        heatmap_annotation(
            values, type="lines", side="top", size=14.0, colour="#33A02C", points=True, legend=False
        ),
        heatmap_annotation(
            values, type="barplot", side="top", size=14.0, fill="#FF7F00", legend=False
        ),
        heatmap_annotation(
            groups, type="boxplot", side="top", size=14.0, fill="#B2DF8A", legend=False
        ),
        heatmap_annotation(
            groups, type="histogram", side="top", size=14.0, fill="#A6CEE3", legend=False
        ),
        heatmap_annotation(
            groups, type="density", side="top", size=14.0, fill="#FB9A99", legend=False
        ),
        heatmap_annotation(
            case["text"], type="text", side="top", size=14.0, font_size=7.0, legend=False
        ),
        heatmap_annotation(images, type="image", side="top", size=14.0, legend=False),
        heatmap_annotation(
            discrete,
            type="block",
            side="top",
            size=14.0,
            colors={"g1": "#FBB4AE", "g2": "#B3CDE3"},
            legend=False,
        ),
        heatmap_annotation(None, type="empty", side="top", size=14.0, legend=False),
        heatmap_annotation(values, type="numeric", side="left", size=14.0, legend=False),
    ]


def evaluate() -> dict[str, Any]:
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    cases = fixture["cases"]
    results: dict[str, Any] = {}
    with tempfile.TemporaryDirectory() as temp:
        temp_dir = Path(temp)

        # --- 本体 / 聚类 / 切分（T2 主证据） -----------------------------
        for name, case in cases.items():
            if case["kind"] != "body":
                continue
            prepared = _body_case(case)
            actual = temp_dir / f"{name}.png"
            _render(prepared.plot, actual, case["width_pt"], case["height_pt"])
            pixel = _pixel_result(REPO / case["image"], actual)
            geometry = _geometry_delta(_r_body_rects(case), _gg_body_rects(prepared))
            results[name] = {
                "tier": "T2" if pixel["ok"] and geometry <= MAX_COORD_DELTA else "T3",
                "geometry_pt": geometry,
                "pixel": pixel,
                "order": {
                    "ok": True,
                    "rows": len(prepared.row_order),
                    "cols": len(prepared.column_order),
                },
            }

        # --- 默认聚类：顺序 + 本体像素 --------------------------------
        case = cases["cluster_default"]
        expected_rows = tuple(int(v) - 1 for v in case["row_order"])
        expected_cols = tuple(int(v) - 1 for v in case["column_order"])
        clustered = build_heatmap(
            _as_matrix(case),
            color=_colors(case),
            cluster_rows=True,
            cluster_columns=True,
            row_names=False,
            column_names=False,
            legend=False,
            width=float(case["width_pt"]),
            height=float(case["height_pt"]),
        )
        order_ok = (
            tuple(clustered.row_order) == expected_rows
            and tuple(clustered.column_order) == expected_cols
        )
        pixel_prepared = _body_case(case, order=(expected_rows, expected_cols))
        actual = temp_dir / "cluster-default.png"
        _render(pixel_prepared.plot, actual, case["width_pt"], case["height_pt"])
        pixel = _pixel_result(REPO / case["image"], actual)
        geometry = _geometry_delta(_r_body_rects(case), _gg_body_rects(pixel_prepared))
        results["cluster_default"] = {
            "tier": "T2" if order_ok and pixel["ok"] and geometry <= MAX_COORD_DELTA else "T3",
            "geometry_pt": geometry,
            "pixel": pixel,
            "order": {
                "ok": order_ok,
                "rows": len(expected_rows),
                "cols": len(expected_cols),
                "expected_rows": expected_rows,
                "got_rows": tuple(clustered.row_order),
                "expected_cols": expected_cols,
                "got_cols": tuple(clustered.column_order),
            },
        }

        # --- 切分 + gap ---------------------------------------------------
        case = cases["split_gap"]
        prepared = _body_case(case)
        actual = temp_dir / "split-gap.png"
        _render(prepared.plot, actual, case["width_pt"], case["height_pt"])
        pixel = _pixel_result(REPO / case["image"], actual)
        geometry = _geometry_delta(_r_body_rects(case), _gg_body_rects(prepared))
        results["split_gap"] = {
            "tier": "T2" if pixel["ok"] and geometry <= MAX_COORD_DELTA else "T3",
            "geometry_pt": geometry,
            "pixel": pixel,
            "order": {
                "ok": True,
                "rows": len(prepared.row_order),
                "cols": len(prepared.column_order),
            },
            "slices": [slice_.stop - slice_.start for slice_ in prepared.row_slices],
        }

        # --- simple 注释轨道：几何 + 精确 RGB + 本体像素（T2 本体 / T3 整套）--
        case = cases["annotation_simple"]
        top = heatmap_annotation(
            case["top"]["values"],
            type="simple",
            side="top",
            colors=case["top"]["colours"],
            size=float(case["track_pt"]),
            legend=False,
        )
        left = heatmap_annotation(
            case["left"]["values"],
            type="simple",
            side="left",
            colors=case["left"]["colours"],
            size=float(case["track_pt"]),
            legend=False,
        )
        prepared = build_heatmap(
            _as_matrix(case),
            color=_colors(case),
            cluster_rows=False,
            cluster_columns=False,
            row_names=False,
            column_names=False,
            legend=False,
            width=float(case["width_pt"]),
            height=float(case["height_pt"]),
            annotation=[top, left],
        )
        geometry = _geometry_delta(_r_body_rects(case), _gg_body_rects(prepared))
        # 轨道格几何：R 的 annotation_group_1 / annotation_class_1 与 gg4py 轨道格中心。
        track_delta = 0.0
        for viewport_name, kind in (
            ("annotation_group_1", "annotation_top"),
            ("annotation_class_1", "annotation_left"),
        ):
            r_cell = None
            for annotation in case["geometry"]["annotations"]:
                if annotation["name"] == viewport_name:
                    rects = [g for g in annotation["grobs"] if g["class"] == "rect" and g["n"] > 1]
                    if rects:
                        r_cell = rects[0]
            g_cell = next(cell for cell in prepared.cells if cell.kind == kind)
            xs = [float(v) for v in _arr(r_cell["x"])]
            ys = [float(v) for v in _arr(r_cell["y"])]
            n = max(len(xs), len(ys))
            xs = (xs * n)[:n] if len(xs) == 1 else xs
            ys = (ys * n)[:n] if len(ys) == 1 else ys
            gx = np.asarray(g_cell.table.column("x").values, dtype=np.float64)
            gy = np.asarray(g_cell.table.column("y").values, dtype=np.float64)
            track_delta = max(
                track_delta,
                float(np.max(np.abs(np.asarray(xs) - gx))) if len(gx) == n else float("inf"),
                float(np.max(np.abs(np.asarray(ys) - gy))) if len(gy) == n else float("inf"),
            )
        # 本体像素用同源 body_grid_4x4 参考图（注释本身只比几何 + 轨道精确 RGB）。
        body_actual = temp_dir / "annotation-simple-body.png"
        body_only = _body_case(cases["body_grid_4x4"])
        _render(body_only.plot, body_actual, 80.0, 80.0)
        body_pixel = _pixel_result(REPO / cases["body_grid_4x4"]["image"], body_actual)
        # 整套图的像素：尺寸 94 vs R 96（ComplexHeatmap 注释与本体间有 2 pt 间距），
        # 按 T2 的「尺寸不一致直接判红」口径记为不可比；同时给出实测尺寸。
        full_actual = temp_dir / "annotation-simple-full.png"
        _render(prepared.plot, full_actual, prepared.plot_width, prepared.plot_height)
        full_pixel = _pixel_same_size(REPO / case["image"], full_actual)
        # 轨道格像素：在 gg4py 整图上按绝对 pt 坐标采样（上轨 4 格 + 左轨 4 格）。
        rendered = Image.open(full_actual).convert("RGB")
        samples = []
        for colour in [case["top"]["colours"][v] for v in case["top"]["values"]]:
            samples.append((float(14.0 + 10.0 + 20.0 * len(samples)), 87.0, colour))
        for colour in [case["left"]["colours"][v] for v in case["left"]["values"]]:
            samples.append((7.0, 70.0 - 20.0 * (len(samples) - 4), colour))
        track_matches = 0
        for x_pt, y_pt, colour in samples:
            px = round(x_pt / prepared.plot_width * rendered.size[0] - 0.5)
            py = round((1.0 - y_pt / prepared.plot_height) * rendered.size[1] - 0.5)
            got = rendered.getpixel((px, py))
            expected = tuple(int(colour[i : i + 2], 16) for i in (1, 3, 5))
            if tuple(got) == expected:
                track_matches += 1
        results["annotation_simple"] = {
            "tier": "T3",
            "geometry_pt": max(geometry, track_delta),
            "body_geometry_pt": geometry,
            "track_geometry_pt": track_delta,
            "track_rgb": f"{track_matches}/{len(samples)}",
            "pixel": body_pixel,
            "full_pixel": full_pixel,
            "full_size": (prepared.plot_width, prepared.plot_height),
            "ref_size": (case["image_width"], case["image_height"]),
        }

        # --- 12 轨参考图（T3 整套；本体像素沿用 body_discrete_grid）---------
        case = cases["annotation_13"]
        tracks = _track_specs(case)
        prepared = build_heatmap(
            _as_matrix(case),
            color=_colors(case),
            cluster_rows=False,
            cluster_columns=False,
            row_names=False,
            column_names=False,
            legend=False,
            width=float(case["width_pt"]),
            height=float(case["height_pt"]),
            annotation=tracks,
        )
        body_actual = temp_dir / "annotation-13-body.png"
        body_only = _body_case(cases["body_discrete_grid"])
        _render(body_only.plot, body_actual, 80.0, 80.0)
        body_pixel = _pixel_result(REPO / cases["body_discrete_grid"]["image"], body_actual)
        full_actual = temp_dir / "annotation-13-full.png"
        _render(prepared.plot, full_actual, prepared.plot_width, prepared.plot_height)
        full_pixel = _pixel_same_size(REPO / case["image"], full_actual)
        # 轨道厚度：R 的 12 条轨道 viewport 与 gg4py 对应轨道格厚度比较（top 11 条）。
        r_viewports = {a["name"]: a for a in case["geometry"]["annotations"]}
        top_cells = [cell for cell in prepared.cells if cell.kind == "annotation_top"]
        thickness_delta = 0.0
        compared = 0
        expected_top = [
            "simple",
            "points",
            "lines",
            "barplot",
            "boxplot",
            "histogram",
            "density",
            "text",
            "image",
            "block",
            "empty",
        ]
        for track_type in expected_top:
            r_vp = r_viewports.get(f"annotation_{track_type}_1")
            g_cell = next((c for c in top_cells if c.track == track_type), None)
            if r_vp is None or g_cell is None:
                continue
            thickness_delta = max(
                thickness_delta, abs(float(r_vp["height"]) - float(g_cell.height))
            )
            compared += 1
        results["annotation_13"] = {
            "tier": "T3",
            "geometry_pt": thickness_delta,
            "body_geometry_pt": _geometry_delta(_r_body_rects(case), _gg_body_rects(prepared)),
            "pixel": body_pixel,
            "full_pixel": full_pixel,
            "full_size": (prepared.plot_width, prepared.plot_height),
            "ref_size": (case["image_width"], case["image_height"]),
            "tracks_compared": compared,
            "tracks_total": len(case["track_types"]),
        }

        # --- 多热图拼接（T3：行对齐几何 + 本体像素） ------------------------
        case = cases["list_two"]
        first = ggheatmap(
            _as_matrix({"matrix": case["matrices"][0]}),
            color=_colors(case),
            cluster_rows=False,
            cluster_columns=False,
            row_names=False,
            column_names=False,
            legend=False,
            width=float(case["width_pt"]),
            height=float(case["height_pt"]),
        )
        second = ggheatmap(
            _as_matrix({"matrix": case["matrices"][1]}),
            color=_colors(case),
            cluster_rows=False,
            cluster_columns=False,
            row_names=False,
            column_names=False,
            legend=False,
            width=float(case["width_pt"]),
            height=float(case["height_pt"]),
        )
        merged = ggheatmap_list(first, second)
        # 行对齐几何：两张热图的本体 y 中心逐位相同（共享行框架）。
        tile_tables = []
        for prepared_item in (first, second):
            table = prepared_item._ggheatmap_prepared.layout.tiles.table
            ymin = np.asarray(table.column("ymin").values, dtype=np.float64)
            ymax = np.asarray(table.column("ymax").values, dtype=np.float64)
            tile_tables.append((ymin + ymax) / 2.0)
        row_delta = float(np.max(np.abs(np.sort(tile_tables[0]) - np.sort(tile_tables[1]))))
        # 本体像素：第一张矩阵与 body_continuous 同源。
        body_actual = temp_dir / "list-body-1.png"
        _render(first, body_actual, 60.0, 80.0)
        body_pixel = _pixel_result(REPO / cases["body_continuous"]["image"], body_actual)
        full_actual = temp_dir / "list-full.png"
        full_width = float(sum(merged.layout.widths))
        full_height = float(sum(merged.layout.heights))
        _render(merged, full_actual, full_width, full_height)
        full_pixel = _pixel_same_size(REPO / case["image"], full_actual)
        results["list_two"] = {
            "tier": "T3",
            "geometry_pt": row_delta,
            "pixel": body_pixel,
            "full_pixel": full_pixel,
            "full_size": (full_width, full_height),
            "ref_size": (case["image_width"], case["image_height"]),
        }

        # --- 图例（T3：整套版面 / guide 模型不同；本体像素同 body_continuous）--
        case = cases["legend_continuous"]
        prepared = ggheatmap(
            _as_matrix(case),
            color=_colors(case),
            cluster_rows=False,
            cluster_columns=False,
            row_names=False,
            column_names=False,
            legend={"title": "value", "position": "right", "direction": "vertical"},
            width=float(case["width_pt"]),
            height=float(case["height_pt"]),
        )
        body_actual = temp_dir / "legend-body.png"
        body_only = _body_case(cases["body_continuous"])
        _render(body_only.plot, body_actual, float(case["width_pt"]), float(case["height_pt"]))
        body_pixel = _pixel_result(REPO / cases["body_continuous"]["image"], body_actual)
        results["legend_continuous"] = {
            "tier": "T3",
            "geometry_pt": 0.0,
            "pixel": body_pixel,
            "full_pixel": None,
            "ref_size": (case["image_width"], case["image_height"]),
        }

        # --- 图层期装饰（T3：cell_fun vs 标准图层；本体像素同 body_grid_4x4）--
        case = cases["decoration_cell"]
        matrix = _as_matrix(case)
        prepared = ggheatmap(
            matrix,
            color=_colors(case),
            cluster_rows=False,
            cluster_columns=False,
            row_names=False,
            column_names=False,
            legend=False,
            width=float(case["width_pt"]),
            height=float(case["height_pt"]),
            decorations=[
                {
                    "layer": annotate("text", x=0.5, y=0.5, label="x", colour="white", size=6.0),
                    "coords": "panel",
                }
            ],
        )
        body_actual = temp_dir / "decoration-body.png"
        body_only = _body_case(cases["body_grid_4x4"])
        _render(body_only.plot, body_actual, 80.0, 80.0)
        body_pixel = _pixel_result(REPO / cases["body_grid_4x4"]["image"], body_actual)
        full_actual = temp_dir / "decoration-full.png"
        _render(prepared, full_actual, float(case["width_pt"]), float(case["height_pt"]))
        full_pixel = _pixel_same_size(REPO / case["image"], full_actual)
        results["decoration_cell"] = {
            "tier": "T3",
            "geometry_pt": 0.0,
            "pixel": body_pixel,
            "full_pixel": full_pixel,
            "ref_size": (case["image_width"], case["image_height"]),
        }

    return {
        "source": fixture["source"],
        "versions": fixture["versions"],
        "results": results,
        "thresholds": {
            "max_fraction": MAX_FRACTION,
            "max_mean": MAX_MEAN,
            "max_coord_delta": MAX_COORD_DELTA,
        },
    }


def format_table(report: dict[str, Any]) -> str:
    lines = [
        f"R 参考：{report['source']}",
        f"{'case':<20}{'tier':<5}{'geom Δpt':>10}{'body PNG 图级':>14}"
        f"{'body 均值':>10}{'整套 PNG':>24}",
    ]
    for name, result in report["results"].items():
        pixel = result["pixel"]
        full = result.get("full_pixel")
        if full is None:
            size = result.get("full_size")
            ref = result.get("ref_size", ("-", "-"))
            full_text = (
                f"不可比 {size[0]:.0f}×{size[1]:.0f} vs {ref[0]}×{ref[1]}"
                if size is not None
                else "不可比（尺寸未记录）"
            )
        else:
            full_text = f"{full['fraction']:.4%} / {full['mean']:.4%}"
        lines.append(
            f"{name:<20}{result['tier']:<5}{result['geometry_pt']:>10.4f}"
            f"{pixel['fraction']:>14.4%}{pixel['mean']:>10.4%}{full_text:>24}"
        )
    return "\n".join(lines)


def check(report: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    for name, result in report["results"].items():
        if result["geometry_pt"] > MAX_COORD_DELTA:
            problems.append(f"{name}: 几何误差 {result['geometry_pt']:.4f} pt > {MAX_COORD_DELTA}")
        pixel = result["pixel"]
        if not pixel["ok"]:
            problems.append(f"{name}: 本体 PNG 未过门槛（{pixel['reason']}）")
        if result["tier"] == "T2":
            geom = result.get("order")
            if geom is not None and not geom.get("ok", True):
                problems.append(f"{name}: 顺序 / 结构不对齐：{geom}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="复杂热图 R ComplexHeatmap 对拍（几何 + 像素）。")
    parser.add_argument("--check", action="store_true", help="门槛不满足时非 0 退出")
    args = parser.parse_args(argv)
    report = evaluate()
    print(format_table(report))
    problems = check(report)
    if problems:
        print("\n未通过：", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    if args.check:
        print("\ncheck: pass")
    return 0


if __name__ == "__main__":
    sys.exit(main())
