"""`geom_text` / `geom_label` 的绘制（M2-7 长尾 B）。

照 4.0.3 的 `GeomText$draw_panel()` / `GeomLabel$draw_panel()`：

```r
data <- coord$transform(data, panel_params)
data$vjust <- compute_just(data$vjust, data$y, data$x, data$angle)
data$hjust <- compute_just(data$hjust, data$x, data$y, data$angle)
textGrob(lab, data$x, data$y, default.units = "native",
         hjust = data$hjust, vjust = data$vjust, rot = data$angle,
         gp = gg_par(col = alpha(colour, alpha), fontsize = size * size.unit,
                     fontfamily = family, fontface = fontface,
                     lineheight = lineheight),
         check.overlap = check_overlap)
```

两处与 IR 的差异都按**分组**处理，不改 IR：

- `textGrob` 的 `rot` / `hjust` / `vjust` 在 IR 里是单值，所以逐行不同的
  `(hjust, vjust, angle)` 组合各画一个 `textGrob`（与 `geom_point` 的逐点
  size 同一路数：视觉等价，节点更多）。
- `check_overlap` 在 R 里是**绘制期**按数据行序丢重叠标签；这里用面板尺寸 +
  真实文本度量算 bbox（旋转后取轴对齐外包框），逐行判断后从数据里删行。

**富文本（SIL-1229）**：`geom_text(rich = TRUE)` 走 :func:`rich_text_grobs`——标记由
`ggcore.rich` 解析成 runs，一个 run 落一个 `text` 节点（IR 的 `text` 节点一个节点
一个字号/字面），宽度用 `metrics` 逐 run 量、按累计 advance 排开；整块再按
`hjust` / `vjust` 对齐。默认 `rich = FALSE` 时**不经过任何新代码**，老路径的
行为逐字节不变（`tests/test_rich.py` 有显式断言）。只有单行、无旋转、不带
`check_overlap`、也不带 `parse` 的层才走这条路径，其余情况整层回退老路径，
宁可显示标记源码也不静默改内容。

`geom_label` 的 `labelGrob()` 几何逐项照 4.0.3：

```r
padding[1] <- max(padding[1], descent)
padding[3] <- max(padding[3] - descent, 0)
text  <- titleGrob(label, hjust, vjust, x, y + (1 - vjust) * descent,
                   margin = padding, margin_x = TRUE, margin_y = TRUE, gp)
height <- heightDetails(text)
box   <- roundrectGrob(x, y + (0.5 - vjust) * height,
                       width = widthDetails(text), height = height,
                       just = c(hjust, 0.5), r = r, gp = rect.gp)
```

IR 没有圆角矩形节点：背景用同形矩形表达，`label.r`（默认 0.15 lines ≈ 2pt）的
圆角在 72dpi 下不足 1.5px，记进 `docs/notes/geom.md` 的已知差异。`angle != 0`
时照 R 的「box + text 一起进带 angle 的 viewport」：四角在英寸坐标里绕锚点旋转
后写成一个 4 点 `polygonGrob`，文字用同一刚体变换（锚点跟着转、`rot = angle`），
长标签不会溢出背景框（SIL-765）。文字的宽度 / 高度来自 `build.metrics`（M2-S1 的字体对齐结果），
不在 geom 里另测。
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from ggcore.data import Column, ColumnTable
from ggcore.geom.base import (
    POINT_PER_MM,
    GeomRenderer,
    alpha_colour,
    lty_value,
    npc_values,
    table_numeric,
    table_strings,
)
from ggcore.grobs import g_tree, null_grob, polygon_grob, polyline_grob, rect_grob, text_grob
from ggcore.rich import RichRun
from ggcore.rich import parse as parse_rich
from ggcore.units import unit
from ggcore.viewport import NA, gpar

__all__ = [
    "FONT_FACES",
    "LabelRenderer",
    "TextRenderer",
    "compute_just",
    "rich_text_grobs",
    "rich_text_runs",
    "rich_text_width",
]

#: `fontface` 美学 → gpar 的 `font` 整数（R `validGP()` 的表）。
FONT_FACES: dict[str, int] = {
    "plain": 1,
    "bold": 2,
    "italic": 3,
    "bold.italic": 4,
    "bolditalic": 4,
    "symbol": 5,
}
_FACES = {1: "", 2: "bold", 3: "italic", 4: "bold-italic", 5: "symbol"}

#: `size.unit` → 乘数（`resolve_text_unit()`）。
_TEXT_UNITS = {"mm": POINT_PER_MM, "cm": POINT_PER_MM * 10.0, "in": 72.27, "pc": 12.0, "pt": 1.0}


# ---------------------------------------------------------------------------
# 列读取
# ---------------------------------------------------------------------------


def _strings(data: ColumnTable, name: str) -> list[str]:
    out: list[str] = []
    for value in table_strings(data, name):
        if value is None:
            out.append("")
        elif isinstance(value, str):
            out.append(value)
        elif isinstance(value, (bool, np.bool_)):
            out.append("TRUE" if bool(value) else "FALSE")
        elif isinstance(value, (int, np.integer)):
            out.append(str(int(value)))
        elif isinstance(value, (float, np.floating)):
            number = float(value)
            out.append(str(int(number)) if number.is_integer() else repr(number))
        else:
            out.append(str(value))
    return out


def _values(data: ColumnTable, name: str, default: Any) -> list[Any]:
    if name not in data:
        return [default] * data.nrows
    column = data.column(name)
    values = column.values.tolist()
    mask = np.asarray(column.na_mask, dtype=bool).tolist()
    return [NA if missing else value for value, missing in zip(values, mask, strict=True)]


def _font_faces(data: ColumnTable) -> list[int]:
    out: list[int] = []
    for value in _values(data, "fontface", 1):
        if value is None or value is NA:
            out.append(1)
        elif isinstance(value, str):
            try:
                out.append(FONT_FACES[value])
            except KeyError:
                raise ValueError(
                    f"fontface 不认识 {value!r}（可用：{', '.join(FONT_FACES)}）"
                ) from None
        else:
            out.append(int(value))
    return out


def _families(data: ColumnTable) -> list[str]:
    return ["" if item is None or item is NA else str(item) for item in _values(data, "family", "")]


# ---------------------------------------------------------------------------
# 对齐（`compute_just()`）
# ---------------------------------------------------------------------------


def _just_dir(value: float, tol: float = 0.001) -> int:
    if value < 0.5 - tol:
        return 1
    if value > 0.5 + tol:
        return 3
    return 2


def _compute_just(value: Any, a: float, b: float, angle: float) -> float:
    """`compute_just(just, a, b, angle)` 的标量版（`inward` / `outward` 也在内）。"""
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float, np.integer, np.floating)):
        number = float(value)
        return 0.5 if math.isnan(number) else number
    if value is None or value is NA:
        return 0.5
    text = str(value)
    names = {
        "left": 0.0,
        "center": 0.5,
        "centre": 0.5,
        "right": 1.0,
        "bottom": 0.0,
        "middle": 0.5,
        "top": 1.0,
    }
    if "inward" not in text and "outward" not in text:
        if text not in names:
            raise ValueError(f"hjust / vjust 不认识 {text!r}")
        return names[text]
    normalized = float(angle) % 360.0
    if normalized > 180.0:
        normalized -= 360.0
    rotated_forward = 45.0 < normalized < 135.0
    rotated_backwards = -135.0 < normalized < -45.0
    ab = b if (rotated_forward or rotated_backwards) else a
    swap = rotated_backwards or abs(normalized) > 135.0
    direction = _just_dir(float(ab))
    inward = (text == "inward" and not swap) or (text == "outward" and swap)
    outward = (text == "outward" and not swap) or (text == "inward" and swap)
    if inward:
        return (0.0, 0.5, 1.0)[direction - 1]
    if outward:
        return (1.0, 0.5, 0.0)[direction - 1]
    return 0.5


def compute_just(values: Any, a: Any, b: Any, angle: Any) -> np.ndarray:
    """`compute_just()` 的向量版（逐行；`a` / `b` 是 `coord$transform()` 之后的 npc）。"""
    a_values = np.asarray(a, dtype=np.float64).ravel()
    b_values = np.asarray(b, dtype=np.float64).ravel()
    angles = np.asarray(angle, dtype=np.float64).ravel()
    if isinstance(values, np.ndarray) and values.ndim:
        items = values.tolist()
    elif isinstance(values, (list, tuple)):
        items = list(values)
    else:
        items = [values] * a_values.size
    if len(items) != a_values.size:
        items = (items * (a_values.size // max(len(items), 1) + 1))[: a_values.size]
    out = np.empty(a_values.size, dtype=np.float64)
    for index, value in enumerate(items):
        out[index] = _compute_just(
            value, float(a_values[index]), float(b_values[index]), float(angles[index])
        )
    return out


def _raw_just(data: ColumnTable, name: str) -> list[Any]:
    return [0.5 if value is None or value is NA else value for value in _values(data, name, 0.5)]


# ---------------------------------------------------------------------------
# nudge（`position_nudge` 的 nudge_x / nudge_y）
# ---------------------------------------------------------------------------


def _nudged(build: Any) -> ColumnTable:
    """把 `nudge_x` / `nudge_y` 折进 x / y 数据坐标（R 的 position_nudge 语义）。"""
    data = build.data
    params = dict(build.params or {})
    shifts = {
        "x": _shift_values(data, "nudge_x", params.get("nudge_x")),
        "y": _shift_values(data, "nudge_y", params.get("nudge_y")),
    }
    if shifts["x"] is None and shifts["y"] is None:
        return data
    columns: list[tuple[str, Column]] = []
    for name in data.names:
        column = data.column(name)
        shift = shifts.get(name)
        if shift is not None:
            column = _shifted(column, shift)
        columns.append((name, column))
    return ColumnTable(columns, nrows=data.nrows)


def _shift_values(data: ColumnTable, name: str, default: Any) -> np.ndarray | None:
    if name in data:
        return np.nan_to_num(table_numeric(data, name, default=0.0), nan=0.0)
    if default is None:
        return None
    return np.full(data.nrows, float(default))


def _shifted(column: Column, shift: np.ndarray) -> Column:
    values = np.asarray(column.values, dtype=np.float64) + shift
    mask = None if column.na_mask is None else np.asarray(column.na_mask, dtype=bool).copy()
    if mask is not None:
        values[mask] = np.nan
    return Column("float", values, column.levels, mask)


# ---------------------------------------------------------------------------
# 文本度量
# ---------------------------------------------------------------------------


def _text_pt(size_mm: np.ndarray, params: Any) -> np.ndarray:
    unit_name = str(params.get("size.unit", "mm") or "mm")
    if unit_name not in _TEXT_UNITS:
        raise ValueError(f"size.unit 只能是 {', '.join(_TEXT_UNITS)}，收到 {unit_name!r}")
    return size_mm * _TEXT_UNITS[unit_name]


def _font_key(family: str, face: int) -> str:
    suffix = _FACES.get(int(face), "")
    return f"{family}:{suffix}" if suffix else family


def _measure(
    metrics: Any, label: str, fontsize: float, face: int, family: str
) -> tuple[float, float]:
    """标签的 (宽, 高)（英寸）；度量实现不做字体区分时退回 0.6 em / 0.955 em。"""
    key = _font_key(family, face)
    try:
        width = float(metrics.strwidth(label, fontsize=fontsize, cex=1.0, font=key))
    except TypeError:  # pragma: no cover - 兼容只收位置参数的实现
        width = float(metrics.strwidth(label, fontsize, 1.0, key))
    try:
        height = float(metrics.strheight(label, fontsize=fontsize, cex=1.0, font=key))
    except TypeError:  # pragma: no cover
        height = float(metrics.strheight(label, fontsize, 1.0, key))
    return width, height


def _descent_in(metrics: Any, fontsize: float, face: int, family: str) -> float:
    """字体的 descent（英寸）：优先问度量实现，没有就按 0.22 em 估。"""
    key = _font_key(family, face)
    method = getattr(metrics, "descent", None)
    if callable(method):
        try:
            return float(method(fontsize=fontsize, cex=1.0, font=key))
        except TypeError:  # pragma: no cover
            return float(method(fontsize, 1.0, key))
    return 0.22 * fontsize / 72.0


def _panel_size(panel: Any, axis: str = "y") -> float:
    """面板在某一轴上的尺寸（英寸）；缺省按 1in 处理（只有离屏绘制才发生）。"""
    name = "panel_width_in" if axis == "x" else "panel_height_in"
    value = getattr(panel, name, None)
    return float(value) if value else 1.0


def _inches_to_npc(value: float, panel: Any, axis: str) -> float:
    return float(value) / _panel_size(panel, axis)


# ---------------------------------------------------------------------------
# 富文本（SIL-1229）：一个 run 一个 text 节点
# ---------------------------------------------------------------------------

#: 上/下标把整块标签顶高 / 压低的参考行高（em）：与 `ggcore.plotmath` 同口径。
_RICH_ASCENT_EM = 0.71
_RICH_DESCENT_EM = 0.21


def rich_text_runs(label: str) -> tuple[RichRun, ...]:
    """`ggcore.rich.parse` 的透传入口（让调用方不必 import 两个模块）。"""
    return parse_rich(label)


def _merge_face(base: int, run: int) -> int:
    """把图层的 `fontface` 与 run 自己的强调标记合并成 gpar 的 1..4。"""
    bold = int(base) in (2, 4) or int(run) in (2, 4)
    italic = int(base) in (3, 4) or int(run) in (3, 4)
    if bold and italic:
        return 4
    if bold:
        return 2
    if italic:
        return 3
    return 1


def _rich_widths(
    runs: tuple[RichRun, ...], fontsize: float, face: int, family: str, metrics: Any
) -> list[float]:
    """逐 run 宽度（英寸）；上下标按 `cex` 缩字号后再量。"""
    return [
        _measure(metrics, run.text, fontsize * run.cex, _merge_face(face, run.face), family)[0]
        for run in runs
    ]


def rich_text_width(
    label: str,
    *,
    fontsize: float,
    face: int = 1,
    family: str = "",
    metrics: Any,
) -> float:
    """富文本标签整块宽度（英寸）：run 宽度之和，就是落字时的累计 advance。"""
    runs = rich_text_runs(label)
    return float(sum(_rich_widths(runs, float(fontsize), int(face), str(family), metrics)))


def rich_text_grobs(
    label: str,
    x: float,
    y: float,
    *,
    fontsize: float,
    hjust: float = 0.0,
    vjust: float = 0.0,
    colour: Any = "black",
    alpha: float = math.nan,
    face: int = 1,
    family: str = "",
    lineheight: float = 1.2,
    metrics: Any,
    panel: Any,
    name: str = "geom_text",
) -> Any | None:
    """一个富文本标签 → 多个 `text` 节点（一个 run 一个）。

    横向：`hjust` 作用在**整块**宽度上，run 之间按累计 advance 衔接（与 R 的
    `textGrob` 排 `<tspan>` 一致）。纵向：`vjust` 同样作用在整块高度上，基线
    再按 run 的 `rise_em`（上/下标）偏移；`hjust = 0 / vjust = 0` 的节点等于
    「左边界 + 基线」，所以不同字号的 run 不会互相影响。

    空标签返回 `None`（调用方跳过），不产生空节点。
    """
    runs = rich_text_runs(label)
    if not runs:
        return None
    size = float(fontsize)
    face_value = int(face)
    family_value = str(family)
    panel_w = _panel_size(panel, "x")
    panel_h = _panel_size(panel, "y")
    widths = _rich_widths(runs, size, face_value, family_value, metrics)
    total = float(sum(widths))
    left = float(x) - float(hjust) * total / panel_w
    cap = _measure(metrics, "Mg", size, face_value, family_value)[1]
    descent = _descent_in(metrics, size, face_value, family_value)
    # 上下标顶出来的那截（em）：与 `_math_grobs` 的 extra_ascent 同一算法。
    extra = 0.0
    for run in runs:
        extra = max(extra, run.rise_em + run.cex * _RICH_ASCENT_EM - _RICH_ASCENT_EM)
        extra = max(extra, run.cex * _RICH_DESCENT_EM - run.rise_em - _RICH_DESCENT_EM)
    height = cap + descent + max(0.0, extra) * size / 72.0
    base = -float(vjust) * height + descent
    grobs: list[Any] = []
    pen = 0.0
    for run, width in zip(runs, widths, strict=True):
        run_face = _merge_face(face_value, run.face)
        run_size = size * run.cex
        run_rise = base + run.rise_em * size / 72.0
        grobs.append(
            text_grob(
                run.text,
                left + pen / panel_w,
                float(y) + run_rise / panel_h,
                hjust=0.0,
                vjust=0.0,
                gp={
                    "col": alpha_colour(
                        run.colour if run.colour is not None else colour, float(alpha)
                    ),
                    "fontfamily": family_value,
                    "font": run_face,
                    "fontsize": run_size,
                    "lineheight": float(lineheight),
                },
                name=name,
            )
        )
        pen += width
    if not grobs:  # pragma: no cover - runs 非空时至少一个节点
        return null_grob(name=name)
    if len(grobs) == 1:
        return grobs[0]
    return g_tree(*grobs, name=name)


# ---------------------------------------------------------------------------
# check_overlap
# ---------------------------------------------------------------------------


def _bboxes(
    xs: np.ndarray,
    ys: np.ndarray,
    widths_in: np.ndarray,
    heights_in: np.ndarray,
    hjust: np.ndarray,
    vjust: np.ndarray,
    angle: np.ndarray,
    panel_w: float,
    panel_h: float,
) -> list[tuple[float, float, float, float]]:
    """每个标签旋转后的轴对齐外包框（英寸，y 向上）。"""
    boxes: list[tuple[float, float, float, float]] = []
    for index in range(xs.size):
        width = float(widths_in[index])
        height = float(heights_in[index])
        left = float(xs[index]) * panel_w - float(hjust[index]) * width
        bottom = float(ys[index]) * panel_h - float(vjust[index]) * height
        rad = math.radians(float(angle[index]))
        cos = abs(math.cos(rad))
        sin = abs(math.sin(rad))
        cx = left + width / 2.0
        cy = bottom + height / 2.0
        half_w = (width * cos + height * sin) / 2.0
        half_h = (width * sin + height * cos) / 2.0
        boxes.append((cx - half_w, cy - half_h, cx + half_w, cy + half_h))
    return boxes


def _intersects(
    left: tuple[float, float, float, float], right: tuple[float, float, float, float]
) -> bool:
    return not (
        left[2] <= right[0] or right[2] <= left[0] or left[3] <= right[1] or right[3] <= left[1]
    )


def _overlap_keep(boxes: list[tuple[float, float, float, float]]) -> np.ndarray:
    """按行序保留不与已保留框重叠的标签（grid 的 `check.overlap` 语义）。"""
    keep = np.ones(len(boxes), dtype=bool)
    kept: list[tuple[float, float, float, float]] = []
    for index, box in enumerate(boxes):
        if any(_intersects(box, other) for other in kept):
            keep[index] = False
        else:
            kept.append(box)
    return keep


# ---------------------------------------------------------------------------
# geom_text
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# geom_text：plotmath（`parse = TRUE`）
# ---------------------------------------------------------------------------


def _math_grobs(
    labels: list[str],
    xs: np.ndarray,
    ys: np.ndarray,
    hjust: np.ndarray,
    vjust: np.ndarray,
    angle: np.ndarray,
    size_pt: np.ndarray,
    colours: list[Any],
    alpha: np.ndarray,
    families: list[str],
    faces: list[int],
    metrics: Any,
    panel: Any,
    *,
    name: str,
) -> Any | None:
    """`geom_text(parse = TRUE)`：把每个标签排成 plotmath（SIL-839）。

    口径照 `docs/notes/geom.md`：整块宽度用 `plotmath.layout()` 的 em 数乘字号，
    块高 = cap（R 的 `strheight`）+ descent + 上标顶出来的那截；`vjust` 折成
    「盒底在锚点上方 `vjust·H` 处」，基线再上移一个 descent。每段文本用
    `hjust = 0 / vjust = 0`（左边界 + 基线）落位，这样不同字号的段不会互相影响。

    有一条标签解析不了（或带旋转）就整层回退普通文本——R 的 `parse_safe()` 也是
    整列回退，不做逐行混合。
    """
    from ggcore import plotmath

    if not all(float(item) == 0.0 for item in angle.tolist()):
        return None
    if not all(plotmath.is_plausible(label) for label in labels):
        return None
    panel_w_pt = _panel_size(panel, "x") * 72.0
    panel_h_pt = _panel_size(panel, "y") * 72.0
    if panel_w_pt <= 0 or panel_h_pt <= 0:  # pragma: no cover - 离屏绘制兜底
        return None
    grobs: list[Any] = []
    for index, label in enumerate(labels):
        size = float(size_pt[index])
        face = faces[index]
        family = families[index]

        def measure(text: str, fontsize: float, _face=face, _family=family) -> float:
            return _measure(metrics, text, fontsize, _face, _family)[0]

        layout = plotmath.layout(label, fontsize=size, measure=measure)
        cap = _measure(metrics, "Mg", size, face, family)[1]
        descent = _descent_in(metrics, size, face, family)
        height = cap + descent + layout.extra_ascent_em * size
        width = layout.width_em * size
        left = float(xs[index]) - float(hjust[index]) * width / panel_w_pt
        # 基线（相对锚点，向上为正）：盒底 = 锚点上方 vjust·H，再上移 descent。
        base = -float(vjust[index]) * height + descent
        colour = alpha_colour(colours[index], float(alpha[index]))
        gp = {
            "col": colour,
            "fontfamily": family,
            "font": face,
            "lineheight": 1.2,
        }
        for run in layout.runs:
            grobs.append(
                text_grob(
                    run.text,
                    left + run.x_em * size / panel_w_pt,
                    float(ys[index]) + (base + run.rise_em * size) / panel_h_pt,
                    hjust=0.0,
                    vjust=0.0,
                    gp={**gp, "fontsize": size * run.cex},
                    name=name,
                )
            )
        for rule in layout.rules:
            px = [left + x_em * size / panel_w_pt for x_em, _ in rule.points]
            py = [float(ys[index]) + (base + y_em * size) / panel_h_pt for _, y_em in rule.points]
            grobs.append(
                polyline_grob(
                    px,
                    py,
                    default_units="npc",
                    gp={
                        "col": colour,
                        "lwd": rule.lwd,
                        "lineend": "round",
                        "linejoin": "round",
                    },
                    name=f"{name}.radical",
                )
            )
    if not grobs:
        return null_grob(name=name)
    if len(grobs) == 1:
        return grobs[0]
    return g_tree(*grobs, name=name)


def _rotate_theta(panel: Any, data: ColumnTable) -> np.ndarray:
    """每行的 theta 角（弧度）；`coord_radial(rotate.angle = TRUE)` 用。

    theta 取自 theta 轴那一列（`theta = "x"` 时是 x），经 `theta_angle()` 折成
    弧度——与 `CoordRadial$transform()` 里 `data$theta` 同源，不必从画布位置
    反解 `atan2()`（那会在 glibc / emscripten 之间差 1 ULP）。
    """
    polar = panel.polar
    column = polar.theta_axis
    if column not in data:
        return np.zeros(data.nrows, dtype=np.float64)
    values = table_numeric(data, column, default=math.nan)
    angles = np.asarray(polar.theta_angle(values), dtype=np.float64)
    return np.where(np.isfinite(values), angles, 0.0)


class TextRenderer(GeomRenderer):
    """`geom_text`：逐行文字，`(hjust, vjust, angle)` 相同的行共用一个 text grob。"""

    name = "text"
    non_missing_aes = ("angle",)

    def draw(self, geom: Any, build: Any, panel: Any, coord: Any, theme: Any, metrics: Any) -> Any:
        data = _nudged(build)
        if data.nrows == 0:
            return null_grob(name="geom_text")
        x = npc_values(panel, data, "x", "x")
        y = npc_values(panel, data, "y", "y")
        labels = _strings(data, "label")
        angle = table_numeric(data, "angle", default=0.0)
        raw_hjust = _raw_just(data, "hjust")
        raw_vjust = _raw_just(data, "vjust")
        if getattr(coord, "rotate_angle", False) and getattr(panel, "polar", None) is not None:
            # `coord_radial(rotate.angle = TRUE)`：`flip_data_text_angle()`——把
            # `angle` 美学按行相减 `theta`，落在 (90, 270) 的再翻 180 度，并把
            # `hjust` / `vjust` 同时取反（否则文字会背对圆心）。
            theta_values = _rotate_theta(panel, data)
            rotated = (angle - np.degrees(theta_values)) % 360.0
            flipped = (rotated > 90.0) & (rotated < 270.0)
            angle = np.where(flipped, rotated + 180.0, rotated)
            raw_hjust = [
                1.0 - float(value) if bool(flip) else value
                for value, flip in zip(raw_hjust, flipped, strict=True)
            ]
            raw_vjust = [
                1.0 - float(value) if bool(flip) else value
                for value, flip in zip(raw_vjust, flipped, strict=True)
            ]
        # `compute_just()` 的 a / b 是 `coord$transform()` 之后的 npc（SIL-765）：
        # 与 0.5 比较的是画布位置，不是数据坐标（limits 不是 0..1 时方向会反）。
        hjust = compute_just(raw_hjust, x, y, angle)
        vjust = compute_just(raw_vjust, y, x, angle)
        size_pt = _text_pt(table_numeric(data, "size", default=3.87), build.params)
        colours = _values(data, "colour", "black")
        alpha = table_numeric(data, "alpha", default=math.nan)
        families = _families(data)
        faces = _font_faces(data)
        lineheights = table_numeric(data, "lineheight", default=1.2)

        keep = np.isfinite(x) & np.isfinite(y)
        if bool(build.params.get("check_overlap", False)) and bool(keep.any()):
            widths = np.asarray(
                [
                    _measure(metrics, label, float(size_pt[i]), faces[i], families[i])[0]
                    for i, label in enumerate(labels)
                ],
                dtype=np.float64,
            )
            heights = np.asarray(
                [
                    _measure(metrics, label, float(size_pt[i]), faces[i], families[i])[1]
                    for i, label in enumerate(labels)
                ],
                dtype=np.float64,
            )
            keep &= _overlap_keep(
                _bboxes(
                    x,
                    y,
                    widths,
                    heights,
                    hjust,
                    vjust,
                    angle,
                    _panel_size(panel, "x"),
                    _panel_size(panel, "y"),
                )
            )
        if not bool(keep.all()):
            index = np.flatnonzero(keep)
            x, y = x[index], y[index]
            labels = [labels[i] for i in index.tolist()]
            hjust, vjust, angle = hjust[index], vjust[index], angle[index]
            size_pt, alpha, lineheights = size_pt[index], alpha[index], lineheights[index]
            colours = [colours[i] for i in index.tolist()]
            families = [families[i] for i in index.tolist()]
            faces = [faces[i] for i in index.tolist()]

        keys = [
            (float(h), float(v), float(a))
            for h, v, a in zip(hjust.tolist(), vjust.tolist(), angle.tolist(), strict=True)
        ]
        if bool(build.params.get("parse", False)):
            math_tree = _math_grobs(
                labels,
                x,
                y,
                hjust,
                vjust,
                angle,
                size_pt,
                colours,
                alpha,
                families,
                faces,
                metrics,
                panel,
                name="geom_text",
            )
            if math_tree is not None:
                return math_tree
        # 富文本是 **opt-in**（SIL-1229）：rich = False 时整段代码不执行，默认
        # 路径与引入之前逐字节相同。单行 / 无旋转 / 无 check_overlap / 无 parse
        # 之外的情况整层回退普通文本，不静默吞掉标记。
        if (
            bool(build.params.get("rich", False))
            and not bool(build.params.get("check_overlap", False))
            and all(float(item) == 0.0 for item in angle.tolist())
            and all("\n" not in label for label in labels)
        ):
            trees: list[Any] = []
            for index, label in enumerate(labels):
                tree = rich_text_grobs(
                    label,
                    float(x[index]),
                    float(y[index]),
                    fontsize=float(size_pt[index]),
                    hjust=float(hjust[index]),
                    vjust=float(vjust[index]),
                    colour=colours[index],
                    alpha=float(alpha[index]),
                    face=faces[index],
                    family=families[index],
                    lineheight=float(lineheights[index]),
                    metrics=metrics,
                    panel=panel,
                    name="geom_text",
                )
                if tree is not None:
                    trees.append(tree)
            if not trees:
                return null_grob(name="geom_text")
            if len(trees) == 1:
                return trees[0]
            return g_tree(*trees, name="geom_text")
        groups: dict[tuple[float, float, float], list[int]] = {}
        for index, key in enumerate(keys):
            groups.setdefault(key, []).append(index)
        grobs: list[Any] = []
        for (hj, vj, rot), rows in groups.items():
            grobs.append(
                text_grob(
                    [labels[i] for i in rows],
                    unit(x[rows].tolist(), "native"),
                    unit(y[rows].tolist(), "native"),
                    hjust=hj,
                    vjust=vj,
                    rot=rot,
                    default_units="native",
                    gp={
                        "col": [alpha_colour(colours[i], alpha[i]) for i in rows],
                        "fontsize": size_pt[rows].tolist(),
                        "fontfamily": [families[i] for i in rows],
                        "font": [faces[i] for i in rows],
                        "lineheight": lineheights[rows].tolist(),
                    },
                    name="geom_text",
                )
            )
        if not grobs:
            return null_grob(name="geom_text")
        if len(grobs) == 1:
            return grobs[0]
        return g_tree(*grobs, name="geom_text")


# ---------------------------------------------------------------------------
# geom_label
# ---------------------------------------------------------------------------


def _line_value(raw: Any, default: float) -> float:
    """`unit(*, "lines")` / 数字 → 以 line 为单位的数值（R 缺省就是 lines）。"""
    if raw is None:
        return default
    if isinstance(raw, (int, float, np.integer, np.floating)):
        return float(raw)
    values = getattr(raw, "values", None)
    if values is None:
        return default
    items = [float(item) for item in np.asarray(values).ravel().tolist()]
    if not items:
        return default
    kind = getattr(raw, "kind", "lines")
    number = items[0]
    if kind == "lines":
        return number
    if kind == "points":
        return number / 12.0
    if kind == "cm":
        return number / 0.4233
    if kind == "mm":
        return number / 4.233
    if kind == "inches":
        return number / 0.1667
    return default


def _rotated_label(
    label: str,
    panel: Any,
    anchor_x: float,
    anchor_y: float,
    box_w: float,
    box_h: float,
    h: float,
    v: float,
    descent_in: float,
    angle: float,
    box_gp: Any,
    text_gp: Any,
) -> tuple[Any, Any]:
    """`labelGrob()` 的旋转形态：box + text 绕锚点一起转 `angle`（度，逆时针）。

    npc 的 y 向上，角度按数学正向旋转（与 `textGrob(rot=)` 的视觉方向一致）。
    四个角先在**未旋转**的矩形里算，再整体旋到 npc；文字走同一刚体变换——锚点
    跟着转、`rot` 保持 `angle`，所以旋转后的长标签仍落在背景框里（SIL-765）。
    """
    panel_w = _panel_size(panel, "x")
    panel_h = _panel_size(panel, "y")
    rad = math.radians(angle)
    cos, sin = math.cos(rad), math.sin(rad)
    centre_x = (0.5 - h) * box_w
    centre_y = (0.5 - v) * box_h
    corners_x: list[float] = []
    corners_y: list[float] = []
    for dx, dy in ((-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0)):
        offset_x = centre_x + dx * box_w / 2.0
        offset_y = centre_y + dy * box_h / 2.0
        corners_x.append(anchor_x + (offset_x * cos - offset_y * sin) / panel_w)
        corners_y.append(anchor_y + (offset_x * sin + offset_y * cos) / panel_h)
    text_offset_x = 0.0
    text_offset_y = (1.0 - v) * descent_in
    text_x = anchor_x + (text_offset_x * cos - text_offset_y * sin) / panel_w
    text_y = anchor_y + (text_offset_x * sin + text_offset_y * cos) / panel_h
    box = polygon_grob(
        x=corners_x,
        y=corners_y,
        default_units="native",
        gp=box_gp,
        name="label-box",
    )
    text = text_grob(
        label,
        unit(text_x, "native"),
        unit(text_y, "native"),
        hjust=h,
        vjust=v,
        rot=angle,
        default_units="native",
        gp=text_gp,
        name="label-text",
    )
    return box, text


class LabelRenderer(GeomRenderer):
    """`geom_label`：矩形背景 + 文字（`labelGrob()` 的几何）。"""

    name = "label"

    def draw(self, geom: Any, build: Any, panel: Any, coord: Any, theme: Any, metrics: Any) -> Any:
        data = _nudged(build)
        if data.nrows == 0:
            return null_grob(name="geom_label")
        x = npc_values(panel, data, "x", "x")
        y = npc_values(panel, data, "y", "y")
        labels = _strings(data, "label")
        angle = table_numeric(data, "angle", default=0.0)
        # 与 `geom_text` 同一口径：`inward` / `outward` 按 npc 判断半区（SIL-765）。
        hjust = compute_just(_raw_just(data, "hjust"), x, y, angle)
        vjust = compute_just(_raw_just(data, "vjust"), y, x, angle)
        size_pt = _text_pt(table_numeric(data, "size", default=3.87), build.params)
        colours = _values(data, "colour", "black")
        fills = _values(data, "fill", "white")
        alpha = table_numeric(data, "alpha", default=math.nan)
        linewidth = table_numeric(data, "linewidth", default=0.25)
        linetypes = _values(data, "linetype", 1)
        families = _families(data)
        faces = _font_faces(data)
        lineheights = table_numeric(data, "lineheight", default=1.2)
        params = build.params or {}
        text_colour = params.get("text.colour", params.get("text.color"))
        border_colour = params.get("border.colour", params.get("border.color"))
        padding_lines = _line_value(params.get("label.padding"), 0.25)
        radius = _line_value(params.get("label.r"), 0.15) * 0.0

        grobs: list[Any] = []
        for index in range(data.nrows):
            if not (math.isfinite(float(x[index])) and math.isfinite(float(y[index]))):
                continue
            fontsize = float(size_pt[index])
            lineheight = float(lineheights[index])
            label = labels[index]
            width_in, height_in = _measure(metrics, label, fontsize, faces[index], families[index])
            descent_in = _descent_in(metrics, fontsize, faces[index], families[index])
            pad = padding_lines * lineheight * fontsize / 72.0
            pad_top = max(pad, descent_in)
            pad_bottom = max(pad - descent_in, 0.0)
            rad = math.radians(float(angle[index]))
            x_descent = abs(math.sin(rad)) * descent_in
            y_descent = abs(math.cos(rad)) * descent_in
            box_w = pad * 2.0 + width_in + x_descent
            box_h = pad_top + pad_bottom + height_in + y_descent
            h, v = float(hjust[index]), float(vjust[index])
            anchor_x = float(x[index])
            anchor_y = float(y[index])
            fill = fills[index]
            border = border_colour if border_colour is not None else colours[index]
            box_gp = gpar(
                fill=alpha_colour(fill, alpha[index]),
                col=alpha_colour(border, None),
                lwd=float(linewidth[index]) * POINT_PER_MM,
                lty=lty_value(linetypes[index]),
            )
            text_gp = gpar(
                col=alpha_colour(
                    text_colour if text_colour is not None else colours[index],
                    alpha[index],
                ),
                fontsize=fontsize,
                fontfamily=families[index],
                font=faces[index],
                lineheight=lineheight,
            )
            rot = float(angle[index])
            if rot == 0.0:
                text_y = anchor_y + (1.0 - v) * _inches_to_npc(descent_in, panel, "y")
                box_y = anchor_y + (0.5 - v) * _inches_to_npc(box_h, panel, "y")
                box = rect_grob(
                    unit(anchor_x, "native"),
                    unit(box_y, "native"),
                    width=unit(box_w, "inches"),
                    height=unit(box_h, "inches"),
                    just=(h, 0.5),
                    default_units="native",
                    gp=box_gp,
                    name="label-box",
                )
                text = text_grob(
                    label,
                    unit(anchor_x, "native"),
                    unit(text_y, "native"),
                    hjust=h,
                    vjust=v,
                    rot=0.0,
                    default_units="native",
                    gp=text_gp,
                    name="label-text",
                )
            else:
                # R 的 `labelGrob()` 把 box + text 放进带 `angle` 的 viewport 一起
                # 旋转（SIL-765）：在英寸坐标里绕锚点旋转四个角，文字按刚体变换
                # 移到旋转后的锚点 —— 长标签不会溢出背景框。
                box, text = _rotated_label(
                    label,
                    panel,
                    anchor_x,
                    anchor_y,
                    box_w,
                    box_h,
                    h,
                    v,
                    descent_in,
                    rot,
                    box_gp,
                    text_gp,
                )
            grobs.append(g_tree(box, text, name="geom_label"))
        del radius  # 圆角矩形没有 IR 节点，背景是方角矩形（见模块文档）
        if not grobs:
            return null_grob(name="geom_label")
        if len(grobs) == 1:
            return grobs[0]
        return g_tree(*grobs, name="geom_label")
