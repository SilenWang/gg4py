"""SIL-1132：显式 `limits` 含 NA / 重复水平时，水平表与位置号同源。

SIL-1100 把「轴刻度与几何位置同源」收敛到 `DiscreteScale.levels`，但显式
`limits` 里的 `None`（R 的 `NA`）仍被 `levels` 滤掉、而 `codes()` 仍按
`limits` 给它留位置，两处编号错一格；重复水平也会让 `levels.index() + 1`
与 `match()` 的号不一致。

这里对拍 ggplot2 4.0.3 的 `ggplot_build()`（夹具由
`pixi run -e refs refs:discrete-levels` 生成）：

- `c("b", NA, "a")` → breaks `b, NA, a`，bar 的 x = 3, 1（a, b），NA 在 2 号；
- `c("a", "b", "b", "c")` → breaks `a, b, c`，但 `c` 是 **4 号**（重复项占过的
  槽位不消失，R 的 `match(x, limits)`）；
- `c(NA, "a", NA, "b")` → breaks `NA, a, b`，`b` 是 4 号。

所有号都出自 `DiscreteScale.level_positions()`（`scales.discrete_position_of()`），
`levels` / `breaks()` / `codes()` / `axis._tick_positions` / `geom.scene` 的
`_grid_positions` / `_value_code` 不再各自 `index() + 1`。
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

from ggcore.axis import axis_ticks
from ggcore.build import build_plot
from ggcore.components import Scale
from ggcore.data import Column, ColumnTable
from ggcore.geom.scene import _grid_positions, _value_code
from ggcore.plot import aes, geom_col, ggplot, scale_x_discrete
from ggcore.scales import discrete_position_of, scale_from_component

REPO = Path(__file__).resolve().parents[1]
FIXTURE = REPO / "tests" / "fixtures" / "discrete_levels_r_reference.json"
TOLERANCE = 1e-12

#: 夹具里钉死的 case（改夹具就要同时改这里，防止悄悄少比）。
EXPECTED_CASES = {
    "data_na_without_limits",
    "duplicate_at_start",
    "labels_duplicate",
    "labels_na_middle",
    "duplicate_levels",
    "na_and_duplicate",
    "na_first",
    "na_last",
    "na_middle",
    "na_middle_with_unseen",
    "na_only",
    "na_with_categorical",
}


@pytest.fixture(scope="module")
def reference() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _column(values: list) -> Column:
    """夹具里的值 → Column（null → NA）。"""
    missing = np.array([value is None for value in values], dtype=bool)
    data = np.array(["" if value is None else str(value) for value in values], dtype=object)
    return Column("str", data, na_mask=missing)


def _train_column(case: dict) -> Column:
    if case["id"] == "na_with_categorical":
        # factor(c("a","b","c"), levels = c("c","b","a")) → 顺序是 factor 的 levels。
        index = {"c": 0, "b": 1, "a": 2}
        return Column(
            "categorical",
            np.array([index[value] for value in case["train"]], dtype=np.int32),
            levels=("c", "b", "a"),
        )
    return _column(case["train"])


def _trained_scale(case: dict):
    scale = scale_from_component(Scale(case["scale"], case["aesthetic"], dict(case["params"])))
    scale.train(scale.transform(_train_column(case)))
    return scale


def _table(values: list) -> ColumnTable:
    g = _column(values)
    y = Column("float", np.arange(1.0, len(values) + 1.0))
    return ColumnTable([("g", g), ("y", y)])


def _build(case: dict):
    params = dict(case["params"])
    column = _train_column(case)
    y = Column("float", np.arange(1.0, column.size + 1.0))
    plot = ggplot(ColumnTable([("g", column), ("y", y)]), aes(x="g", y="y")) + geom_col()
    if params.get("limits") is not None:
        extra = {}
        if params.get("labels") is not None:
            extra["labels"] = tuple(params["labels"])
        plot = plot + scale_x_discrete(limits=tuple(params["limits"]), **extra)
    return build_plot(plot)


def _close(got, expected) -> bool:
    if got is None or expected is None:
        return got is None and expected is None
    if isinstance(expected, str) or isinstance(got, str):
        return str(got) == str(expected)
    return abs(float(got) - float(expected)) <= TOLERANCE


def _sequence_close(got, expected) -> bool:
    return len(got) == len(expected) and all(
        _close(left, right) for left, right in zip(got, expected, strict=True)
    )


def test_fixture_comes_from_pinned_ggplot2(reference: dict) -> None:
    assert reference["generated_by"] == "tools/refs/discrete_levels_ref.R"
    assert reference["ggplot2_version"] == "4.0.3"
    assert reference["locale"] == "C.UTF-8"
    assert {case["id"] for case in reference["cases"]} == EXPECTED_CASES


@pytest.mark.parametrize("case_id", sorted(EXPECTED_CASES))
def test_limits_and_breaks_match_r(reference: dict, case_id: str) -> None:
    case = next(item for item in reference["cases"] if item["id"] == case_id)
    scale = _trained_scale(case)

    assert _sequence_close(scale.limits(), case["limits"]), (
        f"{case_id}: limits {scale.limits()!r} != {case['limits']!r}"
    )
    assert _sequence_close(scale.breaks(), case["breaks"]), (
        f"{case_id}: breaks {scale.breaks()!r} != {case['breaks']!r}"
    )
    assert _sequence_close(scale.labels(), case["labels"]), (
        f"{case_id}: labels {scale.labels()!r} != {case['labels']!r}"
    )
    assert _sequence_close(scale.expanded_limits(), case["expanded_limits"]), (
        f"{case_id}: expanded {scale.expanded_limits()!r} != {case['expanded_limits']!r}"
    )
    # `levels` 是去重、不含 NA 的视图（轴刻度 / 图例顺序仍以它为准）。
    assert all(level is not None for level in scale.levels)
    assert tuple(dict.fromkeys(level for level in case["breaks"] if level is not None)) == (
        scale.levels
    )


@pytest.mark.parametrize("case_id", sorted(EXPECTED_CASES))
def test_codes_match_r(reference: dict, case_id: str) -> None:
    case = next(item for item in reference["cases"] if item["id"] == case_id)
    scale = _trained_scale(case)

    mapped = scale.map(scale.transform(_column(case["map"])))
    values = mapped.values.tolist()
    missing = mapped.na_mask.tolist()
    for index, (value, is_missing, expected) in enumerate(
        zip(values, missing, case["mapped"], strict=True)
    ):
        if expected is None:
            assert is_missing, f"{case_id}: mapped[{index}]={value!r}，R 是 NA"
        elif isinstance(expected, str):
            assert not is_missing and str(value) == expected
        else:
            assert not is_missing and float(value) == pytest.approx(float(expected)), (
                f"{case_id}: mapped[{index}]={value!r} != {expected!r}"
            )


@pytest.mark.parametrize("case_id", sorted(EXPECTED_CASES))
def test_bars_and_ticks_share_the_same_codes(reference: dict, case_id: str) -> None:
    """整图对拍：bar 的 x 与轴刻度位置都必须等于 R 的 `ggplot_build()` 值。"""
    case = next(item for item in reference["cases"] if item["id"] == case_id)
    build = _build(case)
    panel = build.panels[0]
    scale = panel.scales.scale("x")

    # 几何：与 R 的 layer data `x` 逐行对齐（NA → 我们的 na_mask）。
    bars = build.layers[0].data.column("x")
    assert _sequence_close(
        [
            None if missing else float(value)
            for value, missing in zip(bars.values.tolist(), bars.na_mask.tolist(), strict=True)
        ],
        case["bars"],
    ), f"{case_id}: bars {bars.values.tolist()!r} != {case['bars']!r}"

    # 面板断点：与 R 的 `panel_params$x$get_breaks()` 一致。
    assert _sequence_close(scale.breaks(), case["panel_breaks"])

    # 轴刻度：NA 槽在轴上是 "NA" 文本，位置 = 号表 → position_of。
    ticks = axis_ticks(scale, panel.panel_params, "bottom")
    expected_labels = tuple("NA" if item is None else str(item) for item in case["labels"])
    assert ticks.labels == expected_labels

    numbers = scale.level_positions()
    screen_axis = panel.panel_params.screen_axis("bottom")
    for value, position in zip(case["breaks"], ticks.positions, strict=True):
        key = None if value is None else value
        assert numbers[key] is not None, f"{case_id}: {key!r} 不在号表里"
        assert position == pytest.approx(
            panel.panel_params.position_of(screen_axis, float(numbers[key]))
        )

    # 轴刻度与几何同源：每个非 NA 的柱子 x 必须等于它那一格的号。
    for value, missing in zip(bars.values.tolist(), bars.na_mask.tolist(), strict=True):
        if missing:
            continue
        assert float(value) in {float(number) for number in numbers.values()}


def test_duplicate_levels_keep_the_first_slot_number(reference: dict) -> None:
    """R 的 `match()`：重复水平保留首次出现的号，后面的槽位不压缩。"""
    case = next(item for item in reference["cases"] if item["id"] == "duplicate_levels")
    scale = _trained_scale(case)

    assert scale.levels == ("a", "b", "c")
    assert scale.breaks() == ("a", "b", "c")
    assert scale.level_positions() == {"a": 1, "b": 2, "c": 4}
    assert discrete_position_of(scale, "c") == 4.0
    # 面板范围仍是 1..length(limits)（4 个槽，不因去重变成 3）。
    assert scale.expanded_limits() == (0.4, 4.6)


def test_na_slot_is_a_real_position() -> None:
    scale = scale_from_component(Scale("x_discrete", "x", {"limits": ("b", None, "a")}))
    scale.train(_column(["a", "b", "c"]))

    assert scale.level_slots == ("b", None, "a")
    assert scale.level_positions() == {"b": 1, None: 2, "a": 3}
    assert discrete_position_of(scale, None) == 2.0
    assert scale.expanded_limits() == (0.4, 3.6)

    codes = scale.codes(_column(["a", "b", "c", None])).tolist()
    assert codes[0] == 3.0 and codes[1] == 1.0
    assert math.isnan(codes[2])  # c 不在 limits 里 → NA
    assert codes[3] == 2.0  # 数据里的 NA 落在 limits 的 NA 槽


def test_scene_grid_and_value_code_use_the_same_table() -> None:
    """极坐标网格 / 几何编号（`geom.scene`）与轴刻度同一份号表。"""
    build = _build(
        {
            "id": "na_middle",
            "scale": "x_discrete",
            "aesthetic": "x",
            "params": {"limits": ["b", None, "a"]},
            "train": ["a", "b", "c"],
        }
    )
    panel = build.panels[0]
    scale = panel.scales.scale("x")

    positions = _grid_positions(scale, panel.panel_params, "x", minor=False)
    expected = tuple(
        panel.panel_params.position_of("x", float(number))
        for number in scale.level_positions().values()
    )
    assert positions == pytest.approx(expected)
    assert _value_code(scale, "a") == 3.0
    assert _value_code(scale, None) == 2.0
    assert _value_code(scale, "z") is None


def test_colour_palette_skips_na_slots() -> None:
    """colour / shape 的 NA 不是水平：palette 按非 NA 水平的顺次号取色。"""
    from ggcore.plot import scale_colour_hue

    build = build_plot(
        ggplot(_table(["a", "b", "c"]), aes(x="g", y="y", colour="g"))
        + geom_col()
        + scale_colour_hue(limits=("b", None, "a"))
    )
    scale = build.panels[0].scales.scale("colour")

    assert scale.level_positions(na_as_level=False) == {"b": 1, "a": 2}
    assert build.layers[0].data.column("colour").values.tolist() == [
        "#00BFC4",
        "#F8766D",
        "grey50",
    ]


def test_level_slots_are_derived_from_one_table() -> None:
    """`levels` / `breaks()` / `codes()` / 轴刻度 / 几何号都来自 `level_slots`。"""
    scale = scale_from_component(Scale("x_discrete", "x", {"limits": (None, "a", None, "b", "a")}))
    scale.train(_column(["a", "b"]))
    slots = scale.level_slots

    assert slots == (None, "a", "b")
    assert scale.levels == tuple(item for item in slots if item is not None)
    assert scale.breaks() == slots
    assert scale.level_positions() == {None: 1, "a": 2, "b": 4}

    assert scale.codes(_column(["a", "b"])).tolist() == [2.0, 4.0]
