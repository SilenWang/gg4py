"""SIL-1430 · 注释轨道（stage 3）：13 种轨道类型、对齐、图例收集与渲染证据。

三层证据：

1. **契约**：13 种轨道类型 / 挂载位置 / 默认厚度 / 数据形态 / 错误输入都在
   `tests/` 里写死，和 `docs/notes/heatmap.md` §5.5 的公开契约逐条对应；
2. **几何**：轨道格的轴方向 limits 与主热图本体面板**逐位相等**（偏差 0.0 pt），
   轴位坐标取自 `ggcore.layout.heatmap` 的 tile 中心；R 产物
   `tests/fixtures/heatmap_cutree.json`（R 4.5.3 `hclust` + `cutree`）与
   `examples/sil1209/refs/heatmap-pheatmap.csv`（R pheatmap 1.0.13 的 36 行 /
   10 列叶序）用来锚定切分与行列顺序；
3. **像素**：离散矩阵 + 顶部 simple 轨道 + 20 pt 轨道厚度渲染成 PNG，按绝对网格
   坐标采样轨道格与本体格中心，断言精确 RGB；13 种轨道类型逐个渲染成图。
"""

from __future__ import annotations

import csv
import importlib.util
import io
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

import gg4py
from gg4py.heatmap import AnnotationTrack, HeatmapError, ggheatmap, heatmap_annotation
from gg4py.heatmap._annotations import DEFAULT_TRACK_SIZE_PT, TRACK_TYPES
from gg4py.heatmap._single import build_heatmap
from ggcore.build import build_plot
from ggcore.composition import _build_units, set_guide_area
from ggcore.plot import ggplot
from ggcore.theme import theme
from ggskia.text import ShaperMetrics

REPO = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
CUTREE = json.loads((FIXTURES / "heatmap_cutree.json").read_text(encoding="utf-8"))
CASES = {case["name"]: case for case in CUTREE["cases"]}
PHEATMAP_CSV = REPO / "examples" / "sil1209" / "refs" / "heatmap-pheatmap.csv"

# 4 行 × 3 列：行轨道挂 4 个轴位、列轨道挂 3 个轴位，两种方向都覆盖。
MATRIX = np.asarray(
    [
        [1.0, 2.0, 3.0],
        [1.2, 2.1, 3.1],
        [5.0, 5.4, 6.0],
        [5.3, 5.2, 6.2],
    ]
)
# 4×4：树 / 切分对齐用（两轴各 4 个叶）。
ALIGN_MATRIX = np.asarray(
    [
        [1.0, 2.0, 3.0, 4.0],
        [1.2, 2.1, 3.1, 4.2],
        [5.0, 5.4, 6.0, 6.5],
        [5.3, 5.2, 6.2, 6.1],
    ]
)
LINKAGE = np.asarray([[0.0, 1.0, 1.0], [2.0, 3.0, 1.2], [4.0, 5.0, 2.0]])
METRICS = ShaperMetrics()


def annotation_cells(prepared: Any, side: str) -> list[Any]:
    return [cell for cell in prepared.cells if cell.kind == f"annotation_{side}"]


def body_cells(prepared: Any) -> list[Any]:
    return [cell for cell in prepared.cells if cell.kind == "body"]


def scene_texts(plot: Any, *, width_in: float = 5.0, height_in: float = 4.0) -> list[str]:
    """组合渲染后 IR 里的全部文本（图例 / 标签 / 标题）。"""
    scene = plot.to_scene(metrics=METRICS, width_in=width_in, height_in=height_in)
    out: list[str] = []

    def walk(node: Any) -> None:
        if node.texts:
            out.extend(str(text) for text in node.texts)
        for child in node.children or ():
            walk(child)

    walk(scene.root)
    return out


def png_pixel(image: Any, x: float, y: float) -> tuple[int, int, int, int]:
    """按绝对网格坐标（pt，原点左下）采样 PNG 像素。"""
    px = round(x / image["width"] * image["pixels"].size[0] - 0.5)
    py = round((1.0 - y / image["height"]) * image["pixels"].size[1] - 0.5)
    return image["pixels"].getpixel((px, py))


def render(
    plot: Any,
    path: Path,
    *,
    width_pt: float,
    height_pt: float,
    width_in: float = 3.0,
    height_in: float = 3.0,
) -> Any:
    from PIL import Image

    gg4py.ggsave(plot, path, width=width_in, height=height_in)
    pixels = Image.open(path).convert("RGBA")
    return {"pixels": pixels, "width": width_pt, "height": height_pt}


def tiny_png(colour: tuple[int, int, int]) -> bytes:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (4, 4), colour).save(buffer, format="PNG")
    return buffer.getvalue()


def _pheatmap_order() -> tuple[list[int], list[int]]:
    rows: list[int] = []
    columns: list[int] = []
    with PHEATMAP_CSV.open(newline="", encoding="utf-8") as handle:
        for record in csv.DictReader(handle):
            (rows if record["kind"] == "row" else columns).append(int(record["original"]) - 1)
    return rows, columns


# ---------------------------------------------------------------------------
# 公开契约
# ---------------------------------------------------------------------------


