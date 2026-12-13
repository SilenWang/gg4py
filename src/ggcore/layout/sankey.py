"""B3-SANKEY · 桑基 / 冲积布局（纯 numpy；计划 §6.3，6 例）。

输入是**有向无环的流量图**：每条链路 ``(source, target, value)``，节点按 ``layer``
分列。本模块只算坐标（节点矩形 + 流量带多边形 + 端口几何），不构造 ggplot、
不新增 geom / IR / 渲染器；绘制走现有 ``geom_rect`` / ``geom_polygon`` /
``geom_text``（与 TREEMAP / VENN / PACK 同一套契约）。

坐标契约（与 ``docs/notes/layout.md`` §11 一致）：

- 画布默认 ``xlim = ylim = (0, 1)``。第 ``l`` 列的节点左边界是
  ``xmin + l·(span − width)/(L−1)``，``width`` 是节点宽（``node_width``）。
- **纵向比例**：全局只有一个比例 ``ky``——节点高度 = ``node_value · ky``、流量带
  厚度 = ``value · ky``，所以「流量带宽严格等于计数比例」是**同一个常数**意义下
  的严格等式，不是逐列各自归一化。``ky`` 取各列都放得下的最大值：
  ``ky = min_l (H − gap·(k_l − 1)) / Σ_l value``。
- 每列**整体垂直居中**：列内容高 ``ky·Σvalue + gap·(k_l−1)``，从
  ``ymin + (H + content)/2`` 往下摞；列内节点从**上往下**按当前顺序排列。
- 端口：出边在节点右边界、入边在左边界；节点内按「对端在它自己列里的顺序位置」
  排，并列再看对端 id、最后看链路 id。两侧各自垂直居中；节点值取
  ``max(入, 出)``，所以不平衡的节点会在较小的一侧留白（残差写进
  ``meta["imbalance"]``）。
- 流量带 = 一条水平切线的三次 Bézier 上沿 + 反向的下沿，用
  :func:`ggcore.layout.tessellate` 按弦高误差离散；``max_chord_error`` 与坐标
  同单位（默认 ``5e-4``，按 288 pt 面板折算 ≈ 0.14 pt）。

分层 + 重心排序：

- 未显式给 ``layers`` 时按**最长路径**分层（源点在第 0 列），DAG 用 Kahn 拓扑序
  判定；有环直接报错。
- 同层顺序用 Sugiyama 的重心法：先自左向右按前驱位置（按 link value 加权）排，
  再自右向左按后继排，最多 ``max_iterations`` 轮；**并列按 (重心值, 输入索引)
  稳定排序**（``np.lexsort``，与遍历历史无关），最终取交叉数最少的那一轮（并列
  取更晚的一轮——也就是收敛到的固定点）。交叉数只统计**相邻两列之间**的链路。
- ``order="input"`` 保留输入顺序（冲积图的类别顺序有语义时用它）。

冲积图（alluvial）不是另一种布局：:func:`alluvial_layout` 把宽表按相邻两列
计数成链路，再调用同一套引擎，所以坐标、端口与验收口径完全一样。

numpy-only：只 import 标准库 + numpy + ``ggcore.data`` / ``ggcore.layout`` 骨架。

    >>> result = sankey_layout([("coal", "power", 3.0), ("gas", "power", 1.0)])
    >>> result.kind
    'sankey'
    >>> result.table.nrows
    3
    >>> result.layer("links").nrows
    2
"""

from __future__ import annotations

import heapq
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Any

import numpy as np

from ggcore.data import ColumnTable
from ggcore.layout import LayoutResult, assemble_table, tessellate

__all__ = [
    "Ordering",
    "SankeyError",
    "SankeyGraph",
    "alluvial_layout",
    "barycenter_order",
    "link_crossings",
    "sankey_layout",
]


class SankeyError(ValueError):
    """桑基 / 冲积布局的入参错误或退化几何。"""


# ---------------------------------------------------------------------------
# 输入归一化
# ---------------------------------------------------------------------------


def _link_rows(links: Any) -> list[tuple[str, str, float]]:
    """把三种输入形态统一成 ``[(source, target, value), ...]``（保持输入顺序）。"""
    if isinstance(links, ColumnTable):
        missing = [name for name in ("source", "target", "value") if name not in links.names]
        if missing:
            raise SankeyError(f"links 表缺少列：{', '.join(missing)}")
        sources = links.column("source").values.tolist()
        targets = links.column("target").values.tolist()
        values = links.column("value").values.tolist()
        rows = list(zip(sources, targets, values, strict=True))
    elif isinstance(links, Mapping):
        missing = [name for name in ("source", "target", "value") if name not in links]
        if missing:
            raise SankeyError(f"links 映射缺少列：{', '.join(missing)}")
        sources = np.asarray(links["source"]).tolist()
        targets = np.asarray(links["target"]).tolist()
        values = np.asarray(links["value"]).tolist()
        if not (len(sources) == len(targets) == len(values)):
            raise SankeyError(
                f"links 的 source / target / value 长度不一致："
                f"{len(sources)} / {len(targets)} / {len(values)}"
            )
        rows = list(zip(sources, targets, values, strict=True))
    else:
        try:
            rows = [tuple(row) for row in links]
        except TypeError:
            raise SankeyError(
                "links 只接受 ColumnTable、{source, target, value} 映射"
                "或 (source, target, value) 序列"
            ) from None
        for row in rows:
            if len(row) != 3:
                raise SankeyError(f"每条链路必须是 (source, target, value)，收到 {row!r}")

    cleaned: list[tuple[str, str, float]] = []
    for source, target, value in rows:
        for end in (source, target):
            if not isinstance(end, str):
                raise SankeyError(f"节点名必须是 str，收到 {type(end).__name__}: {end!r}")
            if not end:
                raise SankeyError("节点名不能是空字符串")
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            raise SankeyError(f"链路值必须是数值，收到 {value!r}") from None
        if not np.isfinite(numeric):
            raise SankeyError(f"链路值必须是有限数，收到 {value!r}")
        if numeric <= 0.0:
            raise SankeyError(f"链路值必须为正，收到 {value!r}（零宽流量带不是合法几何）")
        cleaned.append((source, target, numeric))
    if not cleaned:
        raise SankeyError("links 不能为空")
    return cleaned


