"""字体定位（M0-7 / SIL-1129）：受管字体目录或系统字体后端。

两套字体来源，一套解析接口：

1. **受管字体**（仓库 / CI / Pyodide）：字体文件只有一份来源——pixi 装进环境的
   conda-forge 字体包。桌面、服务端、CI 三处读的是同一批字节，**不经过宿主
   fontconfig**——`docs/spike/e3_export` 实测容器里 fontconfig 配置缺失时 skia 的
   `SkFont` 文本 API 会段错误，而按文件路径直接建 face 不会。定位顺序：

   1. 显式传入的 `root`（测试与嵌入方用）；
   2. 环境变量 `GG_FONT_DIR`（Pyodide / 自定义部署把字体放进虚拟 FS 时用）；
   3. `$CONDA_PREFIX/fonts`（pixi 环境的标准位置，目录里至少要有一个受管字体）。

2. **系统字体**（pip 用户 / 桌面，SIL-1129）：`GG_FONT_DIR` 与 `CONDA_PREFIX/fonts`
   都不可用时，扫描操作系统字体目录。Linux `fc-list` 只用于人工排查，运行时
   **不经过 fontconfig**：直接按文件建 face，避免 metrics-ledger L2 记录的
   fontconfig 段错误路径。

      Linux    /usr/share/fonts, /usr/local/share/fonts, ~/.local/share/fonts
      macOS    /System/Library/Fonts, /Library/Fonts, ~/Library/Fonts
      Windows  C:\\Windows\\Fonts

   `GG_SYSTEM_FONT_DIRS`（`os.pathsep` 分隔）可以覆盖这份平台默认值——容器里
   指向空目录，就能验证「没有字体」时的可操作报错。

   支持 TTF / OTF / TTC / OTC；TTC 集合取第一个 face（skia `MakeFromFile()` 与
   HarfBuzz `Face(bytes)` 的缺省行为一致，字形覆盖不受影响）。

`FONT_FAMILIES` 同时给出文件名 → 字族名的映射：浏览器端（CanvasKit
`TypefaceFontProvider.registerFont`）与 TS SVG 序列化的 `font-family` 用的就是
这里的名字，不要在别处另写一份。

系统模式下不再硬绑 `Arimo`：请求的族名精确匹配不到时，按「同族任意字面 →
同类首个可用字体（sans / serif / mono / CJK / emoji）」降级。`strict` 只对
受管路径有意义（`GG_FONT_DIR` 显式给定时仍要求受管文件名齐全，测试与快照
逐字节复现靠它）。宽度始终由渲染端实测（`ggskia.text.ShaperMetrics` 走
HarfBuzz），预生成的 `metrics_table_v2.bin` 仍只服务 Pyodide。
"""

from __future__ import annotations

import hashlib
import os
import struct
import sys
import warnings
from dataclasses import dataclass
from pathlib import Path

from ggcore.metrics.faces import (
    FAMILY_FACES,
    FontFaceError,
    ResolvedFace,
    available_styles,
    canonical_family,
    resolve_face,
    style_name,
)
from ggcore.metrics.rules import DEFAULT_FONT_STACK, FONT_FAMILIES

__all__ = [
    "DEFAULT_FONT_STACK",
    "MANAGED_FONTS",
    "FontCatalog",
    "FontFaceError",
    "FontNotFound",
    "ManagedFont",
    "ResolvedFace",
    "default_font_dir",
    "system_font_dirs",
    "warn_missing_cjk",
    "warn_missing_emoji_outline",
]


@dataclass(frozen=True)
class ManagedFont:
    """仓库受管的一个字体文件。"""

    filename: str
    family: str


# 登记在 src/ggcore/metrics/data/rules.json 的受管字体。文件来自 pixi 的
# font-ttf-dejavu / font-ttf-noto / font-ttf-noto-cjk / font-ttf-noto-emoji。
MANAGED_FONTS: dict[str, ManagedFont] = {
    filename: ManagedFont(filename, family) for filename, family in FONT_FAMILIES.items()
}

#: 受管文件名全集（rules.json 只收了一部分字面，faces.py 里有全部）。
_MANAGED_FILENAMES: frozenset[str] = frozenset(MANAGED_FONTS) | frozenset(
    face.filename for faces in FAMILY_FACES.values() for face in faces
)

#: 系统字体文件后缀。
_FONT_SUFFIXES = frozenset({".ttf", ".otf", ".ttc", ".otc"})

#: 探测字体覆盖用的码点：拉丁 / CJK / emoji。
_LATIN_PROBE = 0x41
_CJK_PROBE = 0x4E00
_EMOJI_PROBE = 0x1F600