def test_public_surface_and_default_sizes_are_fixed() -> None:
    heatmap = gg4py.heatmap
    assert "AnnotationTrack" in heatmap.__all__
    for track_type in TRACK_TYPES:
        assert track_type in DEFAULT_TRACK_SIZE_PT
    assert dict(DEFAULT_TRACK_SIZE_PT) == {
        "simple": 14.0,
        "points": 14.0,
        "lines": 14.0,
        "barplot": 20.0,
        "boxplot": 20.0,
        "histogram": 20.0,
        "density": 20.0,
        "text": 14.0,
        "numeric": 14.0,
        "image": 20.0,
        "block": 14.0,
        "empty": 8.0,
        "summary": 20.0,
    }


@pytest.mark.parametrize(
    ("side", "axis"),
    [("top", "column"), ("bottom", "column"), ("left", "row"), ("right", "row")],
)
def test_side_maps_to_the_annotated_heatmap_axis(side: str, axis: str) -> None:
    track = heatmap_annotation([1.0, 2.0, 3.0], type="points", side=side, name="score")
    assert isinstance(track, AnnotationTrack)
    assert track.side == side
    assert track.axis == axis
    assert track.name == "score"
    assert track.n == 3
    assert track.size_pt == DEFAULT_TRACK_SIZE_PT["points"]
    assert isinstance(track.plot, ggplot)
    # `.plot` 是标准 ggplot：可直接 build 出图层。
    build = build_plot(track.plot)
    assert len(build.layers) == 1 and build.layers[0].geom == "point"


def test_track_is_immutable_and_supports_plus_and_size_side_helpers() -> None:
    track = heatmap_annotation([1.0, 2.0, 3.0], type="points", side="top", name="score")
    thicker = track.with_size(30.0)
    assert thicker.size_pt == 30.0 and track.size_pt == 14.0
    moved = track.with_side("left")
    assert moved.side == "left" and moved.axis == "row" and track.side == "top"
    with_theme = track + theme(**{"legend.position": "none"})
    assert isinstance(with_theme, AnnotationTrack)
    assert with_theme is not track
    assert with_theme.plot.layers and track.plot.layers
    with pytest.raises(HeatmapError):
        track.with_size(0.0)
    with pytest.raises(HeatmapError):
        track.with_side("middle")


@pytest.mark.parametrize(
    ("data", "kwargs"),
    [
        ([1.0, 2.0], {"type": "horizon"}),
        ([1.0, 2.0], {"type": "zoom"}),
        ([1.0, 2.0], {"type": "link"}),
        ([1.0, 2.0], {"type": "textbox"}),
        ([1.0, 2.0], {"type": "nope"}),
        ([1.0, 2.0], {"side": "middle"}),
        ([1.0, 2.0], {"type": "points", "colour": "#000000", "bogus": 1}),
        (["a", "b"], {"type": "points"}),
        ([True, False], {"type": "points"}),
        ([1.0, 2.0], {"type": "points", "colors": ["red", "blue"]}),
        ([["a", 1.0]], {"type": "boxplot"}),
        ([[1.0, 2.0]], {"type": "boxplot", "bins": 2}),
        ([1.0, 2.0], {"type": "simple", "limits": (1.0, 1.0)}),
        ("abc", {"type": "text"}),
        ([1.0, 2.0], {"type": "simple", "size": -1}),
        ("not-an-image-list", {"type": "points"}),
        ([1.0, 2.0], {"type": "image"}),
    ],
)
def test_invalid_track_inputs_raise_heatmap_error(data: Any, kwargs: dict[str, Any]) -> None:
    with pytest.raises(HeatmapError):
        heatmap_annotation(data, **kwargs)


def test_attach_rejects_wrong_axis_length_and_wrong_container() -> None:
    track = heatmap_annotation([1.0, 2.0], type="points", side="top")
    with pytest.raises(HeatmapError, match="2 个轴位"):
        build_heatmap(MATRIX, cluster_rows=False, cluster_columns=False, annotation=track)
    with pytest.raises(HeatmapError, match="AnnotationTrack"):
        build_heatmap(
            MATRIX,
            cluster_rows=False,
            cluster_columns=False,
            annotation=[track.plot],
        )
    with pytest.raises(HeatmapError, match="annotation"):
        build_heatmap(
            MATRIX,
            cluster_rows=False,
            cluster_columns=False,
            annotation={"top": track},
        )
    # empty 不限轴位数：4 行 / 3 列的热图都接受。
    blank = heatmap_annotation(None, type="empty", side="top", size=6.0)
    prepared = build_heatmap(MATRIX, cluster_rows=False, cluster_columns=False, annotation=blank)
    cell = annotation_cells(prepared, "top")[0]
    assert cell.geom is None and cell.height == 6.0


# ---------------------------------------------------------------------------
# 13 种类型：编译、附着与渲染
# ---------------------------------------------------------------------------


