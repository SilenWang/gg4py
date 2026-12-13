"""B2-TREEMAP（SIL-1217）：squarified 矩形树布局的几何契约。

口径对齐 R ``treemapify`` 2.5.x：面积降序 + 稳定排序、``宽 >= 高`` 先铺列、
每一行 / 列用 ``worst_ar()`` 选 k 且并列取最小 k。金标准数字由
``treemapify::treemap_squarified()`` 的逐条移植手算得到；随机 fixtures 守
「不重叠 / 包含 / 面积误差」三条不变量。

T3 补证（R 数值腿，不构成 T2；``r-treemapify`` 2.5.6，
``refs-ext-layout-treemapify``）：坐标腿由 ``pixi run examples:sil1209:t2-refs``
逐 tile 比对（max|Δ| ≤ 8.9e-16）；本文件 + ``examples:sil1209:treemap:check``
提供几何夹具与渲染断言，口径不降。
"""

from __future__ import annotations

import hashlib

import numpy as np
import pytest

from ggcore.data import Column, ColumnTable
from ggcore.layout.treemap import FittedLabel, TreemapError, fit_labels, squarify, treemapify

UNIT = {"xlim": (0.0, 1.0), "ylim": (0.0, 1.0)}


def table(**columns: object) -> ColumnTable:
    pairs = []
    for name, values in columns.items():
        array = np.asarray(values)
        if array.dtype.kind in ("U", "S"):
            pairs.append((name, Column("str", array.astype(str))))
        else:
            pairs.append((name, Column("float", array.astype(np.float64))))
    return ColumnTable(pairs)


def rects_of(result: ColumnTable) -> np.ndarray:
    return np.column_stack(
        [result.column(name).values for name in ("xmin", "ymin", "xmax", "ymax")]
    )


def area_error(rects: np.ndarray, weights: np.ndarray, canvas: float = 1.0) -> np.ndarray:
    areas = (rects[:, 2] - rects[:, 0]) * (rects[:, 3] - rects[:, 1])
    expected = canvas * weights / weights.sum()
    return np.abs(areas - expected) / expected


# ---------------------------------------------------------------------------
# 金标准（treemapify 算法手算）
# ---------------------------------------------------------------------------


def test_squarify_golden_three_tiles() -> None:
    rects, order = squarify([6.0, 6.0, 4.0], **UNIT)
    assert order.tolist() == [0, 1, 2]
    expected = np.array(
        [
            [0.0, 0.0, 0.75, 0.5],
            [0.0, 0.5, 0.75, 1.0],
            [0.75, 0.0, 1.0, 1.0],
        ]
    )
    np.testing.assert_allclose(rects, expected, atol=1e-12)
    assert float(area_error(rects, np.array([6.0, 6.0, 4.0])).max()) <= 5e-13


def test_squarify_tie_picks_smallest_k() -> None:
    # k=1 与 k=2 的最差长宽比都是 2.0；R 的 which.min 取第一个（k=1）。
    rects, _order = squarify([1.0, 1.0], **UNIT)
    np.testing.assert_allclose(rects, [[0.0, 0.0, 0.5, 1.0], [0.5, 0.0, 1.0, 1.0]], atol=1e-12)


def test_squarify_equal_areas_form_grid() -> None:
    rects, order = squarify([1.0, 1.0, 1.0, 1.0], **UNIT)
    assert order.tolist() == [0, 1, 2, 3]
    np.testing.assert_allclose(
        rects,
        [
            [0.0, 0.0, 0.5, 0.5],
            [0.0, 0.5, 0.5, 1.0],
            [0.5, 0.0, 1.0, 0.5],
            [0.5, 0.5, 1.0, 1.0],
        ],
        atol=1e-12,
    )


def test_stable_descending_order() -> None:
    _rects, order = squarify([1.0, 2.0, 2.0, 0.5], **UNIT)
    # 2.0 的两个并列按输入顺序（1 在 2 前），0.5 最后。
    assert order.tolist() == [1, 2, 0, 3]


