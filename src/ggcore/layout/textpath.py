"""B3-LABEL-AVOID · 沿路径文字布局（纯 numpy；计划 §6.7，SIL-1196 行 1 / 9）。

把一条折线路径按**弧长**采样，再沿路径逐 glyph 落位：每个 glyph 一个锚点
（``x`` / ``y`` / ``angle``），直接喂 ``geom_text()`` 的 ``angle`` 美学即可。
一个 glyph 一个 IR ``text`` 节点，**不改 IR、不改渲染器**——``text`` 节点本来
就有单值 ``rot``（``ggcore.grobs.text_grob(rot=)``，ggskia 与 viewer 都已支持）。

坐标契约（与 ``docs/notes/layout.md`` §10 一致）：

- 路径给**数据坐标**的折线点 ``(m, 2)``；``panel`` / ``panel_size_pt`` 与
  :func:`ggcore.layout.label.repel_labels` 同一口径（含 expand 的
  ``panel_params.x_range`` / ``y_range`` + 面板物理 pt 尺寸）。
- 弧长、advance、偏移全部在 **pt** 里算；角度换算回数据坐标再转成 IR 的
  逆时针角度（页面 y 向下，所以视觉角度 = ``atan2(-dy_pt, dx_pt)``）。
- glyph advance 复用仓库既有度量口径（``ggcore.metrics.fallback`` 的兜底表，
  ``strwidth()`` 返回英寸），**不新建字体表**。逐 glyph 求 advance 意味着不做
  字距调整（kerning）——整段 advance 与逐字相加的差记在
  ``meta["kerning_delta_pt"]``，口径见 ``docs/notes/metrics-ledger.md``。

``upright=True``（缺省）时，若标签中点的切线朝左（角度的余弦为负），整条标签
旋转 180° 并**倒序**排 glyph，这样文字永远从视觉左到右读；不需要这种处理时传
``upright=False``，此时字形会沿路径「倒着走」。

已知边界：标签比路径长时抛 :class:`TextPathError`（不静默截断、不缩字号）。
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import numpy as np

from ggcore.layout import LayoutResult, assemble_table
from ggcore.layout.label import DEFAULT_SIZE_PT, LabelError, label_sizes

__all__ = ["TextPathError", "textpath_layout"]

#: 1 in = 72 pt（与 ``ggcore.metrics`` 同口径）。
_PT_PER_INCH = 72.0


class TextPathError(LabelError):
    """沿路径文字布局的入参错误。"""


def _panel(
    panel: Sequence[float], panel_size_pt: Sequence[float]
) -> tuple[float, float, float, float, float, float]:
    try:
        xmin, xmax, ymin, ymax = (float(value) for value in panel)
    except (TypeError, ValueError):
        raise TextPathError("panel 必须是 (xmin, xmax, ymin, ymax) 四个数") from None
    if not np.isfinite([xmin, xmax, ymin, ymax]).all():
        raise TextPathError(f"panel 必须是有限数，收到 {panel!r}")
    if xmax <= xmin or ymax <= ymin:
        raise TextPathError(f"panel 必须递增，收到 {panel!r}")
    try:
        width, height = (float(value) for value in panel_size_pt)
    except (TypeError, ValueError):
        raise TextPathError("panel_size_pt 必须是 (宽, 高) 两个数") from None
    if width <= 0.0 or height <= 0.0:
        raise TextPathError(f"panel_size_pt 必须为正，收到 ({width}, {height})")
    return xmin, xmax, ymin, ymax, width, height


def _to_pt(
    points: np.ndarray[Any, Any], panel: tuple[float, float, float, float, float, float]
) -> np.ndarray[Any, Any]:
    xmin, xmax, ymin, ymax, width, height = panel
    px = (points[:, 0] - xmin) / (xmax - xmin) * width
    py = (ymax - points[:, 1]) / (ymax - ymin) * height
    return np.column_stack([px, py])


def _to_data(
    px: np.ndarray[Any, Any],
    py: np.ndarray[Any, Any],
    panel: tuple[float, float, float, float, float, float],
) -> tuple[np.ndarray[Any, Any], np.ndarray[Any, Any]]:
    xmin, xmax, ymin, ymax, width, height = panel
    x = xmin + px / width * (xmax - xmin)
    y = ymax - py / height * (ymax - ymin)
    return x, y


def _dense_polyline(points: np.ndarray[Any, Any], max_step_pt: float) -> np.ndarray[Any, Any]:
    """把折线按 ``max_step_pt`` 加密（线性插值；段内不改变几何形状）。

    弧长与切线都按加密后的折线算：步长越小，「弧长 → 点」的反演误差越小。
    采样数是确定的（向上取整），所以结果跨进程一致。
    """
    if points.shape[0] < 2:
        raise TextPathError("path 至少要有 2 个点")
    chunks: list[np.ndarray[Any, Any]] = []
    for index in range(points.shape[0] - 1):
        start = points[index]
        end = points[index + 1]
        length = float(np.hypot(*(end - start)))
        pieces = max(1, math.ceil(length / max_step_pt))
        t = np.linspace(0.0, 1.0, pieces + 1)[:, None]
        chunk = start + (end - start) * t
        chunks.append(chunk if index == 0 else chunk[1:])
    return np.vstack(chunks)


def _cumulative(points: np.ndarray[Any, Any]) -> np.ndarray[Any, Any]:
    steps = np.hypot(*np.diff(points, axis=0).T)
    return np.concatenate([[0.0], np.cumsum(steps)])


def _point_at(points: np.ndarray[Any, Any], arc: float) -> np.ndarray[Any, Any]:
    """弧长 ``arc`` 处的点（分段线性插值）。"""
    cumulative = _cumulative(points)
    total = float(cumulative[-1])
    value = min(max(arc, 0.0), total)
    index = int(np.searchsorted(cumulative, value, side="right") - 1)
    index = min(max(index, 0), points.shape[0] - 2)
    span = float(cumulative[index + 1] - cumulative[index])
    ratio = 0.0 if span <= 0.0 else (value - float(cumulative[index])) / span
    return points[index] + (points[index + 1] - points[index]) * ratio


def _tangent_at(
    points: np.ndarray[Any, Any], arc: float, half_window: float = 0.5
) -> tuple[float, float]:
    """``arc`` 处的切线（pt 空间单位向量，y 向下）；端点按单侧差分。"""
    cumulative = _cumulative(points)
    total = float(cumulative[-1])
    low = _point_at(points, max(arc - half_window, 0.0))
    high = _point_at(points, min(arc + half_window, total))
    delta = high - low
    norm = float(np.hypot(*delta))
    if norm <= 0.0:  # pragma: no cover - 零长度路径在 _dense_polyline 前就报错
        return (1.0, 0.0)
    return (float(delta[0] / norm), float(delta[1] / norm))


def _project_arc(points: np.ndarray[Any, Any], target: np.ndarray[Any, Any]) -> float:
    """点在折线上的最近投影对应的弧长。"""
    cumulative = _cumulative(points)
    starts = points[:-1]
    vectors = points[1:] - starts
    lengths = float(cumulative[-1])
    best_distance = np.inf
    best_arc = 0.0
    for index in range(points.shape[0] - 1):
        vector = vectors[index]
        length_squared = float(vector @ vector)
        if length_squared <= 0.0:
            continue
        ratio = float((target - starts[index]) @ vector) / length_squared
        ratio = min(max(ratio, 0.0), 1.0)
        foot = starts[index] + vector * ratio
        distance = float(np.hypot(*(target - foot)))
        arc = float(cumulative[index]) + ratio * math.sqrt(length_squared)
        if distance < best_distance - 1e-12:
            best_distance = distance
            best_arc = arc
    return min(best_arc, lengths)


def textpath_layout(
    path: Any,
    labels: str | Sequence[str],
    *,
    panel: Sequence[float],
    panel_size_pt: Sequence[float],
    size_pt: float = DEFAULT_SIZE_PT,
    family: str = "sans",
    offset_pt: float = 0.0,
    just: str = "centre",
    upright: bool = True,
    gap_pt: float = 0.0,
    max_step_pt: float = 0.25,
    metrics: Any = None,
) -> LayoutResult:
    """沿路径逐 glyph 排字；返回 :class:`~ggcore.layout.LayoutResult`。

    Parameters
    ----------
    path:
        ``(m, 2)`` 折线（数据坐标）；m ≥ 2。
    labels:
        一条标签（``str``）或多条（按给定顺序首尾相接排在路径上）。
    panel / panel_size_pt:
        与 :func:`ggcore.layout.label.repel_labels` 同一口径。
    offset_pt:
        垂直于路径的偏移（pt，正 = 屏幕上偏上）；``0`` 时字形锚点落在路径上。
        路径从左往右走时「上」就是行进方向的左侧；反向路径会被 ``upright``
        翻过来，偏移仍然朝屏幕上方，所以标签不会一会儿在线上、一会儿在线下。
    just:
        ``"left"`` / ``"centre"`` / ``"right"``：整块文字在路径上的起点。
    upright:
        切线朝左时旋转 180° 并倒序排字（见模块说明）。
    gap_pt:
        多条标签之间的间隔（pt）。
    max_step_pt:
        折线加密步长（pt）；越小弧长反演越准，代价只是多几千个插值点。
    metrics:
        度量实现（默认 ``default_metrics()``）。

    Returns
    -------
    LayoutResult
        ``table``：``x`` / ``y``（glyph 锚点，数据坐标）/ ``label``（单个 glyph）/
        ``angle``（IR 逆时针角度，度）/ ``label_id`` / ``glyph_index`` / ``arc_pt``。
        ``meta``：``n_glyphs`` / ``max_anchor_error_pt``（弧长反演误差，验收门槛
        0.5 pt）/ ``max_offset_error_pt`` / ``kerning_delta_pt`` / ``advance_pt``。
    """
    points = np.asarray(path, dtype=np.float64)
    if points.ndim != 2 or points.shape[1] != 2:
        raise TextPathError(f"path 必须是 (m, 2) 的折线，收到形状 {points.shape}")
    if points.shape[0] < 2:
        raise TextPathError("path 至少要有 2 个点")
    if not np.isfinite(points).all():
        raise TextPathError("path 的坐标必须是有限数")

    geometry = _panel(panel, panel_size_pt)
    texts = [labels] if isinstance(labels, str) else [str(label) for label in labels]
    if not texts:
        raise TextPathError("至少要有 1 条标签")
    if not any(texts):
        raise TextPathError("标签不能全是空串（没有 glyph 可排）")
    gap = float(gap_pt)
    if gap < 0.0:
        raise TextPathError(f"gap_pt 不能为负，收到 {gap_pt!r}")
    offset = float(offset_pt)
    if not np.isfinite(offset):
        raise TextPathError(f"offset_pt 必须是有限数，收到 {offset_pt!r}")
    if str(just) not in ("left", "centre", "center", "right"):
        raise TextPathError(f"just 只能是 left / centre / right，收到 {just!r}")
    alignment = "centre" if str(just) == "center" else str(just)
    if max_step_pt <= 0.0:
        raise TextPathError(f"max_step_pt 必须为正，收到 {max_step_pt!r}")

    dense = _dense_polyline(_to_pt(points, geometry), float(max_step_pt))
    total_length = float(_cumulative(dense)[-1])
    if total_length <= 0.0:
        raise TextPathError("path 的总长度为 0（所有点重合）")

    label_widths, _label_heights = label_sizes(
        texts, size_pt=size_pt, family=family, metrics=metrics
    )
    widths = [float(width) for width in label_widths]

    # 每条标签的 glyph advance（pt）：单独量每个 glyph，再求整段量做对照。
    if metrics is not None:
        provider = metrics
    else:  # 与 label.py 同一份兜底表；延迟 import，避免布局包顶层解码度量表
        from ggcore.metrics.fallback import default_metrics

        provider = default_metrics()
    advances: list[np.ndarray[Any, Any]] = []
    for text in texts:
        glyph_advances = np.array(
            [
                float(provider.strwidth(glyph, fontsize=float(size_pt), cex=1.0, font=family))
                * _PT_PER_INCH
                for glyph in text
            ],
            dtype=np.float64,
        )
        advances.append(glyph_advances)

    label_span = [float(np.sum(advance)) for advance in advances]
    used = sum(label_span) + gap * (len(texts) - 1)
    if used > total_length + 1e-9:
        raise TextPathError(
            f"标签总长 {used:.2f} pt 超过路径长度 {total_length:.2f} pt"
            "（不截断、不缩字号；请加长路径或减小字号）"
        )
    if alignment == "left":
        cursor = 0.0
    elif alignment == "right":
        cursor = total_length - used
    else:
        cursor = (total_length - used) / 2.0

    columns: dict[str, list[Any]] = {
        "x": [],
        "y": [],
        "label": [],
        "angle": [],
        "label_id": [],
        "glyph_index": [],
        "arc_pt": [],
    }
    max_anchor_error = 0.0
    max_offset_error = 0.0
    kerning_delta: list[float] = []
    for label_index, text in enumerate(texts):
        glyph_advances = advances[label_index]
        span = label_span[label_index]
        cumulative = np.concatenate([[0.0], np.cumsum(glyph_advances)])
        # 未倒序时，glyph i 的锚点弧长 = cursor + 前 i 个 advance + 自身一半。
        mid = cursor + span / 2.0
        tangent = _tangent_at(dense, mid)
        flipped = bool(upright) and tangent[0] < 0.0
        for glyph_index, glyph in enumerate(text):
            if flipped:
                arc = cursor + span - (cumulative[glyph_index] + glyph_advances[glyph_index] / 2.0)
            else:
                arc = cursor + cumulative[glyph_index] + glyph_advances[glyph_index] / 2.0
            arc = min(max(arc, 0.0), total_length)
            point = _point_at(dense, arc)
            tangent = _tangent_at(dense, arc)
            # 正偏移 = 屏幕上偏上：pt 空间 y 向下，上法线 = (ty, -tx)。
            normal = (tangent[1], -tangent[0])
            anchor = point + np.array(normal, dtype=np.float64) * offset
            angle = math.degrees(math.atan2(-tangent[1], tangent[0]))
            if flipped:
                angle += 180.0
            angle = ((angle + 180.0) % 360.0) - 180.0
            # 弧长反演误差：把锚点投影回路径，比较弧长（offset 不改变沿路径位置）。
            recovered = _project_arc(dense, point)
            max_anchor_error = max(max_anchor_error, abs(recovered - arc))
            max_offset_error = max(
                max_offset_error,
                abs(float(np.hypot(*(anchor - point))) - abs(offset)),
            )
            x, y = _to_data(
                np.array([float(anchor[0])]),
                np.array([float(anchor[1])]),
                geometry,
            )
            columns["x"].append(float(x[0]))
            columns["y"].append(float(y[0]))
            columns["label"].append(glyph)
            columns["angle"].append(angle)
            columns["label_id"].append(label_index)
            columns["glyph_index"].append(glyph_index)
            columns["arc_pt"].append(arc)
        whole = (
            float(provider.strwidth(text, fontsize=float(size_pt), cex=1.0, font=family))
            * _PT_PER_INCH
        )
        kerning_delta.append(span - whole)
        cursor += span + gap

    count = len(columns["x"])
    table = assemble_table(
        {
            "x": np.asarray(columns["x"], dtype=np.float64),
            "y": np.asarray(columns["y"], dtype=np.float64),
            "label": np.asarray(columns["label"]),
            "angle": np.asarray(columns["angle"], dtype=np.float64),
            "label_id": np.asarray(columns["label_id"], dtype=np.float64),
            "glyph_index": np.asarray(columns["glyph_index"], dtype=np.float64),
            "arc_pt": np.asarray(columns["arc_pt"], dtype=np.float64),
        },
        nrows=count,
    )
    return LayoutResult(
        table=table,
        bounds=(float(geometry[0]), float(geometry[2]), float(geometry[1]), float(geometry[3])),
        order=tuple(range(count)),
        kind="textpath",
        meta={
            "n_glyphs": count,
            "n_labels": len(texts),
            "path_length_pt": total_length,
            "advance_pt": tuple(label_span),
            "label_width_pt": tuple(widths),
            "kerning_delta_pt": tuple(kerning_delta),
            "max_anchor_error_pt": float(max_anchor_error),
            "max_offset_error_pt": float(max_offset_error),
            "offset_pt": offset,
            "just": alignment,
            "upright": bool(upright),
            "size_pt": float(size_pt),
            # 面板几何一并带出：验收要独立复算「锚点 ↔ 折线」的距离。
            "panel_size_pt": (float(geometry[4]), float(geometry[5])),
        },
    )