#: 找不到任何字体时的报错正文（可执行、不是堆栈文体）。
_NO_FONTS_MESSAGE = (
    "gg4py 找不到任何可用字体，PNG / SVG / PDF 画不出来。任选一条修复：\n"
    "  Debian / Ubuntu:  sudo apt install fonts-dejavu-core\n"
    "  pixi 环境:        pixi add font-ttf-dejavu\n"
    "  pip:              pip install 'gg4py[render]'，并确认系统装有一套字体\n"
    "也可以把 GG_FONT_DIR 指向受管字体目录，或用 GG_SYSTEM_FONT_DIRS "
    "指定系统字体搜索目录。"
)

#: 系统里没有 CJK 字体时的提示（只警告一次，每天画图不必重复刷屏）。
_NO_CJK_MESSAGE = (
    "gg4py 没找到中文字体：中文标签会画成方框。修复：\n"
    "  Debian / Ubuntu:  sudo apt install fonts-noto-cjk\n"
    "  pixi 环境:        pixi add font-ttf-noto-cjk"
)

#: 矢量后端只找到彩色位图 emoji 时的提示（SIL-1133）。
_NO_EMOJI_OUTLINE_MESSAGE = (
    "gg4py 没找到能出矢量轮廓的 emoji 字体：SVG / PDF 需要单色 Noto Emoji，"
    "这些 emoji 会被跳过（显示为空或方框）。修复：\n"
    "  pixi 环境:        pixi add font-ttf-noto-emoji\n"
    "  其它平台:         安装 Noto Emoji（单色轮廓版，不是 Noto Color Emoji）\n"
    "只装 Noto Color Emoji 时 PNG 输出正常——彩色位图在 SVG / PDF 里没有轮廓可用。"
)

_CJK_WARNED = False
_EMOJI_OUTLINE_WARNED = False


class FontNotFound(LookupError):
    """字体目录或字体文件缺失。"""


def system_font_dirs() -> tuple[Path, ...]:
    """当前平台的系统字体目录（`GG_SYSTEM_FONT_DIRS` 可覆盖）。

    只返回路径，不检查存在性：调用方按顺序扫描，目录不存在直接跳过。
    """
    override = os.environ.get("GG_SYSTEM_FONT_DIRS")
    if override is not None:
        return tuple(Path(item).expanduser() for item in override.split(os.pathsep) if item.strip())
    if sys.platform == "darwin":
        return (
            Path("/System/Library/Fonts"),
            Path("/Library/Fonts"),
            Path.home() / "Library" / "Fonts",
        )
    if os.name == "nt":  # pragma: no cover - 只在 Windows 上走
        root = os.environ.get("SystemRoot", r"C:\Windows")
        user_fonts = Path.home() / "AppData" / "Local" / "Microsoft" / "Windows" / "Fonts"
        return (Path(root) / "Fonts", user_fonts)
    return (
        Path("/usr/share/fonts"),
        Path("/usr/local/share/fonts"),
        Path.home() / ".local" / "share" / "fonts",
    )


def default_font_dir() -> Path:
    """按 `GG_FONT_DIR` → `$CONDA_PREFIX/fonts` 的顺序定位受管字体目录。"""
    override = os.environ.get("GG_FONT_DIR")
    if override:
        return Path(override)
    prefix = os.environ.get("CONDA_PREFIX")
    if prefix:
        return Path(prefix) / "fonts"
    raise FontNotFound(
        "no managed font directory: set GG_FONT_DIR or run through `pixi run`, "
        "which sets CONDA_PREFIX (docs/notes/metrics-ledger.md · M0-7)"
    )


def _has_managed_fonts(directory: Path) -> bool:
    try:
        return any(entry in _MANAGED_FILENAMES for entry in os.listdir(directory))
    except OSError:
        return False


def _managed_root_or_none() -> Path | None:
    """受管字体目录；`GG_FONT_DIR` 显式给出时永远走受管（哪怕目录是空的）。

    `$CONDA_PREFIX/fonts` 只在目录里确实有受管字体时才算命中：从 conda 的
    Python 里 `pip install gg4py` 时 `CONDA_PREFIX` 常常存在但没有 `fonts/`，
    这时必须继续找系统字体，而不是报「受管字体缺失」。
    """
    override = os.environ.get("GG_FONT_DIR")
    if override:
        return Path(override)
    prefix = os.environ.get("CONDA_PREFIX")
    if prefix:
        candidate = Path(prefix) / "fonts"
        if candidate.is_dir() and _has_managed_fonts(candidate):
            return candidate
    return None


