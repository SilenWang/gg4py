"""B3-VORONOI（SIL-1226）：Bowyer–Watson Delaunay + 无权 Voronoi + Lloyd 的几何契约。

计划 §6.5 的验收只有三条硬约束：**单元凸、单元面积和 = 父区域、种子点落在自己
的单元里**；无权版本不承诺单元面积与 ``value`` 成正比（那要加权 Voronoi，见
``docs/notes/layout.md`` §12.4）。退化输入（重合 / 共线 / n < 4 / 单父区域）必须
显式处理，扰动用固定种子，不能让 Delaunay 抛异常。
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

from ggcore.data import Column, ColumnTable
from ggcore.layout.voronoi import (
    DEFAULT_LLOYD_ROUNDS,
    VoronoiError,
    delaunay,
    lloyd_relax,
    voronoi_cells,
    voronoi_treemap,
)

UNIT = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]], dtype=np.float64)
ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# 几何断言工具
# ---------------------------------------------------------------------------


def _area(polygon: np.ndarray) -> float:
    x = polygon[:, 0]
    y = polygon[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def _convex(polygon: np.ndarray) -> bool:
    for index in range(polygon.shape[0]):
        a = polygon[index]
        b = polygon[(index + 1) % polygon.shape[0]]
        c = polygon[(index + 2) % polygon.shape[0]]
        cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        if cross < -1e-12:
            return False
    return True


def _inside(polygon: np.ndarray, point: np.ndarray) -> bool:
    for index in range(polygon.shape[0]):
        a = polygon[index]
        b = polygon[(index + 1) % polygon.shape[0]]
        cross = (b[0] - a[0]) * (point[1] - a[1]) - (b[1] - a[1]) * (point[0] - a[0])
        if cross < -1e-12:
            return False
    return True


def _table(**columns: object) -> ColumnTable:
    pairs = []
    for name, values in columns.items():
        array = np.asarray(values)
        if array.dtype.kind in ("U", "S", "O"):
            pairs.append((name, Column("str", array.astype(str))))
        else:
            pairs.append((name, Column("float", array.astype(np.float64))))
    return ColumnTable(pairs)


def _polygons(table: ColumnTable) -> dict[str, np.ndarray]:
    groups = table.column("group").values.tolist()
    xs = table.column("x").values
    ys = table.column("y").values
    polygons: dict[str, list[list[float]]] = {}
    for group, x, y in zip(groups, xs, ys, strict=True):
        polygons.setdefault(group, []).append([float(x), float(y)])
    return {group: np.asarray(points) for group, points in polygons.items()}


def _sha256(*arrays: np.ndarray) -> str:
    digest = hashlib.sha256()
    for array in arrays:
        digest.update(np.ascontiguousarray(array).tobytes())
    return digest.hexdigest()


# ---------------------------------------------------------------------------
# Bowyer–Watson Delaunay
# ---------------------------------------------------------------------------


def test_delaunay_square_two_triangles() -> None:
    triangles = delaunay(UNIT)
    assert triangles.shape == (2, 3)
    # 每个三角形都逆时针，且有向面积和 = 单位正方形。
    total = 0.0
    for a, b, c in triangles:
        pa, pb, pc = UNIT[a], UNIT[b], UNIT[c]
        cross = (pb[0] - pa[0]) * (pc[1] - pa[1]) - (pb[1] - pa[1]) * (pc[0] - pa[0])
        assert cross > 0.0
        total += 0.5 * cross
    assert total == pytest.approx(1.0, abs=1e-12)


def test_delaunay_interior_point_covers_square() -> None:
    points = np.vstack([UNIT, [[0.5, 0.5]]])
    triangles = delaunay(points)
    assert triangles.shape[0] == 4
    assert {int(index) for triangle in triangles for index in triangle} == set(range(5))
    total = 0.0
    for a, b, c in triangles:
        pa, pb, pc = points[a], points[b], points[c]
        cross = (pb[0] - pa[0]) * (pc[1] - pa[1]) - (pb[1] - pa[1]) * (pc[0] - pa[0])
        total += 0.5 * cross
    assert total == pytest.approx(1.0, abs=1e-12)


def test_delaunay_rejects_degenerate_inputs() -> None:
    with pytest.raises(VoronoiError):
        delaunay(np.array([[0.0, 0.0], [1.0, 0.0]]))
    with pytest.raises(VoronoiError):
        delaunay(np.array([[0.0, 0.0], [0.5, 0.5], [1.0, 1.0], [2.0, 2.0]]))
    with pytest.raises(VoronoiError):
        delaunay(np.array([[0.0, 0.0], [1.0, np.nan], [1.0, 1.0]]))


# ---------------------------------------------------------------------------
# 单元：解析解与不变量
# ---------------------------------------------------------------------------


def test_two_sites_split_at_bisector() -> None:
    result = voronoi_cells(np.array([[0.25, 0.5], [0.75, 0.5]]))
    assert result.fallback is False
    assert result.perturbed is False
    np.testing.assert_allclose(result.areas, [0.5, 0.5], atol=1e-12)
    np.testing.assert_allclose(sorted(set(result.cells[0][:, 0])), [0.0, 0.5])
    np.testing.assert_allclose(sorted(set(result.cells[1][:, 0])), [0.5, 1.0])


def test_single_seed_returns_parent() -> None:
    result = voronoi_cells(np.array([[0.5, 0.5]]))
    assert len(result.cells) == 1
    assert _area(result.cells[0]) == pytest.approx(1.0, abs=1e-12)
    assert result.cells[0].shape[0] == 4
    assert _convex(result.cells[0])
    assert _inside(result.cells[0], result.seeds[0])


@pytest.mark.parametrize("count", [1, 2, 3])
def test_n_less_than_four_handles_collinear_without_delaunay(count: int) -> None:
    # n < 4 不跑 Delaunay：共线种子的 Voronoi 条带也是精确定义的。
    points = np.column_stack([np.linspace(0.1, 0.9, count), np.full(count, 0.5)])
    result = voronoi_cells(points)
    assert result.fallback is False
    assert sum(_area(cell) for cell in result.cells) == pytest.approx(_area(UNIT), abs=1e-12)
    for cell, seed in zip(result.cells, result.seeds, strict=True):
        assert _convex(cell)
        assert _inside(cell, seed)


def test_random_seeds_partition_parent() -> None:
    rng = np.random.default_rng(11)
    points = rng.uniform(0.02, 0.98, size=(14, 2))
    result = voronoi_cells(points)
    assert result.fallback is False
    assert _area(result.boundary) == pytest.approx(1.0, abs=1e-12)
    assert result.areas.sum() == pytest.approx(1.0, abs=1e-12)
    assert result.areas.sum() == pytest.approx(_area(result.boundary), abs=1e-12)
    for cell, seed in zip(result.cells, result.seeds, strict=True):
        assert cell.shape[0] >= 3
        assert _convex(cell)
        assert _inside(cell, seed)
        assert np.all(cell[:, 0] >= -1e-12) and np.all(cell[:, 0] <= 1.0 + 1e-12)
        assert np.all(cell[:, 1] >= -1e-12) and np.all(cell[:, 1] <= 1.0 + 1e-12)


def test_delaunay_neighbours_match_all_pairs_clipping() -> None:
    from ggcore.layout.voronoi import _cell_by_clipping

    rng = np.random.default_rng(3)
    points = rng.uniform(0.05, 0.95, size=(10, 2))
    result = voronoi_cells(points)
    everyone = tuple(tuple(other for other in range(10) if other != index) for index in range(10))
    for index, cell in enumerate(result.cells):
        expected = _cell_by_clipping(index, result.seeds, result.boundary, everyone[index])
        assert _area(cell) == pytest.approx(_area(expected), abs=1e-12)


def test_deterministic_bytes_same_input() -> None:
    rng = np.random.default_rng(5)
    points = rng.uniform(0.05, 0.95, size=(9, 2))
    first = voronoi_cells(points, seed=7)
    second = voronoi_cells(points, seed=7)
    assert _sha256(first.seeds, first.areas) == _sha256(second.seeds, second.areas)
    for left, right in zip(first.cells, second.cells, strict=True):
        assert _sha256(left) == _sha256(right)


def test_rejects_invalid_seeds() -> None:
    with pytest.raises(VoronoiError):
        voronoi_cells(np.empty((0, 2)))
    with pytest.raises(VoronoiError):
        voronoi_cells(np.array([[0.5, np.nan]]))
    with pytest.raises(VoronoiError):
        voronoi_cells(np.array([[1.5, 0.5]]))
    with pytest.raises(VoronoiError):
        voronoi_cells(np.array([0.5, 0.5]))


# ---------------------------------------------------------------------------
# 退化输入：重合 / 共线 / 单父区域（固定种子扰动）
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("count", [2, 3, 4, 6, 9])
def test_coincident_seeds_are_perturbed_deterministically(count: int) -> None:
    points = np.tile(np.array([0.5, 0.5]), (count, 1))
    result = voronoi_cells(points, seed=0)
    assert result.perturbed is True
    assert result.duplicate_count == count - 1
    assert result.areas.sum() == pytest.approx(1.0, abs=1e-12)
    for cell, seed in zip(result.cells, result.seeds, strict=True):
        assert _convex(cell)
        assert _inside(cell, seed)
    again = voronoi_cells(points, seed=0)
    assert _sha256(result.seeds) == _sha256(again.seeds)
    other = voronoi_cells(points, seed=1)
    assert _sha256(result.seeds) != _sha256(other.seeds)


@pytest.mark.parametrize("count", [4, 6, 12])
def test_collinear_seeds_are_perturbed_with_fixed_seed(count: int) -> None:
    axis = np.linspace(0.05, 0.95, count)
    points = np.column_stack([axis, np.full(count, 0.5)])
    result = voronoi_cells(points, seed=2)
    assert result.collinear is True
    assert result.perturbed is True
    assert result.jitter > 0.0
    assert result.areas.sum() == pytest.approx(1.0, abs=1e-12)
    for cell, seed in zip(result.cells, result.seeds, strict=True):
        assert _convex(cell)
        assert _inside(cell, seed)
    again = voronoi_cells(points, seed=2)
    assert _sha256(result.seeds, result.areas) == _sha256(again.seeds, again.areas)


def test_coincident_on_parent_boundary_pulled_inside() -> None:
    points = np.tile(np.array([0.0, 0.0]), (5, 1))
    result = voronoi_cells(points, seed=4)
    assert result.perturbed is True
    assert result.areas.sum() == pytest.approx(1.0, abs=1e-12)
    for cell, seed in zip(result.cells, result.seeds, strict=True):
        assert _convex(cell)
        assert _inside(cell, seed)


# ---------------------------------------------------------------------------
# Lloyd 松弛
# ---------------------------------------------------------------------------


def test_lloyd_makes_areas_more_equal_and_stays_valid() -> None:
    rng = np.random.default_rng(9)
    points = rng.uniform(0.30, 0.70, size=(8, 2))
    before = voronoi_cells(points)
    relaxed = lloyd_relax(points, rounds=DEFAULT_LLOYD_ROUNDS)
    assert relaxed.areas.sum() == pytest.approx(1.0, abs=1e-12)
    before_spread = float(before.areas.max() / before.areas.min())
    after_spread = float(relaxed.areas.max() / relaxed.areas.min())
    assert after_spread < before_spread
    assert after_spread < 1.30
    for cell, seed in zip(relaxed.cells, relaxed.seeds, strict=True):
        assert _convex(cell)
        assert _inside(cell, seed)


def test_lloyd_zero_rounds_matches_voronoi() -> None:
    rng = np.random.default_rng(1)
    points = rng.uniform(0.1, 0.9, size=(6, 2))
    relaxed = lloyd_relax(points, rounds=0)
    direct = voronoi_cells(points)
    np.testing.assert_allclose(relaxed.seeds, direct.seeds)
    np.testing.assert_allclose(relaxed.areas, direct.areas)


# ---------------------------------------------------------------------------
# 层级树图
# ---------------------------------------------------------------------------

HIERARCHY = {
    "region": [
        "Asia",
        "Asia",
        "Asia",
        "Europe",
        "Europe",
        "Europe",
        "Europe",
        "America",
        "America",
    ],
    "country": ["China", "India", "Japan", "UK", "France", "Germany", "Italy", "US", "Brazil"],
    "cases": [30.0, 20.0, 10.0, 12.0, 10.0, 9.0, 7.0, 25.0, 8.0],
}


def test_treemap_two_levels_area_and_containment() -> None:
    data = _table(**HIERARCHY)
    result = voronoi_treemap(data, "cases", levels=("region", "country"))
    assert result.kind == "voronoi"
    assert result.meta["n_leaves"] == 9
    assert result.meta["n_groups"] == 3
    assert result.meta["area_error"] <= 1e-12

    regions = result.regions
    area_sum = float(regions.column("area").values.sum())
    assert area_sum == pytest.approx(1.0, abs=1e-12)

    leaves = _polygons(result.table)
    parent_table = result.layer("parents")
    parent_polygons: dict[str, np.ndarray] = {}
    parent_x = parent_table.column("x").values
    parent_y = parent_table.column("y").values
    parent_group = parent_table.column("group").values.tolist()
    parent_path = parent_table.column("path").values.tolist()
    for group in dict.fromkeys(parent_group):
        indices = [index for index, name in enumerate(parent_group) if name == group]
        parent_polygons[parent_path[indices[0]]] = np.array(
            [[parent_x[index], parent_y[index]] for index in indices], dtype=np.float64
        )
    parent_area: dict[str, float] = {}
    for path, area in zip(
        result.layer("parents").column("path").values,
        result.layer("parents").column("area").values,
        strict=True,
    ):
        parent_area[path] = float(area)
    children_area: dict[str, float] = {}
    for _path, parent, area in zip(
        regions.column("path").values,
        regions.column("parent").values,
        regions.column("area").values,
        strict=True,
    ):
        children_area[parent] = children_area.get(parent, 0.0) + float(area)
    for path, total in parent_area.items():
        assert children_area[path] == pytest.approx(total, abs=1e-12)

    by_path = dict(zip(regions.column("path").values, regions.column("area").values, strict=True))
    for group, polygon in leaves.items():
        assert _convex(polygon)
        path = result.table.column("path").values[
            result.table.column("group").values.tolist().index(group)
        ]
        assert _area(polygon) == pytest.approx(float(by_path[path]), abs=1e-12)
        parent = path.rsplit("/", 1)[0]
        for point in polygon:
            assert _inside(parent_polygons[parent], point)


def test_treemap_flat_one_row_per_leaf() -> None:
    data = _table(label=["a", "b", "c", "d"], value=[4.0, 3.0, 2.0, 1.0])
    result = voronoi_treemap(data, "value")
    assert result.meta["n_leaves"] == 4
    assert result.meta["n_groups"] == 0
    assert result.layer("parents").nrows == 0
    assert result.order == (0, 1, 2, 3)
    assert result.regions.column("label").values.tolist() == ["0", "1", "2", "3"]
    assert result.layer("labels").nrows == 4
    assert result.regions.column("area").values.sum() == pytest.approx(1.0, abs=1e-12)


def test_treemap_single_row_is_single_parent_region() -> None:
    data = _table(value=[7.0])
    result = voronoi_treemap(data, "value", levels=())
    assert result.meta["n_leaves"] == 1
    polygon = _polygons(result.table)["v0"]
    assert polygon.shape[0] == 4
    np.testing.assert_allclose(polygon, UNIT, atol=1e-12)
    assert result.regions.column("area").values.tolist() == [1.0]
    assert result.layer("labels").nrows == 1


def test_treemap_drops_nonpositive_and_missing_rows() -> None:
    data = _table(
        group=["a", "a", "b", "b"],
        value=[3.0, 0.0, -1.0, np.nan],
    )
    result = voronoi_treemap(data, "value", levels=("group",))
    assert result.meta["dropped_rows"] == 3
    assert result.meta["n_leaves"] == 1
    assert result.meta["n_groups"] == 0
    assert result.regions.column("area").values.sum() == pytest.approx(1.0, abs=1e-12)


def test_treemap_labels_column_and_order() -> None:
    data = _table(
        region=["R1", "R2", "R1"],
        item=["i1", "i2", "i3"],
        value=[5.0, 2.0, 3.0],
        name=["one", "two", "three"],
    )
    result = voronoi_treemap(data, "value", levels=("region",), labels="name")
    assert result.regions.column("label").values.tolist() == ["one", "two"]
    assert result.order == (0, 1)
    assert result.meta["levels"] == ["region"]


def test_treemap_deterministic_across_processes() -> None:
    code = (
        "import hashlib, numpy as np;"
        "from ggcore.data import Column, ColumnTable;"
        "from ggcore.layout.voronoi import voronoi_treemap;"
        "t=ColumnTable([('region',Column('str',np.array(['a','a','b','b']))),"
        "('item',Column('str',np.array(['a1','a2','b1','b2']))),"
        "('value',Column('float',np.array([3.,1.,2.,2.])))]);"
        "r=voronoi_treemap(t,'value',levels=('region','item'));"
        "print(hashlib.sha256(r.table.column('x').values.tobytes()).hexdigest())"
    )
    environment = dict(os.environ)
    environment["PYTHONPATH"] = str(ROOT / "src")
    digest = subprocess.run(
        [sys.executable, "-c", code],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    data = _table(
        region=["a", "a", "b", "b"],
        item=["a1", "a2", "b1", "b2"],
        value=[3.0, 1.0, 2.0, 2.0],
    )
    result = voronoi_treemap(data, "value", levels=("region", "item"))
    assert digest == _sha256(result.table.column("x").values)


def test_treemap_rejects_bad_columns() -> None:
    data = _table(value=[1.0])
    with pytest.raises(VoronoiError):
        voronoi_treemap(data, "value", levels=("missing",))
    with pytest.raises(VoronoiError):
        voronoi_treemap(data, "missing")
    with pytest.raises(VoronoiError):
        voronoi_treemap(_table(value=[0.0]), "value")
    with pytest.raises(VoronoiError):
        voronoi_treemap(_table(value=["x"]), "value")
    with pytest.raises(VoronoiError):
        voronoi_treemap(_table(value=[1.0]), "value", levels=("value", "value"))


def test_treemap_rejects_bad_bounds() -> None:
    data = _table(value=[1.0])
    with pytest.raises(VoronoiError):
        voronoi_treemap(data, "value", xlim=(1.0, 1.0))
    with pytest.raises(VoronoiError):
        voronoi_treemap(data, "value", ylim=(0.0, math.inf))
