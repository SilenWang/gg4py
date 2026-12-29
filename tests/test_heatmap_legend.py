"""SIL-1426 · 图例（stage 5）：连续 / 离散色标、方向、标题 / 刻度、二维排布与 guide_custom 兜底。

四层证据：

1. **契约**：`ggheatmap(legend=...)`、`heatmap_annotation(legend=/name=)` 与
   `ggheatmap_list(guides=...)` 的稳定参数表（`docs/notes/heatmap.md` §5.7），
   包括错误输入与 `Guide` 映射；
2. **既有 guide 体系**：连续 → `GuideColourbar`、离散 → `GuideLegend`、自定义 /
   组合 / 轨道图例 → `GuideCustom`，不新增 guide 类型；
3. **几何**：与 R 4.5.3 / ggplot2 4.0.3 的 guide 夹具
   `tests/fixtures/guide_r_reference.json`（`theme_void` 图例）锚定；二维排布
   用 `ggcore.composition` 的 `guide_area` / `set_guide_area` /
   `set_guide_layout` 实测 guide-box 与各图例位置；
4. **像素**：渲染 PNG，扫描只出现在图例里的颜色（`override_aes` 键色 / custom
   grob 色），按包围盒与中心像素断言精确 RGB。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

import gg4py
from gg4py.heatmap import (
    HeatmapError,
    ggheatmap,
    ggheatmap_list,
    heatmap_annotation,
)
from ggcore.build import build_plot
from ggcore.composition import (
    Patchwork,
    _build_units,
    guide_area,
    set_guide_area,
    set_guide_layout,
    wrap_plots,
)
from ggcore.data import Column, ColumnTable
from ggcore.grobs import rect_grob
from ggcore.guide import (
    GuideColourbar,
    GuideCustom,
    GuideLegend,
    build_guides,
    guide_colourbar,
    guide_custom,
    guide_legend,
    guide_none,
    legend_layout,
)
from ggcore.theme import resolve_theme
from ggcore.theme import theme as make_theme
from ggcore.units import unit
from ggcore.viewport import gpar
from ggskia.text import ShaperMetrics

REPO = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "guide_r_reference.json"
GUIDE_REFERENCE = json.loads(FIXTURE.read_text(encoding="utf-8"))
METRICS = ShaperMetrics()

COLORS = {"a": "#FF0000", "b": "#00FF00", "c": "#0000FF"}
RGB_KEY = (0x12, 0x34, 0x56)
RGB_CUSTOM = (0xAB, 0xCD, 0xEF)
RGB_TRACK = (0x65, 0x43, 0x21)


# ---------------------------------------------------------------------------
# 辅助
# ---------------------------------------------------------------------------


def categorical_table(rows: list[list[str]], levels: tuple[str, ...]) -> ColumnTable:
    """把字符串矩阵包成 `ColumnTable`（离散热图；避免数字样字符串被升成连续）。"""
    index = {level: position for position, level in enumerate(levels)}
    columns = []
    for column in range(len(rows[0])):
        values = [row[column] for row in rows]
        columns.append(
            (
                f"c{column}",
                Column(
                    "categorical",
                    np.array([index[value] for value in values], dtype=np.int32),
                    levels=levels,
                ),
            )
        )
    return ColumnTable(columns)


def guide_entries(plot: Any) -> tuple[Any, ...]:
    units = _build_units(plot, metrics=METRICS)
    assert units.guide is not None
    return units.guide.entries


def guide_plan(plot: Any) -> Any:
    return _build_units(plot, metrics=METRICS).guide


def ggplot_legends(plot: Any) -> list[tuple[str | None, Any, Any]]:
    build = build_plot(plot)
    resolved = resolve_theme(build.theme)
    out = []
    theme_position = resolved.get("legend.position")
    fallback = theme_position if isinstance(theme_position, str) else "right"
    if fallback == "none":
        return []
    for built in build_guides(build):
        guide = built.guide
        position = getattr(guide, "position", None) or fallback
        out.append((built.title, guide, legend_layout(built, resolved, position, metrics=METRICS)))
    return out


def render(
    plot: Any,
    tmp_path: Path,
    name: str,
    *,
    width_in: float = 4.0,
    height_in: float = 3.0,
) -> Any:
    from PIL import Image

    path = tmp_path / name
    gg4py.ggsave(plot, path, width=width_in, height=height_in)
    return Image.open(path).convert("RGB")


def color_bbox(
    image: Any, rgb: tuple[int, int, int]
) -> tuple[int, tuple[int, int, int, int] | None]:
    array = np.asarray(image)
    mask = (array[:, :, 0] == rgb[0]) & (array[:, :, 1] == rgb[1]) & (array[:, :, 2] == rgb[2])
    ys, xs = np.where(mask)
    if xs.size == 0:
        return 0, None
    return int(mask.sum()), (int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max()))


def assert_bbox_hits(
    image: Any,
    rgb: tuple[int, int, int],
    *,
    count: int,
    bbox: tuple[int, int, int, int],
) -> None:
    measured, box = color_bbox(image, rgb)
    assert box == bbox
    assert measured == count
    left, right, top, bottom = box
    center = (round((left + right) / 2), round((top + bottom) / 2))
    assert image.getpixel(center) == rgb


def custom_box() -> GuideCustom:
    grob = rect_grob(0.0, 0.0, 1.0, 1.0, default_units="cm", gp=gpar(fill="#ABCDEF"))
    return guide_custom(grob, width=unit(1.0, "cm"), height=unit(1.0, "cm"), title="Custom")


# ---------------------------------------------------------------------------
# 契约：默认映射 / 方位 / 标题 / 刻度 / 错误输入
# ---------------------------------------------------------------------------


def test_default_legend_maps_continuous_to_colourbar_and_discrete_to_legend() -> None:
    continuous = ggheatmap(
        np.arange(12.0).reshape(3, 4),
        cluster_rows=False,
        cluster_columns=False,
    )
    entries = guide_entries(continuous)
    assert len(entries) == 1
    assert isinstance(entries[0].guide_build.guide, GuideColourbar)
    assert entries[0].side == "right"
    assert entries[0].guide_build.title == "fill"

    discrete = ggheatmap(
        np.asarray([["a", "b"], ["c", "a"]], dtype=object),
        cluster_rows=False,
        cluster_columns=False,
        color=COLORS,
    )
    entries = guide_entries(discrete)
    assert len(entries) == 1
    assert isinstance(entries[0].guide_build.guide, GuideLegend)
    assert [key.label for key in entries[0].guide_build.keys] == ["a", "b", "c"]

    for disabled in (False, "none", guide_none()):
        hidden = ggheatmap(
            np.arange(12.0).reshape(3, 4),
            cluster_rows=False,
            cluster_columns=False,
            legend=disabled,
        )
        assert guide_plan(hidden) is None


def test_legend_position_direction_and_scale_controls_map_to_existing_guides() -> None:
    table = categorical_table(
        [["4", "6", "8"], ["6", "8", "4"], ["8", "4", "6"]],
        ("4", "6", "8"),
    )
    vertical = ggheatmap(table, cluster_rows=False, cluster_columns=False, legend={"title": "cyl"})
    entry = guide_entries(vertical)[0]
    assert entry.side == "right"
    assert entry.legend.direction == "vertical"
    assert entry.legend.width_cm == pytest.approx(0.9755572973149733)
    assert entry.legend.height_cm == pytest.approx(2.3692185863774733)
    assert entry.legend.keys[0].box.width_cm == pytest.approx(0.6096)
    assert entry.legend.keys[0].box.height_cm == pytest.approx(0.6096)

    top = ggheatmap(
        table,
        cluster_rows=False,
        cluster_columns=False,
        legend={"title": "cyl", "position": "top"},
    )
    entry = guide_entries(top)[0]
    assert guide_plan(top).position == "top"
    assert entry.side == "top"
    assert entry.legend.direction == "horizontal"
    assert entry.legend.width_cm == pytest.approx(3.980849637839493)
    assert entry.legend.height_cm == pytest.approx(0.6096)

    horizontal = ggheatmap(
        table,
        cluster_rows=False,
        cluster_columns=False,
        legend={"title": "cyl", "direction": "horizontal"},
    )
    entry = guide_entries(horizontal)[0]
    assert entry.side == "right"
    assert entry.legend.direction == "horizontal"
    assert entry.legend.width_cm == pytest.approx(3.980849637839493)
    assert entry.legend.height_cm == pytest.approx(0.6096)

    left = ggheatmap(
        table,
        cluster_rows=False,
        cluster_columns=False,
        legend={"title": "cyl", "position": "left"},
    )
    assert guide_plan(left).position == "left"
    assert guide_entries(left)[0].side == "left"

    continuous = ggheatmap(
        np.arange(12.0).reshape(3, 4),
        cluster_rows=False,
        cluster_columns=False,
        legend={
            "title": "Score",
            "breaks": [0.0, 4.0, 8.0, 11.0],
            "labels": ["low", "q1", "q3", "high"],
            "guide": guide_colourbar(nbin=32),
        },
    )
    entry = guide_entries(continuous)[0]
    assert isinstance(entry.guide_build.guide, GuideColourbar)
    assert entry.guide_build.guide.nbin == 32
    assert entry.guide_build.title == "Score"
    assert [key.label for key in entry.guide_build.keys] == ["low", "q1", "q3", "high"]
    assert entry.legend.width_cm == pytest.approx(1.389836919710807)
    assert entry.legend.height_cm == pytest.approx(3.5884185863774733)
    assert entry.legend.bar.width_cm == pytest.approx(0.6096)
    assert entry.legend.bar.height_cm == pytest.approx(3.048)
    # 上游 guide 快照 `docs/cases/guide-colourbar/expected.svg` 的色条是
    # 17.28pt × 86.40pt；与实测 0.6096cm × 3.048cm 换算后逐值相等。
    bar_svg = (REPO / "docs" / "cases" / "guide-colourbar" / "expected.svg").read_text(
        encoding="utf-8"
    )
    assert "width='17.28' height='86.40'" in bar_svg
    assert entry.legend.bar.width_cm * 72.0 / 2.54 == pytest.approx(17.28)
    assert entry.legend.bar.height_cm * 72.0 / 2.54 == pytest.approx(86.4)


def test_legend_geometry_matches_upstream_guide_fixture() -> None:
    table = categorical_table(
        [["4", "6", "8"], ["6", "8", "4"], ["8", "4", "6"]],
        ("4", "6", "8"),
    )
    heatmap_plot = ggheatmap(
        table,
        cluster_rows=False,
        cluster_columns=False,
        legend={"title": "cyl"},
    )
    entry = guide_entries(heatmap_plot)[0]
    fixture = GUIDE_REFERENCE["cases"]["theme_void"]["legends"]["guides"][0]
    # R 4.5.3 / ggplot2 4.0.3 夹具：theme_void 下 3 键离散图例。
    width_delta = abs(entry.legend.width_cm - fixture["width"])
    height_delta = abs(entry.legend.height_cm - fixture["height"])
    assert width_delta <= 0.05
    assert height_delta <= 0.05
    assert entry.legend.width_cm == pytest.approx(0.9755572973149733)
    assert entry.legend.height_cm == pytest.approx(2.3692185863774733)
    assert (round(width_delta, 7), round(height_delta, 7)) == (0.0038756, 0.0168804)

    # 上游 guide 快照 `docs/cases/upstream-guides-legend-on-right/expected.svg`
    # 的图例键底框是 17.28pt 见方；0.6096cm × 72 / 2.54 = 17.28pt。
    upstream_svg = (
        REPO / "docs" / "cases" / "upstream-guides-legend-on-right" / "expected.svg"
    ).read_text(encoding="utf-8")
    assert "width='17.28' height='17.28'" in upstream_svg
    key_pt = entry.legend.keys[0].box.width_cm * 72.0 / 2.54
    key_height_pt = entry.legend.keys[0].box.height_cm * 72.0 / 2.54
    assert (key_pt, key_height_pt) == (pytest.approx(17.28), pytest.approx(17.28))

    # 横向（top）方向与既有 key 尺寸（`tests/test_guide.py` 的 legend.key.size）：
    # 1.2 lines = 0.6096 cm = 17.28pt。
    top_plot = ggheatmap(
        table,
        cluster_rows=False,
        cluster_columns=False,
        legend={"title": "cyl", "position": "top"},
    )
    top_entry = guide_entries(top_plot)[0]
    assert top_entry.legend.direction == "horizontal"
    assert top_entry.legend.width_cm > top_entry.legend.height_cm
    assert top_entry.legend.width_cm == pytest.approx(3.980849637839493)
    assert top_entry.legend.height_cm == pytest.approx(0.6096)


def test_legend_validation_errors() -> None:
    table = categorical_table([["a", "b"], ["b", "a"]], ("a", "b"))
    numeric = np.arange(6.0).reshape(2, 3)
    with pytest.raises(HeatmapError, match="方位"):
        ggheatmap(numeric, cluster_rows=False, cluster_columns=False, legend="middle")
    with pytest.raises(HeatmapError, match="不认识"):
        ggheatmap(numeric, cluster_rows=False, cluster_columns=False, legend={"side": "top"})
    with pytest.raises(HeatmapError, match="direction"):
        ggheatmap(
            numeric,
            cluster_rows=False,
            cluster_columns=False,
            legend={"direction": "diagonal"},
        )
    with pytest.raises(HeatmapError, match="title"):
        ggheatmap(
            numeric,
            cluster_rows=False,
            cluster_columns=False,
            legend={"title": 3},
        )
    with pytest.raises(HeatmapError, match="guide"):
        ggheatmap(
            numeric,
            cluster_rows=False,
            cluster_columns=False,
            legend={"guide": "spiral"},
        )
    with pytest.raises(HeatmapError, match="不能同时给"):
        ggheatmap(
            numeric,
            cluster_rows=False,
            cluster_columns=False,
            legend={"guide": guide_colourbar(), "custom": custom_box()},
        )
    with pytest.raises(HeatmapError, match="nbin"):
        ggheatmap(numeric, cluster_rows=False, cluster_columns=False, legend={"nbin": 1})
    with pytest.raises(HeatmapError, match="labels"):
        ggheatmap(
            numeric,
            cluster_rows=False,
            cluster_columns=False,
            legend={"breaks": [0.0, 5.0], "labels": ["a", "b", "c"]},
        )
    with pytest.raises(HeatmapError, match="breaks"):
        ggheatmap(
            numeric,
            cluster_rows=False,
            cluster_columns=False,
            legend={"breaks": ["x"]},
        )
    with pytest.raises(HeatmapError, match="breaks"):
        ggheatmap(
            numeric,
            cluster_rows=False,
            cluster_columns=False,
            legend={"labels": ["a"]},
        )
    with pytest.raises(HeatmapError, match="guide_colourbar"):
        ggheatmap(
            table,
            cluster_rows=False,
            cluster_columns=False,
            legend={"guide": guide_colourbar()},
        )
    with pytest.raises(HeatmapError, match="breaks"):
        ggheatmap(
            table,
            cluster_rows=False,
            cluster_columns=False,
            legend={"breaks": ["a"]},
        )
    with pytest.raises(HeatmapError, match="ticks"):
        ggheatmap(
            table,
            cluster_rows=False,
            cluster_columns=False,
            legend={"ticks": False},
        )
    with pytest.raises(HeatmapError, match="legend"):
        ggheatmap(numeric, cluster_rows=False, cluster_columns=False, legend=42)


# ---------------------------------------------------------------------------
# guide_custom 兜底 / 注释轨道图例
# ---------------------------------------------------------------------------


def test_custom_guide_fallback_accepts_guide_custom_or_grob_option() -> None:
    matrix = np.asarray([["a", "b"], ["c", "a"]], dtype=object)
    custom = custom_box()
    plots = [
        ggheatmap(
            matrix,
            cluster_rows=False,
            cluster_columns=False,
            color=COLORS,
            legend={"custom": custom},
        ),
        ggheatmap(
            matrix,
            cluster_rows=False,
            cluster_columns=False,
            color=COLORS,
            legend={"guide": custom},
        ),
        ggheatmap(
            matrix,
            cluster_rows=False,
            cluster_columns=False,
            color=COLORS,
            legend=custom,
        ),
    ]
    for plot in plots:
        entries = guide_entries(plot)
        assert len(entries) == 1
        assert isinstance(entries[0].guide_build.guide, GuideCustom)
        assert entries[0].guide_build.title == "Custom"
        assert entries[0].legend.width_cm == pytest.approx(1.33697265625)
        assert entries[0].legend.height_cm == pytest.approx(1.5588)

    grob_only = ggheatmap(
        matrix,
        cluster_rows=False,
        cluster_columns=False,
        color=COLORS,
        legend={"custom": custom.grob, "title": "Boxed"},
    )
    entries = guide_entries(grob_only)
    assert isinstance(entries[0].guide_build.guide, GuideCustom)
    assert entries[0].guide_build.title == "Boxed"


def test_annotation_track_legend_spec_and_name() -> None:
    track = heatmap_annotation(
        ["a", "b", "c", "a"],
        type="simple",
        name="cat",
        side="top",
        legend={"position": "bottom", "direction": "horizontal", "title": "Group"},
    )
    legends = ggplot_legends(track.plot)
    assert len(legends) == 1
    title, guide, layout = legends[0]
    assert title == "Group"
    assert isinstance(guide, GuideLegend)
    assert layout.direction == "horizontal"
    assert layout.width_cm == pytest.approx(4.567669977466229)
    assert layout.height_cm == pytest.approx(0.6096)

    named = heatmap_annotation(["a", "b", "c"], type="simple", name="cat", side="top")
    title, guide, _ = ggplot_legends(named.plot)[0]
    assert title == "cat"
    assert isinstance(guide, GuideLegend)

    numeric = heatmap_annotation(
        [1.0, 2.0, 3.0, 4.0],
        type="simple",
        name="score",
        side="top",
        legend={"guide": guide_colourbar(nbin=32, title="Score"), "position": "top"},
    )
    legends = ggplot_legends(numeric.plot)
    assert legends[0][0] == "Score"
    assert isinstance(legends[0][1], GuideColourbar)
    assert legends[0][1].nbin == 32
    assert legends[0][2].direction == "horizontal"

    hidden = heatmap_annotation(
        ["a", "b", "c"], type="simple", name="cat", side="top", legend=False
    )
    assert ggplot_legends(hidden.plot) == []

    custom = heatmap_annotation(
        ["a", "b", "c"],
        type="simple",
        name="cat",
        side="top",
        legend={"custom": custom_box()},
    )
    title, guide, _ = ggplot_legends(custom.plot)[0]
    assert title == "Custom"
    assert isinstance(guide, GuideCustom)


def test_annotation_track_custom_legend_is_collected_inside_heatmap() -> None:
    matrix = np.asarray([["a", "b", "c", "a"], ["b", "c", "a", "b"]], dtype=object)
    track = heatmap_annotation(
        ["a", "b", "c", "a"],
        type="simple",
        name="cat",
        side="top",
        legend={"custom": custom_box()},
    )
    plot = ggheatmap(
        matrix,
        cluster_rows=False,
        cluster_columns=False,
        color=COLORS,
        annotation=track,
        legend=False,
    )
    entries = guide_entries(plot)
    assert len(entries) == 1
    assert isinstance(entries[0].guide_build.guide, GuideCustom)
    assert entries[0].guide_build.title == "Custom"


# ---------------------------------------------------------------------------
# 多图例二维排布：组合层 guide_area / set_guide_area / set_guide_layout
# ---------------------------------------------------------------------------


def test_multi_legend_2d_layout_uses_composition_helpers() -> None:
    tracks = [
        heatmap_annotation(["a", "b", "c", "a"], type="simple", name=f"T{index}", side="top")
        for index in range(3)
    ]
    merged = ggheatmap_list(
        *tracks,
        guides={
            "mode": "collect",
            "area": "right",
            "layout": {
                "guides_ncol": 2,
                "guides_byrow": True,
                "guides_direction": "horizontal",
            },
        },
    )
    units = _build_units(merged, metrics=METRICS)
    assert units.guide is not None
    assert units.guide.guide_area
    assert units.guide.position == "right"
    assert [entry.guide_build.title for entry in units.guide.entries] == ["T0", "T1", "T2"]
    assert units.guide.layout.width_cm == pytest.approx(2.3377203784960043)
    assert units.guide.layout.height_cm == pytest.approx(5.125042956621004)
    boxes = [(box.x_cm, box.y_cm, box.width_cm, box.height_cm) for box in units.guide.layout.boxes]
    assert boxes == [
        (0.0, 2.755824370243531, 0.9755572973149733, 2.3692185863774733),
        (1.3621630811810312, 2.755824370243531, 0.9755572973149733, 2.3692185863774733),
        (0.0, 0.0, 0.9755572973149733, 2.3692185863774733),
    ]

    # 同样的二维排布也可以用组合层公开函数直接拼出来（不依赖 guides dict）。
    manual = set_guide_area(
        set_guide_layout(
            ggheatmap_list(*tracks),
            guides_ncol=2,
            guides_byrow=True,
            guides_direction="horizontal",
        ),
        "right",
    )
    manual_units = _build_units(manual, metrics=METRICS)
    assert manual_units.guide is not None
    assert manual_units.guide.guide_area
    assert manual_units.guide.layout.width_cm == pytest.approx(units.guide.layout.width_cm)
    assert manual_units.guide.layout.height_cm == pytest.approx(units.guide.layout.height_cm)
    assert [(box.x_cm, box.y_cm) for box in manual_units.guide.layout.boxes] == [
        (box.x_cm, box.y_cm) for box in units.guide.layout.boxes
    ]

    # `guide_area()` 作为一格参与 collect 也能承载收集后的图例。
    first = heatmap_annotation(["a", "b", "c", "a"], type="simple", name="T0", side="top")
    second = heatmap_annotation(["a", "b", "c", "a"], type="simple", name="T1", side="top")
    with_cell = wrap_plots(first.plot, second.plot, guide_area(), ncol=1, guides="collect")
    cell_units = _build_units(with_cell, metrics=METRICS)
    assert cell_units.guide is not None
    assert cell_units.guide.guide_area
    assert [entry.guide_build.title for entry in cell_units.guide.entries] == ["T0", "T1"]


def test_heatmap_list_guides_collects_main_and_track_legends() -> None:
    matrix = np.asarray([["a", "b"], ["c", "a"]], dtype=object)
    tracks = [
        heatmap_annotation(["a", "b"], type="simple", name=f"top{index}", side="top")
        for index in range(2)
    ]
    first = ggheatmap(
        matrix,
        cluster_rows=False,
        cluster_columns=False,
        color=COLORS,
        annotation=tracks[0],
        legend={"title": "main"},
    )
    second = ggheatmap(
        matrix,
        cluster_rows=False,
        cluster_columns=False,
        color=COLORS,
        annotation=tracks[1],
        legend={"title": "main"},
    )
    merged = ggheatmap_list(
        first,
        second,
        guides={
            "mode": "collect",
            "area": "right",
            "layout": {"guides_ncol": 1, "guides_direction": "vertical"},
        },
    )
    units = _build_units(merged, metrics=METRICS)
    assert units.guide is not None and units.guide.guide_area
    titles = [entry.guide_build.title for entry in units.guide.entries]
    assert titles.count("main") == 1
    assert titles.count("top0") == 1 and titles.count("top1") == 1
    assert len(units.guide.entries) == 3
    assert units.guide.layout.height_cm > units.guide.layout.width_cm


def test_heatmap_list_guides_mapping_validation() -> None:
    matrix = np.asarray([["a", "b"], ["c", "a"]], dtype=object)
    plot = ggheatmap(matrix, cluster_rows=False, cluster_columns=False, color=COLORS)
    with pytest.raises(HeatmapError, match="guides"):
        ggheatmap_list(plot, guides="sideways")
    with pytest.raises(HeatmapError, match="不认识"):
        ggheatmap_list(plot, guides={"mode": "collect", "spread": 2})
    with pytest.raises(HeatmapError, match="mode"):
        ggheatmap_list(plot, guides={"mode": "sideways"})
    with pytest.raises(HeatmapError, match="area"):
        ggheatmap_list(plot, guides={"mode": "collect", "area": "middle"})
    with pytest.raises(HeatmapError, match="collect"):
        ggheatmap_list(plot, guides={"mode": "keep", "area": "right"})
    with pytest.raises(HeatmapError, match="layout"):
        ggheatmap_list(plot, guides={"mode": "collect", "layout": {"unknown": 1}})
    with pytest.raises(HeatmapError, match="guide"):
        ggheatmap_list(plot, guides={"mode": "collect", "layout": {"guides_ncol": 0}})
    with pytest.raises(HeatmapError, match="guide"):
        ggheatmap_list(
            plot,
            guides={"mode": "collect", "layout": {"guides_direction": "diagonal"}},
        )


# ---------------------------------------------------------------------------
# 返回对象可继续 + guides() / + theme(legend.*)
# ---------------------------------------------------------------------------


def test_returned_patchwork_stays_modifiable_with_guides_and_theme() -> None:
    matrix = np.asarray([["a", "b"], ["c", "a"]], dtype=object)
    plot = ggheatmap(
        matrix,
        cluster_rows=False,
        cluster_columns=False,
        color=COLORS,
        legend={"title": "original"},
    )
    assert isinstance(plot, Patchwork)

    changed = plot + gg4py.guides(fill=guide_legend(title="Changed"))
    assert isinstance(changed, Patchwork)
    entries = guide_entries(changed)
    assert len(entries) == 1
    assert entries[0].guide_build.title == "Changed"

    hidden = plot + gg4py.guides(fill="none")
    assert isinstance(hidden, Patchwork)
    assert guide_plan(hidden) is None

    themed = plot + make_theme(**{"legend.position": "bottom"})
    assert isinstance(themed, Patchwork)
    plan = guide_plan(themed)
    assert plan is not None and plan.position == "bottom"

    custom = plot + gg4py.guides(fill="none", custom_legend=custom_box())
    entries = guide_entries(custom)
    assert len(entries) == 1
    assert isinstance(entries[0].guide_build.guide, GuideCustom)
    assert entries[0].guide_build.title == "Custom"


# ---------------------------------------------------------------------------
# 像素：图例键 / 自定义图例命中精确 RGB
# ---------------------------------------------------------------------------


def test_pixel_legend_key_and_custom_fallback_hit_exact_rgb(tmp_path: Path) -> None:
    matrix = np.asarray([["a", "b"], ["c", "a"]], dtype=object)

    keyed = ggheatmap(
        matrix,
        cluster_rows=False,
        cluster_columns=False,
        color=COLORS,
        legend={"title": "cat", "guide": guide_legend(override_aes={"fill": "#123456"})},
    )
    image = render(keyed, tmp_path, "legend-key.png")
    assert_bbox_hits(image, RGB_KEY, count=784, bbox=(261, 276, 90, 140))

    custom = ggheatmap(
        matrix,
        cluster_rows=False,
        cluster_columns=False,
        color=COLORS,
        legend={"custom": custom_box()},
    )
    image = render(custom, tmp_path, "legend-custom.png")
    assert_bbox_hits(image, RGB_CUSTOM, count=676, bbox=(237, 262, 117, 142))

    track = heatmap_annotation(
        ["a", "b", "c", "a"],
        type="simple",
        side="top",
        legend={"title": "Track", "guide": guide_legend(override_aes={"fill": "#654321"})},
    )
    image = render(track.plot, tmp_path, "track-legend.png", width_in=4.0, height_in=2.0)
    assert_bbox_hits(image, RGB_TRACK, count=784, bbox=(261, 276, 54, 104))

    track_custom = heatmap_annotation(
        ["a", "b", "c", "a"],
        type="simple",
        side="top",
        legend={"custom": custom_box()},
    )
    image = render(track_custom.plot, tmp_path, "track-custom.png", width_in=4.0, height_in=2.0)
    assert_bbox_hits(image, RGB_CUSTOM, count=676, bbox=(237, 262, 81, 106))

    track_in_heatmap = heatmap_annotation(
        ["a", "b", "c", "a"],
        type="simple",
        side="top",
        colors=COLORS,
        legend={"title": "Top", "guide": guide_legend(override_aes={"fill": "#654321"})},
    )
    composed = ggheatmap(
        np.asarray([["a", "b", "c", "a"], ["b", "c", "a", "b"]], dtype=object),
        cluster_rows=False,
        cluster_columns=False,
        color=COLORS,
        annotation=track_in_heatmap,
        legend=False,
    )
    image = render(composed, tmp_path, "track-in-heatmap.png")
    assert_bbox_hits(image, RGB_TRACK, count=784, bbox=(261, 276, 90, 140))
