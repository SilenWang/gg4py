"""B3-SANKEY（SIL-1224）：桑基 / 冲积布局的几何、端口、重心排序与确定性契约。

口径见 ``docs/notes/layout.md`` §14 与计划 §6.3：

- 节点高度 = ``node_value · ky``、流量带厚度 = ``value · ky``，**同一个 ky**，
  所以「流量带宽严格等于计数比例」是严格等式（不是逐列归一化）；
- 端口在节点内按对端位置排、两侧垂直居中、同一侧的端口首尾相接；
- 同层顺序 = 重心法结果，**并列按 (重心值, 输入索引) 稳定排序**；
- 同输入两次构建逐字节相同（无随机数、无哈希序）。

T2（``r-ggalluvial``）没有参考产线（``refs-ext-layout`` 的 8 个 environment
不含它），R 数值腿只作 **T3 补证**，按 2026-12-13 的裁决走 **T3**：本文件 +
``examples:sil1209:sankey:check`` 提供几何夹具与重心排序夹具，双渲染器门槛与
源站截图人工签收由审计复跑；将来若要补 T2，需为 ``r-ggalluvial`` 单立
solve-group，本任务不重复解 R 环境。
"""

from __future__ import annotations

from itertools import pairwise

import numpy as np
import pytest

from ggcore.data import Column, ColumnTable
from ggcore.layout import LayoutResult
from ggcore.layout.sankey import (
    SankeyError,
    SankeyGraph,
    alluvial_layout,
    barycenter_order,
    link_crossings,
    sankey_layout,
)

NODE_COLUMNS = (
    "id",
    "name",
    "label",
    "layer",
    "index",
    "value",
    "xmin",
    "xmax",
    "ymin",
    "ymax",
    "x",
    "y",
)
LINK_COLUMNS = (
    "id",
    "source",
    "target",
    "source_name",
    "target_name",
    "value",
    "thickness",
    "layer",
    "layer_to",
    "x0",
    "x1",
    "y0_top",
    "y0_bottom",
    "y1_top",
    "y1_bottom",
    "port0",
    "port1",
)
BAND_COLUMNS = ("x", "y", "group", "link", "key", "layer")

#: 基础夹具：3 列、6 个节点、5 条链路；第 1 列入出平衡，用来量端口。
BASIC = [
    ("coal", "power", 3.0),
    ("gas", "power", 1.0),
    ("coal", "heat", 2.0),
    ("power", "industry", 2.5),
    ("power", "homes", 1.5),
]

#: 重心排序夹具：3 列，按输入顺序有 2 次交叉，重心法应降到 0 次。
BARYCENTER = [
    ("A", "E", 1.0),
    ("B", "D", 1.0),
    ("C", "F", 1.0),
    ("D", "G", 1.0),
    ("E", "H", 1.0),
    ("F", "G", 1.0),
]

TITANIC = {
    "Class": [
        "1st",
        "1st",
        "1st",
        "1st",
        "2nd",
        "2nd",
        "2nd",
        "2nd",
        "3rd",
        "3rd",
        "3rd",
        "3rd",
        "Crew",
        "Crew",
        "Crew",
        "Crew",
    ],
    "Sex": ["Male", "Male", "Female", "Female"] * 4,
    "Survived": ["No", "Yes", "No", "Yes"] * 4,
    "n": [118, 62, 4, 141, 154, 25, 13, 93, 422, 88, 106, 90, 670, 192, 3, 20],
}


def column(table, name: str) -> np.ndarray:
    return np.asarray(table.column(name).values)


def node_values(result: LayoutResult, name: str = "value") -> np.ndarray:
    return column(result.table, name)


def link_values(result: LayoutResult, name: str) -> np.ndarray:
    return column(result.layer("links"), name)


def band_values(result: LayoutResult, name: str) -> np.ndarray:
    return column(result.layer("bands"), name)


def ids_of(graph: SankeyGraph, groups) -> tuple[tuple[int, ...], ...]:
    index = {name: position for position, name in enumerate(graph.names)}
    return tuple(tuple(index[name] for name in group) for group in groups)


# ---------------------------------------------------------------------------
# 表结构与全局比例
# ---------------------------------------------------------------------------