# ---------------------------------------------------------------------------
# 系统字体：sfnt 解析（只读头部，不解码字形）
# ---------------------------------------------------------------------------


def _u16(data: bytes, offset: int) -> int:
    return struct.unpack_from(">H", data, offset)[0]


def _u32(data: bytes, offset: int) -> int:
    return struct.unpack_from(">I", data, offset)[0]


def _sfnt_face_offsets(fh) -> list[int]:
    """文件里的 sfnt face 偏移；TTC 集合返回全部，单字体返回 `[0]`。"""
    head = fh.read(12)
    if len(head) < 12:
        return []
    if head[:4] == b"ttcf":
        count = _u32(head, 8)
        if not 0 < count <= 64:
            return []
        fh.seek(12)
        data = fh.read(4 * count)
        if len(data) < 4 * count:
            return []
        return [_u32(data, 4 * index) for index in range(count)]
    if head[:4] in (b"\x00\x01\x00\x00", b"OTTO", b"true", b"typ1"):
        return [0]
    return []


def _sfnt_tables(fh, offset: int) -> dict[bytes, tuple[int, int]]:
    fh.seek(offset)
    header = fh.read(12)
    if len(header) < 12:
        return {}
    count = _u16(header, 4)
    if not 0 < count <= 512:
        return {}
    records = fh.read(count * 16)
    tables: dict[bytes, tuple[int, int]] = {}
    for index in range(count):
        base = index * 16
        if base + 16 > len(records):
            break
        tables[records[base : base + 4]] = (_u32(records, base + 8), _u32(records, base + 12))
    return tables


def _decode_name(platform_id: int, raw: bytes) -> str:
    if platform_id in (0, 3):
        text = raw.decode("utf-16-be", errors="ignore")
    else:
        text = raw.decode("mac_roman", errors="ignore")
    return text.replace("\x00", "").strip()


def _name_records(data: bytes) -> dict[int, str]:
    """name 表 → {nameID: 文本}（同一 nameID 取最优平台/语言的那条）。"""
    if len(data) < 6:
        return {}
    count = _u16(data, 2)
    string_offset = _u16(data, 4)
    best: dict[int, tuple[int, str]] = {}
    for index in range(count):
        base = 6 + index * 12
        if base + 12 > len(data):
            break
        platform_id, _, language_id, name_id, length, offset = struct.unpack_from(
            ">HHHHHH", data, base
        )
        if name_id not in (1, 2, 6, 16, 17):
            continue
        start = string_offset + offset
        raw = data[start : start + length]
        if not raw:
            continue
        text = _decode_name(platform_id, raw)
        if not text:
            continue
        if platform_id == 3 and language_id == 0x409:
            rank = 4
        elif platform_id == 3:
            rank = 3
        elif platform_id == 0:
            rank = 2
        elif platform_id == 1 and language_id == 0:
            rank = 1
        else:
            rank = 0
        current = best.get(name_id)
        if current is None or rank > current[0]:
            best[name_id] = (rank, text)
    return {name_id: text for name_id, (_, text) in best.items()}


def _cmap_priority(platform_id: int, encoding_id: int) -> int:
    return {
        (3, 10): 4,
        (0, 6): 4,
        (0, 4): 3,
        (3, 1): 2,
        (0, 3): 2,
        (0, 2): 1,
        (3, 0): 1,
        (0, 1): 0,
        (1, 0): 0,
    }.get((platform_id, encoding_id), -1)


def _cmap_has(data: bytes, offset: int, codepoint: int) -> bool:
    """子表是否把 codepoint 映到非 0 字形（format 0 / 4 / 6 / 12）。"""
    if offset + 4 > len(data):
        return False
    fmt = _u16(data, offset)
    if fmt == 0:
        position = offset + 6 + codepoint
        return codepoint < 256 and position < len(data) and data[position] != 0
    if fmt == 4:
        if offset + 14 > len(data):
            return False
        seg_count_x2 = _u16(data, offset + 6)
        if seg_count_x2 == 0:
            return False
        segments = seg_count_x2 // 2
        end_base = offset + 14
        start_base = end_base + seg_count_x2 + 2
        delta_base = start_base + seg_count_x2
        range_base = delta_base + seg_count_x2
        if range_base + seg_count_x2 > len(data):
            return False
        low, high, index = 0, segments - 1, None
        while low <= high:
            middle = (low + high) // 2
            if codepoint <= _u16(data, end_base + middle * 2):
                index = middle
                high = middle - 1
            else:
                low = middle + 1
        if index is None:
            return False
        start = _u16(data, start_base + index * 2)
        if codepoint < start:
            return False
        delta = struct.unpack_from(">h", data, delta_base + index * 2)[0]
        range_offset = _u16(data, range_base + index * 2)
        if range_offset == 0:
            gid = (codepoint + delta) & 0xFFFF
        else:
            address = range_base + index * 2 + range_offset + 2 * (codepoint - start)
            if address + 2 > len(data):
                return False
            gid = _u16(data, address)
            if gid != 0:
                gid = (gid + delta) & 0xFFFF
        return gid != 0
    if fmt == 6:
        if offset + 10 > len(data):
            return False
        first = _u16(data, offset + 6)
        count = _u16(data, offset + 8)
        if first <= codepoint < first + count:
            position = offset + 10 + (codepoint - first) * 2
            return position + 2 <= len(data) and _u16(data, position) != 0
        return False
    if fmt == 12:
        if offset + 16 > len(data):
            return False
        groups = _u32(data, offset + 12)
        for index in range(min(groups, 1 << 16)):
            base = offset + 16 + index * 12
            if base + 12 > len(data):
                return False
            start, end, start_gid = struct.unpack_from(">III", data, base)
            if start <= codepoint <= end:
                return start_gid + (codepoint - start) != 0
        return False
    return False


