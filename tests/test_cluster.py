"""SIL-1427 · 纯 numpy 计算 helper（dist / hclust / kmeans / cutree）与默认聚类接入。

证据分三层：

1. **R 对拍**：`tests/fixtures/cluster_parity.json` 由
   `pixi run -e refs refs:cluster` 用 R 4.5.3 base R 生成，逐位比对
   `stats::dist` 六种 metric（含 NA 缩放 / 全零行）、`stats::hclust` 八种
   method（含整数格点 ties 与非单调 median / centroid / mcquitty）的
   `merge` / `height` / `order`，以及每个 k 的 `stats::cutree`；`stats::kmeans`
   在分离良好的块数据上对拍分区 / 中心 / 平方和（R 的 RNG 与 numpy 不同，
   不逐位对拍初始化）。
2. **既有夹具**：`tests/fixtures/heatmap_cutree.json` 的矩阵与
   `pheatmap` 口径 `hclust$order` 继续成立；`cutree` 直接复用
   `ggcore.layout.heatmap.cutree`。
3. **接入**：`build_heatmap()` 默认 `cluster_rows=True` / `cluster_columns=True`
   现算 `hclust(dist(x), "complete")`；`row_km` / `column_km` 走确定性 k-means
   切片（无整体树、切片名 `Cluster 1..k`、组内输入序）；预计算入口与显式
   顺序的优先级不变。
"""

from __future__ import annotations

import csv
import importlib.util
import itertools
import json
from pathlib import Path

import numpy as np
import pytest

import gg4py
from gg4py.heatmap import HeatmapError
from gg4py.heatmap._single import build_heatmap
from ggcore.cluster import (
    DIST_METHODS,
    HCLUST_METHODS,
    ClusterError,
    dist,
    hclust,
    kmeans,
)
from ggcore.layout.heatmap import HeatmapError as LayoutHeatmapError
from ggcore.layout.heatmap import cutree
from ggcore.layout.tree import tree_from_hclust

FIXTURES = Path(__file__).resolve().parent / "fixtures"
REPO = Path(__file__).resolve().parents[1]
PHEATMAP_CSV = REPO / "examples" / "sil1209" / "refs" / "heatmap-pheatmap.csv"
PARITY = json.loads((FIXTURES / "cluster_parity.json").read_text(encoding="utf-8"))
DIST_CASES = PARITY["dist_cases"]
HCLUST_CASES = PARITY["hclust_cases"]
KMEANS_CASES = PARITY["kmeans_cases"]
CUTREE = json.loads((FIXTURES / "heatmap_cutree.json").read_text(encoding="utf-8"))
CUTREE_CASES = CUTREE["cases"]

MATRIX = np.asarray(
    [
        [1.0, 2.0, 3.0, 4.0],
        [1.2, 2.1, 3.1, 4.2],
        [5.0, 5.4, 6.0, 6.5],
        [5.3, 5.2, 6.2, 6.1],
    ]
)
#: 两簇非常分明的 6×2 矩阵：row_km=2 一定切成前 3 行 / 后 3 行。
TWO_BLOCKS = np.asarray(
    [
        [0.0, 0.0],
        [0.1, 0.2],
        [0.2, 0.1],
        [10.0, 10.0],
        [10.1, 10.2],
        [10.2, 10.1],
    ]
)


def _dense(condensed: np.ndarray, n: int) -> np.ndarray:
    out = np.zeros((n, n), dtype=np.float64)
    rows, cols = np.triu_indices(n, k=1)
    out[rows, cols] = condensed
    out[cols, rows] = condensed
    return out


def _center_permutation(ours: np.ndarray, reference: np.ndarray) -> tuple[int, ...]:
    """穷举 k!（k ≤ 4）找中心的一一对应；返回 ours[i] ↔ reference[perm[i]]。"""
    k = ours.shape[0]
    best: tuple[int, ...] | None = None
    best_cost = np.inf
    for perm in itertools.permutations(range(k)):
        cost = float(sum(np.sum((ours[i] - reference[perm[i]]) ** 2) for i in range(k)))
        if cost < best_cost:
            best_cost = cost
            best = perm
    assert best is not None
    return best


