"""SIL-1429 · 图层期装饰（stage 6）：四类标准图层、坐标约定与切片 / 拼接对齐。

三层证据：

1. **契约**：`ggheatmap(decorations=...)` / `heatmap_annotation(decorations=...)`
   只接受标准 `Layer`（`annotate()` / `geom_*()` / `annotation_raster()` /
   自定义 `Geom`）与选项 dict；不新增公共名字、不改注册表，装饰在图层期追加；
2. **几何**：`coords="cell"` 按输入序单元格编号映射、`coords="panel"` 按每个
   切片面板的 limits 映射；重排（`row_order` / `column_order`）、切分
   （`row_split` / `column_split`）与拼接（`ggheatmap_list`）后逐位断言装饰
   图层的坐标；
3. **像素**：2×2 / 4×4 离散热图渲染 PNG，按绝对网格坐标采样装饰中心与相邻
   格中心，断言精确 RGB；`|` / `/` 拼接后同样按 pt 坐标采样。

文档契约在 `docs/notes/heatmap.md` §5.8。
"""

from __future__ import annotations

import inspect
import io
from pathlib import Path
from typing import Any, ClassVar

import numpy as np
import pytest

import gg4py
from gg4py.heatmap import (
    AnnotationTrack,
    HeatmapError,
    ggheatmap,
    ggheatmap_list,
    heatmap_annotation,
)
from gg4py.heatmap._list import build_heatmap_list
from gg4py.heatmap._single import build_heatmap
from ggcore.aes import as_aes
from ggcore.build import build_plot
from ggcore.composition import Patchwork
from ggcore.geom.base import npc_values
from ggcore.grobs import rect_grob
from ggcore.layer import Geom, Layer
from ggcore.plot import aes, annotate, annotation_raster, geom_point, ggplot
from ggcore.registry import registered
from ggcore.theme import resolve_theme
from ggcore.theme import theme as make_theme
from ggcore.units import unit
from ggio.frame import to_column_table

REPO = Path(__file__).resolve().parents[1]
DOC = REPO / "docs" / "notes" / "heatmap.md"

COLORS = {"a": "#FF0000", "b": "#00FF00", "c": "#0000FF"}
SPLIT_COLORS = {"A": "#FF0000", "B": "#00FF00", "C": "#0000FF", "D": "#FFFF00"}

MATRIX_2X2 = np.asarray([["a", "b"], ["b", "a"]], dtype=object)
MATRIX_3X3 = np.asarray(
    [["a", "b", "c"], ["b", "c", "a"], ["c", "a", "b"]],
    dtype=object,
)
MATRIX_4X4 = np.asarray(
    [
        ["A", "B", "A", "B"],
        ["B", "A", "B", "A"],
        ["C", "D", "C", "D"],
        ["D", "C", "D", "C"],
    ],
    dtype=object,
)
#: 不显示标签 / 图例时的本体尺寸（pt）：2×2 与 4×4 都按 20 pt 格。
BODY_40 = {"width": 40.0, "height": 40.0}
BODY_100 = {"width": 100.0, "height": 100.0}


def cell_rect(
    *,
    xmin: float,
    xmax: float,
    ymin: float,
    ymax: float,
    fill: str = "#FF00FF",
    coords: str = "cell",
    slices: Any = None,
) -> dict[str, Any]:
    spec: dict[str, Any] = {
        "layer": annotate(
            "rect",
            xmin=xmin,
            xmax=xmax,
            ymin=ymin,
            ymax=ymax,
            fill=fill,
            colour=None,
        ),
        "coords": coords,
    }
    if slices is not None:
        spec["slices"] = slices
    return spec


def point_layer(x: float, y: float) -> Layer:
    return geom_point(
        data=to_column_table({"x": [x], "y": [y]}),
        mapping=aes(x="x", y="y"),
        colour="#FF00FF",
        size=8.0,
        show_legend=False,
    )


def layer_column(layer: Layer, name: str) -> list[float]:
    return np.asarray(layer.data.column(name).values, dtype=np.float64).tolist()


def body_cells(prepared: Any) -> list[Any]:
    return [cell for cell in prepared.cells if cell.kind == "body"]


def track_cells(prepared: Any, side: str) -> list[Any]:
    return [cell for cell in prepared.cells if cell.kind == f"annotation_{side}"]


