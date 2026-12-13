"""网络布局：FR / KK / circle / layered 四种确定性布局（SIL-1225 / 计划 §6.4）。

覆盖 SIL-1196 行 46–52 的 7 个 igraph 网络图示例。本模块只做**纯 numpy 数值**：
输入节点 / 边，输出 :class:`~ggcore.layout.LayoutResult`——主表是节点表
（``x`` / ``y`` / ``label`` / ``radius`` / ``degree``），附加图层
``edges``（每条边一行，直接喂现有 ``geom_segment``）、``labels``（``geom_text``）
与 ``self_loops``。不注册 geom、不改 IR、不改渲染器。

坐标契约（口径写在 ``docs/notes/layout.md`` 的 NETWORK 一节）：

* 四种布局都先产出「单位间距」坐标：默认节点半径 0.5，布局保证
  ``dist(i, j) >= radius_i + radius_j - 1e-6``；最后按包围盒等比归一化到
  ``[-0.5, 0.5]``（位置与半径同除一个因子，比值不变），所以契约在归一化后仍成立；
* **确定性**：没有随机数、没有哈希序；初值是网格（FR / KK）或圆周（circle）/
  分层（layered），并列一律按输入下标 tie-break；同一输入在两个进程里逐字节相同
  （``tests/test_layout_network.py`` 真起两个子进程比 sha256）；
* **迭代轮数固定**：FR / KK 默认 50 轮。收敛判据是「连续 3 轮最大位移
  < 1e-3 个长度单位」，满足即提前退出——提前退出只取决于数值，不改变确定性；
* **大图**：FR 在节点数 > :data:`EXACT_PAIR_LIMIT` 时用「等距抽样的斥力源」
  近似全局斥力（抽样是确定性的）+ 空间网格上的近场精确斥力，把每轮代价从
  O(n²) 降到 O(n·m)，默认跑 :data:`LARGE_ITERATIONS` 轮；小图跑
  :data:`DEFAULT_ITERATIONS` 轮。两条路径都固定轮数、无随机数。
* **不重叠的保证**：布局后按「两半径之和 / 中心距」的最大需求比**一次性整体
  等比放大**（半径不动、位置放大）。等比放大不改变布局形状，但一次就消除全部
  穿透；默认半径 0.5 时就是「中心距 ≥ 1」。

退化输入的行为（``docs/notes/layout.md`` 有同一份说明）：

* **孤立点**：FR 正常参与斥力；KK 不进应力计算，布局后按输入顺序摆在主图
  外圈的圆周上；circle 正常入圆；layered 与无边节点一起留在第 0 层。
* **自环**：所有布局都忽略（不产生力、不改变层号），``degree`` 按端点计两次
  （与 igraph 一致），它们只出现在 ``self_loops`` 图层，不进 ``edges`` 图层。
* **重边**：FR 的吸引力按条数累加；KK 的最短路取最小权重；layered 的同向重边
  只算一次邻居关系。
* **同层全连接**：layered 的重心排序全部并列，按输入下标稳定排序，层内保持
  输入顺序（不会因为重心相同而抖动）。
"""

from __future__ import annotations

import heapq
from collections import deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from ggcore.layout import LayoutResult, assemble_table

__all__ = [
    "DEFAULT_ITERATIONS",
    "EXACT_PAIR_LIMIT",
    "KK_MAX_NODES",
    "LARGE_ITERATIONS",
    "NETWORK_LAYOUTS",
    "NetworkError",
    "NetworkGraph",
    "audit_network",
    "circle_positions",
    "edge_crossings",
    "fruchterman_reingold",
    "grid_positions",
    "kamada_kawai",
    "layered_positions",
    "network_graph",
    "network_layout",
]

#: 支持的布局名（含别名，见 :data:`_ALIASES`）。
NETWORK_LAYOUTS = ("fr", "kk", "circle", "layered")

_ALIASES = {
    "fr": "fr",
    "fruchterman_reingold": "fr",
    "fruchterman-reingold": "fr",
    "force": "fr",
    "force-directed": "fr",
    "force_directed": "fr",
    "kk": "kk",
    "kamada_kawai": "kk",
    "kamada-kawai": "kk",
    "stress": "kk",
    "circle": "circle",
    "circular": "circle",
    "in_circle": "circle",
    "layered": "layered",
    "sugiyama": "layered",
    "hierarchical": "layered",
    "tree": "layered",
}

#: FR / KK 的默认迭代轮数（固定；不是「跑到收敛为止」）。
DEFAULT_ITERATIONS = 50

#: 节点数不超过它就做精确 O(n²) 斥力；超过改用确定性的抽样远场。
EXACT_PAIR_LIMIT = 512

#: 大图时远场斥力的抽样源数量（等距抽样，确定性）。
_LANDMARK_SOURCES = 64

#: 大图的默认迭代轮数（每轮 O(n·m)；小图仍是 :data:`DEFAULT_ITERATIONS`）。
LARGE_ITERATIONS = 20

#: 大图近场斥力的截断半径（防止抽样远场漏掉局部斥力而导致塌缩）。
_LOCAL_REPULSION_CUTOFF = 1.5

#: 连续多少轮最大位移低于 ``_CONVERGENCE_TOL`` 判定收敛。
_CONVERGENCE_ROUNDS = 3
_CONVERGENCE_TOL = 1e-3

#: 判定 AC 收敛的「相邻两轮位置变化」阈值（stress majorization 用）。
_STRESS_TOL = 1e-9

#: KK 要建 n×n 最短路矩阵；超过这个规模显式报错并提示改用 FR。
KK_MAX_NODES = 1000

#: 相切 / 距离判定的容差。
_DIST_EPS = 1e-12

#: 分层布局的层间距（层内水平间距是 1，因此相邻层最近距离 ≥ 1.5）。
_LAYER_GAP = 1.5

#: 重心排序的固定扫描轮数（下 / 上交替）。
_ORDER_SWEEPS = 4

#: 分离时单个网格单元的对数上限；超过就显式报错（不静默降质）。
_MAX_PAIRS = 4_000_000

_INV_SQRT2 = 1.0 / np.sqrt(2.0)


class NetworkError(ValueError):
    """网络布局的输入 / 参数错误。"""