# ---------------------------------------------------------------------------
# 模块面
# ---------------------------------------------------------------------------


def test_method_sets_match_r_stats() -> None:
    assert DIST_METHODS == (
        "euclidean",
        "maximum",
        "manhattan",
        "canberra",
        "binary",
        "minkowski",
    )
    assert HCLUST_METHODS == (
        "ward.D",
        "single",
        "complete",
        "average",
        "mcquitty",
        "median",
        "centroid",
        "ward.D2",
    )


# ---------------------------------------------------------------------------
# dist：R stats::dist 对拍
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("case", DIST_CASES, ids=[case["name"] for case in DIST_CASES])
def test_dist_matches_r(case: dict) -> None:
    matrix = np.asarray(case["matrix"], dtype=np.float64)
    if matrix.ndim == 1:
        matrix = matrix.reshape(-1, 1)
    n = matrix.shape[0]
    got = dist(matrix, method=case["method"], p=float(case.get("p", 2.0)))
    expected = _dense(np.asarray(case["expected"], dtype=np.float64), n)
    assert got.shape == (n, n)
    assert np.array_equal(got, got.T, equal_nan=True)
    assert np.all(np.diag(got) == 0.0)
    np.testing.assert_allclose(got, expected, rtol=1e-12, atol=1e-14)


def test_dist_default_is_euclidean_and_accepts_1d_as_column() -> None:
    values = np.asarray([1.0, 4.0, 10.0])
    got = dist(values)
    np.testing.assert_allclose(got, np.abs(values[:, None] - values[None, :]))


def test_dist_validation() -> None:
    with pytest.raises(ClusterError):
        dist(MATRIX, method="mahalanobis")
    with pytest.raises(ClusterError):
        dist(MATRIX, method="minkowski", p=0.0)
    with pytest.raises(ClusterError):
        dist(MATRIX, method="minkowski", p=float("inf"))
    with pytest.raises(ClusterError):
        dist(np.asarray([[1.0, np.inf], [2.0, 3.0]]))
    with pytest.raises(ClusterError):
        dist(np.zeros((2, 2, 2)))


# ---------------------------------------------------------------------------
# hclust：R stats::hclust / cutree 对拍
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("case", HCLUST_CASES, ids=[case["name"] for case in HCLUST_CASES])
def test_hclust_matches_r(case: dict) -> None:
    matrix = np.asarray(case["matrix"], dtype=np.float64)
    result = hclust(dist(matrix), method=case["method"])
    assert result["method"] == case["method"]
    assert result["merge"].tolist() == np.asarray(case["merge"]).astype(int).tolist()
    assert result["order"].tolist() == [int(value) - 1 for value in case["order"]]
    np.testing.assert_allclose(result["height"], case["height"], rtol=1e-12, atol=1e-14)
    tree = tree_from_hclust(result["merge"], result["height"])
    assert tree.leaf_order().tolist() == result["order"].tolist()


@pytest.mark.parametrize("case", HCLUST_CASES, ids=[case["name"] for case in HCLUST_CASES])
def test_cutree_k_matches_r_for_every_method(case: dict) -> None:
    matrix = np.asarray(case["matrix"], dtype=np.float64)
    result = hclust(dist(matrix), method=case["method"])
    for k in range(1, int(case["n"]) + 1):
        labels = cutree(result, k=k)
        assert labels.tolist() == case["cutree_k"][k - 1], f"k = {k}"


def test_existing_heatmap_cutree_fixture_matches_new_helpers() -> None:
    """既有 SIL-1220 夹具（矩阵 + pheatmap 口径）继续由新的 dist/hclust 守住。"""
    for case in CUTREE_CASES:
        matrix = np.asarray(case["matrix"], dtype=np.float64)
        method = case.get("method", "complete")
        result = hclust(dist(matrix), method=method)
        assert result["merge"].tolist() == np.asarray(case["merge"]).astype(int).tolist()
        assert result["order"].tolist() == [int(value) - 1 for value in case["order"]]
        np.testing.assert_allclose(result["height"], case["height"], rtol=1e-12, atol=1e-14)
        for index, k in enumerate(case["k"]):
            assert cutree(result, k=int(k)).tolist() == case["cutree_k"][index]