def _track_specs() -> list[dict[str, Any]]:
    images = [tiny_png((255, 0, 0)), tiny_png((0, 255, 0)), tiny_png((0, 0, 255))]
    return [
        {"data": ["a", "b", "a"], "kwargs": {"type": "simple", "name": "cat"}, "geom": "tile"},
        {"data": [1.0, 2.0, 1.5], "kwargs": {"type": "points"}, "geom": "point"},
        {
            "data": [1.0, 2.0, 1.5],
            "kwargs": {"type": "lines", "points": True},
            "geom": "path",
        },
        {"data": [1.0, 2.0, 1.5], "kwargs": {"type": "barplot"}, "geom": "rect"},
        {
            "data": [[1.0, 2.0, 3.0], [2.0, 3.0, 4.0], [0.5, 1.5, 2.5]],
            "kwargs": {"type": "boxplot"},
            "geom": "boxplot",
        },
        {
            "data": [[1.0, 2.0, 3.0], [2.0, 3.0, 4.0], [0.5, 1.5, 2.5]],
            "kwargs": {"type": "histogram"},
            "geom": "rect",
        },
        {
            "data": [[1.0, 2.0, 3.0], [2.0, 3.0, 4.0], [0.5, 1.5, 2.5]],
            "kwargs": {"type": "density"},
            "geom": "polygon",
        },
        {"data": ["x", "y", "z"], "kwargs": {"type": "text"}, "geom": "text"},
        {"data": [1.0, 2.0, 1.5], "kwargs": {"type": "numeric"}, "geom": "tile"},
        {"data": images, "kwargs": {"type": "image"}, "geom": "image"},
        {
            "data": ["g1", "g1", "g2"],
            "kwargs": {"type": "block", "name": "blk"},
            "geom": "rect",
        },
        {"data": None, "kwargs": {"type": "empty"}, "geom": None},
        {
            "data": [[1.0, 2.0], [3.0, 4.0], [5.0, 6.0]],
            "kwargs": {"type": "summary"},
            "geom": "text",
        },
    ]


TRACK_SPECS = _track_specs()


@pytest.mark.parametrize("spec", TRACK_SPECS, ids=lambda item: item["kwargs"]["type"])
def test_every_track_type_attaches_to_the_heatmap_and_renders(
    spec: dict[str, Any], tmp_path: Path
) -> None:
    track = heatmap_annotation(spec["data"], side="top", **spec["kwargs"])
    prepared = build_heatmap(MATRIX, cluster_rows=False, cluster_columns=False, annotation=track)
    cells = annotation_cells(prepared, "top")
    assert len(cells) == 1
    assert cells[0].track == spec["kwargs"]["type"]
    assert cells[0].geom == spec["geom"]
    assert cells[0].track_side == "top"
    assert cells[0].track_name == spec["kwargs"].get("name")
    output = tmp_path / f"{spec['kwargs']['type']}.png"
    gg4py.ggsave(prepared.plot, output, width=2.5, height=3.0)
    assert output.stat().st_size > 0


@pytest.mark.parametrize(
    ("spec", "side"),
    [
        (TRACK_SPECS[1], "left"),
        (TRACK_SPECS[4], "left"),
        (TRACK_SPECS[5], "left"),
        (TRACK_SPECS[6], "left"),
        (TRACK_SPECS[7], "right"),
        (TRACK_SPECS[10], "right"),
        (TRACK_SPECS[12], "left"),
    ],
    ids=lambda item: item if isinstance(item, str) else item["kwargs"]["type"],
)
def test_row_axis_tracks_attach_and_render(spec: dict[str, Any], side: str, tmp_path: Path) -> None:
    data = spec["data"]
    if spec["kwargs"]["type"] == "text":
        data = ["r1", "r2", "r3", "r4"]
    elif spec["kwargs"]["type"] in ("boxplot", "histogram", "density"):
        data = [[1.0, 2.0, 3.0], [2.0, 3.0, 4.0], [0.5, 1.5, 2.5], [1.0, 1.0, 1.0]]
    elif spec["kwargs"]["type"] == "block":
        data = ["g1", "g1", "g2", "g2"]
    elif spec["kwargs"]["type"] == "summary":
        data = [[1.0, 2.0], [3.0, 4.0], [5.0, 6.0], [7.0, 8.0]]
    elif spec["kwargs"]["type"] == "points":
        data = [1.0, 2.0, 3.0, 4.0]
    track = heatmap_annotation(data, side=side, **spec["kwargs"])
    prepared = build_heatmap(MATRIX, cluster_rows=False, cluster_columns=False, annotation=track)
    cells = annotation_cells(prepared, side)
    assert len(cells) == 1
    assert cells[0].row_slice == 0 and cells[0].column_slice is None
    output = tmp_path / f"{spec['kwargs']['type']}-{side}.png"
    gg4py.ggsave(prepared.plot, output, width=3.0, height=2.5)
    assert output.stat().st_size > 0


# ---------------------------------------------------------------------------
# 各类型的几何 / 数据口径
# ---------------------------------------------------------------------------


