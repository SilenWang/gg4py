#!/usr/bin/env python
"""SIL-1236：B2 的 R 参考数值对拍（treemapify / dendextend / pheatmap，T3 补证）。

    pixi run examples:sil1209:t2-refs:check   # 逐例复算，打印表格，`--check` 校验
    pixi run examples:sil1209:t2-refs         # 重跑三方对拍并重写 manifest

R 侧产物由 `refs:ext-layout:*` 生成（`tools/refs/layout_*_ref.R`，在各自
`refs-ext-layout-*` 环境里跑），入库到 `examples/sil1209/refs/`：

| 组件 | R 实现 | 比对内容 | 阈值 |
| --- | --- | --- | --- |
| TREEMAP（4 例） | `treemapify` 2.5.x | tile 四边坐标 + 参考 PNG | 坐标 ≤ 1e-9；PNG 2% / 1% |
| TREE（6 例） | `dendextend` + `hclust("average")` | 叶序 + 合并高度 | 叶序逐位；高度 ≤ 1e-9 |
| HEATMAP（1 例） | `pheatmap`（complete + cutree 4/2） | 行/列顺序 | 逐位相等 |

`examples/sil1209/refs/manifest.json` 是入库的机读结论（状态 + 数字），
`--check` 重算后与状态 / 计数交叉校验；浮点只做阈值判定，不做「与上次相同」。
"""

from __future__ import annotations

import csv
import importlib.util
import json
import sys
import tempfile
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

from ggdiff.compare import compare_images  # noqa: E402
from ggdiff.image import load_image  # noqa: E402

EXAMPLES = REPO / "examples" / "sil1209"
REFS = EXAMPLES / "refs"
MANIFEST = REFS / "manifest.json"

#: 计划 §5.3 的 T2 像素门槛（图级 / 均值）。
MAX_FRACTION = 0.02
MAX_MEAN = 0.01
#: 坐标 / 高度的数值门槛（双精度下只留浮点噪声）。
MAX_COORD_DELTA = 1e-9
MAX_HEIGHT_REL = 1e-9

TREEMAP_LABELS = {101: "country", 102: "country", 103: "sector", 134: "item"}
TREEMAP_FILES = {
    101: "treemap-101-r.csv",
    102: "treemap-102-r.csv",
    103: "treemap-103-r.csv",
    134: "treemap-134-r.csv",
}


def _load(module: str) -> Any:
    path = EXAMPLES / f"{module}.py"
    spec = importlib.util.spec_from_file_location(f"sil1209_{module}", path)
    if spec is None or spec.loader is None:  # pragma: no cover - 文件不可读时才发生
        raise RuntimeError(f"无法加载 {path}")
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _floats(row: dict[str, str], names: Sequence[str]) -> tuple[float, ...]:
    return tuple(float(row[name]) for name in names)


# ---------------------------------------------------------------------------
# TREEMAP
# ---------------------------------------------------------------------------


def _treemap_ours(row: int) -> dict[str, tuple[float, float, float, float]]:
    treemap = _load("layout_treemap")
    table = treemap.LAYOUTS[row]()
    label = TREEMAP_LABELS[row]
    labels = table.column(label).values
    edges = [_floats_column(table, name) for name in ("xmin", "xmax", "ymin", "ymax")]
    return {
        str(labels[index]): tuple(column[index] for column in edges) for index in range(len(labels))
    }


def _floats_column(table: Any, name: str) -> list[float]:
    return [float(value) for value in table.column(name).values]


def _treemap_ref(row: int) -> dict[str, tuple[float, float, float, float]]:
    label = TREEMAP_LABELS[row]
    rows = _read_csv(REFS / TREEMAP_FILES[row])
    edges = ("xmin", "xmax", "ymin", "ymax")
    return {row_[label]: _floats(row_, edges) for row_ in rows}


def _reference_png(row: int) -> Path:
    return REFS / f"treemap-{row}-r.png"


def _render_ours(row: int, directory: Path) -> Path:
    from gg4py import ggsave

    treemap = _load("layout_treemap")
    path = directory / f"treemap-{row}-ours.png"
    ggsave(treemap.PLOTS[row](), path, width=4.0, height=4.0, dpi=72)
    return path