def render(plot: Any, path: Path, *, width_pt: float, height_pt: float) -> Any:
    from PIL import Image

    gg4py.ggsave(plot, path, width=width_pt / 72.0, height=height_pt / 72.0)
    return Image.open(path).convert("RGBA")


def png_pixel(image: Any, x: float, y: float, *, width: float, height: float) -> tuple[int, ...]:
    px = round(x / width * image.size[0] - 0.5)
    py = round((1.0 - y / height) * image.size[1] - 0.5)
    return image.getpixel((px, py))


def tiny_png(colour: tuple[int, int, int]) -> bytes:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (4, 4), colour).save(buffer, format="PNG")
    return buffer.getvalue()


class DecorBlockGeom(Geom):
    """自定义 `Geom`：`draw()` 在面板里直接返回一个 12 pt 方块 grob。"""

    name = "decor_block"
    required_aes = ("x", "y")
    default_aes: ClassVar[dict[str, Any]] = {"fill": "#FF00FF"}

    def draw(self, build: Any, panel: Any, coord: Any, theme: Any, metrics: Any) -> Any:
        del coord, theme, metrics
        data = build.data
        x = float(npc_values(panel, data, "x", "x")[0])
        y = float(npc_values(panel, data, "y", "y")[0])
        x_span = float(panel.x_range[1]) - float(panel.x_range[0])
        y_span = float(panel.y_range[1]) - float(panel.y_range[0])
        return rect_grob(
            unit([x], "native"),
            unit([y], "native"),
            unit([12.0 / x_span], "npc"),
            unit([12.0 / y_span], "npc"),
            default_units="native",
            name="decor-block",
            gp={"fill": "#FF00FF", "col": None},
        )


# ---------------------------------------------------------------------------
# 公开契约
# ---------------------------------------------------------------------------


def test_decorations_are_keyword_only_and_add_no_public_names() -> None:
    names = ("ggheatmap", "heatmap_annotation")
    for name in names:
        parameters = inspect.signature(getattr(gg4py.heatmap, name)).parameters
        assert "decorations" in parameters, name
        assert parameters["decorations"].kind is inspect.Parameter.KEYWORD_ONLY
    # stage 7（SIL-1427）追加计算 helper 的四个公开名字（同一个惰性子命名空间，
    # 仍不进 `gg4py.__all__`）。
    assert tuple(gg4py.heatmap.__all__) == (
        "AnnotationTrack",
        "HeatmapError",
        "color_ramp2",
        "cutree",
        "dist",
        "ggheatmap",
        "ggheatmap_list",
        "hclust",
        "heatmap_annotation",
        "kmeans",
    )
    for forbidden in ("decorate", "heatmap_decorate", "Decoration", "decorations"):
        assert forbidden not in gg4py.__all__
        assert forbidden not in gg4py.heatmap.__all__


def test_decoration_items_stay_standard_layers_and_do_not_touch_the_registry() -> None:
    before = set(registered("geom"))
    prepared = build_heatmap(
        MATRIX_2X2,
        cluster_rows=False,
        cluster_columns=False,
        color=COLORS,
        row_names=False,
        column_names=False,
        legend=False,
        decorations=annotate(
            "rect", xmin=0.5, xmax=1.5, ymin=0.5, ymax=1.5, fill="#0000FF", colour=None
        ),
        **BODY_40,
    )
    assert len(prepared.decorations) == 1
    assert prepared.decorations[0].coords == "data"
    cell = prepared.body_cell(0, 0)
    assert [layer.geom.name for layer in cell.plot.layers] == ["tile", "rect"]
    # 装饰只是普通 Layer：注册表没有新增 geom，图层类型仍是既有 rect。
    assert set(registered("geom")) == before
    assert isinstance(cell.plot.layers[-1], Layer)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"decorations": "rect"},
        {"decorations": {"coords": "cell"}},
        {"decorations": {"layer": point_layer(0.0, 0.0), "coords": "npc"}},
        {"decorations": {"layer": point_layer(0.0, 0.0), "bogus": 1}},
        {"decorations": {"layer": point_layer(0.0, 0.0), "slices": 0}},
        {"decorations": {"layer": point_layer(0.0, 0.0), "slices": {"bad": 0}}},
        {"decorations": {"layer": point_layer(0.0, 0.0), "slices": {"row": -1}}},
        {"decorations": {"layer": point_layer(0.0, 0.0), "slices": {"row": True}}},
        {"decorations": {"layer": geom_point(), "coords": "cell"}},
        {"decorations": {"layer": point_layer(4.0, 0.0), "coords": "cell"}},
        {"decorations": {"layer": point_layer(1.5, 0.5), "coords": "panel"}},
        {"decorations": ggplot() + annotate("point", x=0.0, y=0.0)},
    ],
)
def test_invalid_decorations_raise_heatmap_error(kwargs: dict[str, Any]) -> None:
    with pytest.raises(HeatmapError):
        build_heatmap(
            MATRIX_2X2,
            cluster_rows=False,
            cluster_columns=False,
            row_names=False,
            column_names=False,
            legend=False,
            **BODY_40,
            **kwargs,
        )