def test_simple_discrete_follows_display_order_and_shares_body_limits() -> None:
    track = heatmap_annotation(
        ["a", "b", "a"],
        type="simple",
        name="group",
        side="top",
        colors={"a": "#FF0000", "b": "#00FF00"},
    )
    prepared = build_heatmap(
        MATRIX,
        cluster_rows=False,
        cluster_columns=False,
        column_order=[2, 0, 1],
        annotation=track,
    )
    cell = annotation_cells(prepared, "top")[0]
    body = body_cells(prepared)[0]
    assert cell.xlim == body.xlim and cell.ylim == (0.0, 14.0)
    table = cell.table
    assert np.asarray(table.column("fill").values).tolist() == ["a", "a", "b"]
    tiles = prepared.layout.tiles.table
    body_x = 0.5 * (
        np.asarray(tiles.column("xmin").values) + np.asarray(tiles.column("xmax").values)
    )
    ord_col = np.asarray(tiles.column("ord_col").values)
    expected_x = [
        float(np.unique(np.round(body_x[ord_col == ordinal], 9))[0]) for ordinal in range(3)
    ]
    assert np.asarray(table.column("x").values).tolist() == pytest.approx(expected_x)
    assert prepared.tracks == (track,)


def test_simple_continuous_and_numeric_tracks_map_values_and_legend_title() -> None:
    continuous = heatmap_annotation(
        [1.0, 2.0, 3.0], type="simple", name="score", side="top", limits=(0.0, 4.0)
    )
    assert continuous.scale is not None
    assert continuous.scale.params["limits"] == (0.0, 4.0)
    prepared = build_heatmap(
        MATRIX, cluster_rows=False, cluster_columns=False, annotation=continuous
    )
    cell = annotation_cells(prepared, "top")[0]
    assert np.asarray(cell.table.column("fill").values).tolist() == [1.0, 2.0, 3.0]

    numeric = heatmap_annotation([1.5, 2.5, 1.25], type="numeric", name="num", side="top")
    prepared_num = build_heatmap(
        MATRIX, cluster_rows=False, cluster_columns=False, annotation=numeric
    )
    cell_num = annotation_cells(prepared_num, "top")[0]
    assert np.asarray(cell_num.table.column("fill").values).tolist() == [1.5, 2.5, 1.25]
    assert np.asarray(cell_num.table.column("label").values).tolist() == ["1.50", "2.50", "1.25"]
    build = build_plot(cell_num.plot)
    assert [layer.geom for layer in build.layers] == ["tile", "text"]


def test_points_and_lines_use_tile_centres_as_positions() -> None:
    points = heatmap_annotation([1.0, 2.0, 3.0, 4.0], type="points", side="left")
    prepared = build_heatmap(
        MATRIX,
        cluster_rows=False,
        cluster_columns=False,
        row_order=[3, 1, 0, 2],
        annotation=points,
    )
    cell = annotation_cells(prepared, "left")[0]
    body = body_cells(prepared)[0]
    assert cell.ylim == body.ylim
    tiles = prepared.layout.tiles.table
    y_centres = 0.5 * (
        np.asarray(tiles.column("ymin").values) + np.asarray(tiles.column("ymax").values)
    )
    ord_row = np.asarray(tiles.column("ord_row").values)
    expected_centres = [
        float(np.unique(np.round(y_centres[ord_row == ordinal], 9))[0]) for ordinal in range(4)
    ]
    assert np.asarray(cell.table.column("y").values).tolist() == pytest.approx(expected_centres)
    # row_order = [3, 1, 0, 2] → 显示序上的值是原值的 3,1,0,2。
    assert np.asarray(cell.table.column("x").values).tolist() == [4.0, 2.0, 1.0, 3.0]

    lines = heatmap_annotation([1.0, 2.0, 3.0], type="lines", side="top", points=True)
    prepared_lines = build_heatmap(
        MATRIX, cluster_rows=False, cluster_columns=False, annotation=lines
    )
    line_cell = annotation_cells(prepared_lines, "top")[0]
    assert np.asarray(line_cell.table.column("y").values).tolist() == [1.0, 2.0, 3.0]
    build = build_plot(line_cell.plot)
    assert [layer.geom for layer in build.layers] == ["path", "point"]


def test_barplot_rects_span_cells_from_baseline() -> None:
    track = heatmap_annotation([1.0, -2.0, 3.0], type="barplot", side="top", baseline=0.0)
    prepared = build_heatmap(MATRIX, cluster_rows=False, cluster_columns=False, annotation=track)
    cell = annotation_cells(prepared, "top")[0]
    table = cell.table
    tiles = prepared.layout.tiles.table
    xmin = np.asarray(table.column("xmin").values)
    xmax = np.asarray(table.column("xmax").values)
    for ordinal in range(3):
        mask = np.asarray(tiles.column("ord_col").values) == ordinal
        assert xmin[ordinal] == pytest.approx(float(tiles.column("xmin").values[mask][0]))
        assert xmax[ordinal] == pytest.approx(float(tiles.column("xmax").values[mask][0]))
    assert np.asarray(table.column("ymin").values).tolist() == [0.0, 0.0, 0.0]
    assert np.asarray(table.column("ymax").values).tolist() == [1.0, -2.0, 3.0]
    assert cell.ylim == (-2.0, 3.0)