def test_hclust_accepts_condensed_vector_and_ward_alias() -> None:
    dense = dist(MATRIX)
    rows, cols = np.triu_indices(MATRIX.shape[0], k=1)
    from_dense = hclust(dense, method="complete")
    from_condensed = hclust(dense[rows, cols], method="complete")
    assert from_dense["merge"].tolist() == from_condensed["merge"].tolist()
    np.testing.assert_array_equal(from_dense["height"], from_condensed["height"])
    assert from_dense["order"].tolist() == from_condensed["order"].tolist()

    alias = hclust(dense, method="ward")
    ward_d = hclust(dense, method="ward.D")
    assert alias["method"] == "ward.D"
    assert alias["merge"].tolist() == ward_d["merge"].tolist()
    np.testing.assert_allclose(alias["height"], ward_d["height"], rtol=0, atol=0)


def test_hclust_validation() -> None:
    with pytest.raises(ClusterError):
        hclust(dist(MATRIX), method="ward.D3")
    with pytest.raises(ClusterError):
        hclust(np.asarray([1.0, 2.0]))
    with pytest.raises(ClusterError):
        hclust(np.asarray([[0.0, 1.0], [3.0, 0.0]]))
    with pytest.raises(ClusterError):
        hclust(np.asarray([[0.0, np.nan], [np.nan, 0.0]]))
    with pytest.raises(ClusterError):
        hclust(np.zeros((4, 4, 4)))


def test_cutree_accepts_hclust_dict_and_rejects_bad_mapping() -> None:
    result = hclust(dist(MATRIX))
    tree = tree_from_hclust(result["merge"], result["height"])
    assert cutree(result, k=2).tolist() == cutree(tree, k=2).tolist()
    with pytest.raises(LayoutHeatmapError):
        cutree({"merge": result["merge"]}, k=2)


# ---------------------------------------------------------------------------
# kmeans：确定性、分区口径与 R 对拍
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("case", KMEANS_CASES, ids=[case["name"] for case in KMEANS_CASES])
def test_kmeans_partition_matches_r_on_separated_data(case: dict) -> None:
    matrix = np.asarray(case["matrix"], dtype=np.float64)
    if matrix.ndim == 1:
        matrix = matrix.reshape(-1, 1)
    k = int(case["k"])
    result = kmeans(matrix, k, seed=int(case["seed"]))
    reference_cluster = np.asarray(case["cluster"], dtype=np.int64)
    reference_centers = np.asarray(case["centers"], dtype=np.float64)
    if reference_centers.ndim == 1:
        reference_centers = reference_centers.reshape(k, -1)
    ours = np.asarray(result["centers"], dtype=np.float64)
    if ours.ndim == 1:
        ours = ours.reshape(k, -1)
    perm = _center_permutation(ours, reference_centers)
    mapped = np.asarray([perm[int(label) - 1] + 1 for label in result["cluster"]])
    assert mapped.tolist() == reference_cluster.tolist()
    for index in range(k):
        np.testing.assert_allclose(
            ours[index], reference_centers[perm[index]], rtol=1e-9, atol=1e-9
        )
    assert float(result["tot_withinss"]) == pytest.approx(float(case["tot_withinss"]), rel=1e-9)
    assert float(result["totss"]) == pytest.approx(float(case["totss"]), rel=1e-9)
    assert sorted(result["size"].tolist()) == sorted(int(value) for value in case["size"])