def _cmap_coverage(fh, tables: dict[bytes, tuple[int, int]]) -> set[str]:
    cmap = tables.get(b"cmap")
    if cmap is None:
        return set()
    fh.seek(cmap[0])
    data = fh.read(min(cmap[1], 4 << 20))
    if len(data) < 4:
        return set()
    count = _u16(data, 2)
    subtables: list[tuple[int, int]] = []
    for index in range(min(count, 256)):
        base = 4 + index * 8
        if base + 8 > len(data):
            break
        subtables.append(
            (_cmap_priority(_u16(data, base), _u16(data, base + 2)), _u32(data, base + 4))
        )
    subtables.sort(key=lambda item: -item[0])
    probes = (("latin", _LATIN_PROBE), ("cjk", _CJK_PROBE), ("emoji", _EMOJI_PROBE))
    covered: set[str] = set()
    visited: set[int] = set()
    for _, offset in subtables:
        if offset in visited:
            continue
        visited.add(offset)
        for tag, codepoint in probes:
            if tag not in covered and _cmap_has(data, offset, codepoint):
                covered.add(tag)
        if len(covered) == len(probes):
            break
    return covered


def _weight_axis(fh, entry: tuple[int, int]) -> tuple[int, int] | None:
    """`fvar` 的 `wght` 轴范围（设计单位）；没有就是 None。"""
    offset, length = entry
    if length < 16:
        return None
    fh.seek(offset)
    data = fh.read(min(length, 1 << 20))
    if len(data) < 16:
        return None
    axes_offset = _u16(data, 4)
    axis_count = _u16(data, 8)
    axis_size = _u16(data, 10)
    if not 0 < axis_count <= 64 or not 16 <= axis_size <= 64:
        return None
    for index in range(axis_count):
        base = axes_offset + index * axis_size
        if base + 20 > len(data):
            break
        if data[base : base + 4] == b"wght":
            low, _default, high = struct.unpack_from(">iii", data, base + 4)
            return (round(low / 65536), round(high / 65536))
    return None


@dataclass(frozen=True, slots=True)
class _SystemFace:
    """系统字体里的一个 face（TTC 取第一个）。`filename` 就是文件路径。"""

    path: Path
    family: str
    subfamily: str
    weight: int = 400
    italic: bool = False
    weight_axis: tuple[int, int] | None = None
    has_outline: bool = False
    has_bitmap: bool = False
    covers_latin: bool = False
    covers_cjk: bool = False
    covers_emoji: bool = False

    @property
    def filename(self) -> str:
        return str(self.path)

    @property
    def effective_weight(self) -> int:
        return self.weight

    @property
    def serif_like(self) -> bool:
        lowered = f"{self.family} {self.subfamily}".lower()
        return "serif" in lowered and "sans" not in lowered

    @property
    def mono_like(self) -> bool:
        lowered = f"{self.family} {self.subfamily}".lower()
        return any(token in lowered for token in ("mono", "courier", "console"))

    def matches_weight(self, weight: int) -> bool:
        if self.weight_axis is not None:
            low, high = self.weight_axis
            return low <= weight <= high
        return abs(self.weight - weight) < 1


