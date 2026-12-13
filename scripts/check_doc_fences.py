#!/usr/bin/env python
"""`docs:fences:check`：Markdown 代码围栏配对 + 被吞标题扫描（SIL-1238）。

    pixi run docs:fences:check
    python scripts/check_doc_fences.py docs/notes/sil1209-examples.md   # 只扫指定文件

为什么单开一个门禁：`docs/notes/sil1209-examples.md` 这类同一文件多点追加的 PR
合并后，少写一行闭合围栏不会让 `lint` / `docs:upstream-map:check` 变红——它只是
把后面的章节静默渲染成代码块。围栏总数是偶数时只数配对还会漏掉这种级联错位，
所以必须再查「代码块内出现二级标题」。

两种状态都非 0 退出：

1. **围栏未闭合**：文件结束时仍在一个围栏里，包括「多写了一个闭合围栏」——
   多出来的那个会被当成新的开始，后面的正文全部进代码块；
2. **代码块内出现 `## ` 标题**：正常代码块里不会有一行 Markdown 二级标题，
   出现即说明上一段围栏没闭合、把标题吞了。

扫描范围默认是 `git ls-files '*.md'`（入库的 Markdown 全扫，新增/改名自动纳入）；
也可以把路径当参数传进来，便于在临时文件上验证两种失败状态。

围栏按 CommonMark 的常用子集处理：最多 3 个前导空格、``` 或 ~~~、闭合围栏
不短于开启围栏且只能有空白；反引号围栏的 info string 里若出现反引号则不算开启
（那是行内代码，不是围栏）。围栏内的短围栏 / 带 info 的围栏都只当正文。
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

#: 开启 / 闭合围栏：0–3 个空格缩进 + 至少 3 个 ` 或 ~，其余是 info string。
FENCE_RE = re.compile(r"^(?P<indent> {0,3})(?P<fence>`{3,}|~{3,})(?P<info>.*)$")
#: 被围栏吞掉的二级标题（CommonMark 的 `## ` 需要空格）。
HEADING_RE = re.compile(r"^ {0,3}## ")


def tracked_markdown() -> list[Path]:
    """`git ls-files '*.md'` 的入库 Markdown（相对仓库根）。"""
    result = subprocess.run(
        ["git", "ls-files", "-z", "*.md"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise SystemExit(f"git ls-files 失败：{result.stderr.strip()}")
    names = [name for name in result.stdout.split("\0") if name]
    return [ROOT / name for name in names]


def scan_text(text: str, label: str) -> tuple[list[str], int]:
    """扫一份 Markdown，返回 `(问题列表, 围栏行数)`。"""
    problems: list[str] = []
    fence_lines = 0
    open_char: str | None = None
    open_len = 0
    open_line = 0

    for lineno, line in enumerate(text.splitlines(), 1):
        match = FENCE_RE.match(line)
        if open_char is None:
            if match is None:
                continue
            fence = match.group("fence")
            # CommonMark：反引号围栏的 info string 不能含反引号，否则是行内代码。
            if fence[0] == "`" and "`" in match.group("info"):
                continue
            open_char = fence[0]
            open_len = len(fence)
            open_line = lineno
            fence_lines += 1
            continue

        # 已经在围栏里：先看是不是闭合围栏（同字符、不短于开启、info 只有空白）。
        if (
            match is not None
            and match.group("fence")[0] == open_char
            and len(match.group("fence")) >= open_len
            and match.group("info").strip() == ""
        ):
            open_char = None
            fence_lines += 1
            continue

        if HEADING_RE.match(line):
            problems.append(
                f"{label}:{lineno}: 代码块内出现 `## ` 标题"
                f"（围栏从第 {open_line} 行开始；上一段很可能少了一个闭合围栏）"
            )

    if open_char is not None:
        problems.append(
            f"{label}:{open_line}: 代码围栏未闭合（文件结束时仍在代码块内；"
            "也可能是多写了一行闭合围栏）"
        )
    return problems, fence_lines


def scan_file(path: Path, label: str | None = None) -> tuple[list[str], int]:
    name = label or str(path)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        return [f"{name}: 读取失败：{exc}"], 0
    return scan_text(text, name)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "paths",
        nargs="*",
        type=Path,
        help="要扫的 Markdown；省略时扫 `git ls-files '*.md'`",
    )
    options = parser.parse_args(argv)

    if options.paths:
        files = [(path, str(path)) for path in options.paths]
    else:
        files = [(path, path.relative_to(ROOT).as_posix()) for path in tracked_markdown()]

    problems: list[str] = []
    fence_lines = 0
    for path, label in files:
        found, lines = scan_file(path, label)
        problems.extend(found)
        fence_lines += lines

    if problems:
        for problem in problems:
            print(f"  - {problem}")
        print(f"docs:fences:check FAIL — {len(problems)} 处（{len(files)} 个文件）")
        return 1

    print(
        f"docs:fences:check ok — {len(files)} 个 Markdown 文件，"
        f"{fence_lines} 行围栏，0 处未闭合，0 处代码块内标题"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