def test_kmeans_fixture_really_has_separated_blobs() -> None:
    """守夹具本身：blobs* 必须是 4 点 / 簇的紧凑块，中心两两远离。

    修前 `rep(..., each = 4)` 会把向量中心按分量拆开（`blobs3-2d` 实际是
    6×(8,8) + 2×(-8,-8) + 4×(0,0)，`blobs4-3d` 出现跨 9 个单位的「簇」），
    分区对拍仍能过但证据形态与名字不符；这条断言让夹具回归立刻可见。
    """
    checked = 0
    for case in KMEANS_CASES:
        if not case["name"].startswith("blobs"):
            continue
        checked += 1
        matrix = np.asarray(case["matrix"], dtype=np.float64)
        labels = np.asarray(case["cluster"], dtype=np.int64)
        k = int(case["k"])
        assert np.bincount(labels, minlength=k + 1)[1:].tolist() == [4] * k
        for cluster in range(1, k + 1):
            members = matrix[labels == cluster]
            assert float(np.max(dist(members))) < 0.5
        centers = np.asarray(case["centers"], dtype=np.float64)
        if centers.ndim == 1:
            centers = centers.reshape(k, -1)
        center_dist = dist(centers)
        np.fill_diagonal(center_dist, np.inf)
        assert float(np.min(center_dist)) > 4.0
    assert checked == 2


def test_kmeans_is_deterministic_and_relabels_by_first_index() -> None:
    first = kmeans(TWO_BLOCKS, 2, seed=0)
    again = kmeans(TWO_BLOCKS, 2, seed=0)
    assert first["cluster"].tolist() == again["cluster"].tolist()
    np.testing.assert_array_equal(first["centers"], again["centers"])
    # 标签按「簇内最小原始下标」编号：0..2 是簇 1，3..5 是簇 2。
    assert first["cluster"].tolist() == [1, 1, 1, 2, 2, 2]
    assert first["size"].tolist() == [3, 3]
    assert float(first["iter"]) >= 1
    assert float(first["tot_withinss"]) + float(first["betweenss"]) == pytest.approx(
        float(first["totss"])
    )


def test_kmeans_single_cluster_and_validation() -> None:
    single = kmeans(TWO_BLOCKS, 1)
    assert single["cluster"].tolist() == [1] * 6
    assert single["size"].tolist() == [6]
    with pytest.raises(ClusterError):
        kmeans(TWO_BLOCKS, 0)
    with pytest.raises(ClusterError):
        kmeans(TWO_BLOCKS, 7)
    with pytest.raises(ClusterError):
        kmeans(TWO_BLOCKS, True)  # type: ignore[arg-type]
    with pytest.raises(ClusterError):
        kmeans(np.asarray([[0.0, np.nan], [1.0, 2.0]]), 2)
    with pytest.raises(ClusterError):
        kmeans(TWO_BLOCKS, 2, seed=-1)
    with pytest.raises(ClusterError):
        kmeans(TWO_BLOCKS, 2, n_init=0)
    with pytest.raises(ClusterError):
        kmeans(TWO_BLOCKS, 2, tol=-1.0)


# ---------------------------------------------------------------------------
# 接入单热图默认聚类
# ---------------------------------------------------------------------------


def test_default_clustering_matches_r_hclust_order() -> None:
    case = next(item for item in HCLUST_CASES if item["name"] == "continuous-n8-complete")
    matrix = np.asarray(case["matrix"], dtype=np.float64)
    reference_order = [int(value) - 1 for value in case["order"]]

    rows = build_heatmap(matrix, cluster_columns=False)
    assert rows.row_tree is not None
    assert rows.column_tree is None
    assert rows.row_order == tuple(reference_order)
    np.testing.assert_array_equal(
        rows.layout.row_tree.table.column("kind").values.size,
        3 * (matrix.shape[0] - 1),
    )

    # 列方向：同一夹具矩阵的转置（R 的 cluster_cols = hclust(dist(t(mat))) 口径）。
    col_case = next(item for item in HCLUST_CASES if item["name"] == "continuous-cols-complete")
    columns = build_heatmap(matrix, cluster_rows=False)
    assert columns.column_tree is not None
    assert columns.row_tree is None
    assert columns.column_order == tuple(int(value) - 1 for value in col_case["order"])


def test_default_clustering_uses_complete_euclidean_on_both_axes() -> None:
    prepared = build_heatmap(MATRIX)
    assert prepared.row_tree is not None
    assert prepared.column_tree is not None
    assert prepared.row_order == tuple(hclust(dist(MATRIX), method="complete")["order"].tolist())
    assert prepared.column_order == tuple(
        hclust(dist(MATRIX.T), method="complete")["order"].tolist()
    )
    # 显式顺序仍然优先于 cluster_*=True（不画树）。
    explicit = build_heatmap(MATRIX, row_order=[3, 2, 1, 0], cluster_columns=False)
    assert explicit.row_tree is None
    assert explicit.row_order == (3, 2, 1, 0)


