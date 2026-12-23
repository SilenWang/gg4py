"""SIL-1357：`ggio.datasets` 核心 API、双运行时网络分派与错误分支。

覆盖：

- `load_dataset(ref)` 的 URL / 内置名分派，返回可直接构图 `ColumnTable`；
- CPython 路径（`urllib.request`，真实本地 HTTP 服务器）：CSV / TSV / 显式分隔符、
  404、超时、`max_bytes`（Content-Length 与流式上限）、非 CSV、sha256；
- Pyodide 路径（`pyodide.http.pyxhr` 替身，不联网）：成功、HTTP 错误、超时、
  网络错误、超限、非 CSV、缺少 pyodide.http 的明确报错；
- 内置 manifest 注入：包内文件、`file` 缺失回退 `url`、`manifest.json` 资源读取、
  `list_datasets()` 元信息、错误 manifest、sha256 / 显式摘要冲突；
- `gg4py.datasets` 顶层再导出，以及导入期不泄漏 `urllib.request` / `pyodide`。
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import threading
import time
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

import gg4py
import ggio
from ggcore.data import ColumnTable
from ggio import datasets

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"


# ---------------------------------------------------------------------------
# 本地 HTTP 服务器（真实走 CPython urllib 路径）
# ---------------------------------------------------------------------------


def _route(
    body: bytes,
    *,
    status: int = 200,
    content_type: str | None = "text/csv",
    headers: dict[str, str] | None = None,
    content_length: bool = True,
    sleep: float = 0.0,
):
    def handle(write) -> None:
        if sleep:
            time.sleep(sleep)
        write(status, body, content_type, headers or {}, content_length)

    return handle


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        route = self.server.routes.get(self.path)  # type: ignore[attr-defined]
        try:
            if route is None:
                self._write(404, b"not found", "text/plain", {}, True)
            else:
                route(self._write)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _write(
        self,
        status: int,
        body: bytes,
        content_type: str | None,
        headers: dict[str, str],
        content_length: bool,
    ) -> None:
        self.send_response(status)
        if content_type is not None:
            self.send_header("Content-Type", content_type)
        if content_length:
            self.send_header("Content-Length", str(len(body)))
        else:
            self.close_connection = True
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        pass


@pytest.fixture()
def http_server(monkeypatch: pytest.MonkeyPatch):
    routes: dict[str, Any] = {}
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.daemon_threads = True
    server.routes = routes  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    # 本地回环不走代理（CI 可能设了 HTTP_PROXY）。
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        yield base, routes
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


# ---------------------------------------------------------------------------
# Pyodide 替身
# ---------------------------------------------------------------------------


class _FakeXHRResponse:
    def __init__(
        self,
        content: bytes = b"",
        *,
        status_code: int = 200,
        content_type: str | None = "text/csv",
    ) -> None:
        self.content = content
        self.status_code = status_code
        headers = {"content-type": content_type} if content_type is not None else {}
        self.headers = headers


class _FakePyodideEnv:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.calls: list[str] = []
        self.response: _FakeXHRResponse | None = None
        self.error: BaseException | None = None
        env = self

        class FakePyxhr:
            def get(self, url: str) -> _FakeXHRResponse:
                env.calls.append(url)
                if env.error is not None:
                    raise env.error
                assert env.response is not None
                return env.response

        http = types.ModuleType("pyodide.http")
        http.pyxhr = FakePyxhr()  # type: ignore[attr-defined]
        pyodide = types.ModuleType("pyodide")
        pyodide.__path__ = []  # type: ignore[attr-defined]
        pyodide.http = http  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "pyodide", pyodide)
        monkeypatch.setitem(sys.modules, "pyodide.http", http)
        monkeypatch.setattr(sys, "platform", "emscripten")

    def respond(
        self,
        content: bytes,
        *,
        status_code: int = 200,
        content_type: str | None = "text/csv",
    ) -> None:
        self.response = _FakeXHRResponse(
            content,
            status_code=status_code,
            content_type=content_type,
        )

    def fail(self, error: BaseException) -> None:
        self.error = error


@pytest.fixture()
def pyodide_env(monkeypatch: pytest.MonkeyPatch) -> _FakePyodideEnv:
    return _FakePyodideEnv(monkeypatch)


# ---------------------------------------------------------------------------
# 再导出与导入边界
# ---------------------------------------------------------------------------


def test_top_level_reexport_and_same_objects() -> None:
    assert gg4py.datasets.load_dataset is datasets.load_dataset
    assert gg4py.datasets.list_datasets is datasets.list_datasets
    assert gg4py.datasets.DatasetError is datasets.DatasetError
    assert ggio.datasets is datasets
    assert "datasets" in ggio.__all__
    from gg4py.datasets import DatasetError, load_dataset

    assert load_dataset is datasets.load_dataset
    assert DatasetError is datasets.DatasetError


def test_import_does_not_pull_network_backends() -> None:
    code = (
        "import sys\n"
        "import ggio.datasets\n"
        "assert 'urllib.request' not in sys.modules, '导入期不该加载 urllib.request'\n"
        "assert 'pyodide' not in sys.modules, '导入期不该加载 pyodide'\n"
        "print('ok')\n"
    )
    env = dict(os.environ, PYTHONPATH=str(SRC))
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"


def test_pyodide_path_does_not_import_urllib_request() -> None:
    code = (
        "import sys, types\n"
        "sys.platform = 'emscripten'\n"
        "pyodide = types.ModuleType('pyodide'); pyodide.__path__ = []\n"
        "http = types.ModuleType('pyodide.http')\n"
        "class Response:\n"
        "    status_code = 200\n"
        "    content = b'x,y\\n1,2\\n'\n"
        "    headers = {'content-type': 'text/csv'}\n"
        "class Pyxhr:\n"
        "    def get(self, url):\n"
        "        return Response()\n"
        "http.pyxhr = Pyxhr()\n"
        "pyodide.http = http\n"
        "sys.modules['pyodide'] = pyodide\n"
        "sys.modules['pyodide.http'] = http\n"
        "from ggio.datasets import load_dataset\n"
        "table = load_dataset('https://example.test/x.csv')\n"
        "assert table.nrows == 1\n"
        "assert 'urllib.request' not in sys.modules, 'Pyodide 路径不该加载 urllib.request'\n"
        "print('ok')\n"
    )
    env = dict(os.environ, PYTHONPATH=str(SRC))
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"


# ---------------------------------------------------------------------------
# CPython：远程 URL
# ---------------------------------------------------------------------------


def test_remote_csv_returns_column_table(http_server) -> None:
    base, routes = http_server
    routes["/data.csv"] = _route(b"x,y,g\n1,2.5,a\n2,,b\n3,4.0,a\n")
    table = datasets.load_dataset(f"{base}/data.csv")
    assert isinstance(table, ColumnTable)
    assert table.names == ("x", "y", "g")
    assert table.nrows == 3
    assert table.column("x").kind == "int"
    assert table.column("y").kind == "float"
    assert table.column("y").na_mask.tolist() == [False, True, False]
    assert table.column("g").levels == ("a", "b")
    # 可直接喂 ggplot（ggio.frame 原样接受 ColumnTable）。
    plot = gg4py.ggplot(table, gg4py.aes(x="x", y="y")) + gg4py.geom_point()
    assert len(plot.layers) == 1


def test_remote_tsv_and_explicit_delimiter(http_server) -> None:
    base, routes = http_server
    routes["/data.tsv"] = _route(
        b"a\tb\n1\t2\n3\t4\n",
        content_type="text/tab-separated-values",
    )
    table = datasets.load_dataset(f"{base}/data.tsv")
    assert table.names == ("a", "b")
    assert table.nrows == 2

    routes["/semi.txt"] = _route(b"a;b\n1;2\n3;4\n", content_type="text/plain")
    table = datasets.load_dataset(f"{base}/semi.txt", delimiter=";")
    assert table.names == ("a", "b")
    assert table.nrows == 2


def test_remote_sha256_ok_mismatch_and_invalid(http_server) -> None:
    base, routes = http_server
    body = b"x,y\n1,2\n"
    routes["/data.csv"] = _route(body)
    digest = hashlib.sha256(body).hexdigest()
    url = f"{base}/data.csv"

    assert datasets.load_dataset(url, sha256=digest).nrows == 1
    assert datasets.load_dataset(url, sha256=f"sha256:{digest}").nrows == 1

    with pytest.raises(datasets.DatasetChecksumError, match="校验失败") as info:
        datasets.load_dataset(url, sha256="0" * 64)
    assert digest in str(info.value)
    assert "0" * 64 in str(info.value)

    with pytest.raises(ValueError, match="64 位十六进制"):
        datasets.load_dataset(url, sha256="not-a-digest")


def test_remote_http_404_raises_http_error(http_server) -> None:
    base, _routes = http_server
    with pytest.raises(datasets.DatasetHTTPError, match="HTTP 404") as info:
        datasets.load_dataset(f"{base}/missing.csv")
    assert info.value.status == 404
    assert info.value.url.endswith("/missing.csv")


def test_remote_timeout_raises_timeout_error(http_server) -> None:
    base, routes = http_server
    routes["/slow.csv"] = _route(b"x,y\n1,2\n", sleep=0.6)
    with pytest.raises(datasets.DatasetTimeoutError, match="超时"):
        datasets.load_dataset(f"{base}/slow.csv", timeout=0.15)


def test_remote_max_bytes_content_length_and_stream(http_server) -> None:
    base, routes = http_server
    body = b"x,y\n1,2\n3,4\n"
    routes["/data.csv"] = _route(body)
    url = f"{base}/data.csv"

    # 恰好等于上限可以；少 1 字节就拒绝（Content-Length 先拦）。
    assert datasets.load_dataset(url, max_bytes=len(body)).nrows == 2
    with pytest.raises(datasets.DatasetTooLargeError, match="max_bytes"):
        datasets.load_dataset(url, max_bytes=len(body) - 1)

    # 没有 Content-Length 时也要在读流过程中拦（不能先整段读进内存）。
    routes["/stream.csv"] = _route(body, content_length=False)
    with pytest.raises(datasets.DatasetTooLargeError, match="超过 max_bytes"):
        datasets.load_dataset(f"{base}/stream.csv", max_bytes=len(body) - 1)
    assert datasets.load_dataset(f"{base}/stream.csv", max_bytes=len(body)).nrows == 2


@pytest.mark.parametrize(
    ("path", "body", "content_type", "match"),
    [
        ("/page.html", b"<!DOCTYPE html><html><body>hi</body></html>", "text/html", "Content-Type"),
        ("/json.json", b'{"a": 1}', "application/json", "Content-Type"),
        ("/json-no-ct", b'{"a": 1}', None, "JSON"),
        ("/xml.csv", b"<?xml version='1.0'?><x/>", "text/csv", "HTML / XML"),
        ("/empty.csv", b"", "text/csv", "空内容"),
        ("/header-only.csv", b"a,b\n", "text/csv", "只有表头"),
        ("/plain.csv", b"hello world", "text/csv", "只有表头"),
        ("/binary.csv", b"\xff\xfe\x00\x01", "text/csv", "UTF-8"),
    ],
)
def test_remote_non_csv_raises_format_error(
    http_server,
    path: str,
    body: bytes,
    content_type: str | None,
    match: str,
) -> None:
    base, routes = http_server
    routes[path] = _route(body, content_type=content_type)
    with pytest.raises(datasets.DatasetFormatError, match=match):
        datasets.load_dataset(f"{base}{path}")


def test_remote_utf8_with_bom_is_accepted(http_server) -> None:
    base, routes = http_server
    routes["/bom.csv"] = _route("\ufeffx,y\n1,2\n".encode())
    table = datasets.load_dataset(f"{base}/bom.csv")
    assert table.names == ("x", "y")
    assert table.nrows == 1


# ---------------------------------------------------------------------------
# Pyodide 路径（替身）
# ---------------------------------------------------------------------------


def test_pyodide_path_uses_pyxhr(pyodide_env: _FakePyodideEnv) -> None:
    pyodide_env.respond(b"x,y\n1,2\n3,4\n")
    url = "https://example.test/data.csv"
    table = datasets.load_dataset(url)
    assert pyodide_env.calls == [url]
    assert table.names == ("x", "y")
    assert table.nrows == 2


def test_pyodide_tsv_and_manifest_format(pyodide_env: _FakePyodideEnv) -> None:
    pyodide_env.respond(b"a\tb\n1\t2\n", content_type="text/tab-separated-values")
    table = datasets.load_dataset("https://example.test/data.tsv")
    assert table.names == ("a", "b")
    assert table.nrows == 1


def test_pyodide_http_error(pyodide_env: _FakePyodideEnv) -> None:
    pyodide_env.respond(b"missing", status_code=404, content_type="text/plain")
    with pytest.raises(datasets.DatasetHTTPError, match="HTTP 404") as info:
        datasets.load_dataset("https://example.test/missing.csv")
    assert info.value.status == 404


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (TimeoutError("timeout"), datasets.DatasetTimeoutError),
        (RuntimeError("Network error"), datasets.DatasetNetworkError),
        (RuntimeError("CORS blocked"), datasets.DatasetNetworkError),
    ],
)
def test_pyodide_transport_errors(
    pyodide_env: _FakePyodideEnv,
    error: BaseException,
    expected: type[Exception],
) -> None:
    pyodide_env.fail(error)
    with pytest.raises(expected):
        datasets.load_dataset("https://example.test/data.csv")


def test_pyodide_max_bytes_and_non_csv(pyodide_env: _FakePyodideEnv) -> None:
    body = b"x,y\n1,2\n"
    pyodide_env.respond(body)
    with pytest.raises(datasets.DatasetTooLargeError, match="max_bytes"):
        datasets.load_dataset("https://example.test/data.csv", max_bytes=len(body) - 1)

    pyodide_env.respond(b"<!DOCTYPE html><html></html>", content_type="text/html")
    with pytest.raises(datasets.DatasetFormatError, match="Content-Type"):
        datasets.load_dataset("https://example.test/page.csv")


def test_pyodide_missing_http_module_is_explicit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "emscripten")
    fake = types.ModuleType("pyodide")
    fake.__path__ = []  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "pyodide", fake)
    monkeypatch.setitem(sys.modules, "pyodide.http", None)
    with pytest.raises(datasets.DatasetError, match=r"pyodide\.http\.pyxhr"):
        datasets.load_dataset("https://example.test/data.csv")


# ---------------------------------------------------------------------------
# 内置 manifest 注入
# ---------------------------------------------------------------------------


@pytest.fixture()
def manifest_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    entries: dict[str, dict[str, Any]] = {}
    monkeypatch.setattr(datasets, "_resource_root", lambda: tmp_path)
    monkeypatch.setattr(datasets, "_MANIFEST_OVERRIDE", entries)
    yield tmp_path, data_dir, entries
    # monkeypatch 自动还原 _resource_root / _MANIFEST_OVERRIDE


def test_builtin_name_loads_bundled_file_and_lists_metadata(manifest_env) -> None:
    _root, data_dir, entries = manifest_env
    body = b"name,value\na,1\nb,2\n"
    (data_dir / "mini.csv").write_bytes(body)
    entries["mini"] = {
        "file": "mini.csv",
        "format": "csv",
        "sha256": hashlib.sha256(body).hexdigest(),
        "license": "MIT",
        "size": len(body),
    }
    entries["remote"] = {
        "url": "https://example.test/big.csv",
        "format": "csv",
        "sha256": "1" * 64,
        "license": "CC0-1.0",
        "size": 100,
    }

    table = datasets.load_dataset("mini")
    assert table.names == ("name", "value")
    assert table.nrows == 2
    assert table.column("name").levels == ("a", "b")

    infos = datasets.list_datasets()
    assert [info.name for info in infos] == ["mini", "remote"]
    mini = infos[0]
    assert mini.file == "mini.csv"
    assert mini.url is None
    assert mini.source == "file"
    assert mini.format == "csv"
    assert mini.license == "MIT"
    assert mini.size == len(body)
    assert mini.sha256 == hashlib.sha256(body).hexdigest()
    remote = infos[1]
    assert remote.source == "url"
    assert remote.url == "https://example.test/big.csv"


def test_builtin_tsv_format_and_explicit_delimiter(manifest_env) -> None:
    _root, data_dir, entries = manifest_env
    (data_dir / "mini.tsv").write_bytes(b"a\tb\n1\t2\n")
    entries["mini"] = {"file": "mini.tsv", "format": "tsv"}
    table = datasets.load_dataset("mini")
    assert table.names == ("a", "b")
    assert table.nrows == 1

    # 显式 delimiter 优先于 manifest format。
    (data_dir / "semi.csv").write_bytes(b"a;b\n1;2\n")
    entries["semi"] = {"file": "semi.csv", "format": "csv"}
    table = datasets.load_dataset("semi", delimiter=";")
    assert table.names == ("a", "b")


def test_builtin_sha256_mismatch_and_conflict(manifest_env) -> None:
    _root, data_dir, entries = manifest_env
    body = b"x,y\n1,2\n"
    (data_dir / "mini.csv").write_bytes(body)
    digest = hashlib.sha256(body).hexdigest()
    entries["mini"] = {"file": "mini.csv"}

    with pytest.raises(datasets.DatasetChecksumError, match="校验失败"):
        datasets.load_dataset("mini", sha256="f" * 64)

    entries["mini"] = {"file": "mini.csv", "sha256": digest}
    with pytest.raises(datasets.DatasetChecksumError, match="不一致"):
        datasets.load_dataset("mini", sha256="e" * 64)

    # 包内文件与 manifest 摘要不符也要拦。
    entries["broken"] = {"file": "mini.csv", "sha256": "a" * 64}
    with pytest.raises(datasets.DatasetChecksumError, match="校验失败"):
        datasets.load_dataset("broken")


def test_builtin_missing_file_falls_back_to_url(manifest_env, http_server) -> None:
    _root, _data_dir, entries = manifest_env
    base, routes = http_server
    body = b"x,y\n1,2\n"
    routes["/big.csv"] = _route(body)
    entries["big"] = {
        "file": "big.csv",
        "url": f"{base}/big.csv",
        "sha256": hashlib.sha256(body).hexdigest(),
    }
    table = datasets.load_dataset("big")
    assert table.names == ("x", "y")
    assert table.nrows == 1


def test_builtin_missing_file_without_url(manifest_env) -> None:
    _root, _data_dir, entries = manifest_env
    entries["big"] = {"file": "big.csv"}
    with pytest.raises(datasets.DatasetNotFoundError, match="包内文件"):
        datasets.load_dataset("big")


def test_builtin_file_wins_over_url(manifest_env, http_server) -> None:
    _root, data_dir, entries = manifest_env
    base, routes = http_server
    (data_dir / "mini.csv").write_bytes(b"x\n1\n")
    routes["/remote.csv"] = _route(b"x\n2\n")
    entries["mini"] = {"file": "mini.csv", "url": f"{base}/remote.csv"}
    table = datasets.load_dataset("mini")
    assert list(table.column("x").values) == [1.0]


def test_unknown_builtin_name_lists_available(manifest_env) -> None:
    _root, data_dir, entries = manifest_env
    (data_dir / "mini.csv").write_bytes(b"x\n1\n")
    entries["mini"] = {"file": "mini.csv"}
    with pytest.raises(datasets.DatasetNotFoundError, match="未知的内置数据集") as info:
        datasets.load_dataset("nope")
    assert "mini" in str(info.value)


def test_builtin_url_entry_without_file(manifest_env, http_server) -> None:
    _root, _data_dir, entries = manifest_env
    base, routes = http_server
    routes["/remote.csv"] = _route(b"a,b\n1,2\n")
    entries["remote"] = {"url": f"{base}/remote.csv", "format": "csv"}
    table = datasets.load_dataset("remote")
    assert table.names == ("a", "b")


def test_manifest_json_resource_is_read_from_package_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    http_server,
) -> None:
    base, routes = http_server
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "mini.csv").write_bytes(b"x,y\n1,2\n")
    manifest = {
        "mini": {
            "file": "mini.csv",
            "format": "csv",
            "license": "MIT",
            "size": 8,
        },
        "remote": {"url": f"{base}/remote.csv", "format": "csv"},
    }
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    routes["/remote.csv"] = _route(b"a,b\n3,4\n")
    monkeypatch.setattr(datasets, "_resource_root", lambda: tmp_path)
    monkeypatch.setattr(datasets, "_MANIFEST_OVERRIDE", None)

    assert datasets.load_dataset("mini").nrows == 1
    assert datasets.load_dataset("remote").nrows == 1
    assert [info.name for info in datasets.list_datasets()] == ["mini", "remote"]


def test_manifest_data_dir_fallback_json(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "mini.csv").write_bytes(b"x,y\n1,2\n")
    (data_dir / "manifest.json").write_text(
        json.dumps({"datasets": {"mini": {"file": "mini.csv"}}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(datasets, "_resource_root", lambda: tmp_path)
    monkeypatch.setattr(datasets, "_MANIFEST_OVERRIDE", None)
    assert datasets.load_dataset("mini").nrows == 1


@pytest.mark.parametrize(
    ("raw", "match"),
    [
        ([], "必须是对象"),
        ({"mpg": "not-a-dict"}, "必须是对象"),
        ({"mpg": {}}, "至少"),
        ({"mpg": {"file": "/abs.csv"}}, "相对路径"),
        ({"mpg": {"file": "../escape.csv"}}, "相对路径"),
        ({"mpg": {"url": "ftp://example.test/x.csv"}}, "http://"),
        ({"mpg": {"file": "mpg.csv", "format": "xlsx"}}, "format"),
        ({"mpg": {"file": "mpg.csv", "sha256": "xyz"}}, "64 位十六进制"),
        ({"mpg": {"file": "mpg.csv", "size": -1}}, "size"),
        ({"mpg": {"file": "mpg.csv", "license": 123}}, "license"),
    ],
)
def test_bad_manifest_is_reported(
    manifest_env,
    raw: Any,
    match: str,
) -> None:
    _root, _data_dir, entries = manifest_env
    entries.clear()
    if isinstance(raw, dict):
        entries.update(raw)
    else:
        datasets._MANIFEST_OVERRIDE = raw  # type: ignore[assignment]
    with pytest.raises(datasets.DatasetManifestError, match=match):
        datasets.load_dataset("mpg")


# ---------------------------------------------------------------------------
# 参数校验 / 协议
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({"ref": ""}, "非空字符串"),
        ({"ref": 123}, "非空字符串"),
        ({"ref": "mpg", "delimiter": "ab"}, "单个字符"),
        ({"ref": "mpg", "timeout": 0}, "timeout"),
        ({"ref": "mpg", "timeout": -1}, "timeout"),
        ({"ref": "mpg", "timeout": True}, "timeout"),
        ({"ref": "mpg", "max_bytes": 0}, "max_bytes"),
        ({"ref": "mpg", "max_bytes": -5}, "max_bytes"),
        ({"ref": "mpg", "max_bytes": True}, "max_bytes"),
    ],
)
def test_invalid_arguments(kwargs: dict[str, Any], match: str) -> None:
    ref = kwargs.pop("ref")
    with pytest.raises(ValueError, match=match):
        datasets.load_dataset(ref, **kwargs)


def test_unsupported_scheme_is_rejected() -> None:
    with pytest.raises(datasets.DatasetError, match="不支持的 URL 协议"):
        datasets.load_dataset("ftp://example.test/data.csv")
    with pytest.raises(datasets.DatasetError, match="不支持的 URL 协议"):
        datasets.load_dataset("file:///tmp/data.csv")
