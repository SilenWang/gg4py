"""SIL-1218 · B2-PACK：圆装箱布局的几何 / 确定性 / 层级单测。

口径见 `docs/notes/layout.md` §PACK：半径 ∝ √value、包含于根圆、非祖先关系的
圆两两不重叠（交叠面积 ≤ 1e-6）、跨进程两次构建 sha256 相同。性能门槛不在这里，
在 `benchmarks/test_layout_pack.py`（`pixi run bench:layout-pack`）。
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from ggcore.layout.pack import PackNode, pack_circles, pack_hierarchy, relax_overlaps

ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# 几何工具
# ---------------------------------------------------------------------------


def lens_area(r1: float, r2: float, distance: float) -> float:
    """两圆交叠的透镜面积（相离 / 内含都按 0 / 小圆面积处理）。"""
    if distance >= r1 + r2:
        return 0.0
    if distance <= abs(r1 - r2):
        return float(np.pi * min(r1, r2) ** 2)
    c1 = np.clip((distance**2 + r1**2 - r2**2) / (2.0 * distance * r1), -1.0, 1.0)
    c2 = np.clip((distance**2 + r2**2 - r1**2) / (2.0 * distance * r2), -1.0, 1.0)
    product = (
        (r1 + r2 - distance) * (distance + r1 - r2) * (distance - r1 + r2) * (distance + r1 + r2)
    )
    return float(
        r1 * r1 * np.arccos(c1) + r2 * r2 * np.arccos(c2) - 0.5 * np.sqrt(max(product, 0.0))
    )


def max_extent(result) -> float:
    return float(np.max(np.hypot(result.x, result.y) + result.r))


def ancestors(result, index: int) -> set[int]:
    found: set[int] = set()
    parent = int(result.parent[index])
    while parent >= 0:
        found.add(parent)
        parent = int(result.parent[parent])
    return found


def max_overlap_area(result) -> float:
    """非祖先关系的圆之间的最大交叠面积（层级布局里父圆按设计包住子圆）。"""
    worst = 0.0
    n = result.n
    lineage = [ancestors(result, i) for i in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            if i in lineage[j] or j in lineage[i]:
                continue
            distance = float(np.hypot(result.x[i] - result.x[j], result.y[i] - result.y[j]))
            worst = max(worst, lens_area(float(result.r[i]), float(result.r[j]), distance))
    return worst


def digest(result) -> str:
    return hashlib.sha256(result.x.tobytes() + result.y.tobytes() + result.r.tobytes()).hexdigest()


VALUES = [40.0, 35.0, 30.0, 28.0, 26.0, 24.0, 22.0, 20.0, 18.0, 16.0, 14.0, 12.0]


# ---------------------------------------------------------------------------
# 单层：半径比 / 包含 / 不重叠 / 顺序
# ---------------------------------------------------------------------------


def test_flat_geometry_contract() -> None:
    result = pack_circles(VALUES)

    assert result.n == len(VALUES)
    assert max_extent(result) == pytest.approx(1.0, abs=1e-12)
    assert max_overlap_area(result) <= 1e-6

    expected = np.sqrt(np.asarray(VALUES) / VALUES[0])
    np.testing.assert_allclose(result.r / result.r[0], expected, rtol=1e-12, atol=0.0)


def test_radius_ratio_is_sqrt_of_value() -> None:
    values = np.array([4.0, 1.0, 9.0, 16.0, 2.25, 0.25])
    result = pack_circles(values)
    expected = np.sqrt(values)
    np.testing.assert_allclose(result.r / result.r[0], expected / expected[0], rtol=1e-12)


def test_result_follows_input_order() -> None:
    values = [1.0, 100.0, 25.0, 4.0, 64.0]
    result = pack_circles(values)
    expected = np.sqrt(np.asarray(values))
    np.testing.assert_allclose(result.r / result.r[0], expected / expected[0], rtol=1e-12)
    assert result.label == ("",) * len(values)


def test_labels_are_kept_in_input_order() -> None:
    labels = [f"c{index}" for index in range(6)]
    result = pack_circles([6.0, 5.0, 4.0, 3.0, 2.0, 1.0], labels=labels)
    # 数组本身按输入顺序，标签跟着输入走。
    assert result.label == tuple(labels)
    # 表按放置顺序（`LayoutResult` 的契约）：`order` 是「放置行 → 输入下标」。
    table = result.to_column_table()
    assert table.names == ("x", "y", "r", "value", "depth", "parent", "label")
    placement = list(result.order)
    assert result.r[placement[0]] == result.r.max()
    np.testing.assert_array_equal(
        table.column("label").values, np.asarray(labels, dtype=str)[placement]
    )
    np.testing.assert_array_equal(table.column("x").values, result.x[placement])
    np.testing.assert_array_equal(
        table.column("value").values, np.asarray([6.0, 5.0, 4.0, 3.0, 2.0, 1.0])[placement]
    )


def test_equal_values_are_deterministic_even_with_ties() -> None:
    values = [5.0] * 9 + [3.0] * 4 + [1.0] * 3
    first = pack_circles(values)
    second = pack_circles(values)
    assert digest(first) == digest(second)
    assert max_overlap_area(first) <= 1e-6


def test_larger_values_get_larger_radii() -> None:
    result = pack_circles(VALUES)
    order = np.argsort(VALUES)
    assert np.all(np.diff(result.r[order]) >= 0.0)


def test_many_circles_stay_disjoint() -> None:
    rng = np.random.default_rng(1218)
    values = rng.lognormal(mean=0.5, sigma=0.8, size=300)
    result = pack_circles(values)
    assert max_extent(result) <= 1.0 + 1e-12
    assert max_overlap_area(result) <= 1e-6


# ---------------------------------------------------------------------------
# 跨进程确定性：真起两个子进程
# ---------------------------------------------------------------------------

_SUBPROCESS_SCRIPT = """
import hashlib
import numpy as np
from ggcore.layout.pack import pack_circles

