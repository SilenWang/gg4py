"""矩阵输入 → 连续 / 离散两种内部表示（stage 2 单热图）。

输入形态与 `ggio.frame` 一致：`numpy.ndarray` / dict of arrays / pandas.DataFrame /
pyarrow.Table / `ColumnTable`。这里**只做数据准备**，不画图、不聚类：

- 连续矩阵落成 `float64`（NA 用 NaN 表示），原样交给
  :func:`ggcore.layout.heatmap.heatmap_layout`；
- 离散矩阵按「水平顺序」编码成 `0..K-1` 的 float 码（NA 用 NaN），并保留
  ``levels`` 供 `scale_fill_manual()` 使用；
- ``subset`` / 显式 ``order`` 也在这里解析成索引，后续坐标仍由
  `ggcore.layout.heatmap` 给出。

离散水平的默认顺序与 R ``factor()`` 一致：字符串按字典序、数值按数值序；
显式颜色映射（dict）的顺序优先（见 :mod:`gg4py.heatmap._scales`）。
"""

from __future__ import annotations

import math
import numbers
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from ggcore.data import ColumnTable

from ._errors import HeatmapError

__all__ = [
    "MatrixInput",
    "apply_subset",
    "coerce_input",
    "resolve_order",
    "select_indices",
]

#: pandas / arrow 的缺失哨兵按类型名认，不为此 import 可选依赖。
_NA_TYPE_NAMES = frozenset({"NAType", "NaTType"})
#: `ColumnTable` 里按连续数值处理的列类型（与 `ggcore.data._NUMERIC` 同口径）。
_NUMERIC_COLUMN_KINDS = frozenset({"float", "int", "datetime", "date", "timedelta"})


@dataclass(frozen=True, slots=True)
class MatrixInput:
    """一次热图的矩阵输入（可能已被 ``subset`` 过滤 / 重排）。

    Attributes
    ----------
    values:
        ``(nrow, ncol)`` 的 float64 矩阵。连续输入是原始值；离散输入是水平码
        （0-based，NA 为 NaN）。
    row_labels, column_labels:
        与 ``values`` 的行 / 列一一对应的字符串标签。
    numeric:
        是否连续输入。
    levels:
        离散输入的水平名（按显示顺序）；连续输入为 ``None``。
    """

    values: np.ndarray
    row_labels: tuple[str, ...]
    column_labels: tuple[str, ...]
    numeric: bool
    levels: tuple[str, ...] | None

    @property
    def nrow(self) -> int:
        return int(self.values.shape[0])

    @property
    def ncol(self) -> int:
        return int(self.values.shape[1])

    @property
    def shape(self) -> tuple[int, int]:
        return (self.nrow, self.ncol)


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------


def coerce_input(data: Any) -> MatrixInput:
    """把受支持的输入形态归一成 :class:`MatrixInput`。"""
    values, row_labels, column_labels, force_discrete = _extract(data)
    matrix = np.asarray(values)
    if matrix.ndim != 2:
        raise HeatmapError(f"热图输入必须是二维矩阵，实际 ndim = {matrix.ndim}")
    nrow, ncol = int(matrix.shape[0]), int(matrix.shape[1])
    if nrow < 1 or ncol < 1:
        raise HeatmapError(f"热图矩阵至少要有一行一列，实际 {matrix.shape}")
    numeric, encoded, levels = _encode(matrix, force_discrete=force_discrete)
    return MatrixInput(
        values=encoded,
        row_labels=tuple(row_labels),
        column_labels=tuple(column_labels),
        numeric=numeric,
        levels=levels,
    )


# ---------------------------------------------------------------------------
# 输入形态
# ---------------------------------------------------------------------------