def test_default_clustering_handles_single_row_and_na() -> None:
    one_row = build_heatmap(np.asarray([[1.0, 2.0, 3.0]]), cluster_columns=False)
    assert one_row.row_tree is None
    assert one_row.row_order == (0,)

    # 单个缺失坐标按 R `dist` 的成对缩放仍得到有限距离 → 默认聚类可算。
    partial = np.asarray([[1.0, np.nan, 3.0], [4.0, 5.0, 6.0], [7.0, 8.0, 9.0]])
    clustered = build_heatmap(partial, cluster_columns=False)
    assert clustered.row_tree is not None
    assert sorted(clustered.row_order) == [0, 1, 2]

    # 整行缺失 → 距离为 NaN → 默认聚类显式报错并给出旁路。
    all_nan = np.asarray([[np.nan, np.nan], [1.0, 2.0], [3.0, 4.0]])
    with pytest.raises(HeatmapError, match="缺失"):
        build_heatmap(all_nan, cluster_columns=False)
    # 关掉默认聚类后仍可画全缺失行的 NA 热图。
    prepared = build_heatmap(all_nan, cluster_rows=False, cluster_columns=False)
    assert prepared.row_order == (0, 1, 2)


# ---------------------------------------------------------------------------
# row_km / column_km 接入
# ---------------------------------------------------------------------------


def test_row_km_splits_by_kmeans_without_global_tree() -> None:
    prepared = build_heatmap(TWO_BLOCKS, row_km=2, cluster_columns=False)
    assert prepared.row_tree is None
    assert [slice_.name for slice_ in prepared.row_slices] == ["Cluster 1", "Cluster 2"]
    assert [(s.start, s.stop) for s in prepared.row_slices] == [(0, 3), (3, 6)]
    assert prepared.row_order == (0, 1, 2, 3, 4, 5)
    assert prepared.layout.gaps_row == (3,)
    assert prepared.layout.row_clusters is None
    # 两个切片各有一个本体格。
    body_cells = [cell for cell in prepared.cells if cell.kind == "body"]
    assert len(body_cells) == 2


def test_row_km_matches_kmeans_helper_order_and_titles() -> None:
    matrix = TWO_BLOCKS[[5, 3, 1, 4, 2, 0], :]
    result = kmeans(matrix, 2, seed=0)
    prepared = build_heatmap(matrix, row_km=2, cluster_columns=False)
    expected_order: list[int] = []
    for cluster in (1, 2):
        expected_order.extend(int(index) for index in np.flatnonzero(result["cluster"] == cluster))
    assert prepared.row_order == tuple(expected_order)
    titles = prepared.layout.row_labels.table
    assert titles.nrows == matrix.shape[0]
    assert [s.name for s in prepared.row_slices] == ["Cluster 1", "Cluster 2"]


def test_column_km_splits_columns_and_keeps_rows_natural() -> None:
    matrix = TWO_BLOCKS.T
    prepared = build_heatmap(matrix, column_km=2, cluster_rows=False)
    assert prepared.column_tree is None
    assert [slice_.name for slice_ in prepared.column_slices] == ["Cluster 1", "Cluster 2"]
    assert prepared.column_order == (0, 1, 2, 3, 4, 5)
    assert prepared.layout.gaps_col == (3,)
    assert prepared.row_order == (0, 1)


def test_row_km_with_caller_split_titles_and_border() -> None:
    prepared = build_heatmap(
        TWO_BLOCKS,
        row_km=2,
        row_split_titles=["A", "B"],
        border=True,
        cluster_columns=False,
    )
    assert [slice_.name for slice_ in prepared.row_slices] == ["Cluster 1", "Cluster 2"]
    assert len([cell for cell in prepared.cells if cell.kind == "body"]) == 2