values = np.array(
    [40, 35, 30, 28, 26, 24, 22, 20, 18, 16, 14, 12, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1],
    dtype=np.float64,
)
result = pack_circles(values)
print(hashlib.sha256(result.x.tobytes() + result.y.tobytes() + result.r.tobytes()).hexdigest())
"""


def _run_in_subprocess(script: str) -> str:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "src") + os.pathsep + env.get("PYTHONPATH", "")
    # 每个调用都是独立进程：不让 -B / 缓存影响「两次构建」的口径。
    completed = subprocess.run(
        [sys.executable, "-c", script],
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

    result = pack_circles(
        [40, 35, 30, 28, 26, 24, 22, 20, 18, 16, 14, 12, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1]
    )
    assert first == second == digest(result)
    assert len(first) == 64


def test_cross_process_sha256_changes_with_input() -> None:
    script = _SUBPROCESS_SCRIPT.replace("[40, 35,", "[41, 35,")
    assert _run_in_subprocess(script) != _run_in_subprocess(_SUBPROCESS_SCRIPT)


# ---------------------------------------------------------------------------
# 层级
# ---------------------------------------------------------------------------

TREE = [
    PackNode(
        label="g1",
        children=(
            PackNode(9.0, "a"),
            PackNode(4.0, "b"),
            PackNode(1.0, "c"),
            PackNode(12.0, "d"),
        ),
    ),
    PackNode(
        label="g2",
        children=(PackNode(16.0, "e"), PackNode(2.0, "f"), PackNode(6.25, "g")),
    ),
    PackNode(label="g3", children=(PackNode(3.0, "h"),)),
]


def test_hierarchy_shape_and_parents() -> None:
    result = pack_hierarchy(TREE, padding=0.04)
    assert result.n == 3 + 4 + 3 + 1
    # DFS 顺序：组 → 它的子节点 → 下一个组。
    assert result.depth.tolist() == [0, 1, 1, 1, 1, 0, 1, 1, 1, 0, 1]
    assert result.parent[0] == -1 and result.parent[5] == -1 and result.parent[9] == -1
    assert result.parent[1:5].tolist() == [0, 0, 0, 0]
    assert result.parent[6:9].tolist() == [5, 5, 5]
    assert result.parent[10] == 9


def test_hierarchy_children_are_contained() -> None:
    result = pack_hierarchy(TREE, padding=0.04)
    for index in range(result.n):
        parent = int(result.parent[index])
        if parent < 0:
            continue
        distance = float(
            np.hypot(result.x[index] - result.x[parent], result.y[index] - result.y[parent])
        )
        assert distance + float(result.r[index]) <= float(result.r[parent]) + 1e-12


def test_hierarchy_leaves_keep_global_radius_ratio() -> None:
    result = pack_hierarchy(TREE, padding=0.04)
    internal = set(int(value) for value in result.parent if value >= 0)
    leaves = [index for index in range(result.n) if index not in internal]
    ratios = result.r[leaves] / np.sqrt(result.value[leaves])
    np.testing.assert_allclose(ratios, ratios[0], rtol=1e-12)


def test_hierarchy_non_ancestors_do_not_overlap() -> None:
    result = pack_hierarchy(TREE, padding=0.04)
    assert max_overlap_area(result) <= 1e-6
    assert max_extent(result) == pytest.approx(1.0, abs=1e-12)


def test_hierarchy_custom_root_radius() -> None:
    result = pack_hierarchy(TREE, root_radius=3.5)
    assert max_extent(result) == pytest.approx(3.5, abs=1e-12)


def test_hierarchy_is_deterministic() -> None:
    assert pack_hierarchy(TREE).x.tobytes() == pack_hierarchy(TREE).x.tobytes()


# ---------------------------------------------------------------------------
# 边界与错误输入
# ---------------------------------------------------------------------------


def test_single_and_empty() -> None:
    single = pack_circles([7.0], root_radius=2.0)
    assert single.n == 1
    assert single.x.tolist() == [0.0] and single.y.tolist() == [0.0]
    assert single.r.tolist() == [2.0]

    empty = pack_circles([])
    assert empty.n == 0
    assert empty.root_radius == 1.0
    assert empty.to_column_table().nrows == 0

    assert pack_hierarchy([]).n == 0


def test_two_and_three_circles() -> None:
    two = pack_circles([4.0, 1.0])
    assert two.n == 2
    distance = float(np.hypot(two.x[0] - two.x[1], two.y[0] - two.y[1]))
    assert distance == pytest.approx(two.r[0] + two.r[1], abs=1e-12)
    assert max_extent(two) <= 1.0 + 1e-12

    three = pack_circles([1.0, 1.0, 1.0])
    assert max_overlap_area(three) <= 1e-6
    np.testing.assert_allclose(three.r, three.r[0], rtol=1e-15)


@pytest.mark.parametrize(
    "values",
    [[0.0, 1.0], [-1.0], [np.nan], [np.inf], [[1.0, 2.0]]],
)
def test_invalid_values_raise(values) -> None:
    with pytest.raises(ValueError):
        pack_circles(values)


def test_invalid_arguments_raise() -> None:
    with pytest.raises(ValueError):
        pack_circles([1.0, 2.0], labels=["only-one"])
    with pytest.raises(ValueError):
        pack_circles([1.0], root_radius=0.0)
    with pytest.raises(ValueError):
        pack_hierarchy([PackNode(1.0)], padding=-0.1)
    with pytest.raises(ValueError):
        pack_hierarchy([PackNode(0.0, "bad")])


# ---------------------------------------------------------------------------
# 松弛
# ---------------------------------------------------------------------------


def test_relax_overlaps_separates_penetrating_pair() -> None:
    pos = np.array([[0.0, 0.0], [1.0, 0.0]])
    radii = np.array([1.0, 1.0])
    relaxed = relax_overlaps(pos, radii, rounds=8)
    distance = float(np.hypot(relaxed[0, 0] - relaxed[1, 0], relaxed[0, 1] - relaxed[1, 1]))
    assert distance >= 2.0 - 1e-9
    # 各退一半：中点不动（初态中点是 0.5）。
    assert (relaxed[0, 0] + relaxed[1, 0]) / 2.0 == pytest.approx(0.5)


def test_relax_overlaps_is_deterministic_and_noop_when_clear() -> None:
    pos = np.array([[0.0, 0.0], [3.0, 0.0], [0.0, 3.0]])
    radii = np.array([1.0, 1.0, 1.0])
    relaxed = relax_overlaps(pos, radii, rounds=8)
    np.testing.assert_array_equal(relaxed, pos)

    overlapping = np.array([[0.0, 0.0], [1.0, 0.2], [1.2, 1.4]])
    first = relax_overlaps(overlapping, radii, rounds=12)
    second = relax_overlaps(overlapping, radii, rounds=12)
    np.testing.assert_array_equal(first, second)