@dataclass(frozen=True, slots=True, eq=False)
class NetworkGraph:
    """规范化后的网络：标签、边、权重、顶点权重与（可选）层号。

    ``edges`` 是 ``(E, 2)`` 的 int64 下标表，带自环与重边；``weights`` 与
    ``edges`` 等长；``sizes`` 是每个顶点的权重（用于半径 / ``geom_point`` 的
    大小映射）；``layers`` 是 ``layered`` 布局的显式层号（没有就是 ``None``）。
    """

    labels: tuple[str, ...]
    edges: np.ndarray
    weights: np.ndarray
    sizes: np.ndarray
    layers: np.ndarray | None = None

    @property
    def n_nodes(self) -> int:
        return len(self.labels)

    @property
    def n_edges(self) -> int:
        return int(self.edges.shape[0])

    def degrees(self) -> np.ndarray:
        """每个顶点的关联边数（自环计两次，重边各算一条，与 igraph 一致）。"""
        if self.n_edges == 0:
            return np.zeros(self.n_nodes, dtype=np.float64)
        endpoints = self.edges.reshape(-1)
        return np.bincount(endpoints, minlength=self.n_nodes).astype(np.float64)

    def without_self_loops(self) -> tuple[np.ndarray, np.ndarray]:
        """返回去掉自环后的 ``(edges, weights)``（保序，重边保留）。"""
        mask = self.edges[:, 0] != self.edges[:, 1]
        return self.edges[mask], self.weights[mask]


def network_graph(
    nodes: Iterable[Any] | None = None,
    edges: Any = None,
    *,
    weights: Sequence[float] | np.ndarray | None = None,
    sizes: Sequence[float] | np.ndarray | None = None,
    layers: Sequence[int] | np.ndarray | None = None,
) -> NetworkGraph:
    """规范化输入：节点标签 / 边 / 权重 / 顶点权重 / 层号。

    Parameters
    ----------
    nodes:
        节点标签序列（转成字符串，重复标签报错）。``None`` 时从边里取：整数边
        取 ``0..max`` 的全部下标，字符串边取 ``sorted`` 后的唯一标签。
    edges:
        ``(E, 2)`` 的边表。元素可以是节点下标（整数）或标签（字符串）；``None``
        表示没有边（全孤立点）。自环与重边都保留。
    weights:
        边权；缺省全 1。必须非负且有限。
    sizes:
        顶点权重（用于半径 ∝ √size）；缺省全 1。必须为正且有限。
    layers:
        ``layered`` 布局的显式层号；非负整数，长度必须等于节点数。
    """
    if isinstance(nodes, str):
        raise NetworkError("nodes 是单个字符串；请传标签序列，例如 ['a', 'b']")
    raw_edges = (
        np.asarray(edges, dtype=object) if edges is not None else np.zeros((0, 2), dtype=object)
    )
    if raw_edges.size == 0:
        edge_rows: np.ndarray = np.zeros((0, 2), dtype=object)
    else:
        if raw_edges.ndim != 2 or raw_edges.shape[1] != 2:
            raise NetworkError(f"edges 必须是 (E, 2)，收到 {raw_edges.shape}")
        edge_rows = np.asarray(raw_edges, dtype=object)

    labels_given = nodes is not None
    labels = tuple(str(label) for label in nodes) if labels_given else ()
    if labels_given and len(set(labels)) != len(labels):
        raise NetworkError("节点标签不能重复")

    if edge_rows.size == 0:
        graph_edges = np.zeros((0, 2), dtype=np.int64)
    else:
        flat = [value for row in edge_rows for value in row]
        integer_flags = {
            isinstance(value, (int, np.integer)) and not isinstance(value, (bool, np.bool_))
            for value in flat
        }
        if True in integer_flags and False in integer_flags:
            raise NetworkError("edges 不能混用整数下标与标签")
        if True in integer_flags:
            graph_edges = np.asarray(edge_rows, dtype=np.int64)
            if labels_given:
                index_of = {label: index for index, label in enumerate(labels)}
                n_nodes = len(labels)
            else:
                n_nodes = int(graph_edges.max()) + 1
                labels = tuple(str(index) for index in range(n_nodes))
                index_of = {label: index for index, label in enumerate(labels)}
            if graph_edges.min() < 0:
                raise NetworkError("edges 里不能有负下标")
            if graph_edges.max() >= n_nodes:
                raise NetworkError(f"edges 的下标越界：最大 {graph_edges.max()} ≥ 节点数 {n_nodes}")
        else:
            edge_labels = [[str(value) for value in row] for row in edge_rows]
            flat_labels = [label for row in edge_labels for label in row]
            if not labels_given:
                labels = tuple(sorted(set(flat_labels)))
            index_of = {label: index for index, label in enumerate(labels)}
            unknown = sorted(set(flat_labels) - set(index_of))
            if unknown:
                raise NetworkError(f"edges 里有未声明的节点标签：{unknown[:5]}")
            graph_edges = np.asarray(
                [[index_of[row[0]], index_of[row[1]]] for row in edge_labels], dtype=np.int64
            )

    n = len(labels)
    if weights is None:
        edge_weights = np.ones(graph_edges.shape[0], dtype=np.float64)
    else:
        edge_weights = np.asarray(weights, dtype=np.float64).reshape(-1)
        if edge_weights.size != graph_edges.shape[0]:
            raise NetworkError(
                f"weights 长度 {edge_weights.size} 与边数 {graph_edges.shape[0]} 不一致"
            )
        if not np.all(np.isfinite(edge_weights)) or np.any(edge_weights < 0):
            raise NetworkError("weights 必须是非负有限数")

    if sizes is None:
        node_sizes = np.ones(n, dtype=np.float64)
    else:
        node_sizes = np.asarray(sizes, dtype=np.float64).reshape(-1)
        if node_sizes.size != n:
            raise NetworkError(f"sizes 长度 {node_sizes.size} 与节点数 {n} 不一致")
        if not np.all(np.isfinite(node_sizes)) or np.any(node_sizes <= 0):
            raise NetworkError("sizes 必须是正的有限数")

    if layers is None:
        layer_values = None
    else:
        layer_values = np.asarray(layers).reshape(-1)
        if layer_values.size != n:
            raise NetworkError(f"layers 长度 {layer_values.size} 与节点数 {n} 不一致")
        if layer_values.dtype.kind not in "iu":
            raise NetworkError("layers 必须是整数层号")
        layer_values = layer_values.astype(np.int64, copy=False)
        if np.any(layer_values < 0):
            raise NetworkError("layers 不能有负数")

    return NetworkGraph(
        labels=labels,
        edges=graph_edges,
        weights=edge_weights,
        sizes=node_sizes,
        layers=layer_values,
    )


