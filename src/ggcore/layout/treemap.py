"""B2-TREEMAP · squarified 矩形树布局（纯 numpy，口径对齐 R ``treemapify``）。

算法逐条移植自 ``treemapify`` 2.5.x 的 ``R/treemap_squarified.R``（Bruls,
Huizing & van Wijk 1999 的 squarified treemap）：

1. 丢掉 ``area`` 为 NA / ``<= 0`` 的行；
2. **按面积降序、稳定排序**（R ``order(-area)``；相等面积保持输入行序）；
3. 把面积缩放到画布面积，从 ``start`` 指定的角开始，按当前剩余矩形的
   ``宽 >= 高`` 决定先铺一列、否则先铺一行；
4. 每一行 / 列用 ``worst_ar()`` 枚举「放 k 个」的最差长宽比，取最小者
   （并列取 **最小 k**，对齐 R ``which.min``）；
5. 递归铺满剩余矩形。嵌套时逐级做同样的布局，父级矩形由子级完全填满。

与 ``treemapify`` 有意保持一致的三件事（也是验收「分区顺序完全一致」的口径）：

- 排序是降序 + 稳定，不用「保序 + 最大余数」之类别的口径；
- 行 / 列方向切换的判据是 ``宽 >= 高``（含等号，先列后行）；
- ``which.min`` 并列取第一个，即 k 最小的那个。

``padding`` 是 gg4py 的扩展（``treemapify`` 没有）：按每个叶子矩形短边的
比例向内缩，默认 0，因此默认输出与 ``treemapify`` 逐坐标对齐；只有显式传
``padding > 0`` 时才在 tile 之间留缝，此时面积断言不再适用（面积已经让给缝）。

坐标契约与验收口径见 ``docs/notes/layout.md``。

另带一个**只读**的标签自适应字号钩子 :func:`fit_labels`（B3-RICH 行 105）：
按 tile 内框从大到小找放得下的字号，最低字号仍放不下就按省略号截断，连省略号
都放不下就隐藏。它只读 ``rects``、不参与坐标计算，所以默认布局输出与上游
``treemapify`` 的逐位一致性不受影响。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from ggcore.data import Column, ColumnTable

__all__ = ["FittedLabel", "TreemapError", "fit_labels", "squarify", "treemapify"]

_LAYOUTS = ("squarified", "scol", "srow")
_STARTS = ("bottomleft", "topleft", "topright", "bottomright")


class TreemapError(ValueError):
    """treemap 布局的入参错误或退化矩形。"""


# ---------------------------------------------------------------------------
# 几何内核（逐条对齐 treemapify 的 worst_ar / next_tile_f / tile_row / tile_column）
# ---------------------------------------------------------------------------


def _worst_aspect(areas: np.ndarray[Any, Any], long_dim: float) -> float:
    """一行 / 一列里最差的长宽比（>= 1）。"""
    short_dim = float(areas.sum()) / long_dim
    ratios = (areas / short_dim) / short_dim
    ratios = np.where(ratios < 1.0, 1.0 / ratios, ratios)
    return float(ratios.max())


def _next_direction(xmin: float, xmax: float, ymin: float, ymax: float) -> str:
    """剩余矩形更宽就先铺列，否则先铺行（``treemapify::next_tile_f``）。"""
    return "column" if (xmax - xmin) >= (ymax - ymin) else "row"


def _tiles_in_line(areas: np.ndarray[Any, Any], pos: int, long_dim: float) -> int:
    """枚举 ``k = 1..剩余个数``，返回最差长宽比最小的 k（并列取小者）。"""
    remaining = areas[pos:]
    best_k = 1
    best = np.inf
    for k in range(1, remaining.size + 1):
        worst = _worst_aspect(remaining[:k], long_dim)
        if worst < best:
            best = worst
            best_k = k
    return best_k


def squarify(
    areas: Any,
    *,
    xlim: tuple[float, float] = (0.0, 1.0),
    ylim: tuple[float, float] = (0.0, 1.0),
    layout: str = "squarified",
    sort: bool = True,
) -> tuple[np.ndarray[Any, Any], np.ndarray[Any, Any]]:
    """把一组面积铺满 ``xlim × ylim``，返回 ``(rects, order)``。

    ``rects[i] = (xmin, ymin, xmax, ymax)`` 是**放置顺序**里的第 i 个 tile，
    对应输入 ``areas[order[i]]``。``sort=True`` 时先按面积降序稳定排序
    （``treemapify`` 口径）；``sort=False`` 要求调用方已排好序，``order`` 即
    ``arange``。面积必须全为正、有限；``treemapify()`` 负责按 R 的口径丢行。
    """
    values = np.asarray(areas, dtype=np.float64)
    if values.ndim != 1:
        raise TreemapError(f"areas 必须是一维，收到 {values.shape}")
    if values.size == 0:
        raise TreemapError("areas 不能为空")
    if not np.all(np.isfinite(values)):
        raise TreemapError("areas 必须是有限数")
    if np.any(values <= 0.0):
        raise TreemapError("areas 必须全部为正；NA / 非正值由 treemapify() 先丢掉")
    if layout not in _LAYOUTS:
        raise TreemapError(f"layout 必须是 {_LAYOUTS} 之一，收到 {layout!r}")
    xmin, xmax = _bounds(xlim, "xlim")
    ymin, ymax = _bounds(ylim, "ylim")

    order = np.argsort(-values, kind="stable") if sort else np.arange(values.size)
    scaled = values[order] * ((xmax - xmin) * (ymax - ymin) / values.sum())

    if layout == "scol":
        direction = "column"
    elif layout == "srow":
        direction = "row"
    else:
        direction = _next_direction(xmin, xmax, ymin, ymax)

    rects = np.empty((values.size, 4), dtype=np.float64)
    pos = 0
    while pos < values.size:
        if direction == "column":
            count = _tiles_in_line(scaled, pos, ymax - ymin)
            chunk = scaled[pos : pos + count]
            height = float(chunk.sum()) / (ymax - ymin)
            tops = ymin + np.cumsum(chunk) / height
            rects[pos : pos + count, 0] = xmin
            rects[pos : pos + count, 1] = tops - chunk / height
            rects[pos : pos + count, 2] = xmin + height
            rects[pos : pos + count, 3] = tops
            xmin += height
        else:
            count = _tiles_in_line(scaled, pos, xmax - xmin)
            chunk = scaled[pos : pos + count]
            width = float(chunk.sum()) / (xmax - xmin)
            rights = xmin + np.cumsum(chunk) / width
            rects[pos : pos + count, 0] = rights - chunk / width
            rects[pos : pos + count, 1] = ymin
            rects[pos : pos + count, 2] = rights
            rects[pos : pos + count, 3] = ymin + width
            ymin += width
        pos += count
        direction = _next_direction(xmin, xmax, ymin, ymax)
    return rects, order


def _bounds(pair: Sequence[float], name: str) -> tuple[float, float]:
    if len(pair) != 2:
        raise TreemapError(f"{name} 必须是长度为 2 的序列")
    low, high = float(pair[0]), float(pair[1])
    if not (np.isfinite(low) and np.isfinite(high)) or low >= high:
        raise TreemapError(f"{name} 需要有限且 low < high，收到 {pair!r}")
    return low, high


# ---------------------------------------------------------------------------
# 表格入口
# ---------------------------------------------------------------------------


def _group_sort_key(column: Column, values: np.ndarray[Any, Any]) -> Any:
    """分组聚合顺序：categorical 用 levels 顺序，str 用升序，其余按值升序。"""
    if column.kind == "categorical":
        return lambda key: int(key)
    if column.kind == "str":
        return lambda key: str(key)
    return lambda key: key


def _first_seen(values: np.ndarray[Any, Any]) -> list[Any]:
    seen: dict[Any, None] = {}
    for value in values.tolist():
        seen.setdefault(value, None)
    return list(seen)


def treemapify(
    data: ColumnTable,
    area: str,
    *,
    subgroup: str | None = None,
    subgroup2: str | None = None,
    subgroup3: str | None = None,
    layout: str = "squarified",
    start: str = "bottomleft",
    xlim: tuple[float, float] = (0.0, 1.0),
    ylim: tuple[float, float] = (0.0, 1.0),
    padding: float = 0.0,
) -> ColumnTable:
    """生成矩形树布局，返回 ``data`` 的全部列 + ``xmin/xmax/ymin/ymax``。

    口径对齐 ``treemapify::treemapify()``：

    - ``area`` 为 NA 或 ``<= 0`` 的行被丢掉（R 对 NA 发 warning、对非正值静默丢）；
    - 返回行序 **不一定** 等于输入行序：squarified 系列按面积降序排布；
    - 支持最多三级 ``subgroup`` 嵌套，父级矩形由子级完全填满；
    - ``start`` 的四种角通过镜像坐标实现，与 R 的 ``xlim[1]+xlim[2]-x`` 一致。

    ``padding`` 是扩展参数：每块叶子 tile 按短边比例向内缩，默认 0（与 R
    逐坐标一致）。非零 padding 只影响绘制，不改变面积分配。
    """
    if not isinstance(data, ColumnTable):
        raise TreemapError(
            f"data 必须是 ColumnTable，收到 {type(data).__name__}；"
            "dict / pandas / Arrow 先用 ggio.frame.to_column_table() 转一次"
        )
    if not isinstance(area, str) or area not in data:
        raise TreemapError(f"area 必须是表里的列名，收到 {area!r}；已有列：{', '.join(data.names)}")
    levels = [name for name in (subgroup, subgroup2, subgroup3) if name is not None]
    for name in levels:
        if name not in data:
            raise TreemapError(f"subgroup 列 {name!r} 不在表里；已有列：{', '.join(data.names)}")
    if layout not in _LAYOUTS:
        raise TreemapError(f"layout 必须是 {_LAYOUTS} 之一，收到 {layout!r}")
    if start not in _STARTS:
        raise TreemapError(f"start 必须是 {_STARTS} 之一，收到 {start!r}")
    if not (0.0 <= float(padding) < 0.5):
        raise TreemapError(f"padding 必须在 [0, 0.5) 内，收到 {padding!r}")
    xlim = _bounds(xlim, "xlim")
    ylim = _bounds(ylim, "ylim")

    area_column = data.column(area)
    if area_column.kind not in ("float", "int", "datetime", "date", "timedelta"):
        raise TreemapError(f"area 列 {area!r} 必须是数值列，收到 {area_column.kind!r}")
    area_values = np.asarray(area_column.values, dtype=np.float64)
    keep = ~area_column.na_mask & np.isfinite(area_values) & (area_values > 0.0)
    rows = np.flatnonzero(keep)
    if rows.size == 0:
        raise TreemapError("没有可布局的行：area 全为 NA 或 <= 0")
    area_values = area_values[rows]

    group_values: list[np.ndarray[Any, Any]] = []
    for name in levels:
        column = data.column(name)
        if column.na_mask.any():
            raise TreemapError(f"subgroup 列 {name!r} 含缺失值，无法分组")
        group_values.append(np.asarray(column.values)[rows])

    output_positions: list[np.ndarray[Any, Any]] = []
    output_rects: list[np.ndarray[Any, Any]] = []

    def layout_level(
        positions: np.ndarray[Any, Any],
        depth: int,
        bounds: tuple[float, float, float, float],
    ) -> None:
        local_areas = area_values[positions]
        if depth == len(levels):
            rects, order = squarify(local_areas, xlim=bounds[:2], ylim=bounds[2:], layout=layout)
            output_positions.append(positions[order])
            output_rects.append(rects)
            return

        keys = group_values[depth][positions]
        sort_key = _group_sort_key(data.column(levels[depth]), keys)
        aggregated = sorted(_first_seen(keys), key=sort_key)
        sums = np.array([float(local_areas[keys == key].sum()) for key in aggregated])
        rects, order = squarify(sums, xlim=bounds[:2], ylim=bounds[2:], layout=layout)
        by_key = {aggregated[int(order[i])]: rects[i] for i in range(len(aggregated))}
        for key in _first_seen(keys):  # R 的 rbind 顺序 = 首次出现顺序
            child_positions = positions[keys == key]
            rect = by_key[key]
            layout_level(child_positions, depth + 1, (rect[0], rect[2], rect[1], rect[3]))

    layout_level(np.arange(rows.size), 0, (xlim[0], xlim[1], ylim[0], ylim[1]))
    row_index = rows[np.concatenate(output_positions)]
    rects = np.vstack(output_rects)

    if start in ("topleft", "topright"):
        low, high = ylim
        new_ymax = low + high - rects[:, 1]
        new_ymin = low + high - rects[:, 3]
        rects[:, 1], rects[:, 3] = new_ymin, new_ymax
    if start in ("topright", "bottomright"):
        low, high = xlim
        new_xmax = low + high - rects[:, 0]
        new_xmin = low + high - rects[:, 2]
        rects[:, 0], rects[:, 2] = new_xmin, new_xmax
    if padding > 0.0:
        inset = float(padding) * np.minimum(rects[:, 2] - rects[:, 0], rects[:, 3] - rects[:, 1])
        inset = np.minimum(inset, (rects[:, 2] - rects[:, 0]) / 2.0)
        inset = np.minimum(inset, (rects[:, 3] - rects[:, 1]) / 2.0)
        rects[:, 0] += inset
        rects[:, 2] -= inset
        rects[:, 1] += inset
        rects[:, 3] -= inset

    # 镜像（start）在浮点上会越界 1 ULP（例如 -2.22e-16）；坐标契约要求全部落在
    # xlim/ylim 内，出表前统一裁回，否则 scale limits 会把整行 censor 成 NA、静默丢 tile。
    rects[:, 0] = np.clip(rects[:, 0], xlim[0], xlim[1])
    rects[:, 2] = np.clip(rects[:, 2], xlim[0], xlim[1])
    rects[:, 1] = np.clip(rects[:, 1], ylim[0], ylim[1])
    rects[:, 3] = np.clip(rects[:, 3], ylim[0], ylim[1])

    columns: list[tuple[str, Column]] = []
    for name, column in zip(data.names, data.columns(), strict=True):
        columns.append(
            (
                name,
                Column(
                    column.kind,
                    column.values[row_index],
                    levels=column.levels,
                    na_mask=column.na_mask[row_index],
                ),
            )
        )
    columns.extend(
        [
            ("xmin", Column("float", rects[:, 0])),
            ("ymin", Column("float", rects[:, 1])),
            ("xmax", Column("float", rects[:, 2])),
            ("ymax", Column("float", rects[:, 3])),
        ]
    )
    return ColumnTable(columns, nrows=int(row_index.size))


# ---------------------------------------------------------------------------
# 标签自适应字号 / 截断（B3-RICH 行 105）
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FittedLabel:
    """一个 tile 的标签排版结果（文本 + 字号 + 是否被截断 / 隐藏）。"""

    text: str
    size: float
    truncated: bool = False
    hidden: bool = False
    width: float = 0.0
    height: float = 0.0

    @property
    def visible(self) -> bool:
        """是否要落字（被隐藏或截成空串时为 False）。"""
        return (not self.hidden) and bool(self.text)


def _size_candidates(max_size: float, min_size: float, step: float) -> list[float]:
    """从 `max_size` 到 `min_size` 的确定性格点（含两端，向下取整后补 `min_size`）。"""
    span = float(max_size) - float(min_size)
    count = int(np.floor(span / float(step) + 1e-9))
    sizes = [float(max_size) - index * float(step) for index in range(count + 1)]
    if not sizes or sizes[-1] > float(min_size) + 1e-9:
        sizes.append(float(min_size))
    else:
        sizes[-1] = float(min_size)
    return sizes


def _fits(
    measure: Callable[[str, float], tuple[float, float]],
    text: str,
    size: float,
    limit_w: float,
    limit_h: float,
) -> tuple[float, float] | None:
    try:
        width, height = measure(text, float(size))
    except (TypeError, ValueError):  # pragma: no cover - 量不了就当放不下
        return None
    width = float(width)
    height = float(height)
    if not (np.isfinite(width) and np.isfinite(height)):
        return None
    if width <= limit_w + 1e-12 and height <= limit_h + 1e-12:
        return width, height
    return None


def fit_labels(
    rects: Any,
    labels: Sequence[str],
    *,
    measure: Callable[[str, float], tuple[float, float]],
    max_size: float,
    min_size: float = 2.0,
    step: float = 0.25,
    inset: float = 0.05,
    ellipsis: str = "…",
) -> list[FittedLabel]:
    """逐 tile 求「最大放得下的字号」，放不下时按省略号截断（行 105 的口径）。

    纯几何函数：`rects` 是 ``(n, 4)`` 的 ``(xmin, ymin, xmax, ymax)``，``measure``
    由调用方注入（``(文本, 字号) -> (宽, 高)``，单位与 `rects` 相同），所以本模块
    仍然只依赖 numpy，不碰设备度量。规则（也就是行 105 签收的那条）：

    1. 从 `max_size` 起按 `step` 降到 `min_size`，取第一个宽高都落进内框的字号
       （内框 = 矩形按 `inset` 四边各缩进一次）；
    2. `min_size` 也放不下 → 在 `min_size` 下从长到短试 ``text[:k] + ellipsis``，
       取最长的放得下的；
    3. 连省略号本身都放不下 → 隐藏（`hidden = True`，不落字）；
    4. 空标签直接隐藏。

    **不改 `treemapify()` 的任何坐标**：本函数只读 `rects`、不写回，默认布局路径
    因此逐位不变（`examples:sil1209:treemap:check` 守着）。
    """
    rect_values = np.asarray(rects, dtype=np.float64)
    if rect_values.ndim != 2 or rect_values.shape[1] != 4:
        raise TreemapError(f"rects 必须是 (n, 4)，收到 {rect_values.shape}")
    label_values = [str(label) if label is not None else "" for label in labels]
    if len(label_values) != rect_values.shape[0]:
        raise TreemapError(
            f"labels 长度 {len(label_values)} 与 rects 行数 {rect_values.shape[0]} 不一致"
        )
    if not (np.isfinite(max_size) and np.isfinite(min_size) and np.isfinite(step)):
        raise TreemapError("max_size / min_size / step 必须是有限数")
    if max_size <= 0.0 or min_size <= 0.0 or min_size > max_size:
        raise TreemapError(f"要求 0 < min_size <= max_size，收到 {min_size!r} / {max_size!r}")
    if step <= 0.0:
        raise TreemapError(f"step 必须为正，收到 {step!r}")
    if not (0.0 <= float(inset) < 0.5):
        raise TreemapError(f"inset 必须在 [0, 0.5) 内，收到 {inset!r}")

    sizes = _size_candidates(float(max_size), float(min_size), float(step))
    out: list[FittedLabel] = []
    for (xmin, ymin, xmax, ymax), label in zip(rect_values, label_values, strict=True):
        limit_w = float(xmax - xmin) * (1.0 - 2.0 * float(inset))
        limit_h = float(ymax - ymin) * (1.0 - 2.0 * float(inset))
        if not label or limit_w <= 0.0 or limit_h <= 0.0:
            out.append(FittedLabel("", float(min_size), hidden=True))
            continue
        chosen: tuple[float, float, float] | None = None  # (size, width, height)
        for size in sizes:
            box = _fits(measure, label, size, limit_w, limit_h)
            if box is not None:
                chosen = (float(size), box[0], box[1])
                break
        if chosen is not None:
            out.append(FittedLabel(label, chosen[0], False, False, chosen[1], chosen[2]))
            continue
        truncated: FittedLabel | None = None
        for count in range(len(label) - 1, 0, -1):
            candidate = label[:count].rstrip() + ellipsis
            box = _fits(measure, candidate, float(min_size), limit_w, limit_h)
            if box is not None:
                truncated = FittedLabel(candidate, float(min_size), True, False, box[0], box[1])
                break
        if truncated is None:
            box = _fits(measure, ellipsis, float(min_size), limit_w, limit_h)
            if box is not None:
                truncated = FittedLabel(ellipsis, float(min_size), True, False, box[0], box[1])
        if truncated is None:
            truncated = FittedLabel("", float(min_size), hidden=True)
        out.append(truncated)
    return out
