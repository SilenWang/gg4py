"""`ggio.datasets` — 内置数据集与远程 URL 的统一入口。

同一份绘图脚本要在 CPython（桌面 / 服务端）与浏览器（Pyodide）里都能跑，并且
**不把 `fetch` / `urllib` 泄漏进脚本**。所以这里只有一个同步入口：

    from gg4py.datasets import load_dataset

    mpg = load_dataset("mpg")                       # 内置：按 manifest 名查找
    sales = load_dataset("https://example.com/x.csv")  # 远程：下载后解析
    tsv = load_dataset("https://example.com/x.tsv")  # 扩展名 / format 决定分隔符

`load_dataset()` 的 `ref` 以 ``http://`` / ``https://`` 开头时按远程 URL 处理，
否则按内置 manifest 名查找。返回的是 `ggcore.data.ColumnTable`，可以直接喂给
`ggplot`。CSV / TSV 的解析复用 `ggio.csv.read_csv()`，所以类型推断、缺失值、
离散 levels 与其它数据入口完全一致，不需要 pandas。

内置 manifest
-------------

manifest 是包内 JSON，按 ``name → {file | url, sha256, format, license, size}``
描述数据集；读取顺序为 ``ggio/datasets/manifest.json``，其次
``ggio/datasets/data/manifest.json``。数据文件放在
``ggio/datasets/data/<file>``，用 `importlib.resources` 读取（wheel / sdist /
zip 导入都成立）。

- 只有 ``file``：只读包内资源；文件不存在直接报错。
- 只有 ``url``：每次按 URL 拉取。
- 两者都有：优先读包内文件（本地 / 浏览器小数据集离线可用）；文件不在包里
  （例如浏览器首屏包被排除的大数据集）时回退到 ``url``。

`list_datasets()` 返回 `DatasetInfo` 列表（含 ``file`` / ``url`` / ``sha256`` /
``license`` / ``size`` 等元信息），按名称排序。

运行时网络分派
--------------

- CPython：标准库 `urllib.request`，带 ``timeout`` 与 ``max_bytes`` 上限。
- Pyodide（``sys.platform == "emscripten"``）：同步 `pyodide.http.pyxhr`。
  只在真正下载时导入，CPython 下不会碰 `pyodide`；反之浏览器下不会走
  `urllib.request`。同步 XHR 无法设置超时，Pyodide 侧的超时由浏览器 / Worker
  决定，``timeout=`` 仅用于校验与错误信息。

错误
----

所有失败都抛 `DatasetError` 的具体子类，文案里带 URL / 名称与原因：

- `DatasetNotFoundError`：名字不在 manifest、或包内文件缺失且没有回退 URL；
- `DatasetHTTPError`：HTTP 状态码不是 2xx（404 / 500 等）；
- `DatasetTimeoutError`：超时；
- `DatasetNetworkError`：连接失败 / 被 CORS 拦截等网络错误；
- `DatasetTooLargeError`：超过 ``max_bytes``；
- `DatasetFormatError`：不是 UTF-8 文本 / 不是 CSV-TSV（HTML、JSON、空表头等）；
- `DatasetChecksumError`：``sha256`` 校验不通过；
- `DatasetManifestError`：manifest 本身格式错误。

安全与确定性
------------

远程数据可能被更新或删除。需要可复现时给 ``sha256=``（也支持 ``sha256:`` 前缀），
或者把摘要写进 manifest 的 ``sha256``；下载后先校验摘要再解析。URL 只支持
``http(s)://``，不读本地路径，也不跟随 ``file://`` / ``ftp://``。
"""

from __future__ import annotations

import hashlib
import json
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from importlib import resources
from typing import Any

from ggio.csv import read_csv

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
    "list_datasets",
    "load_dataset",
]

#: 网络请求的默认超时（秒）；Pyodide 侧仅用于校验 / 错误信息。
DEFAULT_TIMEOUT = 30.0

#: 单次加载允许的最大字节数。超过即报错，不把整段内容读进内存后再判断。
DEFAULT_MAX_BYTES = 32 * 1024 * 1024

#: manifest 的查找顺序（相对 `ggio/datasets/`）。
_MANIFEST_FILES = ("manifest.json", "data/manifest.json")

#: manifest 里允许的 ``format``。
_ALLOWED_FORMATS = ("csv", "tsv")

#: 分块读取网络响应的块大小。
_CHUNK_SIZE = 64 * 1024

