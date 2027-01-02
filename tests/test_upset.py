"""SIL-1752 · `gg4py.upset`：惰性入口、UpSet 图层结构与错误口径。"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

import gg4py
from gg4py.upset import UpSetError, ggupset
from ggcore.ir import encode
from ggcore.layout.venn import upset_layout
from ggcore.plot import ggplot
from ggcore.plotspec import build_scene

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"
IR_BUDGET = 512 * 1024
DOC = REPO / "docs" / "notes" / "upset.md"


def run_python(code: str) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ, PYTHONPATH=str(SRC))
    return subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def sets_from_regions(names: tuple[str, ...], regions: dict[int, int]) -> dict[str, list[str]]:
    members: dict[str, list[str]] = {name: [] for name in names}
    for mask, count in regions.items():
        for index in range(count):
            item = f"g{mask}-{index}"
            for bit, name in enumerate(names):
                if mask >> bit & 1:
                    members[name].append(item)
    return members


BASIC = sets_from_regions(
    ("Action", "Comedy", "Drama"),
    {
        0b001: 6,
        0b010: 4,
        0b100: 3,
        0b011: 2,
        0b101: 1,
        0b111: 2,
    },
)


def test_upset_is_a_lazy_sub_namespace_off_the_top_level_surface() -> None:
    result = run_python(
        "import sys\n"
        "import gg4py\n"
        "assert 'gg4py.upset' not in sys.modules, 'import gg4py 不该加载 upset'\n"
        "assert 'gg4py.sankey' not in sys.modules, 'import gg4py 不该加载 sankey'\n"
        "assert 'upset' not in gg4py.__all__\n"
        "assert 'ggupset' not in gg4py.__all__\n"
        "from gg4py import upset\n"
        "assert upset.__name__ == 'gg4py.upset'\n"
        "assert tuple(upset.__all__) == ('UpSetError', 'ggupset')\n"
        "assert 'gg4py.upset' in sys.modules\n"
        "print('ok')\n"
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"


def test_ggupset_returns_standard_ggplot_with_all_required_layers() -> None:
    plot = ggupset(BASIC, title="UpSet")
    assert isinstance(plot, ggplot)
    geom_names = [layer.geom.name for layer in plot.layers]
    assert geom_names == ["rect", "segment", "point", "point", "text", "text", "rect", "text"]

    result = upset_layout(BASIC)
    counts = result.table.column("count").values
    bar_layer = plot.layers[0]
    assert bar_layer.data.column("count").values.tolist() == counts.tolist()
    heights = bar_layer.data.column("ymax").values - bar_layer.data.column("ymin").values
    assert np.array_equal(heights, counts.astype(np.float64))

    # 连接线只出现在 >=2 个集合的交集列里；实心点数 = 每个交集掩码的集合数之和。
    assert plot.layers[1].data.nrows == result.layer("segments").nrows
    filled_layer = plot.layers[3]
    assert bool(filled_layer.data.column("filled").values.all())
    assert filled_layer.data.nrows == int(result.layer("matrix").column("filled").values.sum())
    expected_filled = sum(mask.bit_count() for mask in (0b001, 0b010, 0b100, 0b011, 0b101, 0b111))
    assert filled_layer.data.nrows == expected_filled


def test_ggupset_set_size_bars_are_proportional_to_set_sizes() -> None:
    plot = ggupset(BASIC)
    size_layer = plot.layers[-2]
    result = upset_layout(BASIC)
    sizes = result.layer("set_sizes")
    expected = sizes.column("count").values.astype(np.float64)
    width = size_layer.data.column("xmax").values - size_layer.data.column("xmin").values
    ratios = width / width.max()
    assert np.allclose(ratios, expected / expected.max(), rtol=0.0, atol=1e-12)
    assert size_layer.data.nrows == len(BASIC)
    label_layer = plot.layers[5]
    assert label_layer.data.column("label").values.tolist() == list(BASIC)
    assert plot.layers[-1].data.nrows == len(BASIC)


def test_ggupset_top_and_style_switches() -> None:
    result = upset_layout(BASIC, top=2)
    plot = ggupset(BASIC, top=2)
    assert plot.layers[0].data.nrows == 2
    assert plot.layers[0].data.nrows == result.table.nrows

    bare = ggupset(BASIC, show_set_sizes=False, show_counts=False)
    geom_names = [layer.geom.name for layer in bare.layers]
    assert geom_names.count("rect") == 1  # 只剩交集柱，没有集合大小条
    assert geom_names.count("text") == 1  # 只剩集合名，没有频次 / 集合计数
    assert "segment" in geom_names
    assert "point" in geom_names


def test_ggupset_handles_seven_sets() -> None:
    members = sets_from_regions(
        ("BRCA", "LUAD", "COAD", "PRAD", "HNSC", "LIHC", "KIRC"),
        {0b0000001: 5, 0b0000010: 4, 0b1000000: 3, 0b1111111: 2},
    )
    plot = ggupset(members)
    assert plot.layers[0].data.nrows == 4
    filled = plot.layers[3]
    assert filled.data.nrows == 1 + 1 + 1 + 7


def test_ggupset_mapping_and_sequence_inputs_are_equivalent() -> None:
    sets = [["a", "b", "c"], ["b", "c", "d"], ["c", "d", "e"]]
    as_sequence = ggupset(sets)
    as_mapping = ggupset({"A": sets[0], "B": sets[1], "C": sets[2]})
    assert (
        as_sequence.layers[0].data.column("count").values.tolist()
        == as_mapping.layers[0].data.column("count").values.tolist()
    )


def test_ggupset_scene_is_compact_and_deterministic() -> None:
    plot = ggupset(BASIC, title="UpSet")
    first = encode(build_scene({"plot": plot, "size": [4.8, 3.8]}))
    second = encode(build_scene({"plot": plot, "size": [4.8, 3.8]}))
    assert first == second
    assert len(first) <= IR_BUDGET


@pytest.mark.parametrize(
    "sets",
    [
        {},
        {"A": [1, 2]},
        {"A": [], "B": []},
        {"A": [[]], "B": [1]},
    ],
)
def test_ggupset_wraps_layout_errors_as_upset_error(sets: object) -> None:
    with pytest.raises(UpSetError):
        ggupset(sets)  # type: ignore[arg-type]


def test_ggupset_bad_style_and_sequence_input_raise_upset_error() -> None:
    with pytest.raises(UpSetError):
        ggupset(BASIC, top=0)
    with pytest.raises(UpSetError):
        ggupset(BASIC, bar_fill="")
    with pytest.raises(UpSetError):
        ggupset(["not-a-set", 3])  # type: ignore[arg-type]


def test_upset_error_is_value_error() -> None:
    assert issubclass(UpSetError, ValueError)
    assert "ggupset" in ggupset.__doc__
    assert "ggplot" in ggupset.__doc__
    assert "Patchwork" in ggupset.__doc__
    assert "ggupset" not in gg4py.__all__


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
        "gg4py.upset",
        "ggupset",
        "ggcore.layout.venn",
    ):
        assert phrase in text, phrase