def treemap_result(row: int, *, screenshot_dir: Path) -> dict[str, Any]:
    ours = _treemap_ours(row)
    reference = _treemap_ref(row)
    missing = sorted(set(ours) - set(reference))
    extra = sorted(set(reference) - set(ours))
    delta = 0.0
    for label in sorted(set(ours) & set(reference)):
        delta = max(
            delta,
            max(abs(a - b) for a, b in zip(ours[label], reference[label], strict=True)),
        )
    ours_png = _render_ours(row, screenshot_dir)
    ref_png = _reference_png(row)
    fraction: float | None = None
    mean: float | None = None
    if ref_png.is_file():
        diff, _mask, _amount = compare_images(
            load_image(ours_png),
            load_image(ref_png),
            max_fraction=MAX_FRACTION,
            max_mean=MAX_MEAN,
        )
        fraction = diff.image_diff_fraction
        mean = diff.mean_diff
    coordinate_ok = not missing and not extra and delta <= MAX_COORD_DELTA
    pixel_ok = fraction is not None and fraction <= MAX_FRACTION and (mean or 0.0) <= MAX_MEAN
    return {
        "component": "treemap",
        "row": row,
        "tiles": len(ours),
        "missing": missing,
        "extra": extra,
        "max_edge_delta": delta,
        "png_fraction": fraction,
        "png_mean": mean,
        "coordinate_ok": coordinate_ok,
        "pixel_ok": pixel_ok,
        "status": "pass" if coordinate_ok else "fail",
    }


# ---------------------------------------------------------------------------
# TREE
# ---------------------------------------------------------------------------


def tree_result() -> dict[str, Any]:
    tree = _load("layout_tree")
    ours = [tree.TREE.labels[index] for index in tree.TREE.leaf_order()]
    rows = _read_csv(REFS / "tree-hclust-order.csv")
    reference = [row["label"] for row in rows]
    heights = _read_csv(REFS / "tree-hclust-heights.csv")
    ref_heights = [float(row["height"]) for row in heights]
    ours_heights = [float(value) for value in tree.TREE.height[tree.TREE.n_leaves :]]
    if len(ref_heights) != len(ours_heights):
        max_error = float("inf")
    else:
        max_error = max(
            abs(a - b) / max(abs(b), 1e-300) for a, b in zip(ours_heights, ref_heights, strict=True)
        )
    order_ok = ours == reference
    heights_ok = max_error <= MAX_HEIGHT_REL
    return {
        "component": "tree",
        "leaves": len(ours),
        "order_match": order_ok,
        "height_max_rel_error": max_error,
        "status": "pass" if (order_ok and heights_ok) else "fail",
    }


# ---------------------------------------------------------------------------
# HEATMAP
# ---------------------------------------------------------------------------


def heatmap_result() -> dict[str, Any]:
    heatmap = _load("layout_heatmap")
    _, layout, _, _ = heatmap._heatmap()
    rows = _read_csv(REFS / "heatmap-pheatmap.csv")
    ref_rows = [int(row["original"]) - 1 for row in rows if row["kind"] == "row"]
    ref_cols = [int(row["original"]) - 1 for row in rows if row["kind"] == "col"]
    # 缝隙不比：pheatmap 1.0.13 的返回值不暴露 gaps（见 `layout_heatmap_ref.R`），
    # 缝隙位置由 `refs:heatmap` 的 base R 夹具守；这里只把我们的值打出来备查。
    return {
        "component": "heatmap",
        "row_order_match": list(layout.row_order) == ref_rows,
        "col_order_match": list(layout.col_order) == ref_cols,
        "gaps_row": list(layout.gaps_row),
        "gaps_col": list(layout.gaps_col),
        "status": "pass"
        if (list(layout.row_order) == ref_rows and list(layout.col_order) == ref_cols)
        else "fail",
    }


# ---------------------------------------------------------------------------
# manifest / CLI
# ---------------------------------------------------------------------------