def _aggregate(rows: Sequence[tuple[str, str, float]]) -> tuple[list[str], list[str], list[float]]:
    """同一 ``(source, target)`` 的链路求和；保持首次出现的顺序。"""
    position: dict[tuple[str, str], int] = {}
    sources: list[str] = []
    targets: list[str] = []
    values: list[float] = []
    for source, target, value in rows:
        key = (source, target)
        index = position.get(key)
        if index is None:
            position[key] = len(sources)
            sources.append(source)
            targets.append(target)
            values.append(value)
        else:
            values[index] += value
    return sources, targets, values


def _node_order(
    sources: Sequence[str], targets: Sequence[str], nodes: Sequence[str] | None
) -> tuple[str, ...]:
    """节点输入顺序：显式 ``nodes`` 优先，否则按链路里的首次出现（先 source 后 target）。"""
    if nodes is not None:
        names = tuple(nodes)
        if not names:
            raise SankeyError("nodes 不能为空序列")
        if len(set(names)) != len(names):
            raise SankeyError("nodes 里有重复节点名")
        known = set(sources) | set(targets)
        unknown = [name for name in names if name not in known]
        if unknown:
            raise SankeyError(f"nodes 里的节点没有任何链路：{', '.join(unknown)}")
        missing = known - set(names)
        if missing:
            raise SankeyError(
                f"nodes 漏掉了链路里的节点：{', '.join(sorted(missing))}"
                "（节点集必须与链路端点完全一致）"
            )
        return names
    seen: dict[str, None] = {}
    for source, target in zip(sources, targets, strict=True):
        seen.setdefault(source, None)
        seen.setdefault(target, None)
    return tuple(seen)


def _layer_array(
    layers: Any, names: Sequence[str], index: Mapping[str, int]
) -> tuple[np.ndarray[Any, Any], int]:
    """把 ``layers``（映射或「列的序列」）校验成每个节点的列号 + 列数。"""
    n = len(names)
    assigned = np.full(n, -1, dtype=np.int64)
    if isinstance(layers, Mapping):
        unknown = [name for name in layers if name not in index]
        if unknown:
            raise SankeyError(f"layers 里有未知节点：{', '.join(unknown)}")
        for name, layer in layers.items():
            try:
                value = int(layer)
            except (TypeError, ValueError):
                raise SankeyError(f"layers[{name!r}] 必须是整数列号，收到 {layer!r}") from None
            if value < 0:
                raise SankeyError(f"layers[{name!r}] 不能是负数：{value}")
            assigned[index[name]] = value
    else:
        seen: set[str] = set()
        for layer, group in enumerate(layers):
            for name in group:
                if not isinstance(name, str):
                    raise SankeyError(f"layers 的列里必须是节点名，收到 {type(name).__name__}")
                if name in seen:
                    raise SankeyError(f"节点 {name!r} 在 layers 里出现了不止一次")
                if name not in index:
                    raise SankeyError(f"layers 里有未知节点：{name!r}")
                seen.add(name)
                assigned[index[name]] = layer
    if np.any(assigned < 0):
        missing = [name for name, value in zip(names, assigned, strict=True) if value < 0]
        raise SankeyError(f"layers 漏掉了节点：{', '.join(missing)}")
    used = sorted({int(value) for value in assigned})
    if used != list(range(len(used))):
        raise SankeyError(f"layers 的列号必须从 0 连续编号，收到 {used}")
    return assigned, len(used)


def _infer_layers(
    n_nodes: int, sources: np.ndarray[Any, Any], targets: np.ndarray[Any, Any]
) -> tuple[np.ndarray[Any, Any], int]:
    """最长路径分层；Kahn 拓扑序同时负责判定有环。"""
    indegree = np.bincount(targets, minlength=n_nodes)
    outgoing: list[list[int]] = [[] for _ in range(n_nodes)]
    for link, source in enumerate(sources.tolist()):
        outgoing[int(source)].append(link)
    layer = np.zeros(n_nodes, dtype=np.int64)
    heap = [node for node in range(n_nodes) if indegree[node] == 0]
    heapq.heapify(heap)
    seen = 0
    while heap:
        node = heapq.heappop(heap)
        seen += 1
        for link in outgoing[node]:
            target = int(targets[link])
            layer[target] = max(int(layer[target]), int(layer[node]) + 1)
            indegree[target] -= 1
            if indegree[target] == 0:
                heapq.heappush(heap, target)
    if seen != n_nodes:
        raise SankeyError("links 构成环；桑基 / 冲积布局要求有向无环图")
    return layer, int(layer.max()) + 1