# ---------------------------------------------------------------------------
# 不变量：包含 / 不重叠 / 面积
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("seed", range(5))
def test_invariants_on_random_areas(seed: int) -> None:
    rng = np.random.default_rng(seed)
    weights = rng.uniform(0.2, 10.0, size=9)
    rects, order = squarify(weights, **UNIT)

    assert np.all(rects[:, 0] >= -1e-12) and np.all(rects[:, 2] <= 1.0 + 1e-12)
    assert np.all(rects[:, 1] >= -1e-12) and np.all(rects[:, 3] <= 1.0 + 1e-12)
    assert np.all(rects[:, 2] > rects[:, 0]) and np.all(rects[:, 3] > rects[:, 1])

    for i in range(rects.shape[0]):
        for j in range(i + 1, rects.shape[0]):
            overlap_x = min(rects[i, 2], rects[j, 2]) - max(rects[i, 0], rects[j, 0])
            overlap_y = min(rects[i, 3], rects[j, 3]) - max(rects[i, 1], rects[j, 1])
            assert max(0.0, overlap_x) * max(0.0, overlap_y) <= 1e-12

    assert float(area_error(rects, weights[order]).max()) <= 5e-13


def test_deterministic_bytes() -> None:
    weights = np.array([3.0, 1.0, 4.0, 1.5, 9.0, 2.6])
    first = squarify(weights, **UNIT)[0]
    second = squarify(weights, **UNIT)[0]
    first_digest = hashlib.sha256(first.tobytes()).hexdigest()
    assert first_digest == hashlib.sha256(second.tobytes()).hexdigest()


def test_layout_modes_force_first_direction() -> None:
    # 1×2 的高画布：默认 squarified 先铺行，scol 强制先铺列。
    bounds = {"xlim": (0.0, 1.0), "ylim": (0.0, 2.0)}
    weights = np.array([1.0, 1.0, 1.0])
    scol, _ = squarify(weights, layout="scol", **bounds)
    srow, _ = squarify(weights, layout="srow", **bounds)
    default, _ = squarify(weights, **bounds)
    assert scol[0, 2] - scol[0, 0] < scol[0, 3] - scol[0, 1]
    assert srow[0, 2] - srow[0, 0] > srow[0, 3] - srow[0, 1]
    np.testing.assert_allclose(default, srow, atol=1e-12)


# ---------------------------------------------------------------------------
# 表格入口：排序、嵌套、padding、start、丢行
# ---------------------------------------------------------------------------


def test_treemapify_returns_original_columns_and_rects() -> None:
    data = table(group=["a", "b", "a"], value=[3.0, 1.0, 1.0], label=["a1", "b1", "a2"])
    result = treemapify(data, "value", **UNIT)
    assert result.names == ("group", "value", "label", "xmin", "ymin", "xmax", "ymax")
    assert result.nrows == 3
    assert result.column("group").kind == "str"
    assert result.column("xmin").kind == "float"
    assert result.column("label").values.tolist() == ["a1", "b1", "a2"]


def test_nested_layout_order_and_containment() -> None:
    data = table(
        group=["b", "a", "b", "a", "c"],
        value=[3.0, 1.0, 1.0, 3.0, 2.0],
        label=["b1", "a1", "b2", "a2", "c1"],
    )
    result = treemapify(data, "value", subgroup="group", **UNIT)
    # R 的 rbind 顺序 = 首次出现顺序（b, a, c）；组内按面积降序。
    assert result.column("label").values.tolist() == ["b1", "b2", "a2", "a1", "c1"]

    rects = rects_of(result)
    groups = result.column("group").values
    expected_group_rect = {
        "b": (0.0, 0.5, 0.8, 1.0),
        "a": (0.0, 0.0, 0.8, 0.5),
        "c": (0.8, 0.0, 1.0, 1.0),
    }
    for group, bounds in expected_group_rect.items():
        rows = groups == group
        bbox = (
            rects[rows, 0].min(),
            rects[rows, 1].min(),
            rects[rows, 2].max(),
            rects[rows, 3].max(),
        )
        np.testing.assert_allclose(bbox, bounds, atol=1e-12)
        # 子 tile 必须完全落在父矩形里。
        assert np.all(rects[rows, 0] >= bounds[0] - 1e-12)
        assert np.all(rects[rows, 1] >= bounds[1] - 1e-12)
        assert np.all(rects[rows, 2] <= bounds[2] + 1e-12)
        assert np.all(rects[rows, 3] <= bounds[3] + 1e-12)

    areas = (rects[:, 2] - rects[:, 0]) * (rects[:, 3] - rects[:, 1])
    np.testing.assert_allclose(areas, np.array([0.3, 0.1, 0.3, 0.1, 0.2]), atol=1e-12)


