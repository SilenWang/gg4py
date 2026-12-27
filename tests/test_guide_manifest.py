"""`tools/docs/guide_manifest.py` 的自测（SIL-1390：manifest 门禁的口径）。

门禁本体挂在 `pixi run check` 的 `docs:guide:manifest:check` 里；这里钉两件事：

1. 真仓库的 `docs/guide/manifest.json` 与页面 / index 页面表一致（通过）；
2. 各类漂移（缺页、title 与 H1 不符、页面表漏行、坏 id、清单缺字段）必须判红。
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_tool():
    path = ROOT / "tools" / "docs" / "guide_manifest.py"
    spec = importlib.util.spec_from_file_location("guide_manifest", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


manifest_tool = _load_tool()


def test_real_repo_manifest_is_consistent() -> None:
    assert manifest_tool.validate(ROOT) == []


def _plant(tmp_path: Path) -> Path:
    """一个最小合法树：index（页面表含 a.md）+ a.md + manifest。"""
    guide = tmp_path / "docs" / "guide"
    guide.mkdir(parents=True)
    (guide / "index.md").write_text(
        "# 索引\n\n## 页面\n\n| 页面 | 模块 | 内容 |\n| --- | --- | --- |\n"
        "| [`a.md`](a.md) | A | A 页 |\n\n## 下一节\n",
        encoding="utf-8",
    )
    (guide / "a.md").write_text("# A 页\n\n正文。\n", encoding="utf-8")
    _write_manifest(
        tmp_path,
        {
            "schemaVersion": 1,
            "locale": "zh-CN",
            "documents": [
                {"id": "index", "title": "索引", "path": "docs/guide/index.md"},
                {"id": "a", "title": "A 页", "path": "docs/guide/a.md", "summary": "A 页"},
            ],
        },
    )
    return tmp_path


def _write_manifest(tmp_path: Path, manifest: dict) -> None:
    (tmp_path / "docs" / "guide" / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def test_missing_page_file_is_red(tmp_path: Path) -> None:
    root = _plant(tmp_path)
    (root / "docs" / "guide" / "a.md").unlink()
    problems = manifest_tool.validate(root)
    assert any("不存在" in problem for problem in problems)


def test_title_must_match_h1(tmp_path: Path) -> None:
    root = _plant(tmp_path)
    manifest = json.loads((root / "docs" / "guide" / "manifest.json").read_text(encoding="utf-8"))
    manifest["documents"][1]["title"] = "改了但没改页面"
    _write_manifest(root, manifest)
    problems = manifest_tool.validate(root)
    assert any("H1 不一致" in problem for problem in problems)


def test_index_table_must_match_manifest_order(tmp_path: Path) -> None:
    root = _plant(tmp_path)
    (root / "docs" / "guide" / "a.md").write_text("# A 页\n", encoding="utf-8")
    (root / "docs" / "guide" / "b.md").write_text("# B 页\n", encoding="utf-8")
    manifest = json.loads((root / "docs" / "guide" / "manifest.json").read_text(encoding="utf-8"))
    # 清单加了 b.md，但页面表没加 → 两处必须一起改。
    manifest["documents"].append({"id": "b", "title": "B 页", "path": "docs/guide/b.md"})
    _write_manifest(root, manifest)
    problems = manifest_tool.validate(root)
    assert any("「## 页面」表与 manifest 不一致" in problem for problem in problems)


def test_bad_id_and_missing_field_are_red(tmp_path: Path) -> None:
    root = _plant(tmp_path)
    manifest = json.loads((root / "docs" / "guide" / "manifest.json").read_text(encoding="utf-8"))
    manifest["documents"][1] = {"id": "A", "title": "A 页"}  # 大写 id + 缺 path
    _write_manifest(root, manifest)
    problems = manifest_tool.validate(root)
    assert any("不是小写 slug" in problem for problem in problems)
    assert any("缺字段 path" in problem for problem in problems)


def test_page_missing_from_manifest_is_red(tmp_path: Path) -> None:
    root = _plant(tmp_path)
    (root / "docs" / "guide" / "b.md").write_text("# B 页\n", encoding="utf-8")
    problems = manifest_tool.validate(root)
    assert any("不在清单里" in problem for problem in problems)


def test_h1_inside_code_fence_does_not_count(tmp_path: Path) -> None:
    """代码块里的 `# 注释` 不是 H1：标题提取必须跳过围栏。"""
    titles = manifest_tool.extract_h1_titles("# 真标题\n\n```python\n# 假标题\n```\n")
    assert titles == ["真标题"]
