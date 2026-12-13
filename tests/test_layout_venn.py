"""集合交集布局（`ggcore.layout.venn`）的契约：计数 / 面积 / 确定性 / 退化输入。

口径（`docs/notes/layout.md`）：

- 区域标签集合与计数**完全一致**——用独立的集合成员统计对拍，不信任布局代码；
- 2 / 3 集合解析解：圆心距 ≤ 0.5 pt、半径 ≤ 0.5 pt（把布局按 288 pt 宽换算）；
- 区域面积误差 ≤ 1%（数值积分口径，见 ``max_region_error``）；
- 4 集合椭圆：固定初值 + 固定迭代顺序，跨进程 sha256 一致；
- UpSet 柱高与交集频次**严格相等**（逐位比较，不是 allclose）。

计划的 T2 口径（r-VennDiagram / r-UpSetR）两个包已解进 `refs-ext-layout-venn` /
`-upset`，但它们的几何不是面积比例（UpSetR 自己的柱位、VennDiagram 的 Euler
近似），像素参考不可比（`docs/notes/layout.md` §5.8），R 数值腿只作 T3 补证，
所以仍按 T3——几何夹具 + 面积 / 计数断言 + 双渲染器门槛，
参考图口径与后续打开方式写在 `docs/notes/layout.md`。
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path

import numpy as np
import pytest

from ggcore.layout import LayoutResult, column_table, tessellate
from ggcore.layout.venn import (
    VENN_MAX_SETS,
    VennError,
    chow_ruskey_layout,
    flower_layout,
    upset_layout,
    venn_layout,
)

PAGE_WIDTH_PT = 288.0


# ---------------------------------------------------------------------------
# 夹具：独立数值积分 + 按区域铺元素
# ---------------------------------------------------------------------------


def _integrate(
    shapes: Iterable[tuple[float, float, float, float, float]],
    half: float,
    grid: int = 1200,
) -> np.ndarray:
    """在 ``[-half, half]²`` 上网格积分，返回按位掩码的区域面积（第 0 项置 0）。"""
    specs = list(shapes)
    axis = np.linspace(-half, half, grid, dtype=np.float64)
    x, y = np.meshgrid(axis, axis)
    flat_x = x.ravel()
    flat_y = y.ravel()
    codes = np.zeros(flat_x.size, dtype=np.int32)
    for index, (cx, cy, a, b, theta) in enumerate(specs):
        cos, sin = math.cos(theta), math.sin(theta)
        u = ((flat_x - cx) * cos + (flat_y - cy) * sin) / a
        v = (-(flat_x - cx) * sin + (flat_y - cy) * cos) / b
        codes |= (u * u + v * v <= 1.0).astype(np.int32) << index
    step = 2.0 * half / (grid - 1)
    areas = np.bincount(codes, minlength=1 << len(specs)).astype(np.float64) * step * step
    areas[0] = 0.0
    return areas


def _counts_from(shapes, half, total: int, grid: int = 1200) -> np.ndarray:
    """把一组真实几何的面积分布取整成计数（模拟「元素集合」的整数输入）。"""
    areas = _integrate(shapes, half, grid)
    counts = np.round(areas / areas.sum() * total).astype(np.int64)
    counts[0] = 0
    return counts


def _sets_from_counts(
    names: tuple[str, ...], counts: np.ndarray, prefix: str = "e"
) -> dict[str, list[str]]:
    members: dict[str, list[str]] = {name: [] for name in names}
    for mask, count in enumerate(counts):
        for index in range(int(count)):
            item = f"{prefix}{mask}-{index}"
            for bit, name in enumerate(names):
                if mask >> bit & 1:
                    members[name].append(item)
    return members


def _brute_counts(members: dict[str, list[str]]) -> dict[str, int]:
    """独立统计：元素 → 成员掩码 → ``"A&B"`` 计数。"""
    names = list(members)
    codes: dict[str, int] = {}
    for bit, name in enumerate(names):
        for item in members[name]:
            codes[item] = codes.get(item, 0) | (1 << bit)
    out: dict[str, int] = {}
    for code in codes.values():
        label = "&".join(names[bit] for bit in range(len(names)) if code >> bit & 1)
        out[label] = out.get(label, 0) + 1
    return out


def _region_counts(result: LayoutResult) -> dict[str, int]:
    return dict(
        zip(
            result.regions.column("label").values.tolist(),
            result.regions.column("count").values.tolist(),
            strict=True,
        )
    )


def _shapes(result: LayoutResult) -> np.ndarray:
    table = result.layer("shapes")
    return np.column_stack([table.column(name).values for name in ("x", "y", "a", "b", "theta")])


def _pt_per_unit(result: LayoutResult) -> float:
    width = 2.0 * float(result.meta["half"])
    return PAGE_WIDTH_PT / width


def _distances(shapes: np.ndarray) -> np.ndarray:
    n = shapes.shape[0]
    return np.array(
        [math.dist(shapes[i, :2], shapes[j, :2]) for i in range(n) for j in range(i + 1, n)]
    )


def _truth_scaled(shapes, total: int) -> np.ndarray:
    """把真实圆 / 椭圆整体缩放到「区域总面积 = total」的坐标单位。"""
    specs = np.array(shapes, dtype=np.float64)
    area = float(
        _integrate(specs, float(np.max(np.abs(specs[:, :2])) + np.max(specs[:, 2:4])) * 2).sum()
    )
    return specs * math.sqrt(total / area)


CANONICAL_FOUR = np.array(
    [
        [0.5 * math.cos(math.pi / 4), 0.5 * math.sin(math.pi / 4), 1.2, 0.6, math.pi / 4],
        [
            0.5 * math.cos(3 * math.pi / 4),
            0.5 * math.sin(3 * math.pi / 4),
            1.2,
            0.6,
            3 * math.pi / 4,
        ],
        [
            0.5 * math.cos(5 * math.pi / 4),
            0.5 * math.sin(5 * math.pi / 4),
            1.2,
            0.6,
            5 * math.pi / 4,
        ],
        [
            0.5 * math.cos(7 * math.pi / 4),
            0.5 * math.sin(7 * math.pi / 4),
            1.2,
            0.6,
            7 * math.pi / 4,
        ],
    ]
)

TWO_TRUTH = np.array([[-0.8, 0.0, 1.4, 1.4, 0.0], [0.8, 0.0, 1.4, 1.4, 0.0]])
THREE_TRUTH = np.array(
    [[-0.9, 0.0, 1.5, 1.5, 0.0], [0.9, 0.0, 1.5, 1.5, 0.0], [0.0, 1.2, 1.5, 1.5, 0.0]]
)
FOUR_NAMES = ("A", "B", "C", "D")
FOUR_COUNTS = _counts_from(CANONICAL_FOUR, 3.0, 20000, grid=800)


def two_set() -> dict[str, list[str]]:
    return _sets_from_counts(("A", "B"), _counts_from(TWO_TRUTH, 3.0, 4000))


def three_set() -> dict[str, list[str]]:
    return _sets_from_counts(("A", "B", "C"), _counts_from(THREE_TRUTH, 4.0, 4000))


def four_set() -> dict[str, list[str]]:
    return _sets_from_counts(FOUR_NAMES, FOUR_COUNTS)


def _digest(result: LayoutResult) -> str:
    """布局结果的 sha256（表名 + 逐列 bulk 字节 + 标量 meta）。"""
    hasher = hashlib.sha256()
    for table in (result.table, result.regions, *result.layers.values()):
        assert table is not None
        hasher.update(repr(table.names).encode())
        for column in table.columns():
            hasher.update(np.ascontiguousarray(column.values).tobytes())
            hasher.update(repr(column.levels).encode())
    scalars = {
        key: value
        for key, value in result.meta.items()
        if isinstance(value, (int, float, str, bool))
    }
    hasher.update(json.dumps(scalars, sort_keys=True).encode())
    return hasher.hexdigest()


# ---------------------------------------------------------------------------
# 2 / 3 集合：解析解
# ---------------------------------------------------------------------------


def test_two_set_counts_and_labels() -> None:
    sets = two_set()
    result = venn_layout(sets)
    assert result.kind == "venn"
    assert result.meta["kind"] == "circles"
    expected = _brute_counts(sets)
    got = _region_counts(result)
    assert set(got) == set(expected)
    assert got == expected
    assert result.regions.column("label").values.tolist() == ["A", "B", "A&B"]


def test_two_set_area_and_geometry() -> None:
    sets = two_set()
    total = len(set().union(*sets.values()))
    result = venn_layout(sets)
    assert result.meta["max_region_error"] <= 0.01
    assert result.meta["total_area_error"] <= 0.01
    shapes = _shapes(result)
    truth = _truth_scaled(TWO_TRUTH, total)
    scale = _pt_per_unit(result)
    np.testing.assert_allclose(shapes[:, 2], truth[:, 2], atol=0.5 / scale)
    got_distance = _distances(shapes)
    want_distance = _distances(truth)
    np.testing.assert_allclose(got_distance, want_distance, atol=0.5 / scale)


def test_two_set_degenerate_inputs() -> None:
    disjoint = {"A": ["a1", "a2"], "B": ["b1", "b2", "b3"]}
    result = venn_layout(disjoint)
    assert _region_counts(result) == {"A": 2, "B": 3, "A&B": 0}
    assert result.meta["max_region_error"] <= 0.01
    identical = {"A": ["x", "y", "z"], "B": ["x", "y", "z"]}
    result = venn_layout(identical)
    assert _region_counts(result) == {"A": 0, "B": 0, "A&B": 3}
    assert np.isfinite(_shapes(result)).all()


def test_three_set_counts_area_and_geometry() -> None:
    sets = three_set()
    total = len(set().union(*sets.values()))
    result = venn_layout(sets)
    expected = _brute_counts(sets)
    assert _region_counts(result) == expected
    assert len(expected) == 7
    assert result.meta["max_region_error"] <= 0.01
    shapes = _shapes(result)
    truth = _truth_scaled(THREE_TRUTH, total)
    scale = _pt_per_unit(result)
    np.testing.assert_allclose(shapes[:, 2], truth[:, 2], atol=0.5 / scale)
    np.testing.assert_allclose(_distances(shapes), _distances(truth), atol=0.5 / scale)


def test_three_set_is_deterministic() -> None:
    sets = three_set()
    assert _digest(venn_layout(sets)) == _digest(venn_layout(sets))


# ---------------------------------------------------------------------------
# 4 集合：椭圆迭代
# ---------------------------------------------------------------------------


def test_four_set_ellipses() -> None:
    sets = four_set()
    result = venn_layout(sets)
    assert result.meta["kind"] == "ellipses"
    expected = _brute_counts(sets)
    got = _region_counts(result)
    assert got == expected
    assert len(expected) == 15
    assert result.meta["max_region_error"] <= 0.01
    assert result.meta["max_area_error"] <= 0.01
    shapes = _shapes(result)
    assert shapes.shape == (4, 5)
    assert np.isfinite(shapes).all()


def test_four_set_is_deterministic_in_process() -> None:
    sets = four_set()
    first = venn_layout(sets)
    second = venn_layout(sets)
    np.testing.assert_array_equal(_shapes(first), _shapes(second))
    assert _digest(first) == _digest(second)


def test_four_set_digest_matches_across_processes() -> None:
    helper = "\n".join(
        [
            "import hashlib, json, sys",
            "import numpy as np",
            "from ggcore.layout.venn import venn_layout",
            "regions = json.loads(sys.argv[1])",
            "sets = {name: [] for name in 'ABCD'}",
            "for mask, count in enumerate(regions):",
            "    for index in range(int(count)):",
            "        for bit, name in enumerate('ABCD'):",
            "            if mask >> bit & 1:",
            "                sets[name].append(f'{mask}-{index}')",
            "result = venn_layout(sets)",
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
    payload = json.dumps(FOUR_COUNTS.tolist())
    env = dict(os.environ)
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
    digests: list[str] = []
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
    assert digests[0] == digests[1]
    assert digests[0] == _digest(venn_layout(four_set()))


def test_over_four_sets_falls_back_to_upset() -> None:
    sets = {
        chr(ord("A") + index): [f"{chr(ord('A') + index)}{j}" for j in range(3)]
        for index in range(5)
    }
    sets["A"].append("shared")
    sets["B"].append("shared")
    result = venn_layout(sets)
    assert result.kind == "upset"
    direct = upset_layout(sets)
    assert _digest(result) == _digest(direct)
    assert VENN_MAX_SETS == 4


# ---------------------------------------------------------------------------
# Chow-Ruskey
# ---------------------------------------------------------------------------


CHOW_REGIONS = {
    0b0001: 500,
    0b0010: 188,
    0b0100: 31,
    0b1000: 189,
    0b0011: 146,
    0b0101: 18,
    0b1001: 31,
    0b0110: 1,
    0b1010: 2,
    0b1100: 2,
    0b0111: 0,
    0b1011: 2,
    0b1101: 0,
    0b1110: 0,
    0b1111: 304,
}


def chow_sets() -> dict[str, list[str]]:
    counts = np.zeros(16, dtype=np.int64)
    for mask, count in CHOW_REGIONS.items():
        counts[mask] = count
    return _sets_from_counts(FOUR_NAMES, counts)


def test_chow_ruskey_areas_are_exact() -> None:
    sets = chow_sets()
    result = chow_ruskey_layout(sets)
    assert result.kind == "chow-ruskey"
    # 15 个区域全部给出（含计数 0 的、宽度 0 的矩形），与输入逐项一致。
    want = {
        "&".join(FOUR_NAMES[bit] for bit in range(4) if mask >> bit & 1): int(
            CHOW_REGIONS.get(mask, 0)
        )
        for mask in range(1, 16)
    }
    assert _region_counts(result) == want
    rectangles = result.layer("rectangles")
    labels = rectangles.column("label").values.tolist()
    for index, label in enumerate(labels):
        width = float(rectangles.column("width").values[index])
        height = float(rectangles.column("height").values[index])
        assert math.isclose(width * height, want[label], rel_tol=1e-9)
    assert result.meta["max_region_error"] <= 1e-9
    assert result.meta["total_area_error"] <= 1e-9


def test_chow_ruskey_rectangles_tile_without_overlap() -> None:
    result = chow_ruskey_layout(chow_sets())
    rectangles = result.layer("rectangles")
    xmin = rectangles.column("xmin").values
    ymin = rectangles.column("ymin").values
    width = rectangles.column("width").values
    height = rectangles.column("height").values
    side = float(result.meta["side"])
    total = float(result.meta["total"])
    assert np.all(xmin >= -1e-9) and np.all(xmin + width <= side + 1e-9)
    assert np.all(ymin >= -1e-9) and np.all(ymin + height <= side + 1e-9)
    assert math.isclose(float(np.sum(width * height)), total, rel_tol=1e-9)
    for i in range(len(xmin)):
        for j in range(i + 1, len(xmin)):
            overlap_x = max(
                0.0, min(xmin[i] + width[i], xmin[j] + width[j]) - max(xmin[i], xmin[j])
            )
            overlap_y = max(
                0.0, min(ymin[i] + height[i], ymin[j] + height[j]) - max(ymin[i], ymin[j])
            )
            assert overlap_x * overlap_y <= 1e-9


def test_chow_ruskey_rejects_too_many_sets() -> None:
    sets = {chr(ord("A") + index): [str(index)] for index in range(6)}
    with pytest.raises(VennError, match="最多 5 个集合"):
        chow_ruskey_layout(sets)


# ---------------------------------------------------------------------------
# 花瓣图
# ---------------------------------------------------------------------------


def flower_sets() -> dict[str, list[str]]:
    core = [f"core-{index}" for index in range(58)]
    return {
        name: list(core) + [f"{name}-{index}" for index in range(size - 58)]
        for name, size in zip(("S1", "S2", "S3", "S4"), (1300, 1180, 940, 760), strict=True)
    }


def flower_sets_8() -> dict[str, list[str]]:
    """8 片示例（与 examples/sil1209 的 129 同数据）——它才会触发避让分支。"""
    core = [f"core-{index}" for index in range(58)]
    sizes = (1300, 1180, 940, 880, 760, 640, 520, 410)
    return {
        name: list(core) + [f"{name}-{index}" for index in range(size - 58)]
        for name, size in zip((f"S{index + 1}" for index in range(8)), sizes, strict=True)
    }


def _petal_shapes(result: LayoutResult) -> np.ndarray:
    shapes = _shapes(result)
    labels = result.layer("shapes").column("label").values.tolist()
    return shapes[[index for index, name in enumerate(labels) if name != "core"]]


def _support(a: float, b: float, theta: float, direction: float) -> float:
    phi = direction - theta
    return math.sqrt((a * math.cos(phi)) ** 2 + (b * math.sin(phi)) ** 2)


def _overlap_fraction(result: LayoutResult, grid: int = 900) -> float:
    """任意两片花瓣的重叠面积 / 花瓣总面积（网格积分）。"""
    petals = _petal_shapes(result)
    half = float(np.max(np.abs(petals[:, :2])) + np.max(petals[:, 2:4])) * 1.05
    axis = np.linspace(-half, half, grid)
    x, y = np.meshgrid(axis, axis)
    flat_x, flat_y = x.ravel(), y.ravel()
    count = np.zeros(flat_x.size, dtype=np.int32)
    for cx, cy, a, b, theta in petals:
        cos, sin = math.cos(theta), math.sin(theta)
        u = ((flat_x - cx) * cos + (flat_y - cy) * sin) / a
        v = (-(flat_x - cx) * sin + (flat_y - cy) * cos) / b
        count += (u * u + v * v <= 1.0).astype(np.int32)
    step = 2.0 * half / (grid - 1)
    total = float(np.sum(math.pi * petals[:, 2] * petals[:, 3]))
    return float(np.sum(count > 1)) * step * step / total


def test_flower_counts_and_areas() -> None:
    sets = flower_sets()
    result = flower_layout(sets)
    assert result.kind == "flower"
    counts = _region_counts(result)
    assert counts["core"] == 58
    for name, members in sets.items():
        assert counts[name] == len(set(members))
    shapes = _shapes(result)
    areas = math.pi * shapes[:, 2] * shapes[:, 3]
    expected = np.array([58, 1300, 1180, 940, 760], dtype=np.float64)
    assert np.allclose(areas, expected, rtol=1e-9)
    # regions["area"] 是几何面积（半轴没被放大），不是硬写的计数。
    assert np.allclose(result.regions.column("area").values, expected, rtol=1e-9)
    assert result.meta["max_region_error"] <= 1e-9
    assert result.meta["total_area_error"] <= 1e-9


def test_flower_eight_petals_avoidance_branch() -> None:
    """8 片示例：避让分支必须真的被走到（ring_scale > 1），且重叠 ≤0.5%。"""
    result = flower_layout(flower_sets_8())
    assert result.meta["ring_scale"] > 1.0
    petals = _petal_shapes(result)
    counts = _region_counts(result)
    labels = result.layer("shapes").column("label").values.tolist()
    areas = math.pi * petals[:, 2] * petals[:, 3]
    expected = np.array([counts[name] for name in labels if name != "core"], dtype=np.float64)
    assert np.allclose(areas, expected, rtol=1e-9)
    # 支撑半径条件：任意两片都被一条分割线分开（比网格更硬）。
    for i in range(len(petals)):
        for j in range(i + 1, len(petals)):
            distance = math.dist(petals[i, :2], petals[j, :2])
            direction = math.atan2(petals[j, 1] - petals[i, 1], petals[j, 0] - petals[i, 0])
            needed = _support(*petals[i, 2:], direction) + _support(*petals[j, 2:], direction)
            assert distance >= needed
    assert _overlap_fraction(result) <= 0.005


def test_flower_petals_do_not_overlap() -> None:
    result = flower_layout(flower_sets())
    assert _overlap_fraction(result) <= 0.005


def test_flower_core_validation_and_zero_core() -> None:
    sets = {"A": ["a1", "a2"], "B": ["b1"]}
    result = flower_layout(sets)
    assert _region_counts(result)["core"] == 0
    assert 0 not in result.layer("shapes").column("label").values.tolist()
    with pytest.raises(VennError, match="core=5"):
        flower_layout(sets, core=5)
    assert _region_counts(flower_layout(sets, core=1))["core"] == 1


# ---------------------------------------------------------------------------
# UpSet
# ---------------------------------------------------------------------------


def upset_sets() -> dict[str, list[str]]:
    return {
        "Action": [f"m{index}" for index in range(120)] + [f"x{index}" for index in range(18)],
        "Comedy": [f"c{index}" for index in range(90)] + [f"x{index}" for index in range(18)],
        "Drama": [f"d{index}" for index in range(60)] + [f"x{index}" for index in range(10)],
        "Romance": [f"r{index}" for index in range(40)] + [f"x{index}" for index in range(5)],
    }


def test_upset_bar_heights_match_counts_exactly() -> None:
    sets = upset_sets()
    result = upset_layout(sets)
    assert result.kind == "upset"
    bars = result.table
    height = bars.column("ymax").values - bars.column("ymin").values
    assert np.array_equal(height, bars.column("count").values.astype(np.float64))
    assert np.array_equal(bars.column("count").values, result.regions.column("count").values)
    assert _region_counts(result) == _brute_counts(sets)
    counts = bars.column("count").values
    assert np.all(np.diff(counts) <= 0)


def test_upset_matrix_and_set_sizes() -> None:
    sets = upset_sets()
    result = upset_layout(sets)
    matrix = result.layer("matrix")
    columns = int(result.meta["columns"])
    assert matrix.nrows == len(sets) * columns
    filled = matrix.column("filled").values
    labels = result.regions.column("label").values.tolist()
    for index, label in enumerate(labels):
        members = label.split("&")
        assert int(np.sum(filled[index * len(sets) : (index + 1) * len(sets)])) == len(members)
    sizes = result.layer("set_sizes")
    expected = {name: len(set(members)) for name, members in sets.items()}
    got = dict(
        zip(
            sizes.column("label").values.tolist(),
            sizes.column("count").values.tolist(),
            strict=True,
        )
    )
    assert got == expected
    segments = result.layer("segments")
    assert segments.nrows == sum("&" in label for label in labels)


def test_upset_top_and_determinism() -> None:
    sets = upset_sets()
    full = upset_layout(sets)
    top = upset_layout(sets, top=3)
    assert top.meta["columns"] == 3
    assert (
        top.table.column("count").values.tolist()[:3]
        == full.table.column("count").values.tolist()[:3]
    )
    with pytest.raises(VennError, match="top"):
        upset_layout(sets, top=0)
    assert _digest(upset_layout(sets)) == _digest(upset_layout(sets))


# ---------------------------------------------------------------------------
# 骨架：LayoutResult / column_table / tessellate
# ---------------------------------------------------------------------------


def test_column_table_kinds() -> None:
    table = column_table(
        {
            "x": np.array([0.0, 1.5], dtype=np.float64),
            "n": np.array([1, 2], dtype=np.int64),
            "flag": np.array([True, False]),
            "name": ["a", "b"],
        }
    )
    assert table.names == ("x", "n", "flag", "name")
    assert [column.kind for column in table.columns()] == ["float", "int", "bool", "str"]
    assert column_table({}).nrows == 0
    with pytest.raises(ValueError, match="一维"):
        column_table({"x": np.zeros((2, 2))})
    with pytest.raises(TypeError, match="dtype"):
        column_table({"x": np.array([1 + 2j])})
    with pytest.raises(TypeError, match="列名"):
        column_table({1: np.array([0.0])})  # type: ignore[dict-item]


def test_layout_result_layer_lookup() -> None:
    table = column_table({"x": np.array([0.0])})
    result = LayoutResult(kind="demo", table=table, layers={"labels": table})
    assert result.layer("labels") is table
    with pytest.raises(KeyError, match="labels"):
        result.layer("matrix")


def test_tessellate_polyline_and_closed() -> None:
    points = tessellate(np.array([[0.0, 0.0], [1.0, 2.0], [2.0, 0.0]]))
    np.testing.assert_array_equal(points, np.array([[0.0, 0.0], [1.0, 2.0], [2.0, 0.0]]))
    closed = tessellate(np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]]), closed=True)
    assert closed.shape == (4, 2)
    np.testing.assert_allclose(closed[-1], closed[0])


def test_tessellate_bezier_chain() -> None:
    control = np.array([[[0.0, 0.0], [0.0, 2.0], [2.0, 2.0], [2.0, 0.0]]])
    points = tessellate(control)
    assert points.ndim == 2 and points.shape[1] == 2
    assert points.shape[0] >= 17
    np.testing.assert_allclose(points[0], control[0, 0])
    np.testing.assert_allclose(points[-1], control[0, 3])
    chain = np.array(
        [
            [[0.0, 0.0], [0.0, 1.0], [1.0, 1.0], [1.0, 0.0]],
            [[1.0, 0.0], [2.0, -1.0], [3.0, -1.0], [3.0, 0.0]],
        ]
    )
    polyline = tessellate(chain, max_chord_error=0.05)
    np.testing.assert_allclose(polyline[0], [0.0, 0.0])
    np.testing.assert_allclose(polyline[-1], [3.0, 0.0])


def test_tessellate_errors() -> None:
    control = np.array([[[0.0, 0.0], [0.0, 2.0], [2.0, 2.0], [2.0, 0.0]]])
    with pytest.raises(ValueError, match="控制点"):
        tessellate(np.zeros((2, 3)))
    with pytest.raises(ValueError, match="max_chord_error"):
        tessellate(control, max_chord_error=0.0)
    with pytest.raises(ValueError, match="min_segments"):
        tessellate(control, min_segments=0)
    with pytest.raises(ValueError, match="max_segments"):
        tessellate(control, min_segments=8, max_segments=4)


# ---------------------------------------------------------------------------
# 输入校验
# ---------------------------------------------------------------------------


def test_invalid_set_inputs() -> None:
    with pytest.raises(VennError, match="至少要 2 个集合"):
        venn_layout({"A": ["a"]})

    class Duplicated(dict):  # type: ignore[type-arg]
        def items(self):  # type: ignore[override]
            return [("A", ["a"]), ("A", ["b"])]

    with pytest.raises(VennError, match="名字重复"):
        venn_layout(Duplicated())
    with pytest.raises(VennError, match="不可哈希"):
        venn_layout({"A": [[1]], "B": [[2]]})  # type: ignore[list-item]
    with pytest.raises(VennError, match="所有集合都是空的"):
        venn_layout({"A": [], "B": []})
    with pytest.raises(TypeError, match="sets"):
        venn_layout("AB")  # type: ignore[arg-type]
    with pytest.raises(VennError, match="最多 26"):
        venn_layout([["x"]] * 27)
