#!/usr/bin/env python
"""SIL-1240：B3 的 49 个示例逐例过双渲染器门槛。

第三批（CHORD 10 / EDGE 3 / SANKEY 6 / NETWORK 7 / VORONOI 1 / INTERACTIVE 1 /
LABEL-AVOID 7 / RICH 4 / SIGNIF 2 / STREAM 2 / SCALES 1 / THEME 1 / GEOM 4）
与第二批一样是 `examples/sil1209/` 下的**示例**，不是 `docs/cases/*` 的三文件
case，`viewer:parity` 的清单扫不到它们；判据完全相同（`tools/viewer/parity.py`
的 `run_scene()`）：同一份 IR，skia SVG 设备与浏览器 DOM SVG

1. 涂色集合（颜色 × 透明度）必须相等；
2. 墨迹包围盒四边 ≤ 1 pt、亮度重心 ≤ 1 pt；
3. 二值墨迹对称差 ≤ 0.5%，全通道均值 ≤ 1%。

行 54（B3-THEME）是 8 个主题的预览图，一行里取**最差**的一份，逐主题数字在
报告的附注里列全。行 20（B3-SCALES）和行 27/28/34/36（B3-CHORD）不在 549 例
parity 矩阵里，本工具就是它们的 dual 入口（`--row` 逐条跑）。

    pixi run examples:sil1209:b3-dual               # 全量 49 行，重写入库报告
    pixi run examples:sil1209:b3-dual:check         # 静态层：报告与清单 / 计数同源
    pixi run examples:sil1209:b3-dual -- --row 20
    pixi run examples:sil1209:b3-dual -- --component chord
    pixi run examples:sil1209:newscale:dual
    pixi run examples:sil1209:chord:dual

产物：`docs/notes/sil1209-b3-parity.md`（入库）+ `.viewer-cases/b3-parity.json`
（不入库）。档位与 T2/T3 证据腿的数字在 `docs/notes/sil1209-b3-evidence.md`。
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from collections.abc import Callable
from dataclasses import dataclass, field, replace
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

DEFAULT_REPORT = REPO / "docs" / "notes" / "sil1209-b3-parity.md"
SUMMARY_SIGNATURE = "sil1209-b3-parity/1"
SUMMARY_HEADING = "## 机读摘要"
EXAMPLES = REPO / "examples" / "sil1209"


@dataclass(frozen=True)
class Subject:
    """一行示例：行号 + 组件 + 取图函数 + 版面尺寸（英寸）。

    `variants` 非空时（只有行 54 的 8 个主题）逐份跑，行级数字取最差的一份。
    """

    row: int
    component: str
    slug: str
    size: tuple[float, float]
    factory: Callable[[], Any]
    variants: tuple[tuple[str, Callable[[], Any]], ...] = field(default_factory=tuple)

    @property
    def name(self) -> str:
        return f"{self.row:03d}-{self.slug}"

    @property
    def command(self) -> str:
        return f"`pixi run examples:sil1209:b3-dual -- --row {self.row}`"


def _load(module: str) -> Any:
    path = EXAMPLES / f"{module}.py"
    spec = importlib.util.spec_from_file_location(f"sil1209_b3_{module}", path)
    if spec is None or spec.loader is None:  # pragma: no cover - 文件不可读时才发生
        raise RuntimeError(f"无法加载 {path}")
    loaded = importlib.util.module_from_spec(spec)
    # 模块级 `@dataclass` 在 exec 时会回查 `sys.modules[cls.__module__]`，所以要先
    # 注册再执行（`examples_parity.py` 里那批模块没有模块级 dataclass，没这问题）。
    sys.modules[spec.name] = loaded
    spec.loader.exec_module(loaded)
    return loaded


def _chord() -> tuple[Callable[[], Any], dict[int, tuple[float, float]]]:
    module = _load("layout_chord")
    return (lambda row: module.PLOTS[row]().figure), module.SIZE_IN


def _plots(module: str) -> Callable[[int], Any]:
    loaded = _load(module)
    return lambda row: loaded.PLOTS[row]()


_CHORD_FIGURE, _CHORD_SIZE = _chord()
_EDGE = _plots("layout_edge")
_SANKEY = _load("sankey")
_LABEL = _load("layout_label")
_GEOM = _plots("geom_1234")
_THEME = _load("theme_ggthemes")


def _geom_figure(row: int) -> Any:
    return _GEOM(row)


def _theme_variants() -> tuple[tuple[str, Callable[[], Any]], ...]:
    return tuple((name, (lambda name=name: _THEME.preview_plot(name))) for name in _THEME.NAMES)


#: 49 行 = stage 3 十三件的行号并集（顺序按行号）。
SUBJECTS: tuple[Subject, ...] = (
    # --- CHORD（SIL-1222，10 例；行 34 的 3×3 是组合图）----------------------
    Subject(27, "chord", "chord-migration", _CHORD_SIZE[27], lambda: _CHORD_FIGURE(27)),
    Subject(28, "chord", "chord-adjacency", _CHORD_SIZE[28], lambda: _CHORD_FIGURE(28)),
    Subject(29, "chord", "circular-basic", _CHORD_SIZE[29], lambda: _CHORD_FIGURE(29)),
    Subject(30, "chord", "circular-custom", _CHORD_SIZE[30], lambda: _CHORD_FIGURE(30)),
    Subject(31, "chord", "circular-chart-types", _CHORD_SIZE[31], lambda: _CHORD_FIGURE(31)),
    Subject(32, "chord", "circular-tracks", _CHORD_SIZE[32], lambda: _CHORD_FIGURE(32)),
    Subject(33, "chord", "circular-links", _CHORD_SIZE[33], lambda: _CHORD_FIGURE(33)),
    Subject(
        34,
        "chord",
        "chord-small-multiples",
        _CHORD_SIZE[34],
        lambda: _CHORD_FIGURE(34),
    ),
    Subject(35, "chord", "circular-partial", _CHORD_SIZE[35], lambda: _CHORD_FIGURE(35)),
    Subject(36, "chord", "chord-interactive-frame", _CHORD_SIZE[36], lambda: _CHORD_FIGURE(36)),
    # --- EDGE（SIL-1223，3 例）--------------------------------------------
    Subject(37, "edge", "edge-bundle", (4.6, 4.2), lambda: _EDGE(37)),
    Subject(38, "edge", "edge-bundle-colours", (4.6, 4.2), lambda: _EDGE(38)),
    Subject(39, "edge", "edge-bundle-labels", (4.6, 4.2), lambda: _EDGE(39)),
    # --- SANKEY（SIL-1224，6 例）-------------------------------------------
    Subject(
        40,
        "sankey",
        "sankey-basic",
        _SANKEY.SIZES[40],
        lambda: _SANKEY.PLOTS[40]()[0],
    ),
    Subject(
        41,
        "sankey",
        "sankey-colours",
        _SANKEY.SIZES[41],
        lambda: _SANKEY.PLOTS[41]()[0],
    ),
    Subject(
        42,
        "sankey",
        "sankey-energy",
        _SANKEY.SIZES[42],
        lambda: _SANKEY.PLOTS[42]()[0],
    ),
    Subject(
        44,
        "sankey",
        "sankey-bump",
        _SANKEY.SIZES[44],
        lambda: _SANKEY.PLOTS[44]()[0],
    ),
    Subject(
        120,
        "sankey",
        "alluvial-titanic",
        _SANKEY.SIZES[120],
        lambda: _SANKEY.PLOTS[120]()[0],
    ),
    Subject(
        154,
        "sankey",
        "sankey-dotplot",
        _SANKEY.SIZES[154],
        lambda: _SANKEY.PLOTS[154]()[0],
    ),
    # --- NETWORK（SIL-1225，7 例；行 46 / 51 是组合图）----------------------
    Subject(
        46,
        "network",
        "network-four-layouts",
        _load("layout_network").SIZE[46],
        lambda: _load("layout_network").PLOTS[46](),
    ),
    Subject(
        47,
        "network",
        "network-chart-parameters",
        _load("layout_network").SIZE[47],
        lambda: _load("layout_network").PLOTS[47](),
    ),
    Subject(
        48,
        "network",
        "network-node-link-features",
        _load("layout_network").SIZE[48],
        lambda: _load("layout_network").PLOTS[48](),
    ),
    Subject(
        49,
        "network",
        "network-clustering",
        _load("layout_network").SIZE[49],
        lambda: _load("layout_network").PLOTS[49](),
    ),
    Subject(
        50,
        "network",
        "network-degree-size",
        _load("layout_network").SIZE[50],
        lambda: _load("layout_network").PLOTS[50](),
    ),
    Subject(
        51,
        "network",
        "network-any-input",
        _load("layout_network").SIZE[51],
        lambda: _load("layout_network").PLOTS[51](),
    ),
    Subject(
        52,
        "network",
        "network-interactive-first-frame",
        _load("layout_network").SIZE[52],
        lambda: _load("layout_network").PLOTS[52](),
    ),
    # --- VORONOI（SIL-1226，1 例）------------------------------------------
    Subject(
        136,
        "voronoi",
        "voronoi-treemap",
        _load("layout_voronoi").SIZE,
        lambda: _load("layout_voronoi").plot_136(),
    ),
    # --- INTERACTIVE（SIL-1227，1 例：行 104 静态首帧）----------------------
    Subject(
        104,
        "treemap",
        "treemap-interactive-first-frame",
        (4.0, 4.0),
        lambda: _load("layout_treemap").PLOTS[104](),
    ),
    # --- LABEL-AVOID（SIL-1228，7 例）--------------------------------------
    Subject(
        1,
        "label",
        "label-textpath-trend",
        _LABEL.SIZE,
        lambda: _LABEL.PLOTS[1]().figure,
    ),
    Subject(
        2,
        "label",
        "label-repel-auto",
        _LABEL.SIZE,
        lambda: _LABEL.PLOTS[2]().figure,
    ),
    Subject(
        3,
        "label",
        "label-repel-regression",
        _LABEL.SIZE,
        lambda: _LABEL.PLOTS[3]().figure,
    ),
    Subject(
        7,
        "label",
        "label-repel-connected",
        _LABEL.SIZE,
        lambda: _LABEL.PLOTS[7]().figure,
    ),
    Subject(
        9,
        "label",
        "label-textpath-density",
        _LABEL.SIZE,
        lambda: _LABEL.PLOTS[9]().figure,
    ),
    Subject(
        17,
        "label",
        "label-repel-line-ends",
        _LABEL.SIZE,
        lambda: _LABEL.PLOTS[17]().figure,
    ),
    Subject(
        110,
        "label",
        "label-repel-parallel",
        _LABEL.SIZE,
        lambda: _LABEL.PLOTS[110]().figure,
    ),
    # --- RICH（SIL-1229，4 例）---------------------------------------------
    Subject(14, "rich", "rich-annotations", (4.0, 3.0), lambda: _load("rich").PLOTS[14]()),
    Subject(19, "rich", "rich-text-sizes", (4.0, 3.0), lambda: _load("rich").PLOTS[19]()),
    Subject(87, "rich", "rich-formatted-text", (4.0, 3.0), lambda: _load("rich").PLOTS[87]()),
    Subject(105, "rich", "rich-treemap-labels", (4.0, 3.0), lambda: _load("rich").PLOTS[105]()),
    # --- SIGNIF（SIL-1230，2 例）-------------------------------------------
    Subject(
        10,
        "signif",
        "signif-violin",
        _load("signif").SIZE,
        lambda: _load("signif").PLOTS[10](),
    ),
    Subject(
        84,
        "signif",
        "signif-bars",
        _load("signif").SIZE,
        lambda: _load("signif").PLOTS[84](),
    ),
    # --- STREAM（SIL-1231，2 例）-------------------------------------------
    Subject(
        22,
        "stream",
        "stream-xmen",
        _load("geom_stream").SIZE,
        lambda: _load("geom_stream").PLOTS[22](),
    ),
    Subject(
        25,
        "stream",
        "stream-labelled",
        _load("geom_stream").SIZE,
        lambda: _load("geom_stream").PLOTS[25](),
    ),
    # --- SCALES（SIL-1232，1 例）-------------------------------------------
    Subject(
        20,
        "scales",
        "new-scale",
        _load("new_scale").SIZE,
        lambda: _load("new_scale").plot_20(),
    ),
    # --- THEME（SIL-1233，1 例 = 8 个主题预览，取最差）----------------------
    Subject(
        54,
        "theme",
        "ggthemes-eight",
        _THEME.SIZE_IN,
        lambda: _THEME.preview_plot("tufte"),
        variants=_theme_variants(),
    ),
    # --- GEOM（SIL-1234，4 例）---------------------------------------------
    Subject(23, "geom", "area-gradient", (4.0, 4.0), lambda: _geom_figure(23)),
    Subject(111, "geom", "bar-textures", (4.0, 4.0), lambda: _geom_figure(111)),
    Subject(118, "geom", "radar-ggradar", (4.0, 4.0), lambda: _geom_figure(118)),
    Subject(133, "geom", "radar-srplot", (4.0, 4.0), lambda: _geom_figure(133)),
)


#: 行级 case 名（`<行号>-<slug>`）。行 54 的 8 份主题预览不在此集合里。
_ROW_NAMES = frozenset(subject.name for subject in SUBJECTS)


def _scene(size: tuple[float, float], figure: Any, metrics: Any):
    """示例对象 → `ir.Scene`：组合层走 `to_scene()`，单图走 `build_scene()`。"""
    to_scene = getattr(figure, "to_scene", None)
    if callable(to_scene):
        return to_scene(metrics=metrics, width_in=size[0], height_in=size[1])
    return build_scene({"plot": figure, "size": list(size)}, metrics=metrics)


def measure(subjects: list[Subject], *, out: Path) -> list[parity.ParityCase] | None:
    """逐例跑两条渲染腿；缺 viewer 构建 / Chromium 时返回 `None`（不写报告）。

    返回的列表里，每个 Subject 恰好一条 `subject.name` 的行级结论；行 54 的 8 份
    主题预览额外以 `054-ggthemes-eight-<主题>` 的名字各留一条（给报告附注）。
    """
    shaper = TextShaper(emoji="outline")
    metrics = ShaperMetrics()
    playwright_env.configure()
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:  # pragma: no cover - dev 环境才有
        print("examples:sil1209:b3-dual: 需要 playwright（pixi 的 dev 环境）", file=sys.stderr)
        return None

    results: list[parity.ParityCase] = []
    out.mkdir(parents=True, exist_ok=True)
    with case_runner.ViewerServer() as url, sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as error:  # pragma: no cover - 只在没装浏览器时命中
            print(
                f"examples:sil1209:b3-dual: 没有可用 Chromium"
                f"（先跑 `pixi run viewer:browsers`）：{error}",
                file=sys.stderr,
            )
            return None
        page = browser.new_page(viewport={"width": 1400, "height": 1200}, device_scale_factor=1)
        page.goto(f"{url}/index.html")
        page.wait_for_selector("#file")
        try:
            for subject in subjects:
                variants = subject.variants or (("", subject.factory),)
                worst: parity.ParityCase | None = None
                details: list[str] = []
                status = "pass"
                variant_cases: list[parity.ParityCase] = []
                for label, factory in variants:
                    name = subject.name if not label else f"{subject.name}-{label}"
                    scratch = out / "b3-parity" / name
                    scratch.mkdir(parents=True, exist_ok=True)
                    try:
                        scene = _scene(subject.size, factory(), metrics)
                    except Exception as error:
                        item = parity.ParityCase(case=name, family=subject.component)
                        item.detail = f"建 IR 失败：{type(error).__name__}: {error}"[:400]
                        print(f"⛔ {name}: {item.detail}", flush=True)
                        status = "error"
                        if worst is None:
                            worst = item
                        details.append(f"{label or subject.slug}: error")
                        continue
                    item = parity.run_scene(
                        name,
                        subject.component,
                        scene,
                        page,
                        metrics=metrics,
                        shaper=shaper,
                        scratch=scratch,
                    )
                    variant_cases.append(item)
                    details.append(
                        f"{label or subject.slug}: {parity._pct(item.pixel)}"
                        f" / {parity._pct(item.mean)}"
                    )
                    glyph = {"pass": "✅", "fail": "❌", "error": "⛔"}.get(
                        item.status, item.status
                    )
                    print(
                        f"{glyph} {item.case}: pixel {parity._pct(item.pixel)}"
                        f" / mean {parity._pct(item.mean)} / bbox {item.bbox_delta} pt"
                        f" / colours {item.styles_skia}:{item.styles_viewer}"
                        + (f" — {item.detail}" if item.detail else "")
                        + (
                            f" [缺 {item.colour_missing} / 多 {item.colour_extra}]"
                            if item.colour_missing or item.colour_extra
                            else ""
                        ),
                        flush=True,
                    )
                    if item.status != "pass" and status != "error":
                        status = "fail"
                    # 行 54 的 8 份预览像素差常常同时是 0，退到均值差比大小，
                    # 否则「取最差」会退化成列表里的第一份（tufte）。
                    if worst is None or (
                        (item.pixel or 0.0),
                        (item.mean or 0.0),
                    ) > ((worst.pixel or 0.0), (worst.mean or 0.0)):
                        worst = item
                if worst is None:
                    continue
                row = replace(worst, case=subject.name, family=subject.component, status=status)
                if subject.variants:
                    row.detail = "worst of 8: " + "; ".join(details)
                results.append(row)
                # 行 54 的 8 份预览额外留档（报告附录要逐主题数字）；其余行只有
                # 一条行级结论，不再重复 append。
                if subject.variants:
                    results.extend(variant_cases)
        finally:
            browser.close()
    return results


def _num(value: float | None) -> float | None:
    """机读摘要保留 6 位小数（0.1% 分辨率会把 0.093% 抹成 0.1%）。"""
    return None if value is None else round(value, 6)


def summarize(results: list[parity.ParityCase], subjects: tuple[Subject, ...]) -> dict[str, Any]:
    by_name = {item.case: item for item in results if item.case in _ROW_NAMES}
    rows = [by_name[subject.name] for subject in subjects if subject.name in by_name]
    return {
        "signature": SUMMARY_SIGNATURE,
        "counts": {
            status: sum(1 for item in rows if item.status == status)
            for status in ("pass", "fail", "error")
        },
        "rows": len(subjects),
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
            for item in rows
        ],
    }


def render_report(
    results: list[parity.ParityCase], *, now: str, command: str, subjects: tuple[Subject, ...]
) -> str:
    by_name = {item.case: item for item in results if item.case in _ROW_NAMES}
    components = sorted({subject.component for subject in subjects})
    lines = [
        "# B3 49 例双渲染器对拍（SIL-1240）",
        "",
        "<!-- 生成物：`pixi run examples:sil1209:b3-dual`。判据与 `viewer:parity` 同源",
        "     （`tools/viewer/parity.py` 的 `run_scene()`）：涂色集合相等、墨迹包围盒",
        "     四边 ≤ 1 pt / 重心 ≤ 1 pt、墨迹对称差 ≤ 0.5% / 均值 ≤ 1%。数字不要手改。 -->",
        "",
        f"- 生成时间：`{now}`",
        f"- 命令：`{command}`",
        f"- 清单：{len(subjects)} 行（" + " / ".join(components) + "）",
        "- 行 54 是 8 个主题预览，行级数字取最差的一份；逐主题数字见本节末。",
        "",
        "| 行 | 组件 | 示例任务名 | 跑的命令 | 图级差 | 均值差 | 包围盒 | 涂色 | 结论 |",
        "| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for subject in subjects:
        item = by_name.get(subject.name)
        if item is None:
            continue
        glyph = {"pass": "✅ pass", "fail": "❌ fail", "error": "⛔ error"}.get(
            item.status, item.status
        )
        detail = item.detail if subject.variants else ""
        lines.append(
            f"| {subject.row} | {subject.component} | `{subject.name}` | {subject.command} |"
            f" {parity._pct(item.pixel)} | {parity._pct(item.mean)} |"
            f" {parity._pt(item.bbox_delta)} pt | {item.styles_skia}:{item.styles_viewer} |"
            f" {glyph}" + (f"（{detail}）" if detail else "") + " |"
        )
    summary = summarize(results, subjects)
    variants = [
        item
        for item in results
        if item.case.startswith("054-ggthemes-eight-") and item.case not in _ROW_NAMES
    ]
    lines += ["", "附：行 54 的 8 个主题逐份数字（取最差者上报）。", ""]
    if variants:
        lines += ["| 主题 | 图级差 | 均值差 | 结论 |", "| --- | ---: | ---: | --- |"]
        for item in variants:
            lines.append(
                f"| `{item.case.rsplit('-', 1)[-1]}` | {parity._pct(item.pixel)} |"
                f" {parity._pct(item.mean)} | {item.status} |"
            )
    lines += [
        "",
        "## 档位与 T2 证据腿",
        "",
        "49 行的双渲染器门槛全部按 T3 判；T2 参考（R 扩展包）的实测数字与 N/A",
        "检索证据在 `docs/notes/sil1209-b3-evidence.md`，两处数字同源。",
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
    for line in _between(text, "| 行 | 组件 | 示例任务名 |", "附：行 54").splitlines():
        if not line.startswith("| ") or line.startswith("| ---") or line.startswith("| 行"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 9:
            continue
        name = cells[2].strip("`")
        status = "pass" if "✅" in cells[8] else "fail" if "❌" in cells[8] else "error"
        rows.append((cells[0], name, status))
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
            "（报告由旧生成器写出，重跑 `pixi run examples:sil1209:b3-dual`）"
        )
    return payload, problems


def check_report(
    path: Path = DEFAULT_REPORT, *, results: list[parity.ParityCase] | None = None
) -> list[str]:
    """静态层：报告覆盖的行、计数与清单同源；给了实测再逐条比 status。"""
    if not path.is_file():
        return [f"{path.relative_to(REPO)} 不存在（跑 `pixi run examples:sil1209:b3-dual` 生成）"]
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
    if payload.get("rows") != len(SUBJECTS):
        problems.append(f"`rows` 写 {payload.get('rows')}，清单是 {len(SUBJECTS)}")
    if results is not None:
        measured = {item.case: item.status for item in results if item.case in _ROW_NAMES}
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
        prog="examples:sil1209:b3-dual",
        description="B3 的 49 个示例逐例过双渲染器门槛（与 viewer:parity 同一判据）。",
    )
    parser.add_argument("--row", type=int, action="append", help="只跑这个行号（可重复）")
    parser.add_argument(
        "--component", action="append", help="只跑这个组件（chord/edge/sankey/...，可重复）"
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
    print("examples:sil1209:b3-dual: 先跑 `pixi run viewer:build`", file=sys.stderr)
    return False


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.check and not args.measure:
        problems = check_report(args.report)
        if problems:
            print("\n".join(problems), file=sys.stderr)
            return 1
        print(f"b3-dual check 通过：{len(SUBJECTS)} 行与报告同源")
        return 0
    if not _require_viewer_build():
        return 1
    subjects = _selected(args)
    if not subjects:
        print("没有匹配的示例", file=sys.stderr)
        return 1
    results = measure(subjects, out=args.out)
    if results is None:
        return 1
    if args.check:
        problems = check_report(args.report, results=results)
        if problems:
            print("\n".join(problems), file=sys.stderr)
            return 1
    if args.no_report:
        return 0 if all(item.status == "pass" for item in results) else 1
    # 部分行（`--row`）不重写入库报告：那会把其余行从表里抹掉。
    if len(subjects) != len(SUBJECTS):
        failed = [item for item in results if item.status != "pass"]
        print(f"跑了 {len(subjects)} 行，未重写入库报告；不过：{len(failed)} 行")
        return 0 if not failed else 1
    report = render_report(
        results,
        now=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        command="pixi run examples:sil1209:b3-dual",
        subjects=SUBJECTS,
    )
    args.report.write_text(report, encoding="utf-8")
    (args.out / "b3-parity.json").write_text(
        json.dumps(summarize(results, SUBJECTS), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    failed = [item for item in results if item.status != "pass"]
    print(f"wrote {args.report.relative_to(REPO)}；{len(results)} 个 case，不过 {len(failed)} 个")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