def test_tables_have_the_documented_columns() -> None:
    result = sankey_layout(BASIC)
    assert isinstance(result, LayoutResult)
    assert result.table.names == NODE_COLUMNS
    assert result.layer("links").names == LINK_COLUMNS
    assert result.layer("bands").names == BAND_COLUMNS
    assert result.kind == "sankey"
    # 节点表行序 = 放置顺序：列非降、列内 index 从 0 连续。
    layers = node_values(result, "layer")
    assert layers.tolist() == sorted(layers.tolist())
    for layer in sorted(set(layers.tolist())):
        assert node_values(result, "index")[layers == layer].tolist() == list(
            range(int(np.count_nonzero(layers == layer)))
        )
    assert result.order == tuple(int(node) for node in node_values(result, "id"))


def test_node_heights_and_thicknesses_share_one_scale() -> None:
    result = sankey_layout(BASIC)
    ky = result.meta["ky"]
    assert isinstance(ky, float) and ky > 0.0

    heights = node_values(result, "ymax") - node_values(result, "ymin")
    np.testing.assert_allclose(heights, node_values(result, "value") * ky, rtol=1e-13, atol=0.0)

    thickness = link_values(result, "thickness")
    values = link_values(result, "value")
    np.testing.assert_allclose(thickness, values * ky, rtol=1e-13, atol=0.0)
    # 「带宽严格等于计数比例」：thickness / value 是同一个常数。
    np.testing.assert_allclose(thickness / values, np.full(values.size, ky), rtol=1e-13)


def test_node_values_are_max_of_incoming_and_outgoing() -> None:
    result = sankey_layout(BASIC)
    nodes = result.table
    links = result.layer("links")
    expected: dict[str, float] = {}
    for name, value in zip(
        column(nodes, "name").tolist(), column(nodes, "value").tolist(), strict=True
    ):
        expected[name] = value
    source = column(links, "source_name").tolist()
    target = column(links, "target_name").tolist()
    weights = column(links, "value").tolist()
    incoming: dict[str, float] = {}
    outgoing: dict[str, float] = {}
    for left, right, weight in zip(source, target, weights, strict=True):
        outgoing[left] = outgoing.get(left, 0.0) + weight
        incoming[right] = incoming.get(right, 0.0) + weight
    for name, value in expected.items():
        assert value == pytest.approx(
            max(incoming.get(name, 0.0), outgoing.get(name, 0.0)), abs=1e-12
        ), name
    # 源 / 汇没有「入出不平衡」；中间节点在这个夹具里是平衡的。
    assert result.meta["imbalance"] == pytest.approx(0.0, abs=1e-12)


def test_each_layer_is_vertically_centered_and_fills_the_canvas() -> None:
    result = sankey_layout(BASIC)
    layers = node_values(result, "layer")
    for layer in sorted(set(layers.tolist())):
        top = node_values(result, "ymax")[layers == layer].max()
        bottom = node_values(result, "ymin")[layers == layer].min()
        # 列内容整体垂直居中：到上下边的留白相等。
        assert top - 0.0 == pytest.approx(1.0 - bottom, abs=1e-12)
    # 至少有一列顶到「几乎整张画布」：ky 就是按最挤的那一列定的。
    assert node_values(result, "ymax").max() == pytest.approx(1.0, abs=1e-12)


def test_canvas_and_node_width_follow_arguments() -> None:
    result = sankey_layout(
        BASIC,
        xlim=(0.0, 2.0),
        ylim=(-1.0, 1.0),
        node_width=0.2,
        node_gap=0.05,
    )
    xmin = node_values(result, "xmin")
    xmax = node_values(result, "xmax")
    np.testing.assert_allclose(xmax - xmin, 0.2, rtol=0.0, atol=1e-15)
    # 3 列：左边界 0 / 0.9 / 1.8（span=2，width=0.2）。
    np.testing.assert_allclose(np.unique(xmin), [0.0, 0.9, 1.8], atol=1e-15)
    assert node_values(result, "ymin").min() >= -1.0 - 1e-12
    assert node_values(result, "ymax").max() <= 1.0 + 1e-12
    assert result.bounds == pytest.approx((0.0, result.bounds[1], 2.0, result.bounds[3]))


# ---------------------------------------------------------------------------
# 端口与流量带
# ---------------------------------------------------------------------------