def test_track_rejects_slices_on_the_wrong_axis() -> None:
    # top 轨道沿列轴切分，只接受 row / 列对应的 key（不接受 row）。
    with pytest.raises(HeatmapError, match="row"):
        heatmap_annotation(
            [1.0, 2.0],
            type="points",
            side="top",
            decorations={"layer": point_layer(0.0, 0.0), "slices": {"row": 0}},
        )
    # left 轨道沿行轴切分，只接受 row（不接受 column）。
    with pytest.raises(HeatmapError, match="column"):
        heatmap_annotation(
            [1.0, 2.0],
            type="points",
            side="left",
            decorations={"layer": point_layer(0.0, 0.0), "slices": {"column": 0}},
        )


# ---------------------------------------------------------------------------
# 主热图：四类装饰
# ---------------------------------------------------------------------------


def test_annotate_rect_on_main_heatmap_cell_coordinates(tmp_path: Path) -> None:
    prepared = build_heatmap(
        MATRIX_2X2,
        cluster_rows=False,
        cluster_columns=False,
        color=COLORS,
        row_names=False,
        column_names=False,
        legend=False,
        decorations=cell_rect(xmin=0.5, xmax=1.5, ymin=0.5, ymax=1.5, fill="#0000FF"),
        **BODY_40,
    )
    layer = prepared.body_cell(0, 0).plot.layers[-1]
    # 源单元格 (row=1, col=1) → 显示位置 (1, 1) 的 tile 边界 20..40 / 0..20。
    assert layer_column(layer, "xmin") == [20.0]
    assert layer_column(layer, "xmax") == [40.0]
    assert layer_column(layer, "ymin") == [20.0]
    assert layer_column(layer, "ymax") == [0.0]

    image = render(prepared.plot, tmp_path / "annotate.png", width_pt=40.0, height_pt=40.0)
    assert png_pixel(image, 10.0, 30.0, width=40.0, height=40.0) == (255, 0, 0, 255)
    assert png_pixel(image, 30.0, 30.0, width=40.0, height=40.0) == (0, 255, 0, 255)
    assert png_pixel(image, 10.0, 10.0, width=40.0, height=40.0) == (0, 255, 0, 255)
    assert png_pixel(image, 30.0, 10.0, width=40.0, height=40.0) == (0, 0, 255, 255)


def test_ordinary_geom_layer_on_main_heatmap_cell_coordinates() -> None:
    prepared = build_heatmap(
        MATRIX_2X2,
        cluster_rows=False,
        cluster_columns=False,
        color=COLORS,
        row_names=False,
        column_names=False,
        legend=False,
        decorations={"layer": point_layer(1.0, 0.0), "coords": "cell"},
        **BODY_40,
    )
    layer = prepared.body_cell(0, 0).plot.layers[-1]
    assert layer.geom.name == "point"
    assert layer_column(layer, "x") == [30.0]
    assert layer_column(layer, "y") == [30.0]


def test_annotation_raster_on_main_heatmap_cell_coordinates(tmp_path: Path) -> None:
    prepared = build_heatmap(
        MATRIX_2X2,
        cluster_rows=False,
        cluster_columns=False,
        color=COLORS,
        row_names=False,
        column_names=False,
        legend=False,
        decorations={
            "layer": annotation_raster(tiny_png((255, 0, 255)), 0.5, 1.5, 0.5, 1.5),
            "coords": "cell",
        },
        **BODY_40,
    )
    layer = prepared.body_cell(0, 0).plot.layers[-1]
    assert layer.geom.name == "image"
    image = render(prepared.plot, tmp_path / "raster.png", width_pt=40.0, height_pt=40.0)
    assert png_pixel(image, 30.0, 10.0, width=40.0, height=40.0) == (255, 0, 255, 255)


