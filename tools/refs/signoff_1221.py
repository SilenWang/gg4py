#!/usr/bin/env python
"""SIL-1236 · SIL-1221 的 8 例签收基线（自渲染，不是源站截图）。

    pixi run examples:sil1209:refs:1221-manifest

1221 已 `done`，B2 收口要补它的两条 T3 证据腿：双渲染器（已由
`pixi run examples:parity -- --component geom` 交付）与源站截图人工签收。

本工具只做后者能机器化的部分：把 8 例重画成 288×216 px 的 PNG，记录 sha256 /
像素尺寸，并写 `examples/sil1209/refs/manifest-1221.json`。**源站截图没有入库**
（仓库里没有这 8 例的源站图 URL，第三方资产也不进仓库），所以每例的
`signoff` 都是 `pending_manual`、`source_url` 为 `null`；这些 PNG 是并置基线，
**不是源站截图，也不构成已签收**。人工补齐源站图后，把 URL / sha256 / 结论填进
同一份 manifest 即可。
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import struct
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

EXAMPLES = REPO / "examples" / "sil1209"
REFS = EXAMPLES / "refs"
MANIFEST = REFS / "manifest-1221.json"

#: 8 例的行号（SIL-1196 清单：likert / bump ×3 / 比例圆 / 半圆 / 饼矩阵 / 多类型饼）。
ROWS = (95, 107, 108, 109, 122, 123, 128, 156)
SIZE_IN = (4.0, 3.0)


def _load(module: str) -> Any:
    path = EXAMPLES / f"{module}.py"
    spec = importlib.util.spec_from_file_location(f"sil1209_{module}", path)
    if spec is None or spec.loader is None:  # pragma: no cover - 文件不可读时才发生
        raise RuntimeError(f"无法加载 {path}")
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def _size_px(data: bytes) -> tuple[int, int]:
    return struct.unpack(">II", data[16:24])


def build_manifest() -> dict[str, Any]:
    from gg4py import ggsave

    example = _load("geom_1221")
    entries: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="sil1221-signoff-") as temporary:
        directory = Path(temporary)
        for row in ROWS:
            path = directory / f"{row}-{example.SLUGS[row]}.png"
            ggsave(example.PLOTS[row](), path, width=SIZE_IN[0], height=SIZE_IN[1], dpi=72)
            data = path.read_bytes()
            width, height = _size_px(data)
            entries.append(
                {
                    "row": row,
                    "slug": example.SLUGS[row],
                    "self_png": f".pixi/sil1221/{row}-{example.SLUGS[row]}.png",
                    "self_png_sha256": hashlib.sha256(data).hexdigest(),
                    "size_px": [width, height],
                    "source_url": None,
                    "source_sha256": None,
                    "signoff": "pending_manual",
                    "note": "自渲染基线，不是源站截图；源站图未取得，签收待人工",
                }
            )
    return {
        "signature": "sil1221-signoff/1",
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "component": "B2-GEOM (SIL-1221)",
        "tier": "T3",
        "dual_renderer": "pixi run examples:parity -- --component geom（8/8 pass）",
        "source_screenshots": "unavailable（仓库无源站 URL；第三方资产不入库）",
        "entries": entries,
    }


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    path = Path(args[0]) if args else MANIFEST
    manifest = build_manifest()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {path}（{len(manifest['entries'])} 例，全部 signoff=pending_manual）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