#: 明确不是 CSV / TSV 的 Content-Type。``text/plain`` / ``application/octet-stream``
#: 仍放行：很多静态站点会把 .csv 标成它们。
_NON_CSV_CONTENT_TYPES = frozenset(
    {
        "application/gzip",
        "application/javascript",
        "application/json",
        "application/pdf",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/x-gzip",
        "application/x-httpd-php",
        "application/xhtml+xml",
        "application/xml",
        "application/zip",
        "text/html",
        "text/javascript",
        "text/xml",
    }
)

#: 测试注入点：非 None 时完全替代包内 manifest（见 `tests/test_datasets.py`）。
_MANIFEST_OVERRIDE: Mapping[str, Mapping[str, Any]] | None = None


# ---------------------------------------------------------------------------
# 错误族
# ---------------------------------------------------------------------------


class DatasetError(Exception):
    """`ggio.datasets` 的基类错误。"""


class DatasetNotFoundError(DatasetError):
    """名字不在 manifest，或包内文件缺失且没有可回退的 URL。"""


class DatasetHTTPError(DatasetError):
    """HTTP 状态码不是 2xx。"""

    def __init__(self, url: str, status: int, reason: str = "") -> None:
        self.url = url
        self.status = status
        self.reason = reason
        detail = f"{url}: HTTP {status}"
        if reason:
            detail = f"{detail} {reason}"
        super().__init__(f"下载数据集失败：{detail}")


class DatasetTimeoutError(DatasetError):
    """网络请求超时。"""


class DatasetNetworkError(DatasetError):
    """连接失败 / 被 CORS 拦截等网络层错误。"""


class DatasetTooLargeError(DatasetError):
    """内容超过 ``max_bytes`` 上限。"""


class DatasetFormatError(DatasetError):
    """内容不是可解析的 UTF-8 CSV / TSV。"""


class DatasetChecksumError(DatasetError):
    """``sha256`` 校验不通过。"""


class DatasetManifestError(DatasetError):
    """manifest 本身格式错误。"""


# ---------------------------------------------------------------------------
# manifest 元信息
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DatasetInfo:
    """manifest 里一条内置数据集的元信息。

    ``file`` / ``url`` 至少有一个；两者都有时先读包内文件、缺失再回退 URL。
    """

    name: str
    file: str | None = None
    url: str | None = None
    format: str | None = None
    sha256: str | None = None
    license: str | None = None
    size: int | None = None

    @property
    def source(self) -> str:
        """``file`` / ``url`` / ``file+url`` 三种来源标记。"""
        if self.file and self.url:
            return "file+url"
        return "file" if self.file else "url"


# ---------------------------------------------------------------------------
# 公开入口
# ---------------------------------------------------------------------------


def load_dataset(
    ref: str,
    *,
    delimiter: str | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    max_bytes: int = DEFAULT_MAX_BYTES,
    sha256: str | None = None,
) -> Any:
    """加载内置数据集（``ref`` = 名称）或远程 CSV / TSV（``ref`` = URL）。

    参数
    ----
    ref:
        以 ``http://`` / ``https://`` 开头的远程 URL；其余按内置 manifest 名查找。
    delimiter:
        分隔符。``None`` 时按 manifest ``format`` / URL 扩展名推断：``.tsv`` →
        ``"\\t"``，其余 ``","``；显式传入则优先。
    timeout:
        网络超时（秒）。CPython 直接传给 `urllib.request.urlopen`；Pyodide 的
        同步 XHR 不能设置超时（仅用于校验与错误信息）。
    max_bytes:
        允许的最大字节数；下载 / 读取过程中超限立即报错。
    sha256:
        可选的预期摘要（64 位十六进制，可带 ``sha256:`` 前缀）。远程内容寻址
        场景用它钉版本；manifest 里也有 ``sha256`` 时两者必须一致。

    返回
    ----
    `ggcore.data.ColumnTable`
    """
    _validate_arguments(ref, delimiter=delimiter, timeout=timeout, max_bytes=max_bytes)

    if _is_remote(ref):
        return _load_remote(
            ref,
            delimiter=delimiter,
            timeout=timeout,
            max_bytes=max_bytes,
            sha256=sha256,
        )
    if "://" in ref:
        scheme = ref.split("://", 1)[0]
        raise DatasetError(
            f"不支持的 URL 协议 {scheme!r}：只支持 http:// 与 https://；"
            "本地文件请用 ggio.csv.read_csv(path)"
        )
    return _load_builtin(
        ref,
        delimiter=delimiter,
        timeout=timeout,
        max_bytes=max_bytes,
        sha256=sha256,
    )