# ---------------------------------------------------------------------------
# 初值
# ---------------------------------------------------------------------------


def grid_positions(n: int) -> np.ndarray:
    """确定性的网格初值：行主序，间距 1，整体居中；第 i 个点在第 i 格。"""
    if n <= 0:
        return np.zeros((0, 2), dtype=np.float64)
    cols = int(np.ceil(np.sqrt(n)))
    rows = int(np.ceil(n / cols))
    index = np.arange(n, dtype=np.float64)
    x = index % cols - (cols - 1) / 2.0
    y = index // cols - (rows - 1) / 2.0
    return np.column_stack([x, y])


def circle_positions(n: int) -> np.ndarray:
    """圆周布局：输入顺序从 12 点方向开始逆时针，相邻弦长恰为 1。"""
    if n <= 0:
        return np.zeros((0, 2), dtype=np.float64)
    if n == 1:
        return np.zeros((1, 2), dtype=np.float64)
    radius = 0.5 / np.sin(np.pi / n)
    theta = 2.0 * np.pi * np.arange(n, dtype=np.float64) / n - np.pi / 2.0
    return np.column_stack([radius * np.cos(theta), radius * np.sin(theta)])


# ---------------------------------------------------------------------------
# 空间网格：分离与审计共用
# ---------------------------------------------------------------------------


def _grid_cell_pairs(pos: np.ndarray, cell: float) -> tuple[np.ndarray, np.ndarray]:
    """空间网格里每个格子的 3×3 邻域点对（``left < right`` 的无序对）。

    用排序后的格子号 + ``np.repeat`` 展开邻域，避免逐点 Python 循环；所有下标
    都按稳定排序产生，跨进程一致。``cell`` 必须不小于可能相交点对的距离上限
    （本模块取 ``2·max_radius``），否则会漏掉点对。
    """
    n = pos.shape[0]
    empty = np.zeros(0, dtype=np.int64)
    if n < 2:
        return empty, empty
    origin = pos.min(axis=0)
    coords = np.floor((pos - origin) / cell).astype(np.int64)
    width = int(coords[:, 1].max()) + 1
    cell_id = coords[:, 0] * width + coords[:, 1]
    order = np.argsort(cell_id, kind="stable")
    sorted_nodes = order
    unique, first, counts = np.unique(cell_id[order], return_index=True, return_counts=True)
    rows = coords[:, 0]
    cols = coords[:, 1]

    left_parts: list[np.ndarray] = []
    right_parts: list[np.ndarray] = []
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            shifted = cell_id + dx * width + dy
            valid = (rows + dx >= 0) & (cols + dy >= 0)
            neighbour = np.searchsorted(unique, shifted)
            neighbour = np.minimum(neighbour, unique.size - 1)
            valid &= unique[neighbour] == shifted
            per_node = np.where(valid, counts[neighbour], 0)
            if not np.any(per_node):
                continue
            take = np.flatnonzero(per_node)
            per_node = per_node[take]
            total = int(per_node.sum())
            if total > _MAX_PAIRS:
                raise NetworkError("重叠分离的局部点对超过上限；布局坐标过于集中（请检查输入尺度）")
            left = np.repeat(take.astype(np.int64), per_node)
            base = np.repeat(first[neighbour[take]], per_node)
            cumulative = np.cumsum(per_node)
            offset = np.arange(total, dtype=np.int64) - np.repeat(cumulative - per_node, per_node)
            right = sorted_nodes[base + offset]
            keep = right > left
            if np.any(keep):
                left_parts.append(left[keep])
                right_parts.append(right[keep])
    if not left_parts:
        return empty, empty
    left = np.concatenate(left_parts)
    right = np.concatenate(right_parts)
    order = np.lexsort((right, left))
    return left[order], right[order]


def _repulsion_exact(pos: np.ndarray, k: float) -> np.ndarray:
    """O(n²) 斥力：``k²·(p_i−p_j)/|p_i−p_j|²``。"""
    delta = pos[:, None, :] - pos[None, :, :]
    dist2 = np.einsum("ijk,ijk->ij", delta, delta)
    np.fill_diagonal(dist2, np.inf)
    np.maximum(dist2, _DIST_EPS, out=dist2)
    return (delta * (k * k / dist2)[:, :, None]).sum(axis=1)


def _repulsion_landmarks(
    pos: np.ndarray, sources: np.ndarray, weight: float, k: float
) -> np.ndarray:
    """确定性抽样远场：每个抽样源代表 ``weight`` 个节点的斥力。"""
    n = pos.shape[0]
    source_pos = pos[sources]
    force = np.zeros_like(pos)
    chunk = 2048
    for start in range(0, n, chunk):
        stop = min(start + chunk, n)
        block = pos[start:stop]
        delta = block[:, None, :] - source_pos[None, :, :]
        dist2 = np.einsum("ijk,ijk->ij", delta, delta)
        local = np.arange(start, stop, dtype=np.int64)
        dist2 = np.where(local[:, None] == sources[None, :], np.inf, dist2)
        np.maximum(dist2, _DIST_EPS, out=dist2)
        force[start:stop] = (delta * (weight * k * k / dist2)[:, :, None]).sum(axis=1)
    return force


