"""层次边捆绑布局：树路径 + 控制点角度平滑 + 折线离散（SIL-1223 · B3-EDGE）。

本模块只算坐标，不新增 geom、不改 IR、不动两个渲染器：每条捆绑边最终是一串
``(x, y)`` 折线点，示例用现有 ``geom_path`` 画。算法实现 Danny Holten 的
hierarchical edge bundling（2006）：

1. **树路径**：叶 ``u`` → LCA → 叶 ``v``，节点序列复用
   :func:`ggcore.layout.tree.tree_nodes` 的圆形投影（角度 / 半径都由 TREE 给，
   这里不重算叶序，也不做第二套树布局）；
2. **控制点角度平滑**：路径上每个内部节点的角度取自身与左右邻居在单位圆上的
   加权平均 ``(1, 2, 1) / 4``，重复 ``angle_smoothing`` 轮；两个叶端点固定不动。
   在单位圆上平均是为了让 ``359°`` 与 ``1°`` 这种跨接缝的路径不被拉成 ``180°``；
3. **捆绑强度**：把控制点 ``P_i`` 与端点直弦上的同位点 ``L_i`` 混合，
   ``B_i = strength·P_i + (1 − strength)·L_i``。``strength = 0`` 是直线弦，
   ``strength = 1`` 完全沿层级路径走；默认 ``0.85`` 与 D3 ``curveBundle`` 的
   ``beta`` 默认一致（见 ``docs/notes/layout.md`` §12）；
4. **离散**：``B_i`` 之间用向心 Catmull-Rom 转三次 Bézier，再交给
   :func:`ggcore.layout.tessellate` 按弦高误差 ``≤ 0.15 pt`` 采样成折线。

坐标单位是 **pt**，原点在圆形树的圆心；叶端半径 ``radius_pt``。这个选择让
“控制点 / 端点误差 ≤ 0.15 pt”“边不与节点圆相交”这些验收断言能直接按 pt 量，
不需要再乘一个版面换算系数。节点圆只画叶端标记（示例里的 ``geom_point``）；
内部节点是树枝的分叉点，不是节点符号，也不参与“节点圆”断言。

输出（:class:`ggcore.layout.LayoutResult`）：

- ``table``：**长表折线**，每行一个采样点，列 ``x`` / ``y`` / ``group`` /
  ``edge`` / ``t`` / ``source`` / ``target`` / ``weight``；``group == edge``，
  一个 edge 一组，直接喂 ``geom_path(aes(x=, y=, group=))``；
- ``layers["nodes"]``：圆形树的节点表（TREE 的 ``tree_nodes`` 坐标换算成 pt，
  ``angle`` 仍是度、``radius`` 仍是 0..1）；
- ``layers["edges"]``：每边一行的摘要（``source`` / ``target`` / ``weight`` /
  ``label`` / ``n_points`` / ``length`` / ``straight_length`` / ``bundling_ratio``）；
- ``layers["controls"]``：每边一组控制点（``edge`` / ``index`` / ``x`` / ``y`` /
  ``angle`` / ``role``：``leaf`` / ``internal``），供验收与将来的 ``textpath`` 用；
- ``meta``：默认参数、实测误差（``max_endpoint_error_pt`` /
  ``max_control_error_pt`` / ``max_chord_error_pt`` / ``min_node_clearance_pt`` /
  ``max_path_radius_pt``）与计数。

**行 39 的沿曲线标签仍是已知 TODO**：B3-LABEL-AVOID 的
``layout/textpath.py``（SIL-1228）已在 main，但本组件还没有接线。本模块先用
:func:`edge_label_anchors` 给中点锚点 + 切线角，示例用 ``geom_text(angle=)``
旋转**整段**标签，属于有意降级；后续把锚点交给 ``textpath_layout()`` 做逐
glyph 采样即可。

numpy-only：只 import 标准库 + numpy + 同包的 ``tree``。
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from ggcore.data import ColumnTable
from ggcore.layout import LayoutResult, assemble_table, tessellate
from ggcore.layout.tree import Tree, TreeError, tree_from_linkage, tree_nodes

__all__ = [
    "DEFAULT_ANGLE_SMOOTHING",
    "DEFAULT_MAX_CHORD_ERROR_PT",
    "DEFAULT_NODE_RADIUS_PT",
    "DEFAULT_RADIUS_PT",
    "DEFAULT_SPLINE_TENSION",
    "DEFAULT_STRENGTH",
    "EDGE_GAP_PT",
    "BundleEdge",
    "EdgeBundleError",
    "edge_bundle_layout",
    "edge_label_anchors",
]

#: 捆绑强度默认值。D3 ``d3.curveBundle`` 的 ``beta`` 默认也是 0.85；Holten 2006
#: 的图示用 0.8–0.9 这一档。0 是直线弦，1 是完全沿层级路径，0.85 在“看起来
#: 成束”与“不同来源的边仍能分辨”之间。
DEFAULT_STRENGTH = 0.85
#: 控制点角度平滑轮数（每轮 ``(1, 2, 1) / 4``，两端叶角固定）。
DEFAULT_ANGLE_SMOOTHING = 2
#: 外圈（叶端）物理半径，单位 pt；4 in 宽的图默认留得下叶标签。
DEFAULT_RADIUS_PT = 120.0
#: 叶端节点圆的半径，单位 pt；边端点收在圆周上，不穿过圆心。
DEFAULT_NODE_RADIUS_PT = 3.0
#: Catmull-Rom 切线权重：1.0 是标准均匀 Catmull-Rom，0 退化成折线。
DEFAULT_SPLINE_TENSION = 1.0
#: 离散弦高误差上限（pt），与计划 §2 / TREE 的圆弧离散同一口径。
DEFAULT_MAX_CHORD_ERROR_PT = 0.15
#: 控制点相对树节点半径的向外让位（pt）：既让曲线贴着树枝走，又不压在分叉点上。
EDGE_GAP_PT = 2.0


class EdgeBundleError(ValueError):
    """边捆绑的输入不合法（叶号越界、自环、非法强度……）。"""


@dataclass(frozen=True, slots=True)
class BundleEdge:
    """一条待捆绑的叶间关系。

    ``source`` / ``target`` 是 ``Tree`` 的原始叶号（0-based），``weight`` 只用于
    线宽 / 透明度，不参与几何；``label`` 是行 39 的候选标签（没有 textpath 时
    落在中点）。
    """

    source: int
    target: int
    weight: float = 1.0
    label: str = ""


# ---------------------------------------------------------------------------
# 输入归一化
# ---------------------------------------------------------------------------


def _as_tree(source: Any) -> Tree:
    if isinstance(source, Tree):
        return source
    try:
        return tree_from_linkage(source)
    except TreeError as exc:
        raise EdgeBundleError(f"树输入不合法：{exc}") from exc


def _normalise_edges(edges: Any, n_leaves: int) -> list[BundleEdge]:
    """邻接矩阵（``np.ndarray``）或边列表 → :class:`BundleEdge` 列表。

    矩阵只取**上三角**、忽略对角线、``0`` 表示无边；边列表接受
    ``(u, v)`` / ``(u, v, weight)`` / ``(u, v, weight, label)`` 四元组，顺序
    原样保留（输出行序就是输入边序）。
    """
    if isinstance(edges, np.ndarray):
        matrix = np.asarray(edges, dtype=np.float64)
        if matrix.ndim != 2 or matrix.shape != (n_leaves, n_leaves):
            raise EdgeBundleError(f"邻接矩阵必须是 ({n_leaves}, {n_leaves})，实际 {matrix.shape}")
        if not np.all(np.isfinite(matrix)):
            raise EdgeBundleError("邻接矩阵里有非有限值")
        if np.any(matrix < 0):
            raise EdgeBundleError("邻接矩阵的权重不能为负")
        rows: list[BundleEdge] = []
        for i in range(n_leaves):
            for j in range(i + 1, n_leaves):
                weight = float(matrix[i, j])
                if weight > 0:
                    rows.append(BundleEdge(i, j, weight))
        return rows

    if isinstance(edges, (str, bytes)) or not isinstance(edges, Sequence):
        raise EdgeBundleError(
            "edges 必须是 np.ndarray 邻接矩阵，或 [(u, v), (u, v, weight), BundleEdge] 形式的序列"
        )

    rows = []
    for index, item in enumerate(edges):
        if isinstance(item, BundleEdge):
            edge = item
        elif isinstance(item, Sequence) and not isinstance(item, (str, bytes)):
            values = list(item)
            if len(values) not in (2, 3, 4):
                raise EdgeBundleError(
                    f"第 {index} 条边应有 2–4 个元素 (u, v[, weight[, label]])，"
                    f"实际 {len(values)} 个"
                )
            source, target = values[0], values[1]
            weight = values[2] if len(values) >= 3 else 1.0
            label = values[3] if len(values) == 4 else ""
            edge = BundleEdge(int(source), int(target), float(weight), str(label))
        else:
            raise EdgeBundleError(
                f"第 {index} 条边既不是 BundleEdge，也不是 (u, v…) 序列：{item!r}"
            )
        if not 0 <= edge.source < n_leaves or not 0 <= edge.target < n_leaves:
            raise EdgeBundleError(
                f"第 {index} 条边的叶号越界：{edge.source} / {edge.target}"
                f"（一共 {n_leaves} 个叶，编号 0..{n_leaves - 1}）"
            )
        if edge.source == edge.target:
            raise EdgeBundleError(f"第 {index} 条边是自环：{edge.source}")
        if not math.isfinite(edge.weight) or edge.weight <= 0:
            raise EdgeBundleError(f"第 {index} 条边的权重必须是正的有限数：{edge.weight!r}")
        rows.append(edge)
    return rows


# ---------------------------------------------------------------------------
# 树路径 / 角度平滑
# ---------------------------------------------------------------------------


def _tree_path(parent: np.ndarray, source: int, target: int) -> list[int]:
    """叶 ``source`` → LCA → 叶 ``target`` 的节点序列（两端都包含）。"""
    upward: list[int] = []
    cursor = source
    while cursor != -1:
        upward.append(cursor)
        cursor = int(parent[cursor])
    ancestors = set(upward)
    downward: list[int] = []
    cursor = target
    while cursor not in ancestors:
        downward.append(cursor)
        cursor = int(parent[cursor])
    lca = cursor
    # upward 是 source 到根；截到 LCA 为止。
    up_path = upward[: upward.index(lca) + 1]
    return up_path + downward[::-1]


def _smooth_angles(angles_deg: np.ndarray, rounds: int) -> np.ndarray:
    """在单位圆上对内部节点的角度做 ``(1, 2, 1) / 4`` 平滑；两端固定。

    用复数平均而不是直接对度数取平均，``359°`` / ``1°`` 这种跨接缝的角度才会
    得到 ``0°`` 而不是 ``180°``。权重和为零（严格对跖）时保留原角度。
    """
    radians = np.deg2rad(np.asarray(angles_deg, dtype=np.float64))
    if rounds <= 0 or radians.size < 3:
        return radians
    for _ in range(rounds):
        updated = radians.copy()
        for index in range(1, radians.size - 1):
            total = (
                np.exp(1j * radians[index - 1])
                + 2.0 * np.exp(1j * radians[index])
                + np.exp(1j * radians[index + 1])
            )
            if abs(total) > 1e-12:
                updated[index] = float(np.angle(total))
        radians = updated
    return radians


def _control_points(
    path: list[int],
    angles_deg: np.ndarray,
    radii_pt: np.ndarray,
    *,
    strength: float,
    angle_smoothing: int,
    radius_pt: float,
    node_radius_pt: float,
) -> tuple[np.ndarray, np.ndarray]:
    """一条边的控制点与端点。

    返回 ``(controls, roles)``：``controls`` 是 ``(k, 2)``，首尾是叶端圆上的
    附着点，中间是内部节点在“节点半径 + 让位”处的控制点；``roles`` 是
    ``leaf`` / ``internal`` 字符串数组。
    """
    path_angles = angles_deg[np.asarray(path, dtype=np.int64)]
    smoothed = _smooth_angles(path_angles, angle_smoothing)

    # 叶端附着点：从叶心沿径向向内收 node_radius_pt，边正好切在节点圆上。
    attach_radius = radius_pt - node_radius_pt
    attach = np.stack(
        [
            attach_radius * np.cos(smoothed[[0, -1]]),
            attach_radius * np.sin(smoothed[[0, -1]]),
        ],
        axis=1,
    )

    count = len(path)
    if count <= 2:
        return attach, np.asarray(["leaf", "leaf"], dtype=str)

    # 内部节点：沿用 TREE 的半径，向外让出 node_radius + EDGE_GAP，并夹在
    # 叶端圆内部，避免控制点跑到叶节点圆或画布外面。
    inner_cap = radius_pt - node_radius_pt - EDGE_GAP_PT
    control_radius = np.minimum(
        radii_pt[np.asarray(path[1:-1], dtype=np.int64)] + node_radius_pt + EDGE_GAP_PT,
        inner_cap,
    )
    raw = np.stack(
        [
            control_radius * np.cos(smoothed[1:-1]),
            control_radius * np.sin(smoothed[1:-1]),
        ],
        axis=1,
    )

    # 直弦参照点：与内部点同参数 t = i / (k−1) 的线性插值。
    steps = count - 1
    fractions = np.arange(1, count - 1, dtype=np.float64) / steps
    straight = attach[0] + fractions[:, None] * (attach[1] - attach[0])
    controls = strength * raw + (1.0 - strength) * straight
    return np.vstack([attach[0], controls, attach[1]]), np.asarray(
        ["leaf", *(["internal"] * (count - 2)), "leaf"], dtype=str
    )


# ---------------------------------------------------------------------------
# 曲线离散 / 误差测量
# ---------------------------------------------------------------------------


def _catmull_rom(route: np.ndarray, tension: float) -> np.ndarray:
    """均匀 Catmull-Rom：``(m, 2)`` 路由点 → ``(m−1, 4, 2)`` 三次 Bézier。"""
    count = route.shape[0]
    if count < 2:
        raise EdgeBundleError("至少要有两个控制点才能插值")
    controls = np.empty((count - 1, 4, 2), dtype=np.float64)
    for index in range(count - 1):
        previous = route[index - 1] if index > 0 else route[index]
        start = route[index]
        end = route[index + 1]
        following = route[index + 2] if index + 2 < count else route[index + 1]
        controls[index, 0] = start
        controls[index, 1] = start + tension * (end - previous) / 6.0
        controls[index, 2] = end - tension * (following - start) / 6.0
        controls[index, 3] = end
    return controls


def _cubic_point(control: np.ndarray, t: np.ndarray) -> np.ndarray:
    """一条三次 Bézier 在参数 ``t``（一维）处的点。"""
    u = 1.0 - t
    return (
        (u**3)[:, None] * control[0]
        + (3.0 * u**2 * t)[:, None] * control[1]
        + (3.0 * u * t**2)[:, None] * control[2]
        + (t**3)[:, None] * control[3]
    )


def _point_to_polyline(points: np.ndarray, line: np.ndarray) -> np.ndarray:
    """每个点 → 折线的最短距离（点/线段投影，向量化）。"""
    starts = line[:-1]
    ends = line[1:]
    spans = ends - starts
    length2 = np.sum(spans * spans, axis=1)
    offsets = points[:, None, :] - starts[None, :, :]
    fractions = np.sum(offsets * spans[None, :, :], axis=2) / np.where(length2 > 0, length2, 1.0)
    fractions = np.clip(fractions, 0.0, 1.0)
    projected = starts[None, :, :] + fractions[:, :, None] * spans[None, :, :]
    return np.min(np.linalg.norm(points[:, None, :] - projected, axis=2), axis=1)


def _segment_distance_to_points(line: np.ndarray, points: np.ndarray) -> np.ndarray:
    """每个点 → 折线（线段集合）的最短距离；折线是 ``(n, 2)``。"""
    starts = line[:-1]
    ends = line[1:]
    spans = ends - starts
    length2 = np.sum(spans * spans, axis=1)
    offsets = points[:, None, :] - starts[None, :, :]
    fractions = np.sum(offsets * spans[None, :, :], axis=2) / np.where(length2 > 0, length2, 1.0)
    fractions = np.clip(fractions, 0.0, 1.0)
    projected = starts[None, :, :] + fractions[:, :, None] * spans[None, :, :]
    return np.min(np.linalg.norm(points[:, None, :] - projected, axis=2), axis=1)


def _measure_chord_error(controls: np.ndarray, polyline: np.ndarray) -> float:
    """精确曲线到离散折线的最大距离（每个 Bézier 段 33 个采样点）。"""
    worst = 0.0
    for segment in controls:
        curve = _cubic_point(segment, np.linspace(0.0, 1.0, 33))
        distance = float(np.max(_point_to_polyline(curve, polyline)))
        worst = max(worst, distance)
    return worst


# ---------------------------------------------------------------------------
# 主布局
# ---------------------------------------------------------------------------


def edge_bundle_layout(
    source: Tree | Sequence[Sequence[float]] | np.ndarray,
    edges: Any,
    *,
    strength: float = DEFAULT_STRENGTH,
    angle_smoothing: int = DEFAULT_ANGLE_SMOOTHING,
    radius_pt: float = DEFAULT_RADIUS_PT,
    node_radius_pt: float = DEFAULT_NODE_RADIUS_PT,
    spline_tension: float = DEFAULT_SPLINE_TENSION,
    max_chord_error_pt: float = DEFAULT_MAX_CHORD_ERROR_PT,
    min_segments: int = 8,
    max_segments: int = 256,
) -> LayoutResult:
    """把叶间关系捆绑成沿树路径弯曲的折线（单位 pt）。

    Parameters
    ----------
    source:
        :class:`~ggcore.layout.tree.Tree` 或 scipy 风格 ``(n−1)×3`` linkage。
    edges:
        ``n×n`` 邻接矩阵（``np.ndarray``，取上三角、0 表示无边），或
        ``[(u, v), (u, v, weight), (u, v, weight, label)]`` / :class:`BundleEdge`
        的序列。叶号是 ``Tree`` 的原始叶号（0-based）。
    strength:
        捆绑强度 0..1；默认 0.85（D3 ``curveBundle`` 默认）。
    angle_smoothing:
        控制点角度平滑轮数；默认 2，0 表示不平滑。
    radius_pt / node_radius_pt:
        叶端外圈半径 / 节点圆半径（pt）。
    spline_tension:
        Catmull-Rom 切线权重；1.0 是标准曲线，0 退化成折线。
    max_chord_error_pt / min_segments / max_segments:
        离散参数，直接传给 :func:`ggcore.layout.tessellate`。

    返回的 ``table`` 是长表折线；`layers` / `meta` 见模块 docstring。
    """
    if not 0.0 <= strength <= 1.0:
        raise EdgeBundleError(f"strength 必须在 0..1 之间，收到 {strength!r}")
    if not math.isfinite(strength):
        raise EdgeBundleError("strength 必须是有限数")
    if angle_smoothing < 0:
        raise EdgeBundleError(f"angle_smoothing 不能为负：{angle_smoothing!r}")
    if not (radius_pt > 0 and math.isfinite(radius_pt)):
        raise EdgeBundleError(f"radius_pt 必须是正的有限数：{radius_pt!r}")
    if not (0 < node_radius_pt < radius_pt):
        raise EdgeBundleError(f"node_radius_pt 必须在 (0, radius_pt) 内：{node_radius_pt!r}")
    if radius_pt - node_radius_pt - EDGE_GAP_PT <= 0:
        raise EdgeBundleError("radius_pt 太小，叶端圆收进控制点后没有剩余空间")
    if not (spline_tension >= 0 and math.isfinite(spline_tension)):
        raise EdgeBundleError(f"spline_tension 必须是非负有限数：{spline_tension!r}")
    if not (max_chord_error_pt > 0 and math.isfinite(max_chord_error_pt)):
        raise EdgeBundleError(f"max_chord_error_pt 必须是正的有限数：{max_chord_error_pt!r}")

    tree = _as_tree(source)
    n_leaves = tree.n_leaves
    if n_leaves < 2:
        raise EdgeBundleError("至少要有 2 个叶")
    edge_rows = _normalise_edges(edges, n_leaves)
    if not edge_rows:
        raise EdgeBundleError("没有可捆绑的边（邻接矩阵全为 0 或边列表为空）")

    nodes = tree_nodes(tree, projection="circular", radius_pt=radius_pt)
    angles = np.asarray(nodes.column("angle").values, dtype=np.float64)
    radii = np.asarray(nodes.column("radius").values, dtype=np.float64) * radius_pt
    parent = tree.parent()

    point_x: list[float] = []
    point_y: list[float] = []
    group: list[int] = []
    t_values: list[float] = []
    edge_ids: list[int] = []
    source_ids: list[int] = []
    target_ids: list[int] = []
    weights: list[float] = []

    control_rows: dict[str, list[Any]] = {
        "edge": [],
        "index": [],
        "x": [],
        "y": [],
        "angle": [],
        "role": [],
    }
    edge_summary: dict[str, list[Any]] = {
        "edge": [],
        "source": [],
        "target": [],
        "weight": [],
        "label": [],
        "n_points": [],
        "length": [],
        "straight_length": [],
        "bundling_ratio": [],
    }

    max_endpoint_error = 0.0
    max_control_error = 0.0
    max_chord_error = 0.0
    min_clearance = math.inf
    max_radius = 0.0
    leaf_centres = np.stack(
        [
            radii[:n_leaves] * np.cos(np.deg2rad(angles[:n_leaves])),
            radii[:n_leaves] * np.sin(np.deg2rad(angles[:n_leaves])),
        ],
        axis=1,
    )

    for edge_id, edge in enumerate(edge_rows):
        path = _tree_path(parent, edge.source, edge.target)
        route, roles = _control_points(
            path,
            angles,
            radii,
            strength=strength,
            angle_smoothing=angle_smoothing,
            radius_pt=radius_pt,
            node_radius_pt=node_radius_pt,
        )
        controls = _catmull_rom(route, spline_tension)
        polyline = tessellate(
            controls,
            max_chord_error=max_chord_error_pt,
            min_segments=min_segments,
            max_segments=max_segments,
        )
        if polyline.shape[0] < 2:
            raise EdgeBundleError(f"第 {edge_id} 条边离散后不足两个点")

        for index, point in enumerate(route):
            control_rows["edge"].append(edge_id)
            control_rows["index"].append(index)
            control_rows["x"].append(float(point[0]))
            control_rows["y"].append(float(point[1]))
            control_rows["angle"].append(math.degrees(math.atan2(float(point[1]), float(point[0]))))
            control_rows["role"].append(str(roles[index]))

        endpoint_error = max(
            float(np.linalg.norm(polyline[0] - route[0])),
            float(np.linalg.norm(polyline[-1] - route[-1])),
        )
        control_error = float(np.max(_point_to_polyline(route, polyline)))
        chord_error = _measure_chord_error(controls, polyline)
        clearance = float(
            np.min(_segment_distance_to_points(polyline, leaf_centres)) - node_radius_pt
        )
        radius_here = float(np.max(np.linalg.norm(polyline, axis=1)))
        max_endpoint_error = max(max_endpoint_error, endpoint_error)
        max_control_error = max(max_control_error, control_error)
        max_chord_error = max(max_chord_error, chord_error)
        min_clearance = min(min_clearance, clearance)
        max_radius = max(max_radius, radius_here)

        straight_length = float(np.linalg.norm(route[-1] - route[0]))
        length = float(np.sum(np.linalg.norm(np.diff(polyline, axis=0), axis=1)))
        point_x.extend(polyline[:, 0].tolist())
        point_y.extend(polyline[:, 1].tolist())
        group.extend([edge_id] * polyline.shape[0])
        t_values.extend(np.linspace(0.0, 1.0, polyline.shape[0]).tolist())
        edge_ids.extend([edge_id] * polyline.shape[0])
        source_ids.extend([edge.source] * polyline.shape[0])
        target_ids.extend([edge.target] * polyline.shape[0])
        weights.extend([edge.weight] * polyline.shape[0])

        edge_summary["edge"].append(edge_id)
        edge_summary["source"].append(edge.source)
        edge_summary["target"].append(edge.target)
        edge_summary["weight"].append(edge.weight)
        edge_summary["label"].append(edge.label)
        edge_summary["n_points"].append(int(polyline.shape[0]))
        edge_summary["length"].append(length)
        edge_summary["straight_length"].append(straight_length)
        edge_summary["bundling_ratio"].append(
            length / straight_length if straight_length > 0 else 1.0
        )

    table = assemble_table(
        {
            "x": np.asarray(point_x, dtype=np.float64),
            "y": np.asarray(point_y, dtype=np.float64),
            "group": np.asarray(group, dtype=np.int64),
            "edge": np.asarray(edge_ids, dtype=np.int64),
            "t": np.asarray(t_values, dtype=np.float64),
            "source": np.asarray(source_ids, dtype=np.int64),
            "target": np.asarray(target_ids, dtype=np.int64),
            "weight": np.asarray(weights, dtype=np.float64),
        }
    )
    node_columns = {
        name: nodes.column(name).values
        for name in (
            "node",
            "parent",
            "leaf",
            "height",
            "is_leaf",
            "leaf_order",
            "x",
            "y",
            "angle",
            "radius",
        )
    }
    node_columns["x"] = np.asarray(node_columns["x"], dtype=np.float64) * radius_pt
    node_columns["y"] = np.asarray(node_columns["y"], dtype=np.float64) * radius_pt
    control_table = assemble_table(
        {
            "edge": np.asarray(control_rows["edge"], dtype=np.int64),
            "index": np.asarray(control_rows["index"], dtype=np.int64),
            "x": np.asarray(control_rows["x"], dtype=np.float64),
            "y": np.asarray(control_rows["y"], dtype=np.float64),
            "angle": np.asarray(control_rows["angle"], dtype=np.float64),
            "role": np.asarray(control_rows["role"], dtype=str),
        }
    )
    summary_table = assemble_table(
        {
            "edge": np.asarray(edge_summary["edge"], dtype=np.int64),
            "source": np.asarray(edge_summary["source"], dtype=np.int64),
            "target": np.asarray(edge_summary["target"], dtype=np.int64),
            "weight": np.asarray(edge_summary["weight"], dtype=np.float64),
            "label": np.asarray(edge_summary["label"], dtype=str),
            "n_points": np.asarray(edge_summary["n_points"], dtype=np.int64),
            "length": np.asarray(edge_summary["length"], dtype=np.float64),
            "straight_length": np.asarray(edge_summary["straight_length"], dtype=np.float64),
            "bundling_ratio": np.asarray(edge_summary["bundling_ratio"], dtype=np.float64),
        }
    )

    return LayoutResult(
        table=table,
        bounds=(-radius_pt, -radius_pt, radius_pt, radius_pt),
        order=tuple(range(len(edge_rows))),
        kind="edge-bundle",
        layers={
            "nodes": assemble_table(node_columns),
            "edges": summary_table,
            "controls": control_table,
        },
        meta={
            "strength": float(strength),
            "angle_smoothing": int(angle_smoothing),
            "spline_tension": float(spline_tension),
            "projection": "circular",
            "radius_pt": float(radius_pt),
            "node_radius_pt": float(node_radius_pt),
            "edge_gap_pt": EDGE_GAP_PT,
            "max_chord_error_pt": float(max_chord_error_pt),
            "leaves": int(n_leaves),
            "edges": len(edge_rows),
            "points": int(table.nrows),
            "max_endpoint_error_pt": max_endpoint_error,
            "max_control_error_pt": max_control_error,
            "max_chord_error_measurement_pt": max_chord_error,
            "min_node_clearance_pt": min_clearance,
            "max_path_radius_pt": max_radius,
        },
    )


def edge_label_anchors(result: LayoutResult, *, t: float = 0.5) -> ColumnTable:
    """每条边在弧长比例 ``t`` 处的锚点 + 切线角（行 39 的降级方案）。

    ``t = 0.5`` 是中点。角度折到 ``(-90°, 90°]``，保证文字不会上下颠倒。返回
    列 ``edge`` / ``x`` / ``y`` / ``angle`` / ``label``。真正的逐 glyph 沿曲线
    排版在 B3-LABEL-AVOID 的 ``textpath`` 接线前是 TODO（见模块 docstring）。
    """
    if not 0.0 <= t <= 1.0:
        raise EdgeBundleError(f"t 必须在 0..1 之间，收到 {t!r}")
    if result.kind != "edge-bundle":
        raise EdgeBundleError(f"不是 edge-bundle 布局结果：{result.kind!r}")
    summary = result.layer("edges")
    table = result.table
    group = np.asarray(table.column("group").values, dtype=np.int64)
    x = np.asarray(table.column("x").values, dtype=np.float64)
    y = np.asarray(table.column("y").values, dtype=np.float64)
    labels = [str(value) for value in summary.column("label").values.tolist()]

    anchor_x: list[float] = []
    anchor_y: list[float] = []
    anchor_angle: list[float] = []
    anchor_edge: list[int] = []
    anchor_label: list[str] = []
    for edge_id in range(summary.nrows):
        rows = np.flatnonzero(group == edge_id)
        if rows.size < 2:
            continue
        px = x[rows]
        py = y[rows]
        spans = np.hypot(np.diff(px), np.diff(py))
        cumulative = np.concatenate([[0.0], np.cumsum(spans)])
        total = float(cumulative[-1])
        target = t * total
        index = int(np.searchsorted(cumulative, target, side="right") - 1)
        index = max(0, min(index, rows.size - 2))
        segment = float(spans[index])
        local = 0.0 if segment <= 0 else float((target - cumulative[index]) / segment)
        local = min(max(local, 0.0), 1.0)
        ax = float(px[index] + local * (px[index + 1] - px[index]))
        ay = float(py[index] + local * (py[index + 1] - py[index]))
        dx = float(px[index + 1] - px[index])
        dy = float(py[index + 1] - py[index])
        angle = math.degrees(math.atan2(dy, dx))
        if angle > 90.0:
            angle -= 180.0
        elif angle <= -90.0:
            angle += 180.0
        anchor_x.append(ax)
        anchor_y.append(ay)
        anchor_angle.append(angle)
        anchor_edge.append(edge_id)
        anchor_label.append(labels[edge_id])
    return assemble_table(
        {
            "edge": np.asarray(anchor_edge, dtype=np.int64),
            "x": np.asarray(anchor_x, dtype=np.float64),
            "y": np.asarray(anchor_y, dtype=np.float64),
            "angle": np.asarray(anchor_angle, dtype=np.float64),
            "label": np.asarray(anchor_label, dtype=str),
        }
    )
