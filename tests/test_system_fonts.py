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


# ---------------------------------------------------------------------------
# SIL-1133：告警只按实际文本触发（CJK / emoji 矢量轮廓）
# ---------------------------------------------------------------------------


@pytest.fixture()
def reset_warnings(monkeypatch: pytest.MonkeyPatch) -> None:
    """告警哨兵是模块级全局：每个用例都要从「没警告过」开始。"""
    import ggcore.metrics.catalog as catalog_module

    monkeypatch.setattr(catalog_module, "_CJK_WARNED", False)
    monkeypatch.setattr(catalog_module, "_EMOJI_OUTLINE_WARNED", False)


def _shaper_ascii_without_cjk(
    managed: FontCatalog, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from ggskia.text import TextShaper

    fonts = _stage(managed, tmp_path / "system-fonts", "DejaVuSans.ttf")
    _use_system(monkeypatch, fonts)
    return TextShaper()


def test_ascii_text_without_cjk_font_does_not_warn(
    managed: FontCatalog,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    reset_warnings: None,
) -> None:
    """纯 ASCII 图在宿主没有 CJK 字体时不告警（告警只看文本是否含 CJK）。"""
    import warnings

    shaper = _shaper_ascii_without_cjk(managed, tmp_path, monkeypatch)
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        runs = shaper.runs("sans", "ASCII only: 12 pt", 12.0)
    assert runs
    assert [item for item in record if issubclass(item.category, RuntimeWarning)] == []


def test_cjk_text_without_cjk_font_warns(
    managed: FontCatalog,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    reset_warnings: None,
) -> None:
    shaper = _shaper_ascii_without_cjk(managed, tmp_path, monkeypatch)
    with pytest.warns(RuntimeWarning, match="没找到中文字体"):
        shaper.runs("sans", "中文标签", 12.0)


@pytest.mark.parametrize(
    ("label", "expected_glyphs"),
    [
        ("한글", 6),  # NFD：U+1112 U+1161 U+11AB U+1100 U+1173 U+11AF
        ("각", 3),  # 纯 jamo 音节：U+1100 U+1161 U+11A8
    ],
)
def test_nfd_hangul_without_cjk_font_warns_and_is_all_notdef(
    managed: FontCatalog,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    reset_warnings: None,
    label: str,
    expected_glyphs: int,
) -> None:
    """Hangul jamo（U+1100 起）同样算 CJK：NFD 韩文必须告警且字形全 gid 0。

    回归点（SIL-1133 审计）：告警扫描曾用 `_CJK_START = 0x2E80` 做预筛，把
    `scripts.json` 里从 U+1100 起的 `Hang` 区间漏掉，NFD `한글` 于是变成静默
    方框——main 基线会告警，改坏的版本反而不告警。
    """
    import unicodedata

    text = unicodedata.normalize("NFD", label)
    assert all(ord(ch) >= 0x1100 for ch in text)  # 前提：NFD 后全是 jamo
    shaper = _shaper_ascii_without_cjk(managed, tmp_path, monkeypatch)
    with pytest.warns(RuntimeWarning, match="没找到中文字体"):
        runs = shaper.runs("sans", text, 20.0)
    gids = [gid for run in runs for gid in run.gids]
    assert len(gids) == expected_glyphs
    assert all(gid == 0 for gid in gids)


def test_color_emoji_only_warns_for_vector_outline(
    managed: FontCatalog,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    reset_warnings: None,
) -> None:
    """只装 Noto Color Emoji：PNG（color）不告警，SVG / PDF（outline）提示换字体。"""
    import warnings

    from ggskia.text import TextShaper

    fonts = _stage(managed, tmp_path / "system-fonts", "DejaVuSans.ttf", "NotoColorEmoji.ttf")
    _use_system(monkeypatch, fonts)

    color = TextShaper()
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        runs = color.runs("sans", "\U0001f680", 20.0)
    assert runs and runs[0].filename.endswith("NotoColorEmoji.ttf")
    assert [item for item in record if issubclass(item.category, RuntimeWarning)] == []

    outline = TextShaper(emoji="outline")
    with pytest.warns(RuntimeWarning, match="Noto Emoji"):
        outline_runs = outline.runs("sans", "\U0001f680", 20.0)
    # 降级行为：仍然落到彩色位图字面（矢量后端取不到轮廓，会跳过这些字形）。
    assert outline_runs and outline_runs[0].filename.endswith("NotoColorEmoji.ttf")


def test_outline_emoji_font_available_does_not_warn(
    managed: FontCatalog,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    reset_warnings: None,
) -> None:
    """装的是单色 Noto Emoji 时，outline 模式正常出轮廓、不告警。"""
    import warnings

    from ggskia.text import TextShaper

    fonts = _stage(managed, tmp_path / "system-fonts", "DejaVuSans.ttf", "NotoEmoji-Regular.ttf")
    _use_system(monkeypatch, fonts)

    shaper = TextShaper(emoji="outline")
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        runs = shaper.runs("sans", "\U0001f680", 20.0)
    assert runs and runs[0].filename.endswith("NotoEmoji-Regular.ttf")
    assert [item for item in record if issubclass(item.category, RuntimeWarning)] == []


def test_has_outline_sees_bitmap_emoji(managed: FontCatalog) -> None:
    assert managed.has_outline("DejaVuSans.ttf") is True
    assert managed.has_outline("NotoEmoji-Regular.ttf") is True
    assert managed.has_outline("NotoColorEmoji.ttf") is False


def _emoji_scene(text: str):
    """最小场景：一张 100pt 见方的图上放一个 40pt 的 emoji。"""
    from ggcore.grobs import scene, text_grob
    from ggcore.units import unit
    from ggcore.viewport import Device, ViewportTree, gpar, viewport
    from ggskia.text import ShaperMetrics

    tree = ViewportTree(Device(100.0 / 72, 100.0 / 72), metrics=ShaperMetrics())
    tree.push(viewport("page", x=0.5, y=0.5, width=1.0, height=1.0, gp=gpar(fontsize=40.0)))
    return scene(
        [
            text_grob(
                text,
                x=unit(20, "bigpts"),
                y=unit(50, "bigpts"),
                hjust=0,
                default_units="bigpts",
            )
        ],
        tree,
    ).to_ir_scene()


def test_only_color_emoji_host_svg_png_behaviour(
    managed: FontCatalog,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    reset_warnings: None,
) -> None:
    """仅 Color Emoji 宿主：PNG 正常画出彩色 emoji，SVG 跳过 emoji 并给出告警。"""
    import numpy as np
    import skia

    from ggskia import SkiaRasterDevice, SkiaSvgDevice

    fonts = _stage(managed, tmp_path / "system-fonts", "DejaVuSans.ttf", "NotoColorEmoji.ttf")
    _use_system(monkeypatch, fonts)
    ir_scene = _emoji_scene("\U0001f680")

    png = SkiaRasterDevice(*ir_scene.size, dpi=72).render(ir_scene)
    image = skia.Image.MakeFromEncoded(png)
    assert image is not None
    assert (np.array(image.toarray(), dtype=np.int16)[:, :, :3] < 250).any()

    with pytest.warns(RuntimeWarning, match="Noto Emoji"):
        svg = SkiaSvgDevice(*ir_scene.size).render(ir_scene)
    assert b"<text" not in svg
    assert b"<path" not in svg  # 位图字面取不到轮廓：字形被跳过，而不是画成方框