def test_boxplot_uses_type7_quartiles_and_outlier_points() -> None:
    samples = [[1.0, 2.0, 3.0, 4.0, 20.0], [2.0, 2.0, 2.0, 2.0, 2.0], [0.0, 1.0, 5.0]]
    track = heatmap_annotation(samples, type="boxplot", side="top", coef=1.5)
    prepared = build_heatmap(MATRIX, cluster_rows=False, cluster_columns=False, annotation=track)
    cell = annotation_cells(prepared, "top")[0]
    table = cell.table
    assert np.asarray(table.column("ymin").values).tolist() == pytest.approx([2.0, 2.0, 0.5])
    assert np.asarray(table.column("ymax").values).tolist() == pytest.approx([4.0, 2.0, 3.0])
    build = build_plot(cell.plot)
    assert [layer.geom for layer in build.layers] == ["rect", "segment", "point"]
    outliers = build.layers[2].data
    assert np.asarray(outliers.column("y").values).tolist() == pytest.approx([20.0])
    # 横向（行轨道）复用同一组五数，轴互换。
    row_track = heatmap_annotation(
        [samples[0], samples[1], samples[2], [1.0, 2.0]],
        type="boxplot",
        side="left",
    )
    prepared_row = build_heatmap(
        MATRIX, cluster_rows=False, cluster_columns=False, annotation=row_track
    )
    row_cell = annotation_cells(prepared_row, "left")[0]
    assert np.asarray(row_cell.table.column("xmin").values).tolist() == pytest.approx(
        [2.0, 2.0, 0.5, 1.25]
    )
    assert np.asarray(row_cell.table.column("xmax").values).tolist() == pytest.approx(
        [4.0, 2.0, 3.0, 1.75]
    )


def test_histogram_and_density_fill_the_cell_band() -> None:
    samples = [[1.0, 2.0, 3.0, 4.0], [2.0, 2.5, 3.5, 4.5], [0.5, 1.5, 2.5, 3.5]]
    histogram = heatmap_annotation(
        samples, type="histogram", side="top", bins=4, normalize="global"
    )
    prepared = build_heatmap(
        MATRIX,
        cluster_rows=False,
        cluster_columns=False,
        annotation=histogram,
        cell_size=20.0,
    )
    cell = annotation_cells(prepared, "top")[0]
    table = cell.table
    xmin = np.asarray(table.column("xmin").values)
    xmax = np.asarray(table.column("xmax").values)
    half = 0.5 * (xmax - xmin)
    assert float(np.max(half)) == pytest.approx(0.5 * 0.9 * 20.0)
    assert cell.ylim == (0.5, 4.5)
    assert np.all(np.asarray(table.column("ymin").values) >= 0.5)
    assert np.all(np.asarray(table.column("ymax").values) <= 4.5)

    density = heatmap_annotation(samples, type="density", side="top", n=32)
    prepared_d = build_heatmap(
        MATRIX,
        cluster_rows=False,
        cluster_columns=False,
        annotation=density,
        cell_size=20.0,
    )
    dcell = annotation_cells(prepared_d, "top")[0]
    xs = np.asarray(dcell.table.column("x").values)
    ys = np.asarray(dcell.table.column("y").values)
    assert dcell.ylim == (0.5, 4.5)
    # 每个轴位一个闭合多边形；顶点数是偶数的两倍（正向 + 反向）。
    assert xs.size % 6 == 0
    assert np.all(ys >= 0.5) and np.all(ys <= 4.5)
    tiles = prepared_d.layout.tiles.table
    body_x = 0.5 * (
        np.asarray(tiles.column("xmin").values) + np.asarray(tiles.column("xmax").values)
    )
    ord_col = np.asarray(tiles.column("ord_col").values)
    expected_centres = [
        float(np.unique(np.round(body_x[ord_col == ordinal], 9))[0]) for ordinal in range(3)
    ]
    # 每组一个闭合多边形；峰值半宽 = 0.5 × 0.9 × cell_span，落在各列中心 ± 峰值处。
    per_group = xs.size // 3
    widths = []
    for ordinal in range(3):
        block_x = xs[ordinal * per_group : (ordinal + 1) * per_group]
        centre = 0.5 * (block_x.max() + block_x.min())
        assert centre == pytest.approx(expected_centres[ordinal])
        widths.append(float(np.max(np.abs(block_x - centre))))
    assert max(widths) == pytest.approx(0.5 * 0.9 * 20.0)