@dataclass(frozen=True, slots=True, eq=False)
class SankeyGraph:
    """校验过的流量图：节点 + 分层后的链路。

    Attributes
    ----------
    names:
        节点键（``links`` 里用的名字），顺序 = 节点输入顺序。
    labels:
        显示名（默认与 ``names`` 相同）。
    layers:
        ``(n,)`` int，每个节点的列号（0 起、连续编号）。
    sources / targets / values:
        ``(m,)`` 聚合后的链路（同一 ``(source, target)`` 已求和）。
    node_values:
        ``(n,)`` 节点值 = ``max(入, 出)``；节点高度与它成正比。
    n_layers:
        列数。
    """

    names: tuple[str, ...]
    labels: tuple[str, ...]
    layers: np.ndarray[Any, Any]
    sources: np.ndarray[Any, Any]
    targets: np.ndarray[Any, Any]
    values: np.ndarray[Any, Any]
    node_values: np.ndarray[Any, Any]
    n_layers: int

    @property
    def n_nodes(self) -> int:
        return len(self.names)

    @property
    def n_links(self) -> int:
        return int(self.values.size)

    @classmethod
    def from_links(
        cls,
        links: Any,
        *,
        nodes: Sequence[str] | None = None,
        layers: Any = None,
        labels: Mapping[str, str] | None = None,
    ) -> SankeyGraph:
        """从链路表建图；``layers`` 省略时按最长路径分层。

        ``layers`` 给成「每列一组节点名」的序列、且 ``nodes`` 省略时，扁平化后的
        顺序就是节点输入顺序——调用方写 ``layers=[["b", "a"], ["c"]]`` 就能
        直接定住列内初始顺序。
        """
        rows = _aggregate(_link_rows(links))
        if nodes is None and layers is not None and not isinstance(layers, Mapping):
            nodes = [name for group in layers for name in group]
        names = _node_order(rows[0], rows[1], nodes)
        index = {name: position for position, name in enumerate(names)}
        sources = np.array([index[name] for name in rows[0]], dtype=np.int64)
        targets = np.array([index[name] for name in rows[1]], dtype=np.int64)
        values = np.array(rows[2], dtype=np.float64)

        for source, target in zip(sources.tolist(), targets.tolist(), strict=True):
            if source == target:
                raise SankeyError(f"节点 {names[source]!r} 指向自己；自环没有合法端口")
        if layers is None:
            layer, n_layers = _infer_layers(len(names), sources, targets)
        else:
            layer, n_layers = _layer_array(layers, names, index)
        for source, target in zip(sources.tolist(), targets.tolist(), strict=True):
            if int(layer[source]) >= int(layer[target]):
                raise SankeyError(
                    f"链路 {names[source]!r} -> {names[target]!r} 的方向必须从左到右"
                    f"（列 {int(layer[source])} -> {int(layer[target])}）"
                )

        incoming = np.bincount(targets, weights=values, minlength=len(names))
        outgoing = np.bincount(sources, weights=values, minlength=len(names))
        node_values = np.maximum(incoming, outgoing)
        empty = [names[i] for i in range(len(names)) if node_values[i] <= 0.0]
        if empty:
            raise SankeyError(f"这些节点没有任何流量：{', '.join(empty)}")

        display = tuple(str(labels.get(name, name)) if labels else name for name in names)
        return cls(
            names=names,
            labels=display,
            layers=np.asarray(layer, dtype=np.int64),
            sources=sources,
            targets=targets,
            values=values,
            node_values=node_values,
            n_layers=n_layers,
        )

    # -- 便捷视图 ---------------------------------------------------------

    def layer_nodes(self, layer: int) -> np.ndarray[Any, Any]:
        """某一列的节点 id，按输入顺序（未排序前的初始顺序）。"""
        return np.flatnonzero(self.layers == layer)


def _positions(orders: Sequence[Sequence[int]], n_nodes: int) -> np.ndarray[Any, Any]:
    """节点 id -> 列内顺序位置。"""
    position = np.empty(n_nodes, dtype=np.int64)
    seen = np.zeros(n_nodes, dtype=bool)
    for layer, ids in enumerate(orders):
        if len(ids) != len(set(int(i) for i in ids)):
            raise SankeyError(f"第 {layer} 列的顺序里有重复节点")
        if not ids:
            raise SankeyError(f"第 {layer} 列是空的；列数必须等于实际用到的列")
        for offset, node in enumerate(ids):
            if node < 0 or node >= n_nodes:
                raise SankeyError(f"顺序里出现越界节点 id：{node}")
            if seen[node]:
                raise SankeyError(f"节点 id {node} 在多列里出现")
            seen[node] = True
            position[node] = offset
    if not bool(seen.all()):
        missing = [index for index in range(n_nodes) if not seen[index]]
        raise SankeyError(f"顺序漏掉了节点 id：{missing}")
    return position


def _initial_orders(graph: SankeyGraph) -> tuple[tuple[int, ...], ...]:
    return tuple(
        tuple(int(node) for node in graph.layer_nodes(layer)) for layer in range(graph.n_layers)
    )