def test_drops_na_and_non_positive_areas() -> None:
    data = ColumnTable(
        [
            ("label", Column("str", np.array(["keep", "na", "zero", "neg", "keep2"]))),
            (
                "value",
                Column(
                    "float",
                    np.array([3.0, 0.0, 0.0, -1.0, 2.0]),
                    na_mask=np.array([False, True, False, False, False]),
                ),
            ),
        ]
    )
    result = treemapify(data, "value", **UNIT)
    assert result.nrows == 2
    assert result.column("label").values.tolist() == ["keep", "keep2"]


def test_padding_insets_without_overlap() -> None:
    data = table(value=[1.0, 1.0, 1.0, 1.0])
    plain = rects_of(treemapify(data, "value", **UNIT))
    padded = rects_of(treemapify(data, "value", padding=0.1, **UNIT))
    assert np.all(padded[:, 0] > plain[:, 0] + 1e-12)
    assert np.all(padded[:, 2] < plain[:, 2] - 1e-12)
    assert np.all(padded[:, 1] > plain[:, 1] + 1e-12)
    assert np.all(padded[:, 3] < plain[:, 3] - 1e-12)
    for i in range(padded.shape[0]):
        for j in range(i + 1, padded.shape[0]):
            overlap_x = min(padded[i, 2], padded[j, 2]) - max(padded[i, 0], padded[j, 0])
            overlap_y = min(padded[i, 3], padded[j, 3]) - max(padded[i, 1], padded[j, 1])
            assert max(0.0, overlap_x) * max(0.0, overlap_y) == 0.0


def test_start_corners_mirror_coordinates() -> None:
    data = table(value=[6.0, 6.0, 4.0])
    base = rects_of(treemapify(data, "value", **UNIT))
    top_left = rects_of(treemapify(data, "value", start="topleft", **UNIT))
    top_right = rects_of(treemapify(data, "value", start="topright", **UNIT))
    bottom_right = rects_of(treemapify(data, "value", start="bottomright", **UNIT))
    np.testing.assert_allclose(top_left[:, [0, 2]], base[:, [0, 2]], atol=1e-12)
    np.testing.assert_allclose(top_left[:, [1, 3]], 1.0 - base[:, [3, 1]], atol=1e-12)
    np.testing.assert_allclose(top_right[:, [0, 2]], 1.0 - base[:, [2, 0]], atol=1e-12)
    np.testing.assert_allclose(top_right[:, [1, 3]], 1.0 - base[:, [3, 1]], atol=1e-12)
    np.testing.assert_allclose(bottom_right[:, [0, 2]], 1.0 - base[:, [2, 0]], atol=1e-12)
    np.testing.assert_allclose(bottom_right[:, [1, 3]], base[:, [1, 3]], atol=1e-12)


def test_custom_limits() -> None:
    data = table(value=[1.0, 1.0])
    result = treemapify(data, "value", xlim=(-2.0, 2.0), ylim=(10.0, 14.0))
    rects = rects_of(result)
    assert rects[:, 0].min() == pytest.approx(-2.0)
    assert rects[:, 2].max() == pytest.approx(2.0)
    assert rects[:, 1].min() == pytest.approx(10.0)
    assert rects[:, 3].max() == pytest.approx(14.0)
    np.testing.assert_allclose(
        (rects[:, 2] - rects[:, 0]) * (rects[:, 3] - rects[:, 1]), [8.0, 8.0], atol=1e-12
    )


# ---------------------------------------------------------------------------
# 入参错误
# ---------------------------------------------------------------------------