def _sfnt_has_outline(path: Path) -> bool:
    """文件是否自带矢量轮廓（`glyf` / `CFF` / `CFF2`）。

    CBDT / sbix 彩色位图 emoji（Noto Color Emoji）没有这些表，`Font.getPath()`
    取不到字形；矢量后端据此判断 emoji 能不能画出来（SIL-1133）。
    """
    try:
        with path.open("rb") as fh:
            offsets = _sfnt_face_offsets(fh)
            if not offsets:
                return False
            tables = _sfnt_tables(fh, offsets[0])
    except OSError:  # pragma: no cover - 权限 / 坏链接
        return False
    return b"glyf" in tables or b"CFF " in tables or b"CFF2" in tables


def _parse_font_file(path: Path) -> _SystemFace | None:
    with path.open("rb") as fh:
        offsets = _sfnt_face_offsets(fh)
        if not offsets:
            return None
        tables = _sfnt_tables(fh, offsets[0])
        if not tables:
            return None
        names: dict[int, str] = {}
        name_table = tables.get(b"name")
        if name_table is not None and name_table[1] >= 6:
            fh.seek(name_table[0])
            names = _name_records(fh.read(min(name_table[1], 1 << 20)))
        family = (names.get(16) or names.get(1) or names.get(6) or path.stem).strip()
        subfamily = (names.get(17) or names.get(2) or "").strip()
        if not family:
            family = path.stem

        lowered = f"{family} {subfamily}".lower()
        italic = "italic" in lowered or "oblique" in lowered
        weight = 700 if "bold" in lowered else 400
        weight_axis = None

        os2 = tables.get(b"OS/2")
        if os2 is not None:
            fh.seek(os2[0])
            data = fh.read(min(os2[1], 96))
            if len(data) >= 6:
                us_weight = _u16(data, 4)
                if 1 <= us_weight <= 1000:
                    weight = us_weight
            if len(data) >= 64:
                selection = _u16(data, 62)
                if selection & 0x01 or selection & 0x200:
                    italic = True
                if selection & 0x20:
                    weight = max(weight, 700)

        head = tables.get(b"head")
        if head is not None:
            fh.seek(head[0])
            data = fh.read(min(head[1], 54))
            if len(data) >= 46:
                mac_style = _u16(data, 44)
                if mac_style & 0x01:
                    weight = max(weight, 700)
                if mac_style & 0x02:
                    italic = True

        post = tables.get(b"post")
        if post is not None:
            fh.seek(post[0])
            data = fh.read(min(post[1], 8))
            if len(data) >= 8:
                angle = struct.unpack_from(">i", data, 4)[0] / 65536.0
                if angle <= -5:
                    italic = True

        fvar = tables.get(b"fvar")
        if fvar is not None:
            weight_axis = _weight_axis(fh, fvar)

        covered = _cmap_coverage(fh, tables)
        return _SystemFace(
            path=path,
            family=family,
            subfamily=subfamily,
            weight=weight,
            italic=italic,
            weight_axis=weight_axis,
            has_outline=b"glyf" in tables or b"CFF " in tables or b"CFF2" in tables,
            has_bitmap=b"CBDT" in tables or b"sbix" in tables,
            covers_latin="latin" in covered,
            covers_cjk="cjk" in covered,
            covers_emoji="emoji" in covered,
        )


@dataclass(frozen=True, slots=True)
class _SystemIndex:
    """系统字体索引：族 → 字面、按用途分好的回退池。"""

    faces: tuple[_SystemFace, ...]
    families: dict[str, tuple[_SystemFace, ...]]
    by_path: dict[str, _SystemFace]
    sans: tuple[_SystemFace, ...]
    serif: tuple[_SystemFace, ...]
    mono: tuple[_SystemFace, ...]
    cjk: tuple[_SystemFace, ...]
    emoji: tuple[_SystemFace, ...]
    emoji_color: tuple[_SystemFace, ...]
    emoji_outline: tuple[_SystemFace, ...]