def list_datasets() -> list[DatasetInfo]:
    """列出全部内置数据集（含远程条目的元信息），按名称排序。

    本阶段（SIL-1357）只提供读取 manifest 的接口；内置资产与 manifest 内容由
    stage 2（SIL-1358）落地。manifest 缺失时返回空列表。
    """
    entries = _read_manifest()
    return [entries[name] for name in sorted(entries)]


# ---------------------------------------------------------------------------
# 参数 / manifest 校验
# ---------------------------------------------------------------------------


def _validate_arguments(
    ref: Any,
    *,
    delimiter: str | None,
    timeout: float,
    max_bytes: int,
) -> None:
    if not isinstance(ref, str) or not ref.strip():
        raise ValueError("数据集引用必须是非空字符串（内置名或 http(s) URL）")
    if delimiter is not None and (not isinstance(delimiter, str) or len(delimiter) != 1):
        raise ValueError(f"delimiter 必须是单个字符，收到 {delimiter!r}")
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not timeout > 0:
        raise ValueError(f"timeout 必须是正数（秒），收到 {timeout!r}")
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes <= 0:
        raise ValueError(f"max_bytes 必须是正整数，收到 {max_bytes!r}")


def _read_manifest() -> dict[str, DatasetInfo]:
    """读当前生效的 manifest（测试可注入 `_MANIFEST_OVERRIDE`）。"""
    if _MANIFEST_OVERRIDE is not None:
        return _normalise_manifest(_MANIFEST_OVERRIDE)
    root = _resource_root()
    for relative in _MANIFEST_FILES:
        node = root.joinpath(*relative.split("/"))
        try:
            if not node.is_file():
                continue
            text = node.read_text(encoding="utf-8")
        except OSError as exc:
            raise DatasetManifestError(f"读取 manifest {relative} 失败：{exc}") from exc
        try:
            raw = json.loads(text)
        except ValueError as exc:
            raise DatasetManifestError(f"manifest {relative} 不是合法 JSON：{exc}") from exc
        return _normalise_manifest(raw)
    # stage 1 还没有内置资产；stage 2 会放 manifest 与数据文件。
    return {}


def _normalise_manifest(raw: Any) -> dict[str, DatasetInfo]:
    if not isinstance(raw, Mapping):
        raise DatasetManifestError(f"manifest 必须是对象（name → 条目），收到 {type(raw).__name__}")
    entries: Mapping[Any, Any] = raw
    wrapped = raw.get("datasets")
    if isinstance(wrapped, Mapping):
        entries = wrapped

    out: dict[str, DatasetInfo] = {}
    for name, entry in entries.items():
        if not isinstance(name, str) or not name.strip():
            raise DatasetManifestError(f"manifest 的数据集名必须是非空字符串：{name!r}")
        if not isinstance(entry, Mapping):
            raise DatasetManifestError(
                f"manifest 条目 {name!r} 必须是对象，收到 {type(entry).__name__}"
            )
        file = _optional_string(entry, "file", name)
        url = _optional_string(entry, "url", name)
        if file is None and url is None:
            raise DatasetManifestError(f"manifest 条目 {name!r} 必须至少有 file 或 url")
        if file is not None:
            _validate_relative_path(file, name)
        if url is not None and not _is_remote(url):
            raise DatasetManifestError(
                f"manifest 条目 {name!r} 的 url 必须是 http:// 或 https://：{url!r}"
            )
        fmt = entry.get("format")
        if fmt is not None and fmt not in _ALLOWED_FORMATS:
            raise DatasetManifestError(
                f"manifest 条目 {name!r} 的 format 只能是 {' / '.join(_ALLOWED_FORMATS)}，"
                f"收到 {fmt!r}"
            )
        digest = entry.get("sha256")
        if digest is not None:
            try:
                digest = _parse_sha256(digest, context=f"manifest 条目 {name!r}")
            except ValueError as exc:
                raise DatasetManifestError(str(exc)) from exc
        size = entry.get("size")
        if size is not None and (isinstance(size, bool) or not isinstance(size, int) or size < 0):
            raise DatasetManifestError(
                f"manifest 条目 {name!r} 的 size 必须是非负整数，收到 {size!r}"
            )
        license_name = entry.get("license")
        if license_name is not None and not isinstance(license_name, str):
            raise DatasetManifestError(
                f"manifest 条目 {name!r} 的 license 必须是字符串，收到 {license_name!r}"
            )
        out[name] = DatasetInfo(
            name=name,
            file=file,
            url=url,
            format=fmt,
            sha256=digest,
            license=license_name,
            size=size,
        )
    return out