def test_ports_are_ordered_contiguous_and_centered() -> None:
    result = sankey_layout(BASIC)
    nodes = result.table
    links = result.layer("links")
    sources = column(links, "source").astype(int)
    targets = column(links, "target").astype(int)
    thickness = link_values(result, "thickness")
    y0_top = link_values(result, "y0_top")
    y0_bottom = link_values(result, "y0_bottom")
    y1_top = link_values(result, "y1_top")
    y1_bottom = link_values(result, "y1_bottom")
    port0 = link_values(result, "port0").astype(int)
    port1 = link_values(result, "port1").astype(int)

    row_of = {int(node_id): row for row, node_id in enumerate(node_values(result, "id"))}
    for node, name in row_of.items():
        outgoing = np.flatnonzero(sources == node)
        incoming = np.flatnonzero(targets == node)
        # 端口号从 0 连续、对端顺序不回头（一列里不会交叉回来）。
        assert sorted(port0[outgoing].tolist()) == list(range(outgoing.size)), name
        assert sorted(port1[incoming].tolist()) == list(range(incoming.size)), name

    for link in range(link_values(result, "id").size):
        # 带宽处处一致（上沿 - 下沿）。
        assert y0_top[link] - y0_bottom[link] == pytest.approx(thickness[link], abs=1e-15)
        assert y1_top[link] - y1_bottom[link] == pytest.approx(thickness[link], abs=1e-15)

    for node, row in row_of.items():
        outgoing = np.flatnonzero(sources == node)
        if outgoing.size:
            ordered = outgoing[np.argsort(port0[outgoing], kind="stable")]
            for upper, lower in pairwise(ordered.tolist()):
                # 同一侧端口首尾相接，不留缝。
                assert y0_top[lower] == pytest.approx(y0_bottom[upper], abs=0.0)
            height = float(column(nodes, "ymax")[row] - column(nodes, "ymin")[row])
            used = float(thickness[outgoing].sum())
            assert height - used >= -1e-12
            # 两侧垂直居中：上下留白相等。
            top = float(y0_top[ordered[0]])
            bottom = float(y0_bottom[ordered[-1]])
            node_top = float(column(nodes, "ymax")[row])
            node_bottom = float(column(nodes, "ymin")[row])
            assert node_top - top == pytest.approx(bottom - node_bottom, abs=1e-12)


def test_band_polygons_start_and_end_on_the_port_edges() -> None:
    result = sankey_layout(BASIC)
    x = band_values(result, "x")
    y = band_values(result, "y")
    link_id = band_values(result, "link").astype(int)
    x0 = link_values(result, "x0")
    x1 = link_values(result, "x1")
    y0_top = link_values(result, "y0_top")
    y0_bottom = link_values(result, "y0_bottom")
    y1_top = link_values(result, "y1_top")
    y1_bottom = link_values(result, "y1_bottom")

    for link in range(link_values(result, "id").size):
        rows = np.flatnonzero(link_id == link)
        assert rows.size >= 2 * 16 + 2
        # 多边形：上沿从左端到右端，下沿从右端回左端。
        assert (x[rows[0]], y[rows[0]]) == pytest.approx((x0[link], y0_top[link]), abs=1e-15)
        assert (x[rows[-1]], y[rows[-1]]) == pytest.approx((x0[link], y0_bottom[link]), abs=1e-15)
        assert np.any(
            np.isclose(x[rows], x1[link], atol=1e-15)
            & np.isclose(y[rows], y1_top[link], atol=1e-15)
        )
        assert np.any(
            np.isclose(x[rows], x1[link], atol=1e-15)
            & np.isclose(y[rows], y1_bottom[link], atol=1e-15)
        )
        # 流量带不越出 [0, 1]（控制点与端点都在画布内）。
        assert y[rows].min() >= 0.0 - 1e-12
        assert y[rows].max() <= 1.0 + 1e-12


def test_bands_stay_within_their_own_port_span() -> None:
    result = sankey_layout(BASIC)
    link_id = band_values(result, "link").astype(int)
    y = band_values(result, "y")
    y0_top = link_values(result, "y0_top")
    y0_bottom = link_values(result, "y0_bottom")
    y1_top = link_values(result, "y1_top")
    y1_bottom = link_values(result, "y1_bottom")
    for link in range(link_values(result, "id").size):
        rows = np.flatnonzero(link_id == link)
        low = min(y0_bottom[link], y1_bottom[link])
        high = max(y0_top[link], y1_top[link])
        assert y[rows].min() >= low - 1e-12
        assert y[rows].max() <= high + 1e-12


