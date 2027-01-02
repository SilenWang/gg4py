"""`gg4py.sankey` — 桑基 / 冲积图的高层 helper（惰性子命名空间）。

与 ``gg4py.heatmap`` / ``gg4py.upset`` 同族：不进入 ``gg4py.__all__``，首次访问时
才导入；入口 :func:`ggsankey` 与 :func:`ggalluvial` 返回**标准 ``ggplot``**，
由已有的 ``geom_polygon``（流量带）+ ``geom_rect``（节点）+ ``geom_text``（标签）
组成，不新增 layer 类型，也不改 IR / 渲染器 / 注册表语义。

布局计算仍由 ``ggcore.layout.sankey.sankey_layout()`` /
``alluvial_layout()`` 负责（纯 numpy，返回
:class:`ggcore.layout.LayoutResult`）；本模块只负责把布局表翻译成图层、配色、
标签摆位与画布留白。口径、边界与已知限制见 ``docs/notes/sankey.md``。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from ggcore.layout import column_table
from ggcore.layout.sankey import SankeyError
from ggcore.layout.sankey import alluvial_layout as _alluvial_layout
from ggcore.layout.sankey import sankey_layout as _sankey_layout
from ggcore.plot import (
    aes,
    geom_polygon,
    geom_rect,
    geom_text,
    ggplot,
    labs,
    scale_fill_manual,
    scale_x_continuous,
    scale_y_continuous,
    theme_void,
)
from ggcore.theme import element_text, theme

__all__ = ["SankeyError", "ggalluvial", "ggsankey"]

#: 默认节点 / 流量配色（10 色循环；节点与从它出发的流量同色）。
_PALETTE: tuple[str, ...] = (
    "#4C78A8",
    "#F58518",
    "#54A24B",
    "#E45756",
    "#72B7B2",
    "#B279A2",
    "#FF9DA6",
    "#9D755D",
    "#8C6D31",
    "#8C8C8C",
)
_PAPER = "#FFFFFF"
_INK = "#2B2B2B"


def _resolve_palette(names: Sequence[str], palette: Any) -> dict[str, str]:
    """节点名 → 颜色；支持 ``None`` / 颜色序列 / ``{节点: 颜色}`` 映射。"""
    names = [str(name) for name in names]
    if palette is None:
        return {name: _PALETTE[index % len(_PALETTE)] for index, name in enumerate(names)}
    if isinstance(palette, Mapping):
        unknown = sorted(set(palette) - set(names))
        if unknown:
            raise SankeyError(f"palette 里有未知节点：{', '.join(str(name) for name in unknown)}")
        fills: dict[str, str] = {}
        for index, name in enumerate(names):
            value = palette.get(name)
            fills[name] = str(value) if value is not None else _PALETTE[index % len(_PALETTE)]
        return fills
    if isinstance(palette, (str, bytes)):
        raise SankeyError(
            "palette 只接受颜色序列或 {节点名: 颜色} 映射；单个颜色请包成 ['#RRGGBB']"
        )
    try:
        colors = [str(color) for color in palette]
    except TypeError:
        raise SankeyError(
            f"palette 只接受颜色序列或 {{节点名: 颜色}} 映射，收到 {type(palette).__name__}"
        ) from None
    if not colors:
        raise SankeyError("palette 不能是空序列")
    return {name: colors[index % len(colors)] for index, name in enumerate(names)}


def _frame(values: Mapping[str, Any]) -> Any:
    """``{列名: 一维数组}`` → ``ColumnTable``。"""
    return column_table(values)


def _label_frames(
    result: Any,
    *,
    label_side: str,
    label_pad: float,
    label_size: float,
    label_colour: str,
    inside_label_colour: str,
) -> tuple[list[Any], bool, bool]:
    """生成节点标签图层，返回 ``([(table, mapping, colour, hjust), ...], 左留白, 右留白)``。"""
    table = result.table
    n_layers = int(result.meta["n_layers"])
    layer_values = np.asarray(table.column("layer").values, dtype=np.int64)
    x = np.asarray(table.column("x").values, dtype=np.float64)
    y = np.asarray(table.column("y").values, dtype=np.float64)
    xmin = np.asarray(table.column("xmin").values, dtype=np.float64)
    xmax = np.asarray(table.column("xmax").values, dtype=np.float64)
    labels = [str(value) for value in table.column("label").values]
    n_rows = table.nrows
    if label_side == "none":
        return [], False, False
    if label_side == "inside":
        rows = list(range(n_rows))
        frame = column_table(
            {
                "x": x[rows],
                "y": y[rows],
                "label": [labels[row] for row in rows],
            }
        )
        return [(frame, label_size, inside_label_colour, 0.5)], False, False
    if label_side != "auto":
        raise SankeyError(f"label_side 必须是 'auto' / 'inside' / 'none'，收到 {label_side!r}")

    left_rows: list[int] = []
    right_rows: list[int] = []
    inside_rows: list[int] = []
    for row in range(n_rows):
        layer = int(layer_values[row])
        if n_layers == 1:
            inside_rows.append(row)
        elif layer == 0:
            left_rows.append(row)
        elif layer == n_layers - 1:
            right_rows.append(row)
        else:
            inside_rows.append(row)

    frames: list[Any] = []
    if left_rows:
        frames.append(
            (
                column_table(
                    {
                        "x": xmin[left_rows] - label_pad,
                        "y": y[left_rows],
                        "label": [labels[row] for row in left_rows],
                    }
                ),
                label_size,
                label_colour,
                1.0,
            )
        )
    if right_rows:
        frames.append(
            (
                column_table(
                    {
                        "x": xmax[right_rows] + label_pad,
                        "y": y[right_rows],
                        "label": [labels[row] for row in right_rows],
                    }
                ),
                label_size,
                label_colour,
                0.0,
            )
        )
    if inside_rows:
        frames.append(
            (
                column_table(
                    {
                        "x": x[inside_rows],
                        "y": y[inside_rows],
                        "label": [labels[row] for row in inside_rows],
                    }
                ),
                label_size,
                inside_label_colour,
                0.5,
            )
        )
    return frames, bool(left_rows), bool(right_rows)


def _render_sankey(
    result: Any,
    *,
    palette: Any,
    band_alpha: float,
    node_linewidth: float,
    show_labels: bool,
    label_size: float,
    label_colour: str,
    inside_label_colour: str,
    label_side: str,
    label_pad: float,
    x_pad: float | None,
    title: str | None,
    title_size: float,
    legend: bool | str,
    axis_titles: Sequence[str] | None,
    axis_title_size: float,
) -> ggplot:
    """把 ``LayoutResult`` 渲染成标准 ``ggplot``。"""
    if not 0.0 <= float(band_alpha) <= 1.0:
        raise SankeyError(f"band_alpha 必须在 [0, 1] 内，收到 {band_alpha}")
    if node_linewidth < 0.0:
        raise SankeyError(f"node_linewidth 不能为负，收到 {node_linewidth}")
    if label_pad < 0.0:
        raise SankeyError(f"label_pad 不能为负，收到 {label_pad}")
    if x_pad is not None and x_pad < 0.0:
        raise SankeyError(f"x_pad 不能为负，收到 {x_pad}")
    if not isinstance(legend, (bool, str)):
        raise SankeyError(f"legend 必须是 bool 或方位字符串，收到 {legend!r}")

    nodes = result.table
    bands = result.layer("bands")
    names = [str(value) for value in nodes.column("name").values]
    fills = _resolve_palette(names, palette)
    band_keys = {str(value) for value in bands.column("key").values}
    missing = sorted(band_keys - set(fills))
    if missing:
        raise SankeyError(f"布局里的流量带 key 缺配色：{', '.join(missing)}")

    xmin, xmax = result.meta["xlim"]
    ymin, ymax = result.meta["ylim"]
    x_span = float(xmax) - float(xmin)
    y_span = float(ymax) - float(ymin)

    if show_labels:
        frames, has_left, has_right = _label_frames(
            result,
            label_side=label_side,
            label_pad=label_pad * (x_span if x_span > 0 else 1.0),
            label_size=label_size,
            label_colour=label_colour,
            inside_label_colour=inside_label_colour,
        )
    else:
        frames, has_left, has_right = [], False, False

    pad = (0.20 * x_span if x_span > 0 else 0.2) if x_pad is None else float(x_pad)
    x_limits = (
        float(xmin) - pad if has_left else float(xmin),
        float(xmax) + pad if has_right else float(xmax),
    )

    bottom_extra = 0.0
    if axis_titles:
        # 在布局 ylim 下方留一条标题槽；布局几何本身不动。
        bottom_extra = 0.06 * y_span if y_span > 0 else 0.06
    y_limits = (float(ymin) - bottom_extra, float(ymax))

    plot = (
        ggplot(bands, aes(x="x", y="y", group="group", fill="key"))
        + geom_polygon(colour=_PAPER, linewidth=0.0, alpha=float(band_alpha))
        + geom_rect(
            data=nodes,
            mapping=aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax", fill="name"),
            inherit_aes=False,
            colour=_PAPER,
            linewidth=float(node_linewidth),
        )
        + scale_fill_manual(values=fills)
        + scale_x_continuous(limits=x_limits, expand=(0.0, 0.0))
        + scale_y_continuous(limits=y_limits, expand=(0.0, 0.0))
    )
    for frame, size, colour, hjust in frames:
        plot = plot + geom_text(
            data=frame,
            mapping=aes(x="x", y="y", label="label"),
            size=size,
            colour=colour,
            hjust=hjust,
            inherit_aes=False,
        )
    if axis_titles:
        axis_frame = {"x": [], "y": [], "label": []}
        layer_values = np.asarray(nodes.column("layer").values, dtype=np.int64)
        node_xmin = np.asarray(nodes.column("xmin").values, dtype=np.float64)
        node_xmax = np.asarray(nodes.column("xmax").values, dtype=np.float64)
        for layer, name in enumerate(axis_titles):
            rows = np.flatnonzero(layer_values == layer)
            if rows.size == 0:
                continue
            axis_frame["x"].append(float((node_xmin[rows].min() + node_xmax[rows].max()) / 2.0))
            axis_frame["y"].append(float(ymin) - bottom_extra * 0.55)
            axis_frame["label"].append(str(name))
        if axis_frame["x"]:
            plot = plot + geom_text(
                data=_frame(axis_frame),
                mapping=aes(x="x", y="y", label="label"),
                size=axis_title_size,
                colour=_INK,
                fontface="bold",
                vjust=0.5,
                inherit_aes=False,
            )
    if legend is False:
        legend_position = "none"
    elif legend is True:
        legend_position = "right"
    else:
        legend_position = legend
    plot = (
        plot
        + theme_void()
        + theme(
            **{
                "legend.position": legend_position,
                "plot.title": element_text(size=title_size, face="bold", hjust=0.0),
            }
        )
    )
    if title is not None:
        plot = plot + labs(title=title)
    return plot


def ggsankey(
    links: Any,
    *,
    nodes: Sequence[str] | None = None,
    layers: Any = None,
    labels: Mapping[str, str] | None = None,
    order: str = "barycenter",
    xlim: tuple[float, float] = (0.0, 1.0),
    ylim: tuple[float, float] = (0.0, 1.0),
    node_width: float = 0.08,
    node_gap: float = 0.02,
    max_iterations: int = 24,
    max_chord_error: float = 5e-4,
    min_segments: int = 16,
    palette: Any = None,
    band_alpha: float = 0.55,
    node_linewidth: float = 0.35,
    show_labels: bool = True,
    label_size: float = 2.2,
    label_colour: str = _INK,
    inside_label_colour: str = _PAPER,
    label_side: str = "auto",
    label_pad: float = 0.012,
    x_pad: float | None = None,
    title: str | None = None,
    title_size: float = 9.2,
    legend: bool | str = False,
) -> ggplot:
    """桑基图：多阶段节点 + 流量带。

    输入与 :func:`ggcore.layout.sankey.sankey_layout` 完全一致：链路可为
    ``(source, target, value)`` 序列、``{source, target, value}`` 映射或
    ``ColumnTable``；节点按 ``layers`` / 最长路径分层，默认重心排序。

    参数
    ----
    links:
        有向无环流量图（``source`` / ``target`` 为节点名，``value`` 为正有限数）。
    nodes, layers, labels:
        节点顺序、显式分层与节点显示名，语义同布局 helper；``labels`` 是
        ``{节点名: 显示名}``，不是标签样式。
    order:
        ``"barycenter"``（默认，重心排序）或 ``"input"``（保留输入顺序）。
    xlim, ylim:
        布局坐标范围，默认 ``(0, 1)``；节点与流量带都画在这个范围里。
    node_width, node_gap:
        节点宽 / 列内相邻节点的缝（布局坐标单位）。
    palette:
        配色：颜色序列（按节点循环）或 ``{节点名: 颜色}`` 映射；默认使用内置
        10 色循环。节点与其出发的流量带同色。
    band_alpha:
        流量带透明度（0–1），默认 0.55。
    node_linewidth:
        节点矩形描边线宽（白色描边），默认 0.35。
    show_labels:
        是否画节点显示名（默认开）。
    label_size, label_colour, inside_label_colour:
        节点标签字号 / 外侧标签颜色 / 中间列（inside）标签颜色。
    label_side:
        ``"auto"``（默认：首列标签在左外侧、末列在右外侧、中间列在节点内）、
        ``"inside"``（全部内嵌）或 ``"none"``。
    label_pad:
        外侧标签与节点边缘的间距（占布局 x 跨度的比例），默认 0.012。
    x_pad:
        画布左右额外留白（布局坐标单位）；``None`` 时若有外侧标签自动取
        x 跨度的 20%，传 0 关闭。
    title, title_size:
        可选标题与字号。
    legend:
        ``False``（默认隐藏）/ ``True``（右侧）/ 方位字符串
        （``"right"`` / ``"left"`` / ``"top"`` / ``"bottom"`` / ``"none"``）。

    返回
    ----
    标准 ``ggplot`` 对象，可继续 ``+ theme()`` / ``+ geom_*()`` 或参与
    Patchwork 拼接。

    异常
    ----
    :class:`ggcore.layout.sankey.SankeyError`（本命名空间同名导出）：非法链路、
    有环、配色 / 样式参数错误等。
    """
    result = _sankey_layout(
        links,
        nodes=nodes,
        layers=layers,
        labels=labels,
        order=order,
        xlim=xlim,
        ylim=ylim,
        node_width=node_width,
        node_gap=node_gap,
        max_iterations=max_iterations,
        max_chord_error=max_chord_error,
        min_segments=min_segments,
    )
    return _render_sankey(
        result,
        palette=palette,
        band_alpha=band_alpha,
        node_linewidth=node_linewidth,
        show_labels=show_labels,
        label_size=label_size,
        label_colour=label_colour,
        inside_label_colour=inside_label_colour,
        label_side=label_side,
        label_pad=label_pad,
        x_pad=x_pad,
        title=title,
        title_size=title_size,
        legend=legend,
        axis_titles=None,
        axis_title_size=label_size - 0.2,
    )


def ggalluvial(
    data: Any,
    axes: Sequence[str],
    *,
    weight: str | None = None,
    order: str = "input",
    xlim: tuple[float, float] = (0.0, 1.0),
    ylim: tuple[float, float] = (0.0, 1.0),
    node_width: float = 0.08,
    node_gap: float = 0.02,
    max_iterations: int = 24,
    max_chord_error: float = 5e-4,
    min_segments: int = 16,
    palette: Any = None,
    band_alpha: float = 0.55,
    node_linewidth: float = 0.35,
    show_labels: bool = True,
    label_size: float = 2.2,
    label_colour: str = _INK,
    inside_label_colour: str = _PAPER,
    label_side: str = "auto",
    label_pad: float = 0.012,
    x_pad: float | None = None,
    title: str | None = None,
    title_size: float = 9.2,
    legend: bool | str = False,
    axis_titles: bool = True,
    axis_title_size: float | None = None,
) -> ggplot:
    """冲积图：宽表按相邻两列计数成链路，再走同一套桑基引擎。

    ``data`` 是 ``ColumnTable`` 或 ``{列名: 一维数组}``；``axes`` 是参与流向的
    类别列名（至少 2 列）。``weight`` 指定计数列，省略时每行算 1；缺失 /
    非正权重的行整行丢掉。类别顺序默认按首次出现（``order="input"``），与
    布局 helper 一致。

    除 ``axis_titles`` / ``axis_title_size`` 外，其余绘图参数与 :func:`ggsankey`
    同义（节点显示名由布局自动给出，因此没有 ``labels`` / ``nodes`` / ``layers``）。
    ``axis_titles=True``（默认）在画布下方留一条标题槽，标出各列列名。

    返回
    ----
    标准 ``ggplot`` 对象，可继续 ``+ theme()`` / ``+ geom_*()`` 或参与
    Patchwork 拼接。
    """
    result = _alluvial_layout(
        data,
        axes,
        weight=weight,
        order=order,
        xlim=xlim,
        ylim=ylim,
        node_width=node_width,
        node_gap=node_gap,
        max_iterations=max_iterations,
        max_chord_error=max_chord_error,
        min_segments=min_segments,
    )
    return _render_sankey(
        result,
        palette=palette,
        band_alpha=band_alpha,
        node_linewidth=node_linewidth,
        show_labels=show_labels,
        label_size=label_size,
        label_colour=label_colour,
        inside_label_colour=inside_label_colour,
        label_side=label_side,
        label_pad=label_pad,
        x_pad=x_pad,
        title=title,
        title_size=title_size,
        legend=legend,
        axis_titles=tuple(axes) if axis_titles else None,
        axis_title_size=label_size - 0.2 if axis_title_size is None else axis_title_size,
    )
