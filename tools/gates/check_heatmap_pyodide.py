#!/usr/bin/env python
"""SIL-1431 · CPython 与 Pyodide 同源跑复杂热图，IR 逐字节一致。

    pixi run gate:pyodide:heatmap             # 正片：四组热图两端 IR 摘要必须一致
    pixi run gate:pyodide:heatmap:selftest    # 负向自测：注入一位差异，门禁必须红

两个运行时各跑 `tools/gates/pyodide/run_heatmap.py`（同一份代码、同一份输入、
同一份 `TableMetrics` 兜底度量）：

    CPython : cbor2             → .gate-pyodide/heatmap/cpython.json
    Pyodide : ggcore.ir._cbor   → .gate-pyodide/heatmap/pyodide.json

逐条比较 IR 的 sha256 / 字节数 / 节点数；任何一条不同即判红。产物写进已被
`.gitignore` 忽略的 `.gate-pyodide/heatmap/`，不污染工作区。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "src"
RUNNER = REPO / "tools" / "gates" / "pyodide" / "run_heatmap.py"
NODE_RUNNER = REPO / "tools" / "gates" / "pyodide" / "run_heatmap.mjs"
ASSETS = REPO / "docs" / "spike" / "e1_coldstart" / "static" / "pyodide"
DEFAULT_OUT = REPO / ".gate-pyodide" / "heatmap"


def require_assets() -> None:
    if not (ASSETS / "pyodide.mjs").is_file() or not any(ASSETS.glob("numpy-*.whl")):
        raise SystemExit(
            "gate:pyodide:heatmap: Pyodide 资产不完整 —— 先跑 `pixi run spike:e1:assets`"
            "（`pixi run gate:pyodide:heatmap` 已把它列为 depends-on）"
        )


def run_cpython(out_dir: Path) -> dict:
    target = out_dir / "cpython.json"
    env = dict(os.environ)
    paths = [str(SRC)] + [part for part in env.get("PYTHONPATH", "").split(os.pathsep) if part]
    env["PYTHONPATH"] = os.pathsep.join(dict.fromkeys(paths))
    subprocess.run(
        [sys.executable, str(RUNNER), "--out", str(target)],
        check=True,
        env=env,
        cwd=REPO,
    )
    return json.loads(target.read_text(encoding="utf-8"))


def run_pyodide(out_dir: Path, *, inject_case: str | None) -> dict:
    node = shutil.which("node")
    if node is None:
        raise SystemExit("gate:pyodide:heatmap: `node` 不在 PATH 上（应该由 pixi 提供 nodejs）")
    target = out_dir / "pyodide.json"
    command = [node, str(NODE_RUNNER), "--out", str(target)]
    if inject_case:
        command += ["--inject-case", inject_case]
    subprocess.run(command, check=True, cwd=REPO)
    return json.loads(target.read_text(encoding="utf-8"))


def compare(cpython: dict, pyodide: dict) -> list[str]:
    problems: list[str] = []
    left = cpython["cases"]
    right = pyodide["cases"]
    for name in sorted(set(left) - set(right)):
        problems.append(f"{name}: CPython 有、Pyodide 没有")
    for name in sorted(set(right) - set(left)):
        problems.append(f"{name}: Pyodide 有、CPython 没有")
    for name in sorted(set(left) & set(right)):
        a, b = left[name], right[name]
        if a["sha256"] != b["sha256"] or a["bytes"] != b["bytes"] or a["nodes"] != b["nodes"]:
            problems.append(
                f"{name}: IR 不同（cpython {a['bytes']} B {a['sha256'][:16]}… nodes {a['nodes']} / "
                f"pyodide {b['bytes']} B {b['sha256'][:16]}… nodes {b['nodes']}）"
            )
    if cpython["metrics"] != pyodide["metrics"]:
        problems.append(f"度量实现不同：{cpython['metrics']} / {pyodide['metrics']}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expect-diff", action="store_true", help="负向自测：必须发现差异")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    require_assets()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    cpython = run_cpython(args.out_dir)
    pyodide = run_pyodide(args.out_dir, inject_case="heatmap-single" if args.expect_diff else None)
    problems = compare(cpython, pyodide)

    print(
        f"CPython: python {cpython['python']} / numpy {cpython['numpy']} "
        f"/ cbor {cpython['cbor_backend']} / {cpython['metrics']}"
    )
    print(
        f"Pyodide: pyodide {pyodide.get('pyodide')} / python {pyodide['python']} "
        f"/ numpy {pyodide['numpy']} / cbor {pyodide['cbor_backend']} / {pyodide['metrics']}"
    )
    print(f"{'case':<28}{'bytes':>9}{'nodes':>7}  sha256 (前 16)   一致")
    for name in sorted(cpython["cases"]):
        left = cpython["cases"][name]
        right = pyodide["cases"].get(name, {})
        same = (
            right.get("sha256") == left["sha256"]
            and right.get("bytes") == left["bytes"]
            and right.get("nodes") == left["nodes"]
        )
        print(
            f"{name:<28}{left['bytes']:>9}{left['nodes']:>7}  {left['sha256'][:16]}  "
            f"{'是' if same else '否'}"
        )
    for name in sorted(set(pyodide["cases"]) - set(cpython["cases"])):
        print(f"{name:<28} 只在 Pyodide 侧出现")

    if args.expect_diff:
        if problems:
            print(f"\nselftest: pass（按预期发现 {len(problems)} 处差异）")
            return 0
        print("\nselftest: fail（注入差异后门禁仍然放行）", file=sys.stderr)
        return 1
    if problems:
        print("\n未通过：", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    print("\ncheck: pass —— 4 组同源热图两端 IR 逐字节一致")
    return 0


if __name__ == "__main__":
    sys.exit(main())