def test_bands_can_be_drawn_with_the_existing_polygon_renderer() -> None:
    from ggcore.plot import aes, geom_polygon, ggplot, scale_fill_manual
    from ggcore.plotspec import build_scene

    result = sankey_layout(BASIC)
    bands = result.layer("bands")
    fills = {
        str(name): colour
        for name, colour in zip(
            column(result.table, "name").tolist(),
            ["#4C72B0", "#DD8452", "#55A868", "#C44E52", "#8172B3", "#CCB974"],
            strict=True,
        )
    }
    plot = (
        ggplot(bands, aes(x="x", y="y", group="group", fill="key"))
        + geom_polygon(colour="#FFFFFF", linewidth=0.0, alpha=0.7)
        + scale_fill_manual(values=fills)
    )
    scene = build_scene({"plot": plot, "size": [4.0, 4.0]})
    assert scene is not None


# ---------------------------------------------------------------------------
# 重心排序
# ---------------------------------------------------------------------------


def test_barycenter_fixture_matches_the_hand_checked_order() -> None:
    graph = SankeyGraph.from_links(BARYCENTER)
    ordering = barycenter_order(graph)
    assert ordering.orders == ids_of(graph, [["A", "B", "C"], ["E", "D", "F"], ["H", "G"]])
    assert ordering.initial_crossings == 2
    assert ordering.crossings == 0
    assert ordering.iterations == 2
    # 交叉数函数本身：输入顺序 2，重心顺序 0。
    initial = tuple(
        tuple(int(node) for node in graph.layer_nodes(layer)) for layer in range(graph.n_layers)
    )
    assert link_crossings(graph, initial) == 2
    assert link_crossings(graph, ordering.orders) == 0


def test_barycenter_is_symmetric_for_a_single_gap() -> None:
    # 只按「前驱位置」和「后继位置」各扫一遍，两侧都得到同一个最小交叉顺序。
    graph = SankeyGraph.from_links(BARYCENTER)
    forward_only = barycenter_order(graph, iterations=1)
    assert forward_only.crossings <= forward_only.initial_crossings
    assert forward_only.orders == ids_of(graph, [["A", "B", "C"], ["E", "D", "F"], ["H", "G"]])


def test_barycenter_dominates_the_original_index() -> None:
    # 重心 0 的 x（输入索引更大）必须排在重心 1 的 y 前面，即使输入顺序相反。
    graph = SankeyGraph.from_links([("p", "y", 1.0), ("q", "x", 1.0)])
    index = {name: position for position, name in enumerate(graph.names)}
    initial = [[index["q"], index["p"]], [index["y"], index["x"]]]
    ordering = barycenter_order(graph, initial=initial)
    assert ordering.orders[1] == (index["x"], index["y"])


def test_barycenter_ties_fall_back_to_the_input_index() -> None:
    # x / y 的前驱都是 a（同一位置 → 重心相同），初始顺序故意反过来：
    # 并列必须按 (重心值, 输入索引) 排，而不是按当前位置。
    graph = SankeyGraph.from_links([("a", "x", 1.0), ("a", "y", 1.0)])
    index = {name: position for position, name in enumerate(graph.names)}
    initial = [[index["a"]], [index["y"], index["x"]]]
    ordering = barycenter_order(graph, initial=initial)
    assert ordering.orders[1] == (index["x"], index["y"])
    # 输入索引 x < y 是前提。
    assert index["x"] < index["y"]


def test_barycenter_weights_links_by_value() -> None:
    # 单条大流量链路把目标的重心拉向它的源，而不是按「链路条数」平均。
    graph = SankeyGraph.from_links([("a", "y", 1.0), ("b", "x", 1.0), ("c", "x", 100.0)])
    index = {name: position for position, name in enumerate(graph.names)}
    # 层 0 顺序故意打乱：c, b, a → 位置 c=0, b=1, a=2。
    initial = [[index["c"], index["b"], index["a"]], [index["y"], index["x"]]]
    ordering = barycenter_order(graph, initial=initial)
    # y 的重心 = 2（只有 a）；x 的重心 = (1·1 + 0·100)/101 ≈ 0.0099 → x 在前。
    assert ordering.orders[1] == (index["x"], index["y"])