def link_crossings(graph: SankeyGraph, orders: Sequence[Sequence[int]]) -> int:
    """相邻两列之间的链路交叉数（只数跨越同一 gap 的链路对）。"""
    position = _positions(orders, graph.n_nodes)
    source_layer = graph.layers[graph.sources]
    target_layer = graph.layers[graph.targets]
    total = 0
    for gap in range(graph.n_layers - 1):
        mask = (source_layer == gap) & (target_layer == gap + 1)
        if not mask.any():
            continue
        left = position[graph.sources[mask]]
        right = position[graph.targets[mask]]
        for index in range(left.size):
            after_left = left[index + 1 :]
            after_right = right[index + 1 :]
            total += int(
                np.count_nonzero((left[index] < after_left) & (right[index] > after_right))
                + np.count_nonzero((left[index] > after_left) & (right[index] < after_right))
            )
    return total


@dataclass(frozen=True, slots=True)
class Ordering:
    """重排结果。

    Attributes
    ----------
    orders:
        ``(n_layers, k_l)`` 的节点 id，按列内**从上到下**的顺序。
    crossings:
        最终顺序的交叉数（相邻列之间）。
    initial_crossings:
        输入顺序的交叉数。
    iterations:
        实际跑过的「前向 + 后向」轮数（1 表示一轮后即收敛或被上限截断）。
    """

    orders: tuple[tuple[int, ...], ...]
    crossings: int
    initial_crossings: int
    iterations: int


def barycenter_order(
    graph: SankeyGraph,
    *,
    initial: Sequence[Sequence[int]] | None = None,
    iterations: int = 24,
) -> Ordering:
    """重心法排序：并列按 (重心值, 输入索引) 稳定排序，取交叉数最少的一轮。

    交叉数与初始顺序相等时保留排序后的结果（否则「本来就不交叉」的图会原地
    返回输入顺序、重心法等于没跑）；只有排序让交叉数变多时才退回初始顺序。

    ``initial`` 省略时用节点输入顺序；给了就必须是「每列一组节点 id」的完整划分
    （用于夹具与调用方自定义初值）。没有前驱 / 后继的节点重心取它**当前**的位置，
    这样它不会因为「没有偏好」被扔到列首。
    """
    if iterations < 1:
        raise SankeyError(f"iterations 必须 >= 1，收到 {iterations}")
    orders = (
        tuple(tuple(int(node) for node in group) for group in initial)
        if initial is not None
        else _initial_orders(graph)
    )
    if len(orders) != graph.n_layers:
        raise SankeyError(f"initial 有 {len(orders)} 列，图有 {graph.n_layers} 列")
    position = _positions(orders, graph.n_nodes)

    initial_crossings = link_crossings(graph, orders)
    best = orders
    best_crossings = initial_crossings
    run = 0
    for step in range(1, iterations + 1):
        run = step
        current = [list(group) for group in orders]
        for forward in (True, False):
            layers = range(1, graph.n_layers) if forward else range(graph.n_layers - 2, -1, -1)
            for layer in layers:
                ids = np.array(current[layer], dtype=np.int64)
                barycenter = _barycenter(graph, position, forward)
                perm = np.lexsort((ids, barycenter[ids]))
                current[layer] = ids[perm].tolist()
                position[ids[perm]] = np.arange(ids.size)
        candidate = tuple(tuple(int(node) for node in group) for group in current)
        crossings = link_crossings(graph, candidate)
        # 交叉数不增的一轮才收；相等时取更晚（即更接近固定点）的一轮——这样
        # 「没有交叉可减」的图也会真正按重心排一次，而不是原地返回输入顺序。
        if crossings <= best_crossings:
            best, best_crossings = candidate, crossings
        if candidate == orders:
            break
        orders = candidate
    return Ordering(
        orders=best,
        crossings=best_crossings,
        initial_crossings=initial_crossings,
        iterations=run,
    )


def _barycenter(
    graph: SankeyGraph, position: np.ndarray[Any, Any], forward: bool
) -> np.ndarray[Any, Any]:
    """加权重心；没有邻居的节点保留当前位置。"""
    n = graph.n_nodes
    accumulator = np.zeros(n, dtype=np.float64)
    weight = np.zeros(n, dtype=np.float64)
    if forward:
        np.add.at(accumulator, graph.targets, graph.values * position[graph.sources])
        np.add.at(weight, graph.targets, graph.values)
    else:
        np.add.at(accumulator, graph.sources, graph.values * position[graph.targets])
        np.add.at(weight, graph.sources, graph.values)
    barycenter = position.astype(np.float64)
    has = weight > 0.0
    barycenter[has] = accumulator[has] / weight[has]
    return barycenter


# ---------------------------------------------------------------------------
# 几何
# ---------------------------------------------------------------------------


def _span(limits: tuple[float, float], name: str) -> tuple[float, float]:
    low, high = float(limits[0]), float(limits[1])
    if not (np.isfinite(low) and np.isfinite(high)):
        raise SankeyError(f"{name} 必须是有限数：{limits!r}")
    if high <= low:
        raise SankeyError(f"{name} 的上界必须大于下界：{limits!r}")
    return low, high


