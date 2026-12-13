"""网络布局（`ggcore.layout.network`）的契约：几何 / 确定性 / 退化输入。

口径见 `docs/notes/layout.md` 的 NETWORK 一节：

- 四种布局（FR / KK / circle / layered）都输出 `LayoutResult`：主表节点 +
  `edges` / `labels` / `self_loops` 三个图层；
- 节点圆不重叠：任意两点 ``中心距 ≥ radius_i + radius_j − 1e-6``（默认半径 0.5，
  归一化后位置与半径同除一个因子，比值不变）；
- 初值是网格 / 圆周 / 分层，无随机数；并列按输入下标 tie-break；
- 跨进程两次构建 sha256 逐字节相同（真起两个子进程）；
- 退化输入：孤立点、重边、自环、同层全连接、空图、单点都有确定行为。

性能门槛不在这里，在 `benchmarks/test_layout_network.py`（`pixi run bench:layout-network`）。
T2（r-igraph / r-ggraph）参考图不可得：`refs-ext-layout` 的 8 个 environment 里
没有 `r-igraph`，该组本轮也不取图，R 数值腿只作 T3 补证；本轮按计划 §6.4 走 T3
（数值断言 + 人工视觉签收），理由见 notes。
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from ggcore.layout import LayoutResult
from ggcore.layout.network import (
    DEFAULT_ITERATIONS,
    EXACT_PAIR_LIMIT,
    KK_MAX_NODES,
    LARGE_ITERATIONS,
    NETWORK_LAYOUTS,
    NetworkError,
    audit_network,
    circle_positions,
    edge_crossings,
    network_graph,
    network_layout,
)

ROOT = Path(__file__).resolve().parents[1]

NODES = tuple(f"n{index}" for index in range(16))
EDGES = (
    (0, 1),
    (1, 2),
    (2, 3),
    (3, 4),
    (4, 5),
    (5, 6),
    (6, 7),
    (7, 8),
    (8, 9),
    (9, 10),
    (10, 11),
    (11, 12),
    (12, 13),
    (13, 14),
    (14, 15),
    (15, 0),
    (0, 6),
    (2, 8),
    (4, 10),
)


def _positions(result: LayoutResult) -> np.ndarray:
    return np.column_stack([result.table.column("x").values, result.table.column("y").values])


def _radii(result: LayoutResult) -> np.ndarray:
    return result.table.column("radius").values


def min_separation_ratio(result: LayoutResult) -> float:
    """``min 中心距 / (r_i + r_j)``；≥ 1 表示不重叠。"""
    pos = _positions(result)
    radii = _radii(result)
    if pos.shape[0] < 2:
        return float("inf")
    delta = pos[:, None, :] - pos[None, :, :]
    distance = np.hypot(delta[:, :, 0], delta[:, :, 1])
    np.fill_diagonal(distance, np.inf)
    needed = radii[:, None] + radii[None, :]
    return float(np.min(distance / needed))


# ---------------------------------------------------------------------------
# 输入规范化
# ---------------------------------------------------------------------------


def test_string_edges_infer_sorted_labels() -> None:
    graph = network_graph(edges=[("b", "c"), ("a", "b")])
    assert graph.labels == ("a", "b", "c")
    assert graph.edges.tolist() == [[1, 2], [0, 1]]


def test_integer_edges_infer_zero_based_labels() -> None:
    graph = network_graph(edges=[(0, 2), (2, 1)])
    assert graph.labels == ("0", "1", "2")
    assert graph.degrees().tolist() == [1.0, 1.0, 2.0]


def test_declared_nodes_keep_order() -> None:
    graph = network_graph(["z", "a", "m"], [("a", "z"), ("m", "m")])
    assert graph.labels == ("z", "a", "m")
    assert graph.edges.tolist() == [[1, 0], [2, 2]]
    assert graph.degrees().tolist() == [1.0, 1.0, 2.0]


def test_duplicate_labels_rejected() -> None:
    with pytest.raises(NetworkError, match="重复"):
        network_graph(["a", "a"], [])


def test_single_string_nodes_rejected() -> None:
    with pytest.raises(NetworkError, match="序列"):
        network_graph("abc", [])


def test_mixed_edge_types_rejected() -> None:
    with pytest.raises(NetworkError, match="混用"):
        network_graph(["a", "b"], [(0, "b")])


def test_unknown_label_rejected() -> None:
    with pytest.raises(NetworkError, match="未声明"):
        network_graph(["a", "b"], [("a", "zzz")])


def test_out_of_range_index_rejected() -> None:
    with pytest.raises(NetworkError, match="越界"):
        network_graph(["a", "b"], [(0, 5)])
    with pytest.raises(NetworkError, match="负下标"):
        network_graph(["a", "b"], [(-1, 0)])


def test_weight_size_and_layer_validation() -> None:
    with pytest.raises(NetworkError, match="weights 长度"):
        network_graph(["a", "b"], [("a", "b")], weights=[1.0, 2.0])
    with pytest.raises(NetworkError, match="非负"):
        network_graph(["a", "b"], [("a", "b")], weights=[-1.0])
    with pytest.raises(NetworkError, match="sizes 长度"):
        network_graph(["a", "b"], [], sizes=[1.0])
    with pytest.raises(NetworkError, match="正的有限数"):
        network_graph(["a", "b"], [], sizes=[1.0, 0.0])
    with pytest.raises(NetworkError, match="layers 长度"):
        network_graph(["a", "b"], [], layers=[0])
    with pytest.raises(NetworkError, match="整数"):
        network_graph(["a", "b"], [], layers=[0.5, 1.0])
    with pytest.raises(NetworkError, match="负数"):
        network_graph(["a", "b"], [], layers=[0, -1])


# ---------------------------------------------------------------------------
# 圆周布局：单位弦长
# ---------------------------------------------------------------------------


def test_circle_has_unit_chords_and_starts_at_top() -> None:
    pos = circle_positions(6)
    distance = np.hypot(pos[:, 0] - np.roll(pos[:, 0], -1), pos[:, 1] - np.roll(pos[:, 1], -1))
    assert np.allclose(distance, 1.0, atol=1e-12)
    assert np.allclose(pos[0], [0.0, -1.0], atol=1e-12)  # 12 点方向（-y 是上）


def test_circle_single_and_empty() -> None:
    assert circle_positions(0).shape == (0, 2)
    assert circle_positions(1).tolist() == [[0.0, 0.0]]


# ---------------------------------------------------------------------------
# 不重叠契约 + 半径
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("layout", NETWORK_LAYOUTS)
def test_layouts_keep_node_circles_disjoint(layout: str) -> None:
    result = network_layout(NODES, EDGES, layout=layout)
    assert min_separation_ratio(result) >= 1.0 - 1e-6
    assert float(np.max(_radii(result))) <= 0.5 + 1e-12


@pytest.mark.parametrize("layout", NETWORK_LAYOUTS)
def test_node_radius_is_sqrt_of_size_before_normalisation(layout: str) -> None:
    sizes = [1.0, 4.0, 9.0, 16.0]
    result = network_layout(
        ["a", "b", "c", "d"],
        [("a", "b"), ("b", "c"), ("c", "d")],
        layout=layout,
        sizes=sizes,
        separate=False,
        normalize=False,
        node_radius=None,
    )
    radii = _radii(result)
    assert np.allclose(radii / radii[0], [1.0, 2.0, 3.0, 4.0], atol=1e-12)
    assert np.isclose(radii[-1], 0.5)  # max(size) 对应默认半径上限


def test_explicit_node_radius_is_used() -> None:
    result = network_layout(["a", "b"], [("a", "b")], layout="circle", node_radius=0.25)
    radii = _radii(result)
    assert radii[0] == radii[1]
    assert 0.0 < radii[0] < 0.5


# ---------------------------------------------------------------------------
# FR
# ---------------------------------------------------------------------------


def test_fr_is_deterministic_in_process() -> None:
    first = network_layout(NODES, EDGES, layout="fr")
    second = network_layout(NODES, EDGES, layout="fr")
    assert np.array_equal(_positions(first), _positions(second))
    assert np.array_equal(_radii(first), _radii(second))


def test_fr_uses_custom_initial_and_records_it() -> None:
    initial = np.zeros((len(NODES), 2), dtype=np.float64)
    result = network_layout(NODES, EDGES, layout="fr", initial=initial)
    assert result.meta["initial"] == "custom"
    assert np.all(np.isfinite(_positions(result)))
    assert min_separation_ratio(result) >= 1.0 - 1e-6


@pytest.mark.parametrize("iterations", [1, 7, 13])
def test_fr_honours_explicit_iterations(iterations: int) -> None:
    result = network_layout(NODES, EDGES, layout="fr", iterations=iterations, separate=False)
    assert result.meta["iterations"] <= iterations
    assert result.meta["iterations"] >= 1


def test_fr_two_nodes_converge() -> None:
    result = network_layout(["a", "b"], [("a", "b")], layout="fr", separate=False, normalize=False)
    assert result.meta["converged"] is True
    assert result.meta["iterations"] < DEFAULT_ITERATIONS
    pos = _positions(result)
    assert np.isclose(np.hypot(*(pos[0] - pos[1])), 1.0, atol=1e-9)


def test_fr_large_graph_uses_large_iteration_schedule() -> None:
    n = EXACT_PAIR_LIMIT + 1
    nodes = [str(index) for index in range(n)]
    edges = [(index, index + 1) for index in range(n - 1)]
    result = network_layout(nodes, edges, layout="fr")
    assert result.meta["iterations"] == LARGE_ITERATIONS
    assert min_separation_ratio(result) >= 1.0 - 1e-6


def test_fr_tolerates_self_loops_and_parallel_edges() -> None:
    edges = [("a", "a"), ("a", "b"), ("a", "b"), ("b", "c")]
    result = network_layout(["a", "b", "c"], edges, layout="fr")
    assert result.meta["self_loops"] == 1
    assert result.meta["duplicate_edges"] == 1
    assert result.layers["self_loops"].nrows == 1
    assert result.layers["edges"].nrows == 3
    assert result.table.column("degree").values.tolist() == [4.0, 3.0, 1.0]
    assert min_separation_ratio(result) >= 1.0 - 1e-6


# ---------------------------------------------------------------------------
# KK
# ---------------------------------------------------------------------------


def test_kk_path_distances_grow_with_hops() -> None:
    result = network_layout(["a", "b", "c", "d"], [("a", "b"), ("b", "c"), ("c", "d")], layout="kk")
    pos = _positions(result)
    one_hop = np.hypot(*(pos[0] - pos[1]))
    three_hops = np.hypot(*(pos[0] - pos[3]))
    assert three_hops > one_hop * 2.0


def test_kk_weights_stretch_the_expensive_edge() -> None:
    result = network_layout(
        ["a", "b", "c"],
        [("a", "b"), ("b", "c")],
        layout="kk",
        weights=[1.0, 10.0],
    )
    pos = _positions(result)
    assert np.hypot(*(pos[1] - pos[2])) > 5.0 * np.hypot(*(pos[0] - pos[1]))


def test_kk_isolated_nodes_are_placed_outside_the_main_graph() -> None:
    result = network_layout(
        ["a", "b", "c", "d", "e"], [("a", "b")], layout="kk", separate=False, normalize=False
    )
    pos = _positions(result)
    main = pos[:2]
    isolated = pos[2:]
    centre = main.mean(axis=0)
    main_radius = float(np.max(np.hypot(*(main - centre).T)))
    isolated_radius = np.hypot(*(isolated - centre).T)
    assert np.all(isolated_radius > main_radius)


def test_kk_without_edges_matches_circle() -> None:
    result = network_layout(["a", "b", "c", "d"], [], layout="kk", separate=False, normalize=False)
    assert np.array_equal(_positions(result), circle_positions(4))


def test_kk_node_cap_is_explicit() -> None:
    with pytest.raises(NetworkError, match="fr"):
        network_layout(
            [str(index) for index in range(KK_MAX_NODES + 1)],
            [],
            layout="kk",
        )


# ---------------------------------------------------------------------------
# layered
# ---------------------------------------------------------------------------


def test_layered_longest_path_levels() -> None:
    result = network_layout(
        ["a", "b", "c", "d"],
        [("a", "b"), ("b", "c"), ("c", "d")],
        layout="layered",
        separate=False,
        normalize=False,
    )
    assert result.table.column("layer").values.tolist() == [0.0, 1.0, 2.0, 3.0]
    pos = _positions(result)
    assert np.allclose(pos[:, 0], 0.0)
    assert np.all(np.diff(pos[:, 1]) < 0.0)  # 第 0 层在最上面


def test_layered_explicit_layers_are_respected() -> None:
    result = network_layout(
        ["a", "b", "c"],
        [("a", "b"), ("b", "c")],
        layout="layered",
        layers=[2, 0, 1],
        separate=False,
        normalize=False,
    )
    assert result.table.column("layer").values.tolist() == [2.0, 0.0, 1.0]
    pos = _positions(result)
    assert pos[1, 1] > pos[2, 1] > pos[0, 1]


def test_layered_cycle_is_broken_deterministically() -> None:
    edges = [("a", "b"), ("b", "c"), ("c", "a")]
    first = network_layout(["a", "b", "c"], edges, layout="layered")
    second = network_layout(["a", "b", "c"], edges, layout="layered")
    assert first.table.column("layer").values.tolist() == [0.0, 1.0, 2.0]
    assert np.array_equal(_positions(first), _positions(second))


def test_layered_same_layer_full_connection_keeps_input_order() -> None:
    edges = [(u, v) for u in (0, 1, 2) for v in (3, 4, 5)]
    result = network_layout(
        [str(index) for index in range(6)],
        edges,
        layout="layered",
        separate=False,
        normalize=False,
    )
    assert result.table.column("layer").values.tolist() == [0.0, 0.0, 0.0, 1.0, 1.0, 1.0]
    pos = _positions(result)
    assert np.all(np.diff(pos[:3, 0]) > 0.0)
    assert np.all(np.diff(pos[3:, 0]) > 0.0)
    assert result.order == (0, 1, 2, 3, 4, 5)


def test_layered_barycenter_reorders_with_stable_tie_break() -> None:
    # 第 0 层 [a, b]，第 1 层 [c, d]；b—c、a—d 交叉，重心法应把 d 排到 c 前。
    result = network_layout(
        ["a", "b", "c", "d"],
        [("b", "c"), ("a", "d")],
        layout="layered",
        separate=False,
        normalize=False,
    )
    pos = _positions(result)
    assert pos[3, 0] < pos[2, 0]  # d 在 c 左边
    assert result.order == (0, 1, 3, 2)


def test_layered_isolated_nodes_stay_on_layer_zero() -> None:
    result = network_layout(
        ["a", "b", "c", "d"],
        [("a", "b"), ("b", "c")],
        layout="layered",
    )
    assert result.table.column("layer").values.tolist() == [0.0, 1.0, 2.0, 0.0]
    assert result.meta["isolated"] == 1


# ---------------------------------------------------------------------------
# 输出结构 / API
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("layout", NETWORK_LAYOUTS)
def test_layout_result_tables_and_edge_endpoints(layout: str) -> None:
    result = network_layout(NODES, EDGES, layout=layout)
    assert result.kind == "network"
    assert set(result.table.names) >= {"x", "y", "label", "size", "radius", "degree"}
    assert set(result.layers) == {"edges", "labels", "self_loops"}

    pos = _positions(result)
    edges = result.layers["edges"]
    assert edges.nrows == len(EDGES)
    left = edges.column("from").values.astype(np.int64)
    right = edges.column("to").values.astype(np.int64)
    assert np.allclose(edges.column("x").values, pos[left, 0])
    assert np.allclose(edges.column("xend").values, pos[right, 0])
    assert np.allclose(edges.column("y").values, pos[left, 1])
    assert np.allclose(edges.column("yend").values, pos[right, 1])

    labels = result.layers["labels"]
    assert labels.column("label").values.tolist() == list(NODES)
    assert result.layers["self_loops"].nrows == 0


def test_network_graph_can_be_passed_through() -> None:
    graph = network_graph(NODES, EDGES, sizes=[index + 1 for index in range(len(NODES))])
    result = network_layout(graph, layout="circle")
    assert result.table.column("size").values.tolist() == list(range(1, len(NODES) + 1))
    with pytest.raises(NetworkError, match="NetworkGraph"):
        network_layout(graph, EDGES, layout="circle")


def test_layout_aliases_match() -> None:
    pairs = [
        ("fruchterman_reingold", "fr"),
        ("fruchterman-reingold", "fr"),
        ("kamada_kawai", "kk"),
        ("kamada-kawai", "kk"),
        ("in_circle", "circle"),
        ("sugiyama", "layered"),
        ("hierarchical", "layered"),
    ]
    for alias, canonical in pairs:
        left = network_layout(NODES, EDGES, layout=alias)
        right = network_layout(NODES, EDGES, layout=canonical)
        assert np.array_equal(_positions(left), _positions(right))
        assert left.meta["layout"] == right.meta["layout"]
    with pytest.raises(NetworkError, match="未知"):
        network_layout(NODES, EDGES, layout="balloon")


@pytest.mark.parametrize("layout", NETWORK_LAYOUTS)
def test_empty_graph_and_single_node(layout: str) -> None:
    empty = network_layout([], [], layout=layout)
    assert empty.table.nrows == 0
    assert empty.layers["edges"].nrows == 0
    assert empty.layers["labels"].nrows == 0
    assert empty.layers["self_loops"].nrows == 0
    assert empty.meta["n_nodes"] == 0

    single = network_layout(["only"], [], layout=layout)
    assert single.table.nrows == 1
    assert _positions(single).tolist() == [[0.0, 0.0]]
    assert single.meta["isolated"] == 1


def test_self_loops_are_counted_and_excluded_from_segments() -> None:
    result = network_layout(["a", "b"], [("a", "a"), ("a", "b")], layout="circle")
    assert result.meta["self_loops"] == 1
    assert result.layers["edges"].nrows == 1
    assert result.layers["self_loops"].nrows == 1
    assert result.table.column("degree").values.tolist() == [3.0, 1.0]


# ---------------------------------------------------------------------------
# 审计工具
# ---------------------------------------------------------------------------


def test_edge_crossings_counts_edges_through_unrelated_nodes() -> None:
    pos = np.array([[0.0, 0.0], [0.5, 0.0], [2.0, 0.0]])
    radii = np.full(3, 0.1)
    assert edge_crossings(pos, np.array([[0, 2]]), radii) == 1
    assert edge_crossings(pos, np.array([[0, 1], [1, 2]]), radii) == 0


def test_audit_network_reports_clean_layout() -> None:
    result = network_layout(NODES, EDGES, layout="circle")
    report = audit_network(result)
    assert report["max_overlap"] <= 1e-9
    assert report["min_distance"] > 0.0
    assert report["edge_crossings"] >= 0.0


# ---------------------------------------------------------------------------
# 跨进程确定性：真起两个子进程
# ---------------------------------------------------------------------------

_SUBPROCESS_SCRIPT = """
import hashlib
import numpy as np
from ggcore.layout.network import network_layout

