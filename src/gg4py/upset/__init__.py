"""`gg4py.upset` — UpSet 图的高层 helper（惰性子命名空间）。

与 ``gg4py.heatmap`` 同族：不进入 ``gg4py.__all__``，首次访问时才导入；入口
:func:`ggupset` 返回**标准 ``ggplot``**，由已有的 ``geom_rect`` / ``geom_segment``
/ ``geom_point`` / ``geom_text`` 组成，不新增 layer 类型，也不改 IR / 渲染器 /
注册表语义。

布局计算仍由 ``ggcore.layout.venn.upset_layout()`` 负责（纯 numpy，返回
:class:`ggcore.layout.LayoutResult`）；本模块只把布局表翻译成图层，并补上
集合大小条（set-size bars）与交集计数的默认排版。口径、边界与已知限制见
``docs/notes/upset.md``。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

import numpy as np

from ggcore.layout import column_table
from ggcore.layout.venn import VennError
from ggcore.layout.venn import upset_layout as _upset_layout
from ggcore.plot import (
    aes,
    geom_point,
    geom_rect,
    geom_segment,
    geom_text,
    ggplot,
    labs,
    scale_x_continuous,
    scale_y_continuous,
    theme_void,
)
from ggcore.theme import element_text, theme

__all__ = ["UpSetError", "ggupset"]

#: 默认交集柱颜色（与既有示例 / docs/notes/layout.md 的 UpSet 口径一致）。
_BAR_FILL = "#4C78A8"
_BAR_COLOUR = "#2F4B66"
_DOT_FILLED = "#111111"
_DOT_EMPTY = "#C9C9C9"
_CONNECTOR = "#555555"
_SET_BAR_FILL = "#9E9E9E"
_INK = "#2B2B2B"


class UpSetError(ValueError):
    """`ggupset()` 的入参 / 排版错误。"""


def _estimate_label_slot(labels: Sequence[str], font_size: float) -> float:
    """按最长集合名估算左侧标签槽宽度（布局 x 单位）。

    只用于把集合名放进画布；不追求与字形度量逐位一致（那属于 ``ggshape`` 的
    文本度量，不在本 helper 的契约里）。宽度估算偏保守，宁可多留白。
    """
    longest = max((len(str(label)) for label in labels), default=0)
    # 2.4 pt 字号下每字符约 0.075 个柱间距；字号变化按比例缩放。
    per_char = 0.075 * max(float(font_size), 0.1) / 2.4
    return float(min(max(0.55 + longest * per_char, 0.9), 3.6))


def ggupset(
    sets: Mapping[str, Iterable[Any]] | Sequence[Iterable[Any]],
    *,
    top: int | None = None,
    bar_fill: str = _BAR_FILL,
    bar_colour: str = _BAR_COLOUR,
    bar_linewidth: float = 0.3,
    dot_filled_colour: str = _DOT_FILLED,
    dot_empty_colour: str = _DOT_EMPTY,
    dot_size: float = 2.6,
    connector_colour: str = _CONNECTOR,
    connector_linewidth: float = 0.8,
    show_counts: bool = True,
    count_size: float = 2.4,
    count_colour: str = _INK,
    set_label_size: float = 2.7,
    set_label_colour: str = _INK,
    show_set_sizes: bool = True,
    set_bar_fill: str = _SET_BAR_FILL,
    set_count_size: float = 2.4,
    set_count_colour: str = "#666666",
    title: str | None = None,
    title_size: float = 9.2,
) -> ggplot:
    """``ggupset()``：UpSet 图（交集柱 + 点阵 + 连接线 + 集合大小条）。

    参数
    ----
    sets:
        命名集合（``{名字: 元素}``）或元素序列的序列，与
        :func:`ggcore.layout.venn.upset_layout` 的输入完全一致；集合元素只要
        可哈希。
    top:
        只显示频次最高的前 ``top`` 个非空交集（正整数）；``None`` 显示全部。
        交集排序按「频次降序、掩码升序」，与布局 helper 一致。
    bar_fill, bar_colour, bar_linewidth:
        交集柱（主表）的填色 / 描边 / 线宽。
    dot_filled_colour, dot_empty_colour, dot_size:
        点阵中「属于该交集」的实心点与其余空点的颜色、点大小。
    connector_colour, connector_linewidth:
        同一交集列中连接多个实心点的竖线颜色 / 线宽。
    show_counts:
        是否在每根交集柱顶端标出频次（默认开）。
    count_size, count_colour:
        交集频次文字的字号 / 颜色。
    set_label_size, set_label_colour:
        左侧集合名的字号 / 颜色。
    show_set_sizes:
        是否在点阵左侧画集合大小条（默认开）。条长与集合大小（``len(set)``）
        成比例，并同时标注数字。
    set_bar_fill, set_count_size, set_count_colour:
        集合大小条与数字的样式。
    title, title_size:
        可选标题与字号。
    **注意**：点阵 / 柱高 / 集合大小均严格来自
        ``ggcore.layout.venn.upset_layout()`` 的布局表；本 helper 只负责摆位与
        样式，不重新统计计数。

    返回
    ----
    标准 ``ggplot`` 对象，可继续 ``+ theme()`` / ``+ geom_*()`` 或参与
    Patchwork 拼接。

    异常
    ----
    :class:`UpSetError`：非法集合输入（空、少于两个集合、不可哈希元素等，
    原 ``VennError`` 会被转换）或 ``top`` / 样式参数非法。
    """
    if not isinstance(bar_fill, str) or not bar_fill:
        raise UpSetError(f"bar_fill 必须是非空颜色字符串，收到 {bar_fill!r}")
    try:
        result = _upset_layout(sets, top=top)
    except VennError as error:
        raise UpSetError(str(error)) from error

    bars = result.table
    matrix = result.layer("matrix")
    segments = result.layer("segments")
    set_sizes = result.layer("set_sizes")

    counts = np.asarray(bars.column("count").values, dtype=np.float64)
    if counts.size == 0:
        raise UpSetError("没有可绘制的交集")
    count_max = float(counts.max())
    n_sets = int(result.meta["sets"])
    n_columns = int(result.meta["columns"])

    # 点阵放在交集柱下方：行间距是柱高的 42% / (sets-1)，让点阵与柱高同尺度。
    row_gap = count_max * 0.42 / max(n_sets - 1, 1)
    matrix_offset = -count_max * 0.52
    set_y = np.asarray(set_sizes.column("y").values, dtype=np.float64)
    matrix_y = np.asarray(matrix.column("y").values, dtype=np.float64)
    dot_y = matrix_y * row_gap + matrix_offset

    # 实心点与空点分开画：空点是浅灰小点，实心点是深色大点。
    filled = np.asarray(matrix.column("filled").values, dtype=bool)
    matrix_columns = list(matrix.names)
    dot_frames: list[Any] = []
    for mask, colour, size in (
        (~filled, dot_empty_colour, dot_size * 0.72),
        (filled, dot_filled_colour, dot_size),
    ):
        if not bool(mask.any()):
            continue
        table = matrix
        columns = {name: np.asarray(table.column(name).values)[mask] for name in matrix_columns}
        columns["y"] = dot_y[mask]
        dot_frames.append((column_table(columns), colour, size))

    connector = column_table(
        {
            "x": np.asarray(segments.column("x").values, dtype=np.float64),
            "y": np.asarray(segments.column("y").values, dtype=np.float64) * row_gap
            + matrix_offset,
            "xend": np.asarray(segments.column("xend").values, dtype=np.float64),
            "yend": np.asarray(segments.column("yend").values, dtype=np.float64) * row_gap
            + matrix_offset,
        }
    )

    labels = list(result.layer("set_sizes").column("label").values)
    set_counts = np.asarray(set_sizes.column("count").values, dtype=np.float64)
    max_set_count = float(set_counts.max()) if set_counts.size else 0.0

    if show_set_sizes:
        bar_right = -0.86
        bar_width = 0.78
        bar_left = bar_right - bar_width
        label_x = bar_left - 0.12
        label_slot = _estimate_label_slot(labels, set_label_size)
        x_min = label_x - label_slot
        half_gap = 0.32 * row_gap
        ratio = set_counts / max_set_count if max_set_count > 0 else np.zeros_like(set_counts)
        size_bars = column_table(
            {
                "xmin": bar_right - bar_width * ratio,
                "xmax": np.full(set_counts.size, bar_right, dtype=np.float64),
                "ymin": set_y * row_gap + matrix_offset - half_gap,
                "ymax": set_y * row_gap + matrix_offset + half_gap,
            }
        )
        set_labels = column_table(
            {
                "x": np.full(set_counts.size, label_x, dtype=np.float64),
                "y": set_y * row_gap + matrix_offset,
                "label": labels,
            }
        )
        set_count_text = column_table(
            {
                "x": np.full(set_counts.size, bar_right + 0.07, dtype=np.float64),
                "y": set_y * row_gap + matrix_offset,
                "label": [str(int(value)) for value in set_counts],
            }
        )
    else:
        label_x = -0.72
        label_slot = _estimate_label_slot(labels, set_label_size)
        x_min = label_x - label_slot
        size_bars = None
        set_labels = column_table(
            {
                "x": np.full(set_counts.size, label_x, dtype=np.float64),
                "y": set_y * row_gap + matrix_offset,
                "label": labels,
            }
        )
        set_count_text = None

    plot = ggplot() + geom_rect(
        data=bars,
        mapping=aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax"),
        fill=bar_fill,
        colour=bar_colour,
        linewidth=bar_linewidth,
        inherit_aes=False,
    )
    if connector.nrows > 0:
        plot = plot + geom_segment(
            data=connector,
            mapping=aes(x="x", y="y", xend="xend", yend="yend"),
            colour=connector_colour,
            linewidth=connector_linewidth,
            inherit_aes=False,
        )
    for frame, colour, size in dot_frames:
        plot = plot + geom_point(
            data=frame,
            mapping=aes(x="x", y="y"),
            size=size,
            colour=colour,
            inherit_aes=False,
        )
    if show_counts:
        plot = plot + geom_text(
            data=result.layer("labels"),
            mapping=aes(x="x", y="y", label="label"),
            size=count_size,
            colour=count_colour,
            vjust=-0.4,
            inherit_aes=False,
        )
    plot = plot + geom_text(
        data=set_labels,
        mapping=aes(x="x", y="y", label="label"),
        size=set_label_size,
        colour=set_label_colour,
        hjust=1.0,
        inherit_aes=False,
    )
    if size_bars is not None:
        plot = plot + geom_rect(
            data=size_bars,
            mapping=aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax"),
            fill=set_bar_fill,
            colour=set_bar_fill,
            linewidth=0.0,
            inherit_aes=False,
        )
        if set_count_text is not None:
            plot = plot + geom_text(
                data=set_count_text,
                mapping=aes(x="x", y="y", label="label"),
                size=set_count_size,
                colour=set_count_colour,
                hjust=0.0,
                inherit_aes=False,
            )
    plot = (
        plot
        + scale_x_continuous(limits=(x_min, n_columns - 0.2))
        + scale_y_continuous(limits=(matrix_offset - row_gap * 0.9, count_max * 1.12))
        + theme_void()
        + theme(
            **{
                "legend.position": "none",
                "plot.title": element_text(size=title_size, face="bold", hjust=0.0),
            }
        )
    )
    if title is not None:
        plot = plot + labs(title=title)
    return plot