def test_custom_geom_layer_on_main_heatmap_renders_a_grob(tmp_path: Path) -> None:
    layer = Layer(
        geom=DecorBlockGeom(),
        mapping=as_aes({"x": "x", "y": "y"}),
        data=to_column_table({"x": [1.0], "y": [0.0]}),
        inherit_aes=False,
        show_legend=False,
    )
    prepared = build_heatmap(
        MATRIX_2X2,
        cluster_rows=False,
        cluster_columns=False,
        color=COLORS,
        row_names=False,
        column_names=False,
        legend=False,
        decorations={"layer": layer, "coords": "cell"},
        **BODY_40,
    )
    cell = prepared.body_cell(0, 0)
    assert cell.plot.layers[-1].geom.name == "decor_block"
    built = build_plot(cell.plot)
    assert built.layers[-1].geom == "decor_block"
    image = render(prepared.plot, tmp_path / "custom.png", width_pt=40.0, height_pt=40.0)
    assert png_pixel(image, 30.0, 30.0, width=40.0, height=40.0) == (255, 0, 255, 255)


# ---------------------------------------------------------------------------
# 主热图：重排 / 切分后的坐标与像素
# ---------------------------------------------------------------------------


def test_cell_coordinates_follow_explicit_row_and_column_order() -> None:
    prepared = build_heatmap(
        MATRIX_3X3,
        cluster_rows=False,
        cluster_columns=False,
        color=COLORS,
        row_order=(2, 0, 1),
        column_order=(1, 2, 0),
        row_names=False,
        column_names=False,
        legend=False,
        decorations=cell_rect(xmin=0.5, xmax=1.5, ymin=1.5, ymax=2.5, fill="#123456"),
    )
    assert prepared.row_order == (2, 0, 1)
    assert prepared.column_order == (1, 2, 0)
    layer = prepared.body_cell(0, 0).plot.layers[-1]
    # 源 row=2 / col=1 在显示序里都是第 0 位：x 0..20、y 40..60。
    assert layer_column(layer, "xmin") == [0.0]
    assert layer_column(layer, "xmax") == [20.0]
    assert layer_column(layer, "ymin") == [60.0]
    assert layer_column(layer, "ymax") == [40.0]
    tiles = prepared.layout.tiles.table
    ord_row = np.asarray(tiles.column("ord_row").values)
    ord_col = np.asarray(tiles.column("ord_col").values)
    mask = (ord_row == 0) & (ord_col == 0)
    assert np.asarray(tiles.column("xmin").values)[mask].tolist() == [0.0]
    assert np.asarray(tiles.column("xmax").values)[mask].tolist() == [20.0]
    assert np.asarray(tiles.column("ymin").values)[mask].tolist() == [40.0]
    assert np.asarray(tiles.column("ymax").values)[mask].tolist() == [60.0]


def test_panel_coordinates_map_to_each_slice_panel(tmp_path: Path) -> None:
    prepared = build_heatmap(
        MATRIX_4X4,
        cluster_rows=False,
        cluster_columns=False,
        row_split=["r1", "r1", "r2", "r2"],
        column_split=["c1", "c1", "c2", "c2"],
        row_split_titles=False,
        column_split_titles=False,
        color=SPLIT_COLORS,
        row_names=False,
        column_names=False,
        legend=False,
        gap_pt=20.0,
        decorations=cell_rect(xmin=0.4, xmax=0.6, ymin=0.4, ymax=0.6, coords="panel"),
        **BODY_100,
    )
    expected = {
        (0, 0): ([24.0], [36.0], [64.0], [76.0]),
        (0, 1): ([76.0], [84.0], [64.0], [76.0]),
        (1, 0): ([24.0], [36.0], [16.0], [24.0]),
        (1, 1): ([76.0], [84.0], [16.0], [24.0]),
    }
    for row_slice, column_slice in expected:
        cell = prepared.body_cell(row_slice, column_slice)
        layer = cell.plot.layers[-1]
        xmin, xmax, ymin, ymax = expected[(row_slice, column_slice)]
        assert layer_column(layer, "xmin") == xmin
        assert layer_column(layer, "xmax") == xmax
        assert layer_column(layer, "ymin") == ymin
        assert layer_column(layer, "ymax") == ymax

    image = render(prepared.plot, tmp_path / "panel.png", width_pt=100.0, height_pt=100.0)
    # 每个切片的中心（0.4..0.6 的 panel 方块覆盖它）都是精确 #FF00FF。
    for x, y in [(30.0, 70.0), (80.0, 70.0), (30.0, 20.0), (80.0, 20.0)]:
        assert png_pixel(image, x, y, width=100.0, height=100.0) == (255, 0, 255, 255)


