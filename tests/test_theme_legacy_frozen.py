"""SIL-1233：既有内置主题的解析结果逐字节冻结（纯增量的证据）。

8 个 ggthemes 主题只追加在 `ggcore.theme` 末尾，`ELEMENT_TREE` / 解析器 / 10 个
既有入口一行不改。这里的 sha256 是在**改动前的 main（`1a13fa3`）**上跑

    resolve_theme(theme_x())[name]
    type(...).__name__ + ":" + repr(...)
    （按 `ELEMENT_TREE` 排序拼成一段 UTF-8）

得到的值；断言失败就等于「既有主题的某个元素漂了」。新主题不在这张表里，
它们的数值由 `tests/test_theme_r_parity.py` 的逐元素对拍守。
"""

from __future__ import annotations

import hashlib

import pytest

from ggcore.theme import (
    ELEMENT_TREE,
    resolve_theme,
    theme_bw,
    theme_classic,
    theme_dark,
    theme_gray,
    theme_grey,
    theme_light,
    theme_linedraw,
    theme_minimal,
    theme_test,
    theme_void,
)

#: 改动前（main `1a13fa3`）的逐元素解析结果哈希。
LEGACY_HASHES = {
    "grey": "933eee88a1dada98bdc7645d90a0aa014e4b10f0a587c99106192807c9ac7c49",
    "bw": "56bfc6c6c795fec4991307db7093448800a5b22ae11b64b5debfc88ceea80cbf",
    "minimal": "958dd3165395d96c58ca6504705f46ea5d1fd6e3f8362cb6706b112434ed5e9c",
    "void": "b7b5bca983f647e4a5c2e1f2db8c8e04d1c7dbe4cb2ae51d0246a8cebefb6794",
    "classic": "6f3c27fc88caca7b8daecf68ee8a777b11b635e346224d0fe24eb6cf9916686e",
    "light": "959a27bb4e8c64c988e851152f0e6cdaaf5cd34a7eeda300b092a00021356998",
    "dark": "d6a73a40287a65b0bd5f00b5de0385f2b87b44d69e95f1bc486237a46fdb66f5",
    "linedraw": "22e1bd734d9c8b7d37f88e8c5376ad4b29df2cb842ed1d787e5b17c0ba64bdd9",
    "test": "005b818e30868ec521ba49a0d0ec444c396c4400442967c2f17fef35a680f552",
}

BUILDERS = {
    "grey": theme_grey,
    "gray": theme_gray,
    "bw": theme_bw,
    "classic": theme_classic,
    "light": theme_light,
    "dark": theme_dark,
    "linedraw": theme_linedraw,
    "minimal": theme_minimal,
    "test": theme_test,
    "void": theme_void,
}


def _digest(constructor) -> str:
    resolved = resolve_theme(constructor())
    blob = "\n".join(
        f"{name}={type(resolved[name]).__name__}:{resolved[name]!r}"
        for name in sorted(ELEMENT_TREE)
    ).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


@pytest.mark.parametrize("name", sorted(BUILDERS))
def test_builtin_theme_resolution_is_byte_identical_to_main(name: str) -> None:
    expected = LEGACY_HASHES["grey" if name == "gray" else name]
    assert _digest(BUILDERS[name]) == expected, (
        f"{name} 的逐元素解析结果与改动前不一致；纯增量约束被打破"
    )