def test_barycenter_defaults_to_the_current_position_without_neighbours() -> None:
    # y 在第 1 列没有前驱（只有出边到 p）：它的重心必须取**当前位置**，
    # 而不是 0；否则会被扔到列首。初始 [z, y, x] 里 y 在第 2 位。
    graph = SankeyGraph.from_links(
        [("a", "x", 1.0), ("c", "z", 1.0), ("y", "p", 1.0), ("x", "p", 1.0)]
    )
    index = {name: position for position, name in enumerate(graph.names)}
    initial = [
        [index["a"], index["c"]],
        [index["z"], index["y"], index["x"]],
        [index["p"]],
    ]
    ordering = barycenter_order(graph, initial=initial)
    # 前向：x ← a(0)，z ← c(1)，y 没有前驱 → 取当前位置 1（与 z 并列，id 小的 z 在前）。
    # 后向：x / y 有后继 p(0)，z 没有后继 → 取前向之后的当前位置 1，落在最后。
    # 两向都覆盖「没有邻居时重心 = 当前位置」；若缺省成 0，z 会被扔到 x 前面。
    assert ordering.orders[1] == (index["x"], index["y"], index["z"])


def test_barycenter_rejects_invalid_initial_orders() -> None:
    graph = SankeyGraph.from_links(BARYCENTER)
    with pytest.raises(SankeyError):
        barycenter_order(graph, initial=[[0, 1, 2]])
    with pytest.raises(SankeyError):
        barycenter_order(graph, initial=[[0, 1, 2], [3, 4, 5], [6, 7], [8]])
    with pytest.raises(SankeyError):
        barycenter_order(graph, initial=[[0, 0, 1], [3, 4, 5], [6, 7]])
    with pytest.raises(SankeyError):
        barycenter_order(graph, iterations=0)


# ---------------------------------------------------------------------------
# 分层
# ---------------------------------------------------------------------------


def test_longest_path_layering() -> None:
    result = sankey_layout([("a", "b", 1.0), ("b", "d", 1.0), ("a", "d", 2.0)])
    nodes = result.table
    layer_of = dict(
        zip(column(nodes, "name").tolist(), column(nodes, "layer").tolist(), strict=True)
    )
    assert layer_of == {"a": 0, "b": 1, "d": 2}
    assert result.meta["n_layers"] == 3


def test_explicit_layers_and_labels() -> None:
    links = [("a", "c", 1.0), ("b", "c", 1.0)]
    result = sankey_layout(
        links,
        layers=[["b", "a"], ["c"]],
        labels={"a": "Alpha", "b": "Beta", "c": "Gamma"},
        order="input",
    )
    names = column(result.table, "name").tolist()
    labels = dict(zip(names, column(result.table, "label").tolist(), strict=True))
    assert labels == {"a": "Alpha", "b": "Beta", "c": "Gamma"}
    assert names == ["b", "a", "c"]
    layer_of = dict(zip(names, column(result.table, "layer").tolist(), strict=True))
    assert layer_of == {"a": 0, "b": 0, "c": 1}
    # 「每列一组」的序列顺序 = 列内初始顺序（nodes 省略时）。
    assert [names[node] for node in result.meta["orders"][0]] == ["b", "a"]


def test_input_order_keeps_the_first_appearance_order() -> None:
    result = sankey_layout(BARYCENTER, order="input")
    graph = SankeyGraph.from_links(BARYCENTER)
    expected = tuple(
        tuple(int(node) for node in graph.layer_nodes(layer)) for layer in range(graph.n_layers)
    )
    assert result.meta["orders"] == expected
    assert result.meta["crossings"] == result.meta["initial_crossings"] == 2


def test_cycle_is_rejected() -> None:
    with pytest.raises(SankeyError, match="环"):
        sankey_layout([("a", "b", 1.0), ("b", "a", 1.0)])


def test_backward_and_same_layer_links_are_rejected() -> None:
    with pytest.raises(SankeyError, match="从左到右"):
        sankey_layout([("a", "b", 1.0)], layers={"a": 1, "b": 0})
    with pytest.raises(SankeyError, match="从左到右"):
        sankey_layout([("a", "b", 1.0)], layers={"a": 0, "b": 0})


def test_self_link_is_rejected() -> None:
    with pytest.raises(SankeyError, match="指向自己"):
        sankey_layout([("a", "a", 1.0)])


# ---------------------------------------------------------------------------
# 入参校验
# ---------------------------------------------------------------------------