def test_decorations_stay_aligned_after_row_and_column_split(tmp_path: Path) -> None:
    prepared = build_heatmap(
        MATRIX_4X4,
        cluster_rows=False,
        cluster_columns=False,
        row_split=["r1", "r1", "r2", "r2"],
        column_split=["c1", "c1", "c2", "c2"],
        row_split_titles=False,
        column_split_titles=False,
        color=SPLIT_COLORS,
        row_names=False,
        column_names=False,
        legend=False,
        gap_pt=20.0,
        decorations=cell_rect(xmin=0.5, xmax=1.5, ymin=0.5, ymax=1.5),
        **BODY_100,
    )
    assert [(item.start, item.stop) for item in prepared.row_slices] == [(0, 2), (2, 4)]
    assert [(item.start, item.stop) for item in prepared.column_slices] == [(0, 2), (2, 4)]
    layer = prepared.body_cell(0, 0).plot.layers[-1]
    # 源 row=1 / col=1 的全局 tile：x 20..40、y 60..80（跨切片时仍是全局 pt）。
    assert layer_column(layer, "xmin") == [20.0]
    assert layer_column(layer, "xmax") == [40.0]
    assert layer_column(layer, "ymin") == [80.0]
    assert layer_column(layer, "ymax") == [60.0]

    image = render(prepared.plot, tmp_path / "split.png", width_pt=100.0, height_pt=100.0)
    assert png_pixel(image, 30.0, 70.0, width=100.0, height=100.0) == (255, 0, 255, 255)
    assert png_pixel(image, 10.0, 70.0, width=100.0, height=100.0) == (0, 255, 0, 255)
    assert png_pixel(image, 30.0, 90.0, width=100.0, height=100.0) == (0, 255, 0, 255)
    assert png_pixel(image, 30.0, 30.0, width=100.0, height=100.0) == (255, 255, 0, 255)


def test_slice_selector_limits_decoration_to_the_selected_slices() -> None:
    prepared = build_heatmap(
        MATRIX_4X4,
        cluster_rows=False,
        cluster_columns=False,
        row_split=["r1", "r1", "r2", "r2"],
        column_split=["c1", "c1", "c2", "c2"],
        row_split_titles=False,
        column_split_titles=False,
        color=SPLIT_COLORS,
        row_names=False,
        column_names=False,
        legend=False,
        gap_pt=20.0,
        decorations=cell_rect(
            xmin=2.5, xmax=3.5, ymin=2.5, ymax=3.5, slices={"row": 1, "column": 1}
        ),
        **BODY_100,
    )
    for cell in body_cells(prepared):
        decorated = [layer.geom.name for layer in cell.plot.layers] == ["tile", "rect"]
        assert decorated is (cell.row_slice == 1 and cell.column_slice == 1)
    selected = prepared.body_cell(1, 1).plot.layers[-1]
    # 源 row=3 / col=3，落在右下切片：x 80..100、y 20..40。
    assert layer_column(selected, "xmin") == [80.0]
    assert layer_column(selected, "xmax") == [100.0]
    assert layer_column(selected, "ymin") == [20.0]
    assert layer_column(selected, "ymax") == [0.0]


# ---------------------------------------------------------------------------
# 注释轨道：布局期重编译 + 切分
# ---------------------------------------------------------------------------


