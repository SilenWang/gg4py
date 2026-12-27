#!/usr/bin/env python
"""`docs:guide:manifest:check`：manifest ↔ 页面 ↔ index 页面表的三方门禁（SIL-1390）。

`docs/guide/manifest.json` 是用户文档的机器可读清单（gg4py-gallery 的 MCP 按
`GG4PY_REV` 从 `.cache/gg4py` 同步文档，只靠这份清单发现安装与语法页）。清单一旦
与页面对不上，下游读到的就是坏数据，所以这里把「漂移」挡在 `pixi run check` 里：

1. manifest 本身：`schemaVersion == 1`、`locale == "zh-CN"`、`documents` 非空；
   每条记录恰好是 `{id, title, path, summary?}`，`id` 唯一、是小写 slug 且等于
   文件名的 stem，`path` 相对仓库根、落在 `docs/guide/` 下、以 `.md` 结尾；
2. 页面存在且能提取标题：每个 `path` 必须是真实文件，且文件里恰好有一个 H1
   （围栏代码块里的 `#` 不算），H1 文本与 `title` 逐字相等；
3. 覆盖完整：manifest 的 path 集合 == `docs/guide/*.md` 全集（缺页 / 多页都红）；
4. 与 `index.md` 的「## 页面」表一致：表里按顺序出现的 `.md` 链接 == manifest
   的 path 顺序去掉 `index.md`（index 自身不进页面表）。

新增 / 改名 / 删除页面时，`manifest.json`、页面 H1 与 index 页面表三处要一起改，
任一处漏改这里就红。

用法：
    pixi run docs:guide:manifest:check    # 挂在 `pixi run check` 里
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

GUIDE_DIR = "docs/guide"
MANIFEST_PATH = f"{GUIDE_DIR}/manifest.json"
INDEX_PATH = f"{GUIDE_DIR}/index.md"

#: slug：小写字母 / 数字，连字符分隔，不允许首尾连字符。
_SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_FENCE = re.compile(r"^( {0,3})(?P<fence>`{3,}|~{3,})")
_H1 = re.compile(r"^# (?!#)(?P<title>.+?)\s*$")
#: 页面表行里的相对链接：`[`x.md`](x.md)`。
_TABLE_LINK = re.compile(r"\[[^\]]*\]\((?P<target>[^)\s]+\.md)\)")
_DOC_KEYS = {"id", "title", "path", "summary"}


def _outside_fences(text: str):
    """逐行产出 (行号, 行内容)，围栏代码块内的行不产出（H1 不能在代码块里）。"""
    fence = ""
    for number, line in enumerate(text.splitlines(), start=1):
        match = _FENCE.match(line)
        if match:
            marker = match.group("fence")[0] * 3
            if not fence:
                fence = marker
            elif line.strip().startswith(fence) and set(line.strip()) <= set(fence[0] + " "):
                fence = ""
            continue
        if not fence:
            yield number, line


def extract_h1_titles(text: str) -> list[str]:
    """文档里围栏外的所有 H1 文本（按出现顺序）。"""
    titles: list[str] = []
    for _, line in _outside_fences(text):
        match = _H1.match(line)
        if match:
            titles.append(match.group("title").strip())
    return titles


def parse_index_page_table(text: str) -> list[str]:
    """`index.md`「## 页面」一节里按顺序出现的 `.md` 链接目标（相对 docs/guide/）。"""
    in_section = False
    targets: list[str] = []
    for _, line in _outside_fences(text):
        if line.startswith("## "):
            in_section = line.strip() == "## 页面"
            continue
        if not in_section:
            continue
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        for match in _TABLE_LINK.finditer(stripped):
            targets.append(match.group("target"))
    return targets