def build_manifest() -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="sil1209-refs-") as temporary:
        directory = Path(temporary)
        treemap = [treemap_result(row, screenshot_dir=directory) for row in sorted(TREEMAP_FILES)]
    return {
        "signature": "sil1209-layout-refs/1",
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        # 归口口径：33 例 T2 = 0 / T3 = 33。本文件的坐标 / 数值对拍与 4 张参考 PNG
        # 都是 T3 的补证，不构成 T2（像素腿 6.99–48.28% 未过 2%）。
        "tier": "T3",
        "note": "T2 = 0 / T3 = 33；数值 / 坐标对拍与参考 PNG 为 T3 的补证，不构成 T2",
        "thresholds": {
            "coordinate_delta": MAX_COORD_DELTA,
            "height_relative": MAX_HEIGHT_REL,
            "png_fraction": MAX_FRACTION,
            "png_mean": MAX_MEAN,
        },
        "treemap": treemap,
        "tree": tree_result(),
        "heatmap": heatmap_result(),
    }


def _print_table(manifest: dict[str, Any]) -> None:
    print("| 组件 | 例 | 比对 | 实测 | 结论 |")
    print("| --- | ---: | --- | --- | --- |")
    for item in manifest["treemap"]:
        print(
            f"| TREEMAP | {item['row']} | {item['tiles']} 个 tile 四边坐标 |"
            f" max\\|Δ\\| = {item['max_edge_delta']:.3g} |"
            f" {'✅' if item['coordinate_ok'] else '❌'}"
            f"（PNG {item['png_fraction']:.3%} / {item['png_mean']:.3%}） |"
            if item["png_fraction"] is not None
            else f"| TREEMAP | {item['row']} | 坐标 | {item['max_edge_delta']:.3g} |"
            f" {'✅' if item['coordinate_ok'] else '❌'}（无 PNG） |"
        )
    tree = manifest["tree"]
    print(
        f"| TREE | 6 | 叶序 + {tree['leaves'] - 1} 个合并高度 |"
        f" 叶序{'逐位一致' if tree['order_match'] else '不一致'}，"
        f"高度相对误差 {tree['height_max_rel_error']:.3g} |"
        f" {'✅' if tree['status'] == 'pass' else '❌'} |"
    )
    heatmap = manifest["heatmap"]
    print(
        f"| HEATMAP | 1 | 行/列顺序（gaps 由 base R 夹具守） |"
        f" 行序{'一致' if heatmap['row_order_match'] else '不一致'}，"
        f"列序{'一致' if heatmap['col_order_match'] else '不一致'}，"
        f"gaps_row={heatmap['gaps_row']}，gaps_col={heatmap['gaps_col']} |"
        f" {'✅' if heatmap['status'] == 'pass' else '❌'} |"
    )


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    check = "--check" in args
    if not REFS.is_dir():
        print(f"{REFS.relative_to(REPO)} 不存在：先跑 R 侧参考产线", file=sys.stderr)
        return 2
    manifest = build_manifest()
    _print_table(manifest)
    failures = [item for item in manifest["treemap"] if item["status"] != "pass"]
    if manifest["tree"]["status"] != "pass":
        failures.append(manifest["tree"])
    if manifest["heatmap"]["status"] != "pass":
        failures.append(manifest["heatmap"])

    if check:
        if not MANIFEST.is_file():
            print(f"{MANIFEST.relative_to(REPO)} 不存在", file=sys.stderr)
            return 1
        recorded = json.loads(MANIFEST.read_text(encoding="utf-8"))
        if recorded.get("signature") != manifest["signature"]:
            print("manifest 签名不一致（由旧版本生成）", file=sys.stderr)
            failures.append("signature")
        recorded_rows = {item["row"]: item["status"] for item in recorded.get("treemap", [])}
        for item in manifest["treemap"]:
            if recorded_rows.get(item["row"]) != item["status"]:
                failures.append(f"treemap {item['row']}")
        for component in ("tree", "heatmap"):
            if recorded.get(component, {}).get("status") != manifest[component]["status"]:
                failures.append(component)
    else:
        REFS.mkdir(parents=True, exist_ok=True)
        MANIFEST.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"wrote {MANIFEST.relative_to(REPO)}")

    if failures:
        print(f"R 参考对拍失败：{failures}", file=sys.stderr)
        return 1
    print("R 参考对拍全过（T3 补证；treemapify / dendextend+hclust / pheatmap）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
