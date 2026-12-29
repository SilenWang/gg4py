"""色标：`color_ramp2()` 与连续 / 离散 `scale_fill_*` 的构造（stage 2）。

全部返回**标准 `Scale` 对象**（`ggcore.components.Scale`），因此既能直接
`p + color_ramp2(...)`，也能作为 `ggheatmap(color=...)` 的输入；这里不定义新的
绘图对象，也不改注册表。

口径：

- `color_ramp2()` 是 `circlize::colorRamp2()` 的等价 helper。`values` 给定时按
  数据值定锚点（越界颜色夹到两端，`oob = "squish"`），省略时按 0..1 等距；
  插值固定在 Lab 空间（`ggcore.palettes.colour_ramp`，与 R 同一条路径）。
- 连续热图的缺省色板取 pheatmap 的 `rev(brewer.pal(7, "RdYlBu"))` 七个锚点，
  与仓库既有 pheatmap 夹具 / 示例同源。
- 离散热图缺省用 `scales::hue_pal()`（与 R 逐字节相同的 HCL 色板），`color`
  可给 dict（水平 → 颜色）或颜色序列（长度不足时循环，R 的回收语义）。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

import numpy as np

from ggcore.components import Scale
from ggcore.palettes import hue_pal

from ._errors import HeatmapError

__all__ = [
    "DEFAULT_CONTINUOUS_RAMP",
    "color_ramp2",
    "continuous_limits",
    "make_continuous_scale",
    "make_discrete_scale",
]

#: pheatmap 默认的 7 个锚点（低 → 高）。
DEFAULT_CONTINUOUS_RAMP: tuple[str, ...] = (
    "#313695",
    "#4575B4",
    "#ABD9E9",
    "#FFFFBF",
    "#FEE090",
    "#F46D43",
    "#A50026",
)


def color_ramp2(
    colors: Any,
    values: Any = None,
    *,
    space: str = "Lab",
    na_color: str = "#DDDDDD",
) -> Scale:
    """`colorRamp2` 等价 helper：由颜色停靠点构造可复用的连续色标。

    参数
    ----
    colors:
        颜色序列（长度 >= 2）。
    values:
        与 ``colors`` 等长的数值锚点（严格递增）；省略时按 ``0..1`` 等距。
    space:
        插值色彩空间。当前只支持 ``"Lab"``（与 `ggcore.palettes.colour_ramp`
        以及 R 的 `colorRamp2(space = "Lab")` 同一条路径）。
    na_color:
        缺失值的显示颜色。

    返回
    ----
    `ggcore.components.Scale`（``fill`` 美学，``gradientn`` 族）。可直接
    ``p + color_ramp2(...)``，或交给 :func:`ggheatmap` 的 ``color=``。
    """
    palette = _colour_sequence(colors, "colors", minimum=2)
    if str(space).lower() != "lab":
        raise HeatmapError(
            f"color_ramp2 目前只支持 space='Lab'，收到 {space!r}"
            "（ggcore 的 colour_ramp 与 R colorRamp2(space='Lab') 走同一条路径）"
        )
    if values is None:
        params: dict[str, Any] = {
            "colours": palette,
            "na.value": na_color,
            "oob": "squish",
        }
    else:
        anchors = np.asarray(values, dtype=np.float64).ravel()
        if anchors.size != len(palette):
            raise HeatmapError(
                f"color_ramp2 的 values 有 {anchors.size} 个，colors 有 {len(palette)} 个"
            )
        if not np.all(np.isfinite(anchors)):
            raise HeatmapError("color_ramp2 的 values 里有非有限值")
        if np.any(np.diff(anchors) <= 0):
            raise HeatmapError("color_ramp2 的 values 必须严格递增")
        low, high = float(anchors[0]), float(anchors[-1])
        if high == low:  # pragma: no cover - 严格递增已排除
            raise HeatmapError("color_ramp2 的 values 不能全相等")
        params = {
            "colours": palette,
            "values": tuple(float((value - low) / (high - low)) for value in anchors),
            "limits": (low, high),
            "na.value": na_color,
            "oob": "squish",
        }
    return Scale(name="fill_gradientn", aesthetic="fill", params=params)


# ---------------------------------------------------------------------------
# 连续
# ---------------------------------------------------------------------------


def continuous_limits(values: Any) -> tuple[float, float]:
    """连续色标的共享范围：所有有限值的最小 / 最大；常量数据给 ±0.5。"""
    array = np.asarray(values, dtype=np.float64)
    finite = array[np.isfinite(array)]
    if finite.size == 0:
        return (0.0, 1.0)
    low = float(np.min(finite))
    high = float(np.max(finite))
    if low == high:
        return (low - 0.5, high + 0.5)
    return (low, high)


def make_continuous_scale(
    color: Any,
    *,
    na_color: str,
    limits: tuple[float, float],
) -> Scale:
    """把 ``color=`` 归一成每张子图共用的连续 ``scale_fill_*``。"""
    if color is None:
        return Scale(
            name="fill_gradientn",
            aesthetic="fill",
            params={
                "colours": DEFAULT_CONTINUOUS_RAMP,
                "limits": limits,
                "na.value": na_color,
                "oob": "squish",
            },
        )
    if isinstance(color, Scale):
        params = dict(color.params)
        params["na.value"] = na_color
        if params.get("limits") is None:
            params["limits"] = limits
        params.setdefault("oob", "squish")
        return replace(color, aesthetic="fill", params=params)
    if isinstance(color, Mapping):
        raise HeatmapError(
            "连续热图的 color 需要颜色序列 / color_ramp2() / scale_fill_*；dict 只用于离散热图"
        )
    palette = _colour_sequence(color, "color", minimum=2)
    return Scale(
        name="fill_gradientn",
        aesthetic="fill",
        params={
            "colours": palette,
            "limits": limits,
            "na.value": na_color,
            "oob": "squish",
        },
    )


# ---------------------------------------------------------------------------
# 离散
# ---------------------------------------------------------------------------


def make_discrete_scale(
    color: Any,
    *,
    na_color: str,
    levels: Sequence[str],
) -> Scale:
    """把 ``color=`` 归一成每张子图共用的离散 ``scale_fill_manual``。"""
    names = tuple(str(level) for level in levels)
    if not names:
        raise HeatmapError("离散热图至少需要一个水平")
    if color is None:
        values = _palette(len(names))
    elif isinstance(color, Scale):
        params = dict(color.params)
        params["limits"] = names
        params["na.value"] = na_color
        return replace(color, aesthetic="fill", params=params)
    elif isinstance(color, Mapping):
        mapping = {str(key): str(value) for key, value in color.items()}
        defaults = _palette(len(names))
        values = [
            mapping.get(name, defaults[index % len(defaults)]) for index, name in enumerate(names)
        ]
    else:
        palette = _colour_sequence(color, "color", minimum=1)
        values = [palette[index % len(palette)] for index in range(len(names))]
    return Scale(
        name="fill_manual",
        aesthetic="fill",
        params={
            "values": tuple(values),
            "limits": names,
            "na.value": na_color,
        },
    )


def _palette(n: int) -> list[str]:
    return list(hue_pal()(n))


def _colour_sequence(value: Any, name: str, *, minimum: int) -> tuple[str, ...]:
    if isinstance(value, (str, bytes)):
        raise HeatmapError(f"{name} 必须是颜色序列，不是单个字符串：{value!r}")
    if isinstance(value, (set, frozenset)):
        raise HeatmapError(f"{name} 不能是 set（顺序不稳定）")
    if isinstance(value, Mapping):
        raise HeatmapError(f"{name} 不能是 dict（离散色标请用水平 → 颜色的 dict）")
    try:
        items = list(value)
    except TypeError as exc:
        raise HeatmapError(f"{name} 必须是颜色序列，收到 {type(value).__name__}") from exc
    palette = tuple(str(item) for item in items)
    if len(palette) < minimum:
        raise HeatmapError(f"{name} 至少需要 {minimum} 个颜色，收到 {len(palette)} 个")
    return palette
