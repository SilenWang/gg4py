"""层次边捆绑布局（SIL-1223 · B3-EDGE）的契约测试。

计划 §6.2 的验收口径：

- 控制点 / 端点误差 ≤ **0.15 pt**（``meta`` 里三个 ``max_*_error_pt``，下面从
  折线表独立复算一遍）；
- 边不与节点圆相交（数值断言：折线到每个叶节点圆心的距离 ≥ 圆半径）；
- T3 视觉签收（``examples/sil1209/layout_edge.py`` 的 3 张图）。

默认捆绑强度 0.85 的选择依据写在 ``docs/notes/layout.md`` §13（D3 ``curveBundle``
的 beta 默认）；这里守的是「0 = 直弦、1 = 完全沿层级、中间单调」这条语义，
不是某个视觉阈值。
"""

from __future__ import annotations

import hashlib
import math
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from ggcore.layout.edge import (
    DEFAULT_NODE_RADIUS_PT,
    DEFAULT_RADIUS_PT,
    DEFAULT_STRENGTH,
    BundleEdge,
    EdgeBundleError,
    edge_bundle_layout,
    edge_label_anchors,
)

RADIUS = DEFAULT_RADIUS_PT
NODE_RADIUS = DEFAULT_NODE_RADIUS_PT

#: 8 个叶、两个 4 叶簇的平衡树（内部节点 8..14，根 14）。
LINKAGE = np.asarray(
    [
        [0.0, 1.0, 1.0],
        [2.0, 3.0, 1.0],
        [8.0, 9.0, 2.0],
        [4.0, 5.0, 1.0],
        [6.0, 7.0, 1.0],
        [11.0, 12.0, 2.0],
        [10.0, 13.0, 3.0],
    ],
    dtype=np.float64,
)
LABELS = ("A", "B", "C", "D", "E", "F", "G", "H")

EDGES = [
    BundleEdge(0, 7, 2.0, "A–H"),
    BundleEdge(1, 6, 1.0, "B–G"),
    BundleEdge(2, 5, 3.0, "C–F"),
    BundleEdge(0, 3, 1.0),
    BundleEdge(4, 7, 2.0),
    BundleEdge(0, 1, 1.0),
]


def _layout(**overrides):
    kwargs = {
        "strength": DEFAULT_STRENGTH,
        "radius_pt": RADIUS,
        "node_radius_pt": NODE_RADIUS,
    }
    kwargs.update(overrides)
    return edge_bundle_layout(LINKAGE, EDGES, **kwargs)


def _leaf_centres(result) -> np.ndarray:
    nodes = result.layer("nodes")
    leaf = np.asarray(nodes.column("leaf").values, dtype=np.int64) >= 0
    return np.stack(
        [
            np.asarray(nodes.column("x").values, dtype=np.float64)[leaf],
            np.asarray(nodes.column("y").values, dtype=np.float64)[leaf],
        ],
        axis=1,
    )


def _groups(result, edge_id: int) -> np.ndarray:
    group = np.asarray(result.table.column("group").values, dtype=np.int64)
    return np.flatnonzero(group == edge_id)


def _point_to_polyline(points: np.ndarray, line: np.ndarray) -> np.ndarray:
    """测试侧独立实现：点 → 折线最短距离。"""
    starts = line[:-1]
    ends = line[1:]
    spans = ends - starts
    length2 = np.sum(spans * spans, axis=1)
    offsets = points[:, None, :] - starts[None, :, :]
    fractions = np.sum(offsets * spans[None, :, :], axis=2) / np.where(length2 > 0, length2, 1.0)
    fractions = np.clip(fractions, 0.0, 1.0)
    projected = starts[None, :, :] + fractions[:, :, None] * spans[None, :, :]
    return np.min(np.linalg.norm(points[:, None, :] - projected, axis=2), axis=1)