def _extract(data: Any) -> tuple[Any, list[str], list[str], bool]:
    """返回 ``(矩阵, 行标签, 列标签, force_discrete)``。

    ``force_discrete`` 用于已经在列语义上确定离散的输入（例如 `ColumnTable`
    含 bool / str / categorical 列、dict 含 bool 列），防止后面的数值探测把
    bool 或数字样字符串误升成连续值。
    """
    if isinstance(data, ColumnTable):
        return _extract_column_table(data)

    if isinstance(data, np.ndarray):
        matrix = data
        row_labels = _default_labels(int(matrix.shape[0])) if matrix.ndim == 2 else []
        column_labels = _default_labels(int(matrix.shape[1])) if matrix.ndim == 2 else []
        return matrix, row_labels, column_labels, False

    if isinstance(data, Mapping):
        return _extract_mapping(data)

    module = type(data).__module__.split(".")[0]
    if module == "pandas":
        return _extract_pandas(data)
    if module == "pyarrow":
        return _extract_arrow(data)

    # 其余 array-like（例如 list of lists）按 numpy 处理；失败时给支持清单。
    try:
        matrix = np.asarray(data)
    except Exception as exc:  # pragma: no cover - 取决于第三方对象的 __array__
        raise TypeError(
            f"不认识的输入类型 {type(data).__module__}.{type(data).__qualname__}；"
            "支持 numpy 二维数组 / dict of arrays / pandas.DataFrame / "
            "pyarrow.Table / ColumnTable"
        ) from exc
    if matrix.ndim != 2:
        raise HeatmapError(
            f"不认识的输入类型 {type(data).__module__}.{type(data).__qualname__}；"
            "支持 numpy 二维数组 / dict of arrays / pandas.DataFrame / "
            "pyarrow.Table / ColumnTable"
        )
    return (
        matrix,
        _default_labels(matrix.shape[0]),
        _default_labels(matrix.shape[1]),
        False,
    )


def _extract_column_table(table: ColumnTable) -> tuple[Any, list[str], list[str], bool]:
    """`ggio.frame.from_dict()` / `to_column_table()` 的产物 → 矩阵。

    全部列都是数值族（float / int / datetime / date / timedelta）时保持连续；
    混有 bool / str / categorical 时按离散处理，NA 通过 `None` 保留。
    categorical 按 levels 还原成标签（与 str 列同一路），bool / 数值列同样
    转成可比较的标签值。
    """
    names = list(table.names)
    columns = table.columns()
    if not names:
        raise HeatmapError("ColumnTable 至少需要一列")
    if table.nrows < 1:
        raise HeatmapError(f"ColumnTable 至少需要一行，实际 nrows = {table.nrows}")
    numeric_columns = all(column.kind in _NUMERIC_COLUMN_KINDS for column in columns)
    if numeric_columns:
        arrays: list[np.ndarray] = []
        for column in columns:
            values = np.asarray(column.values, dtype=np.float64).copy()
            if column.na_mask is not None:
                values[np.asarray(column.na_mask, dtype=bool)] = np.nan
            arrays.append(values)
        matrix = np.column_stack(arrays)
    else:
        arrays = [_column_table_values(column) for column in columns]
        matrix = np.column_stack(arrays).astype(object)
    return matrix, _default_labels(table.nrows), names, not numeric_columns


def _column_table_values(column: Any) -> np.ndarray:
    kind = column.kind
    size = int(column.values.shape[0])
    out = np.empty(size, dtype=object)
    mask = (
        np.zeros(size, dtype=bool)
        if column.na_mask is None
        else np.asarray(column.na_mask, dtype=bool)
    )
    if kind == "categorical":
        levels = column.levels
        codes = np.asarray(column.values, dtype=np.int64)
        for index in range(size):
            out[index] = None if mask[index] else str(levels[int(codes[index])])
        return out
    if kind == "str":
        values = np.asarray(column.values, dtype=str)
        for index in range(size):
            out[index] = None if mask[index] else str(values[index])
        return out
    if kind == "bool":
        values = np.asarray(column.values, dtype=bool)
        for index in range(size):
            out[index] = None if mask[index] else bool(values[index])
        return out
    values = np.asarray(column.values, dtype=np.float64)
    for index in range(size):
        out[index] = None if mask[index] else float(values[index])
    return out