def _optional_string(entry: Mapping[str, Any], key: str, name: str) -> str | None:
    value = entry.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise DatasetManifestError(
            f"manifest 条目 {name!r} 的 {key} 必须是非空字符串，收到 {value!r}"
        )
    return value


def _validate_relative_path(file: str, name: str) -> None:
    parts = file.split("/")
    if file.startswith("/") or any(part in ("", ".", "..") for part in parts):
        raise DatasetManifestError(
            f"manifest 条目 {name!r} 的 file 必须是 data/ 下的相对路径，收到 {file!r}"
        )


def _parse_sha256(value: Any, *, context: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{context} 的 sha256 必须是字符串，收到 {value!r}")
    digest = value.strip().lower()
    if digest.startswith("sha256:"):
        digest = digest[len("sha256:") :]
    if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
        raise ValueError(f"{context} 的 sha256 必须是 64 位十六进制：{value!r}")
    return digest


# ---------------------------------------------------------------------------
# 内置 / 远程加载
# ---------------------------------------------------------------------------


def _load_builtin(
    name: str,
    *,
    delimiter: str | None,
    timeout: float,
    max_bytes: int,
    sha256: str | None,
) -> Any:
    entries = _read_manifest()
    info = entries.get(name)
    if info is None:
        available = ", ".join(sorted(entries)) if entries else "（当前没有内置数据集的 manifest）"
        raise DatasetNotFoundError(
            f"未知的内置数据集 {name!r}；可用的内置名：{available}。"
            "远程数据请传 http:// 或 https:// 开头的 URL"
        )

    label = f"内置数据集 {name!r}"
    expected = _expected_sha256(sha256, info.sha256, label=label)
    content_type: str | None = None

    if info.file is not None:
        data, content_type = _read_bundled(
            info,
            label=label,
            timeout=timeout,
            max_bytes=max_bytes,
        )
        source = info.file
        fmt = info.format
    else:
        assert info.url is not None  # manifest 校验保证 file/url 至少有一个
        data, content_type = _fetch_bytes(info.url, timeout=timeout, max_bytes=max_bytes)
        source = info.url
        fmt = info.format

    _check_size(data, max_bytes=max_bytes, label=label)
    _verify_sha256(data, expected=expected, label=label)
    resolved = _resolve_delimiter(delimiter, fmt=fmt, location=source)
    return _parse_csv(
        data,
        label=label,
        content_type=content_type,
        delimiter=resolved,
    )


def _read_bundled(
    info: DatasetInfo,
    *,
    label: str,
    timeout: float,
    max_bytes: int,
) -> tuple[bytes, str | None]:
    assert info.file is not None
    node = _resource_root().joinpath("data", *info.file.split("/"))
    try:
        return node.read_bytes(), None
    except (FileNotFoundError, IsADirectoryError, NotADirectoryError):
        # 浏览器首屏包可能排除了大数据集：manifest 同时给 url 时按需拉取。
        if info.url is None:
            raise DatasetNotFoundError(
                f"{label} 的包内文件 {info.file!r} 不存在，且 manifest 没有给可回退的 url；"
                "请检查是否漏打包数据文件（stage 2 的 gg4py.tar 排除规则）"
            ) from None
        return _fetch_bytes(info.url, timeout=timeout, max_bytes=max_bytes)
    except OSError as exc:
        raise DatasetError(f"{label} 读包内文件 {info.file!r} 失败：{exc}") from exc


def _load_remote(
    url: str,
    *,
    delimiter: str | None,
    timeout: float,
    max_bytes: int,
    sha256: str | None,
) -> Any:
    expected = (
        _parse_sha256(sha256, context="load_dataset(sha256=)") if sha256 is not None else None
    )
    data, content_type = _fetch_bytes(url, timeout=timeout, max_bytes=max_bytes)
    _check_size(data, max_bytes=max_bytes, label=url)
    _verify_sha256(data, expected=expected, label=url)
    resolved = _resolve_delimiter(delimiter, fmt=None, location=url)
    return _parse_csv(data, label=url, content_type=content_type, delimiter=resolved)


def _expected_sha256(
    explicit: str | None,
    from_manifest: str | None,
    *,
    label: str,
) -> str | None:
    parsed = (
        _parse_sha256(explicit, context="load_dataset(sha256=)") if explicit is not None else None
    )
    if parsed is not None and from_manifest is not None and parsed != from_manifest:
        raise DatasetChecksumError(
            f"{label} 的显式 sha256 ({parsed}) 与 manifest 的 sha256 ({from_manifest}) 不一致"
        )
    return parsed or from_manifest


# ---------------------------------------------------------------------------
# 网络：按运行时选后端
# ---------------------------------------------------------------------------


def _is_remote(ref: str) -> bool:
    lowered = ref.lower()
    return lowered.startswith("http://") or lowered.startswith("https://")


def _is_pyodide() -> bool:
    """Pyodide / wasm 构建的判据（CPython 是 linux / darwin / win32）。"""
    return sys.platform == "emscripten"


def _fetch_bytes(
    url: str,
    *,
    timeout: float,
    max_bytes: int,
) -> tuple[bytes, str | None]:
    """下载 URL，返回 ``(bytes, content_type)``；具体后端只在调用时导入。"""
    if _is_pyodide():
        return _fetch_pyodide(url, timeout=timeout, max_bytes=max_bytes)
    return _fetch_cpython(url, timeout=timeout, max_bytes=max_bytes)


def _fetch_cpython(url: str, *, timeout: float, max_bytes: int) -> tuple[bytes, str | None]:
    from urllib.error import HTTPError, URLError
    from urllib.request import Request, urlopen

    request = Request(
        url,
        headers={
            "User-Agent": "gg4py-datasets/0.1 (+https://github.com/SilenWang/gg4py)",
            "Accept": "text/csv, text/tab-separated-values;q=0.9, text/plain;q=0.8, */*;q=0.1",
        },
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            status = getattr(response, "status", None)
            if status is not None and not 200 <= int(status) < 300:
                raise DatasetHTTPError(url, int(status), str(getattr(response, "reason", "")))
            headers = getattr(response, "headers", None)
            content_type = headers.get("Content-Type") if headers is not None else None
            declared = headers.get("Content-Length") if headers is not None else None
            if declared is not None:
                try:
                    size = int(declared)
                except (TypeError, ValueError):
                    size = None
                if size is not None and size > max_bytes:
                    raise DatasetTooLargeError(
                        f"下载 {url} 被拒绝：Content-Length={size} 超过 max_bytes={max_bytes}"
                    )
            return _read_limited(response, max_bytes=max_bytes, label=url), content_type
    except TimeoutError as exc:
        raise DatasetTimeoutError(f"下载 {url} 超时（timeout={timeout}s）") from exc
    except HTTPError as exc:
        raise DatasetHTTPError(url, exc.code, str(exc.reason)) from exc
    except URLError as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, TimeoutError):
            raise DatasetTimeoutError(f"下载 {url} 超时（timeout={timeout}s）") from exc
        raise DatasetNetworkError(f"下载 {url} 失败：{reason}") from exc
    except OSError as exc:
        raise DatasetNetworkError(f"下载 {url} 失败：{exc}") from exc


def _fetch_pyodide(url: str, *, timeout: float, max_bytes: int) -> tuple[bytes, str | None]:
    try:
        from pyodide.http import pyxhr
    except ImportError as exc:
        raise DatasetError(
            "当前是 Pyodide 运行时，但没有 pyodide.http.pyxhr；"
            "请确认 Pyodide 版本支持同步 HTTP（或改用浏览器端 fetch + 本地文件）"
        ) from exc

    try:
        response = pyxhr.get(url)
    except Exception as exc:  # pyxhr 的异常族随 Pyodide 版本变化
        name = type(exc).__name__.lower()
        message = str(exc)
        if "timeout" in name or "timeout" in message.lower():
            raise DatasetTimeoutError(
                f"下载 {url} 超时（timeout={timeout}s；Pyodide 同步 XHR 不能设置超时）"
            ) from exc
        raise DatasetNetworkError(f"Pyodide 下载 {url} 失败：{exc}") from exc

    status = getattr(response, "status_code", None)
    if status is None:
        status = getattr(response, "status", None)
    if status is not None and not 200 <= int(status) < 300:
        reason = getattr(response, "reason", "") or getattr(response, "status_text", "")
        raise DatasetHTTPError(url, int(status), str(reason))

    content_type = _pyodide_content_type(response)
    data = _pyodide_content(response, url)
    _check_size(data, max_bytes=max_bytes, label=url)
    return data, content_type


def _pyodide_content_type(response: Any) -> str | None:
    headers = getattr(response, "headers", None)
    if not isinstance(headers, Mapping):
        return None
    for key, value in headers.items():
        if str(key).lower() == "content-type":
            return str(value)
    return None


def _pyodide_content(response: Any, url: str) -> bytes:
    content = getattr(response, "content", None)
    if content is not None:
        try:
            return bytes(content)
        except (TypeError, ValueError):
            pass
    text = getattr(response, "text", None)
    if text is not None:
        return str(text).encode("utf-8")
    raise DatasetError(f"Pyodide 下载 {url} 后拿不到响应内容（既没有 .content 也没有 .text）")


def _read_limited(stream: Any, *, max_bytes: int, label: str) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        remaining = max_bytes - total
        chunk = stream.read(min(_CHUNK_SIZE, remaining + 1))
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise DatasetTooLargeError(
                f"{label} 超过 max_bytes={max_bytes} 上限；已读取 {total} 字节后停止"
            )
        chunks.append(chunk)
    return b"".join(chunks)


# ---------------------------------------------------------------------------
# 内容校验 / 解析
# ---------------------------------------------------------------------------


def _check_size(data: bytes, *, max_bytes: int, label: str) -> None:
    if len(data) > max_bytes:
        raise DatasetTooLargeError(f"{label} 有 {len(data)} 字节，超过 max_bytes={max_bytes} 上限")


def _verify_sha256(data: bytes, *, expected: str | None, label: str) -> None:
    if expected is None:
        return
    actual = hashlib.sha256(data).hexdigest()
    if actual != expected:
        raise DatasetChecksumError(f"{label} 的 sha256 校验失败：期望 {expected}，实际 {actual}")


def _resolve_delimiter(delimiter: str | None, *, fmt: str | None, location: str) -> str:
    if delimiter is not None:
        return delimiter
    if fmt == "tsv":
        return "\t"
    if fmt == "csv":
        return ","
    path = location.split("?", 1)[0].split("#", 1)[0].lower()
    if path.endswith((".tsv", ".tab")):
        return "\t"
    return ","


def _parse_csv(
    data: bytes,
    *,
    label: str,
    content_type: str | None,
    delimiter: str,
) -> Any:
    text = _decode_csv(data, label=label, content_type=content_type)
    try:
        table = read_csv(text, delimiter=delimiter)
    except ValueError as exc:
        raise DatasetFormatError(f"{label} 不是可解析的 CSV / TSV：{exc}") from exc
    if table.nrows == 0:
        raise DatasetFormatError(
            f"{label} 只有表头没有数据行，不能作为数据集；"
            "请确认 URL 指向的是 CSV / TSV 文件而不是网页或 JSON"
        )
    return table


def _decode_csv(data: bytes, *, label: str, content_type: str | None) -> str:
    if not _content_type_ok(content_type):
        raise DatasetFormatError(
            f"{label} 返回的 Content-Type 是 {content_type!r}，不是 CSV / TSV 文本；"
            "请确认 URL 指向数据文件（CORS 错误页通常也是 HTML）"
        )
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise DatasetFormatError(f"{label} 不是 UTF-8 文本，无法作为 CSV / TSV 解析") from exc
    if "\x00" in text:
        raise DatasetFormatError(f"{label} 含 NUL 字节，不是文本 CSV / TSV")
    stripped = text.lstrip()
    if not stripped:
        raise DatasetFormatError(f"{label} 是空内容，不是 CSV / TSV")
    lowered = stripped[:32].lower()
    if lowered.startswith(("<!doctype", "<html", "<?xml", "<svg")):
        raise DatasetFormatError(
            f"{label} 看起来是 HTML / XML / SVG，不是 CSV / TSV；远程 URL 请直接指向数据文件"
        )
    if stripped[0] in "{[" and stripped.rstrip()[-1] in "}]":
        raise DatasetFormatError(f"{label} 看起来是 JSON，不是 CSV / TSV")
    return text


def _content_type_ok(content_type: str | None) -> bool:
    if not content_type:
        return True
    base = content_type.split(";", 1)[0].strip().lower()
    if base in _NON_CSV_CONTENT_TYPES:
        return False
    return not base.startswith(("image/", "audio/", "video/", "font/"))


# ---------------------------------------------------------------------------
# 包内资源（测试可替换）
# ---------------------------------------------------------------------------


def _resource_root() -> Any:
    """`ggio/datasets` 的资源根；测试 monkeypatch 这个函数注入临时 manifest / 数据。"""
    return resources.files(__package__)
