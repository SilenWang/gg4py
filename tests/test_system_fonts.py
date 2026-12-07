"""SIL-1129：系统字体后端（pip 安装路径）。

`FontCatalog` 在 `GG_FONT_DIR` / 受管 `$CONDA_PREFIX/fonts` 都不可用时扫描系统
字体目录。这里用受管字体文件伪造一份「系统字体目录」，不依赖宿主装了什么：
只测发现、族匹配、回退与报错文案。
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from ggcore.metrics.catalog import FontCatalog, FontNotFound, system_font_dirs


@pytest.fixture(scope="module")
def managed() -> FontCatalog:
    catalog = FontCatalog()
    if not catalog.managed:  # pragma: no cover - pixi / CI 都是受管模式
        pytest.skip("需要受管字体目录来伪造系统字体")
    return catalog


def _stage(catalog: FontCatalog, directory: Path, *filenames: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    for filename in filenames:
        shutil.copyfile(catalog.path(filename), directory / filename)
    return directory


def _use_system(
    monkeypatch: pytest.MonkeyPatch, fonts: Path, *, conda_prefix: Path | None = None
) -> None:
    monkeypatch.delenv("GG_FONT_DIR", raising=False)
    monkeypatch.setenv("GG_SYSTEM_FONT_DIRS", str(fonts))
    if conda_prefix is None:
        monkeypatch.delenv("CONDA_PREFIX", raising=False)
    else:
        monkeypatch.setenv("CONDA_PREFIX", str(conda_prefix))


def test_system_font_dirs_are_platform_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GG_SYSTEM_FONT_DIRS", raising=False)
    dirs = system_font_dirs()
    assert dirs  # Linux / macOS / Windows 都至少给出一个默认目录
    assert all(isinstance(item, Path) for item in dirs)

    monkeypatch.setenv("GG_SYSTEM_FONT_DIRS", "/one:/two")
    assert system_font_dirs() == (Path("/one"), Path("/two"))


def test_system_mode_discovers_and_falls_back(
    managed: FontCatalog, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fonts = _stage(
        managed,
        tmp_path / "system-fonts",
        "DejaVuSans.ttf",
        "DejaVuSans-Bold.ttf",
        "DejaVuSerif.ttf",
    )
    _use_system(monkeypatch, fonts)

    catalog = FontCatalog()
    assert catalog.managed is False
    assert catalog.root is None

    # 请求的受管族名（Arimo）在系统上不存在 → 首个可用 sans。
    latin = catalog.resolve("Arimo")
    assert latin.family == "DejaVu Sans"
    assert catalog.path(latin.filename).is_file()
    assert catalog.read(latin.filename)[:4] == b"\x00\x01\x00\x00"

    # 未登记族名（用户随手写的 Arial）同样降级到 sans，字重仍生效。
    assert catalog.resolve("Arial").family == "DejaVu Sans"
    assert catalog.resolve("Arial", 700).weight == 700

    # 族名精确匹配优先；缺斜体/粗体时用同族任意字面。
    serif = catalog.resolve("DejaVu Serif")
    assert serif.family == "DejaVu Serif"
    assert catalog.resolve("DejaVu Serif", italic=True).italic is False


def test_system_mode_uses_system_cjk(
    managed: FontCatalog, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fonts = _stage(managed, tmp_path / "system-fonts", "DejaVuSans.ttf", "NotoSansCJKsc-VF.ttf")
    _use_system(monkeypatch, fonts)

    catalog = FontCatalog()
    cjk = catalog.resolve("Noto Sans CJK SC")
    assert "CJK" in cjk.family
    assert catalog.read(cjk.filename)  # 系统模式的 filename 就是文件绝对路径


def test_conda_prefix_without_managed_fonts_uses_system(
    managed: FontCatalog, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """conda 的 Python 里 pip 装 gg4py：`$CONDA_PREFIX/fonts` 存在但没有受管字体。"""
    prefix = tmp_path / "conda"
    (prefix / "fonts").mkdir(parents=True)
    (prefix / "fonts" / "Unrelated.ttf").write_bytes(b"\x00\x00\x01\x00")
    fonts = _stage(managed, tmp_path / "system-fonts", "DejaVuSans.ttf")
    _use_system(monkeypatch, fonts, conda_prefix=prefix)

    catalog = FontCatalog()
    assert catalog.managed is False
    assert catalog.resolve("sans").family == "DejaVu Sans"


def test_no_fonts_anywhere_gives_actionable_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    _use_system(monkeypatch, empty)

    with pytest.raises(FontNotFound) as info:
        FontCatalog()
    message = str(info.value)
    assert "apt install fonts-dejavu-core" in message
    assert "pixi add font-ttf-dejavu" in message
    assert "pip install 'gg4py[render]'" in message