def _build_system_index(directories: tuple[Path, ...]) -> _SystemIndex:
    paths: set[Path] = set()
    for directory in directories:
        if not directory.is_dir():
            continue
        try:
            for path in directory.rglob("*"):
                if path.suffix.lower() in _FONT_SUFFIXES and path.is_file():
                    paths.add(path)
        except OSError:  # pragma: no cover - 权限 / 坏链接
            continue
    faces: list[_SystemFace] = []
    for path in sorted(paths, key=lambda item: str(item)):
        try:
            face = _parse_font_file(path)
        except (OSError, struct.error, ValueError):
            continue
        if face is not None:
            faces.append(face)

    families: dict[str, list[_SystemFace]] = {}
    for face in faces:
        families.setdefault(face.family.strip().lower(), []).append(face)

    def pure_latin(face: _SystemFace) -> bool:
        return face.covers_latin and not face.covers_cjk

    def pick(predicate) -> tuple[_SystemFace, ...]:
        return tuple(face for face in faces if predicate(face))

    def emoji_font(face: _SystemFace) -> bool:
        # DejaVu 这类拉丁字族自带几个单色 emoji（U+1F600 / U+2764），但它们不是
        # emoji 字体：把它们算进 emoji 池会掩盖「宿主只装了彩色位图 emoji」这个
        # 事实，矢量导出就静默丢字形（SIL-1133）。emoji 池只收族名含 emoji 的。
        return "emoji" in face.family.lower()

    sans = pick(lambda face: pure_latin(face) and not face.serif_like and not face.mono_like)
    if not sans:
        sans = pick(lambda face: face.covers_latin and not face.serif_like and not face.mono_like)
    if not sans:
        sans = pick(lambda face: face.covers_latin)
    serif = pick(lambda face: pure_latin(face) and face.serif_like and not face.mono_like)
    if not serif:
        serif = pick(lambda face: face.covers_latin and face.serif_like)
    if not serif:
        serif = sans
    mono = pick(lambda face: pure_latin(face) and face.mono_like)
    if not mono:
        mono = pick(lambda face: face.covers_latin and face.mono_like)
    if not mono:
        mono = sans
    cjk = pick(lambda face: face.covers_cjk)
    emoji = pick(lambda face: face.covers_emoji and emoji_font(face))
    return _SystemIndex(
        faces=tuple(faces),
        families={name: tuple(items) for name, items in families.items()},
        by_path={face.filename: face for face in faces},
        sans=sans,
        serif=serif,
        mono=mono,
        cjk=cjk,
        emoji=emoji,
        emoji_color=pick(lambda face: face.covers_emoji and face.has_bitmap and emoji_font(face)),
        emoji_outline=pick(
            lambda face: face.covers_emoji and face.has_outline and emoji_font(face)
        ),
    )


_INDEX_CACHE: dict[tuple[tuple[str, int], ...], _SystemIndex] = {}


def _system_index() -> _SystemIndex:
    directories = system_font_dirs()
    key: list[tuple[str, int]] = []
    for directory in directories:
        try:
            stamp = directory.stat().st_mtime_ns
        except OSError:
            stamp = -1
        key.append((str(directory), stamp))
    cache_key = tuple(key)
    cached = _INDEX_CACHE.get(cache_key)
    if cached is None:
        cached = _build_system_index(directories)
        _INDEX_CACHE.clear()
        _INDEX_CACHE[cache_key] = cached
    return cached


def _classify_family(family: str) -> str:
    """族名 → 回退池：`cjk` / `emoji` / `serif` / `mono` / `sans`。"""
    lowered = family.strip().lower()
    if "emoji" in lowered:
        return "emoji"
    if any(
        token in lowered
        for token in (
            "cjk",
            "han",
            "hei",
            "song",
            "ming",
            "kai",
            "yahei",
            "simsun",
            "simhei",
            "pingfang",
            "hiragino",
            "gothic",
            "mincho",
            "wenquanyi",
        )
    ):
        return "cjk"
    if "mono" in lowered or "courier" in lowered or "console" in lowered:
        return "mono"
    if "serif" in lowered and "sans" not in lowered:
        return "serif"
    return "sans"


def warn_missing_cjk() -> None:
    """文本含 CJK 却没有字面覆盖它时告警（每次运行只响一次）。

    只在**排版实际用到的文本**上调用（`ggskia.text.TextShaper.runs`）：单纯构建
    回退栈（其中本来就有 CJK 字族）不算「用户画了中文」，否则纯 ASCII 图在没装
    CJK 字体的宿主上也会刷告警（SIL-1133）。
    """
    global _CJK_WARNED
    if _CJK_WARNED:
        return
    _CJK_WARNED = True
    warnings.warn(_NO_CJK_MESSAGE, RuntimeWarning, stacklevel=4)


def warn_missing_emoji_outline() -> None:
    """矢量后端（SVG / PDF）只拿到彩色位图 emoji 时告警（每次运行只响一次）。

    判据是「排版后的 run 落在了没有轮廓的 emoji 字面上」（`TextShaper.runs`）：
    CBDT/sbix 位图字体没有 `glyf`/`CFF`，`Font.getPath()` 取不到字形，SVG / PDF
    里这些 emoji 会被跳过。PNG 走同一份位图，不受影响。
    """
    global _EMOJI_OUTLINE_WARNED
    if _EMOJI_OUTLINE_WARNED:
        return
    _EMOJI_OUTLINE_WARNED = True
    warnings.warn(_NO_EMOJI_OUTLINE_MESSAGE, RuntimeWarning, stacklevel=4)


