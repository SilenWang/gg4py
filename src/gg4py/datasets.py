"""`gg4py.datasets` — `ggio.datasets` 的顶层再导出。

    from gg4py.datasets import list_datasets, load_dataset

    mpg = load_dataset("mpg")
    sales = load_dataset("https://example.com/sales.csv")

实现、错误族与 manifest 口径都在 `ggio.datasets`；这里只做转发，保证顶层
和内部包拿到的是同一批对象（`tests/test_datasets.py` 守着）。
"""

from __future__ import annotations

from ggio.datasets import (
    DEFAULT_MAX_BYTES,
    DEFAULT_TIMEOUT,
    DatasetChecksumError,
    DatasetError,
    DatasetFormatError,
    DatasetHTTPError,
    DatasetInfo,
    DatasetManifestError,
    DatasetNetworkError,
    DatasetNotFoundError,
    DatasetTimeoutError,
    DatasetTooLargeError,
    get_base_url,
    list_datasets,
    load_dataset,
    set_base_url,
)

__all__ = [
    "DEFAULT_MAX_BYTES",
    "DEFAULT_TIMEOUT",
    "DatasetChecksumError",
    "DatasetError",
    "DatasetFormatError",
    "DatasetHTTPError",
    "DatasetInfo",
    "DatasetManifestError",
    "DatasetNetworkError",
    "DatasetNotFoundError",
    "DatasetTimeoutError",
    "DatasetTooLargeError",
    "get_base_url",
    "list_datasets",
    "load_dataset",
    "set_base_url",
]
