"""环状 / 弦图布局（``ggcore.layout.chord``）的契约：分弧、流量宽度、ribbon 偏差、确定性。

口径（``docs/notes/layout.md`` §15）：

- 扇区弧长 ∝ 行和 + 列和；``n`` 条 ``gap_degree`` 的缝之后总弧长
  ``360 - n·gap``；起止角逐位等于公式（验收门槛 0.05°）；
- 每个扇区的 ``x`` 轴是 ``[0, 行和 + 列和]``：入向占 ``[0, 列和]``、出向占
  ``[列和, 列和 + 行和]``，与 circlize ``chordDiagram()`` 同口径；
- ribbon 边界是三次 Bézier + :func:`ggcore.layout.tessellate`，与理想曲线的
  最大偏差 ≤ 0.15 pt；
- 标签锚点在最外圈外 ``label_pad``，沿切线旋转、左右半圆翻转；
- 同一输入跨进程 ``sha256`` 相同（无随机数、无哈希序）。

T2（``r-circlize`` 扇区起止角 / 流量宽度）已由 SIL-1240 的
``refs-ext-geom-circlize`` 接上（实测 0.000°，门槛 0.05°）；ribbon 形状按计划
§2.1 的兜底条款走 T3——几何夹具 + 双渲染器 + 人工签收，口径写在
``docs/notes/layout.md`` §15。
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from ggcore.layout import (
    ARC_STEP_DEGREES,
    CircularError,
    chord_layout,
    circular_axis,
    circular_layout,
    circular_points,
    circular_rect,
    link_ribbons,
    ribbon_deviation,
)

PT = 1.0 / 144.0  # 1 pt 对应的 npc 单位（288 pt ↔ 2 个单位）

#: 3×3 方阵：行列和都不相等，便于检查分弧与出/入向偏移。
SQUARE = np.array(
    [
        [10.0, 5.0, 3.0],
        [2.0, 8.0, 4.0],
        [1.0, 2.0, 12.0],
    ]
)

#: 8×3 非方阵：3 个纯起点扇区、5 个纯终点扇区。
RECT = np.arange(1.0, 25.0).reshape(8, 3)


def _span_expected(values: np.ndarray, gap: float) -> np.ndarray:
    totals = values.sum(axis=1) + values.sum(axis=0)
    return (360.0 - gap * values.shape[0]) * totals / totals.sum()


def _register(layout):
    """``regions`` 的逐列 numpy 视图，测试里按名字取值。"""
    regions = layout.regions
    assert regions is not None
    return {name: np.asarray(regions.column(name).values) for name in regions.names}


def _angle(record, x, sign: float = -1.0):
    fraction = (np.asarray(x, dtype=np.float64) - record["xmin"]) / (
        record["xmax"] - record["xmin"]
    )
    return float(record["start"]) + sign * float(record["span"]) * fraction


def _sector_lookup(layout) -> dict[str, dict[str, float]]:
    columns = _register(layout)
    lookup = {}
    for index, name in enumerate(columns["name"]):
        lookup[str(name)] = {
            key: float(columns[key][index])
            for key in ("start", "end", "span", "xmin", "xmax", "value", "mid")
        }
    return lookup


# ---------------------------------------------------------------------------
# 分弧与方向
# ---------------------------------------------------------------------------


def test_sector_spans_follow_row_and_column_sums() -> None:
    layout = chord_layout(SQUARE, names=("A", "B", "C"), gap_degree=2.0, start_degree=90.0)
    columns = _register(layout)
    expected = _span_expected(SQUARE, 2.0)
    assert np.allclose(columns["span"], expected, rtol=0.0, atol=1e-12)
    assert abs(float(columns["span"].sum()) - (360.0 - 3 * 2.0)) < 1e-9
    # 版式：sector 0 从 90° 起，顺时针（角度递减），每条缝正好 2°。
    assert abs(float(columns["start"][0]) - 90.0) < 1e-12
    for index in range(1, 3):
        # 顺时针：下一个扇区的起点 = 上一个扇区的终点 − gap。
        gap_start = float(columns["end"][index - 1]) - 2.0
        assert abs(gap_start - float(columns["start"][index])) < 1e-12
    assert layout.meta["direction"] == "clockwise"
    # 最后一条缝（末扇区 → 首扇区）也在 end[-1] 之外。
    assert abs(float(columns["end"][2]) - 2.0 - (90.0 - 360.0)) < 1e-9


def test_counterclockwise_layout_starts_at_start_degree() -> None:
    layout = chord_layout(
        SQUARE,
        names=("A", "B", "C"),
        gap_degree=0.0,
        direction="counterclockwise",
        start_degree=0.0,
    )
    columns = _register(layout)
    assert abs(float(columns["start"][0]) - 0.0) < 1e-12
    assert np.all(np.diff(columns["start"]) > 0)
    assert np.allclose(columns["end"], columns["start"] + columns["span"], atol=1e-12)
    assert abs(float(columns["end"][-1]) - 360.0) < 1e-9


def test_gap_changes_only_total_arc() -> None:
    dense = np.arange(1.0, 26.0).reshape(5, 5)
    no_gap = chord_layout(dense, gap_degree=0.0)
    gaps = chord_layout(dense, gap_degree=3.0)
    assert abs(float(_register(no_gap)["span"].sum()) - 360.0) < 1e-9
    assert abs(float(_register(gaps)["span"].sum()) - (360.0 - 5 * 3.0)) < 1e-9
    ratio_no_gap = _register(no_gap)["span"] / _register(no_gap)["span"].sum()
    ratio_gaps = _register(gaps)["span"] / _register(gaps)["span"].sum()
    assert np.allclose(ratio_no_gap, ratio_gaps, atol=1e-12)


# ---------------------------------------------------------------------------
# 流量宽度与出/入向偏移
# ---------------------------------------------------------------------------


def test_flow_widths_and_offsets_match_circlize_contract() -> None:
    layout = chord_layout(SQUARE, names=("A", "B", "C"), gap_degree=1.0)
    sectors = _sector_lookup(layout)
    flows = layout.layer("flows")
    row_sums = SQUARE.sum(axis=1)
    col_sums = SQUARE.sum(axis=0)
    names = ("A", "B", "C")
    outgoing = {name: 0.0 for name in names}
    incoming = {name: 0.0 for name in names}
    for index in range(flows.nrows):
        source = str(flows.column("source").values[index])
        target = str(flows.column("target").values[index])
        value = float(flows.column("value").values[index])
        si, ti = names.index(source), names.index(target)
        total_s = row_sums[si] + col_sums[si]
        total_t = row_sums[ti] + col_sums[ti]
        expected_source = _angle(sectors[source], col_sums[si] + outgoing[source])
        expected_target = _angle(sectors[target], incoming[target])
        assert abs(float(flows.column("source_start").values[index]) - expected_source) < 1e-12
        assert abs(float(flows.column("target_start").values[index]) - expected_target) < 1e-12
        # 源侧 / 目标侧的角宽 = 值 / 扇区总量 × 扇区弧长
        source_width = abs(
            float(flows.column("source_end").values[index])
            - float(flows.column("source_start").values[index])
        )
        target_width = abs(
            float(flows.column("target_end").values[index])
            - float(flows.column("target_start").values[index])
        )
        assert abs(source_width - value / total_s * sectors[source]["span"]) < 1e-12
        assert abs(target_width - value / total_t * sectors[target]["span"]) < 1e-12
        outgoing[source] += value
        incoming[target] += value


def test_reduce_keeps_sector_sizes_and_leaves_gaps() -> None:
    layout = chord_layout(SQUARE, names=("A", "B", "C"), reduce=4.0)
    full = chord_layout(SQUARE, names=("A", "B", "C"))
    assert np.allclose(_register(layout)["span"], _register(full)["span"], atol=1e-12)
    assert layout.layer("flows").nrows < full.layer("flows").nrows
    assert set(layout.layer("flows").column("value").values) == {4.0, 5.0, 8.0, 10.0, 12.0}
    # 第一条出向流量的起点仍等于 colSum（被丢掉的流量不占用弧位）。
    sectors = _sector_lookup(layout)
    flows = layout.layer("flows")
    source = str(flows.column("source").values[0])
    assert source == "A"
    col_sum_a = float(SQUARE[:, 0].sum())
    expected = _angle(sectors["A"], col_sum_a)
    assert abs(float(flows.column("source_start").values[0]) - expected) < 1e-9
    assert layout.meta["sectors"] == full.meta["sectors"]


def test_self_links_can_be_dropped() -> None:
    with_self = chord_layout(SQUARE, names=("A", "B", "C"))
    without = chord_layout(SQUARE, names=("A", "B", "C"), self_links=False)
    self_values = [
        float(without.layer("flows").column("value").values[index])
        for index in range(without.layer("flows").nrows)
        if without.layer("flows").column("source").values[index]
        == without.layer("flows").column("target").values[index]
    ]
    assert self_values == []
    assert without.layer("flows").nrows == 6
    assert with_self.layer("flows").nrows == 9
    # 扇区大小不因丢自环而变（circlize 的扇区总量仍含自环）。
    assert np.allclose(_register(with_self)["span"], _register(without)["span"], atol=1e-12)


def test_link_order_value_sort_is_stable_descending() -> None:
    layout = chord_layout(SQUARE, names=("A", "B", "C"), link_order="value")
    values = np.asarray(layout.layer("flows").column("value").values, dtype=np.float64)
    assert np.all(np.diff(values) <= 0)
    assert list(values) == sorted(values.tolist(), reverse=True)


# ---------------------------------------------------------------------------
# ribbon 几何与标签
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "matrix,kwargs",
    [
        (SQUARE, {"names": ("A", "B", "C")}),
        (RECT, {"names": ([f"o{i}" for i in range(8)], [f"d{i}" for i in range(3)])}),
        (np.arange(1.0, 145.0).reshape(12, 12), {"gap_degree": 0.5}),
    ],
)
def test_ribbon_boundary_matches_ideal_bezier(matrix, kwargs) -> None:
    layout = chord_layout(matrix, **kwargs)
    deviation = ribbon_deviation(layout)
    assert deviation <= 0.15, f"ribbon 边界偏差 {deviation:.4f} pt > 0.15 pt"
    assert deviation > 0.0


def test_ribbon_polygon_vertices_stay_inside_unit_circle() -> None:
    layout = chord_layout(SQUARE, names=("A", "B", "C"))
    x = np.asarray(layout.table.column("x").values)
    y = np.asarray(layout.table.column("y").values)
    radii = np.hypot(x, y)
    assert float(radii.max()) <= float(layout.meta["inner_radius"]) + 1e-12
    assert float(radii.min()) >= 0.0
    # 每条 flow 一个闭合 polygon（首尾点相同）。
    groups = np.asarray(layout.table.column("group").values)
    for group in np.unique(groups):
        mask = groups == group
        assert abs(x[mask][0] - x[mask][-1]) < 1e-12
        assert abs(y[mask][0] - y[mask][-1]) < 1e-12


def test_ring_sampling_step_and_radius_band() -> None:
    layout = chord_layout(SQUARE, names=("A", "B", "C"), track_height=0.12)
    sectors = layout.layer("sectors")
    x = np.asarray(sectors.column("x").values)
    y = np.asarray(sectors.column("y").values)
    radii = np.hypot(x, y)
    outer = float(layout.meta["radius"])
    inner = float(layout.meta["inner_radius"])
    assert np.all(radii <= outer + 1e-12)
    assert np.all(radii >= inner - 1e-12)
    # 相邻顶点（同一个 group 内）的角步长不超过 ARC_STEP_DEGREES。
    angles = np.degrees(np.arctan2(y, x))
    groups = np.asarray(sectors.column("group").values)
    for group in np.unique(groups):
        mask = groups == group
        unwrapped = np.unwrap(np.radians(angles[mask]))
        steps = np.abs(np.degrees(np.diff(unwrapped)))
        assert float(steps.max()) <= ARC_STEP_DEGREES + 1e-9


def test_labels_sit_outside_the_ring() -> None:
    layout = chord_layout(SQUARE, names=("A", "B", "C"), label_pad=0.05)
    labels = layout.layer("labels")
    x = np.asarray(labels.column("x").values)
    y = np.asarray(labels.column("y").values)
    radii = np.hypot(x, y)
    assert np.allclose(radii, float(layout.meta["radius"]) + 0.05, atol=1e-12)
    assert np.all(radii > float(layout.meta["radius"]))
    # 标签角度是切向角；左半圆翻转 180°，保证文字不倒置。
    for index in range(labels.nrows):
        angle = float(labels.column("angle").values[index])
        assert -90.0 <= angle <= 90.0
        assert float(labels.column("hjust").values[index]) in (0.0, 1.0)


# ---------------------------------------------------------------------------
# 输入形态
# ---------------------------------------------------------------------------


def test_rectangular_matrix_creates_origin_and_destination_sectors() -> None:
    layout = chord_layout(
        RECT, names=([f"o{index}" for index in range(8)], [f"d{index}" for index in range(3)])
    )
    columns = _register(layout)
    assert layout.meta["sectors"] == 11
    assert layout.meta["square"] is False
    assert np.allclose(columns["value"][:8], RECT.sum(axis=1), atol=1e-12)
    assert np.allclose(columns["value"][8:], RECT.sum(axis=0), atol=1e-12)
    assert abs(float(columns["value"].sum()) - 2.0 * RECT.sum()) < 1e-9


def test_edge_list_matches_equivalent_matrix() -> None:
    names = ("A", "B", "C")
    edges = [(names[i], names[j], float(SQUARE[i, j])) for i in range(3) for j in range(3)]
    from_edges = chord_layout(edges=edges, names=names)
    from_matrix = chord_layout(SQUARE, names=names)
    assert np.allclose(
        np.asarray(from_edges.table.column("x").values),
        np.asarray(from_matrix.table.column("x").values),
        atol=1e-12,
    )
    assert from_edges.layer("flows").nrows == from_matrix.layer("flows").nrows


def test_mapping_matrix_input() -> None:
    data = {
        "A": {"A": 10.0, "B": 5.0, "C": 3.0},
        "B": {"A": 2.0, "B": 8.0, "C": 4.0},
        "C": {"A": 1.0, "B": 2.0, "C": 12.0},
    }
    layout = chord_layout(data, names=("A", "B", "C"))
    totals = SQUARE.sum(axis=1) + SQUARE.sum(axis=0)
    assert np.allclose(_register(layout)["value"], totals, atol=1e-12)


def test_edge_list_sums_duplicate_edges_like_table() -> None:
    layout = chord_layout(
        edges=[("A", "B", 2.0), ("A", "B", 3.0), ("B", "A", 4.0)], names=("A", "B")
    )
    flows = layout.layer("flows")
    values = {
        (
            str(flows.column("source").values[index]),
            str(flows.column("target").values[index]),
        ): float(flows.column("value").values[index])
        for index in range(flows.nrows)
    }
    assert values == {("A", "B"): 5.0, ("B", "A"): 4.0}


# ---------------------------------------------------------------------------
# 通用环状布局
# ---------------------------------------------------------------------------


def test_circular_points_map_x_and_y_to_theta_and_radius() -> None:
    rng = np.random.default_rng(7)
    sectors = {name: rng.normal(size=40) for name in "abcd"}
    layout = circular_layout(sectors, tracks=(0.2,), gap_degree=0.0, direction="counterclockwise")
    columns = _register(layout)
    row = {
        str(columns["name"][index]): {
            key: float(columns[key][index]) for key in ("start", "end", "span", "xmin", "xmax")
        }
        for index in range(4)
    }
    for name, values in sectors.items():
        points = circular_points(layout, name, values, y=np.full(values.size, 0.0))
        theta = np.asarray(points.column("theta").values)
        assert np.allclose(theta, _angle(row[name], values, sign=1.0), atol=1e-12)
        radii = np.asarray(points.column("r").values)
        assert np.allclose(radii, layout.meta["tracks"][0][1], atol=1e-12)
        # x 端点正好落在扇区起止角上
        ends = circular_points(layout, name, np.array([row[name]["xmin"], row[name]["xmax"]]))
        assert abs(float(ends.column("theta").values[0]) - row[name]["start"]) < 1e-12
        assert abs(float(ends.column("theta").values[1]) - row[name]["end"]) < 1e-12
        # y=1 → 外半径
        top = circular_points(layout, name, np.array([row[name]["xmin"]]), y=np.array([1.0]))
        assert abs(float(top.column("r").values[0]) - layout.meta["tracks"][0][0]) < 1e-12


def test_circular_tracks_are_nested_and_rect_stays_in_band() -> None:
    rng = np.random.default_rng(11)
    layout = circular_layout(
        {"a": rng.normal(size=10), "b": rng.normal(size=10)},
        tracks=(0.15, 0.25),
        track_gap=0.02,
    )
    radii = layout.meta["tracks"]
    assert radii[0][0] - radii[0][1] > 0
    assert radii[0][1] - radii[1][0] >= 0.02 - 1e-12
    rect = circular_rect(layout, "a", 0.0, 1.0, 0.0, 1.0, track=1)
    x = np.asarray(rect.column("x").values)
    y = np.asarray(rect.column("y").values)
    distances = np.hypot(x, y)
    outer, inner = radii[1]
    assert float(distances.max()) <= outer + 1e-12
    assert float(distances.min()) >= inner - 1e-12


def test_circular_axis_ticks_point_outside_and_labels_clear_the_ring() -> None:
    rng = np.random.default_rng(13)
    layout = circular_layout({name: rng.normal(size=20) for name in "ab"}, tracks=(0.2,))
    axis = circular_axis(layout, major=3, minor=1)
    ticks = axis["ticks"]
    radii = np.hypot(np.asarray(ticks.column("x").values), np.asarray(ticks.column("y").values))
    end_radii = np.hypot(
        np.asarray(ticks.column("xend").values), np.asarray(ticks.column("yend").values)
    )
    outer = layout.meta["tracks"][0][0]
    assert np.all(radii >= outer - 1e-12)
    assert np.all(end_radii > radii)
    assert axis["ticks"].nrows == 2 * 4 + 2 * 3 * 1  # 每扇区 4 个 major + 3 段 × 1 个 minor
    label_radii = np.hypot(
        np.asarray(axis["labels"].column("x").values),
        np.asarray(axis["labels"].column("y").values),
    )
    assert np.all(label_radii > outer)
    for angle in np.asarray(axis["labels"].column("angle").values):
        assert -90.0 <= float(angle) <= 90.0


def test_axis_top_tick_reaches_floor_xmax_on_step_grid() -> None:
    """每扇区最大 major 刻度 = step × floor(xmax / step)（R `seq(0, floor(xmax), 5)` 末项）。"""
    layout = chord_layout(SQUARE, names=("A", "B", "C"))
    axis = circular_axis(layout, major=np.arange(0.0, 75.0, 5.0))
    ticks = axis["ticks"]
    assert "sector" in ticks.names and "value" in ticks.names
    major = np.asarray(ticks.column("major").values, dtype=np.float64) == 1.0
    sectors = np.asarray(ticks.column("sector").values)
    values = np.asarray(ticks.column("value").values, dtype=np.float64)
    regions = layout.regions
    for index in range(regions.nrows):
        name = str(regions.column("name").values[index])
        xmax = float(regions.column("xmax").values[index])
        chosen = np.sort(np.unique(values[(sectors == name) & major]))
        assert chosen.size >= 2, f"扇区 {name!r} 的 major 刻度不足以判断步长"
        step = float(np.min(np.diff(chosen)))
        expected = step * math.floor(xmax / step)
        assert float(chosen.max()) == expected
        # 刻度必须盖到 floor(xmax)：上界 ≤ floor(xmax)，再走一格就超出。
        assert expected <= math.floor(xmax) < expected + step


def test_link_ribbons_point_and_zone_links() -> None:
    rng = np.random.default_rng(17)
    layout = circular_layout({name: rng.normal(size=30) for name in "abcdefgh"}, tracks=(0.2,))
    ribbons = link_ribbons(
        layout,
        [
            ("a", 0.0, 0.0, "b", 0.0, 0.0),
            ("e", -1.0, 1.0, "g", -1.0, 1.0, "e-g"),
            {
                "source": "c",
                "source_x": (-0.5, 0.5),
                "target": "d",
                "target_x": (-0.5, 0.5),
                "label": "c-d",
            },
        ],
    )
    labels = list(dict.fromkeys(str(label) for label in ribbons.column("label").values))
    assert labels == ["a->b", "e-g", "c-d"]
    groups = np.asarray(ribbons.column("group").values)
    assert len(np.unique(groups)) == 3
    # 点连接被扩成细带：必须有正宽度（首尾点不重合）。
    assert ribbons.nrows > 3 * 2


# ---------------------------------------------------------------------------
# 确定性
# ---------------------------------------------------------------------------


def _digest(layout) -> str:
    hasher = hashlib.sha256()
    for table in (layout.table, layout.regions, *layout.layers.values()):
        assert table is not None
        hasher.update(repr(table.names).encode())
        for column in table.columns():
            hasher.update(np.ascontiguousarray(column.values).tobytes())
            hasher.update(repr(column.levels).encode())
    scalars = {
        key: value
        for key, value in layout.meta.items()
        if isinstance(value, (int, float, str, bool))
    }
    hasher.update(json.dumps(scalars, sort_keys=True).encode())
    return hasher.hexdigest()


def test_layout_is_deterministic_in_process() -> None:
    first = chord_layout(SQUARE, names=("A", "B", "C"))
    second = chord_layout(SQUARE, names=("A", "B", "C"))
    assert _digest(first) == _digest(second)


def test_layout_is_deterministic_across_processes() -> None:
    helper = "\n".join(
        [
            "import hashlib, json, sys, numpy as np",
            "from ggcore.layout import chord_layout",
            "matrix = np.array(json.loads(sys.argv[1]), dtype=np.float64)",
            "result = chord_layout(matrix, names=('A','B','C'), start_degree=90.0)",
            "hasher = hashlib.sha256()",
            "for table in (result.table, result.regions, *result.layers.values()):",
            "    hasher.update(repr(table.names).encode())",
            "    for column in table.columns():",
            "        hasher.update(np.ascontiguousarray(column.values).tobytes())",
            "        hasher.update(repr(column.levels).encode())",
            "scalars = {k: v for k, v in result.meta.items() "
            "if isinstance(v, (int, float, str, bool))}",
            "hasher.update(json.dumps(scalars, sort_keys=True).encode())",
            "print(hasher.hexdigest())",
        ]
    )
    payload = json.dumps(SQUARE.tolist())
    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
    digests = []
    for _ in range(2):
        completed = subprocess.run(
            [sys.executable, "-c", helper, payload],
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
            env=env,
        )
        assert completed.returncode == 0, completed.stderr
        digests.append(completed.stdout.strip())
    assert digests[0] == digests[1] == _digest(chord_layout(SQUARE, names=("A", "B", "C")))


# ---------------------------------------------------------------------------
# 入参校验
# ---------------------------------------------------------------------------


def test_invalid_matrices_are_rejected() -> None:
    with pytest.raises(CircularError, match="负流量"):
        chord_layout(np.array([[1.0, -1.0], [0.0, 2.0]]), names=("A", "B"))
    with pytest.raises(CircularError, match=r"NaN|Inf"):
        chord_layout(np.array([[1.0, np.nan], [0.0, 2.0]]), names=("A", "B"))
    with pytest.raises(CircularError, match="全为 0"):
        chord_layout(np.zeros((2, 2)), names=("A", "B"))
    with pytest.raises(CircularError, match="二维"):
        chord_layout(np.array([1.0, 2.0]), names=("A", "B"))
    with pytest.raises(CircularError, match="matrix 与 edges"):
        chord_layout()
    with pytest.raises(CircularError, match="matrix 与 edges"):
        chord_layout(SQUARE, names=("A", "B", "C"), edges=[("A", "B", 1.0)])


def test_invalid_names_and_sectors_are_rejected() -> None:
    with pytest.raises(CircularError, match="不能重复"):
        chord_layout(SQUARE, names=("A", "A", "C"))
    with pytest.raises(CircularError, match="重名"):
        chord_layout(np.ones((2, 2)), names=(["A", "B"], ["B", "C"]))
    with pytest.raises(CircularError, match="至少要有 1 个扇区"):
        circular_layout({})
    with pytest.raises(CircularError, match="占满圆周"):
        circular_layout({"a": [1.0], "b": [2.0]}, gap_degree=180.0)
    with pytest.raises(CircularError, match="不存在"):
        circular_points(circular_layout({"a": [0.0, 1.0]}), "missing", np.array([0.0]))
    with pytest.raises(CircularError, match="track=2"):
        circular_points(circular_layout({"a": [0.0, 1.0]}), "a", np.array([0.0]), track=2)
    with pytest.raises(CircularError, match="6 / 7 元组"):
        link_ribbons(circular_layout({"a": [0.0, 1.0]}), [("a", 0.0, 1.0)])


def test_track_heights_must_fit_radius() -> None:
    with pytest.raises(CircularError, match="轨道总高度"):
        circular_layout({"a": [0.0, 1.0]}, tracks=(0.5, 0.5), radius=0.8)
    with pytest.raises(CircularError, match="至少要有 1 条"):
        circular_layout({"a": [0.0, 1.0]}, tracks=0)


def test_start_degree_wraps_but_spans_stay_positive() -> None:
    layout = chord_layout(SQUARE, names=("A", "B", "C"), start_degree=450.0)
    columns = _register(layout)
    assert abs(float(columns["start"][0]) - 450.0) < 1e-12
    assert np.all(columns["span"] > 0)
    assert abs(float(columns["span"].sum()) - 357.0) < 1e-9
    assert math.isclose(float(columns["mid"][0]), 450.0 - float(columns["span"][0]) / 2.0)