def test_track_decoration_follows_column_order_when_attached(tmp_path: Path) -> None:
    track = heatmap_annotation(
        ["a", "b", "c"],
        type="simple",
        side="top",
        colors=COLORS,
        size=20.0,
        legend=False,
        decorations=cell_rect(xmin=0.5, xmax=1.5, ymin=0.0, ymax=20.0),
    )
    standalone = track.plot.layers[-1]
    assert layer_column(standalone, "xmin") == [0.5]
    assert layer_column(standalone, "xmax") == [1.5]
    prepared = build_heatmap(
        np.asarray([["a", "b", "c"], ["c", "a", "b"]], dtype=object),
        cluster_rows=False,
        cluster_columns=False,
        column_order=(1, 0, 2),
        row_names=False,
        column_names=False,
        legend=False,
        width=60.0,
        height=40.0,
        annotation=track,
    )
    assert prepared.column_order == (1, 0, 2)
    top = track_cells(prepared, "top")[0]
    attached = top.plot.layers[-1]
    # 源列 1 在显示序第 0 位：轨道格 x 0..20（与本体 tile 中心 10 对齐）。
    assert layer_column(attached, "xmin") == [0.0]
    assert layer_column(attached, "xmax") == [20.0]
    image = render(prepared.plot, tmp_path / "track.png", width_pt=60.0, height_pt=60.0)
    assert png_pixel(image, 10.0, 50.0, width=60.0, height=60.0) == (255, 0, 255, 255)
    assert png_pixel(image, 30.0, 50.0, width=60.0, height=60.0) == (255, 0, 0, 255)


def test_track_data_coordinates_use_the_standalone_axis_indices(tmp_path: Path) -> None:
    track = heatmap_annotation(
        ["a", "b", "c"],
        type="simple",
        side="top",
        colors=COLORS,
        size=20.0,
        legend=False,
        decorations={
            "layer": annotate(
                "rect",
                xmin=0.5,
                xmax=1.5,
                ymin=0.0,
                ymax=20.0,
                fill="#FF00FF",
                colour=None,
            ),
            "coords": "data",
        },
    )
    standalone = track.plot.layers[-1]
    # §5.5.4 独立坐标系：列轨道 x 是输入序轴位索引 0..n-1。
    assert layer_column(standalone, "xmin") == [0.5]
    assert layer_column(standalone, "xmax") == [1.5]
    assert layer_column(standalone, "ymin") == [0.0]
    assert layer_column(standalone, "ymax") == [20.0]
    prepared = build_heatmap(
        np.asarray([["a", "b", "c"], ["c", "a", "b"]], dtype=object),
        cluster_rows=False,
        cluster_columns=False,
        column_order=(1, 0, 2),
        row_names=False,
        column_names=False,
        legend=False,
        width=60.0,
        height=40.0,
        annotation=track,
    )
    assert prepared.column_order == (1, 0, 2)
    attached = track_cells(prepared, "top")[0].plot.layers[-1]
    # 源列 1 在显示序第 0 位：轴坐标按 column_order 映射为 x 0..20，厚度轴原样。
    assert layer_column(attached, "xmin") == [0.0]
    assert layer_column(attached, "xmax") == [20.0]
    assert layer_column(attached, "ymin") == [0.0]
    assert layer_column(attached, "ymax") == [20.0]
    image = render(prepared.plot, tmp_path / "track-data.png", width_pt=60.0, height_pt=60.0)
    assert png_pixel(image, 10.0, 50.0, width=60.0, height=60.0) == (255, 0, 255, 255)


def test_track_decoration_without_layer_data_names_data_in_the_error() -> None:
    with pytest.raises(HeatmapError, match="data=") as excinfo:
        heatmap_annotation(
            [1.0, 2.0],
            type="points",
            side="top",
            decorations={"layer": geom_point(), "coords": "data"},
        )
    assert "coords='data'" not in str(excinfo.value)