def _local_repulsion(pos: np.ndarray, k: float, cutoff: float) -> np.ndarray:
    """近场精确斥力：只算截断半径内的点对，补上抽样远场漏掉的局部斥力。"""
    force = np.zeros_like(pos)
    left, right = _grid_cell_pairs(pos, cutoff)
    if left.size == 0:
        return force
    delta = pos[left] - pos[right]
    dist2 = np.einsum("ij,ij->i", delta, delta)
    hit = dist2 <= cutoff * cutoff
    if not np.any(hit):
        return force
    left = left[hit]
    right = right[hit]
    delta = delta[hit]
    dist2 = np.maximum(dist2[hit], _DIST_EPS)
    pull = delta * (k * k / dist2)[:, None]
    force[:, 0] = np.bincount(left, weights=pull[:, 0], minlength=pos.shape[0]) - np.bincount(
        right, weights=pull[:, 0], minlength=pos.shape[0]
    )
    force[:, 1] = np.bincount(left, weights=pull[:, 1], minlength=pos.shape[0]) - np.bincount(
        right, weights=pull[:, 1], minlength=pos.shape[0]
    )
    return force


def _canonical_edges(edges: np.ndarray, weights: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """把边按 ``(min, max, weight)`` 排序：布局与边的输入顺序无关。"""
    if edges.shape[0] == 0:
        return edges, weights
    low = np.minimum(edges[:, 0], edges[:, 1])
    high = np.maximum(edges[:, 0], edges[:, 1])
    order = np.lexsort((weights, high, low))
    return edges[order], weights[order]


def _edge_attraction(
    n: int, edges: np.ndarray, weights: np.ndarray, pos: np.ndarray, k: float
) -> np.ndarray:
    """边的吸引力：``|p_u−p_v|²/k``，沿边方向；重边累加，自环忽略。"""
    force = np.zeros_like(pos)
    if edges.shape[0] == 0:
        return force
    u = edges[:, 0]
    v = edges[:, 1]
    delta = pos[u] - pos[v]
    dist = np.maximum(np.hypot(delta[:, 0], delta[:, 1]), _DIST_EPS)
    magnitude = weights * dist / k
    pull = delta * (magnitude / dist)[:, None]
    force[:, 0] = np.bincount(u, weights=-pull[:, 0], minlength=n) + np.bincount(
        v, weights=pull[:, 0], minlength=n
    )
    force[:, 1] = np.bincount(u, weights=-pull[:, 1], minlength=n) + np.bincount(
        v, weights=pull[:, 1], minlength=n
    )
    return force


def _fr_run(
    n: int,
    edges: np.ndarray,
    weights: np.ndarray,
    *,
    iterations: int,
    initial: np.ndarray | None,
) -> tuple[np.ndarray, bool, int]:
    if iterations < 1:
        raise NetworkError("iterations 至少为 1")
    if n == 0:
        return np.zeros((0, 2), dtype=np.float64), True, 0
    pos = grid_positions(n) if initial is None else np.array(initial, dtype=np.float64, copy=True)
    if pos.shape != (n, 2):
        raise NetworkError(f"initial 必须是 ({n}, 2)，收到 {pos.shape}")
    if not np.all(np.isfinite(pos)):
        raise NetworkError("initial 必须是有限数")

    edges, weights = _canonical_edges(edges, weights)
    sources = None
    if n > EXACT_PAIR_LIMIT:
        count = min(n, _LANDMARK_SOURCES)
        sources = np.unique(np.linspace(0, n - 1, count).round().astype(np.int64))

    k = 1.0
    temperature0 = 2.0
    calm = 0
    finished = 0
    for step in range(iterations):
        temperature = temperature0 * (1.0 - step / iterations)
        if sources is None:
            repulsion = _repulsion_exact(pos, k)
        else:
            repulsion = _repulsion_landmarks(
                pos, sources, n / float(sources.size), k
            ) + _local_repulsion(pos, k, _LOCAL_REPULSION_CUTOFF)
        force = repulsion + _edge_attraction(n, edges, weights, pos, k)
        magnitude = np.hypot(force[:, 0], force[:, 1])
        scale = np.minimum(1.0, temperature / np.maximum(magnitude, _DIST_EPS))
        step_x = force[:, 0] * scale
        step_y = force[:, 1] * scale
        pos[:, 0] += step_x
        pos[:, 1] += step_y
        finished = step + 1
        displacement = float(np.max(np.hypot(step_x, step_y)))
        if displacement < _CONVERGENCE_TOL:
            calm += 1
            if calm >= _CONVERGENCE_ROUNDS:
                break
        else:
            calm = 0
    return pos, calm >= _CONVERGENCE_ROUNDS, finished


def _normalise_edges(n: int, edges: Any) -> np.ndarray:
    """公共函数用的边界检查：``(E, 2)`` int64，下标在 ``[0, n)``。"""
    if edges is None:
        return np.zeros((0, 2), dtype=np.int64)
    array = np.asarray(edges)
    if array.size == 0:
        return np.zeros((0, 2), dtype=np.int64)
    if array.ndim != 2 or array.shape[1] != 2:
        raise NetworkError(f"edges 必须是 (E, 2)，收到 {array.shape}")
    if array.dtype.kind not in "iu":
        raise NetworkError("edges 必须是整数下标；标签边请用 network_graph() 规范化")
    array = array.astype(np.int64, copy=False)
    if array.min() < 0 or array.max() >= n:
        raise NetworkError(f"edges 的下标必须在 [0, {n}) 内")
    return array


def _normalise_weights(edges: np.ndarray, weights: Any) -> np.ndarray:
    if weights is None:
        return np.ones(edges.shape[0], dtype=np.float64)
    array = np.asarray(weights, dtype=np.float64).reshape(-1)
    if array.size != edges.shape[0]:
        raise NetworkError("weights 长度与边数不一致")
    if not np.all(np.isfinite(array)) or np.any(array < 0):
        raise NetworkError("weights 必须是非负有限数")
    return array


def fruchterman_reingold(
    n: int,
    edges: Any = None,
    weights: Sequence[float] | None = None,
    *,
    iterations: int = DEFAULT_ITERATIONS,
    initial: Any = None,
) -> np.ndarray:
    """Fruchterman–Reingold 布局，返回 ``(n, 2)`` 的位置。

    小图（n ≤ :data:`EXACT_PAIR_LIMIT`）用精确 O(n²) 斥力；大图用等距抽样的
    远场近似（确定性）+ 精确边吸引力。迭代固定，连续 3 轮最大位移 < 1e-3
    就提前收敛。
    """
    if n < 0:
        raise NetworkError("n 不能为负")
    edge_array = _normalise_edges(n, edges)
    weight_array = _normalise_weights(edge_array, weights)
    start = None if initial is None else np.asarray(initial, dtype=np.float64)
    pos, _, _ = _fr_run(n, edge_array, weight_array, iterations=iterations, initial=start)
    return pos


# ---------------------------------------------------------------------------
# KK：最短路 + stress majorization
# ---------------------------------------------------------------------------


def _shortest_paths(n: int, edges: np.ndarray, weights: np.ndarray) -> np.ndarray:
    """全源最短路：全 1 权重走 BFS，否则逐源 Dijkstra（返回 float64 矩阵）。"""
    adjacency: list[list[tuple[int, float]]] = [[] for _ in range(n)]
    for (u, v), w in zip(edges.tolist(), weights.tolist(), strict=True):
        if u == v:
            continue
        adjacency[u].append((v, float(w)))
        adjacency[v].append((u, float(w)))
    # 邻居按 (下标, 权重) 排序：Dijkstra / BFS 的浮点累加顺序与输入边序无关。
    for peers in adjacency:
        peers.sort(key=lambda item: (item[0], item[1]))
    unweighted = bool(np.all(weights == 1.0)) if weights.size else True
    distances = np.full((n, n), np.inf, dtype=np.float64)
    for source in range(n):
        distances[source, source] = 0.0
        if unweighted:
            queue = deque([source])
            while queue:
                node = queue.popleft()
                base = distances[source, node] + 1.0
                for neighbour, _weight in adjacency[node]:
                    if base < distances[source, neighbour]:
                        distances[source, neighbour] = base
                        queue.append(neighbour)
        else:
            heap = [(0.0, source)]
            while heap:
                current, node = heapq.heappop(heap)
                if current > distances[source, node]:
                    continue
                for neighbour, weight in adjacency[node]:
                    candidate = current + weight
                    if candidate < distances[source, neighbour]:
                        distances[source, neighbour] = candidate
                        heapq.heappush(heap, (candidate, neighbour))
    return distances


def _kk_run(
    n: int,
    edges: np.ndarray,
    weights: np.ndarray,
    *,
    iterations: int,
    initial: np.ndarray | None,
) -> tuple[np.ndarray, bool, int]:
    if n > KK_MAX_NODES:
        raise NetworkError(
            f"KK 需要 {n}×{n} 最短路矩阵，节点数上限是 {KK_MAX_NODES}；"
            "大图请改用 layout='fr'（或 'layered' / 'circle'）"
        )
    if iterations < 1:
        raise NetworkError("iterations 至少为 1")
    if n == 0:
        return np.zeros((0, 2), dtype=np.float64), True, 0
    distances = _shortest_paths(n, edges, weights)
    finite = np.isfinite(distances)
    isolated = finite.sum(axis=1) <= 1
    main = np.flatnonzero(~isolated)
    if main.size == 0:
        return circle_positions(n), True, 0

    pos = grid_positions(n) if initial is None else np.array(initial, dtype=np.float64, copy=True)
    if pos.shape != (n, 2):
        raise NetworkError(f"initial 必须是 ({n}, 2)，收到 {pos.shape}")
    if not np.all(np.isfinite(pos)):
        raise NetworkError("initial 必须是有限数")

    sub = distances[np.ix_(main, main)]
    if np.isfinite(sub).any():
        finite_max = float(np.max(sub[np.isfinite(sub)]))
    else:
        finite_max = 1.0
    sub = np.where(np.isfinite(sub), sub, finite_max * 1.05 + 1.0)
    np.fill_diagonal(sub, 0.0)
    weight = 1.0 / np.maximum(sub, 1e-12) ** 2
    np.fill_diagonal(weight, 0.0)
    row_sum = weight.sum(axis=1)
    row_sum = np.where(row_sum > 0.0, row_sum, 1.0)
    sub_pos = pos[main]
    calm = 0
    finished = 0
    for step in range(iterations):
        delta = sub_pos[:, None, :] - sub_pos[None, :, :]
        current = np.maximum(np.hypot(delta[:, :, 0], delta[:, :, 1]), 1e-12)
        target = sub_pos[None, :, :] + sub[:, :, None] * delta / current[:, :, None]
        updated = (weight[:, :, None] * target).sum(axis=1) / row_sum[:, None]
        shift = float(
            np.max(np.hypot(updated[:, 0] - sub_pos[:, 0], updated[:, 1] - sub_pos[:, 1]))
        )
        sub_pos = updated
        finished = step + 1
        if shift < _STRESS_TOL:
            calm += 1
            if calm >= _CONVERGENCE_ROUNDS:
                break
        else:
            calm = 0
    pos[main] = sub_pos
    ring_radius = float(np.max(np.hypot(sub_pos[:, 0], sub_pos[:, 1]))) + 1.0
    ring = np.flatnonzero(isolated)
    for rank, index in enumerate(ring):
        angle = 2.0 * np.pi * rank / max(int(ring.size), 1) - np.pi / 2.0
        pos[index, 0] = ring_radius * np.cos(angle)
        pos[index, 1] = ring_radius * np.sin(angle)
    return pos, calm >= _CONVERGENCE_ROUNDS, finished


def kamada_kawai(
    n: int,
    edges: Any = None,
    weights: Sequence[float] | None = None,
    *,
    iterations: int = DEFAULT_ITERATIONS,
    initial: Any = None,
) -> np.ndarray:
    """Kamada–Kawai（stress majorization）布局，返回 ``(n, 2)`` 的位置。

    最短路：全 1 权重用 BFS，带权用逐源 Dijkstra。孤立点不进应力计算，布局后
    按输入顺序摆在主图外圈的圆周上。节点数超过 :data:`KK_MAX_NODES` 显式报错。
    """
    if n < 0:
        raise NetworkError("n 不能为负")
    edge_array = _normalise_edges(n, edges)
    weight_array = _normalise_weights(edge_array, weights)
    start = None if initial is None else np.asarray(initial, dtype=np.float64)
    pos, _, _ = _kk_run(n, edge_array, weight_array, iterations=iterations, initial=start)
    return pos


# ---------------------------------------------------------------------------
# 分层（Sugiyama 的最小子集：最长路径分层 + 重心排序）
# ---------------------------------------------------------------------------


def _dfs_layers(n: int, edges: np.ndarray) -> np.ndarray:
    """用迭代 DFS 给 DAG 分层；回边（指向灰色点）忽略，环路因此有确定解。"""
    neighbours: list[list[int]] = [[] for _ in range(n)]
    for u, v in edges.tolist():
        if u != v:
            neighbours[u].append(v)
    #: 只保留非回边（DFS 树边 / 前向边 / 横叉边），环因此被确定性地打断。
    adjacency: list[list[int]] = [[] for _ in range(n)]
    color = np.zeros(n, dtype=np.int8)  # 0 白、1 灰、2 黑
    postorder: list[int] = []
    for root in range(n):
        if color[root]:
            continue
        color[root] = 1
        stack: list[tuple[int, int]] = [(root, 0)]
        while stack:
            node, position = stack[-1]
            if position < len(neighbours[node]):
                neighbour = neighbours[node][position]
                stack[-1] = (node, position + 1)
                if color[neighbour] == 0:
                    color[neighbour] = 1
                    adjacency[node].append(neighbour)
                    stack.append((neighbour, 0))
                elif color[neighbour] == 2:
                    adjacency[node].append(neighbour)
            else:
                color[node] = 2
                postorder.append(node)
                stack.pop()
    order = postorder[::-1]
    layer = np.zeros(n, dtype=np.int64)
    for u in order:
        for v in adjacency[u]:
            if layer[v] < layer[u] + 1:
                layer[v] = layer[u] + 1
    return layer


def _layer_orders(
    n: int,
    edges: np.ndarray,
    layer: np.ndarray,
    *,
    sweeps: int,
) -> dict[int, list[int]]:
    """层内顺序：按重心做 ``sweeps`` 轮上下扫描，并列按输入下标稳定排序。"""
    levels = int(layer.max()) + 1 if n else 0
    order: dict[int, list[int]] = {level: [] for level in range(levels)}
    for index in range(n):
        order[int(layer[index])].append(index)
    neighbours: list[list[int]] = [[] for _ in range(n)]
    for u, v in edges.tolist():
        if u == v or layer[u] == layer[v]:
            continue
        neighbours[u].append(int(v))
        neighbours[v].append(int(u))

    for sweep in range(sweeps):
        downward = sweep % 2 == 0
        targets = range(1, levels) if downward else range(levels - 2, -1, -1)
        for level in targets:
            reference = order.get(level - 1 if downward else level + 1, [])
            rank = {node: position for position, node in enumerate(reference)}
            current = order[level]
            barycenter: dict[int, float] = {}
            for position, node in enumerate(current):
                values = [rank[value] for value in neighbours[node] if value in rank]
                barycenter[node] = float(np.mean(values)) if values else float(position)
            current.sort(key=lambda node: (barycenter[node], node))
    return order


def _layered_run(
    n: int,
    edges: np.ndarray,
    *,
    layers: np.ndarray | None,
    sweeps: int,
) -> tuple[np.ndarray, np.ndarray, tuple[int, ...]]:
    if n == 0:
        return np.zeros((0, 2), dtype=np.float64), np.zeros(0, dtype=np.int64), ()
    layer = (
        np.array(layers, dtype=np.int64, copy=True) if layers is not None else _dfs_layers(n, edges)
    )
    order = _layer_orders(n, edges, layer, sweeps=sweeps)
    levels = int(layer.max()) + 1
    pos = np.zeros((n, 2), dtype=np.float64)
    placement: list[int] = []
    for level in range(levels):
        nodes = order[level]
        width = len(nodes)
        for position, node in enumerate(nodes):
            pos[node, 0] = position - (width - 1) / 2.0
            pos[node, 1] = (levels - 1) / 2.0 - level
            placement.append(node)
    pos[:, 1] *= _LAYER_GAP
    return pos, layer, tuple(placement)


def layered_positions(
    n: int,
    edges: Any = None,
    *,
    layers: Sequence[int] | np.ndarray | None = None,
    sweeps: int = _ORDER_SWEEPS,
) -> np.ndarray:
    """分层布局：最长路径分层 + 固定轮数的重心排序，返回 ``(n, 2)`` 位置。"""
    if n < 0:
        raise NetworkError("n 不能为负")
    if sweeps < 0:
        raise NetworkError("sweeps 不能为负")
    edge_array = _normalise_edges(n, edges)
    layer = None
    if layers is not None:
        layer = np.asarray(layers).reshape(-1)
        if layer.size != n:
            raise NetworkError("layers 长度与节点数不一致")
        if layer.dtype.kind not in "iu" or np.any(layer < 0):
            raise NetworkError("layers 必须是非负整数")
        layer = layer.astype(np.int64, copy=False)
    pos, _, _ = _layered_run(n, edge_array, layers=layer, sweeps=sweeps)
    return pos


# ---------------------------------------------------------------------------
# 分开重叠 + 归一化
# ---------------------------------------------------------------------------


def _separation_cell(radii: np.ndarray) -> float:
    """网格边长：正好是可能相交点对的距离上限（两半径之和）。"""
    if radii.size == 0:
        return 1.0
    return max(2.0 * float(np.max(radii)), 1e-9)


def _separate_overlaps(pos: np.ndarray, radii: np.ndarray) -> tuple[np.ndarray, float]:
    """保证任意两节点中心距 ≥ 两半径之和；返回 ``(新位置, 分离前最大穿透)``。

    做法是**一次整体等比放大**：空间网格（边长 = 两半径之和的上限）枚举出所有
    可能相交的点对，取最大需求比 ``(r_i+r_j)/dist`` 作为放大因子。位置放大、
    半径不动，所以一次就消除全部穿透；等比放大不改变布局形状与相对位置。
    """
    n = pos.shape[0]
    if n < 2:
        return pos, 0.0
    cell = _separation_cell(radii)
    left, right = _grid_cell_pairs(pos, cell)
    if left.size == 0:
        return pos, 0.0
    distance = np.hypot(pos[left, 0] - pos[right, 0], pos[left, 1] - pos[right, 1])
    needed = radii[left] + radii[right]
    coincident = distance < _DIST_EPS
    if coincident.any():
        # 完全重合的点对等比放大救不回来（0 × s = 0）：先按输入下标给的
        # 黄金角方向确定性拆开，再由下面的整体放大消掉剩余穿透。
        touched = np.unique(np.concatenate([left[coincident], right[coincident]]))
        angles = (touched.astype(np.float64) * 0.6180339887498949 % 1.0) * (2.0 * np.pi)
        pos = np.array(pos, dtype=np.float64, copy=True)
        pos[touched, 0] += 0.5 * np.cos(angles)
        pos[touched, 1] += 0.5 * np.sin(angles)
        left, right = _grid_cell_pairs(pos, cell)
        distance = np.hypot(pos[left, 0] - pos[right, 0], pos[left, 1] - pos[right, 1])
        needed = radii[left] + radii[right]
    overlap = needed - distance
    worst = float(max(float(overlap.max()), 0.0))
    ratio = float(np.max(needed / np.maximum(distance, _DIST_EPS)))
    if ratio <= 1.0 + 1e-12:
        return pos, worst
    return pos * (ratio * (1.0 + 1e-12)), worst


def _node_radii(
    n: int,
    sizes: np.ndarray,
    node_radius: float | Sequence[float] | None,
) -> np.ndarray:
    """节点半径：显式值按原样；否则 ``0.5·√(size/max(size))``。"""
    if node_radius is not None:
        radii = np.asarray(node_radius, dtype=np.float64).reshape(-1)
        if radii.size == 1:
            radii = np.full(n, float(radii[0]), dtype=np.float64)
        if radii.size != n:
            raise NetworkError(f"node_radius 长度 {radii.size} 与节点数 {n} 不一致")
        if not np.all(np.isfinite(radii)) or np.any(radii <= 0):
            raise NetworkError("node_radius 必须是正的有限数")
        return radii
    if n == 0:
        return np.zeros(0, dtype=np.float64)
    return 0.5 * np.sqrt(sizes / float(sizes.max()))


# ---------------------------------------------------------------------------
# 审计工具
# ---------------------------------------------------------------------------


def edge_crossings(
    pos: np.ndarray,
    edges: np.ndarray,
    radii: np.ndarray,
    *,
    clearance: float = 0.0,
) -> int:
    """统计「边穿过无关节点圆」的条数（软断言，越小越好）。

    对每条边逐点算「点到线段距离」，只统计既不是端点、距离又小于
    ``radius_j + clearance`` 的节点；自环跳过。O(E·V)，只建议在示例规模用。
    """
    total = 0
    for u, v in np.asarray(edges, dtype=np.int64).tolist():
        if u == v:
            continue
        start = pos[u]
        end = pos[v]
        direction = end - start
        length2 = float(direction @ direction)
        if length2 <= 0.0:
            continue
        offset = pos - start
        t = np.clip((offset @ direction) / length2, 0.0, 1.0)
        closest = start + t[:, None] * direction
        distance = np.hypot(pos[:, 0] - closest[:, 0], pos[:, 1] - closest[:, 1])
        distance[[u, v]] = np.inf
        if np.any(distance < radii + clearance):
            total += 1
    return total


def audit_network(
    result: LayoutResult,
    *,
    clearance: float = 0.0,
) -> dict[str, float]:
    """对 ``network_layout`` 的结果做几何审计（示例 / 测试共用）。"""
    table = result.table
    if table.nrows == 0:
        return {"min_distance": float("inf"), "max_overlap": 0.0, "edge_crossings": 0.0}
    pos = np.column_stack([table.column("x").values, table.column("y").values])
    radii = table.column("radius").values
    edges_table = result.layers.get("edges")
    left, right = _grid_cell_pairs(pos, _separation_cell(radii))
    if left.size:
        distance = np.hypot(pos[left, 0] - pos[right, 0], pos[left, 1] - pos[right, 1])
        overlap = radii[left] + radii[right] - distance
        min_distance = float(distance.min())
        max_overlap = float(max(float(overlap.max()), 0.0))
    else:
        min_distance = float("inf")
        max_overlap = 0.0
    crossings = 0
    if edges_table is not None and edges_table.nrows:
        edges = np.column_stack(
            [
                edges_table.column("from").values.astype(np.int64),
                edges_table.column("to").values.astype(np.int64),
            ]
        )
        crossings = edge_crossings(pos, edges, radii, clearance=clearance)
    return {
        "min_distance": min_distance,
        "max_overlap": max_overlap,
        "edge_crossings": float(crossings),
    }


# ---------------------------------------------------------------------------
# 总入口
# ---------------------------------------------------------------------------


def _normalise_layout(layout: str) -> str:
    key = str(layout).strip().lower().replace(" ", "_").replace("-", "_")
    if key not in _ALIASES:
        raise NetworkError(f"未知的网络布局 {layout!r}；可用：{', '.join(NETWORK_LAYOUTS)}")
    return _ALIASES[key]


def network_layout(
    nodes: Iterable[Any] | NetworkGraph | None = None,
    edges: Any = None,
    *,
    layout: str = "fr",
    weights: Sequence[float] | np.ndarray | None = None,
    sizes: Sequence[float] | np.ndarray | None = None,
    layers: Sequence[int] | np.ndarray | None = None,
    iterations: int | None = None,
    node_radius: float | Sequence[float] | None = None,
    separate: bool = True,
    normalize: bool = True,
    initial: Any = None,
) -> LayoutResult:
    """网络布局总入口：四种布局，统一输出节点表 + 边表。

    Parameters
    ----------
    nodes, edges, weights, sizes, layers:
        见 :func:`network_graph`；也可以把 :class:`NetworkGraph` 直接当
        ``nodes`` 传进来。
    layout:
        ``"fr"`` / ``"kk"`` / ``"circle"`` / ``"layered"``（以及常见别名）。
    iterations:
        FR / KK 的迭代轮数。缺省：小图（n ≤ :data:`EXACT_PAIR_LIMIT`）与 KK 用
        :data:`DEFAULT_ITERATIONS`，大图 FR 用 :data:`LARGE_ITERATIONS`。都是
        固定值，与运行环境无关。
    node_radius:
        节点半径（布局单位）。缺省 ``0.5·√(size/max(size))``；契约是
        「中心距 ≥ 两半径之和」，``separate=True`` 时由空间网格分离保证。
    separate:
        是否做重叠分离（默认开）。关闭时由布局算法本身决定间距。
    normalize:
        是否把结果等比归一化到 ``[-0.5, 0.5]``（位置与半径同除一个因子）。
    initial:
        可选的 ``(n, 2)`` 初值（只对 FR / KK 生效；缺省网格）。

    Returns
    -------
    LayoutResult
        主表列：``x`` / ``y`` / ``label`` / ``size`` / ``radius`` / ``degree``
        （``layered`` 多一列 ``layer``）；图层 ``edges``（``x`` / ``y`` /
        ``xend`` / ``yend`` / ``weight`` / ``from`` / ``to``）、``labels`` 与
        ``self_loops``。``meta`` 里有迭代轮数、是否收敛、重叠残差等审计数字。
    """
    if isinstance(nodes, NetworkGraph):
        if edges is not None or weights is not None or sizes is not None or layers is not None:
            raise NetworkError("传 NetworkGraph 时不要再传 edges / weights / sizes / layers")
        graph = nodes
    else:
        graph = network_graph(nodes, edges, weights=weights, sizes=sizes, layers=layers)

    kind = _normalise_layout(layout)
    n = graph.n_nodes
    if iterations is None:
        iterations = (
            DEFAULT_ITERATIONS if kind == "kk" or n <= EXACT_PAIR_LIMIT else LARGE_ITERATIONS
        )
    if iterations < 1:
        raise NetworkError("iterations 至少为 1")
    edge_rows, edge_weights = graph.without_self_loops()
    placement: tuple[int, ...] = ()
    start = None if initial is None else np.asarray(initial, dtype=np.float64)
    if kind == "circle":
        pos = circle_positions(n)
        algorithm_layers = graph.layers
        finished, converged = 0, True
    elif kind == "layered":
        pos, algorithm_layers, placement = _layered_run(
            n, edge_rows, layers=graph.layers, sweeps=_ORDER_SWEEPS
        )
        finished, converged = 0, True
    elif kind == "kk":
        pos, converged, finished = _kk_run(
            n, edge_rows, edge_weights, iterations=iterations, initial=start
        )
        algorithm_layers = graph.layers
    else:
        pos, converged, finished = _fr_run(
            n, edge_rows, edge_weights, iterations=iterations, initial=start
        )
        algorithm_layers = graph.layers

    radii = _node_radii(n, graph.sizes, node_radius)
    separation_excess = 0.0
    if separate and n > 1:
        pos, separation_excess = _separate_overlaps(pos, radii)

    if normalize and n:
        low = np.min(pos - radii[:, None], axis=0)
        high = np.max(pos + radii[:, None], axis=0)
        pos = pos - (low + high) / 2.0
        span = float(np.max(high - low))
        if span > 0.0:
            pos = pos / span
            radii = radii / span

    degree = graph.degrees()
    columns: dict[str, Any] = {
        "x": pos[:, 0] if n else np.zeros(0),
        "y": pos[:, 1] if n else np.zeros(0),
        "label": list(graph.labels),
        "size": graph.sizes,
        "radius": radii,
        "degree": degree,
    }
    if algorithm_layers is not None:
        columns["layer"] = np.asarray(algorithm_layers, dtype=np.float64)
    table = assemble_table(columns)

    if n:
        bounds = (
            float(np.min(pos[:, 0] - radii)),
            float(np.min(pos[:, 1] - radii)),
            float(np.max(pos[:, 0] + radii)),
            float(np.max(pos[:, 1] + radii)),
        )
    else:
        bounds = (0.0, 0.0, 0.0, 0.0)

    from_index = edge_rows[:, 0] if edge_rows.size else np.zeros(0, dtype=np.int64)
    to_index = edge_rows[:, 1] if edge_rows.size else np.zeros(0, dtype=np.int64)
    edge_table = assemble_table(
        {
            "x": pos[from_index, 0] if from_index.size else np.zeros(0),
            "y": pos[from_index, 1] if from_index.size else np.zeros(0),
            "xend": pos[to_index, 0] if to_index.size else np.zeros(0),
            "yend": pos[to_index, 1] if to_index.size else np.zeros(0),
            "weight": edge_weights,
            "from": from_index.astype(np.float64),
            "to": to_index.astype(np.float64),
        }
    )
    if graph.n_edges:
        self_mask = graph.edges[:, 0] == graph.edges[:, 1]
    else:
        self_mask = np.zeros(0, dtype=bool)
    self_edges = graph.edges[self_mask]
    self_table = assemble_table(
        {
            "x": pos[self_edges[:, 0], 0] if self_edges.size else np.zeros(0),
            "y": pos[self_edges[:, 0], 1] if self_edges.size else np.zeros(0),
            "weight": graph.weights[self_mask] if self_edges.size else np.zeros(0),
        }
    )
    labels_table = assemble_table(
        {
            "x": columns["x"].copy() if n else np.zeros(0),
            "y": columns["y"].copy() if n else np.zeros(0),
            "label": list(graph.labels),
            "degree": degree,
        }
    )

    self_loops = int(np.count_nonzero(self_mask)) if graph.n_edges else 0
    if graph.n_edges:
        duplicated = int(graph.n_edges - np.unique(graph.edges, axis=0).shape[0])
    else:
        duplicated = 0
    isolated = int(np.count_nonzero(degree == 0)) if n else 0
    meta: dict[str, Any] = {
        "layout": kind,
        "iterations": finished,
        "converged": converged,
        "n_nodes": n,
        "n_edges": graph.n_edges,
        "self_loops": self_loops,
        "duplicate_edges": duplicated,
        "isolated": isolated,
        "max_radius": float(radii.max()) if n else 0.0,
        "overlap_before_separation": float(separation_excess),
        "initial": "custom" if initial is not None else ("grid" if kind in ("fr", "kk") else kind),
    }
    if algorithm_layers is not None and np.asarray(algorithm_layers).size:
        counts = np.bincount(
            np.asarray(algorithm_layers, dtype=np.int64),
            minlength=int(algorithm_layers.max()) + 1,
        )
        meta["nodes_per_layer"] = tuple(int(value) for value in counts)

    return LayoutResult(
        table=table,
        bounds=bounds,
        order=placement,
        kind="network",
        layers={"edges": edge_table, "labels": labels_table, "self_loops": self_table},
        meta=meta,
    )