def test_rejects_invalid_inputs() -> None:
    with pytest.raises(TreemapError):
        squarify([])
    with pytest.raises(TreemapError):
        squarify([1.0, 0.0])
    with pytest.raises(TreemapError):
        squarify([1.0], layout="bogus")
    with pytest.raises(TreemapError):
        squarify([1.0], xlim=(1.0, 1.0))

    data = table(group=["a", "b"], value=[1.0, 2.0])
    string_area = table(value=["a", "b"])
    with pytest.raises(TreemapError):
        treemapify(string_area, "value")
    with pytest.raises(TreemapError):
        treemapify(data, "missing")
    with pytest.raises(TreemapError):
        treemapify(data, "value", subgroup="missing")
    with pytest.raises(TreemapError):
        treemapify(data, "value", layout="bogus")
    with pytest.raises(TreemapError):
        treemapify(data, "value", start="middle")
    with pytest.raises(TreemapError):
        treemapify(data, "value", padding=0.6)
    with pytest.raises(TreemapError):
        treemapify({"value": [1.0]}, "value")  # type: ignore[arg-type]


def test_rejects_all_non_positive() -> None:
    data = table(value=[0.0, -1.0])
    with pytest.raises(TreemapError):
        treemapify(data, "value")


# ---------------------------------------------------------------------------
# 布局骨架（SIL-1215 先落，本任务先用；三样东西的最小契约）
# ---------------------------------------------------------------------------


def test_assemble_table_infers_column_kinds() -> None:
    from ggcore.layout import assemble_table

    result = assemble_table(
        {
            "value": np.array([1.0, 2.0]),
            "count": np.array([1, 2]),
            "name": np.array(["a", "b"]),
        }
    )
    assert result.nrows == 2
    assert result.column("value").kind == "float"
    assert result.column("count").values.tolist() == [1.0, 2.0]
    assert result.column("name").kind == "str"
    assert result.column("name").values.tolist() == ["a", "b"]


def test_tessellate_polyline_and_bezier() -> None:
    from ggcore.layout import tessellate

    polyline = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0]])
    np.testing.assert_allclose(tessellate(polyline), polyline)
    closed = tessellate(polyline, closed=True)
    np.testing.assert_allclose(closed[0], closed[-1])

    line = np.array([[[0.0, 0.0], [1.0 / 3.0, 0.0], [2.0 / 3.0, 0.0], [1.0, 0.0]]])
    points = tessellate(line)
    assert 17 <= points.shape[0] <= 129
    np.testing.assert_allclose(points[[0, -1]], [[0.0, 0.0], [1.0, 0.0]])
    np.testing.assert_allclose(points[:, 1], 0.0)

    with pytest.raises(ValueError):
        tessellate(np.zeros((2, 3)))


def test_topright_mirror_is_clipped_inside_limits() -> None:
    # 行 103 的数据 + start="topright"：镜像在浮点上把 ymin 算成 -2.2e-16，
    # 出表前必须裁回 [0, 1]，否则 scale limits 会把整行 censor 成 NA、静默丢 tile。
    data = table(value=[31.0, 24.0, 18.0, 12.0, 9.0, 6.0])
    rects = rects_of(treemapify(data, "value", start="topright", **UNIT))
    assert np.all(np.isfinite(rects))
    assert float(rects.min()) >= 0.0
    assert float(rects.max()) <= 1.0
    areas = (rects[:, 2] - rects[:, 0]) * (rects[:, 3] - rects[:, 1])
    np.testing.assert_allclose(
        areas, np.array([31.0, 24.0, 18.0, 12.0, 9.0, 6.0]) / 100.0, atol=1e-12
    )


@pytest.mark.parametrize(
    ("mode", "bounds"),
    [
        ("srow", {"xlim": (0.0, 2.0), "ylim": (0.0, 1.0)}),
        ("scol", {"xlim": (0.0, 1.0), "ylim": (0.0, 2.0)}),
    ],
)
def test_treemapify_forwards_layout_mode(mode: str, bounds: dict) -> None:
    # 画布刻意选成「默认方向与强制方向不同」的形状：宽画布默认先列、srow 先行；
    # 高画布默认先行、scol 先列。treemapify() 必须逐坐标等于 squarify()。
    data = table(value=[1.0, 1.0, 1.0])
    got = rects_of(treemapify(data, "value", layout=mode, **bounds))
    want, _order = squarify([1.0, 1.0, 1.0], layout=mode, **bounds)
    np.testing.assert_allclose(got, want, atol=1e-12)