nodes = [f"n{index}" for index in range(24)]
edges = [(index, index + 1) for index in range(23)]
edges += [(0, 12), (3, 18), (5, 21), (7, 15), (9, 20)]
edges += [(0, 0), (1, 2)]
for layout in ("fr", "kk", "circle", "layered"):
    result = network_layout(nodes, edges, layout=layout)
    payload = b"".join(
        [
            result.table.column("x").values.tobytes(),
            result.table.column("y").values.tobytes(),
            result.table.column("radius").values.tobytes(),
            result.layers["edges"].column("x").values.tobytes(),
            result.layers["edges"].column("xend").values.tobytes(),
        ]
    )
    print(layout, hashlib.sha256(payload).hexdigest())
"""


def _run_in_subprocess(script: str) -> str:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "src") + os.pathsep + env.get("PYTHONPATH", "")
    completed = subprocess.run(
        [sys.executable, "-B", "-c", script],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=True,
        timeout=180,
    )
    return completed.stdout.strip()


def test_cross_process_sha256_matches_two_real_subprocesses() -> None:
    first = _run_in_subprocess(_SUBPROCESS_SCRIPT)
    second = _run_in_subprocess(_SUBPROCESS_SCRIPT)
    assert first == second
    assert len(first.splitlines()) == len(NETWORK_LAYOUTS)
    for line in first.splitlines():
        layout, digest = line.split()
        assert layout in NETWORK_LAYOUTS
        assert len(digest) == 64


def test_cross_process_sha256_changes_with_input() -> None:
    changed = _SUBPROCESS_SCRIPT.replace("edges += [(0, 0), (1, 2)]", "edges += [(0, 1)]")
    assert _run_in_subprocess(changed) != _run_in_subprocess(_SUBPROCESS_SCRIPT)