def test_text_numeric_image_block_empty_and_summary_render_contracts(tmp_path: Path) -> None:
    text = heatmap_annotation(["x", "y", "z"], type="text", side="top", font_size=9.0)
    prepared = build_heatmap(MATRIX, cluster_rows=False, cluster_columns=False, annotation=text)
    cell = annotation_cells(prepared, "top")[0]
    assert np.asarray(cell.table.column("label").values).tolist() == ["x", "y", "z"]
    assert np.asarray(cell.table.column("y").values).tolist() == [7.0, 7.0, 7.0]

    images = [tiny_png((255, 0, 0)), tiny_png((0, 255, 0)), tiny_png((0, 0, 255))]
    image_track = heatmap_annotation(images, type="image", side="top", size=20.0)
    prepared_img = build_heatmap(
        MATRIX, cluster_rows=False, cluster_columns=False, annotation=image_track
    )
    img_cell = annotation_cells(prepared_img, "top")[0]
    build = build_plot(img_cell.plot)
    assert [layer.geom for layer in build.layers] == ["image", "image", "image"]
    tiles = prepared_img.layout.tiles.table
    body_xmin = np.asarray(tiles.column("xmin").values)
    body_xmax = np.asarray(tiles.column("xmax").values)
    ord_col = np.asarray(tiles.column("ord_col").values)
    for layer in build.layers:
        assert "xmin" in layer.mapped and "xmax" in layer.mapped
    for ordinal in range(3):
        mask = ord_col == ordinal
        assert float(body_xmin[mask][0]) < float(body_xmax[mask][0])

    block = heatmap_annotation(
        ["g1", "g1", "g2"], type="block", name="blk", side="top", show_label=True
    )
    prepared_blk = build_heatmap(
        MATRIX, cluster_rows=False, cluster_columns=False, annotation=block
    )
    blk_cell = annotation_cells(prepared_blk, "top")[0]
    assert np.asarray(blk_cell.table.column("block").values).tolist() == ["g1", "g2"]
    xmin = np.asarray(blk_cell.table.column("xmin").values)
    xmax = np.asarray(blk_cell.table.column("xmax").values)
    tiles = prepared_blk.layout.tiles.table
    assert xmin[0] == pytest.approx(float(tiles.column("xmin").values.min()))
    assert xmax[1] == pytest.approx(float(tiles.column("xmax").values.max()))

    summary = heatmap_annotation(
        [[1.0, 2.0], [3.0, 4.0], [5.0, 6.0]],
        type="summary",
        side="top",
        group=["a", "a", "b"],
    )
    prepared_sum = build_heatmap(
        MATRIX, cluster_rows=False, cluster_columns=False, annotation=summary
    )
    sum_cell = annotation_cells(prepared_sum, "top")[0]
    labels = np.asarray(sum_cell.table.column("label").values).tolist()
    assert labels == [
        "a\nmean = 2.50\nsd = 1.29",
        "b\nmean = 5.50\nsd = 0.71",
    ]


def test_single_summary_block_covers_the_whole_axis() -> None:
    summary = heatmap_annotation([[1.0, 2.0], [3.0, 4.0], [5.0, 6.0]], type="summary", side="top")
    prepared = build_heatmap(MATRIX, cluster_rows=False, cluster_columns=False, annotation=summary)
    cell = annotation_cells(prepared, "top")[0]
    labels = np.asarray(cell.table.column("label").values).tolist()
    assert labels == ["mean = 3.50\nsd = 1.87"]
    assert float(cell.table.column("x").values[0]) == pytest.approx(30.0)


# ---------------------------------------------------------------------------
# 对齐：顺序 / 切分 / R 夹具
# ---------------------------------------------------------------------------


def test_track_limits_match_body_per_slice_with_tree_and_splits() -> None:
    top = heatmap_annotation(["a", "b", "b", "a"], type="simple", side="top")
    left = heatmap_annotation([1.0, 2.0, 3.0, 4.0], type="points", side="left")
    prepared = build_heatmap(
        ALIGN_MATRIX,
        cluster_rows=LINKAGE,
        cluster_columns=LINKAGE,
        row_split=2,
        column_split=2,
        annotation=[top, left],
        row_names=False,
        column_names=False,
    )
    bodies = body_cells(prepared)
    tops = annotation_cells(prepared, "top")
    lefts = annotation_cells(prepared, "left")
    assert len(bodies) == 4 and len(tops) == 2 and len(lefts) == 2
    for body in bodies:
        top_cell = next(cell for cell in tops if cell.column_slice == body.column_slice)
        left_cell = next(cell for cell in lefts if cell.row_slice == body.row_slice)
        assert top_cell.xlim == body.xlim
        assert top_cell.width == body.width
        assert left_cell.ylim == body.ylim
        assert left_cell.height == body.height