def _segment_distance_to_points(line: np.ndarray, points: np.ndarray) -> np.ndarray:
    starts = line[:-1]
    ends = line[1:]
    spans = ends - starts
    length2 = np.sum(spans * spans, axis=1)
    offsets = points[:, None, :] - starts[None, :, :]
    fractions = np.sum(offsets * spans[None, :, :], axis=2) / np.where(length2 > 0, length2, 1.0)
    fractions = np.clip(fractions, 0.0, 1.0)
    projected = starts[None, :, :] + fractions[:, :, None] * spans[None, :, :]
    return np.min(np.linalg.norm(points[:, None, :] - projected, axis=2), axis=1)


def _beziers(route: np.ndarray, tension: float = 1.0) -> np.ndarray:
    """测试侧独立实现：均匀 Catmull-Rom → 三次 Bézier。"""
    controls = np.empty((route.shape[0] - 1, 4, 2), dtype=np.float64)
    for index in range(route.shape[0] - 1):
        previous = route[index - 1] if index > 0 else route[index]
        start = route[index]
        end = route[index + 1]
        following = route[index + 2] if index + 2 < route.shape[0] else route[index + 1]
        controls[index, 0] = start
        controls[index, 1] = start + tension * (end - previous) / 6.0
        controls[index, 2] = end - tension * (following - start) / 6.0
        controls[index, 3] = end
    return controls


def _cubic(control: np.ndarray, t: np.ndarray) -> np.ndarray:
    u = 1.0 - t
    return (
        (u**3)[:, None] * control[0]
        + (3.0 * u**2 * t)[:, None] * control[1]
        + (3.0 * u * t**2)[:, None] * control[2]
        + (t**3)[:, None] * control[3]
    )


def _controls_by_edge(result) -> dict[int, np.ndarray]:
    table = result.layer("controls")
    edge = np.asarray(table.column("edge").values, dtype=np.int64)
    x = np.asarray(table.column("x").values, dtype=np.float64)
    y = np.asarray(table.column("y").values, dtype=np.float64)
    index = np.asarray(table.column("index").values, dtype=np.int64)
    out = {}
    for edge_id in range(result.layer("edges").nrows):
        rows = np.flatnonzero(edge == edge_id)
        order = np.argsort(index[rows], kind="stable")
        out[edge_id] = np.stack([x[rows][order], y[rows][order]], axis=1)
    return out


def _digest(result) -> str:
    digest = hashlib.sha256()
    for name in result.table.names:
        column = result.table.column(name)
        digest.update(name.encode("utf-8"))
        digest.update(column.kind.encode("ascii"))
        digest.update(np.ascontiguousarray(column.values).tobytes())
        digest.update(np.ascontiguousarray(column.na_mask).tobytes())
    digest.update(repr(result.order).encode("ascii"))
    digest.update(repr(result.bounds).encode("ascii"))
    return digest.hexdigest()


# ---------------------------------------------------------------------------
# 输出契约
# ---------------------------------------------------------------------------


def test_result_contract() -> None:
    result = _layout()
    assert result.kind == "edge-bundle"
    assert result.order == tuple(range(len(EDGES)))
    assert result.bounds == (-RADIUS, -RADIUS, RADIUS, RADIUS)
    assert set(result.layers) == {"nodes", "edges", "controls"}
    table = result.table
    for name in ("x", "y", "group", "edge", "t", "source", "target", "weight"):
        assert name in table.names
    group = np.asarray(table.column("group").values, dtype=np.int64)
    edge = np.asarray(table.column("edge").values, dtype=np.int64)
    np.testing.assert_array_equal(group, edge)
    assert sorted(set(group.tolist())) == list(range(len(EDGES)))
    # 每个 group 的行序就是折线顺序，t 从 0 单调到 1。
    for edge_id in range(len(EDGES)):
        t = np.asarray(table.column("t").values, dtype=np.float64)[_groups(result, edge_id)]
        assert t[0] == 0.0 and t[-1] == 1.0
        assert np.all(np.diff(t) > 0)
    summary = result.layer("edges")
    assert summary.nrows == len(EDGES)
    np.testing.assert_array_equal(
        np.asarray(summary.column("source").values, dtype=np.int64),
        np.asarray([edge.source for edge in EDGES]),
    )
    np.testing.assert_array_equal(
        np.asarray(summary.column("target").values, dtype=np.int64),
        np.asarray([edge.target for edge in EDGES]),
    )
    np.testing.assert_allclose(
        np.asarray(summary.column("weight").values, dtype=np.float64),
        np.asarray([edge.weight for edge in EDGES]),
    )
    assert summary.column("label").values.tolist() == [edge.label for edge in EDGES]