def _scale_factor(
    graph: SankeyGraph, orders: Sequence[Sequence[int]], gap: float, height: float
) -> float:
    """全局纵向比例 ``ky``：各列都放得下的最大值。"""
    factor = np.inf
    for ids in orders:
        ids_array = np.asarray(ids, dtype=np.int64)
        gaps = gap * (ids_array.size - 1)
        available = height - gaps
        if available <= 0.0:
            raise SankeyError(f"node_gap={gap} 太大：一列 {ids_array.size} 个节点放不下")
        total = float(graph.node_values[ids_array].sum())
        factor = min(factor, available / total)
    if not np.isfinite(factor) or factor <= 0.0:
        raise SankeyError("无法计算纵向比例 ky（节点值或列高退化）")
    return float(factor)


def _ports(
    graph: SankeyGraph, position: np.ndarray[Any, Any]
) -> tuple[list[list[int]], list[list[int]]]:
    """每个节点的出 / 入链路顺序（对端位置 → 对端 id → 链路 id）。"""
    outgoing: list[list[int]] = [[] for _ in range(graph.n_nodes)]
    incoming: list[list[int]] = [[] for _ in range(graph.n_nodes)]
    for link, (source, target) in enumerate(
        zip(graph.sources.tolist(), graph.targets.tolist(), strict=True)
    ):
        outgoing[int(source)].append(link)
        incoming[int(target)].append(link)
    sources = graph.sources.tolist()
    targets = graph.targets.tolist()
    for node in range(graph.n_nodes):
        outgoing[node].sort(key=lambda link: (int(position[targets[link]]), targets[link], link))
        incoming[node].sort(key=lambda link: (int(position[sources[link]]), sources[link], link))
    return outgoing, incoming


def _ribbon_rows(
    graph: SankeyGraph,
    links: Mapping[str, np.ndarray[Any, Any]],
    *,
    max_chord_error: float,
    min_segments: int,
    bounds: tuple[float, float, float, float],
) -> dict[str, Any]:
    """把每条链路离散成闭合多边形行（上沿 + 反向下沿）。"""
    x: list[np.ndarray[Any, Any]] = []
    y: list[np.ndarray[Any, Any]] = []
    group: list[np.ndarray[Any, Any]] = []
    link_ids: list[np.ndarray[Any, Any]] = []
    key: list[str] = []
    layers: list[np.ndarray[Any, Any]] = []
    for link in range(graph.n_links):
        x0 = float(links["x0"][link])
        x1 = float(links["x1"][link])
        top = np.array(
            [
                [
                    [x0, links["y0_top"][link]],
                    [(x0 + x1) / 2.0, links["y0_top"][link]],
                    [(x0 + x1) / 2.0, links["y1_top"][link]],
                    [x1, links["y1_top"][link]],
                ]
            ],
            dtype=np.float64,
        )
        bottom = np.array(
            [
                [
                    [x1, links["y1_bottom"][link]],
                    [(x0 + x1) / 2.0, links["y1_bottom"][link]],
                    [(x0 + x1) / 2.0, links["y0_bottom"][link]],
                    [x0, links["y0_bottom"][link]],
                ]
            ],
            dtype=np.float64,
        )
        curve_top = tessellate(top, max_chord_error=max_chord_error, min_segments=min_segments)
        curve_bottom = tessellate(
            bottom, max_chord_error=max_chord_error, min_segments=min_segments
        )
        points = np.vstack([curve_top, curve_bottom])
        # 三次 Bézier 在浮点上可能越界 1 ULP（系数和 ≈ 1）；出表前裁回画布，
        # 否则 `scale_*_continuous(limits=...)` 会把整条带的点 censor 成 NA。
        points[:, 0] = np.clip(points[:, 0], bounds[0], bounds[2])
        points[:, 1] = np.clip(points[:, 1], bounds[1], bounds[3])
        x.append(points[:, 0])
        y.append(points[:, 1])
        group.append(np.full(points.shape[0], float(link), dtype=np.float64))
        link_ids.append(np.full(points.shape[0], link, dtype=np.int64))
        key.extend([str(links["source_name"][link])] * points.shape[0])
        layers.append(np.full(points.shape[0], int(links["layer"][link]), dtype=np.int64))
    return {
        "x": np.concatenate(x),
        "y": np.concatenate(y),
        "group": np.concatenate(group),
        "link": np.concatenate(link_ids),
        "key": np.array(key, dtype=str),
        "layer": np.concatenate(layers),
    }


