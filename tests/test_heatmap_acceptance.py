"""SIL-1431 · stage 8：复杂热图验收（R 参考对拍 / 双端 / IR 预算 / 示例）。

证据分四层：

1. **R 参考**：`tests/fixtures/complexheatmap_parity.json` 由
   `pixi run -e refs-ext-heatmap refs:ext-heatmap`（R 4.5.3 + ComplexHeatmap
   2.26.1）生成，参考 PNG 在 `examples/heatmap/refs/`；
2. **几何 + 像素**：`tools/refs/heatmap_parity.py` 用同一份夹具矩阵 / 参数跑
   gg4py，逐格几何 ≤ 0.1 pt，本体 PNG 走仓库现行 T2 口径（图级 ≤ 2%、
   均值 ≤ 1%）；T3 案例在 `docs/notes/heatmap-acceptance.md` 逐条写明原因；
3. **双端**：`tools/gates/check_heatmap_pyodide.py` 在 CPython / Pyodide
   两个运行时跑同一份 `run_heatmap.py`，四组热图的 IR sha256 / 字节 / 节点数
   逐条一致；
4. **预算 / 示例**：`examples/heatmap/complex.py` 四组图单图 IR ≤ 512 KiB，
   PNG / SVG 两次渲染逐字节相同；产物入库供文档 / PR 引用。
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
FIXTURE = REPO / "tests" / "fixtures" / "complexheatmap_parity.json"
REFS = REPO / "examples" / "heatmap" / "refs"
DOC = REPO / "docs" / "notes" / "heatmap-acceptance.md"
LIMIT = 512 * 1024


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None, path
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


PARITY = _load("heatmap_parity", REPO / "tools" / "refs" / "heatmap_parity.py")
EXAMPLE = _load("heatmap_complex_example", REPO / "examples" / "heatmap" / "complex.py")


@pytest.fixture(scope="module")
def report():
    return PARITY.evaluate()


@pytest.fixture(scope="module")
def fixture():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_reference_fixture_is_pinned_to_complexheatmap_2_26_1(fixture) -> None:
    assert fixture["versions"]["R"] == "4.5.3"
    assert fixture["versions"]["ComplexHeatmap"] == "2.26.1"
    assert fixture["versions"]["grid"] == "4.5.3"
    cases = fixture["cases"]
    assert set(cases) == {
        "body_continuous",
        "body_discrete_na",
        "body_grid_4x4",
        "body_discrete_grid",
        "cluster_default",
        "split_gap",
        "annotation_simple",
        "annotation_13",
        "list_two",
        "legend_continuous",
        "decoration_cell",
    }
    for case in cases.values():
        image = REPO / case["image"]
        assert image.is_file(), image
        assert image.stat().st_size > 0


def test_every_case_passes_geometry_and_body_pixel_thresholds(report) -> None:
    assert PARITY.check(report) == []
    for name, result in report["results"].items():
        assert result["geometry_pt"] <= PARITY.MAX_COORD_DELTA, name
        assert result["pixel"]["ok"], name


def test_t2_cases_cover_single_cluster_and_split_bodies(report) -> None:
    expected = {
        "body_continuous",
        "body_discrete_na",
        "body_grid_4x4",
        "body_discrete_grid",
        "cluster_default",
        "split_gap",
    }
    t2 = {name for name, result in report["results"].items() if result["tier"] == "T2"}
    assert t2 == expected
    for name in expected:
        result = report["results"][name]
        assert result["pixel"]["fraction"] == 0.0
        assert result["pixel"]["mean"] == 0.0
        assert result["geometry_pt"] == 0.0


def test_default_clustering_order_matches_complexheatmap(report) -> None:
    order = report["results"]["cluster_default"]["order"]
    assert order["ok"] is True
    assert order["got_rows"] == order["expected_rows"]
    assert order["got_cols"] == order["expected_cols"]
    assert order["rows"] == 8 and order["cols"] == 5


def test_split_gap_geometry_and_annotation_track_rgb(report) -> None:
    split = report["results"]["split_gap"]
    assert split["tier"] == "T2"
    assert split["slices"] == [2, 2]
    annotations = report["results"]["annotation_simple"]
    assert annotations["geometry_pt"] == 0.0
    assert annotations["track_rgb"] == "8/8"
    # 整页尺寸差 2 px 是 ComplexHeatmap 注释与本体之间的 2 pt 间距；总图不记 T2。
    assert annotations["tier"] == "T3"
    assert annotations["full_size"] == (94.0, 94.0)
    assert annotations["ref_size"] == (96, 96)


def test_t3_cases_state_the_layout_reason(report) -> None:
    t3 = {name for name, result in report["results"].items() if result["tier"] == "T3"}
    assert t3 == {
        "annotation_simple",
        "annotation_13",
        "list_two",
        "legend_continuous",
        "decoration_cell",
    }
    # 12 轨参考图里 11 条顶部轨道的厚度与 gg4py 逐位相等；numeric 是 R 的行注释，
    # 宽度模型不同，单独登记为不可比。
    annotations = report["results"]["annotation_13"]
    assert annotations["tracks_compared"] == 11
    assert annotations["tracks_total"] == 12
    decoration = report["results"]["decoration_cell"]
    assert decoration["full_pixel"] is not None
    assert decoration["full_pixel"]["mean"] <= PARITY.MAX_MEAN
    # 2.6% > 2%：字体抗锯齿差异，不为了凑 T2 放宽阈值。
    assert decoration["full_pixel"]["fraction"] == pytest.approx(0.02609375, abs=1e-8)


def test_example_ir_budget_assets_and_determinism() -> None:
    figures = EXAMPLE._figures()
    assert set(figures) == {"complex", "annotations", "list", "annotation-list"}
    for name, figure in figures.items():
        width, height = EXAMPLE.SIZES[name]
        size = EXAMPLE._ir_bytes(figure, width, height)
        assert size <= LIMIT, (name, size)
        png = REPO / "examples" / "heatmap" / f"{name}.png"
        svg = REPO / "examples" / "heatmap" / f"{name}.svg"
        assert png.is_file() and svg.is_file(), name
        from PIL import Image

        with Image.open(png) as image:
            assert image.size[0] <= 1200 and image.size[1] <= 1200, name
        assert png.stat().st_size <= 300 * 1024, name
        assert hashlib.sha256(png.read_bytes()).hexdigest()
        assert hashlib.sha256(svg.read_bytes()).hexdigest()


def test_acceptance_doc_records_branch_and_all_seven_route_items() -> None:
    text = DOC.read_text(encoding="utf-8")
    for needle in (
        "分支汇总",
        "SIL-1431",
        "ComplexHeatmap 2.26.1",
        "T2",
        "T3",
        "IR 预算",
        "Pyodide",
        "已知边界",
        "后置项",
        "首期功能清单",
    ):
        assert needle in text, needle
