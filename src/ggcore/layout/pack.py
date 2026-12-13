"""圆装箱布局：front-chain 初排 + 固定轮数排斥松弛（SIL-1218 / 计划 §5.4）。

坐标与数值口径写在 ``docs/notes/layout.md`` 的 PACK 一节，这里只重复三条硬约束：

* **半径 ∝ √value**：``r_i / r_j == sqrt(v_i / v_j)``，全部圆共用同一个缩放因子，
  所以误差只来自浮点（实测 ≤ 1e-15）；
* **包含于根圆**：布局按最大包围圆等比缩放到 ``root_radius``，``|c_i| + r_i`` 恒
  ≤ ``root_radius``；
* **不重叠**：任意两圆的交叠面积 ≤ 1e-6（归一到根圆半径 1 的口径），由初排的
  全局间隙检查保证，松弛再兜底。

算法三段：

1. **front-chain 初排**。圆按半径从大到小（并列按输入序，稳定）依次放下。链是
   已放圆按边界顺序排成的一条路径；每个新圆对所有相邻链对 ``(a, b)`` 求「与两圆
   都外切」的位置（两个解，取与**已放圆质心**异侧的那个——第一颗圆固定在原点，
   原点是布局边缘，不能拿来判外侧），候选按离质心由近到远排，**二分**找出第一个
   与全部已放圆都不相交的位置，插进链里。位置由两个相切条件解析解出，所以 n 个圆
   只需要 n−1 次插入、没有迭代试位——这正是 packcircles 的 front-chain 口径。
2. **固定轮数排斥松弛**。``relax_rounds`` 轮空间网格加速的成对排斥，把浮点相切
   留下的微观交叠（以及兜底路径放下的圆）推开；某轮没有交叠时提前退出。
3. **归一化**。包围盒平移到原点，再按最大包围圆等比缩放，使根圆半径恰为
   ``root_radius``。等比缩放不改变半径比与交叠关系。

层级用 :func:`pack_hierarchy`：内部节点先把子节点按「自然半径」（叶子 ``√value``、
内部节点 = 其子圆包围半径 × ``(1 + padding)``）打包，再递归累加偏移。叶子半径
始终是同一个 ``√value`` 口径，所以任意两个叶子之间的半径比都精确，兄弟之间也
一样；内部节点圆的半径由子圆包围半径决定（与 d3.pack 的默认口径一致）。

确定性：没有随机数、没有哈希序、没有依赖输入容器类型的迭代顺序；同一输入在两个
进程里逐字节相同（``tests/test_layout_pack.py`` 真起两个子进程比 sha256）。
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

import numpy as np

from ggcore.data import Column, ColumnTable

__all__ = [
    "PackNode",
    "PackResult",
    "pack_circles",
    "pack_hierarchy",
    "relax_overlaps",
]

#: 默认松弛轮数。初排已经保证不相交，这一阶段只在兜底路径与浮点退化时起作用。
DEFAULT_RELAX_ROUNDS = 8

#: 相切判定的相对容差（以最大半径为尺度）。1e-9 的穿透量对应的交叠面积 ~1e-13，
#: 远小于 1e-6 的门槛，但足够吸收 `sqrt` 的浮点误差。
_TANGENT_EPS = 1e-9

#: 兜底时沿径向外推的最大次数与倍率（保证「一定能放下」，不会死循环）。
_PUSH_STEPS = 64
_PUSH_GROWTH = 1.5


@dataclass(frozen=True, slots=True)
class PackNode:
    """层级打包的输入节点。

    Parameters
    ----------
    value:
        叶子的权重（面积口径）。有 ``children`` 时忽略。
    label:
        显示名，会原样进 :class:`PackResult`。
    children:
        子节点；空元组表示叶子。
    """

    value: float = 0.0
    label: str = ""
    children: tuple[PackNode, ...] = ()

    @property
    def is_leaf(self) -> bool:
        return not self.children


@dataclass(frozen=True, slots=True)
class PackResult:
    """一次圆装箱布局的结果（数组按输入顺序 / DFS 顺序）。

    ``x`` / ``y`` / ``r`` / ``value`` / ``depth`` / ``parent`` / ``label`` 一一对应，
    按**输入顺序**（层级是 DFS 顺序）排；``parent`` 是扁平数组下标，顶层是 ``-1``。
    ``root_radius`` 是以原点为心的根圆半径。

    ``order`` 是**放置顺序**（``order[k]`` = 第 k 个放下的圆在输入里的下标），
    与 `ggcore.layout.LayoutResult.order` 同义：:meth:`to_column_table` 按它
    重排行，调用方靠它把标签 / 颜色映射回原行。
    """

    x: np.ndarray
    y: np.ndarray
    r: np.ndarray
    value: np.ndarray
    depth: np.ndarray
    parent: np.ndarray
    label: tuple[str, ...]
    root_radius: float
    order: tuple[int, ...] = ()

    @property
    def n(self) -> int:
        return int(self.x.size)

    @property
    def centers(self) -> np.ndarray:
        """``(n, 2)`` 的圆心数组（只读视图）。"""
        return np.stack([self.x, self.y], axis=1)

    def to_column_table(self) -> ColumnTable:
        """转成 ``ggcore.data.ColumnTable``，交给现有 geom 绘制。

        列：``x`` / ``y`` / ``r`` / ``value`` / ``depth`` / ``parent`` / ``label``；
        行序是**放置顺序**（见 ``order``），与 `LayoutResult` 的契约一致。
        ``depth`` 与 ``parent`` 是整数列（``parent`` 顶层为 -1）。
        """
        rows = (
            np.asarray(self.order, dtype=np.intp)
            if self.order
            else np.arange(self.n, dtype=np.intp)
        )
        labels = np.asarray(self.label, dtype=str)[rows] if self.n else np.empty(0, dtype="<U1")
        return ColumnTable(
            [
                ("x", Column("float", self.x[rows])),
                ("y", Column("float", self.y[rows])),
                ("r", Column("float", self.r[rows])),
                ("value", Column("float", self.value[rows])),
                ("depth", Column("int", np.asarray(self.depth[rows], dtype=np.int64))),
                ("parent", Column("int", np.asarray(self.parent[rows], dtype=np.int64))),
                ("label", Column("str", labels)),
            ],
            nrows=self.n,
        )


# ---------------------------------------------------------------------------
# 初排：front-chain
# ---------------------------------------------------------------------------


def _front_chain(radii: np.ndarray, relax_rounds: int) -> np.ndarray:
    """按半径从大到小把圆贴到前沿链上，返回 ``order`` 序的圆心数组。

    半径相等时的先后完全由 ``argsort(kind="stable")`` 的输入序决定。
    """
    n = int(radii.size)
    if n == 0:
        return np.zeros((0, 2), dtype=np.float64)
    if n == 1:
        return np.zeros((1, 2), dtype=np.float64)

    order = np.argsort(-radii, kind="stable")
    placed = radii[order]  # 排序后的半径
    pos = np.zeros((n, 2), dtype=np.float64)
    pos[1] = (placed[0] + placed[1], 0.0)
    chain = [0, 1]

    scale = float(placed[0])
    eps = _TANGENT_EPS * scale
    had_fallback = False

    for k in range(2, n):
        radius = float(placed[k])
        chain_arr = np.asarray(chain, dtype=np.intp)
        left = pos[chain_arr[:-1]]
        right = pos[chain_arr[1:]]
        ra = placed[chain_arr[:-1]]
        rb = placed[chain_arr[1:]]

        delta = right - left
        dist = np.hypot(delta[:, 0], delta[:, 1])
        d1 = ra + radius
        d2 = rb + radius
        low = np.abs(d1 - d2)
        high = d1 + d2
        usable = (dist > 0.0) & (dist >= low - eps) & (dist <= high + eps)
        pair_index = np.flatnonzero(usable)

        candidates: list[tuple[float, np.ndarray, int]] = []
        reference = pos[:k].mean(axis=0)
        if usable.any():
            tangents = _tangent_candidates(
                left[usable], delta[usable], dist[usable], d1[usable], d2[usable], reference
            )
            # 切点解按离质心由近到远试；并列时保持链序（stable），保证确定性。
            for rank in np.argsort(tangents["score"], kind="stable"):
                candidates.append(
                    (
                        float(tangents["score"][rank]),
                        tangents["center"][rank],
                        int(pair_index[int(rank)]),
                    )
                )
        # 链两端是螺旋的开口：小圆在两个边界圆之间「够不着」时，从端头外推。
        candidates.extend(_end_candidates(chain, pos, placed, radius, reference))
        candidates.sort(key=lambda item: item[0])

        # 候选按「离质心由近到远」排好：有效位置几乎都在一个前缀之后（内圈的先
        # 撞上已放圆），所以对「第一个有效」做二分，再往前回扫几个拿更紧凑的解。
        # 线性扫在 1k 上要试 30 万次、5 s 以上；二分后 ~1.3 万次、0.5 s。
        chosen = None
        if candidates:
            low, high = 0, len(candidates) - 1
            found = None
            while low <= high:
                middle = (low + high) // 2
                if _is_clear(candidates[middle][1], radius, pos, placed, k, eps):
                    found = middle
                    high = middle - 1
                else:
                    low = middle + 1
            if found is not None:
                best = found
                for earlier in range(found - 1, max(-1, found - 5), -1):
                    if _is_clear(candidates[earlier][1], radius, pos, placed, k, eps):
                        best = earlier
                chosen = (candidates[best][1], candidates[best][2])

        if chosen is None:
            # 兜底：从最近的候选出发沿径向外推，直到不与任何已放圆相交。
            had_fallback = True
            if candidates:
                anchor, anchor_pair = candidates[0][1], candidates[0][2]
            else:
                anchor, anchor_pair = np.zeros(2, dtype=np.float64), len(chain) - 1
            center, pair = _push_outward(
                anchor,
                anchor_pair,
                radius,
                pos,
                placed,
                k,
                eps,
            )
        else:
            center, pair = chosen

        pos[k] = center
        # 前沿链是「边界顺序」的路径：插在它相切的那对圆之间。链里保留全部已放
        # 圆（不剪枝）：剪掉内圈节点会让新圆只能贴着链端长，1k 个圆排成一条密度
        # ~0.005 的螺旋线；保留全链、靠二分找位置，密度 ~0.5–0.7 且仍然快。
        chain.insert(pair + 1, k)

    if had_fallback or relax_rounds > 0:
        pos = relax_overlaps(pos, placed, rounds=relax_rounds)
    # 内部按半径降序排过，出口必须还原成输入顺序（调用方按输入下标读坐标）。
    ordered = np.empty_like(pos)
    ordered[order] = pos
    return ordered


def _tangent_candidates(
    left: np.ndarray,
    delta: np.ndarray,
    dist: np.ndarray,
    d1: np.ndarray,
    d2: np.ndarray,
    reference: np.ndarray,
) -> dict[str, np.ndarray]:
    """一组链对的外切圆心：与左圆距 ``d1``、与右圆距 ``d2``，取更外侧的解。

    「外侧」以**已放圆的质心** `reference` 为参照，而不是原点：第一颗圆固定在
    原点上，原点几乎总在布局边缘，用原点判外侧会把靠近原点的那些链对判反。
    两个解分居边的两侧，取与质心异侧的那个；质心恰好落在边上时按离质心更远
    的那个（仍然确定）。
    """
    unit = delta / dist[:, None]
    along = (d1**2 - d2**2 + dist**2) / (2.0 * dist)
    height2 = d1**2 - along**2
    height = np.sqrt(np.maximum(height2, 0.0))
    mid = left + along[:, None] * unit
    perp = np.stack([-unit[:, 1], unit[:, 0]], axis=1)
    first = mid + height[:, None] * perp
    second = mid - height[:, None] * perp

    side_first = delta[:, 0] * (first[:, 1] - left[:, 1]) - delta[:, 1] * (first[:, 0] - left[:, 0])
    side_ref = delta[:, 0] * (reference[1] - left[:, 1]) - delta[:, 1] * (reference[0] - left[:, 0])
    opposite = side_first * side_ref < 0.0
    farther = np.einsum("ij,ij->i", first - reference, first - reference) >= np.einsum(
        "ij,ij->i", second - reference, second - reference
    )
    take_first = np.where(side_ref == 0.0, farther, opposite)
    center = np.where(take_first[:, None], first, second)
    offset = center - reference
    return {"center": center, "score": np.hypot(offset[:, 0], offset[:, 1])}


def _end_candidates(
    chain: list[int],
    pos: np.ndarray,
    radii: np.ndarray,
    radius: float,
    reference: np.ndarray,
) -> list[tuple[float, np.ndarray, int]]:
    """链两端沿「端头那条边」外推的候选：螺旋的开口在两端。

    小圆在相邻两个边界圆之间「够不着」（三角形不等式不成立）时，它只能贴着链的
    端点往外长；这也是 packcircles 的 front-chain 在链端插圆的同一个动作。
    """
    found: list[tuple[float, np.ndarray, int]] = []
    if len(chain) < 2:
        return found
    for tip, inner, pair in ((chain[-1], chain[-2], len(chain) - 1), (chain[0], chain[1], -1)):
        direction = pos[tip] - pos[inner]
        length = float(np.hypot(direction[0], direction[1]))
        if length <= 0.0:
            continue
        center = pos[tip] + direction / length * (radii[tip] + radius)
        offset = center - reference
        found.append((float(np.hypot(offset[0], offset[1])), center, pair))
    return found


def _is_clear(
    center: np.ndarray,
    radius: float,
    pos: np.ndarray,
    radii: np.ndarray,
    count: int,
    eps: float,
) -> bool:
    """新圆与已放的 ``count`` 个圆是否都不相交（相切算通过）。

    用平方距离比：省掉 `hypot` 的开销，二分找位置时这一步要跑上万次。
    """
    dx = pos[:count, 0] - center[0]
    dy = pos[:count, 1] - center[1]
    limit = radii[:count] + radius - eps
    return bool(np.all(dx * dx + dy * dy >= limit * limit))


def _push_outward(
    start: np.ndarray,
    pair: int,
    radius: float,
    pos: np.ndarray,
    radii: np.ndarray,
    count: int,
    eps: float,
) -> tuple[np.ndarray, int]:
    """兜底：沿径向外推直到放得下（自由空间向外无界，所以一定会终止）。"""
    length = float(np.hypot(start[0], start[1]))
    if length < 1e-15:
        direction = np.array([1.0, 0.0])
        length = radius
    else:
        direction = start / length
    center = start.copy()
    for _ in range(_PUSH_STEPS):
        if _is_clear(center, radius, pos, radii, count, eps):
            return center, pair
        length *= _PUSH_GROWTH
        center = direction * length
    return center, pair


# ---------------------------------------------------------------------------
# 松弛：固定轮数的成对排斥
# ---------------------------------------------------------------------------


def relax_overlaps(
    pos: np.ndarray,
    radii: np.ndarray,
    *,
    rounds: int = DEFAULT_RELAX_ROUNDS,
    tolerance: float = 0.0,
) -> np.ndarray:
    """固定轮数的成对排斥松弛，返回推开后的圆心（不改输入数组）。

    ``tolerance`` 是允许的穿透量（默认 0，即只处理真正相交的圆）。每一轮用空间
    网格找相交对、各退一半；某轮没有相交对时提前退出。整个过程按下标顺序处理，
    没有随机数，同一输入结果逐字节相同。
    """
    pos = np.array(pos, dtype=np.float64, copy=True)
    radii = np.asarray(radii, dtype=np.float64)
    n = int(radii.size)
    if n < 2 or rounds <= 0:
        return pos

    cell = 2.0 * float(np.median(radii))
    if not np.isfinite(cell) or cell <= 0.0:
        cell = 1.0
    max_radius = float(radii.max())

    for _ in range(rounds):
        cells = np.floor(pos / cell).astype(np.int64)
        buckets: dict[tuple[int, int], list[int]] = {}
        for index, (cx, cy) in enumerate(cells):
            buckets.setdefault((int(cx), int(cy)), []).append(index)

        moved = 0
        for i in range(n):
            reach = radii[i] + max_radius
            rings = int(np.ceil(reach / cell))
            cx, cy = int(cells[i][0]), int(cells[i][1])
            for dx in range(-rings, rings + 1):
                for dy in range(-rings, rings + 1):
                    for j in buckets.get((cx + dx, cy + dy), ()):
                        if j <= i:
                            continue
                        vx = pos[i, 0] - pos[j, 0]
                        vy = pos[i, 1] - pos[j, 1]
                        dist = float(np.hypot(vx, vy))
                        overlap = radii[i] + radii[j] - dist
                        if overlap <= tolerance:
                            continue
                        if dist < 1e-15:
                            # 同心：用固定的对角方向拆开，避免除零且保持确定性。
                            vx, vy, dist = 1.0, 1.0, np.sqrt(2.0)
                        shift = 0.5 * overlap
                        pos[i, 0] += shift * (vx / dist)
                        pos[i, 1] += shift * (vy / dist)
                        pos[j, 0] -= shift * (vx / dist)
                        pos[j, 1] -= shift * (vy / dist)
                        moved += 1
        if moved == 0:
            break
    return pos


# ---------------------------------------------------------------------------
# 归一化
# ---------------------------------------------------------------------------


def _normalize(
    pos: np.ndarray, radii: np.ndarray, root_radius: float
) -> tuple[np.ndarray, np.ndarray]:
    """包围盒平移到原点，再按最大包围圆等比缩放到 ``root_radius``。"""
    if pos.shape[0] == 0:
        return pos, radii
    lo = np.min(pos - radii[:, None], axis=0)
    hi = np.max(pos + radii[:, None], axis=0)
    shift = (lo + hi) / 2.0
    centered = pos - shift
    extent = np.hypot(centered[:, 0], centered[:, 1]) + radii
    scale = float(extent.max())
    if scale <= 0.0:
        return centered, radii
    factor = root_radius / scale
    return centered * factor, radii * factor


def _as_values(values: Iterable[float]) -> np.ndarray:
    array = np.asarray(values, dtype=np.float64)
    if array.ndim != 1:
        raise ValueError(f"values 必须是一维，实际是 {array.shape}")
    if not np.all(np.isfinite(array)):
        raise ValueError("values 必须全部有限（不能有 NaN / inf）")
    if np.any(array <= 0.0):
        raise ValueError("values 必须全部为正数（圆的面积口径）")
    return array


# ---------------------------------------------------------------------------
# 公开入口
# ---------------------------------------------------------------------------


def pack_circles(
    values: Sequence[float] | np.ndarray,
    *,
    labels: Sequence[str] | None = None,
    root_radius: float = 1.0,
    relax_rounds: int = DEFAULT_RELAX_ROUNDS,
) -> PackResult:
    """单层圆装箱：``values`` 决定面积，返回包含于根圆的圆心与半径。

    Parameters
    ----------
    values:
        每个圆的正权重（面积口径），结果半径 ∝ ``sqrt(value)``。
    labels:
        与 ``values`` 等长的显示名，默认空串。
    root_radius:
        根圆半径（圆心在原点）。布局会等比缩放来贴住它。
    relax_rounds:
        排斥松弛轮数；初排已保证不相交，默认值只是兜底。

    Examples
    --------
    >>> result = pack_circles([4.0, 1.0, 1.0])
    >>> bool(abs(result.r[0] / result.r[1] - 2.0) <= 1e-12)
    True
    >>> bool(np.max(np.hypot(result.x, result.y) + result.r) <= 1.0 + 1e-12)
    True
    """
    array = _as_values(values)
    if root_radius <= 0.0:
        raise ValueError("root_radius 必须为正数")
    if labels is None:
        names: tuple[str, ...] = tuple("" for _ in range(array.size))
    else:
        if len(labels) != array.size:
            raise ValueError(f"labels 有 {len(labels)} 个，values 有 {array.size} 个")
        names = tuple(str(name) for name in labels)

    radii = np.sqrt(array)
    positions = _front_chain(radii, relax_rounds)
    positions, radii = _normalize(positions, radii, root_radius)
    placement = tuple(int(index) for index in np.argsort(-radii, kind="stable"))

    return PackResult(
        x=positions[:, 0],
        y=positions[:, 1],
        r=radii,
        value=array,
        depth=np.zeros(array.size, dtype=np.int64),
        parent=np.full(array.size, -1, dtype=np.int64),
        label=names,
        root_radius=float(root_radius),
        order=placement,
    )


def pack_hierarchy(
    nodes: Sequence[PackNode],
    *,
    root_radius: float = 1.0,
    padding: float = 0.02,
    relax_rounds: int = DEFAULT_RELAX_ROUNDS,
) -> PackResult:
    """层级圆装箱：返回扁平结果，``depth`` / ``parent`` 描述树。

    每个内部节点的圆半径 = 子圆包围半径 × ``(1 + padding)``；叶子半径 ∝ ``√value``
    且所有叶子共用同一缩放，所以任意两个叶子的半径比精确。

    Examples
    --------
    >>> tree = [
    ...     PackNode(label="A", children=(PackNode(4.0, "a1"), PackNode(1.0, "a2"))),
    ...     PackNode(label="B", children=(PackNode(2.0, "b1"),)),
    ... ]
    >>> result = pack_hierarchy(tree)
    >>> sorted(result.depth.tolist())
    [0, 0, 1, 1, 1]
    """
    roots = list(nodes)
    if padding < 0.0:
        raise ValueError("padding 必须非负")
    if not roots:
        empty = np.zeros(0, dtype=np.float64)
        return PackResult(
            x=empty.copy(),
            y=empty.copy(),
            r=empty.copy(),
            value=empty.copy(),
            depth=np.zeros(0, dtype=np.int64),
            parent=np.zeros(0, dtype=np.int64),
            label=(),
            root_radius=float(root_radius),
        )

    x: list[float] = []
    y: list[float] = []
    radius: list[float] = []
    value: list[float] = []
    depth: list[int] = []
    parent: list[int] = []
    label: list[str] = []
    #: 内部节点下标 → (子节点下标数组, 子圆局部圆心数组)。
    children_of: dict[int, tuple[list[int], np.ndarray]] = {}

    def build(node: PackNode, level: int, up: int) -> int:
        index = len(x)
        x.append(0.0)
        y.append(0.0)
        radius.append(0.0)
        value.append(0.0 if node.children else float(node.value))
        depth.append(level)
        parent.append(up)
        label.append(str(node.label))
        if not node.children:
            if not np.isfinite(node.value) or node.value <= 0.0:
                raise ValueError(f"叶子 {node.label!r} 的 value 必须是有限正数")
            radius[index] = float(np.sqrt(float(node.value)))
            return index

        ids = [build(child, level + 1, index) for child in node.children]
        child_radii = np.asarray([radius[child] for child in ids], dtype=np.float64)
        local = _front_chain(child_radii, relax_rounds)
        # 初排是从第一颗圆（原点）往外长出来的，包围盒中心不在原点；先把它挪到
        # 原点再量子圆包围半径，父圆才会贴着子圆（不挪的话父圆会大近一倍）。
        low = np.min(local - child_radii[:, None], axis=0)
        high = np.max(local + child_radii[:, None], axis=0)
        local = local - (low + high) / 2.0
        extent = float(np.max(np.hypot(local[:, 0], local[:, 1]) + child_radii))
        radius[index] = extent * (1.0 + padding)
        children_of[index] = (ids, local)
        return index

    root_ids = [build(node, 0, -1) for node in roots]

    # 顶层也要打包：每个根节点按自己的自然半径占一个圆；不做这一步所有根都会
    # 落在原点上（互相重叠）。
    root_radii = np.asarray([radius[index] for index in root_ids], dtype=np.float64)
    root_local = _front_chain(root_radii, relax_rounds)

    positions = np.zeros((len(x), 2), dtype=np.float64)
    stack = [
        (index, root_local[position].copy())
        for position, index in zip(range(len(root_ids)), root_ids, strict=True)
    ]
    while stack:
        index, offset = stack.pop()
        positions[index] = offset
        entry = children_of.get(index)
        if entry is None:
            continue
        ids, local = entry
        for child, point in zip(ids, local, strict=True):
            stack.append((child, offset + point))

    radii = np.asarray(radius, dtype=np.float64)
    positions, radii = _normalize(positions, radii, root_radius)
    return PackResult(
        x=positions[:, 0],
        y=positions[:, 1],
        r=radii,
        value=np.asarray(value, dtype=np.float64),
        depth=np.asarray(depth, dtype=np.int64),
        parent=np.asarray(parent, dtype=np.int64),
        label=tuple(label),
        root_radius=float(root_radius),
        order=tuple(range(len(label))),
    )