def sankey_layout(
    links: Any,
    *,
    nodes: Sequence[str] | None = None,
    layers: Any = None,
    labels: Mapping[str, str] | None = None,
    xlim: tuple[float, float] = (0.0, 1.0),
    ylim: tuple[float, float] = (0.0, 1.0),
    node_width: float = 0.08,
    node_gap: float = 0.02,
    order: str = "barycenter",
    max_iterations: int = 24,
    max_chord_error: float = 5e-4,
    min_segments: int = 16,
) -> LayoutResult:
    """桑基布局：节点矩形在 ``table``，``layers["links"]`` 是端口表，
    ``layers["bands"]`` 是流量带多边形（每行一个顶点，``group`` 为链路 id）。

    Parameters
    ----------
    links:
        ``ColumnTable`` / ``{source, target, value}`` 映射 / ``(source, target,
        value)`` 序列。同一个 ``(source, target)`` 的多次出现求和。
    nodes:
        节点输入顺序（必须是链路端点的完整集合）；省略时按首次出现。
    layers:
        显式分层：``{节点名: 列号}`` 或「每列一组节点名」的序列。省略时按最长
        路径分层；给序列时它的列内顺序同时是节点初始顺序（``nodes`` 省略时）。
    labels:
        节点的显示名（``name -> label``）；省略时显示 ``name``。
    node_width / node_gap:
        节点宽与列内相邻节点的缝，单位与坐标相同（归一化画布下 0.02 ≈ 2% 高）。
    order:
        ``"barycenter"``（默认，重心排序）或 ``"input"``（保留输入顺序）。
    max_chord_error / min_segments:
        流量带离散参数，见 :func:`ggcore.layout.tessellate`。
    """
    graph = SankeyGraph.from_links(links, nodes=nodes, layers=layers, labels=labels)
    if order not in ("barycenter", "input"):
        raise SankeyError(f"order 必须是 'barycenter' 或 'input'，收到 {order!r}")
    if order == "barycenter":
        ordering = barycenter_order(graph, iterations=max_iterations)
        orders = ordering.orders
    else:
        ordering = None
        orders = _initial_orders(graph)
    if max_chord_error <= 0.0:
        raise SankeyError(f"max_chord_error 必须为正，收到 {max_chord_error}")
    if node_width < 0.0:
        raise SankeyError(f"node_width 不能为负，收到 {node_width}")
    if node_gap < 0.0:
        raise SankeyError(f"node_gap 不能为负，收到 {node_gap}")

    xmin, xmax = _span(xlim, "xlim")
    ymin, ymax = _span(ylim, "ylim")
    if graph.n_layers > 1 and node_width * 2.0 >= (xmax - xmin) / (graph.n_layers - 1):
        raise SankeyError(
            f"node_width={node_width} 太宽：{graph.n_layers} 列之间放不下不重叠的节点"
        )
    width = xmax - xmin
    height = ymax - ymin
    width_units = float(node_width)
    step = 0.0 if graph.n_layers == 1 else (width - width_units) / (graph.n_layers - 1)
    if graph.n_layers == 1:
        x_starts = np.array([xmin + (width - width_units) / 2.0], dtype=np.float64)
    else:
        x_starts = xmin + step * np.arange(graph.n_layers, dtype=np.float64)

    ky = _scale_factor(graph, orders, node_gap, height)

    # 节点纵向：每列整体居中，列内从上往下摞。
    node_ymin = np.zeros(graph.n_nodes, dtype=np.float64)
    node_ymax = np.zeros(graph.n_nodes, dtype=np.float64)
    node_index = np.zeros(graph.n_nodes, dtype=np.int64)
    for ids in orders:
        ids_array = np.asarray(ids, dtype=np.int64)
        heights = graph.node_values[ids_array] * ky
        content = float(heights.sum()) + node_gap * (ids_array.size - 1)
        cursor = ymin + (height + content) / 2.0
        for offset, node in enumerate(ids_array.tolist()):
            node_ymax[node] = cursor
            node_ymin[node] = cursor - heights[offset]
            node_index[node] = offset
            cursor = node_ymin[node] - node_gap

    position = _positions(orders, graph.n_nodes)
    outgoing, incoming = _ports(graph, position)
    thickness = graph.values * ky

    source_layer = graph.layers[graph.sources]
    target_layer = graph.layers[graph.targets]
    x0 = x_starts[source_layer] + width_units
    x1 = x_starts[target_layer]

    y0_top = np.zeros(graph.n_links, dtype=np.float64)
    y0_bottom = np.zeros(graph.n_links, dtype=np.float64)
    y1_top = np.zeros(graph.n_links, dtype=np.float64)
    y1_bottom = np.zeros(graph.n_links, dtype=np.float64)
    port0 = np.zeros(graph.n_links, dtype=np.int64)
    port1 = np.zeros(graph.n_links, dtype=np.int64)
    for node in range(graph.n_nodes):
        node_height = node_ymax[node] - node_ymin[node]
        # 出边：右边界，从节点顶端往下排；两侧各自垂直居中。
        cursor = node_ymax[node] - (node_height - float(thickness[outgoing[node]].sum())) / 2.0
        for offset, link in enumerate(outgoing[node]):
            y0_top[link] = cursor
            y0_bottom[link] = cursor - thickness[link]
            port0[link] = offset
            cursor = y0_bottom[link]
        # 入边：左边界，同样从上往下排。
        cursor = node_ymax[node] - (node_height - float(thickness[incoming[node]].sum())) / 2.0
        for offset, link in enumerate(incoming[node]):
            y1_top[link] = cursor
            y1_bottom[link] = cursor - thickness[link]
            port1[link] = offset
            cursor = y1_bottom[link]

    # 节点表：行序 = 放置顺序（列优先、列内从上到下）。矩形同样裁回画布
    # （`x_starts[-1] + width` 在浮点上可能是 1 + 1 ULP，见 TREEMAP 的同一处理）。
    row_ids = [int(node) for ids in orders for node in ids]
    rows = len(row_ids)
    row_ids_array = np.array(row_ids, dtype=np.int64)
    row_layers = graph.layers[row_ids_array]
    node_xmin = np.clip(x_starts[row_layers], xmin, xmax)
    node_xmax = np.clip(x_starts[row_layers] + width_units, xmin, xmax)
    node_rows_ymin = np.clip(node_ymin[row_ids_array], ymin, ymax)
    node_rows_ymax = np.clip(node_ymax[row_ids_array], ymin, ymax)
    nodes_table = assemble_table(
        {
            "id": row_ids_array,
            "name": np.array([graph.names[node] for node in row_ids], dtype=str),
            "label": np.array([graph.labels[node] for node in row_ids], dtype=str),
            "layer": np.array([int(graph.layers[node]) for node in row_ids], dtype=np.int64),
            "index": node_index[row_ids_array],
            "value": graph.node_values[row_ids_array],
            "xmin": node_xmin,
            "xmax": node_xmax,
            "ymin": node_rows_ymin,
            "ymax": node_rows_ymax,
            "x": (node_xmin + node_xmax) / 2.0,
            "y": (node_rows_ymin + node_rows_ymax) / 2.0,
        },
        nrows=rows,
    )

    links_data = {
        "id": np.arange(graph.n_links, dtype=np.int64),
        "source": graph.sources,
        "target": graph.targets,
        "source_name": np.array([graph.names[i] for i in graph.sources.tolist()], dtype=str),
        "target_name": np.array([graph.names[i] for i in graph.targets.tolist()], dtype=str),
        "value": graph.values,
        "thickness": thickness,
        "layer": source_layer,
        "layer_to": target_layer,
        "x0": x0,
        "x1": x1,
        "y0_top": y0_top,
        "y0_bottom": y0_bottom,
        "y1_top": y1_top,
        "y1_bottom": y1_bottom,
        "port0": port0,
        "port1": port1,
    }
    links_table = assemble_table(links_data, nrows=graph.n_links)
    bands = _ribbon_rows(
        graph,
        links_data,
        max_chord_error=max_chord_error,
        min_segments=min_segments,
        bounds=(xmin, ymin, xmax, ymax),
    )
    bands_table = assemble_table(bands, nrows=int(bands["x"].size))

    incoming_total = np.bincount(graph.targets, weights=graph.values, minlength=graph.n_nodes)
    outgoing_total = np.bincount(graph.sources, weights=graph.values, minlength=graph.n_nodes)
    both_sides = (incoming_total > 0.0) & (outgoing_total > 0.0)
    imbalance = (
        float(np.max(np.abs(incoming_total[both_sides] - outgoing_total[both_sides])))
        if bool(both_sides.any())
        else 0.0
    )
    meta = {
        "ky": ky,
        "xlim": (float(xmin), float(xmax)),
        "ylim": (float(ymin), float(ymax)),
        "node_width": width_units,
        "node_gap": float(node_gap),
        "n_layers": graph.n_layers,
        "n_nodes": graph.n_nodes,
        "n_links": graph.n_links,
        "max_thickness": float(thickness.max()),
        "iterations": int(ordering.iterations) if ordering is not None else 0,
        "crossings": (
            int(ordering.crossings) if ordering is not None else link_crossings(graph, orders)
        ),
        "initial_crossings": (
            int(ordering.initial_crossings)
            if ordering is not None
            else link_crossings(graph, orders)
        ),
        "imbalance": imbalance,
        "orders": tuple(tuple(int(node) for node in ids) for ids in orders),
        "layer_totals": tuple(
            float(graph.node_values[np.asarray(ids, dtype=np.int64)].sum()) for ids in orders
        ),
    }
    bounds = (
        float(max(x_starts.min(), xmin)),
        float(max(node_ymin.min(), ymin)),
        float(min(x_starts.max() + width_units, xmax)),
        float(min(node_ymax.max(), ymax)),
    )
    return LayoutResult(
        table=nodes_table,
        bounds=bounds,
        order=tuple(row_ids),
        kind="sankey",
        layers={"links": links_table, "bands": bands_table},
        meta=meta,
    )


