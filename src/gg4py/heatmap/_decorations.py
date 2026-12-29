"""图层期装饰（stage 6 · SIL-1429）：把标准 `Layer` 叠到主热图 / 注释轨道面板上。

装饰**不是**新的图层类型，也不复刻 ComplexHeatmap `decorate_*` 的 draw 后
追加语义：helper 只在组装阶段把用户给的普通图层（`annotate()`、`geom_*()`、
`annotation_raster()` 或自定义 `Geom` 的 `Layer`）按坐标约定改写标准位置美学，
再用既有的 `ggplot + layer` 追加到对应面板上。绘制期闭包（`cell_fun` /
`layer_fun`）不在本期范围。

坐标约定（详见 `docs/notes/heatmap.md` §5.8）：

- ``coords="data"``：主热图本体面板的原生数据坐标（`ggcore.layout.heatmap`
  的 pt 坐标，含切片 gap）；注释轨道沿用 §5.5.4 的独立坐标系（列轨道 x 为
  轴位索引、行轨道 y 为 ``n-1..0``，厚度轴是 ``0..size_pt`` 或数值值域）；
- ``coords="cell"``：主热图 / 轨道都用**输入序单元格编号**——x 是列号
  （0 起、自左向右）、y 是行号（0 起、自上而下）。helper 按主热图的
  `row_order` / `column_order` 与切片坐标把编号映射到面板 pt 坐标，所以
  重排、切分与拼接后装饰仍跟着原来的行列走；
- ``coords="panel"``：面板归一化坐标 ``[0, 1] × [0, 1]``（y 向上），按每个
  面板（切片）自己的 `xlim` / `ylim` 映射；切分后每个选中切片各画一份。

只有标准位置美学（`x` / `y` / `xmin` / `xmax` / `ymin` / `ymax` / `xend` /
`yend`）会被改写；`coords="data"` 原样追加，不改图层。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

import numpy as np

from ggcore.data import Column
from ggcore.layer import Layer, LayerGroup
from ggcore.layout import assemble_table
from ggio.frame import to_column_table

from ._errors import HeatmapError

_X_COORDS = ("x", "xmin", "xmax", "xend")
_Y_COORDS = ("y", "ymin", "ymax", "yend")
_COORDS = ("data", "cell", "panel")
_SPEC_KEYS = frozenset({"layer", "coords", "slices"})
_SLICE_KEYS = frozenset({"row", "column"})
_EPS = 1e-9


@dataclass(frozen=True, slots=True)
class DecorationSpec:
    """一条归一后的装饰：标准图层（或图层组）+ 坐标约定 + 切片选择。"""

    layers: tuple[Any, ...]
    coords: str = "data"
    row_slices: tuple[int, ...] | None = None
    column_slices: tuple[int, ...] | None = None

    def applies(self, *, row_slice: int | None, column_slice: int | None) -> bool:
        if row_slice is not None and self.row_slices is not None:
            if row_slice not in self.row_slices:
                return False
        if column_slice is not None and self.column_slices is not None:
            if column_slice not in self.column_slices:
                return False
        return True


# ---------------------------------------------------------------------------
# 归一化 / 校验
# ---------------------------------------------------------------------------


def normalize_decorations(
    value: Any,
    *,
    owner: str,
    target: str = "heatmap",
    axis: str | None = None,
) -> tuple[DecorationSpec, ...]:
    """把 `ggheatmap(decorations=...)` / `heatmap_annotation(decorations=...)` 归一。

    ``target`` 是 ``"heatmap"`` 或 ``"track"``；``axis`` 是轨道的 ``row`` /
    ``column``（只用于把 ``slices=1`` 这种简写落到对应的轴）。
    """
    if value is None:
        return ()
    specs: list[DecorationSpec] = []
    for item in _flatten_items(value):
        if isinstance(item, DecorationSpec):
            specs.append(item)
        elif isinstance(item, (Layer, LayerGroup)):
            specs.append(DecorationSpec(layers=(item,)))
        elif isinstance(item, Mapping):
            specs.append(_parse_spec(item, owner=owner, target=target, axis=axis))
        else:
            raise HeatmapError(
                f"{owner} 的 decorations 只接受标准 Layer（annotate() / geom_*() / "
                f"annotation_raster() / 自定义 Geom 的 Layer）、选项 dict 或它们的序列，"
                f"收到 {type(item).__name__}"
            )
    return tuple(specs)


def _flatten_items(value: Any) -> list[Any]:
    if isinstance(value, Mapping) or isinstance(value, (Layer, LayerGroup, DecorationSpec)):
        return [value]
    if isinstance(value, (str, bytes)):
        raise HeatmapError(f"decorations 不接受字符串，收到 {value!r}")
    if isinstance(value, Sequence):
        items: list[Any] = []
        for item in value:
            items.extend(_flatten_items(item))
        return items
    return [value]


def _parse_spec(
    spec: Mapping[str, Any],
    *,
    owner: str,
    target: str,
    axis: str | None,
) -> DecorationSpec:
    unknown = set(spec) - _SPEC_KEYS
    if unknown:
        raise HeatmapError(
            f"{owner} 的 decorations 选项不认识："
            + ", ".join(sorted(str(item) for item in unknown))
            + "；可用：layer / coords / slices"
        )
    if "layer" not in spec:
        raise HeatmapError(f"{owner} 的 decorations 选项 dict 必须给 layer=")
    layers = _normalize_layers(spec["layer"], owner=owner)
    coords = spec.get("coords", "data")
    if not isinstance(coords, str) or coords not in _COORDS:
        raise HeatmapError(
            f"{owner} 的 decorations coords 只能是 {' / '.join(_COORDS)}，收到 {coords!r}"
        )
    row_slices, column_slices = _parse_slices(
        spec.get("slices"), owner=owner, target=target, axis=axis
    )
    return DecorationSpec(
        layers=layers,
        coords=coords,
        row_slices=row_slices,
        column_slices=column_slices,
    )


def _normalize_layers(value: Any, *, owner: str) -> tuple[Any, ...]:
    if isinstance(value, (Layer, LayerGroup)):
        return (value,)
    if isinstance(value, (str, bytes, Mapping)):
        raise HeatmapError(f"{owner} 的 decorations['layer'] 必须是 Layer 或 LayerGroup")
    try:
        items = list(value)
    except TypeError as exc:
        raise HeatmapError(
            f"{owner} 的 decorations['layer'] 必须是 Layer 或 LayerGroup，"
            f"收到 {type(value).__name__}"
        ) from exc
    if not items:
        raise HeatmapError(f"{owner} 的 decorations['layer'] 不能为空")
    for item in items:
        if not isinstance(item, (Layer, LayerGroup)):
            raise HeatmapError(
                f"{owner} 的 decorations['layer'] 里只能是 Layer / LayerGroup，"
                f"收到 {type(item).__name__}"
            )
    return tuple(items)


def _parse_slices(
    value: Any,
    *,
    owner: str,
    target: str,
    axis: str | None,
) -> tuple[tuple[int, ...] | None, tuple[int, ...] | None]:
    if value is None:
        return None, None
    if isinstance(value, Mapping):
        unknown = set(value) - _SLICE_KEYS
        if unknown:
            raise HeatmapError(
                f"{owner} 的 decorations slices 只接受 row / column，收到 "
                + ", ".join(sorted(str(item) for item in unknown))
            )
        if target == "track":
            if axis not in _SLICE_KEYS:
                raise HeatmapError(f"{owner} 的轨道 axis 不合法：{axis!r}")
            other = "column" if axis == "row" else "row"
            if other in value and value[other] is not None:
                raise HeatmapError(
                    f"{owner} 的轨道只沿 {axis} 轴切分，decorations slices 不接受 {other}"
                )
        row = _slice_indices(value.get("row"), "row", owner=owner)
        column = _slice_indices(value.get("column"), "column", owner=owner)
        return row, column
    if target != "track":
        raise HeatmapError(
            f"{owner} 的 decorations slices 需要 dict（可给 row / column 的 0 起切片下标）"
        )
    if axis not in _SLICE_KEYS:
        raise HeatmapError(f"{owner} 的轨道 axis 不合法：{axis!r}")
    indices = _slice_indices(value, axis, owner=owner)
    return (indices, None) if axis == "row" else (None, indices)


def _slice_indices(
    value: Any,
    name: str,
    *,
    owner: str,
) -> tuple[int, ...] | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise HeatmapError(f"{owner} 的 decorations slices[{name!r}] 不能是 bool")
    if isinstance(value, (int, np.integer)):
        raw = [int(value)]
    else:
        if isinstance(value, (str, bytes)):
            raise HeatmapError(f"{owner} 的 decorations slices[{name!r}] 不能是字符串")
        try:
            raw = list(value)
        except TypeError as exc:
            raise HeatmapError(
                f"{owner} 的 decorations slices[{name!r}] 必须是整数或整数序列"
            ) from exc
    out: list[int] = []
    for item in raw:
        if isinstance(item, bool) or not isinstance(item, (int, np.integer)):
            raise HeatmapError(
                f"{owner} 的 decorations slices[{name!r}] 只能包含整数，收到 {item!r}"
            )
        number = int(item)
        if number < 0:
            raise HeatmapError(
                f"{owner} 的 decorations slices[{name!r}] 必须是 0 起的切片下标，收到 {number}"
            )
        if number not in out:
            out.append(number)
    return tuple(out)


# ---------------------------------------------------------------------------
# 图层数据改写
# ---------------------------------------------------------------------------


def _map_layer(
    layer: Any,
    *,
    x_mapper: Callable[[str, np.ndarray], np.ndarray],
    y_mapper: Callable[[str, np.ndarray], np.ndarray],
) -> Any:
    if isinstance(layer, LayerGroup):
        return replace(
            layer,
            layers=tuple(
                _map_layer(item, x_mapper=x_mapper, y_mapper=y_mapper) for item in layer.layers
            ),
        )
    if not isinstance(layer, Layer):
        raise HeatmapError(f"decorations 里只能是 Layer / LayerGroup，收到 {type(layer).__name__}")
    if layer.data is None:
        raise HeatmapError(
            "decorations 用 coords='cell' / 'panel' 时图层必须自带数据（data=...）；"
            "没有数据的图层请用 coords='data'"
        )
    table = to_column_table(layer.data)
    columns: dict[str, Any] = {}
    for name in table.names:
        column = table.column(name)
        if name in _X_COORDS:
            columns[name] = _mapped_column(column, name, x_mapper, "x")
        elif name in _Y_COORDS:
            columns[name] = _mapped_column(column, name, y_mapper, "y")
        else:
            columns[name] = column
    return replace(layer, data=assemble_table(columns, nrows=table.nrows))


def _mapped_column(
    column: Column,
    name: str,
    mapper: Callable[[str, np.ndarray], np.ndarray],
    axis: str,
) -> Column:
    if column.kind not in ("float", "int"):
        raise HeatmapError(
            f"decorations 的位置列 {name!r} 必须是数值列才能按 {'/'.join(_COORDS)} 映射坐标，"
            f"收到 {column.kind} 列"
        )
    values = np.asarray(column.values, dtype=np.float64)
    mask = np.asarray(column.na_mask, dtype=bool)
    mapped = np.asarray(mapper(name, values), dtype=np.float64)
    if mapped.shape != values.shape:
        raise HeatmapError(f"decorations 坐标映射后形状不一致：{axis} 列 {name!r}")
    if bool(mask.any()):
        mapped = mapped.copy()
        mapped[mask] = 0.0
    return Column("float", mapped, na_mask=mask)


# ---------------------------------------------------------------------------
# 坐标映射器
# ---------------------------------------------------------------------------


def _identity_mapper(name: str, values: np.ndarray) -> np.ndarray:
    del name
    return np.asarray(values, dtype=np.float64)


def _panel_mapper(limits: tuple[float, float]) -> Callable[[str, np.ndarray], np.ndarray]:
    low, high = float(limits[0]), float(limits[1])

    def mapper(name: str, values: np.ndarray) -> np.ndarray:
        del name
        array = np.asarray(values, dtype=np.float64)
        finite = array[np.isfinite(array)]
        if finite.size and (float(finite.min()) < -_EPS or float(finite.max()) > 1.0 + _EPS):
            raise HeatmapError(
                "decorations 的 coords='panel' 坐标必须在 0..1 归一化区间内，"
                f"收到范围 {float(finite.min())}..{float(finite.max())}"
            )
        return low + array * (high - low)

    return mapper


def _source_axis_geometry(
    order: Sequence[int],
    centres: np.ndarray,
    lows: np.ndarray,
    highs: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """按**输入序**重排几何（`order[显示位] = 源轴位`）。"""
    inv = np.empty(len(order), dtype=np.int64)
    inv[np.asarray(order, dtype=np.int64)] = np.arange(len(order), dtype=np.int64)
    return (
        np.asarray(centres, dtype=np.float64)[inv],
        np.asarray(lows, dtype=np.float64)[inv],
        np.asarray(highs, dtype=np.float64)[inv],
    )


def _cell_mapper(
    centres: np.ndarray,
    lows: np.ndarray,
    highs: np.ndarray,
    *,
    vertical: bool,
    convert_data: Callable[[np.ndarray], np.ndarray] | None = None,
) -> Callable[[str, np.ndarray], np.ndarray]:
    """输入序单元格编号 → 面板 pt 坐标。

    ``y`` 轴编号自上而下增大；水平轴 x 编号自左向右增大。对 ``xmin`` /
    ``ymin`` 用向下的边界（左 / 上沿），对 ``xmax`` / ``ymax`` 用向上的边界
    （右 / 下沿），所以 ``xmin=j-0.5, xmax=j+0.5`` 正好覆盖第 j 格（不含
    格间 gap），而跨界矩形包含中间的完整缝隙。
    """
    centres = np.asarray(centres, dtype=np.float64)
    lows = np.asarray(lows, dtype=np.float64)
    highs = np.asarray(highs, dtype=np.float64)
    if not (len(centres) == len(lows) == len(highs)):
        raise HeatmapError("decorations 的轴几何长度不一致")
    n = len(centres)
    extent = highs - lows

    def mapper(name: str, values: np.ndarray) -> np.ndarray:
        array = np.asarray(values, dtype=np.float64)
        if convert_data is not None:
            array = convert_data(array)
        finite = array[np.isfinite(array)]
        if finite.size and (
            float(finite.min()) < -0.5 - _EPS or float(finite.max()) > n - 0.5 + _EPS
        ):
            raise HeatmapError(
                "decorations 的 coords='cell'（或轨道的 data 坐标）超出轴位范围 "
                f"-0.5..{n - 0.5}，收到 {float(finite.min())}..{float(finite.max())}"
            )
        if name in ("xmin", "ymin"):
            j = np.floor(array + 0.5).astype(np.int64)
        elif name in ("xmax", "ymax"):
            j = np.ceil(array - 0.5).astype(np.int64)
        else:
            j = np.floor(array + 0.5).astype(np.int64)
        j = np.clip(j, 0, n - 1)
        frac = array - j
        if name in ("x", "xend", "y", "yend"):
            if vertical:
                return centres[j] - frac * extent[j]
            return centres[j] + frac * extent[j]
        if vertical:
            return highs[j] - (frac + 0.5) * extent[j]
        return lows[j] + (frac + 0.5) * extent[j]

    return mapper


def _data_to_cell_axis(axis: str, n: int) -> Callable[[np.ndarray], np.ndarray] | None:
    """轨道 `coords="data"` 的轴坐标 → 输入序单元格编号（§5.5.4 约定）。"""
    if axis == "row":
        return lambda values: (n - 1) - np.asarray(values, dtype=np.float64)
    return None


# ---------------------------------------------------------------------------
# 应用：主热图本体
# ---------------------------------------------------------------------------


def apply_body_decorations(
    plot: Any,
    decorations: Sequence[DecorationSpec],
    *,
    row_slice: int,
    column_slice: int,
    row_order: Sequence[int],
    column_order: Sequence[int],
    row_centres: np.ndarray,
    row_lows: np.ndarray,
    row_highs: np.ndarray,
    column_centres: np.ndarray,
    column_lows: np.ndarray,
    column_highs: np.ndarray,
    row_limits: Sequence[tuple[float, float]],
    column_limits: Sequence[tuple[float, float]],
) -> Any:
    """把装饰追加到主热图某个本体切片面板（`_body` 的图层期）。"""
    if not decorations:
        return plot
    row_src = _source_axis_geometry(row_order, row_centres, row_lows, row_highs)
    column_src = _source_axis_geometry(column_order, column_centres, column_lows, column_highs)
    for spec in decorations:
        if not spec.applies(row_slice=row_slice, column_slice=column_slice):
            continue
        if spec.coords == "data":
            for layer in spec.layers:
                plot = plot + layer
            continue
        if spec.coords == "cell":
            x_mapper = _cell_mapper(*column_src, vertical=False)
            y_mapper = _cell_mapper(*row_src, vertical=True)
        else:
            x_mapper = _panel_mapper(column_limits[column_slice])
            y_mapper = _panel_mapper(row_limits[row_slice])
        for layer in spec.layers:
            plot = plot + _map_layer(layer, x_mapper=x_mapper, y_mapper=y_mapper)
    return plot


# ---------------------------------------------------------------------------
# 应用：注释轨道
# ---------------------------------------------------------------------------


def apply_track_decorations(
    plot: Any,
    decorations: Sequence[DecorationSpec],
    *,
    axis: str,
    n: int,
    order: Sequence[int],
    centres: np.ndarray,
    lows: np.ndarray,
    highs: np.ndarray,
    axis_limits: tuple[float, float],
    thickness_limits: tuple[float, float],
    row_slice: int | None,
    column_slice: int | None,
) -> Any:
    """把装饰追加到注释轨道的一个面板（独立 `.plot` 或挂到主热图的轨道格）。"""
    if not decorations:
        return plot
    if n is None or n < 1:
        n = 1
    src = _source_axis_geometry(order, centres, lows, highs)
    cell_axis = _cell_mapper(*src, vertical=axis == "row")
    data_axis = _cell_mapper(
        *src,
        vertical=axis == "row",
        convert_data=_data_to_cell_axis(axis, n),
    )
    data_axis_row = _cell_mapper(
        *src,
        vertical=True,
        convert_data=_data_to_cell_axis("row", n),
    )

    def data_axis_row_native(name: str, values: np.ndarray) -> np.ndarray:
        # 行轨道的 data 坐标是 y 向上（§5.5.4）；ymin 是几何下沿（对应更大的
        # 自上而下编号），ymax 是几何上沿，因此按编号空间的上一半边界规则取反。
        swapped = {"ymin": "ymax", "ymax": "ymin"}.get(name, name)
        return data_axis_row(swapped, values)

    x_identity = _identity_mapper
    y_identity = _identity_mapper
    x_panel = _panel_mapper(axis_limits if axis == "column" else thickness_limits)
    y_panel = _panel_mapper(thickness_limits if axis == "column" else axis_limits)
    for spec in decorations:
        if not spec.applies(row_slice=row_slice, column_slice=column_slice):
            continue
        for layer in spec.layers:
            if spec.coords == "data":
                if axis == "column":
                    x_mapper, y_mapper = data_axis, y_identity
                else:
                    x_mapper, y_mapper = x_identity, data_axis_row_native
            elif spec.coords == "cell":
                if axis == "column":
                    x_mapper, y_mapper = cell_axis, y_identity
                else:
                    x_mapper, y_mapper = x_identity, cell_axis
            else:
                x_mapper, y_mapper = x_panel, y_panel
            mapped = _map_layer(layer, x_mapper=x_mapper, y_mapper=y_mapper)
            plot = plot + mapped
    return plot