def _extract_mapping(data: Mapping[Any, Any]) -> tuple[Any, list[str], list[str], bool]:
    columns: list[np.ndarray] = []
    names: list[str] = []
    nrow: int | None = None
    for name, values in data.items():
        if not isinstance(name, str):
            raise HeatmapError(f"dict of arrays 的列名必须是 str，收到 {name!r}")
        array = np.asarray(values)
        if array.ndim != 1:
            raise HeatmapError(f"列 {name!r} 必须是一维数组，实际 {array.shape}")
        if nrow is None:
            nrow = int(array.shape[0])
        elif int(array.shape[0]) != nrow:
            raise HeatmapError(f"列 {name!r} 有 {array.shape[0]} 个值，前面的列有 {nrow} 个")
        names.append(name)
        columns.append(array)
    if not columns:
        raise HeatmapError("dict of arrays 至少需要一列")
    assert nrow is not None
    has_bool = any(array.dtype.kind == "b" for array in columns)
    if has_bool and len(columns) > 1 and any(array.dtype.kind != "b" for array in columns):
        # 避免 `column_stack` 把 bool 与数值提升成 float64 后丢掉离散语义。
        matrix = np.empty((nrow, len(columns)), dtype=object)
        for position, array in enumerate(columns):
            matrix[:, position] = array.tolist()
    else:
        matrix = np.column_stack(columns) if len(columns) > 1 else columns[0].reshape(-1, 1)
    return matrix, _default_labels(nrow), names, has_bool


def _extract_pandas(frame: Any) -> tuple[Any, list[str], list[str], bool]:
    if not hasattr(frame, "to_numpy"):
        raise HeatmapError(f"pandas 输入必须是 DataFrame，收到 {type(frame).__name__}")
    matrix = frame.to_numpy()
    row_labels = [str(value) for value in getattr(frame, "index", range(matrix.shape[0]))]
    column_labels = [str(value) for value in getattr(frame, "columns", range(matrix.shape[1]))]
    if len(row_labels) != matrix.shape[0] or len(column_labels) != matrix.shape[1]:
        raise HeatmapError("pandas.DataFrame 的 index / columns 长度与矩阵形状不一致")
    return matrix, row_labels, column_labels, False


def _extract_arrow(table: Any) -> tuple[Any, list[str], list[str], bool]:
    try:
        names = list(table.column_names)
        columns: list[np.ndarray] = []
        for name in names:
            column = table.column(name)
            if hasattr(column, "combine_chunks"):
                column = column.combine_chunks()
            columns.append(np.asarray(column.to_numpy(zero_copy_only=False)))
        nrow = int(table.num_rows)
    except Exception as exc:
        raise HeatmapError("pyarrow 输入必须是 Table / RecordBatch（列可取 to_numpy）") from exc
    if columns:
        has_bool = any(array.dtype.kind == "b" for array in columns)
        if has_bool and len(columns) > 1 and any(array.dtype.kind != "b" for array in columns):
            matrix = np.empty((nrow, len(columns)), dtype=object)
            for position, array in enumerate(columns):
                matrix[:, position] = array.tolist()
        else:
            matrix = np.column_stack(columns)
    else:
        has_bool = False
        matrix = np.empty((nrow, 0), dtype=np.float64)
    return matrix, _default_labels(nrow), names, has_bool


def _default_labels(n: int) -> list[str]:
    """与 `pheatmap` 一致：没有名字时用 1..n。"""
    return [str(index + 1) for index in range(n)]


# ---------------------------------------------------------------------------
# 连续 / 离散编码
# ---------------------------------------------------------------------------