def _pick_face(faces: tuple[_SystemFace, ...], weight: int, italic: bool) -> _SystemFace | None:
    """同族/同池里选字面：斜体优先 → 字重精确 → 最近 → 任意字面。"""
    if not faces:
        return None
    priority: list[tuple[_SystemFace, ...]] = []
    if italic:
        priority.append(tuple(face for face in faces if face.italic))
    priority.append(tuple(face for face in faces if not face.italic))
    priority.append(faces)
    for group in priority:
        if not group:
            continue
        for face in group:
            if face.matches_weight(weight):
                return face
        return min(group, key=lambda face: abs(face.effective_weight - weight))
    return faces[0]


def _resolved_from_system(face: _SystemFace, weight: int) -> ResolvedFace:
    wanted = int(weight)
    if face.weight_axis is not None:
        low, high = face.weight_axis
        if low <= wanted <= high:
            variation = None if wanted == face.weight else wanted
            return ResolvedFace(face.family, face.filename, wanted, face.italic, variation)
    return ResolvedFace(face.family, face.filename, face.weight, face.italic)


def _resolve_system(index: _SystemIndex, family: str, weight: int, italic: bool) -> ResolvedFace:
    requested = family.strip()
    faces = index.families.get(requested.lower())
    if faces:
        picked = _pick_face(faces, int(weight), bool(italic))
        if picked is not None:
            return _resolved_from_system(picked, weight)

    kind = _classify_family(requested)
    if kind == "emoji":
        lowered = requested.lower()
        if "color" in lowered:
            pool = index.emoji_color or index.emoji
        elif "emoji" in lowered:
            # 请求单色轮廓（SVG / PDF）时，没有 outline 字面就退到彩色位图——
            # **不要**退到整个 emoji 池：那个池里 DejaVu 这类自带少量单色 emoji
            # 的拉丁字体排在前面，会把真正缺轮廓的情况掩盖掉（SIL-1133）。
            pool = index.emoji_outline or index.emoji_color or index.emoji
        else:  # pragma: no cover - 分类不会到这里
            pool = index.emoji
    else:
        pool = getattr(index, kind, ())
    # 缺 CJK 不再在这里告警：回退栈构建时每个字族都会解析一次，纯 ASCII 图也会
    # 走到这个分支（SIL-1133）。告警改由 `ggskia.text.TextShaper.runs` 按实际
    # 文本触发，`warn_missing_cjk()` 只在「文本含 CJK 且无字面覆盖」时被调用。
    if not pool and kind in ("serif", "mono"):
        pool = index.sans
    if not pool:
        pool = index.sans
    picked = _pick_face(pool, int(weight), bool(italic))
    if picked is not None:
        return _resolved_from_system(picked, weight)
    raise FontNotFound(_NO_FONTS_MESSAGE)