def validate(root: Path = ROOT) -> list[str]:
    """校验 manifest 与页面 / index 页面表的一致性，返回问题列表（空 == 通过）。"""
    problems: list[str] = []
    manifest_file = root / MANIFEST_PATH

    if not manifest_file.is_file():
        return [f"{MANIFEST_PATH}: 文件不存在"]
    try:
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        return [f"{MANIFEST_PATH}: JSON 解析失败：{error}"]
    if not isinstance(manifest, dict):
        return [f"{MANIFEST_PATH}: 顶层必须是对象"]

    if manifest.get("schemaVersion") != 1:
        problems.append(f"{MANIFEST_PATH}: schemaVersion 必须是 1")
    if manifest.get("locale") != "zh-CN":
        problems.append(f'{MANIFEST_PATH}: locale 必须是 "zh-CN"')
    documents = manifest.get("documents")
    if not isinstance(documents, list) or not documents:
        return [*problems, f"{MANIFEST_PATH}: documents 必须是非空列表"]

    seen_ids: dict[str, int] = {}
    manifest_paths: list[str] = []
    for position, doc in enumerate(documents):
        where = f"{MANIFEST_PATH} documents[{position}]"
        if not isinstance(doc, dict):
            problems.append(f"{where}: 必须是对象")
            continue
        unknown = set(doc) - _DOC_KEYS
        if unknown:
            problems.append(
                f"{where}: 含未知字段 {sorted(unknown)}（只允许 id/title/path/summary?）"
            )
        for key in ("id", "title", "path"):
            if key not in doc:
                problems.append(f"{where}: 缺字段 {key}")
        summary = doc.get("summary")
        if summary is not None and not isinstance(summary, str):
            problems.append(f"{where}: summary 存在时必须是字符串")
        doc_id = doc.get("id")
        path = doc.get("path")
        if isinstance(doc_id, str):
            if not _SLUG.match(doc_id):
                problems.append(f"{where}: id {doc_id!r} 不是小写 slug")
            if doc_id in seen_ids:
                problems.append(f"{where}: id {doc_id!r} 与 documents[{seen_ids[doc_id]}] 重复")
            else:
                seen_ids[doc_id] = position
        if not isinstance(doc_id, str) or not isinstance(path, str):
            continue
        if path.startswith("/") or ".." in Path(path).parts:
            problems.append(f"{where}: path {path!r} 必须是仓库根的相对路径且不含 ..")
            continue
        if not path.startswith(f"{GUIDE_DIR}/") or not path.endswith(".md"):
            problems.append(f"{where}: path {path!r} 必须在 {GUIDE_DIR}/ 下且以 .md 结尾")
            continue
        if Path(path).name[:-3] != doc_id:
            problems.append(f"{where}: id {doc_id!r} 与文件名 stem 不一致")
        manifest_paths.append(path)

        page = root / path
        if not page.is_file():
            problems.append(f"{where}: 页面 {path} 不存在")
            continue
        titles = extract_h1_titles(page.read_text(encoding="utf-8"))
        if len(titles) != 1:
            problems.append(f"{where}: {path} 应有且只有一个 H1（找到 {len(titles)} 个）")
        elif titles[0] != doc.get("title"):
            problems.append(
                f"{where}: title 与 {path} 的 H1 不一致"
                f"（manifest={doc.get('title')!r}，H1={titles[0]!r}）"
            )

    # 覆盖完整：manifest == docs/guide/*.md 全集。
    on_disk = sorted(p.relative_to(root).as_posix() for p in (root / GUIDE_DIR).glob("*.md"))
    missing = sorted(set(on_disk) - set(manifest_paths))
    if missing:
        problems.append(f"{MANIFEST_PATH}: 以下页面不在清单里：{missing}")
    extra = sorted(set(manifest_paths) - set(on_disk))
    if extra:
        problems.append(f"{MANIFEST_PATH}: 清单里有不存在的页面：{extra}")

    # index 页面表 == manifest 顺序去掉 index.md。
    index_file = root / INDEX_PATH
    if index_file.is_file():
        table = parse_index_page_table(index_file.read_text(encoding="utf-8"))
        table_paths = [f"{GUIDE_DIR}/{target}" for target in table]
        expected = [p for p in manifest_paths if p != INDEX_PATH]
        if table_paths != expected:
            problems.append(
                f"{INDEX_PATH}: 「## 页面」表与 manifest 不一致\n"
                f"  表  : {table_paths}\n"
                f"  manifest: {expected}"
            )
    else:
        problems.append(f"{INDEX_PATH}: 文件不存在")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="校验 docs/guide/manifest.json 与页面 / index 页面表一致"
    )
    parser.add_argument("--root", type=Path, default=ROOT, help="仓库根（缺省：本工具所在仓库）")
    args = parser.parse_args(argv)

    problems = validate(args.root)
    if problems:
        for problem in problems:
            print(f"guide:manifest: FAIL: {problem}", file=sys.stderr)
        return 1
    count = len(json.loads((args.root / MANIFEST_PATH).read_text(encoding="utf-8"))["documents"])
    print(f"guide:manifest: ok（{count} 个页面，与 H1 / index 页面表一致）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
