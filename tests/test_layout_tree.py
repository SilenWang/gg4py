"""聚类树布局（SIL-1216 · B2-TREE）的契约测试。

三组 R `hclust` 夹具（`tests/fixtures/tree_hclust_*.json`，由
`pixi run -e refs refs:tree` 生成）守叶序与高度：

- `monotone`：complete / average / single / ward.D2，常规单调方法；
- `ties`：整数格点、距离大量并列，守「并列高度按合并行号」；
- `nonmonotone`：centroid / median / mcquitty，高度可下降，守「叶序不读 height」。

几何口径（计划 §5.2）：矩形段端点 ≤ 0.1 pt、圆形投影角度 ≤ 0.05°、圆弧离散
弦高 ≤ 0.15 pt；跨进程两次构建的 sha256 相同。T3 数值补证（R 数值腿，
不构成 T2）由 `refs:ext-layout:tree`（dendextend + hclust average）守：叶序
24/24、23 个合并高度 ≤ 3.75e-15（`pixi run examples:sil1209:t2-refs`）；双渲染器与源站截图见
`docs/notes/layout.md` §8.2 / §8.5。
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

from ggcore.layout import LayoutResult
from ggcore.layout.tree import (
    TreeError,
    circular,
    rectangular,
    tree_from_edges,
    tree_from_hclust,
    tree_from_linkage,
    tree_layout,
    tree_nodes,
    tree_projections,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"
#: 三组夹具：文件名 → 这一组要证明的事。
GROUPS = {
    "monotone": "tree_hclust_monotone.json",
    "ties": "tree_hclust_ties.json",
    "nonmonotone": "tree_hclust_nonmonotone.json",
}


def _load(group: str) -> list[dict]:
    payload = json.loads((FIXTURES / GROUPS[group]).read_text(encoding="utf-8"))
    return payload["cases"]


CASES = [(group, case) for group in GROUPS for case in _load(group)]
CASE_IDS = [f"{group}-{case['name']}" for group, case in CASES]


def _tree(case: dict):
    return tree_from_hclust(np.asarray(case["merge"]), np.asarray(case["height"]))


def _reference_order(case: dict) -> list[int]:
    return [int(value) - 1 for value in case["order"]]


def _linkage_of(case: dict) -> np.ndarray:
    """R 的 merge（叶 -k / 合并行 j）→ scipy 风格 `(n−1)×3`。"""
    n = int(case["n"])
    rows = []
    for index, (left, right) in enumerate(case["merge"]):
        children = []
        for ref in (left, right):
            ref = int(ref)
            children.append(-ref - 1 if ref < 0 else n + ref - 1)
        rows.append([children[0], children[1], float(case["height"][index])])
    return np.asarray(rows, dtype=np.float64)


# ---------------------------------------------------------------------------
# 叶序 / 高度：与 R hclust 逐位一致
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("group", "case"), CASES, ids=CASE_IDS)
def test_leaf_order_matches_r_hclust(group: str, case: dict) -> None:
    tree = _tree(case)
    assert tree.leaf_order().tolist() == _reference_order(case)


@pytest.mark.parametrize(("group", "case"), CASES, ids=CASE_IDS)
def test_node_heights_match_r_within_1e_9(group: str, case: dict) -> None:
    tree = _tree(case)
    reference = np.asarray(case["height"], dtype=np.float64)
    # 叶高度固定 0，内部节点高度原样来自 hclust$height。
    assert np.allclose(tree.height[np.arange(int(case["n"]), tree.n_nodes)], reference, rtol=1e-9)
    assert np.all(tree.height[: int(case["n"])] == 0.0)


def test_ties_group_really_has_tied_heights() -> None:
    """ties 组必须真的出现并列高度，否则这条夹具守不住 tie-break。"""
    tied = 0
    for _group, case in CASES:
        heights = np.asarray(case["height"], dtype=np.float64)
        tied += int(heights.size - np.unique(heights).size)
    assert tied >= 6


def test_nonmonotone_group_really_has_height_inversions() -> None:
    """nonmonotone 组必须有高度下降，否则「叶序不读 height」没有被验证。"""
    inversions = 0
    for case in _load("nonmonotone"):
        heights = np.asarray(case["height"], dtype=np.float64)
        inversions += int(np.count_nonzero(np.diff(heights) < 0))
    assert inversions >= 1


@pytest.mark.parametrize(("group", "case"), CASES, ids=CASE_IDS)
def test_linkage_input_matches_hclust_input(group: str, case: dict) -> None:
    """同一棵树从 scipy linkage 进来，叶序与高度必须与 R merge 完全一致。"""
    from_hclust = _tree(case)
    from_linkage = tree_from_linkage(_linkage_of(case))
    assert from_linkage.leaf_order().tolist() == from_hclust.leaf_order().tolist()
    np.testing.assert_array_equal(from_linkage.height, from_hclust.height)


def test_leaf_order_is_not_height_sorted() -> None:
    """反例钉住规则：高度倒挂时，R 仍按合并先后（而不是高度）决定左右。

    手工构造一棵高度倒挂的树：第 1 行以高度 5 合并 1+2，第 2 行以高度 1 合并
    3+4，第 3 行再合两簇。R 的 `hcass2` 只看合并行号，所以叶序是
    `[1, 2, 3, 4]`；若按子节点高度排序会得到 `[3, 4, 1, 2]`。
    """
    tree = tree_from_hclust(
        np.asarray([[-1, -2], [-3, -4], [1, 2]]),
        np.asarray([5.0, 1.0, 6.0]),
    )
    assert tree.leaf_order().tolist() == [0, 1, 2, 3]
    assert _height_sorted_order(tree) == [2, 3, 0, 1]


def _height_sorted_order(tree) -> list[int]:
    """对照实现：左右按「子树根高度」排序（R 实际不这么做）。"""
    order: list[int] = []
    stack = [tree.root]
    while stack:
        node = stack.pop()
        if node < tree.n_leaves:
            order.append(node)
            continue
        left, right = (int(value) for value in tree.children[node])
        if tree.height[left] > tree.height[right]:
            left, right = right, left
        stack.extend((right, left))
    return order


# ---------------------------------------------------------------------------
# 三种投影的表契约
# ---------------------------------------------------------------------------


def test_three_projections_table_contract() -> None:
    tree = _tree(_load("monotone")[0])
    results = tree_projections(tree)
    assert set(results) == {"rectangular", "circular", "diagonal"}
    n = tree.n_leaves
    for name, result in results.items():
        assert isinstance(result, LayoutResult)
        # `table` 是段表；节点表走 `tree_nodes()`（共享骨架只有一个 LayoutResult）。
        for column in ("node", "child", "kind", "x", "y", "xend", "yend"):
            assert column in result.table, (name, column)
        assert result.order == tuple(tree.leaf_order().tolist())
        nodes = tree_nodes(tree, projection=name)  # type: ignore[arg-type]
        assert nodes.nrows == 2 * n - 1
        for column in ("node", "parent", "leaf", "height", "is_leaf", "leaf_order", "x", "y"):
            assert column in nodes, (name, column)
        assert nodes.column("leaf_order").values[:n].min() >= 0
        assert nodes.column("parent").values[-1] == -1

    assert results["rectangular"].table.nrows == 3 * (n - 1)
    assert results["diagonal"].table.nrows == 2 * (n - 1)


def test_leaf_slots_are_evenly_spaced() -> None:
    tree = _tree(_load("monotone")[1])
    node_x = tree_nodes(tree, projection="rectangular").column("x").values
    order = tree.leaf_order()
    np.testing.assert_allclose(node_x[order], (np.arange(tree.n_leaves) + 0.5) / tree.n_leaves)
    for node in range(tree.n_leaves, tree.n_nodes):
        left, right = (int(value) for value in tree.children[node])
        assert node_x[node] == pytest.approx(0.5 * (node_x[left] + node_x[right]))


def test_rectangular_segments_endpoints_within_0_1_pt() -> None:
    """矩形段端点在 4 in × 3 in 版面上换算成 pt 后误差 ≤ 0.1。"""
    tree = _tree(_load("monotone")[2])
    result = rectangular(tree)
    nodes = tree_nodes(tree, projection="rectangular")
    x = nodes.column("x").values
    y = nodes.column("y").values
    segments = result.table
    width_pt = 4.0 * 72.0
    height_pt = 3.0 * 72.0
    height_max = float(np.max(y))
    assert height_max > 0
    for row in range(segments.nrows):
        kind = segments.column("kind").values[row]
        x0 = segments.column("x").values[row]
        y0 = segments.column("y").values[row]
        x1 = segments.column("xend").values[row]
        y1 = segments.column("yend").values[row]
        node = int(segments.column("node").values[row])
        child = int(segments.column("child").values[row])
        if kind == "vertical":
            assert child >= 0
            expected = (x[child], y[child], x[child], y[node])
        else:
            assert kind == "connector"
            left, right = tree.ordered_children(node)
            expected = (x[left], y[node], x[right], y[node])
        for got, want, scale in zip(
            (x0, y0, x1, y1),
            expected,
            (width_pt, height_pt / height_max, width_pt, height_pt / height_max),
            strict=True,
        ):
            assert abs(got - want) * scale <= 0.1


def test_circular_leaf_angles_evenly_spaced_within_0_05_degree() -> None:
    tree = _tree(_load("ties")[0])
    n = tree.n_leaves
    nodes = tree_nodes(tree, projection="circular")
    order = tree.leaf_order()
    angles = nodes.column("angle").values[order]
    expected = 360.0 * (np.arange(n) + 0.5) / n
    np.testing.assert_allclose(angles, expected, atol=1e-12)
    assert np.all(np.diff(angles) == pytest.approx(360.0 / n, abs=0.05))


def test_circular_internal_angle_is_span_midpoint() -> None:
    tree = _tree(_load("monotone")[3])
    nodes = tree_nodes(tree, projection="circular")
    angle = nodes.column("angle").values
    n = tree.n_leaves
    lo = np.zeros(tree.n_nodes, dtype=np.float64)
    hi = np.zeros(tree.n_nodes, dtype=np.float64)
    lo[:n] = angle[:n]
    hi[:n] = angle[:n]
    for node in range(n, tree.n_nodes):
        left, right = tree.ordered_children(node)
        lo[node] = lo[left]
        hi[node] = hi[right]
        assert angle[node] == pytest.approx(0.5 * (lo[node] + hi[node]))
        assert lo[node] < hi[node]


def test_circular_nodes_lie_on_their_radius() -> None:
    tree = _tree(_load("monotone")[0])
    nodes = tree_nodes(tree, projection="circular")
    x = nodes.column("x").values
    y = nodes.column("y").values
    radii = nodes.column("radius").values
    np.testing.assert_allclose(np.hypot(x, y), radii, atol=1e-12)
    assert radii[tree.leaf_order()].tolist() == pytest.approx([1.0] * tree.n_leaves)
    assert float(np.max(radii)) <= 1.0 + 1e-12


def test_circular_arc_tessellation_within_0_15_pt() -> None:
    tree = _tree(_load("monotone")[2])
    result = circular(tree, radius_pt=200.0, max_chord_error_pt=0.15)
    segments = result.table
    radius_pt = 200.0
    chunks = 0
    for row in range(segments.nrows):
        if segments.column("kind").values[row] != "arc":
            continue
        chunks += 1
        span = abs(
            float(segments.column("angleend").values[row])
            - float(segments.column("angle").values[row])
        )
        sagitta = radius_pt * (1.0 - math.cos(math.radians(span) / 2.0))
        assert sagitta <= 0.15 + 1e-12
    assert chunks > tree.n_leaves - 1

    # 整个圆周的离散段数也要在合理范围（不靠无脑加密采样）。
    n = tree.n_leaves
    assert result.table.nrows < 3 * (n - 1) + 4096


def test_circular_rejects_bad_tessellation_parameters() -> None:
    tree = _tree(_load("monotone")[0])
    with pytest.raises(TreeError):
        circular(tree, radius_pt=0.1, max_chord_error_pt=0.15)
    with pytest.raises(TreeError):
        circular(tree, radius_pt=200.0, max_chord_error_pt=0.0)


def test_tree_layout_dispatches_on_projection_name() -> None:
    tree = _tree(_load("monotone")[0])
    n = tree.n_leaves
    assert tree_layout(tree, projection="rectangular").table.nrows == 3 * (n - 1)
    assert tree_layout(tree, projection="diagonal").table.nrows == 2 * (n - 1)
    assert tree_layout(tree, projection="circular").table.nrows > 2 * (n - 1)
    with pytest.raises(TreeError):
        tree_layout(tree, projection="spiral")  # type: ignore[arg-type]


def test_tree_layout_accepts_linkage_directly() -> None:
    case = _load("monotone")[0]
    linkage = _linkage_of(case)
    assert tree_layout(linkage).table.nrows == 3 * (int(case["n"]) - 1)
    assert tree_nodes(linkage, projection="circular").nrows == 2 * int(case["n"]) - 1


# ---------------------------------------------------------------------------
# 父子 / 高度表
# ---------------------------------------------------------------------------


def test_tree_from_edges_builds_same_leaf_order() -> None:
    # 手工层级：((a, b), (c, (d, e)))，后序编号与 hclust 的合并行号同构。
    tree = tree_from_edges(
        parent=["ab", "ab", "cde", "cde", "de", "de", "root", "root"],
        child=["a", "b", "c", "de", "d", "e", "ab", "cde"],
        height={"ab": 1.0, "de": 1.5, "cde": 2.0, "root": 3.0},
        labels={"a": "A", "b": "B", "c": "C", "d": "D", "e": "E"},
    )
    assert tree.n_leaves == 5
    assert tree.labels == ("A", "B", "C", "D", "E")
    # 叶 0/1 是 (a,b)，叶 3/4 是 (d,e)；root 的子节点是 ab(小) 与 cde(大)。
    assert tree.leaf_order().tolist() == [0, 1, 2, 3, 4]
    assert tree.height[tree.root] == 3.0
    np.testing.assert_array_equal(
        tree.height[: tree.n_leaves], np.zeros(tree.n_leaves, dtype=np.float64)
    )


def test_tree_from_edges_requires_binary_and_heights() -> None:
    with pytest.raises(TreeError):
        tree_from_edges(["root"], ["a"], {})
    with pytest.raises(TreeError):
        tree_from_edges(["root", "root"], ["a", "b"], {})
    with pytest.raises(TreeError):
        tree_from_edges(["a", "b"], ["b", "c"], {"a": 1.0, "b": 2.0})
    with pytest.raises(TreeError):
        tree_from_edges(["root", "root"], ["a", "a"], {"root": 1.0})


# ---------------------------------------------------------------------------
# 非法输入
# ---------------------------------------------------------------------------


def test_invalid_linkage_raises() -> None:
    with pytest.raises(TreeError):
        tree_from_linkage(np.zeros((3, 2)))
    with pytest.raises(TreeError):
        tree_from_linkage(np.asarray([[0, 1, 1.0], [2, 5, 2.0]]))  # 引用未来节点
    with pytest.raises(TreeError):
        tree_from_linkage(np.asarray([[0, 1, 1.0], [2, 2, 2.0]]))  # 自己合并自己
    with pytest.raises(TreeError):
        tree_from_linkage(np.asarray([[0.5, 1, 1.0]]))  # 非整数叶号


def test_invalid_hclust_merge_raises() -> None:
    with pytest.raises(TreeError):
        tree_from_hclust(np.asarray([[-1, 2]]), [1.0])  # 引用未来合并行
    with pytest.raises(TreeError):
        tree_from_hclust(np.asarray([[-1, 0]]), [1.0])  # 0 不是合法 R 编号
    with pytest.raises(TreeError):
        tree_from_hclust(np.asarray([[-1, -1]]), [1.0])  # 同一节点合并两次
    with pytest.raises(TreeError):
        tree_from_hclust(np.asarray([[-1, -2]]), [1.0, 2.0])  # height 长度不对


# ---------------------------------------------------------------------------
# 确定性
# ---------------------------------------------------------------------------


def _digest(result: LayoutResult) -> str:
    """段表 + 叶序 + bounds 的 sha256（共享骨架不带 digest，测试里自己算）。"""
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


def test_digest_is_stable_within_process() -> None:
    case = _load("monotone")[1]
    first = tree_projections(_tree(case))
    second = tree_projections(_tree(case))
    for name in first:
        assert _digest(first[name]) == _digest(second[name])
    assert len({_digest(result) for result in first.values()}) == 3


def test_digest_is_stable_across_processes() -> None:
    """不同 PYTHONHASHSEED 的两次进程构建，sha256 逐位相同。"""
    case_name = "monotone_n12_average"
    digests = [_digest_in_subprocess(case_name, seed) for seed in ("0", "12345")]
    assert digests[0] == digests[1]
    assert all(len(part) == 64 for part in digests[0].split("|"))


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _digest_in_subprocess(case_name: str, seed: str) -> str:
    code = f"""
import hashlib
import json
from pathlib import Path
import numpy as np
from ggcore.layout.tree import tree_from_hclust, tree_projections


def _digest(result):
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


fixtures = Path({str(FIXTURES)!r})
payload = json.loads((fixtures / "tree_hclust_monotone.json").read_text(encoding="utf-8"))
case = next(case for case in payload["cases"] if case["name"] == {case_name!r})
tree = tree_from_hclust(np.asarray(case["merge"]), np.asarray(case["height"]))
print("|".join(_digest(result) for result in tree_projections(tree).values()))
"""
    env = {
        **os.environ,
        "PYTHONHASHSEED": seed,
        "PYTHONPATH": str(_repo_root() / "src"),
    }
    completed = subprocess.run(
        [sys.executable, "-c", code],
        check=True,
        capture_output=True,
        text=True,
        env=env,
        cwd=_repo_root(),
    )
    return completed.stdout.strip()
