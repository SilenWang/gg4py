"""SIL-1358：内置数据集资产、manifest 与大小分界。

覆盖：

- 随包 manifest 的包装器形状、`schema`、每个条目的 `format` / `sha256` / `size` /
  `license`，以及「≤ 64 KiB 随包、> 64 KiB 写内容寻址 url」的分界；
- `list_datasets()` 列出全部内置条目（含大数据的远程元信息）；
- 全部内置名在**不联网**的 CPython 路径下都能从包内文件加载；
- manifest 的 `size` / `sha256` 与内容不符时的错误分支；
- 相对 `url` 的 base URL 解析（`set_base_url()` / `GGIO_DATASETS_BASE_URL`）、
  未配置时的明确报错、以及包内文件缺失时回退到相对 url；
- 包装器里出现名为 `datasets` 的数据集时不会被误判成包装键。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from ggcore.data import ColumnTable
from ggio import datasets

REPO = Path(__file__).resolve().parents[1]
MANIFEST = REPO / "src" / "ggio" / "datasets" / "manifest.json"
DATA = REPO / "src" / "ggio" / "datasets" / "data"
SMALL_LIMIT = 64 * 1024
ROWS = {
    "diamonds": 53940,
    "economics": 574,
    "iris": 150,
    "midwest": 437,
    "mpg": 234,
    "mtcars": 32,
    "txhousing": 8602,
}


@pytest.fixture(autouse=True)
def _clean_dataset_config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(datasets, "_BASE_URL_OVERRIDE", None)
    monkeypatch.delenv(datasets.BASE_URL_ENV, raising=False)
    monkeypatch.setattr(datasets, "_MANIFEST_OVERRIDE", None)


def _manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def _no_network(*_args, **_kwargs):
    raise AssertionError("内置名加载不应访问网络")


def test_bundled_manifest_is_wrapped_and_every_entry_is_complete() -> None:
    raw = _manifest()
    assert raw["schema"] == 1
    entries = raw["datasets"]
    assert set(entries) == set(ROWS)
    # `datasets` 是包装键名，不拿它当数据集名（stage 1 审计遗留第 1 条）。
    assert "datasets" not in entries

    for name, entry in entries.items():
        assert entry["format"] == "csv", name
        assert isinstance(entry["license"], str) and entry["license"], name
        data = (DATA / entry["file"]).read_bytes()
        assert len(data) == entry["size"], name
        assert hashlib.sha256(data).hexdigest() == entry["sha256"], name
        if entry["size"] <= SMALL_LIMIT:
            assert "url" not in entry, f"{name} 是小型数据集，应随包进 gg4py.tar"
        else:
            assert entry["url"] == f"datasets/{name}-{entry['sha256'][:8]}.csv", name


def test_list_datasets_lists_bundled_and_remote_metadata() -> None:
    infos = datasets.list_datasets()
    assert [info.name for info in infos] == sorted(ROWS)
    for info in infos:
        assert info.format == "csv"
        assert info.license
        assert info.size == len((DATA / f"{info.name}.csv").read_bytes())
        if info.size <= SMALL_LIMIT:
            assert info.source == "file"
            assert info.url is None
        else:
            assert info.source == "file+url"
            assert info.url == f"datasets/{info.name}-{info.sha256[:8]}.csv"


def test_every_builtin_name_loads_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(datasets, "_fetch_bytes", _no_network)
    for name, rows in ROWS.items():
        table = datasets.load_dataset(name)
        assert isinstance(table, ColumnTable)
        assert table.nrows == rows, name


def test_manifest_size_mismatch_is_reported(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "mini.csv").write_bytes(b"x,y\n1,2\n")
    monkeypatch.setattr(datasets, "_resource_root", lambda: tmp_path)
    monkeypatch.setattr(
        datasets,
        "_MANIFEST_OVERRIDE",
        {"schema": 1, "datasets": {"mini": {"file": "mini.csv", "size": 999}}},
    )
    with pytest.raises(datasets.DatasetError, match="size"):
        datasets.load_dataset("mini")


def test_manifest_sha256_mismatch_is_reported(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    body = b"x,y\n1,2\n"
    (data_dir / "mini.csv").write_bytes(body)
    monkeypatch.setattr(datasets, "_resource_root", lambda: tmp_path)
    monkeypatch.setattr(
        datasets,
        "_MANIFEST_OVERRIDE",
        {
            "schema": 1,
            "datasets": {"mini": {"file": "mini.csv", "sha256": "f" * 64, "size": len(body)}},
        },
    )
    with pytest.raises(datasets.DatasetChecksumError, match="校验失败"):
        datasets.load_dataset("mini")


def test_manifest_bad_schema_is_reported() -> None:
    with pytest.raises(datasets.DatasetManifestError, match="schema"):
        datasets._normalise_manifest({"schema": 2, "datasets": {"mini": {"file": "mini.csv"}}})


def test_manifest_wrapper_allows_a_dataset_named_datasets() -> None:
    entries = datasets._normalise_manifest(
        {"schema": 1, "datasets": {"datasets": {"file": "datasets.csv", "format": "csv"}}}
    )
    assert list(entries) == ["datasets"]
    assert entries["datasets"].file == "datasets.csv"


def test_relative_url_requires_base_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        datasets,
        "_MANIFEST_OVERRIDE",
        {
            "schema": 1,
            "datasets": {
                "big": {"url": "datasets/big-12345678.csv", "format": "csv"},
            },
        },
    )
    with pytest.raises(datasets.DatasetError, match="base URL"):
        datasets.load_dataset("big")


def test_relative_url_uses_configured_base_url(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def fake_fetch(url: str, **_kwargs):
        calls.append(url)
        return b"x,y\n1,2\n", "text/csv"

    monkeypatch.setattr(datasets, "_MANIFEST_OVERRIDE", {"big": {"url": "datasets/big.csv"}})
    monkeypatch.setattr(datasets, "_fetch_bytes", fake_fetch)

    datasets.set_base_url("https://cdn.example.com/gg4py/")
    table = datasets.load_dataset("big")
    assert table.nrows == 1
    assert calls == ["https://cdn.example.com/gg4py/datasets/big.csv"]
    assert datasets.get_base_url() == "https://cdn.example.com/gg4py/"

    datasets.set_base_url(None)
    monkeypatch.setenv(datasets.BASE_URL_ENV, "https://static.example.com/data")
    datasets.load_dataset("big")
    assert calls[-1] == "https://static.example.com/data/datasets/big.csv"
    assert datasets.get_base_url() == "https://static.example.com/data"

    with pytest.raises(ValueError, match="base_url"):
        datasets.set_base_url("ftp://example.test/data")


def test_bundled_file_missing_falls_back_to_relative_url(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    body = b"x,y\n1,2\n"
    digest = hashlib.sha256(body).hexdigest()

    def fake_fetch(url: str, **_kwargs):
        calls.append(url)
        return body, "text/csv"

    monkeypatch.setattr(datasets, "_resource_root", lambda: tmp_path)
    monkeypatch.setattr(
        datasets,
        "_MANIFEST_OVERRIDE",
        {
            "schema": 1,
            "datasets": {
                "big": {
                    "file": "big.csv",
                    "url": f"datasets/big-{digest[:8]}.csv",
                    "sha256": digest,
                    "size": len(body),
                    "format": "csv",
                }
            },
        },
    )
    monkeypatch.setattr(datasets, "_fetch_bytes", fake_fetch)
    datasets.set_base_url("https://cdn.example.com/gg4py")

    table = datasets.load_dataset("big")
    assert table.nrows == 1
    assert calls == [f"https://cdn.example.com/gg4py/datasets/big-{digest[:8]}.csv"]


@pytest.mark.parametrize("url", ["../escape.csv", "/absolute.csv", "ftp://example.test/x.csv"])
def test_bad_relative_or_scheme_url_is_rejected(url: str) -> None:
    with pytest.raises(datasets.DatasetManifestError, match="url"):
        datasets._normalise_manifest({"schema": 1, "datasets": {"mini": {"url": url}}})