# ---------------------------------------------------------------------------
# 标签自适应字号 / 截断（B3-RICH 行 105，SIL-1229）
# ---------------------------------------------------------------------------


def fake_measure(text: str, size: float) -> tuple[float, float]:
    """0.01 × 字符数 × 字号 宽、0.02 × 字号 高（单位与 rects 相同）。"""
    return 0.01 * len(text) * float(size), 0.02 * float(size)


ONE_TILE = np.array([[0.0, 0.0, 0.2, 0.2]])


def fit(text: str, rects: np.ndarray = ONE_TILE, **options: object) -> FittedLabel:
    defaults = dict(measure=fake_measure, max_size=10.0, min_size=2.0, step=0.25, inset=0.0)
    defaults.update(options)
    return fit_labels(rects, [text], **defaults)[0]


def test_fit_labels_picks_the_largest_size_that_fits() -> None:
    fitted = fit("AB")
    assert fitted.size == 10.0
    assert fitted.truncated is False
    assert fitted.hidden is False
    assert fitted.visible is True
    assert fitted.text == "AB"
    assert fitted.width == pytest.approx(0.2)


def test_fit_labels_steps_down_before_truncating() -> None:
    fitted = fit("ABCD")
    assert fitted.size == 5.0  # 4 × 0.01 × 5 = 0.2，刚好放满 0.2 宽的内框
    assert fitted.truncated is False
    assert fitted.text == "ABCD"


def test_fit_labels_truncates_with_ellipsis_at_min_size() -> None:
    fitted = fit("ABCDEFGHIJK")
    assert fitted.size == 2.0
    assert fitted.truncated is True
    assert fitted.hidden is False
    assert fitted.text == "ABCDEFGHI…"
    assert fitted.width <= 0.2 + 1e-12


def test_fit_labels_hides_when_even_the_ellipsis_does_not_fit() -> None:
    fitted = fit("ABCDEF", rects=np.array([[0.0, 0.0, 0.005, 0.2]]))
    assert fitted.hidden is True
    assert fitted.text == ""
    assert fitted.visible is False


def test_fit_labels_empty_label_is_hidden() -> None:
    fitted = fit("")
    assert fitted.hidden is True
    assert fitted.text == ""


def test_fit_labels_does_not_change_layout_coordinates() -> None:
    """fit 只读 rects：默认 treemapify 坐标逐位不变（`treemap:check` 的第一道闸）。"""
    data = table(country=["A", "B", "C", "D"], value=[6.0, 5.0, 3.0, 1.0])
    before = np.column_stack(
        [treemapify(data, "value").column(name).values for name in ("xmin", "ymin", "xmax", "ymax")]
    )
    snapshot = before.copy()
    fit_labels(
        before,
        ["A", "B", "C", "D"],
        measure=fake_measure,
        max_size=10.0,
        min_size=2.0,
        inset=0.05,
    )
    again = np.column_stack(
        [treemapify(data, "value").column(name).values for name in ("xmin", "ymin", "xmax", "ymax")]
    )
    np.testing.assert_array_equal(before, snapshot)
    np.testing.assert_array_equal(again, before)


def test_fit_labels_rejects_bad_inputs() -> None:
    with pytest.raises(TreemapError):
        fit_labels(np.zeros((2, 3)), ["a", "b"], measure=fake_measure, max_size=10.0)
    with pytest.raises(TreemapError):
        fit_labels(ONE_TILE, ["a", "b"], measure=fake_measure, max_size=10.0)
    with pytest.raises(TreemapError):
        fit_labels(ONE_TILE, ["a"], measure=fake_measure, max_size=10.0, min_size=11.0)
    with pytest.raises(TreemapError):
        fit_labels(ONE_TILE, ["a"], measure=fake_measure, max_size=10.0, step=0.0)
    with pytest.raises(TreemapError):
        fit_labels(ONE_TILE, ["a"], measure=fake_measure, max_size=10.0, inset=0.5)