def test_row_track_decoration_follows_row_split(tmp_path: Path) -> None:
    track = heatmap_annotation(
        ["a", "b", "c", "d"],
        type="simple",
        side="left",
        colors={"a": "#FF0000", "b": "#00FF00", "c": "#0000FF", "d": "#FFFF00"},
        size=20.0,
        legend=False,
        decorations=cell_rect(xmin=0.0, xmax=20.0, ymin=1.5, ymax=2.5),
    )
    prepared = build_heatmap(
        MATRIX_4X4,
        cluster_rows=False,
        cluster_columns=False,
        row_split=["r1", "r1", "r2", "r2"],
        row_split_titles=False,
        color=SPLIT_COLORS,
        row_names=False,
        column_names=False,
        legend=False,
        gap_pt=20.0,
        width=40.0,
        height=100.0,
        annotation=track,
    )
    left = track_cells(prepared, "left")
    assert len(left) == 2
    for cell in left:
        layer = cell.plot.layers[-1]
        # 源 row=2 是第二个切片的首行：轨道全局 y 20..40（top=40）。
        assert layer_column(layer, "ymin") == [40.0]
        assert layer_column(layer, "ymax") == [20.0]
    image = render(prepared.plot, tmp_path / "row-track.png", width_pt=60.0, height_pt=100.0)
    assert png_pixel(image, 10.0, 30.0, width=60.0, height=100.0) == (255, 0, 255, 255)
    assert png_pixel(image, 10.0, 90.0, width=60.0, height=100.0) == (255, 0, 0, 255)
    assert png_pixel(image, 10.0, 70.0, width=60.0, height=100.0) == (0, 255, 0, 255)


# ---------------------------------------------------------------------------
# 拼接：ggheatmap_list / | / /
# ---------------------------------------------------------------------------


def test_ggheatmap_list_rebuilds_cell_decorations_on_the_shared_rows(tmp_path: Path) -> None:
    plain = ggheatmap(
        MATRIX_2X2,
        cluster_rows=False,
        cluster_columns=False,
        color=COLORS,
        row_names=False,
        column_names=False,
        legend=False,
        width=40.0,
        height=40.0,
    )
    decorated = ggheatmap(
        MATRIX_2X2,
        cluster_rows=False,
        cluster_columns=False,
        color=COLORS,
        row_order=(1, 0),
        row_names=False,
        column_names=False,
        legend=False,
        width=40.0,
        height=40.0,
        decorations=cell_rect(xmin=0.5, xmax=1.5, ymin=0.5, ymax=1.5, fill="#0000FF"),
    )
    prepared = build_heatmap_list(plain, decorated, direction="horizontal")
    assert isinstance(prepared.plot, Patchwork)
    rebuilt = prepared.prepared[1]
    # 第一张热图是共享顺序（单位序）的来源，第二张被重建成同一顺序；
    # 装饰跟随源 row=1 → 显示第 1 行（底部）的 tile 20..40 / 0..20。
    assert rebuilt.row_order == (0, 1)
    layer = rebuilt.body_cell(0, 0).plot.layers[-1]
    assert layer_column(layer, "xmin") == [20.0]
    assert layer_column(layer, "xmax") == [40.0]
    assert layer_column(layer, "ymin") == [20.0]
    assert layer_column(layer, "ymax") == [0.0]

    merged = ggheatmap_list(plain, decorated, direction="horizontal")
    image = render(merged, tmp_path / "list.png", width_pt=80.0, height_pt=40.0)
    assert png_pixel(image, 70.0, 10.0, width=80.0, height=40.0) == (0, 0, 255, 255)
    assert png_pixel(image, 50.0, 10.0, width=80.0, height=40.0) == (0, 255, 0, 255)
    assert png_pixel(image, 70.0, 30.0, width=80.0, height=40.0) == (0, 255, 0, 255)


def test_pipe_composition_keeps_decorations_on_the_original_rows(tmp_path: Path) -> None:
    decorated = ggheatmap(
        MATRIX_2X2,
        cluster_rows=False,
        cluster_columns=False,
        color=COLORS,
        row_names=False,
        column_names=True,
        legend=False,
        width=40.0,
        height=40.0,
        decorations=cell_rect(xmin=0.5, xmax=1.5, ymin=0.5, ymax=1.5, fill="#0000FF"),
    )
    plain = ggheatmap(
        MATRIX_2X2,
        cluster_rows=False,
        cluster_columns=False,
        color=COLORS,
        row_names=False,
        column_names=True,
        legend=False,
        width=40.0,
        height=40.0,
    )
    image = render(decorated | plain, tmp_path / "pipe.png", width_pt=80.0, height_pt=54.0)
    assert png_pixel(image, 30.0, 24.0, width=80.0, height=54.0) == (0, 0, 255, 255)
    assert png_pixel(image, 10.0, 24.0, width=80.0, height=54.0) == (0, 255, 0, 255)
    assert png_pixel(image, 30.0, 44.0, width=80.0, height=54.0) == (0, 255, 0, 255)
    assert png_pixel(image, 70.0, 24.0, width=80.0, height=54.0) == (255, 0, 0, 255)