# ---------------------------------------------------------------------------
# 冲积图：宽表 -> 链路 -> 同一套引擎
# ---------------------------------------------------------------------------


def _frame(data: Any) -> dict[str, tuple[np.ndarray[Any, Any], np.ndarray[Any, Any]]]:
    """``ColumnTable`` / ``{列名: 数组}`` -> ``{列名: (值, 缺失掩码)}``。"""
    columns: dict[str, tuple[np.ndarray[Any, Any], np.ndarray[Any, Any]]] = {}
    if isinstance(data, ColumnTable):
        for name in data.names:
            column = data.column(name)
            columns[name] = (np.asarray(column.values), np.asarray(column.na_mask, dtype=bool))
        return columns
    if isinstance(data, Mapping):
        for name, values in data.items():
            array = np.asarray(values)
            if array.ndim != 1:
                raise SankeyError(f"列 {name!r} 必须是一维，收到 {array.shape}")
            if array.dtype.kind in ("f", "i", "u"):
                mask = ~np.isfinite(array.astype(np.float64))
            else:
                mask = np.array([item is None for item in array.tolist()], dtype=bool)
            columns[str(name)] = (array, mask)
        return columns
    raise SankeyError(
        f"data 只接受 ColumnTable 或 {{列名: 一维数组}} 的映射，收到 {type(data).__name__}"
    )


