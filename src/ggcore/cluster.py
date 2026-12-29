"""纯 numpy 的距离 / 层次聚类 / k-means 最小集（SIL-1427 · stage 7）。

本模块只做**数据准备类计算**，不画图、不改 IR，是 `gg4py.heatmap` 默认聚类
（`cluster_rows` / `cluster_columns` / `row_km` / `column_km`）与调用方预计算
入口共用的计算腿：

- :func:`dist`：R 4.5.3 ``stats::dist`` 的六种 metric（euclidean / maximum /
  manhattan / canberra / binary / minkowski），缺失值口径与 R 的
  ``distance.c`` 一致（euclidean / manhattan / minkowski 只在两两都非 NA 的
  坐标上求和并按 `count/m` 缩放；canberra 的分母只用保留列数 `kept`，被
  `DBL_MIN` 跳过的列不计入；binary 用「至少一个非零」作分母）；
- :func:`hclust`：逐行移植 R 4.5.3 ``stats::hclust`` 的 Fortran 内核
  ``hclust.f``（含 `NN` / `DISNN` 最近邻链与更新顺序），支持 ward.D /
  single / complete / average / mcquitty / median / centroid / ward.D2；
  默认 method 是 ``complete``（R 的默认值）。返回值是 R `hclust` 口径的
  ``{"merge", "height", "order", "labels", "method"}``：`merge` / `height`
  可直接喂 :func:`ggcore.layout.tree.tree_from_hclust`，也可以直接传给
  ``ggheatmap(cluster_rows=...)``（预计算入口）；
- :func:`kmeans`：确定性的 Lloyd + k-means++ 最小实现，返回 R `kmeans`
  口径的分区 / 中心 / 平方和；种子与初始化口径见函数 docstring。

与 R 的对齐口径（也写在 ``docs/notes/heatmap.md`` §5.9）：

- ``dist`` 返回 ``(n, n)`` 对称矩阵（对角线 0），等价于 R 的
  ``as.matrix(stats::dist(x))``；R 的原生形态是下三角压缩向量，本模块的
  :func:`hclust` 两种形态都接受（压缩向量的顺序与 R 一致：
  ``(0,1), (0,2), …, (0,n-1), (1,2), …``）；
- ``hclust`` 的叶序直接复用 :meth:`ggcore.layout.tree.Tree.leaf_order`
  （即 R ``hclust$order``）；tie-break 由 ``hclust.f`` 的扫描顺序决定，不按
  高度均值；
- ``kmeans`` 不复刻 R 的 Hartigan-Wong / R RNG（做不到逐位对拍）：在
  **分离良好**的数据上分区与 R 一致（重标号后逐标签相等），中心误差在
  1e-9 以内；种子 / 初始化口径写死为「k-means++ + ``numpy.random.default_rng``」，
  因此 CPython / Pyodide 同源、同进程重复调用逐位相同。

numpy-only：只 import 标准库 + numpy。不引入 scipy / sklearn / pandas。
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import numpy as np

from ggcore.layout.tree import tree_from_hclust

__all__ = [
    "DIST_METHODS",
    "HCLUST_METHODS",
    "ClusterError",
    "dist",
    "hclust",
    "kmeans",
]

#: `stats::dist` 的六种 method（与 R 的 `METHODS` 同序同名）。
DIST_METHODS: tuple[str, ...] = (
    "euclidean",
    "maximum",
    "manhattan",
    "canberra",
    "binary",
    "minkowski",
)

#: `stats::hclust` 的 method 名；`ward` 是 R 里的旧别名（等价 `ward.D`）。
HCLUST_METHODS: tuple[str, ...] = (
    "ward.D",
    "single",
    "complete",
    "average",
    "mcquitty",
    "median",
    "centroid",
    "ward.D2",
)

#: R `hclust` 的 method → Fortran `iOpt` 编码（`hclust.f` 的注释与 `hclust.R` 一致）。
_IOPT: dict[str, int] = {
    "ward.D": 1,
    "single": 2,
    "complete": 3,
    "average": 4,
    "mcquitty": 5,
    "median": 6,
    "centroid": 7,
    "ward.D2": 8,
}

#: R `distance.c` 里 `canberra` 判「两个坐标都近似 0」用的 `DBL_MIN`。
_DBL_MIN = float(np.finfo(np.float64).tiny)


class ClusterError(ValueError):
    """距离 / 聚类输入不合法（形状、metric、method、非有限值……）。"""


# ---------------------------------------------------------------------------
# 输入归一
# ---------------------------------------------------------------------------


def _as_observations(x: Any, *, name: str = "x") -> np.ndarray:
    """一维按 ``n×1`` 处理；二维原样；只接受有限值或 NaN。"""
    values = np.asarray(x, dtype=np.float64)
    if values.ndim == 1:
        values = values.reshape(-1, 1)
    if values.ndim != 2:
        raise ClusterError(f"{name} 必须是二维观测矩阵，实际 ndim = {values.ndim}")
    if values.shape[0] < 1 or values.shape[1] < 1:
        raise ClusterError(f"{name} 至少要有一行一列，实际 {values.shape}")
    if np.any(np.isinf(values)):
        raise ClusterError(f"{name} 里含 ±inf；本模块只接受有限值或 NaN")
    return values


def _method_name(method: str, choices: Sequence[str], owner: str, *, alias: bool = False) -> str:
    if not isinstance(method, str):
        raise ClusterError(f"{owner} 的 method 必须是字符串，收到 {method!r}")
    if alias and method == "ward":
        return "ward.D"
    if method not in choices:
        raise ClusterError(f"{owner} 不支持 method {method!r}；可选用 {' / '.join(choices)}")
    return method


# ---------------------------------------------------------------------------
# dist
# ---------------------------------------------------------------------------


def dist(x: Any, method: str = "euclidean", *, p: float = 2.0) -> np.ndarray:
    """两两距离矩阵，metric 与缺失值口径对齐 R 4.5.3 ``stats::dist``。

    Parameters
    ----------
    x:
        ``(n, m)`` 观测矩阵（一维按 ``n×1``）。允许 NaN；±inf 报
        :class:`ClusterError`（R 的 binary 会把非有限值当 NA 并 warning，
        这里直接拒绝，避免静默换语义）。
    method:
        ``euclidean`` / ``maximum`` / ``manhattan`` / ``canberra`` /
        ``binary`` / ``minkowski``（R `stats::dist` 的全部六种）。
    p:
        仅 ``minkowski`` 使用，必须是有限正数（R 同）。

    返回
    ----
    ``(n, n)`` 的对称 float64 矩阵，对角线为 0。R 的 `dist` 对象是下三角
    压缩向量，``as.matrix(dist(x))`` 就是这里的矩阵，两者逐值一致。

    缺失值口径（逐位照 R `distance.c`）：

    - 只在**两两都非 NA** 的坐标上求和；``count != m`` 时 euclidean /
      manhattan / minkowski 按 ``count / m`` 缩放（不是逐坐标缩放），
      maximum 不缩放；一个坐标都不剩 → NaN；
    - **canberra 是保留列口径**：只有 ``|x| + |y| > DBL_MIN`` 或
      ``|x − y| > DBL_MIN`` 的列才算保留列（`kept`）并累加
      ``|x − y| / (|x| + |y|)``；被跳过的列（两坐标都近似 0）与 NA 列
      都**不计入** `kept`，缩放用 ``dist × m / kept``（`m` 是总列数），
      ``kept == 0`` 给 NaN。夹具 `zero-rows-canberra` 的 ``[3, NaN, 3]`` 就是这个口径：
      pair (0,1) 的 m=3、kept=2、sum=2 → ``2 × 3 / 2 = 3``；
    - binary 的分母是「至少一个非零」的坐标数，全零对全零给 0。
    """
    values = _as_observations(x)
    metric = _method_name(method, DIST_METHODS, "dist")
    if metric == "minkowski":
        power = float(p)
        if not math.isfinite(power) or power <= 0.0:
            raise ClusterError(f"minkowski 的 p 必须是有限正数，收到 {p!r}")
    elif metric == "manhattan":
        power = 1.0
    else:
        power = 2.0

    n = values.shape[0]
    out = np.zeros((n, n), dtype=np.float64)
    for i in range(n - 1):
        out[i, i + 1 :] = _distances_from(values, i, metric, power)
        out[i + 1 :, i] = out[i, i + 1 :]
    return out


def _distances_from(values: np.ndarray, index: int, metric: str, p: float) -> np.ndarray:
    """第 ``index`` 行与后面每一行的距离（向量化，缺失值按 R 口径）。"""
    x = values[index]
    y = values[index + 1 :]
    valid = ~np.isnan(x[None, :]) & ~np.isnan(y)
    diff = y - x[None, :]
    sources = np.broadcast_to(x[None, :], y.shape)
    count = np.count_nonzero(valid, axis=1)
    m = values.shape[1]

    if metric == "binary":
        total = count
        left = np.where(valid, y != 0.0, False)
        right = np.where(valid, sources != 0.0, False)
        both = np.count_nonzero(valid & (left | right), axis=1)
        only_one = np.count_nonzero(valid & (left != right), axis=1)
        result = np.full(y.shape[0], np.nan, dtype=np.float64)
        np.divide(only_one, both, out=result, where=both > 0)
        result[(total > 0) & (both == 0)] = 0.0
        return result

    if metric == "maximum":
        absolute = np.where(valid, np.abs(diff), -np.inf)
        result = np.max(absolute, axis=1)
        result[count == 0] = np.nan
        return result

    if metric == "canberra":
        total = np.abs(sources) + np.abs(y)
        absolute = np.abs(diff)
        keep = valid & ((total > _DBL_MIN) | (absolute > _DBL_MIN))
        ratio = np.divide(
            absolute,
            total,
            out=np.zeros(y.shape, dtype=np.float64),
            where=keep,
        )
        summed = np.sum(ratio, axis=1)
        kept = np.count_nonzero(keep, axis=1)
        result = summed * m / np.maximum(kept, 1)
        result[kept == 0] = np.nan
        return result

    squared = np.where(valid, np.abs(diff) ** p, 0.0)
    summed = np.sum(squared, axis=1)
    scaled = summed * m / np.maximum(count, 1)
    result = scaled ** (1.0 / p)
    result[count == 0] = np.nan
    return result


# ---------------------------------------------------------------------------
# hclust
# ---------------------------------------------------------------------------


def _as_condensed(d: Any) -> tuple[np.ndarray, int]:
    """距离输入 → ``(压缩向量, n)``；接受 R 压缩向量或 ``n×n`` 对称矩阵。"""
    values = np.asarray(d, dtype=np.float64)
    if values.ndim == 2:
        n = int(values.shape[0])
        if n < 2 or values.shape[1] != n:
            raise ClusterError(f"hclust 需要 n×n（n ≥ 2）的对称距离矩阵，实际 {values.shape}")
        if not np.allclose(values, values.T, rtol=1e-12, atol=1e-12):
            raise ClusterError("hclust 的距离矩阵必须对称")
        rows, cols = np.triu_indices(n, k=1)
        return np.asarray(values[rows, cols], dtype=np.float64), n
    if values.ndim == 1:
        length = int(values.shape[0])
        root = math.isqrt(1 + 8 * length)
        if root * root != 1 + 8 * length or (1 + root) % 2 != 0:
            raise ClusterError(f"hclust 的压缩距离长度必须是 n(n−1)/2，收到 {length}（R 同）")
        n = (1 + root) // 2
        if n < 2:
            raise ClusterError("hclust 至少要有 2 个观测")
        return np.array(values, dtype=np.float64, copy=True), n
    raise ClusterError(f"hclust 的距离必须是压缩向量或对称矩阵，实际 ndim = {values.ndim}")


def _ioffst(n: int, i: int, j: int) -> int:
    """0-based `hclust.f` ``IOFFST``：上三角行优先压平的下标（i < j）。"""
    return j + i * n - (i + 1) * (i + 2) // 2


def hclust(
    d: Any,
    method: str = "complete",
    *,
    labels: Sequence[str] | None = None,
) -> dict[str, Any]:
    """层次聚类，tie-break 与高度逐位对齐 R 4.5.3 ``stats::hclust``。

    Parameters
    ----------
    d:
        ``(n, n)`` 对称距离矩阵（:func:`dist` 的返回值）或长度
        ``n(n−1)/2`` 的 R 压缩向量。距离必须有限（R `hclust` 遇到 NA 同样
        报错）。
    method:
        ``ward.D`` / ``single`` / ``complete``（默认，R 的默认值）/ ``average`` /
        ``mcquitty`` / ``median`` / ``centroid`` / ``ward.D2``；``ward`` 是
        ``ward.D`` 的旧别名。
    labels:
        可选的叶子标签，原样放进返回值的 ``labels``。

    返回
    ----
    R `hclust` 口径的 dict：

    - ``merge``：``(n−1, 2)`` int64，负数 ``-k`` 是第 k 个叶（1-based），
      正数 ``j`` 是第 j 行合并（1-based）；
    - ``height``：``(n−1,)`` float64，与 ``merge`` 行一一对应；
    - ``order``：``(n,)`` int64，叶序（0-based；R 的 ``hclust$order`` 是
      1-based，换算见测试）；
    - ``labels`` / ``method``：原样回传。

    ``merge`` / ``height`` 可以直接给 ``ggheatmap(cluster_rows=...)`` 或
    :func:`ggcore.layout.heatmap.cutree`（两者都接受 R 口径的 dict）。
    """
    distances, n = _as_condensed(d)
    if not np.all(np.isfinite(distances)):
        raise ClusterError(
            "hclust 的距离里有 NA / 非有限值（R hclust 同样报错）；"
            "请先处理矩阵缺失值或改用其它 distance"
        )
    name = _method_name(method, HCLUST_METHODS, "hclust", alias=True)
    iopt = _IOPT[name]

    # 逐行移植 hclust.f：DISS 是上三角行优先；ward.D2 先把距离平方。
    diss = np.array(distances, dtype=np.float64, copy=True)
    if iopt == 8:
        np.square(diss, out=diss)

    flag = np.ones(n, dtype=bool)
    membr = np.ones(n, dtype=np.float64)
    nn = np.zeros(n, dtype=np.int64)
    disnn = np.zeros(n, dtype=np.float64)

    # 初始最近邻：DMIN > DISS 是严格大于 → 并列时取最小的 J。
    jm = 0
    for i in range(n - 1):
        dmin = np.inf
        for j in range(i + 1, n):
            value = diss[_ioffst(n, i, j)]
            if dmin > value:
                dmin = value
                jm = j
        nn[i] = jm
        disnn[i] = dmin

    merge = np.empty((n - 1, 2), dtype=np.int64)
    heights = np.empty(n - 1, dtype=np.float64)
    # 每个「代表下标」当前对应的树节点（叶 0..n−1，内部节点 n+r）。
    node_of = list(range(n))
    jj = 0
    ncl = n
    while ncl > 1:
        # 主循环：DISNN(I) < DMIN 是严格小于 → 并列时取最小的 I。
        dmin = np.inf
        im = 0
        jm = 0
        for i in range(n - 1):
            if flag[i] and disnn[i] < dmin:
                dmin = disnn[i]
                im = i
                jm = int(nn[i])
        ncl -= 1
        row = n - ncl - 1
        i2 = min(im, jm)
        j2 = max(im, jm)
        is_ward = iopt in (1, 8)
        heights[row] = math.sqrt(dmin) if iopt == 8 else float(dmin)
        flag[j2] = False

        d12 = diss[_ioffst(n, i2, j2)]
        dmin = np.inf
        for k in range(n):
            if not flag[k] or k == i2:
                continue
            idx1 = _ioffst(n, i2, k) if i2 < k else _ioffst(n, k, i2)
            idx2 = _ioffst(n, j2, k) if j2 < k else _ioffst(n, k, j2)
            if is_ward:
                diss[idx1] = (
                    (membr[i2] + membr[k]) * diss[idx1]
                    + (membr[j2] + membr[k]) * diss[idx2]
                    - membr[k] * d12
                ) / (membr[i2] + membr[j2] + membr[k])
            elif iopt == 2:
                diss[idx1] = min(diss[idx1], diss[idx2])
            elif iopt == 3:
                diss[idx1] = max(diss[idx1], diss[idx2])
            elif iopt == 4:
                diss[idx1] = (membr[i2] * diss[idx1] + membr[j2] * diss[idx2]) / (
                    membr[i2] + membr[j2]
                )
            elif iopt == 5:
                diss[idx1] = 0.5 * (diss[idx1] + diss[idx2])
            elif iopt == 6:
                diss[idx1] = 0.5 * (diss[idx1] + diss[idx2] - 0.5 * d12)
            elif iopt == 7:
                diss[idx1] = (
                    membr[i2] * diss[idx1]
                    + membr[j2] * diss[idx2]
                    - membr[i2] * membr[j2] * d12 / (membr[i2] + membr[j2])
                ) / (membr[i2] + membr[j2])
            if i2 < k:
                if diss[idx1] < dmin:
                    dmin = diss[idx1]
                    jj = k
            elif diss[idx1] < disnn[k]:
                disnn[k] = diss[idx1]
                nn[k] = i2

        membr[i2] += membr[j2]
        disnn[i2] = dmin
        nn[i2] = jj

        # 修正所有原来指向 i2 / j2 的最近邻（R 的更新顺序）。
        for i in range(n - 1):
            if not flag[i] or (nn[i] != i2 and nn[i] != j2):
                continue
            dmin = np.inf
            for j in range(i + 1, n):
                if flag[j]:
                    value = diss[_ioffst(n, i, j)]
                    if value < dmin:
                        dmin = value
                        jj = j
            nn[i] = jj
            disnn[i] = dmin

        children = (node_of[i2], node_of[j2])
        children = tuple(sorted(children))
        merge[row, 0] = -(children[0] + 1) if children[0] < n else (children[0] - n + 1)
        merge[row, 1] = -(children[1] + 1) if children[1] < n else (children[1] - n + 1)
        node_of[i2] = n + row
        node_of[j2] = -1

    tree = tree_from_hclust(merge, heights, labels=labels)
    return {
        "merge": merge,
        "height": heights,
        "order": np.asarray(tree.leaf_order(), dtype=np.int64),
        "labels": None if labels is None else tuple(str(value) for value in labels),
        "method": name,
    }


# ---------------------------------------------------------------------------
# kmeans
# ---------------------------------------------------------------------------


def kmeans(
    x: Any,
    k: int,
    *,
    seed: int = 0,
    n_init: int = 10,
    max_iter: int = 100,
    tol: float = 1e-6,
) -> dict[str, Any]:
    """确定性 k-means（Lloyd + k-means++），用于 ``row_km`` / ``column_km``。

    种子 / 初始化口径（写死，跨 CPython / Pyodide 同源）：

    - 初始中心用 **k-means++**：第一个中心由
      ``numpy.random.default_rng(seed)`` 均匀抽一个观测，之后按「到最近已有
      中心的平方距离」为权重抽下一个；
    - 重复 ``n_init`` 次，取收敛后 **总平方误差（inertia）最小** 的一次；
      并列取先跑的那次（严格 ``<``）；
    - Lloyd 迭代到「分配不再变化」或「中心最大平方位移 ≤ ``tol``」或
      ``max_iter``；空簇把离自己中心最远的点移过去（并列取最小下标）；
    - 收敛后按「簇内最小原始观测下标」升序重编号 1..k，所以标签与初始中心
      顺序无关、同输入重复调用逐位相同。

    Parameters
    ----------
    x:
        ``(n, d)`` 观测矩阵（一维按 ``n×1``），必须全部有限。
    k:
        簇数，``1 ≤ k ≤ n``。
    seed, n_init, max_iter, tol:
        见上。

    返回
    ----
    R `kmeans` 口径的 dict：

    - ``cluster``：``(n,)`` int64，取值 ``1..k``；
    - ``centers``：``(k, d)`` float64，按标签顺序；
    - ``size`` / ``withinss``：``(k,)``，每簇点数与簇内平方和；
    - ``totss`` / ``tot_withinss`` / ``betweenss``：总平方和 / 簇内平方和 /
      簇间平方和（R 同）；
    - ``iter`` / ``seed`` / ``k``：实际迭代轮数、种子与簇数。
    """
    values = _as_observations(x)
    if not np.all(np.isfinite(values)):
        raise ClusterError("kmeans 的观测必须是有限值（不接受 NaN / inf）")
    n = values.shape[0]

    clusters = _positive_int(k, "k")
    if clusters > n:
        raise ClusterError(f"kmeans 的 k 不能超过观测数 {n}，收到 {clusters}")
    seed_value = _non_negative_int(seed, "seed")
    restarts = _positive_int(n_init, "n_init")
    iterations = _positive_int(max_iter, "max_iter")
    tolerance = float(tol)
    if not math.isfinite(tolerance) or tolerance < 0.0:
        raise ClusterError(f"kmeans 的 tol 必须是有限非负数，收到 {tol!r}")

    if clusters == 1:
        centers = np.mean(values, axis=0, keepdims=True)
        labels = np.ones(n, dtype=np.int64)
        best = (labels, centers, 0)
    else:
        rng = np.random.default_rng(seed_value)
        best = None
        best_inertia = np.inf
        for _ in range(restarts):
            centers = _kmeans_plus_plus(values, clusters, rng)
            labels, centers, used = _lloyd(values, centers, iterations, tolerance)
            inertia = _inertia(values, labels, centers)
            if inertia < best_inertia:
                best_inertia = inertia
                best = (labels, centers, used)
        assert best is not None
    labels, centers, used = best

    # 按「簇内最小原始下标」重编号，标签与初始化顺序解耦。
    order = sorted(
        range(clusters),
        key=lambda cluster: int(np.flatnonzero(labels == cluster + 1)[0]),
    )
    remap = {old + 1: new + 1 for new, old in enumerate(order)}
    labels = np.asarray([remap[int(value)] for value in labels], dtype=np.int64)
    centers = centers[np.asarray(order, dtype=np.int64)]

    size = np.bincount(labels - 1, minlength=clusters).astype(np.int64)
    withinss = np.empty(clusters, dtype=np.float64)
    for cluster in range(clusters):
        members = values[labels == cluster + 1]
        withinss[cluster] = float(np.sum((members - centers[cluster]) ** 2))
    totss = float(np.sum((values - np.mean(values, axis=0)) ** 2))
    tot_withinss = float(np.sum(withinss))
    return {
        "cluster": labels,
        "centers": centers,
        "size": size,
        "withinss": withinss,
        "totss": totss,
        "tot_withinss": tot_withinss,
        "betweenss": totss - tot_withinss,
        "iter": used,
        "seed": seed_value,
        "k": clusters,
    }


def _kmeans_plus_plus(values: np.ndarray, k: int, rng: np.random.Generator) -> np.ndarray:
    n = values.shape[0]
    centers = np.empty((k, values.shape[1]), dtype=np.float64)
    chosen = int(rng.integers(n))
    centers[0] = values[chosen]
    closest = np.sum((values - centers[0]) ** 2, axis=1)
    for index in range(1, k):
        total = float(np.sum(closest))
        if total > 0.0:
            chosen = int(rng.choice(n, p=closest / total))
        else:  # 所有点重合：再抽一个（允许重复中心，由空簇修复兜底）
            chosen = int(rng.integers(n))
        centers[index] = values[chosen]
        closest = np.minimum(closest, np.sum((values - centers[index]) ** 2, axis=1))
    return centers


def _lloyd(
    values: np.ndarray,
    centers: np.ndarray,
    max_iter: int,
    tol: float,
) -> tuple[np.ndarray, np.ndarray, int]:
    k = centers.shape[0]
    n = values.shape[0]
    labels = np.zeros(n, dtype=np.int64)
    used = 0
    for iteration in range(1, max_iter + 1):
        squared = np.sum((values[:, None, :] - centers[None, :, :]) ** 2, axis=2)
        new_labels = np.argmin(squared, axis=1).astype(np.int64) + 1
        counts = np.bincount(new_labels - 1, minlength=k)
        for empty in range(k):
            if counts[empty] != 0:
                continue
            assigned = squared[np.arange(n), new_labels - 1]
            movable = counts[new_labels - 1] > 1
            if not np.any(movable):
                break
            pick = int(np.argmax(np.where(movable, assigned, -1.0)))
            old = int(new_labels[pick]) - 1
            new_labels[pick] = empty + 1
            counts[old] -= 1
            counts[empty] += 1
        new_centers = np.empty_like(centers)
        for cluster in range(k):
            new_centers[cluster] = np.mean(values[new_labels == cluster + 1], axis=0)
        shift = float(np.max(np.sum((new_centers - centers) ** 2, axis=1)))
        changed = not np.array_equal(new_labels, labels)
        labels = new_labels
        centers = new_centers
        used = iteration
        if not changed or shift <= tol:
            break
    return labels, centers, used


def _inertia(values: np.ndarray, labels: np.ndarray, centers: np.ndarray) -> float:
    return float(np.sum((values - centers[labels - 1]) ** 2))


def _positive_int(value: Any, name: str) -> int:
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, (int, np.integer)):
        raise ClusterError(f"{name} 必须是正整数，收到 {value!r}")
    number = int(value)
    if number < 1:
        raise ClusterError(f"{name} 必须是正整数，收到 {value!r}")
    return number


def _non_negative_int(value: Any, name: str) -> int:
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, (int, np.integer)):
        raise ClusterError(f"{name} 必须是非负整数，收到 {value!r}")
    number = int(value)
    if number < 0:
        raise ClusterError(f"{name} 必须是非负整数，收到 {value!r}")
    return number