def test_meta_records_defaults_and_measurements() -> None:
    result = _layout()
    meta = result.meta
    assert meta["strength"] == DEFAULT_STRENGTH == 0.85
    assert meta["projection"] == "circular"
    assert meta["leaves"] == 8
    assert meta["edges"] == len(EDGES)
    assert meta["points"] == result.table.nrows
    for key in (
        "max_endpoint_error_pt",
        "max_control_error_pt",
        "max_chord_error_measurement_pt",
        "min_node_clearance_pt",
        "max_path_radius_pt",
    ):
        assert key in meta
        assert math.isfinite(float(meta[key]))


# ---------------------------------------------------------------------------
# 端点 / 控制点 / 弦高：≤ 0.15 pt
# ---------------------------------------------------------------------------


def test_polyline_endpoints_sit_on_leaf_circles() -> None:
    result = _layout()
    centres = _leaf_centres(result)
    table = result.table
    x = np.asarray(table.column("x").values, dtype=np.float64)
    y = np.asarray(table.column("y").values, dtype=np.float64)
    source = np.asarray(table.column("source").values, dtype=np.int64)
    target = np.asarray(table.column("target").values, dtype=np.int64)
    worst = 0.0
    for edge_id in range(len(EDGES)):
        rows = _groups(result, edge_id)
        for point, leaf in (
            (np.array([x[rows[0]], y[rows[0]]]), int(source[rows[0]])),
            (np.array([x[rows[-1]], y[rows[-1]]]), int(target[rows[-1]])),
        ):
            distance = float(np.hypot(*(point - centres[leaf])))
            worst = max(worst, abs(distance - NODE_RADIUS))
    assert worst <= 0.15
    assert float(result.meta["max_endpoint_error_pt"]) <= 0.15


def test_control_points_are_reached_by_the_polyline() -> None:
    result = _layout()
    controls = _controls_by_edge(result)
    table = result.table
    x = np.asarray(table.column("x").values, dtype=np.float64)
    y = np.asarray(table.column("y").values, dtype=np.float64)
    worst = 0.0
    for edge_id, route in controls.items():
        rows = _groups(result, edge_id)
        line = np.stack([x[rows], y[rows]], axis=1)
        worst = max(worst, float(np.max(_point_to_polyline(route, line))))
    assert worst <= 0.15
    assert float(result.meta["max_control_error_pt"]) <= 0.15


def test_polyline_is_within_0_15_pt_of_the_exact_curve() -> None:
    result = _layout()
    controls = _controls_by_edge(result)
    table = result.table
    x = np.asarray(table.column("x").values, dtype=np.float64)
    y = np.asarray(table.column("y").values, dtype=np.float64)
    worst = 0.0
    for edge_id, route in controls.items():
        rows = _groups(result, edge_id)
        line = np.stack([x[rows], y[rows]], axis=1)
        for control in _beziers(route):
            curve = _cubic(control, np.linspace(0.0, 1.0, 65))
            worst = max(worst, float(np.max(_point_to_polyline(curve, line))))
    assert worst <= 0.15
    assert float(result.meta["max_chord_error_measurement_pt"]) <= 0.15


# ---------------------------------------------------------------------------
# 边不与节点圆相交
# ---------------------------------------------------------------------------


def test_edges_do_not_enter_leaf_node_circles() -> None:
    result = _layout()
    centres = _leaf_centres(result)
    table = result.table
    x = np.asarray(table.column("x").values, dtype=np.float64)
    y = np.asarray(table.column("y").values, dtype=np.float64)
    worst = math.inf
    for edge_id in range(len(EDGES)):
        rows = _groups(result, edge_id)
        line = np.stack([x[rows], y[rows]], axis=1)
        penetration = float(np.min(_segment_distance_to_points(line, centres)) - NODE_RADIUS)
        worst = min(worst, penetration)
    assert worst >= -1e-6
    assert float(result.meta["min_node_clearance_pt"]) >= -1e-6