def _encode(
    matrix: np.ndarray, *, force_discrete: bool = False
) -> tuple[bool, np.ndarray, tuple[str, ...] | None]:
    if force_discrete:
        return _encode_discrete(matrix)
    if matrix.dtype.kind in "iuf":
        values = np.asarray(matrix, dtype=np.float64)
        return True, values, None
    if matrix.dtype.kind == "b":
        return _encode_discrete(matrix)
    # object / 字符串：先试连续（pandas nullable Int64 这类会走到这里）。
    numeric = _try_float_matrix(matrix)
    if numeric is not None:
        return True, numeric, None
    return _encode_discrete(matrix)


def _try_float_matrix(matrix: np.ndarray) -> np.ndarray | None:
    out = np.empty(matrix.size, dtype=np.float64)
    for index, value in enumerate(matrix.ravel().tolist()):
        if _is_missing(value):
            out[index] = math.nan
            continue
        if isinstance(value, (bool, np.bool_)):
            # bool 在 Python 里是 int 子类；这里必须挡住，否则 bool 列会被
            # `float(True)` 误当成 1.0 / 0.0 走连续色标。
            return None
        try:
            out[index] = float(value)
        except (TypeError, ValueError):
            return None
    return out.reshape(matrix.shape)


def _encode_discrete(matrix: np.ndarray) -> tuple[bool, np.ndarray, tuple[str, ...]]:
    flat = matrix.ravel().tolist()
    present = [value for value in flat if not _is_missing(value)]
    numeric_levels = bool(present) and all(
        isinstance(value, numbers.Number)
        and not isinstance(value, bool)
        and not isinstance(value, complex)
        for value in present
    )
    labels: list[str] = []
    seen: set[str] = set()
    for value in present:
        label = _level_label(value)
        if label not in seen:
            seen.add(label)
            labels.append(label)
    if numeric_levels:
        labels.sort(key=_numeric_sort_key)
    else:
        labels.sort()
    index = {label: position for position, label in enumerate(labels)}
    codes = np.full(len(flat), np.nan, dtype=np.float64)
    for position, value in enumerate(flat):
        if _is_missing(value):
            continue
        codes[position] = index[_level_label(value)]
    return False, codes.reshape(matrix.shape), tuple(labels)


def _level_label(value: Any) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _numeric_sort_key(label: str) -> tuple[int, float]:
    try:
        return (0, float(label))
    except ValueError:  # pragma: no cover - numeric_levels 已保证可转
        return (1, 0.0)


def _is_missing(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, float):
        return math.isnan(value)
    if type(value).__name__ in _NA_TYPE_NAMES:
        return True
    if isinstance(value, np.floating) and math.isnan(float(value)):
        return True
    return False


# ---------------------------------------------------------------------------
# subset / order
# ---------------------------------------------------------------------------


def apply_subset(source: MatrixInput, subset: Any) -> MatrixInput:
    """按 ``{"rows": ..., "columns": ...}`` 过滤 / 重排矩阵与标签。"""
    if subset is None:
        return source
    if not isinstance(subset, Mapping):
        raise HeatmapError(
            "subset 必须是 dict，键为 'rows' / 'columns'，值为标签 / 索引 / 布尔掩码 / slice"
        )
    unknown = set(subset) - {"rows", "columns"}
    if unknown:
        raise HeatmapError(f"subset 不认识这些键：{sorted(str(name) for name in unknown)}")
    rows = select_indices(
        subset.get("rows"),
        source.nrow,
        source.row_labels,
        "rows",
    )
    columns = select_indices(
        subset.get("columns"),
        source.ncol,
        source.column_labels,
        "columns",
    )
    values = source.values[np.ix_(rows, columns)]
    return MatrixInput(
        values=values,
        row_labels=tuple(source.row_labels[index] for index in rows),
        column_labels=tuple(source.column_labels[index] for index in columns),
        numeric=source.numeric,
        levels=source.levels,
    )