def test_track_follows_r_cutree_gaps_and_pheatmap_leaf_order(tmp_path: Path) -> None:
    case = CASES["block-8x5"]
    matrix = np.asarray(case["matrix"], dtype=np.float64)
    row_tree = {
        "merge": np.asarray(case["merge"], dtype=np.float64),
        "height": np.asarray(case["height"], dtype=np.float64),
    }
    top = heatmap_annotation([1.0, 2.0, 3.0, 4.0, 5.0], type="points", side="top", name="col_score")
    left = heatmap_annotation(
        [float(index) for index in range(matrix.shape[0])],
        type="points",
        side="left",
        name="row_score",
    )
    prepared = build_heatmap(
        matrix,
        cluster_rows=row_tree,
        cluster_columns=False,
        row_split=2,
        annotation=[top, left],
    )
    bodies = [cell for cell in body_cells(prepared)]
    tops = annotation_cells(prepared, "top")
    lefts = annotation_cells(prepared, "left")
    # block-8x5：2 个行切片 × 1 个列切片。
    assert len(bodies) == 2 and len(tops) == 1 and len(lefts) == 2
    for body in bodies:
        assert tops[0].xlim == body.xlim
        left_cell = next(cell for cell in lefts if cell.row_slice == body.row_slice)
        assert left_cell.ylim == body.ylim
    # 显示序上的轨道值 = R hclust order 上的源值。
    tiles = prepared.layout.tiles.table
    ord_col = np.asarray(tiles.column("ord_col").values)
    x_centre = 0.5 * (
        np.asarray(tiles.column("xmin").values) + np.asarray(tiles.column("xmax").values)
    )
    top_x = np.asarray(tops[0].table.column("x").values)
    expected_x = [
        float(np.unique(np.round(x_centre[ord_col == ordinal], 9))[0])
        for ordinal in range(matrix.shape[1])
    ]
    assert top_x.tolist() == pytest.approx(expected_x)
    assert np.asarray(tops[0].table.column("y").values).tolist() == pytest.approx(
        [float(index + 1) for index in prepared.column_order]
    )
    row_order = prepared.row_order
    left_table = lefts[0].table
    assert np.asarray(left_table.column("x").values).tolist() == pytest.approx(
        [float(index) for index in row_order]
    )

    # personal pheatmap 1.0.13 参考序（36 行 / 10 列）：挂上两条轨道后逐位对齐。
    spec = importlib.util.spec_from_file_location(
        "sil1209_layout_heatmap", REPO / "examples" / "sil1209" / "layout_heatmap.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    big_matrix, _gene_class, _sample_group = module._matrix()
    row_labels = [f"G{index + 1:02d}" for index in range(big_matrix.shape[0])]
    column_labels = [f"S{index + 1:02d}" for index in range(big_matrix.shape[1])]
    row_tree = module._tree(big_matrix, row_labels)
    column_tree = module._tree(big_matrix.T, column_labels)
    rows, columns = _pheatmap_order()
    top_big = heatmap_annotation(
        [float(index) for index in range(big_matrix.shape[1])],
        type="simple",
        name="sample",
        side="top",
        colors=["#FFFFFF", "#000000"],
    )
    left_big = heatmap_annotation(
        [float(index) for index in range(big_matrix.shape[0])],
        type="points",
        side="left",
        size=20.0,
    )
    prepared_big = build_heatmap(
        big_matrix,
        cluster_rows=row_tree,
        cluster_columns=column_tree,
        row_split=4,
        column_split=2,
        row_names=False,
        column_names=False,
        annotation=[top_big, left_big],
        cell_size=10.0,
    )
    assert prepared_big.row_order == tuple(rows)
    assert prepared_big.column_order == tuple(columns)
    big_tops = annotation_cells(prepared_big, "top")
    big_lefts = annotation_cells(prepared_big, "left")
    assert len(big_tops) == 2 and len(big_lefts) == 4
    for body in body_cells(prepared_big):
        top_cell = next(cell for cell in big_tops if cell.column_slice == body.column_slice)
        left_cell = next(cell for cell in big_lefts if cell.row_slice == body.row_slice)
        assert top_cell.xlim == body.xlim
        assert left_cell.ylim == body.ylim
    # 顶部轨道的 x 位置 = 本体 tile 中心（0.0 pt 偏差），行轨道同理。
    big_tiles = prepared_big.layout.tiles.table
    centres_x = []
    for ordinal in range(big_matrix.shape[1]):
        mask = np.asarray(big_tiles.column("ord_col").values) == ordinal
        xmin = np.asarray(big_tiles.column("xmin").values)[mask]
        xmax = np.asarray(big_tiles.column("xmax").values)[mask]
        centres_x.append(float((xmin[0] + xmax[0]) / 2.0))
    shown_x = np.concatenate([cell.table.column("x").values for cell in big_tops])
    deviations = [abs(float(shown_x[index]) - centres_x[index]) for index in range(len(centres_x))]
    assert max(deviations) == 0.0
    # 渲染成图，验证 36×10 + 轨道组合稳定产出。
    output = tmp_path / "pheatmap-tracks.png"
    gg4py.ggsave(prepared_big.plot, output, width=4.0, height=5.0)
    assert output.stat().st_size > 0


def test_multiple_tracks_on_the_same_side_stack_outward_and_stay_aligned(
    tmp_path: Path,
) -> None:
    inner = heatmap_annotation(
        ["a", "b", "a"],
        type="simple",
        side="top",
        colors={"a": "#FF0000", "b": "#FF0000"},
        name="inner",
    )
    outer = heatmap_annotation(
        ["a", "a", "b"],
        type="simple",
        side="top",
        colors={"a": "#0000FF", "b": "#0000FF"},
        name="outer",
    )
    # 纯色轨道只影响像素验证：关闭图例，避免图例列干扰。
    inner = inner + theme(**{"legend.position": "none"})
    outer = outer + theme(**{"legend.position": "none"})
    prepared = build_heatmap(
        np.asarray([[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]]),
        cluster_rows=False,
        cluster_columns=False,
        row_names=False,
        column_names=False,
        legend=False,
        cell_size=20.0,
        annotation=[inner, outer],
    )
    assert prepared.plot_height == 40.0 + 14.0 + 14.0
    # 列顺序：列轨道先声明（内）→ 靠本体；后声明（外）→ 最上方。
    tops = annotation_cells(prepared, "top")
    assert [cell.track_name for cell in tops] == ["outer", "inner"]
    output = tmp_path / "stacked.png"
    image = render(
        prepared.plot,
        output,
        width_pt=prepared.plot_width,
        height_pt=prepared.plot_height,
        width_in=2.0,
        height_in=68.0 / 72.0,
    )
    # 本体的 y 范围 [0, 40]，内轨 [40, 54]，外轨 [54, 68]；取 x=10（第一列中心）。
    assert png_pixel(image, 10.0, 47.0)[:3] == (255, 0, 0)
    assert png_pixel(image, 10.0, 61.0)[:3] == (0, 0, 255)


# ---------------------------------------------------------------------------
# 图例收集 / 返回对象可继续修改
# ---------------------------------------------------------------------------


def test_track_legend_is_collected_with_the_track_name() -> None:
    track = heatmap_annotation(
        ["a", "b", "a"],
        type="simple",
        name="cat",
        side="top",
        colors={"a": "#FF0000", "b": "#00FF00"},
    )
    prepared = build_heatmap(
        MATRIX,
        cluster_rows=False,
        cluster_columns=False,
        annotation=track,
        row_names=False,
        column_names=False,
    )
    texts = scene_texts(prepared.plot)
    assert texts.count("cat") == 1
    assert texts.count("a") == 1 and texts.count("b") == 1


def test_track_legend_can_be_put_in_guide_area_and_hidden() -> None:
    track = heatmap_annotation([1.0, 2.0, 3.0], type="simple", name="score", side="top")
    prepared = build_heatmap(
        MATRIX,
        cluster_rows=False,
        cluster_columns=False,
        annotation=track,
        row_names=False,
        column_names=False,
    )
    combined = set_guide_area(prepared.plot, "right")
    units = _build_units(combined, metrics=METRICS)
    assert units.guide is not None and units.guide.guide_area
    texts = scene_texts(combined, width_in=5.0, height_in=4.0)
    assert texts.count("score") == 1

    hidden = heatmap_annotation(
        ["a", "b", "a"], type="simple", name="cat", side="top", legend=False
    )
    prepared_hidden = build_heatmap(
        MATRIX,
        cluster_rows=False,
        cluster_columns=False,
        annotation=hidden,
        row_names=False,
        column_names=False,
        legend=False,
    )
    assert "cat" not in scene_texts(prepared_hidden.plot)


def test_returned_patchwork_can_be_modified_with_theme_and_tracks_with_geom() -> None:
    track = heatmap_annotation([1.0, 2.0, 3.0], type="points", side="top")
    prepared = build_heatmap(MATRIX, cluster_rows=False, cluster_columns=False, annotation=track)
    modified = prepared.plot + theme(**{"legend.position": "bottom"})
    assert type(modified).__name__ == "Patchwork"
    with_layer = track + gg4py.geom_hline(yintercept=2.0)
    assert isinstance(with_layer, AnnotationTrack)
    assert len(with_layer.plot.layers) == len(track.plot.layers) + 1
    # `ggheatmap()` 的公开入口同样接受轨道并返回标准 Patchwork。
    public = ggheatmap(
        MATRIX,
        cluster_rows=False,
        cluster_columns=False,
        annotation=[track],
    )
    assert type(public).__name__ == "Patchwork"


# ---------------------------------------------------------------------------
# 像素（T2 / T3 口径）：绝对网格坐标采样
# ---------------------------------------------------------------------------


def test_pixel_sampling_hits_track_cells_and_body_cells(tmp_path: Path) -> None:
    matrix = np.asarray([["a", "b"], ["a", "b"]], dtype=object)
    body_color = {"a": "#FF0000", "b": "#00FF00"}
    track = heatmap_annotation(
        ["a", "b"],
        type="simple",
        side="top",
        colors={"a": "#0000FF", "b": "#FFFF00"},
        size=20.0,
        legend=False,
    )
    prepared = build_heatmap(
        matrix,
        cluster_rows=False,
        cluster_columns=False,
        annotation=track,
        row_names=False,
        column_names=False,
        legend=False,
        cell_size=20.0,
        color=body_color,
    )
    assert prepared.plot_width == 40.0 and prepared.plot_height == 60.0
    output = tmp_path / "pixel.png"
    image = render(
        prepared.plot,
        output,
        width_pt=prepared.plot_width,
        height_pt=prepared.plot_height,
        width_in=2.0,
        height_in=3.0,
    )
    assert png_pixel(image, 10.0, 50.0)[:3] == (0, 0, 255)
    assert png_pixel(image, 30.0, 50.0)[:3] == (255, 255, 0)
    assert png_pixel(image, 10.0, 30.0)[:3] == (255, 0, 0)
    assert png_pixel(image, 30.0, 30.0)[:3] == (0, 255, 0)
    assert png_pixel(image, 10.0, 10.0)[:3] == (255, 0, 0)
    assert png_pixel(image, 30.0, 10.0)[:3] == (0, 255, 0)
