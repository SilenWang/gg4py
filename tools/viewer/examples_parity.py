#!/usr/bin/env python
"""SIL-1236：B2 的 33 个示例逐例过双渲染器门槛。

第二批（VENN 5 / TREE 6 / TREEMAP 4 / PACK 8 / PAIRS 1 / HEATMAP 1 / GEOM 8）
是 `examples/sil1209/` 下的**示例**，不是 `docs/cases/*` 的三文件 case，所以
`viewer:parity` 的清单扫不到它们。判据与 case 完全一致（`tools/viewer/parity.py`
的 `run_scene()`）：同一份 IR，skia SVG 设备与浏览器 DOM SVG

1. 涂色集合（颜色 × 透明度）必须相等；
2. 墨迹包围盒四边 ≤ 1 pt、亮度重心 ≤ 1 pt；
3. 二值墨迹对称差 ≤ 0.5%，全通道均值 ≤ 1%。

    pixi run examples:parity            # 全量 33 例，重写入库报告
    pixi run examples:parity:check      # 静态层：报告与示例清单 / 计数同源
    pixi run examples:parity -- --row 106
    pixi run examples:parity -- --component venn

产物：`docs/notes/sil1209-examples-parity.md`（入库）+ `.viewer-cases/examples-parity.json`
（不入库）。报告里每例带 T2/T3 归口与理由，是收口表的一部分；数字随 `--measure`
重算，静态层只比清单与计数（同 `viewer:parity:report:check` 的两层设计）。
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "tools" / "viewer"))

import cases as case_runner  # noqa: E402
import parity  # noqa: E402
import playwright_env  # noqa: E402

from ggcore.plotspec import build_scene  # noqa: E402
from ggskia.text import ShaperMetrics, TextShaper  # noqa: E402

DEFAULT_REPORT = REPO / "docs" / "notes" / "sil1209-examples-parity.md"
SUMMARY_SIGNATURE = "sil1209-examples-parity/1"
SUMMARY_HEADING = "## 机读摘要"
EXAMPLES = REPO / "examples" / "sil1209"


@dataclass(frozen=True)
class Subject:
    """一个示例：行号 + 组件 + 取图函数 + 版面尺寸（英寸）。"""

    row: int
    component: str
    slug: str
    size: tuple[float, float]
    factory: Callable[[Any], Any]
    tier: str
    basis: str

    @property
    def name(self) -> str:
        return f"{self.row:03d}-{self.slug}"


def _load(module: str):
    path = EXAMPLES / f"{module}.py"
    spec = importlib.util.spec_from_file_location(f"sil1209_{module}", path)
    if spec is None or spec.loader is None:  # pragma: no cover - 文件不可读时才发生
        raise RuntimeError(f"无法加载 {path}")
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def _plots(module: str):
    return lambda row: _load(module).PLOTS[row]()


#: 33 例清单。`tier` 是收口结论（T2 = 有 R 扩展包参考图，T3 = 几何夹具 +
#: 双渲染器 + 人工签收）；理由写进 `basis`，与 `docs/notes/layout.md` 同一口径。
SUBJECTS: tuple[Subject, ...] = (
    # --- VENN（SIL-1215）--------------------------------------------------
    Subject(
        106,
        "venn",
        "layout-upset-4sets",
        (4.4, 3.6),
        _plots("layout_venn"),
        "T3",
        "UpSetR 的柱 / 点阵几何与示例版面不同源，参考图只作并置签收",
    ),
    Subject(
        119,
        "venn",
        "layout-upset-7sets",
        (4.4, 3.6),
        _plots("layout_venn"),
        "T3",
        "同上；7 集合 >6 是 UpSetR 的默认上限分支",
    ),
    Subject(
        126,
        "venn",
        "layout-venn-3sets",
        (4.4, 3.6),
        _plots("layout_venn"),
        "T3",
        "VennDiagram 用自身圆摆放 + base graphics，与解析解坐标不可逐像素对齐",
    ),
    Subject(
        129,
        "venn",
        "layout-flower",
        (4.4, 3.6),
        _plots("layout_venn"),
        "T3",
        "花瓣图参考实现是 plotrix，不在 refs-ext-layout 清单",
    ),
    Subject(
        147,
        "venn",
        "layout-chow-ruskey",
        (4.4, 3.6),
        _plots("layout_venn"),
        "T3",
        "Chow-Ruskey 无对应 R 扩展包；面积契约由夹具守",
    ),
    # --- TREE（SIL-1216）-------------------------------------------------
    Subject(
        96,
        "tree",
        "sil1209-tree-rect",
        (4.0, 3.0),
        lambda row: _load("layout_tree").build_figure(row),
        "T2*",
        "dendextend 叶序 24/24 + 23 个合并高度 ≤3.75e-15；像素腿不适用（投影版式不同源）",
    ),
    Subject(
        97,
        "tree",
        "sil1209-tree-branches",
        (4.0, 3.0),
        lambda row: _load("layout_tree").build_figure(row),
        "T2*",
        "同上；分支着色是本仓库的扩展，不参与数值腿",
    ),
    Subject(
        98,
        "tree",
        "sil1209-tree-interactive-first-frame",
        (4.0, 3.0),
        lambda row: _load("layout_tree").build_figure(row),
        "T2*",
        "同上；交互示例只画首帧，叶序与静态首帧一致",
    ),
    Subject(
        99,
        "tree",
        "sil1209-tree-circular",
        (4.0, 3.0),
        lambda row: _load("layout_tree").build_figure(row),
        "T2*",
        "同上；圆形投影只复用叶序，像素腿不适用",
    ),
    Subject(
        100,
        "tree",
        "sil1209-tree-diagonal",
        (4.0, 3.0),
        lambda row: _load("layout_tree").build_figure(row),
        "T2*",
        "同上；斜向投影在 dendextend 无同名版式",
    ),
    Subject(
        121,
        "tree",
        "sil1209-tree-srplot-strip",
        (4.0, 3.0),
        lambda row: _load("layout_tree").build_figure(row),
        "T2*",
        "同上；SRplot 版式只复用叶序 / 高度",
    ),
    # --- TREEMAP（SIL-1217）-----------------------------------------------
    Subject(
        101,
        "treemap",
        "treemap-basic",
        (4.0, 4.0),
        _plots("layout_treemap"),
        "T2*",
        "treemapify 2.5.6 坐标 max|Δ| ≤8.9e-16；PNG 腿 6.4–7.3%（103 版式裁切 48%）",
    ),
    Subject(
        102,
        "treemap",
        "treemap-subgroups",
        (4.0, 4.0),
        _plots("layout_treemap"),
        "T2*",
        "同上；嵌套 padding 由 treemapify(subgroup=) 同参数给参考",
    ),
    Subject(
        103,
        "treemap",
        "treemap-custom",
        (4.0, 4.0),
        _plots("layout_treemap"),
        "T2*",
        "同上；start/layout 与参考同参（PNG 腿被 R 侧裁切，坐标已对到 7.2e-16）",
    ),
    Subject(
        134,
        "treemap",
        "treemap-srplot",
        (4.0, 4.0),
        _plots("layout_treemap"),
        "T2*",
        "同上；分组口径按 treemapify(subgroup=) 的 split 语义",
    ),
    # --- PACK（SIL-1218）--------------------------------------------------
    Subject(
        88,
        "pack",
        "pack-basic-one-level",
        (4.0, 3.0),
        _plots("layout_pack"),
        "T2*",
        "packcircles 0.3.7 解出；按计划口径只比包含 / 半径（位置走 T3）",
    ),
    Subject(89, "pack", "pack-custom-flat", (4.0, 3.0), _plots("layout_pack"), "T2*", "同上"),
    Subject(90, "pack", "pack-custom-flat-twins", (4.0, 3.0), _plots("layout_pack"), "T2*", "同上"),
    Subject(
        91,
        "pack",
        "pack-hierarchy",
        (4.0, 3.0),
        _plots("layout_pack"),
        "T2*",
        "同上；层级版只比每个父圆的子圆包含",
    ),
    Subject(92, "pack", "pack-custom-hierarchy", (4.0, 3.0), _plots("layout_pack"), "T2*", "同上"),
    Subject(
        93, "pack", "pack-hidden-first-level", (4.0, 3.0), _plots("layout_pack"), "T2*", "同上"
    ),
    Subject(
        94,
        "pack",
        "pack-zoomable-first-frame",
        (4.0, 3.0),
        _plots("layout_pack"),
        "T2*",
        "同上；交互示例只画首帧",
    ),
    Subject(157, "pack", "pack-srplot", (4.0, 3.0), _plots("layout_pack"), "T2*", "同上"),
    # --- PAIRS（SIL-1219）-------------------------------------------------
    Subject(
        5,
        "pairs",
        "pairs",
        (8.6, 8.6),
        lambda row: _load("layout_pairs").plot_pairs()[0],
        "T3",
        "GGally 的 ggpairs 默认对角线 / 平滑与本示例的 car 口径不同，且不支持逐格版面断言",
    ),
    # --- HEATMAP（SIL-1220）-----------------------------------------------
    Subject(
        124,
        "heatmap",
        "sil1209-heatmap-cluster",
        (7.0, 7.0),
        lambda row: _load("layout_heatmap").build_figure(row),
        "T2*",
        "pheatmap 1.0.13 行序 36/36 + 列序 10/10 逐位；像素腿不适用（grid 版面）",
    ),
    # --- GEOM（SIL-1221）--------------------------------------------------
    Subject(
        95,
        "geom",
        "sil1221-likert",
        (4.0, 3.0),
        _plots("geom_1221"),
        "T3",
        "r-ggstatsplot 不在 refs-ext-layout 清单（T2 归 B3 独立评估）",
    ),
    Subject(
        107,
        "geom",
        "sil1221-bump-basic",
        (4.0, 3.0),
        _plots("geom_1221"),
        "T3",
        "r-ggbump 不在 refs-ext-layout 清单",
    ),
    Subject(108, "geom", "sil1221-bump-custom", (4.0, 3.0), _plots("geom_1221"), "T3", "同上"),
    Subject(109, "geom", "sil1221-bump-highlight", (4.0, 3.0), _plots("geom_1221"), "T3", "同上"),
    Subject(
        122,
        "geom",
        "sil1221-circle-area",
        (4.0, 3.0),
        _plots("geom_1221"),
        "T3",
        "r-ggforce 不在 refs-ext-layout 清单",
    ),
    Subject(123, "geom", "sil1221-half-circle-area", (4.0, 3.0), _plots("geom_1221"), "T3", "同上"),
    Subject(
        128,
        "geom",
        "sil1221-pie-matrix",
        (4.0, 3.0),
        _plots("geom_1221"),
        "T3",
        "r-scatterpie 不在 refs-ext-layout 清单",
    ),
    Subject(
        156,
        "geom",
        "sil1221-pie-types",
        (4.0, 3.0),
        _plots("geom_1221"),
        "T3",
        "r-tastypie 不在 refs-ext-layout 清单",
    ),
)


def _scene(subject: Subject, figure: Any, metrics: Any):
    """示例对象 → `ir.Scene`：组合层走 `to_scene()`，单图走 `build_scene()`。"""
    to_scene = getattr(figure, "to_scene", None)
    if callable(to_scene):
        return to_scene(metrics=metrics, width_in=subject.size[0], height_in=subject.size[1])
    return build_scene({"plot": figure, "size": list(subject.size)}, metrics=metrics)


def measure(subjects: list[Subject], *, out: Path) -> list[parity.ParityCase] | None:
    """逐例跑两条渲染腿；缺 viewer 构建 / Chromium 时返回 `None`（不写报告）。"""
    shaper = TextShaper(emoji="outline")
    metrics = ShaperMetrics()
    playwright_env.configure()
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:  # pragma: no cover - dev 环境才有
        print("examples:parity: 需要 playwright（pixi 的 dev 环境）", file=sys.stderr)
        return None

    results: list[parity.ParityCase] = []
    out.mkdir(parents=True, exist_ok=True)
    with case_runner.ViewerServer() as url, sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as error:  # pragma: no cover - 只在没装浏览器时命中
            print(
                f"examples:parity: 没有可用 Chromium（先跑 `pixi run viewer:browsers`）：{error}",
                file=sys.stderr,
            )
            return None
        page = browser.new_page(viewport={"width": 1200, "height": 1000}, device_scale_factor=1)
        page.goto(f"{url}/index.html")
        page.wait_for_selector("#file")
        try:
            for subject in subjects:
                scratch = out / "examples-parity" / subject.name
                scratch.mkdir(parents=True, exist_ok=True)
                try:
                    scene = _scene(subject, subject.factory(subject.row), metrics)
                except Exception as error:
                    result = parity.ParityCase(case=subject.name, family=subject.component)
                    result.status = "error"
                    result.detail = f"建 IR 失败：{type(error).__name__}: {error}"[:400]
                    results.append(result)
                    print(f"⛔ {subject.name}: {result.detail}", flush=True)
                    continue
                result = parity.run_scene(
                    subject.name,
                    subject.component,
                    scene,
                    page,
                    metrics=metrics,
                    shaper=shaper,
                    scratch=scratch,
                )
                results.append(result)
                glyph = {"pass": "✅", "fail": "❌", "error": "⛔"}.get(
                    result.status, result.status
                )
                print(
                    f"{glyph} {result.case}: pixel {parity._pct(result.pixel)}"
                    f" / mean {parity._pct(result.mean)} / bbox {result.bbox_delta} pt"
                    f" / colours {result.styles_skia}:{result.styles_viewer}"
                    + (f" — {result.detail}" if result.detail else ""),
                    flush=True,
                )
        finally:
            browser.close()
    return results


def _num(value: float | None) -> float | None:
    """机读摘要保留 6 位小数（0.1% 分辨率会把 0.093% 抹成 0.1%）。"""
    return None if value is None else round(value, 6)


def summarize(results: list[parity.ParityCase], subjects: tuple[Subject, ...]) -> dict[str, Any]:
    return {
        "signature": SUMMARY_SIGNATURE,
        "counts": {
            status: sum(1 for item in results if item.status == status)
            for status in ("pass", "fail", "error")
        },
        "tiers": {
            tier: sum(1 for subject in subjects if subject.tier == tier)
            for tier in ("T2", "T2*", "T3")
        },
        "cases": [
            {
                "name": item.case,
                "component": item.family,
                "status": item.status,
                "pixel": _num(item.pixel),
                "mean": _num(item.mean),
                "bbox_pt": _num(item.bbox_delta),
                "centroid_pt": _num(item.centroid_delta),
                "detail": item.detail,
            }
            for item in results
        ],
    }


def render_report(
    results: list[parity.ParityCase], *, now: str, command: str, subjects: tuple[Subject, ...]
) -> str:
    by_name = {item.case: item for item in results}
    lines = [
        "# B2 33 例双渲染器对拍（SIL-1236）",
        "",
        "<!-- 生成物：`pixi run examples:parity`。判据与 `viewer:parity` 同源",
        "     （`tools/viewer/parity.py` 的 `run_scene()`）：涂色集合相等、墨迹包围盒",
        "     四边 ≤ 1 pt / 重心 ≤ 1 pt、墨迹对称差 ≤ 0.5% / 均值 ≤ 1%。数字不要手改。 -->",
        "",
        f"- 生成时间：`{now}`",
        f"- 命令：`{command}`",
        f"- 清单：{len(subjects)} 例（VENN 5 / TREE 6 / TREEMAP 4 / PACK 8 / "
        "PAIRS 1 / HEATMAP 1 / GEOM 8）",
        "",
        "| 行 | 组件 | 示例 | 档位 | 图级 | 均值 | 包围盒 | 重心 | 涂色 | 结论 |",
        "| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for subject in subjects:
        item = by_name.get(subject.name)
        if item is None:
            continue
        glyph = {"pass": "✅ pass", "fail": "❌ fail", "error": "⛔ error"}.get(
            item.status, item.status
        )
        lines.append(
            f"| {subject.row} | {subject.component} | `{subject.slug}` | {subject.tier} |"
            f" {parity._pct(item.pixel)} | {parity._pct(item.mean)} |"
            f" {parity._pt(item.bbox_delta)} pt | {parity._pt(item.centroid_delta)} pt |"
            f" {item.styles_skia}:{item.styles_viewer} | {glyph}"
            + (f"（{item.detail}）" if item.detail else "")
            + " |"
        )
    summary = summarize(results, subjects)
    lines += [
        "",
        "档位：**T2*** = R 参考的**坐标 / 数值腿**通过，像素腿不成立（逐组件原因见",
        "`docs/notes/layout.md` §8.3）；**T3** = 参考不可比，只有几何夹具 + 双渲染器",
        "+ 源站截图。没有一例按「放宽像素阈值」记 T2。",
        "",
        "## 归口（T2 / T2* / T3）",
        "",
        "| 行 | 组件 | 档位 | 理由 |",
        "| ---: | --- | --- | --- |",
    ]
    for subject in subjects:
        lines.append(f"| {subject.row} | {subject.component} | {subject.tier} | {subject.basis} |")
    lines += [
        "",
        SUMMARY_HEADING,
        "",
        "```json",
        json.dumps(summary, ensure_ascii=False, indent=2),
        "```",
        "",
    ]
    return "\n".join(lines)


def _between(text: str, start: str, end: str | None) -> str:
    index = text.find(start)
    if index < 0:
        return ""
    index += len(start)
    if end is None:
        return text[index:]
    stop = text.find(end, index)
    return text[index:] if stop < 0 else text[index:stop]


def _table_rows(text: str) -> list[tuple[str, str, str]]:
    rows: list[tuple[str, str, str]] = []
    for line in _between(text, "| 行 | 组件 | 示例 |", "## 归口").splitlines():
        if not line.startswith("| ") or line.startswith("| ---") or line.startswith("| 行"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 10:
            continue
        slug = cells[2].strip("`")
        status = "pass" if "✅" in cells[9] else "fail" if "❌" in cells[9] else "error"
        rows.append((cells[0], f"{int(cells[0]):03d}-{slug}", status))
    return rows


def read_summary(text: str) -> tuple[dict[str, Any] | None, list[str]]:
    problems: list[str] = []
    block = _between(text, SUMMARY_HEADING, None)
    start = block.find("```json")
    if start < 0:
        return None, [f"报告缺少 `{SUMMARY_HEADING}` 的 ```json 摘要"]
    start += len("```json")
    stop = block.find("```", start)
    if stop < 0:
        return None, ["摘要代码块没有闭合"]
    try:
        payload = json.loads(block[start:stop])
    except json.JSONDecodeError as error:
        return None, [f"摘要不是合法 JSON：{error}"]
    if payload.get("signature") != SUMMARY_SIGNATURE:
        problems.append(
            f"摘要签名 {payload.get('signature')!r} != {SUMMARY_SIGNATURE!r}"
            "（报告由旧生成器写出，重跑 `pixi run examples:parity`）"
        )
    return payload, problems


def check_report(
    path: Path = DEFAULT_REPORT, *, results: list[parity.ParityCase] | None = None
) -> list[str]:
    """静态层：报告覆盖的示例、档位、计数与清单同源；给了实测再逐条比 status。"""
    if not path.is_file():
        return [f"{path.relative_to(REPO)} 不存在（跑 `pixi run examples:parity` 生成）"]
    text = path.read_text(encoding="utf-8")
    payload, problems = read_summary(text)
    if payload is None:
        return problems

    rows = _table_rows(text)
    expected = {subject.name for subject in SUBJECTS}
    reported = {row[1] for row in rows}
    if reported != expected:
        problems.append(
            "表格覆盖的示例与清单不一致："
            f"缺 {sorted(expected - reported)} / 多 {sorted(reported - expected)}"
        )
    listed = {item["name"] for item in payload.get("cases", [])}
    if listed != expected:
        problems.append(
            "摘要的 case 清单与表格 / 清单不一致："
            f"缺 {sorted(expected - listed)} / 多 {sorted(listed - expected)}"
        )
    counts = payload.get("counts") or {}
    table_counts = {
        status: sum(1 for row in rows if row[2] == status) for status in ("pass", "fail", "error")
    }
    for status, count in table_counts.items():
        if counts.get(status) != count:
            problems.append(f"`counts.{status}` 写 {counts.get(status)}，表格数出 {count}")
    tiers = payload.get("tiers") or {}
    expected_tiers = {
        tier: sum(1 for subject in SUBJECTS if subject.tier == tier) for tier in ("T2", "T2*", "T3")
    }
    if tiers != expected_tiers:
        problems.append(f"`tiers` 写 {tiers}，清单是 {expected_tiers}")
    if results is not None:
        measured = {item.case: item.status for item in results}
        for row in rows:
            if measured.get(row[1]) != row[2]:
                problems.append(f"`{row[1]}` 实测 {measured.get(row[1])}，报告写 {row[2]}")
        for name in sorted(set(measured) - reported):
            problems.append(f"`{name}` 实测未出现在报告里")
    return problems


def _selected(args: argparse.Namespace) -> list[Subject]:
    chosen = list(SUBJECTS)
    if args.component:
        wanted = set(args.component)
        chosen = [subject for subject in chosen if subject.component in wanted]
    if args.row:
        wanted_rows = set(args.row)
        chosen = [subject for subject in chosen if subject.row in wanted_rows]
    return chosen


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="examples:parity",
        description="B2 的 33 个示例逐例过双渲染器门槛（与 viewer:parity 同一判据）。",
    )
    parser.add_argument("--row", type=int, action="append", help="只跑这个行号（可重复）")
    parser.add_argument(
        "--component", action="append", help="只跑这个组件（venn/tree/treemap/...，可重复）"
    )
    parser.add_argument("--check", action="store_true", help="静态层：报告与清单 / 计数同源")
    parser.add_argument(
        "--measure", action="store_true", help="配合 `--check`：真跑全量再逐条比 status"
    )
    parser.add_argument("--no-report", action="store_true", help="只判红绿，不写报告")
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--out", type=Path, default=REPO / ".viewer-cases")
    return parser


def _require_viewer_build() -> bool:
    if (REPO / "web" / "viewer" / "dist" / "main.js").is_file():
        return True
    print("examples:parity: 先跑 `pixi run viewer:build`", file=sys.stderr)
    return False


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    chosen = _selected(args)
    if not chosen:
        print("examples:parity: 过滤后没有示例", file=sys.stderr)
        return 2

    if args.check:
        results = None
        if args.measure:
            if not _require_viewer_build():
                return 2
            results = measure(chosen, out=args.out)
            if results is None:
                return 2
            failed = [item for item in results if not item.ok]
            print(
                f"examples:parity: 实测 {len(results)} 例 — pass {len(results) - len(failed)}"
                f" / fail/error {len(failed)}"
            )
        problems = check_report(args.report, results=results)
        if problems:
            print(f"{args.report.relative_to(REPO)} 与实测 / 清单不一致：", file=sys.stderr)
            for problem in problems:
                print(f"  - {problem}", file=sys.stderr)
            return 1
        print(f"{args.report.relative_to(REPO)} 与清单 / 计数一致（{len(SUBJECTS)} 例）")
        return 0

    if not _require_viewer_build():
        return 2
    results = measure(chosen, out=args.out)
    if results is None:
        return 2
    summary = summarize(results, SUBJECTS)
    (args.out / "examples-parity.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    if not args.no_report and len(chosen) == len(SUBJECTS):
        now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(
            render_report(results, now=now, command="pixi run examples:parity", subjects=SUBJECTS),
            encoding="utf-8",
        )
        print(f"examples:parity: report {args.report.relative_to(REPO)}")
    failed = [item for item in results if not item.ok]
    print(
        f"examples:parity: {len(results)} 例 — pass {len(results) - len(failed)},"
        f" fail/error {len(failed)}"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
