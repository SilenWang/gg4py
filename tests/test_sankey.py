"""SIL-1752 · `gg4py.sankey`：惰性入口、桑基 / 冲积图层结构与错误口径。"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

import gg4py
from gg4py.sankey import SankeyError, ggalluvial, ggsankey
from ggcore.ir import encode
from ggcore.layout.sankey import SankeyError as LayoutSankeyError
from ggcore.layout.sankey import alluvial_layout, sankey_layout
from ggcore.plot import ggplot
from ggcore.plotspec import build_scene

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"
IR_BUDGET = 512 * 1024
DOC = REPO / "docs" / "notes" / "sankey.md"

BASIC = [
    ("Coal", "Electricity", 40.0),
    ("Coal", "Heat", 20.0),
    ("Gas", "Electricity", 35.0),
    ("Gas", "Heat", 15.0),
    ("Oil", "Electricity", 15.0),
    ("Oil", "Heat", 25.0),
    ("Electricity", "Industry", 40.0),
    ("Electricity", "Homes", 30.0),
    ("Electricity", "Transport", 20.0),
    ("Heat", "Industry", 15.0),
    ("Heat", "Homes", 20.0),
    ("Heat", "Transport", 25.0),
]

TITANIC = {
    "Class": ["1st"] * 4 + ["2nd"] * 4 + ["3rd"] * 4 + ["Crew"] * 4,
    "Sex": ["Male", "Male", "Female", "Female"] * 4,
    "Survived": ["No", "Yes", "No", "Yes"] * 4,
    "n": [
        118.0,
        62.0,
        4.0,
        141.0,
        154.0,
        25.0,
        13.0,
        93.0,
        422.0,
        88.0,
        106.0,
        90.0,
        670.0,
        192.0,
        3.0,
        20.0,
    ],
}


def run_python(code: str) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ, PYTHONPATH=str(SRC))
    return subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def text_layers(plot: ggplot) -> list[object]:
    return [layer for layer in plot.layers if layer.geom.name == "text"]


def text_labels(plot: ggplot) -> list[str]:
    out: list[str] = []
    for layer in text_layers(plot):
        out.extend(str(value) for value in layer.data.column("label").values)
    return out


def test_sankey_is_a_lazy_sub_namespace_off_the_top_level_surface() -> None:
    result = run_python(
        "import sys\n"
        "import gg4py\n"
        "assert 'gg4py.sankey' not in sys.modules, 'import gg4py 不该加载 sankey'\n"
        "assert 'gg4py.upset' not in sys.modules, 'import gg4py 不该加载 upset'\n"
        "assert 'sankey' not in gg4py.__all__\n"
        "assert 'ggsankey' not in gg4py.__all__\n"
        "assert 'ggalluvial' not in gg4py.__all__\n"
        "from gg4py import sankey\n"
        "assert sankey.__name__ == 'gg4py.sankey'\n"
        "assert tuple(sankey.__all__) == ('SankeyError', 'ggalluvial', 'ggsankey')\n"
        "assert 'gg4py.sankey' in sys.modules\n"
        "print('ok')\n"
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"


def test_sankey_error_is_the_layout_helper_error() -> None:
    assert SankeyError is LayoutSankeyError
    assert issubclass(SankeyError, ValueError)


def test_ggsankey_returns_standard_ggplot_matching_layout_geometry() -> None:
    plot = ggsankey(BASIC, title="Energy")
    assert isinstance(plot, ggplot)
    geom_names = [layer.geom.name for layer in plot.layers]
    assert geom_names.count("polygon") == 1
    assert geom_names.count("rect") == 1
    assert geom_names.count("text") == 3  # 首列外侧 / 末列外侧 / 中间列内嵌
    result = sankey_layout(BASIC)
    nodes = plot.layers[1].data
    assert nodes.column("name").values.tolist() == result.table.column("name").values.tolist()
    assert np.array_equal(nodes.column("xmin").values, result.table.column("xmin").values)
    assert np.array_equal(nodes.column("ymax").values, result.table.column("ymax").values)
    # 节点高度 = 节点值 × ky；流量带多边形组数 = 链路数。
    heights = nodes.column("ymax").values - nodes.column("ymin").values
    expected = result.table.column("value").values * float(result.meta["ky"])
    assert np.allclose(heights, expected, rtol=0.0, atol=1e-12)
    assert int(result.meta["n_links"]) == 12


def test_ggsankey_labels_auto_inside_and_none() -> None:
    auto = ggsankey(BASIC)
    labels = text_labels(auto)
    assert "Coal" in labels and "Industry" in labels and "Electricity" in labels
    assert len(text_layers(auto)) == 3

    inside = ggsankey(BASIC, label_side="inside")
    assert len(text_layers(inside)) == 1
    assert set(text_labels(inside)) == {
        "Coal",
        "Gas",
        "Oil",
        "Electricity",
        "Heat",
        "Industry",
        "Homes",
        "Transport",
    }

    hidden = ggsankey(BASIC, show_labels=False)
    assert text_layers(hidden) == []

    with pytest.raises(SankeyError):
        ggsankey(BASIC, label_side="outside")


def test_ggsankey_palette_mapping_sequence_and_errors() -> None:
    names = [
        "Coal",
        "Gas",
        "Oil",
        "Electricity",
        "Heat",
        "Industry",
        "Homes",
        "Transport",
    ]
    mapped = ggsankey(BASIC, palette={"Coal": "#111111", "Gas": "#222222"})
    scale = next(iter(mapped.scales.values()))
    values = dict(scale.params["values"])
    assert values["Coal"] == "#111111"
    assert values["Gas"] == "#222222"
    assert set(values) == set(names)

    cycled = ggsankey(BASIC, palette=["#AA0000", "#00AA00"])
    values = dict(next(iter(cycled.scales.values())).params["values"])
    node_order = [str(value) for value in cycled.layers[1].data.column("name").values]
    expected = {
        name: ("#AA0000" if index % 2 == 0 else "#00AA00") for index, name in enumerate(node_order)
    }
    assert values == expected
    # 默认调色板也覆盖全部节点。
    default = ggsankey(BASIC)
    assert len(next(iter(default.scales.values())).params["values"]) == len(names)

    with pytest.raises(SankeyError):
        ggsankey(BASIC, palette={"Unknown": "#000000"})
    with pytest.raises(SankeyError):
        ggsankey(BASIC, palette="#000000")
    with pytest.raises(SankeyError):
        ggsankey(BASIC, palette=[])


def test_ggsankey_layout_options_pass_through() -> None:
    plot = ggsankey(BASIC, order="input", xlim=(0.0, 0.8), ylim=(0.1, 0.9))
    result = sankey_layout(BASIC, order="input", xlim=(0.0, 0.8), ylim=(0.1, 0.9))
    nodes = plot.layers[1].data
    assert np.allclose(
        nodes.column("ymin").values, result.table.column("ymin").values, rtol=0.0, atol=1e-12
    )
    assert float(nodes.column("xmin").values.min()) >= 0.0
    assert float(nodes.column("xmax").values.max()) <= 0.8 + 1e-12


def test_ggsankey_legend_and_style_options() -> None:
    plot = ggsankey(BASIC, legend=True)
    assert plot.theme is not None
    with pytest.raises(SankeyError):
        ggsankey(BASIC, legend=3)  # type: ignore[arg-type]
    with pytest.raises(SankeyError):
        ggsankey(BASIC, band_alpha=1.5)
    with pytest.raises(SankeyError):
        ggsankey(BASIC, x_pad=-0.1)
    with pytest.raises(SankeyError):
        ggsankey(BASIC, node_linewidth=-0.1)


def test_ggsankey_layout_errors_surface_as_sankey_error() -> None:
    cyclic = [("A", "B", 1.0), ("B", "C", 1.0), ("C", "A", 1.0)]
    with pytest.raises(SankeyError):
        ggsankey(cyclic)
    with pytest.raises(SankeyError):
        ggsankey([])
    with pytest.raises(SankeyError):
        ggsankey([("A", "B", -1.0)])
    with pytest.raises(SankeyError):
        ggsankey(BASIC, order="unknown")


def test_ggalluvial_returns_standard_ggplot_with_axis_titles() -> None:
    plot = ggalluvial(TITANIC, ["Class", "Sex", "Survived"], weight="n", title="Titanic")
    assert isinstance(plot, ggplot)
    geom_names = [layer.geom.name for layer in plot.layers]
    assert geom_names[:2] == ["polygon", "rect"]
    labels = text_labels(plot)
    for axis in ("Class", "Sex", "Survived"):
        assert axis in labels
    for level in ("1st", "2nd", "3rd", "Crew", "Male", "Female", "No", "Yes"):
        assert level in labels

    result = alluvial_layout(TITANIC, ["Class", "Sex", "Survived"], weight="n")
    nodes = plot.layers[1].data
    assert nodes.nrows == int(result.meta["n_nodes"]) == 8
    assert int(result.meta["n_links"]) == 12
    assert float(result.meta["dropped"]) == 0.0


def test_ggalluvial_axis_titles_can_be_disabled_and_bad_axes_raise() -> None:
    named = ggalluvial(TITANIC, ["Class", "Sex", "Survived"], weight="n")
    plain = ggalluvial(
        TITANIC,
        ["Class", "Sex", "Survived"],
        weight="n",
        axis_titles=False,
    )
    assert len(text_layers(plain)) == len(text_layers(named)) - 1
    assert "Survived" not in text_labels(plain)

    with pytest.raises(SankeyError):
        ggalluvial(TITANIC, ["Class"], weight="n")
    with pytest.raises(SankeyError):
        ggalluvial(TITANIC, ["Class", "Missing"], weight="n")
    with pytest.raises(SankeyError):
        ggalluvial(TITANIC, ["Class", "Sex"], weight="missing")


def test_ggalluvial_drops_missing_weight_rows_like_layout() -> None:
    data = {
        "A": ["x", "x", "y", None],
        "B": ["u", "v", "v", "u"],
        "w": [2.0, 3.0, 1.0, 4.0],
    }
    result = alluvial_layout(data, ["A", "B"], weight="w")
    assert float(result.meta["dropped"]) == 1.0
    plot = ggalluvial(data, ["A", "B"], weight="w")
    assert plot.layers[1].data.nrows == int(result.meta["n_nodes"])


def test_sankey_and_alluvial_scenes_are_compact_and_deterministic() -> None:
    for plot, size in (
        (ggsankey(BASIC, title="Energy"), (4.9, 3.7)),
        (ggalluvial(TITANIC, ["Class", "Sex", "Survived"], weight="n"), (5.4, 4.0)),
    ):
        first = encode(build_scene({"plot": plot, "size": list(size)}))
        second = encode(build_scene({"plot": plot, "size": list(size)}))
        assert first == second
        assert len(first) <= IR_BUDGET


def test_sankey_helpers_are_documented_and_off_the_top_level() -> None:
    assert "ggplot" in ggsankey.__doc__
    assert "Patchwork" in ggsankey.__doc__
    assert "ggplot" in ggalluvial.__doc__
    assert "Patchwork" in ggalluvial.__doc__
    assert "ggsankey" not in gg4py.__all__
    assert "ggalluvial" not in gg4py.__all__


def test_route_doc_has_the_required_sections_and_branch_constraints() -> None:
    text = DOC.read_text(encoding="utf-8")
    for heading in (
        "## 1. 目标与边界",
        "## 2. 入口与 API",
        "## 3. 图层结构",
        "## 4. 示例与实测",
        "## 5. 惰性加载与公开面",
        "## 6. 已知限制",
        "## 7. 验收口径",
    ):
        assert heading in text, heading
    for phrase in (
        "gg4py-heatmap",
        "base 指向 `gg4py-heatmap`",
        "gg4py.sankey",
        "ggsankey",
        "ggalluvial",
        "ggcore.layout.sankey",
    ):
        assert phrase in text, phrase