def test_edges_stay_inside_the_leaf_ring() -> None:
    result = _layout()
    table = result.table
    x = np.asarray(table.column("x").values, dtype=np.float64)
    y = np.asarray(table.column("y").values, dtype=np.float64)
    radius = np.hypot(x, y)
    assert float(np.max(radius)) <= RADIUS - NODE_RADIUS + 1e-6
    assert float(result.meta["max_path_radius_pt"]) <= RADIUS - NODE_RADIUS + 1e-6


def test_control_points_stay_inside_the_leaf_ring() -> None:
    result = _layout()
    table = result.layer("controls")
    radius = np.hypot(
        np.asarray(table.column("x").values, dtype=np.float64),
        np.asarray(table.column("y").values, dtype=np.float64),
    )
    assert float(np.max(radius)) <= RADIUS - NODE_RADIUS + 1e-6
    roles = np.asarray(table.column("role").values, dtype=str)
    assert set(roles.tolist()) == {"leaf", "internal"}


# ---------------------------------------------------------------------------
# 捆绑强度 / 角度平滑的语义
# ---------------------------------------------------------------------------


def test_strength_zero_reduces_to_straight_chords() -> None:
    result = _layout(strength=0.0)
    table = result.table
    x = np.asarray(table.column("x").values, dtype=np.float64)
    y = np.asarray(table.column("y").values, dtype=np.float64)
    worst = 0.0
    for edge_id in range(len(EDGES)):
        rows = _groups(result, edge_id)
        start = np.array([x[rows[0]], y[rows[0]]])
        end = np.array([x[rows[-1]], y[rows[-1]]])
        span = end - start
        norm = float(np.hypot(*span))
        offsets = np.stack([x[rows], y[rows]], axis=1) - start
        cross = np.abs(offsets[:, 0] * span[1] - offsets[:, 1] * span[0]) / norm
        worst = max(worst, float(np.max(cross)))
    assert worst <= 1e-9
    summary = result.layer("edges")
    np.testing.assert_allclose(
        np.asarray(summary.column("bundling_ratio").values, dtype=np.float64),
        np.ones(len(EDGES)),
        atol=1e-12,
    )


def _chord_deviation(result, edge_id: int) -> float:
    table = result.table
    x = np.asarray(table.column("x").values, dtype=np.float64)
    y = np.asarray(table.column("y").values, dtype=np.float64)
    rows = _groups(result, edge_id)
    start = np.array([x[rows[0]], y[rows[0]]])
    end = np.array([x[rows[-1]], y[rows[-1]]])
    span = end - start
    norm = float(np.hypot(*span))
    offsets = np.stack([x[rows], y[rows]], axis=1) - start
    cross = np.abs(offsets[:, 0] * span[1] - offsets[:, 1] * span[0]) / norm
    return float(np.max(cross))


def test_bundling_strength_is_monotone() -> None:
    edge_id = 0  # 0 → 7，跨两簇，LCA 是根。
    deviations = [
        _chord_deviation(_layout(strength=strength), edge_id) for strength in (0.0, 0.5, 0.85, 1.0)
    ]
    assert deviations[0] <= 1e-9
    assert deviations[1] < deviations[2] < deviations[3]
    assert deviations[3] > 10.0  # 完全沿层级路径时明显离开直弦。


def test_angle_smoothing_changes_internal_angles_but_not_leaf_ends() -> None:
    raw = _layout(angle_smoothing=0)
    smoothed = _layout(angle_smoothing=3)
    table_raw = raw.layer("controls")
    table_smooth = smoothed.layer("controls")
    angle_raw = np.asarray(table_raw.column("angle").values, dtype=np.float64)
    angle_smooth = np.asarray(table_smooth.column("angle").values, dtype=np.float64)
    role = np.asarray(table_raw.column("role").values, dtype=str)
    internal = role == "internal"
    assert np.max(np.abs(angle_raw[internal] - angle_smooth[internal])) > 1e-6
    leaf = role == "leaf"
    np.testing.assert_allclose(angle_raw[leaf], angle_smooth[leaf], atol=1e-12)
    # 平滑结果仍在单位圆上、且是有限角。
    assert np.all(np.isfinite(angle_smooth))
    assert np.all(np.abs(angle_smooth) <= 180.0)