def select_indices(selector: Any, n: int, labels: Sequence[str], axis: str) -> np.ndarray:
    """把选择器（标签 / 索引 / 布尔掩码 / slice）解析成 0-based 索引数组。"""
    if selector is None:
        return np.arange(n, dtype=np.int64)
    if isinstance(selector, slice):
        indices = np.arange(n, dtype=np.int64)[selector]
        return _check_selection(indices, n, axis)
    if isinstance(selector, (str, bytes)):
        raise HeatmapError(f"subset[{axis!r}] 不能是单个字符串；用列表给多个标签")
    if isinstance(selector, (bool, np.bool_)):
        raise HeatmapError(f"subset[{axis!r}] 不能是单个布尔值")
    if isinstance(selector, (int, np.integer)):
        return _check_selection(_indices([int(selector)], n, axis), n, axis)
    array = np.asarray(selector)
    if array.ndim != 1:
        raise HeatmapError(f"subset[{axis!r}] 必须是一维的，实际 {array.shape}")
    if array.dtype.kind == "b":
        if array.size != n:
            raise HeatmapError(f"subset[{axis!r}] 的布尔掩码有 {array.size} 个，应是 {n} 个")
        return np.flatnonzero(array).astype(np.int64)
    if array.dtype.kind in "iu":
        return _check_selection(_indices([int(value) for value in array], n, axis), n, axis)
    wanted = [str(value) for value in array]
    lookup = _label_lookup(labels, axis)
    missing = [label for label in wanted if label not in lookup]
    if missing:
        raise HeatmapError(
            f"subset[{axis!r}] 里有不存在的标签：{missing[:5]}（共 {len(missing)} 个）"
        )
    return _check_selection(
        np.asarray([lookup[label] for label in wanted], dtype=np.int64), n, axis
    )


def _indices(values: Sequence[int], n: int, axis: str) -> np.ndarray:
    out: list[int] = []
    for value in values:
        index = value + n if value < 0 else value
        if not 0 <= index < n:
            raise HeatmapError(f"subset[{axis!r}] 的索引 {value} 越界（共 {n} 个）")
        out.append(index)
    return np.asarray(out, dtype=np.int64)


def _check_selection(indices: np.ndarray, n: int, axis: str) -> np.ndarray:
    if indices.size == 0:
        raise HeatmapError(f"subset[{axis!r}] 不能得到空集")
    if np.unique(indices).size != indices.size:
        raise HeatmapError(f"subset[{axis!r}] 里有重复索引")
    return indices.astype(np.int64)


def _label_lookup(labels: Sequence[str], axis: str) -> dict[str, int]:
    lookup: dict[str, int] = {}
    for index, label in enumerate(labels):
        if label in lookup:
            raise HeatmapError(f"{axis} 标签 {label!r} 重复；按标签 subset / order 需要唯一标签")
        lookup[label] = index
    return lookup


def resolve_order(order: Any, labels: Sequence[str], axis: str) -> tuple[int, ...] | None:
    """把调用方给的显式顺序解析成 0-based 索引（必须是一个完整排列）。"""
    if order is None:
        return None
    n = len(labels)
    if isinstance(order, (str, bytes)) or isinstance(order, (int, np.integer)):
        raise HeatmapError(f"{axis}_order 必须是完整的索引 / 标签序列，不能是单个值")
    array = np.asarray(order)
    if array.ndim != 1:
        raise HeatmapError(f"{axis}_order 必须是一维的，实际 {array.shape}")
    if array.dtype.kind in "iu":
        resolved = _indices([int(value) for value in array], n, f"{axis}_order")
    else:
        lookup = _label_lookup(labels, f"{axis}_order")
        wanted = [str(value) for value in array]
        missing = [label for label in wanted if label not in lookup]
        if missing:
            raise HeatmapError(
                f"{axis}_order 里有不存在的标签：{missing[:5]}（共 {len(missing)} 个）"
            )
        resolved = np.asarray([lookup[label] for label in wanted], dtype=np.int64)
    if resolved.size != n or np.unique(resolved).size != n:
        raise HeatmapError(
            f"{axis}_order 必须是 {n} 个不重复的索引 / 标签（完整排列），收到 {resolved.size} 个"
        )
    return tuple(int(value) for value in resolved)