class FontCatalog:
    """字体的统一入口：路径、字族名、字面解析、字节、sha256。

    受管模式（`root` / `GG_FONT_DIR` / `$CONDA_PREFIX/fonts` 命中）与系统模式
    （扫描操作系统字体目录）共享同一套方法；`root` 在系统模式下是 `None`。
    """

    def __init__(self, root: str | os.PathLike[str] | None = None) -> None:
        self._sha256: dict[str, str] = {}
        self._resolved: dict[tuple[str, int, bool], ResolvedFace] = {}
        self._outline: dict[str, bool] = {}
        self._has_cjk: bool | None = None
        self._system: _SystemIndex | None = None
        self._managed = True
        if root is not None:
            self.root: Path | None = Path(root)
            if not self.root.is_dir():
                raise FontNotFound(f"font directory does not exist: {self.root}")
        else:
            managed = _managed_root_or_none()
            if managed is not None:
                self.root = managed
                if not managed.is_dir():
                    raise FontNotFound(f"font directory does not exist: {managed}")
            else:
                self.root = None
                self._managed = False
                self._system = _system_index()
                if not self._system.faces:
                    raise FontNotFound(_NO_FONTS_MESSAGE)

    @property
    def managed(self) -> bool:
        """当前是否走受管字体目录（系统字体模式为 False）。"""
        return self._managed

    @property
    def has_cjk(self) -> bool:
        """字体来源里有没有能覆盖 CJK 的字面。

        系统模式看扫描结果（`_SystemIndex.cjk`）；受管模式看 `Noto Sans CJK SC`
        的字面文件是否在目录里（正常 pixi 环境恒为 True，`GG_FONT_DIR` 指到不完整
        目录时也可能为 False）。告警路径用它做快路：宿主本来就有 CJK 字体时不必
        逐字符查 cmap（SIL-1133）。
        """
        if self._has_cjk is None:
            if self._system is not None:
                self._has_cjk = bool(self._system.cjk)
            else:
                self._has_cjk = any(
                    self.exists(face.filename) for face in FAMILY_FACES.get("Noto Sans CJK SC", ())
                )
        return self._has_cjk

    # --- 路径 / 字节 ------------------------------------------------------

    def path(self, filename: str) -> Path:
        if self._managed:
            assert self.root is not None
            path = self.root / filename
            if not path.is_file():
                raise FontNotFound(f"managed font missing: {path}")
            return path
        path = Path(filename)
        if path.is_file():
            return path
        raise FontNotFound(f"system font missing: {filename}")

    def exists(self, filename: str) -> bool:
        if self._managed:
            assert self.root is not None
            return (self.root / filename).is_file()
        return (
            filename in (self._system.by_path if self._system is not None else {})
            or Path(filename).is_file()
        )

    def read(self, filename: str) -> bytes:
        return self.path(filename).read_bytes()

    def has_outline(self, filename: str) -> bool:
        """该字体文件是否自带矢量轮廓（`glyf` / `CFF` / `CFF2`）。

        矢量后端（SVG / PDF）用 `Font.getPath()` 取字形；CBDT / sbix 彩色位图
        emoji 没有轮廓表，取不到字形（SIL-1133）。受管模式读文件头，系统模式
        用扫描时已经解析好的 `has_outline`。
        """
        cached = self._outline.get(filename)
        if cached is None:
            if self._system is not None and filename in self._system.by_path:
                cached = self._system.by_path[filename].has_outline
            else:
                try:
                    cached = _sfnt_has_outline(self.path(filename))
                except (FontNotFound, OSError):  # pragma: no cover - 缺文件已在上游报错
                    cached = False
            self._outline[filename] = cached
        return cached

    def family(self, filename: str) -> str:
        managed = MANAGED_FONTS.get(filename)
        if managed is not None:
            return managed.family
        # 字面文件（-Bold / -Italic …）在 faces.py 里登记，rules.json 只收了一部分
        # 常用文件名；两条声明都查一遍，避免 catalog.family() 返回文件主干名。
        for faces in FAMILY_FACES.values():
            for face in faces:
                if face.filename == filename:
                    return face.family
        if self._system is not None:
            face = self._system.by_path.get(filename)
            if face is not None:
                return face.family
        # 未登记的文件按主干名兜底，保证两端至少拿到同一个名字。
        return Path(filename).stem

    # --- 字面解析（M1 文字测量） -----------------------------------------

    def resolve(
        self,
        family: str,
        weight: int = 400,
        italic: bool = False,
        *,
        strict: bool = True,
    ) -> ResolvedFace:
        """字族 + 字重 + 斜体 → 字体文件。

        受管模式按 `faces.py` 的静态字面表解析，缺文件直接报错（`strict` 保留给
        测试与快照路径）。系统模式按「族名精确匹配 → 同族任意字面 → 同类首个
        可用字体」降级，`strict` 不参与——pip 用户的机器上不存在受管文件名。
        """
        if self._system is not None:
            key = (family.strip().lower(), int(weight), bool(italic))
            cached = self._resolved.get(key)
            if cached is None:
                cached = _resolve_system(self._system, family, weight, italic)
                self._resolved[key] = cached
            return cached
        resolved = resolve_face(family, weight, italic, strict=strict)
        if not self.exists(resolved.filename):
            raise FontNotFound(
                f"managed font missing for {resolved.family} "
                f"({resolved.style}): {self.root / resolved.filename}"
            )
        return resolved

    def styles(self, family: str) -> tuple[str, ...]:
        """该字族可用的字面名；系统模式下按扫描到的字面给出。"""
        if self._system is not None:
            faces = self._system.families.get(family.strip().lower())
            if faces:
                out: list[str] = []
                for face in faces:
                    names = [style_name(face.weight, face.italic)]
                    if (
                        face.weight_axis is not None
                        and face.weight_axis[0] <= 700 <= (face.weight_axis[1])
                    ):
                        names.append(f"{style_name(700, face.italic)}（wght=700）")
                    for name in names:
                        if name not in out:
                            out.append(name)
                return tuple(out)
            return ()
        return available_styles(family)

    def is_managed_family(self, family: str) -> bool:
        return canonical_family(family) is not None

    def sha256(self, filename: str) -> str:
        if filename not in self._sha256:
            self._sha256[filename] = hashlib.sha256(self.read(filename)).hexdigest()
        return self._sha256[filename]

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        root = str(self.root) if self.root is not None else "<system>"
        return f"FontCatalog(root={root!r})"