# ---------------------------------------------------------------------------
# 输入形态 / 顺序 / 错误
# ---------------------------------------------------------------------------


def test_adjacency_matrix_matches_edge_list() -> None:
    matrix = np.zeros((8, 8), dtype=np.float64)
    for edge in EDGES:
        matrix[edge.source, edge.target] = edge.weight
        matrix[edge.target, edge.source] = edge.weight
    from_matrix = edge_bundle_layout(LINKAGE, matrix)
    from_list = edge_bundle_layout(
        LINKAGE,
        [
            BundleEdge(i, j, float(matrix[i, j]))
            for i in range(8)
            for j in range(i + 1, 8)
            if matrix[i, j] > 0
        ],
    )
    np.testing.assert_array_equal(
        np.asarray(from_matrix.table.column("x").values),
        np.asarray(from_list.table.column("x").values),
    )
    np.testing.assert_array_equal(
        np.asarray(from_matrix.table.column("y").values),
        np.asarray(from_list.table.column("y").values),
    )


def test_matrix_ignores_lower_triangle_and_zero_weights() -> None:
    matrix = np.zeros((8, 8), dtype=np.float64)
    matrix[3, 0] = 5.0  # 下三角：忽略
    matrix[1, 2] = 2.0  # 上三角：保留
    result = edge_bundle_layout(LINKAGE, matrix)
    assert result.layer("edges").nrows == 1
    assert int(result.layer("edges").column("source").values[0]) == 1
    assert int(result.layer("edges").column("target").values[0]) == 2


def test_duplicate_edges_are_kept_in_input_order() -> None:
    result = edge_bundle_layout(
        LINKAGE, [BundleEdge(0, 1), BundleEdge(0, 1, 2.0), BundleEdge(2, 3)]
    )
    assert result.layer("edges").nrows == 3
    assert _digest(result) == _digest(
        edge_bundle_layout(LINKAGE, [BundleEdge(0, 1), BundleEdge(0, 1, 2.0), BundleEdge(2, 3)])
    )


@pytest.mark.parametrize(
    "edges, message",
    [
        (np.zeros((7, 7)), "邻接矩阵必须是"),
        ([(0, 8)], "叶号越界"),
        ([(1, 1)], "自环"),
        ([(0, 1, 0.0)], "权重"),
        ([(0, 1, -1.0)], "权重"),
        ([], "没有可捆绑的边"),
        ("nope", "edges 必须是"),
        ([(0, 1, 1.0, "x", "extra")], "2–4 个元素"),
    ],
)
def test_invalid_edges_raise(edges, message: str) -> None:
    with pytest.raises(EdgeBundleError, match=message):
        edge_bundle_layout(LINKAGE, edges)


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"strength": -0.1}, "strength"),
        ({"strength": 1.1}, "strength"),
        ({"strength": float("nan")}, "strength"),
        ({"angle_smoothing": -1}, "angle_smoothing"),
        ({"radius_pt": 0.0}, "radius_pt"),
        ({"node_radius_pt": 0.0}, "node_radius_pt"),
        ({"node_radius_pt": RADIUS}, "node_radius_pt"),
        ({"spline_tension": -1.0}, "spline_tension"),
        ({"max_chord_error_pt": 0.0}, "max_chord_error_pt"),
    ],
)
def test_invalid_parameters_raise(overrides, message: str) -> None:
    with pytest.raises(EdgeBundleError, match=message):
        _layout(**overrides)


def test_non_finite_and_negative_matrix_values_raise() -> None:
    matrix = np.zeros((8, 8), dtype=np.float64)
    matrix[0, 1] = float("nan")
    with pytest.raises(EdgeBundleError, match="非有限值"):
        edge_bundle_layout(LINKAGE, matrix)
    matrix[0, 1] = -1.0
    with pytest.raises(EdgeBundleError, match="不能为负"):
        edge_bundle_layout(LINKAGE, matrix)