def test_slash_composition_keeps_decorations_on_the_original_rows(tmp_path: Path) -> None:
    decorated = ggheatmap(
        MATRIX_2X2,
        cluster_rows=False,
        cluster_columns=False,
        color=COLORS,
        row_names=True,
        column_names=False,
        legend=False,
        width=40.0,
        height=40.0,
        decorations=cell_rect(xmin=0.5, xmax=1.5, ymin=0.5, ymax=1.5, fill="#0000FF"),
    )
    plain = ggheatmap(
        MATRIX_2X2,
        cluster_rows=False,
        cluster_columns=False,
        color=COLORS,
        row_names=True,
        column_names=False,
        legend=False,
        width=40.0,
        height=40.0,
    )
    image = render(decorated / plain, tmp_path / "stack.png", width_pt=54.0, height_pt=80.0)
    assert png_pixel(image, 30.0, 50.0, width=54.0, height=80.0) == (0, 0, 255, 255)
    assert png_pixel(image, 10.0, 50.0, width=54.0, height=80.0) == (0, 255, 0, 255)
    assert png_pixel(image, 30.0, 70.0, width=54.0, height=80.0) == (0, 255, 0, 255)
    assert png_pixel(image, 30.0, 10.0, width=54.0, height=80.0) == (255, 0, 0, 255)


# ---------------------------------------------------------------------------
# 返回对象仍是标准 ggplot / Patchwork
# ---------------------------------------------------------------------------


def test_returned_objects_stay_standard_and_remain_modifiable() -> None:
    public = ggheatmap(
        MATRIX_2X2,
        cluster_rows=False,
        cluster_columns=False,
        color=COLORS,
        row_names=False,
        column_names=False,
        decorations=cell_rect(xmin=0.5, xmax=1.5, ymin=0.5, ymax=1.5),
        **BODY_40,
    )
    assert isinstance(public, Patchwork)
    themed = public + make_theme(**{"legend.position": "bottom"})
    assert isinstance(themed, Patchwork)
    assert resolve_theme(themed.annotation_theme).get("legend.position") == "bottom"

    prepared = build_heatmap(
        MATRIX_2X2,
        cluster_rows=False,
        cluster_columns=False,
        color=COLORS,
        legend=False,
        row_names=False,
        column_names=False,
        decorations=cell_rect(xmin=0.5, xmax=1.5, ymin=0.5, ymax=1.5),
        **BODY_40,
    )
    body = prepared.body_cell(0, 0).plot
    assert isinstance(body, ggplot)
    with_layer = body + geom_point(
        data=to_column_table({"x": [10.0], "y": [10.0]}),
        mapping=aes(x="x", y="y"),
        colour="#000000",
    )
    assert isinstance(with_layer, ggplot)
    assert len(with_layer.layers) == len(body.layers) + 1

    track = heatmap_annotation(
        [1.0, 2.0],
        type="points",
        side="top",
        legend=False,
        decorations=cell_rect(xmin=0.5, xmax=1.5, ymin=0.0, ymax=14.0),
    )
    assert isinstance(track.plot, ggplot)
    thicker = track + gg4py.geom_hline(yintercept=7.0)
    assert isinstance(thicker, AnnotationTrack)
    assert len(thicker.plot.layers) == len(track.plot.layers) + 1
    assert isinstance(track.plot + gg4py.geom_vline(xintercept=0.0), ggplot)


# ---------------------------------------------------------------------------
# 文档契约
# ---------------------------------------------------------------------------


def test_route_doc_writes_down_the_stage_6_contract() -> None:
    text = DOC.read_text(encoding="utf-8")
    assert "### 5.8 stage 6 图层期装饰" in text
    for phrase in (
        'coords="data"',
        'coords="cell"',
        'coords="panel"',
        "decorate_*",
        "cell_fun",
        "layer_fun",
        "decorations=",
        "Bioconductor",
        "SIL-1431",
    ):
        assert phrase in text, phrase
