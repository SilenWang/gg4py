"""B3-LABEL-AVOID · 标签避让布局（纯 numpy；计划 §6.7，SIL-1196 行 2 / 3 / 7 / 17 / 110）。

对「散点上的文字标签」做**确定性**避让：先按输入顺序逐条贪心找一个不与已放标签
相撞的位置，再做固定轮数的成对排斥松弛；全过程没有随机数，同一输入跨进程结果
逐位相同（``tests/test_layout_label.py`` 里起两个子进程比 sha256）。

坐标契约（与 ``docs/notes/layout.md`` §9 一致）：

- 输入是**数据坐标**下的锚点 ``x`` / ``y``；``panel`` 给面板范围
  （``xmin, xmax, ymin, ymax``，即 ``ggplot_build()$layout$panel_params`` 的
  ``x_range`` / ``y_range``，含 expand），``panel_size_pt`` 给面板的物理尺寸
  （pt）。两者合起来就是数据单位 ↔ pt 的仿射变换——避让判据「bbox 两两不重叠、
  留 1 pt 余量」在 **pt** 里算，回数据坐标时不丢精度。
- 文本 bbox 的宽度 / 高度来自 :func:`label_sizes`，即仓库既有的度量口径
  （``ggcore.metrics.fallback.default_metrics()`` 的兜底表，``strwidth()`` /
  ``strheight()`` 返回英寸），**不新建字体表**；``metrics`` 可以注入，但只要
  接口相同（``strwidth`` / ``strheight`` / ``descent`` 收 ``fontsize`` / ``cex`` /
  ``font`` 关键字、返回英寸），两端就是同一份规则。口径见
  ``docs/notes/metrics-ledger.md`` 的「B3-LABEL · 逐 glyph 与整段 advance」。
- 位移量、引线长短、残余重叠都以 **pt** 记：``meta["max_overlap_pt"]`` 是 1 pt
  余量口径下所有标签对里最大的「还差多少 pt 才分开」，收敛时严格为 0。

给出引线（``layers["leaders"]``）的标签是位移超过 ``leader_min_pt`` 的那些；
引线终点取 bbox 上离锚点最近的点，所以短位移不会画出一根 0.2 pt 的毛刺。

已知与 ``ggrepel`` 的观感差距写在 ``docs/notes/layout.md`` §9.4：本模块不做
「避开所有数据点」的全局力模型，也不做每轮重新排序的可变优先级——这两条是
ggrepel 位置随机的根源，也是 T3 口径只比「无重叠 + bbox / 墨迹」的原因。
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np

from ggcore.layout import LayoutResult, assemble_table

__all__ = [
    "DEFAULT_SIZE_PT",
    "LabelError",
    "label_sizes",
    "repel_labels",
]

#: ``geom_text(size = 3.88)``（mm）对应的字号——ggplot2 的缺省值 11 pt 附近。
#: 直接给 pt 是为了让 bbox 度量与 ``geom_text`` 的 ``size.unit`` 解耦。
DEFAULT_SIZE_PT = 10.99

#: 1 in = 72 pt（与 ``ggcore.metrics`` 的换算同口径）。
_PT_PER_INCH = 72.0

#: 候选方向（pt 坐标，y 向下）。先右后左再上下：折行标签 / 线尾标签优先横向偏移，
#: 与 ggrepel 的直觉一致，同时保证顺序固定（没有排序、没有随机）。
_DIRECTIONS: tuple[tuple[float, float], ...] = (
    (1.0, 0.0),
    (-1.0, 0.0),
    (0.0, -1.0),
    (0.0, 1.0),
    (0.7071067811865476, 0.7071067811865476),
    (-0.7071067811865476, 0.7071067811865476),
    (0.7071067811865476, -0.7071067811865476),
    (-0.7071067811865476, -0.7071067811865476),
)


class LabelError(ValueError):
    """标签避让布局的入参错误。"""


# ---------------------------------------------------------------------------
# 度量
# ---------------------------------------------------------------------------


def _default_metrics() -> Any:
    """缺省度量：兜底表（浏览器与门禁同一份，见 ``metrics-ledger`` M0-7）。

    延迟 import：布局包被 ``ggcore.layout`` 顶层导入时不希望顺带解码 79 KB 的
    度量表；只有真正调用布局时才付这份成本。
    """
    from ggcore.metrics.fallback import default_metrics

    return default_metrics()


def _positive(value: Any, name: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise LabelError(f"{name} 必须是数值，收到 {value!r}") from None
    if not np.isfinite(number) or number <= 0.0:
        raise LabelError(f"{name} 必须是正的有限数，收到 {number!r}")
    return number


def label_sizes(
    labels: Sequence[str],
    *,
    size_pt: float = DEFAULT_SIZE_PT,
    family: str = "sans",
    metrics: Any = None,
    descent: bool = True,
) -> tuple[np.ndarray[Any, Any], np.ndarray[Any, Any]]:
    """每条标签的 ``(宽, 高)``，单位 pt（逐行取最宽，多行按行距累加）。

    宽度走 ``metrics.strwidth()``（R 的 ``stringWidth()`` 对等物）；高度是
    ``strheight()``（R 的 cap height 口径）+ descent——``strheight()`` 只给
    cap 高，bbox 判定要连下伸部一起算，否则 ``g`` / ``y`` 的尾巴会压到下一行。
    ``descent=False`` 时只用 ``strheight()``（与 ``geom_text`` 的盒高同口径）。

    空串宽高都是 0，但仍然占一行（调用方可以据此保留它的行号）。
    """
    size = _positive(size_pt, "size_pt")
    provider = metrics if metrics is not None else _default_metrics()
    texts = ["" if label is None else str(label) for label in labels]
    widths = np.zeros(len(texts), dtype=np.float64)
    heights = np.zeros(len(texts), dtype=np.float64)
    for index, text in enumerate(texts):
        if not text:
            continue
        widths[index] = (
            float(provider.strwidth(text, fontsize=size, cex=1.0, font=family)) * _PT_PER_INCH
        )
        height = float(provider.strheight(text, fontsize=size, cex=1.0, font=family)) * _PT_PER_INCH
        if descent:
            method = getattr(provider, "descent", None)
            if callable(method):
                try:
                    height += float(method(fontsize=size, cex=1.0, font=family)) * _PT_PER_INCH
                except TypeError:  # pragma: no cover - 只服务单元测试的假度量
                    height += 0.22 * size
            else:
                height += 0.22 * size
        heights[index] = height
    return widths, heights


def _half_extents(
    widths: np.ndarray[Any, Any],
    heights: np.ndarray[Any, Any],
    angles: np.ndarray[Any, Any],
) -> tuple[np.ndarray[Any, Any], np.ndarray[Any, Any]]:
    """旋转后的**轴对齐外包框**半宽 / 半高（pt）。"""
    radians = np.radians(angles)
    cos = np.abs(np.cos(radians))
    sin = np.abs(np.sin(radians))
    return (widths * cos + heights * sin) / 2.0, (widths * sin + heights * cos) / 2.0


def _panel(
    panel: Sequence[float], panel_size_pt: Sequence[float]
) -> tuple[float, float, float, float, float, float]:
    """校验并拆开 ``(xmin, xmax, ymin, ymax)`` 与 ``(宽, 高)``。"""
    try:
        xmin, xmax, ymin, ymax = (float(value) for value in panel)
    except (TypeError, ValueError):
        raise LabelError("panel 必须是 (xmin, xmax, ymin, ymax) 四个数") from None
    if not (np.isfinite([xmin, xmax, ymin, ymax]).all()):
        raise LabelError(f"panel 必须是有限数，收到 {panel!r}")
    if xmax <= xmin:
        raise LabelError(f"panel 的 x 范围必须递增，收到 ({xmin}, {xmax})")
    if ymax <= ymin:
        raise LabelError(f"panel 的 y 范围必须递增，收到 ({ymin}, {ymax})")
    try:
        width, height = (float(value) for value in panel_size_pt)
    except (TypeError, ValueError):
        raise LabelError("panel_size_pt 必须是 (宽, 高) 两个数") from None
    if width <= 0.0 or height <= 0.0:
        raise LabelError(f"panel_size_pt 必须为正，收到 ({width}, {height})")
    return xmin, xmax, ymin, ymax, width, height


def _to_pt(
    x: np.ndarray[Any, Any],
    y: np.ndarray[Any, Any],
    panel: tuple[float, float, float, float, float, float],
) -> tuple[np.ndarray[Any, Any], np.ndarray[Any, Any]]:
    """数据坐标 → 面板 pt 坐标（原点左上，y 向下）。"""
    xmin, xmax, ymin, ymax, width, height = panel
    px = (x - xmin) / (xmax - xmin) * width
    py = (ymax - y) / (ymax - ymin) * height
    return px, py


def _to_data(
    px: np.ndarray[Any, Any],
    py: np.ndarray[Any, Any],
    panel: tuple[float, float, float, float, float, float],
) -> tuple[np.ndarray[Any, Any], np.ndarray[Any, Any]]:
    xmin, xmax, ymin, ymax, width, height = panel
    x = xmin + px / width * (xmax - xmin)
    y = ymax - py / height * (ymax - ymin)
    return x, y


def _required_offset(
    half_w: float,
    half_h: float,
    direction: tuple[float, float],
    gap: float,
) -> float:
    """沿 ``direction`` 走到「bbox 离锚点至少 ``gap`` pt」需要的最小位移。"""
    dx, dy = direction
    limits: list[float] = []
    if abs(dx) > 1e-12:
        limits.append((half_w + gap) / abs(dx))
    if abs(dy) > 1e-12:
        limits.append((half_h + gap) / abs(dy))
    return min(limits) if limits else 0.0


def _overlap(
    left: tuple[float, float, float, float],
    right: tuple[float, float, float, float],
) -> float:
    """两个半宽 / 半高框重叠时还差多少 pt 才分开（不重叠返回 0）。"""
    dx = abs(left[0] - right[0])
    dy = abs(left[1] - right[1])
    overlap_x = left[2] + right[2] - dx
    overlap_y = left[3] + right[3] - dy
    if overlap_x <= 0.0 or overlap_y <= 0.0:
        return 0.0
    return float(min(overlap_x, overlap_y))


def repel_labels(
    x: Any,
    y: Any,
    labels: Sequence[str],
    *,
    panel: Sequence[float],
    panel_size_pt: Sequence[float],
    size_pt: float = DEFAULT_SIZE_PT,
    family: str = "sans",
    angle: Any = None,
    margin_pt: float = 1.0,
    point_padding_pt: float = 2.0,
    step_pt: float = 4.0,
    max_rings: int = 24,
    leader_min_pt: float = 1.5,
    max_iterations: int = 200,
    obstacles: tuple[Any, Any, float] | None = None,
    metrics: Any = None,
) -> LayoutResult:
    """确定性标签避让；返回 :class:`~ggcore.layout.LayoutResult`。

    Parameters
    ----------
    x / y:
        标签锚点的数据坐标（等长一维序列）。
    labels:
        标签文本；与 ``x`` / ``y`` 等长，空串仍然占一行（宽高为 0）。
    panel:
        面板范围 ``(xmin, xmax, ymin, ymax)``——用**含 expand 的**范围，调用方
        直接取 ``ggplot_build()`` 的 ``panel_params.x_range`` / ``y_range``。
    panel_size_pt:
        面板的物理尺寸 pt：``plot_layout(build).panel_boxes[panel]`` 的宽高 × 72/2.54。
    margin_pt:
        标签 bbox 之间要留的最小间隙（验收门槛 1 pt）。
    point_padding_pt:
        标签 bbox 与**自己的锚点**之间的最小间隙；``0`` 允许标签压在锚点上。
    step_pt / max_rings:
        贪心候选的环间距与最远环数（候选数 = 8 × ``max_rings``）。
    leader_min_pt:
        位移超过它就记一条引线。
    max_iterations:
        成对排斥松弛的轮数上限；到这个数还没分开就置 ``meta["converged"] =
        False`` 并如实记录 ``max_overlap_pt``（不静默返回「已收敛」）。
    obstacles:
        可选的额外障碍 ``(x, y, 半径 pt)``，例如全部数据点；按方盒参与判定。
    metrics:
        度量实现（默认 ``default_metrics()``）。

    Returns
    -------
    LayoutResult
        ``table``：``x`` / ``y``（最终锚点，数据坐标）/ ``label`` / ``angle`` /
        ``shift_pt`` / ``moved`` / ``anchor_x`` / ``anchor_y``（原始锚点）。
        ``layers["leaders"]``：``x`` / ``y`` / ``xend`` / ``yend`` / ``label``，
        可直接喂 ``geom_segment()``。``meta`` 里是验收用的数字：``iterations`` /
        ``converged`` / ``max_overlap_pt`` / ``max_shift_pt`` / ``n_moved``。
    """
    xs = np.asarray(x, dtype=np.float64).ravel()
    ys = np.asarray(y, dtype=np.float64).ravel()
    if xs.size != ys.size:
        raise LabelError(f"x / y 长度不一致：{xs.size} != {ys.size}")
    count = xs.size
    if count == 0:
        raise LabelError("至少要有 1 个标签")
    if count != len(labels):
        raise LabelError(f"labels 有 {len(labels)} 条，x / y 有 {count} 个")
    if not (np.isfinite(xs).all() and np.isfinite(ys).all()):
        raise LabelError("x / y 必须是有限数（NA 标签请先剔除）")

    geometry = _panel(panel, panel_size_pt)
    margin = float(margin_pt)
    if margin < 0.0:
        raise LabelError(f"margin_pt 不能为负，收到 {margin_pt!r}")
    padding = float(point_padding_pt)
    if padding < 0.0:
        raise LabelError(f"point_padding_pt 不能为负，收到 {point_padding_pt!r}")
    step = _positive(step_pt, "step_pt")
    rings = int(max_rings)
    if rings < 1:
        raise LabelError(f"max_rings 至少为 1，收到 {max_rings!r}")
    iterations_cap = int(max_iterations)
    if iterations_cap < 0:
        raise LabelError(f"max_iterations 不能为负，收到 {max_iterations!r}")

    widths, heights = label_sizes(labels, size_pt=size_pt, family=family, metrics=metrics)
    angles = (
        np.zeros(count, dtype=np.float64)
        if angle is None
        else np.asarray(angle, dtype=np.float64).ravel()
    )
    if angles.size != count:
        raise LabelError(f"angle 有 {angles.size} 个值，x / y 有 {count} 个")
    half_w, half_h = _half_extents(widths, heights, angles)
    # 判定用「外扩半个 margin」的框：两框不重叠 ⇔ 真实间隙 ≥ margin。
    margin_half = margin / 2.0
    inflate_w = half_w + margin_half
    inflate_h = half_h + margin_half

    anchor_px, anchor_py = _to_pt(xs, ys, geometry)
    width_pt, height_pt = geometry[4], geometry[5]

    obstacle_cx: np.ndarray[Any, Any] = np.zeros(0, dtype=np.float64)
    obstacle_cy: np.ndarray[Any, Any] = np.zeros(0, dtype=np.float64)
    obstacle_half = 0.0
    if obstacles is not None:
        ox, oy, radius = obstacles
        oxs = np.asarray(ox, dtype=np.float64).ravel()
        oys = np.asarray(oy, dtype=np.float64).ravel()
        if oxs.size != oys.size:
            raise LabelError("obstacles 的 x / y 长度不一致")
        if not (np.isfinite(oxs).all() and np.isfinite(oys).all()):
            raise LabelError("obstacles 的坐标必须是有限数")
        obstacle_cx, obstacle_cy = _to_pt(oxs, oys, geometry)
        obstacle_half = _positive(float(radius) + padding, "obstacles 半径 + padding")

    def penalty(
        cx: float, cy: float, index: int, placed: list[tuple[float, float, float, float]]
    ) -> float:
        total = 0.0
        for other in placed:
            total += _overlap((cx, cy, inflate_w[index], inflate_h[index]), other)
        if obstacle_cx.size:
            for ox in obstacle_cx:
                for oy in obstacle_cy:
                    total += _overlap(
                        (cx, cy, inflate_w[index], inflate_h[index]),
                        (float(ox), float(oy), obstacle_half, obstacle_half),
                    )
        return total

    def clamp(cx: float, cy: float, index: int) -> tuple[float, float]:
        """把框整体留在面板内（框比面板还宽时居中）。"""
        if inflate_w[index] * 2.0 >= width_pt:
            cx = width_pt / 2.0
        else:
            cx = min(max(cx, inflate_w[index]), width_pt - inflate_w[index])
        if inflate_h[index] * 2.0 >= height_pt:
            cy = height_pt / 2.0
        else:
            cy = min(max(cy, inflate_h[index]), height_pt - inflate_h[index])
        return cx, cy

    # --- 1) 贪心初排：按输入顺序，每条约 8 × max_rings 个候选 -----------------
    placed: list[tuple[float, float, float, float]] = []
    centre_x = np.empty(count, dtype=np.float64)
    centre_y = np.empty(count, dtype=np.float64)
    for index in range(count):
        best: tuple[float, float] | None = None
        best_penalty = np.inf
        best_distance = np.inf
        for ring in range(rings):
            for direction in _DIRECTIONS:
                distance = (
                    _required_offset(
                        float(half_w[index]),
                        float(half_h[index]),
                        direction,
                        padding,
                    )
                    + ring * step
                )
                if distance > max(width_pt, height_pt) and ring > 0:
                    continue
                cx = float(anchor_px[index] + distance * direction[0])
                cy = float(anchor_py[index] + distance * direction[1])
                cx, cy = clamp(cx, cy, index)
                value = penalty(cx, cy, index, placed)
                if value <= 0.0:
                    best = (cx, cy)
                    best_penalty = 0.0
                    best_distance = distance
                    break
                if value < best_penalty - 1e-12 or (
                    abs(value - best_penalty) <= 1e-12 and distance < best_distance
                ):
                    best = (cx, cy)
                    best_penalty = value
                    best_distance = distance
            if best_penalty <= 0.0:
                break
        assert best is not None  # 候选集非空（rings ≥ 1 且方向表非空）
        centre_x[index], centre_y[index] = clamp(best[0], best[1], index)
        placed.append((centre_x[index], centre_y[index], inflate_w[index], inflate_h[index]))

    # --- 2) 成对排斥松弛：Jacobi 更新（顺序无关），最多 `max_iterations` 轮 ----
    def pair_overlap(apply: bool) -> float:
        """量一遍两两重叠；``apply=True`` 时顺带把一半侵入量互相推开。

        返回**当前布局**的最大重叠深度（0 表示已满足余量）。Jacobi 口径：位移
        先累积到 ``delta`` 再统一落位，结果与遍历顺序无关（只和初始顺序有关）。
        """
        delta_x = np.zeros(count, dtype=np.float64)
        delta_y = np.zeros(count, dtype=np.float64)
        deepest = 0.0
        for left in range(count):
            for right in range(left + 1, count):
                dx = float(centre_x[right] - centre_x[left])
                dy = float(centre_y[right] - centre_y[left])
                overlap_x = float(inflate_w[left] + inflate_w[right] - abs(dx))
                overlap_y = float(inflate_h[left] + inflate_h[right] - abs(dy))
                if overlap_x <= 0.0 or overlap_y <= 0.0:
                    continue
                deepest = max(deepest, min(overlap_x, overlap_y))
                if not apply:
                    continue
                if overlap_x < overlap_y:
                    push = overlap_x if dx >= 0.0 else -overlap_x
                    delta_x[left] -= push / 2.0
                    delta_x[right] += push / 2.0
                else:
                    push = overlap_y if dy >= 0.0 else -overlap_y
                    delta_y[left] -= push / 2.0
                    delta_y[right] += push / 2.0
        if apply and deepest > 0.0:
            for index in range(count):
                cx = float(centre_x[index] + delta_x[index])
                cy = float(centre_y[index] + delta_y[index])
                centre_x[index], centre_y[index] = clamp(cx, cy, index)
        return deepest

    max_overlap = pair_overlap(apply=False)
    used_iterations = 0
    while max_overlap > 0.0 and used_iterations < iterations_cap:
        pair_overlap(apply=True)
        used_iterations += 1
        max_overlap = pair_overlap(apply=False)
    converged = max_overlap <= 0.0

    final_x, final_y = _to_data(centre_x, centre_y, geometry)
    shift = np.hypot(centre_x - anchor_px, centre_y - anchor_py)
    moved = shift > 1e-9
    lead = shift > max(float(leader_min_pt), 0.0)

    # 引线终点：bbox 上离锚点最近的点（锚点已在框外，clamp 即最近点）。
    end_px = np.clip(anchor_px, centre_x - half_w, centre_x + half_w)
    end_py = np.clip(anchor_py, centre_y - half_h, centre_y + half_h)
    end_x, end_y = _to_data(end_px, end_py, geometry)

    table = assemble_table(
        {
            "x": final_x,
            "y": final_y,
            "label": np.asarray([str(label) for label in labels]),
            "angle": angles,
            "shift_pt": shift,
            "moved": moved,
            "anchor_x": xs,
            "anchor_y": ys,
        },
        nrows=count,
    )
    leaders = assemble_table(
        {
            "x": xs[lead],
            "y": ys[lead],
            "xend": end_x[lead],
            "yend": end_y[lead],
            "label": np.asarray([str(label) for label in labels])[lead],
        }
    )
    return LayoutResult(
        table=table,
        bounds=(float(geometry[0]), float(geometry[2]), float(geometry[1]), float(geometry[3])),
        order=tuple(range(count)),
        kind="repel",
        layers={"leaders": leaders},
        meta={
            "iterations": used_iterations,
            "converged": bool(converged),
            "max_overlap_pt": float(max_overlap),
            "max_shift_pt": float(shift.max()) if count else 0.0,
            "n_moved": int(moved.sum()),
            "n_leaders": int(lead.sum()),
            "margin_pt": margin,
            "size_pt": float(size_pt),
            "panel_size_pt": (float(width_pt), float(height_pt)),
        },
    )