# ---------------------------------------------------------------------------
# 标签锚点（行 39 的降级方案）
# ---------------------------------------------------------------------------


def test_label_anchors_midpoint_on_a_straight_chord() -> None:
    result = _layout(strength=0.0)
    anchors = edge_label_anchors(result, t=0.5)
    assert anchors.nrows == len(EDGES)
    table = result.table
    x = np.asarray(table.column("x").values, dtype=np.float64)
    y = np.asarray(table.column("y").values, dtype=np.float64)
    for edge_id in range(len(EDGES)):
        rows = _groups(result, edge_id)
        expected = np.array([(x[rows[0]] + x[rows[-1]]) / 2.0, (y[rows[0]] + y[rows[-1]]) / 2.0])
        actual = np.array(
            [
                float(anchors.column("x").values[edge_id]),
                float(anchors.column("y").values[edge_id]),
            ]
        )
        np.testing.assert_allclose(actual, expected, atol=1e-9)
        angle = float(anchors.column("angle").values[edge_id])
        assert -90.0 <= angle <= 90.0
    assert anchors.column("label").values.tolist() == [edge.label for edge in EDGES]


def test_label_anchors_at_endpoints_and_invalid_t() -> None:
    result = _layout()
    start = edge_label_anchors(result, t=0.0)
    end = edge_label_anchors(result, t=1.0)
    table = result.table
    x = np.asarray(table.column("x").values, dtype=np.float64)
    y = np.asarray(table.column("y").values, dtype=np.float64)
    for edge_id in range(len(EDGES)):
        rows = _groups(result, edge_id)
        np.testing.assert_allclose(
            [start.column("x").values[edge_id], start.column("y").values[edge_id]],
            [x[rows[0]], y[rows[0]]],
            atol=1e-9,
        )
        np.testing.assert_allclose(
            [end.column("x").values[edge_id], end.column("y").values[edge_id]],
            [x[rows[-1]], y[rows[-1]]],
            atol=1e-9,
        )
    with pytest.raises(EdgeBundleError, match="t 必须在"):
        edge_label_anchors(result, t=1.5)


def test_label_anchors_require_an_edge_bundle_result() -> None:
    with pytest.raises(EdgeBundleError, match="不是 edge-bundle"):
        from ggcore.layout.tree import tree_layout

        edge_label_anchors(tree_layout(LINKAGE))


# ---------------------------------------------------------------------------
# 确定性
# ---------------------------------------------------------------------------


def test_digest_is_stable_within_process() -> None:
    assert _digest(_layout()) == _digest(_layout())


def test_digest_is_stable_across_processes() -> None:
    first = _digest_in_subprocess("0")
    second = _digest_in_subprocess("12345")
    assert first == second
    assert len(first) == 64


def _digest_in_subprocess(seed: str) -> str:
    code = f"""
import hashlib
import numpy as np
from ggcore.layout.edge import BundleEdge, edge_bundle_layout

LINKAGE = np.asarray({LINKAGE.tolist()!r}, dtype=np.float64)
EDGES = [
    BundleEdge(0, 7, 2.0, "A–H"),
    BundleEdge(1, 6, 1.0, "B–G"),
    BundleEdge(2, 5, 3.0, "C–F"),
    BundleEdge(0, 3, 1.0),
    BundleEdge(4, 7, 2.0),
    BundleEdge(0, 1, 1.0),
]
result = edge_bundle_layout(LINKAGE, EDGES)
digest = hashlib.sha256()
for name in result.table.names:
    column = result.table.column(name)
    digest.update(name.encode("utf-8"))
    digest.update(column.kind.encode("ascii"))
    digest.update(np.ascontiguousarray(column.values).tobytes())
    digest.update(np.ascontiguousarray(column.na_mask).tobytes())
digest.update(repr(result.order).encode("ascii"))
digest.update(repr(result.bounds).encode("ascii"))
print(digest.hexdigest())
"""
    root = Path(__file__).resolve().parents[1]
    env = {
        **os.environ,
        "PYTHONHASHSEED": seed,
        "PYTHONPATH": str(root / "src"),
    }
    completed = subprocess.run(
        [sys.executable, "-c", code],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return completed.stdout.strip()