def test_duplicate_links_are_summed() -> None:
    result = sankey_layout([("a", "b", 1.0), ("a", "b", 2.5), ("a", "c", 0.5)])
    assert result.layer("links").nrows == 2
    values = link_values(result, "value")
    assert sorted(values.tolist()) == [0.5, 3.5]


def test_zero_negative_and_non_finite_values_are_rejected() -> None:
    for value in (0.0, -1.0, float("nan"), float("inf")):
        with pytest.raises(SankeyError, match="链路值"):
            sankey_layout([("a", "b", value)])


def test_empty_links_are_rejected() -> None:
    with pytest.raises(SankeyError, match="不能为空"):
        sankey_layout([])


def test_invalid_node_names_are_rejected() -> None:
    with pytest.raises(SankeyError, match="节点名必须是 str"):
        sankey_layout([(1, "b", 1.0)])
    with pytest.raises(SankeyError, match="空字符串"):
        sankey_layout([("", "b", 1.0)])


def test_layer_assignments_must_cover_every_node() -> None:
    with pytest.raises(SankeyError, match="漏掉"):
        sankey_layout([("a", "b", 1.0)], layers={"a": 0})
    with pytest.raises(SankeyError, match="未知节点"):
        sankey_layout([("a", "b", 1.0)], layers={"a": 0, "b": 1, "c": 1})
    with pytest.raises(SankeyError, match="连续编号"):
        sankey_layout([("a", "b", 1.0)], layers={"a": 0, "b": 2})
    with pytest.raises(SankeyError, match="重复"):
        sankey_layout([("a", "b", 1.0)], layers=[["a"], ["a", "b"]])


def test_nodes_argument_must_match_the_link_endpoints() -> None:
    with pytest.raises(SankeyError, match="没有任何链路"):
        sankey_layout([("a", "b", 1.0)], nodes=["a", "b", "c"])
    with pytest.raises(SankeyError, match="漏掉"):
        sankey_layout([("a", "b", 1.0)], nodes=["a"])
    with pytest.raises(SankeyError, match="重复"):
        sankey_layout([("a", "b", 1.0)], nodes=["a", "a", "b"])


def test_geometry_arguments_are_validated() -> None:
    with pytest.raises(SankeyError, match="order"):
        sankey_layout([("a", "b", 1.0), ("a", "c", 1.0), ("b", "d", 2.0)], order="bogus")
    with pytest.raises(SankeyError, match="node_width"):
        sankey_layout([("a", "b", 1.0)], node_width=0.6)
    with pytest.raises(SankeyError, match="node_gap"):
        sankey_layout([("a", "b", 1.0)], node_gap=-0.1)
    with pytest.raises(SankeyError, match="max_chord_error"):
        sankey_layout([("a", "b", 1.0)], max_chord_error=0.0)
    with pytest.raises(SankeyError, match="xlim"):
        sankey_layout([("a", "b", 1.0)], xlim=(1.0, 1.0))


def test_column_table_input_is_accepted() -> None:
    table = ColumnTable(
        [
            ("source", Column("str", np.array(["a", "b"], dtype=str))),
            ("target", Column("str", np.array(["c", "c"], dtype=str))),
            ("value", Column("float", np.array([2.0, 1.0]))),
        ]
    )
    result = sankey_layout(table)
    assert result.meta["n_links"] == 2
    assert sorted(link_values(result, "value").tolist()) == [1.0, 2.0]


def test_link_mapping_input_is_accepted() -> None:
    result = sankey_layout({"source": ["a", "b"], "target": ["c", "c"], "value": [2.0, 1.0]})
    assert result.meta["n_links"] == 2


# ---------------------------------------------------------------------------
# 确定性
# ---------------------------------------------------------------------------


def test_building_twice_is_byte_identical() -> None:
    first = sankey_layout(BARYCENTER)
    second = sankey_layout(BARYCENTER)
    assert first.meta == second.meta
    assert first.order == second.order
    for name in first.table.names:
        assert column(first.table, name).tobytes() == column(second.table, name).tobytes()
    for layer in ("links", "bands"):
        for name in first.layer(layer).names:
            assert (
                column(first.layer(layer), name).tobytes()
                == column(second.layer(layer), name).tobytes()
            )