def alluvial_layout(
    data: Any,
    axes: Sequence[str],
    *,
    weight: str | None = None,
    order: str = "input",
    **kwargs: Any,
) -> LayoutResult:
    """冲积图：按 ``axes`` 相邻两列计数成链路，再走 :func:`sankey_layout`。

    ``data`` 是宽表（每行一个观测，``axes`` 里是它的类别列）；``weight`` 指定
    计数列（省略时每行算 1）。类别顺序 = **首次出现顺序**（不是字母序），这样
    用例的类别顺序由数据决定、跨进程稳定。

    缺失（``na_mask`` / NaN / None）或 ``weight <= 0`` 的行整行丢掉，条数记在
    ``meta["dropped"]``。节点 ``name`` 是 ``"<列名>#<类别>"``（列名或类别里出现
    ``#`` 会直接报错），``label`` 是类别本身；节点表额外带 ``axis`` 列。

    ``order`` 默认 ``"input"``——冲积图的类别顺序通常有语义（否 / 是、1st / 2nd），
    与桑基默认的 ``"barycenter"`` 不同；需要交叉最小化时显式传
    ``order="barycenter"``。
    """
    names = tuple(axes)
    if len(names) < 2:
        raise SankeyError(f"axes 至少要有 2 列，收到 {len(names)}")
    if len(set(names)) != len(names):
        raise SankeyError(f"axes 里有重复列名：{names}")
    columns = _frame(data)
    for name in names:
        if name not in columns:
            raise SankeyError(f"data 里没有列 {name!r}（已有：{', '.join(columns)}）")
        if "#" in name:
            raise SankeyError(f"列名里不能出现 '#'：{name!r}（节点 name 用 # 分隔列与类别）")
    if weight is not None and weight not in columns:
        raise SankeyError(f"data 里没有 weight 列 {weight!r}")

    values_of: dict[str, np.ndarray[Any, Any]] = {}
    masks: dict[str, np.ndarray[Any, Any]] = {}
    for name in names:
        values_of[name], masks[name] = columns[name]
    n_rows = values_of[names[0]].size
    for name in names:
        if values_of[name].size != n_rows:
            raise SankeyError(
                f"列 {name!r} 有 {values_of[name].size} 行，{names[0]!r} 有 {n_rows} 行"
            )
    keep = ~np.any([masks[name] for name in names], axis=0)
    if weight is None:
        weights = np.ones(n_rows, dtype=np.float64)
    else:
        raw, weight_mask = columns[weight]
        if raw.size != n_rows:
            raise SankeyError(f"weight 列 {weight!r} 有 {raw.size} 行，{names[0]!r} 有 {n_rows} 行")
        if raw.dtype.kind not in ("f", "i", "u"):
            raise SankeyError(f"weight 列 {weight!r} 必须是数值列（dtype={raw.dtype}）")
        weights = raw.astype(np.float64, copy=True)
        usable = ~weight_mask & np.isfinite(weights)
        weights[~usable] = 0.0
        keep &= usable & (weights > 0.0)
    dropped = int(n_rows - np.count_nonzero(keep))
    if not keep.any():
        raise SankeyError("所有行都被丢掉了：检查类别列与 weight 的缺失 / 非正值")

    levels: dict[str, list[str]] = {}
    ordered_rows = np.flatnonzero(keep)
    for name in names:
        column = values_of[name]
        level_counts: dict[str, float] = {}
        for row in ordered_rows.tolist():
            level = str(column[row])
            if level not in level_counts:
                level_counts[level] = 0.0
            level_counts[level] += weights[row]
        levels[name] = list(level_counts)
    for name in names:
        for level in levels[name]:
            if "#" in level:
                raise SankeyError(
                    f"列 {name!r} 的类别 {level!r} 里不能出现 '#'（节点 name 用 # 分隔列与类别）"
                )

    link_values: dict[tuple[str, str, str, str], float] = {}
    for left, right in pairwise(names):
        for row in ordered_rows.tolist():
            key = (left, str(values_of[left][row]), right, str(values_of[right][row]))
            link_values[key] = link_values.get(key, 0.0) + weights[row]

    node_names: list[str] = []
    label_of: dict[str, str] = {}
    layer_of: dict[str, int] = {}
    for layer, name in enumerate(names):
        for level in levels[name]:
            node = f"{name}#{level}"
            node_names.append(node)
            label_of[node] = level
            layer_of[node] = layer
    links = [
        (f"{left}#{level_left}", f"{right}#{level_right}", value)
        for (left, level_left, right, level_right), value in link_values.items()
    ]

    result = sankey_layout(
        links,
        nodes=node_names,
        layers=layer_of,
        labels=label_of,
        order=order,
        **kwargs,
    )
    # 节点表补 ``axis`` 列（= 列号），方便示例按轴取标签 / 配色。
    table = result.table
    columns_out: dict[str, Any] = {
        name: np.asarray(table.column(name).values) for name in table.names
    }
    columns_out["axis"] = np.asarray(table.column("layer").values, dtype=np.int64)
    table = assemble_table(columns_out, nrows=table.nrows)
    meta = dict(result.meta)
    meta.update({"axes": names, "dropped": dropped})
    return LayoutResult(
        table=table,
        bounds=result.bounds,
        order=result.order,
        kind="alluvial",
        layers=result.layers,
        meta=meta,
    )