def test_km_conflicts_and_validation() -> None:
    base = {"cluster_rows": False, "cluster_columns": False}
    for kwargs in (
        {"row_km": 2, "row_split": 2},
        {"row_km": 2, "row_order": [0, 1, 2, 3, 4, 5]},
        {"row_km": 2, "cluster_rows": np.asarray([[0.0, 1.0, 0.5], [2.0, 3.0, 0.6]])},
        {"column_km": 2, "column_split": 2},
        {"column_km": 2, "column_order": [0, 1, 2, 3]},
        {"row_km": 0},
        {"row_km": 7},
        {"row_km": True},
        {"row_km": 1.5},
        {"column_km": "2"},
    ):
        with pytest.raises(HeatmapError):
            build_heatmap(MATRIX, **{**base, **kwargs})


def test_km_with_discrete_matrix_uses_level_codes() -> None:
    table = np.asarray([["a", "x"], ["a", "x"], ["b", "y"], ["b", "y"]], dtype=object)
    prepared = build_heatmap(table, row_km=2, cluster_columns=False)
    assert [slice_.name for slice_ in prepared.row_slices] == ["Cluster 1", "Cluster 2"]
    # 离散水平 a/b 的码是 0/1；前两行（码 0）与后两行（码 1）自然分开。
    assert prepared.row_order == (0, 1, 2, 3)


# ---------------------------------------------------------------------------
# 与既有 R pheatmap 参考叶序 + 视觉像素
# ---------------------------------------------------------------------------


def test_default_clustering_matches_pheatmap_reference_orders() -> None:
    """示例矩阵只给默认聚类（不传 linkage），应复现 pheatmap 1.0.13 的 36/10 顺序。"""
    spec = importlib.util.spec_from_file_location(
        "sil1209_layout_heatmap_cluster", REPO / "examples" / "sil1209" / "layout_heatmap.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    matrix, _gene_class, _sample_group = module._matrix()
    reference: dict[str, list[int]] = {"row": [], "col": []}
    with PHEATMAP_CSV.open(encoding="utf-8") as handle:
        for entry in csv.DictReader(handle):
            reference[entry["kind"]].append(int(entry["original"]) - 1)
    prepared = build_heatmap(matrix)
    assert prepared.row_tree is not None
    assert prepared.column_tree is not None
    assert prepared.row_order == tuple(reference["row"])
    assert prepared.column_order == tuple(reference["col"])


def test_default_clustering_changes_rendered_row_order_pixels(tmp_path: Path) -> None:
    """默认聚类把同码行排到一起，像素按新行序出图（不是输入序）。"""
    labels = np.asarray(
        [["A", "A"], ["B", "B"], ["A", "A"], ["B", "B"]],
        dtype=object,
    )
    prepared = build_heatmap(
        labels,
        color={"A": "#FF0000", "B": "#00FF00"},
        row_names=False,
        column_names=False,
        legend=False,
        border=False,
        width=40.0,
        height=80.0,
        row_tree_width=20.0,
        column_tree_height=20.0,
    )
    assert prepared.row_order == (0, 2, 1, 3)
    # 版面 = 20 pt 行树 + 40×80 本体，列树 20 pt 叠在本体之上。
    assert (prepared.plot_width, prepared.plot_height) == (60.0, 100.0)
    output = tmp_path / "cluster_order.png"
    gg4py.ggsave(prepared.plot, output, width=0.6, height=1.0)
    from PIL import Image

    image = Image.open(output).convert("RGBA")

    def at(data_x: float, data_y: float) -> tuple[int, int, int, int]:
        # 行树在左（本体 x 从 20 起），列树在本体上方（本体 y 仍是 0..80）。
        px = round((20.0 + data_x) / 60.0 * image.size[0] - 0.5)
        py = round((1.0 - data_y / 100.0) * image.size[1] - 0.5)
        return image.getpixel((px, py))

    assert at(10.0, 70.0) == (255, 0, 0, 255)
    assert at(10.0, 50.0) == (255, 0, 0, 255)
    assert at(10.0, 30.0) == (0, 255, 0, 255)
    assert at(10.0, 10.0) == (0, 255, 0, 255)