def test_no_dependence_on_hash_order() -> None:
    # 同样两条链路，用 dict 与 list 两种构造顺序各建一次，节点顺序按首次出现，
    # 结果必须一致。
    first = sankey_layout([("a", "x", 1.0), ("b", "x", 2.0), ("b", "y", 1.0)])
    second = sankey_layout(
        {"source": ["a", "b", "b"], "target": ["x", "x", "y"], "value": [1.0, 2.0, 1.0]}
    )
    assert first.meta["orders"] == second.meta["orders"]
    assert column(first.table, "value").tolist() == column(second.table, "value").tolist()


# ---------------------------------------------------------------------------
# 冲积图
# ---------------------------------------------------------------------------


def test_alluvial_titanic_counts_are_exact() -> None:
    result = alluvial_layout(TITANIC, ["Class", "Sex", "Survived"], weight="n")
    assert result.kind == "alluvial"
    assert result.meta["axes"] == ("Class", "Sex", "Survived")
    assert result.meta["dropped"] == 0
    assert result.meta["n_layers"] == 3
    assert result.table.names == (*NODE_COLUMNS, "axis")
    # 每个轴的节点值 = 该轴各类别计数，合计 2201。
    expected = {
        "Class": {"1st": 325.0, "2nd": 285.0, "3rd": 706.0, "Crew": 885.0},
        "Sex": {"Male": 1731.0, "Female": 470.0},
        "Survived": {"No": 1490.0, "Yes": 711.0},
    }
    axis = column(result.table, "axis").astype(int)
    names = column(result.table, "name").tolist()
    values = column(result.table, "value").tolist()
    for name, value, layer in zip(names, values, axis.tolist(), strict=True):
        group, level = name.split("#", 1)
        assert group == result.meta["axes"][layer]
        assert value == pytest.approx(expected[group][level], abs=1e-12)
    assert sum(values) == pytest.approx(2201.0 * 3.0, abs=1e-9)
    # 相邻两列的链路总量都等于 2201。
    links = result.layer("links")
    for gap in (0, 1):
        mask = column(links, "layer").astype(int) == gap
        assert float(column(links, "value")[mask].sum()) == pytest.approx(2201.0, abs=1e-9)
    # 每个轴内从上到下的类别顺序 = 首次出现顺序。
    order = result.meta["orders"]
    first_gap = [names[node] for node in order[2]]
    assert first_gap == [
        "Survived#No",
        "Survived#Yes",
    ]
    assert [names[node] for node in order[0]] == [
        "Class#1st",
        "Class#2nd",
        "Class#3rd",
        "Class#Crew",
    ]
    assert [names[node] for node in order[1]] == ["Sex#Male", "Sex#Female"]


def test_alluvial_drops_missing_and_nonpositive_weight_rows() -> None:
    data = {
        "a": ["x", "x", "y", None, "y", "y"],
        "b": ["u", "v", "v", "u", "u", "v"],
        "w": [2.0, 3.0, 4.0, 5.0, 0.0, float("nan")],
    }
    result = alluvial_layout(data, ["a", "b"], weight="w")
    assert result.meta["dropped"] == 3
    links = result.layer("links")
    assert sorted(column(links, "value").tolist()) == [2.0, 3.0, 4.0]
    assert result.meta["n_nodes"] == 4


def test_alluvial_rejects_bad_axes() -> None:
    with pytest.raises(SankeyError, match="至少要有 2 列"):
        alluvial_layout(TITANIC, ["Class"], weight="n")
    with pytest.raises(SankeyError, match="重复列名"):
        alluvial_layout(TITANIC, ["Class", "Class"], weight="n")
    with pytest.raises(SankeyError, match="没有列"):
        alluvial_layout(TITANIC, ["Class", "Nope"], weight="n")
    with pytest.raises(SankeyError, match="weight"):
        alluvial_layout(TITANIC, ["Class", "Sex"], weight="nope")


def test_alluvial_requires_string_levels_without_separator() -> None:
    data = {"a": ["x#1", "x#2"], "b": ["u", "v"]}
    with pytest.raises(SankeyError, match="不能出现"):
        alluvial_layout(data, ["a", "b"])


def test_alluvial_column_table_input_and_barycenter_order() -> None:
    rows = ColumnTable(
        [
            ("g", Column("str", np.array(["up", "up", "down"], dtype=str))),
            ("p", Column("str", np.array(["k1", "k2", "k1"], dtype=str))),
        ]
    )
    result = alluvial_layout(rows, ["g", "p"])
    assert result.meta["n_links"] == 3
    other = alluvial_layout(rows, ["g", "p"], order="barycenter")
    assert other.kind == "alluvial"
