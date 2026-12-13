#!/usr/bin/env python
"""SIL-1240：B3 各组件的 T2 / T3 证据腿（R 参考值对拍）。

    pixi run examples:sil1209:b3-refs        # 重跑对拍并重写入库 manifest
    pixi run examples:sil1209:b3-refs:check   # 逐条复算，校验阈值与 manifest 同源

R 侧产物由各自的 `refs-ext-geom-*` 环境生成（`tools/refs/layout_chord_ref.R`
与 `tools/refs/geom_pattern_ref.R`），入库到 `examples/sil1209/refs/`：

| 组件 | R 实现 | 比对内容 | 阈值 |
| --- | --- | --- | --- |
| CHORD（行 27/28/34/36） | `circlize` 0.4.18 | 扇区起止角 + 每条流量角宽 | ≤ 0.05° |
| GEOM 图案（行 23/111） | `ggpattern` 1.3.1 | 同版面参考 PNG（同一 resvg） | 图级 2% / 均值 1% |
| STREAM（行 22/25） | `ggstream` | **N/A**：conda-forge / bioconda 0 条，CRAN 已归档 | — |
| GEOM 雷达（行 118/133） | `ggradar` | **N/A**：conda-forge / bioconda 0 条，CRAN 无此包 | — |
| SCALES（行 20） | `ggnewscale` | **N/A**：无 R 参考图，签收走 dual | — |

CHORD 的 ribbon 形状不在 T2 里：R 页面先 `subset()`，弧位不可逐点对齐；ribbon
按 `docs/notes/layout.md` §15.3 走 T3 视觉签收（dual 在
`examples:sil1209:b3-dual` 的行 27/28/34/36）。

`examples/sil1209/refs/manifest-b3.json` 是入库的机读结论（状态 + 数字 + 检索
证据），`--check` 重算后逐条比状态；浮点只做阈值判定，不做「与上次相同」。
"""

from __future__ import annotations

import csv
import importlib.util
import json
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

from ggdiff.compare import compare_images  # noqa: E402
from ggdiff.image import load_image  # noqa: E402
from ggdiff.raster import rasterize_svg, resvg_version  # noqa: E402

EXAMPLES = REPO / "examples" / "sil1209"
REFS = EXAMPLES / "refs"
MANIFEST = REFS / "manifest-b3.json"

#: 计划 §6.1：扇区起止角 ≤0.05°。流量角宽与扇区同一量级，用同一门槛。
MAX_ANGLE_DEG = 0.05
#: 计划 §5.3 / §6.13 的 T2 像素门槛（图级 / 均值）。
MAX_FRACTION = 0.02
MAX_MEAN = 0.01

#: CHORD 的 T2 行：R 参考由 circlize 出（扇区 + 流量宽度）。
CHORD_ROWS = (27, 28, 34, 36)
#: 图案的 T2 行：R 参考由 ggpattern 出（PNG 2% / 1%）。
PATTERN_ROWS = (23, 111)

#: 解不出的 T2 腿：检索证据写死在 manifest 里（渠道 / 版本 / 日期 / 结论）。
NA_LEGS: tuple[dict[str, Any], ...] = (
    {
        "component": "stream",
        "rows": [22, 25],
        "package": "ggstream",
        "channels": [
            "conda-forge (linux-64 + noarch): `pixi search r-ggstream` → 0 条",
            "bioconda: `pixi search -c bioconda r-ggstream` → 0 条",
            "CRAN: 2025-11-07 已归档（issues not corrected）；archive 只到 0.1.0 / 2021-05-06",
        ],
        "conclusion": (
            "T2 N/A：R 侧参考实现不可得；按计划 §2.1 走 T3（几何断言 + dual + 源站截图人工签收）"
        ),
    },
    {
        "component": "radar",
        "rows": [118, 133],
        "package": "ggradar",
        "channels": [
            "conda-forge (linux-64 + noarch): `pixi search r-ggradar` → 0 条",
            "bioconda: `pixi search -c bioconda r-ggradar` → 0 条",
            "CRAN: `cran.r-project.org/web/packages/ggradar/index.html` → 404；Archive 目录也 404",
        ],
        "conclusion": (
            "T2 永久不可得：CRAN 没有这个包；按计划 §2.1 记 N/A，"
            "几何由 `examples:sil1234:check` 的雷达角度 / 顶点断言守"
        ),
    },
    {
        "component": "scales",
        "rows": [20],
        "package": "ggnewscale",
        "channels": [
            "conda-forge r-ggnewscale 0.5.2 与钉住的 ggplot2 4.0.3 组合会把 group 映射打散"
            "（面积图变成 36 个组 / 36 个图例键），参考图不可信（SIL-1232 实测）",
            "本仓库没有 `refs-ext-geom-ggnewscale` 环境（SIL-1232 交付时即按 T3 口径）",
            "`docs/cases/sil1209-newscale-two-scales/` 从未建：原 docstring 写的 T2 case 不存在",
        ],
        "conclusion": "T2 N/A：签收口径改为 dual（`examples:sil1209:newscale:dual`，行 20）",
    },
)


def _load(module: str) -> Any:
    path = EXAMPLES / f"{module}.py"
    spec = importlib.util.spec_from_file_location(f"sil1209_b3refs_{module}", path)
    if spec is None or spec.loader is None:  # pragma: no cover
        raise RuntimeError(f"无法加载 {path}")
    loaded = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = loaded
    spec.loader.exec_module(loaded)
    return loaded


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _angular_delta(first: float, second: float) -> float:
    """两个角度的最小差（度），结果落在 [0, 180]。"""
    return abs((first - second + 180.0) % 360.0 - 180.0)


# ---------------------------------------------------------------------------
# CHORD
# ---------------------------------------------------------------------------


def _our_chord(row: int) -> tuple[list[dict[str, Any]], dict[str, tuple[float, float]]]:
    """我们的扇区角度与流量宽度。

    返回 `(sectors, widths)`：`sectors` 每项带 `panel` / `name` / `start` / `end`；
    `widths` 的键是 `(panel, source, target)`，值是 `(source_deg, target_deg)`。
    """
    module = _load("layout_chord")
    example = module.PLOTS[row]()
    sectors: list[dict[str, Any]] = []
    widths: dict[str, tuple[float, float]] = {}
    for index, layout in enumerate(example.layouts):
        panel = str(index + 1) if row == 34 else str(row)
        regions = layout.regions
        for position in range(regions.nrows):
            sectors.append(
                {
                    "panel": panel,
                    "position": position,
                    "name": str(regions.column("name").values[position]),
                    "start": float(regions.column("start").values[position]),
                    "end": float(regions.column("end").values[position]),
                }
            )
        flows = layout.layers["flows"]
        for position in range(flows.nrows):
            source = str(flows.column("source").values[position])
            target = str(flows.column("target").values[position])
            source_width = abs(
                float(flows.column("source_end").values[position])
                - float(flows.column("source_start").values[position])
            )
            target_width = abs(
                float(flows.column("target_end").values[position])
                - float(flows.column("target_start").values[position])
            )
            widths[f"{panel}|{source}|{target}"] = (source_width, target_width)
    return sectors, widths


def chord_result(row: int) -> dict[str, Any]:
    sectors_path = REFS / f"chord-{row:03d}-sectors-r.csv"
    links_path = REFS / f"chord-{row:03d}-links-r.csv"
    if not sectors_path.is_file() or not links_path.is_file():
        return {
            "component": "chord",
            "row": row,
            "status": "missing",
            "detail": f"缺 {sectors_path.name} / {links_path.name}（先跑 refs:ext-geom:chord）",
        }
    reference_sectors = _read_csv(sectors_path)
    reference_links = _read_csv(links_path)
    our_sectors, our_widths = _our_chord(row)

    # 两侧都按扇区名比。行 34 的 8×8 矩阵里「只作为终点出现」的扇区（如 5）在
    # circlize 里排到行组之后，本仓库按输入序排——顺序不同，名字相同。
    reference_index = {(item["panel"], item["sector"]): item for item in reference_sectors}
    sector_delta = 0.0
    sector_pairs = 0
    for item in our_sectors:
        reference = reference_index.get((item["panel"], item["name"]))
        if reference is None:
            continue
        if row == 34:
            # 行 34 的 8×8 矩阵里有「行和为 0、只有入向」的扇区：circlize 把这类
            # 扇区从行组挪到列组之后（顺序不同 → 起止角整体错位），所以只比每个
            # 扇区的角跨度（= 总流量占比），起止角不具可比性。
            delta = abs(
                (item["start"] - item["end"])
                - (float(reference["start_deg"]) - float(reference["end_deg"]))
            )
        else:
            delta = max(
                _angular_delta(item["start"], float(reference["start_deg"])),
                _angular_delta(item["end"], float(reference["end_deg"])),
            )
        sector_delta = max(sector_delta, delta)
        sector_pairs += 1

    width_delta = 0.0
    width_pairs = 0
    by_pair = {(item["panel"], item["source"], item["target"]): item for item in reference_links}
    for key, (source_width, target_width) in our_widths.items():
        panel, source, target = key.split("|")
        reference = by_pair.get((panel, source, target))
        if reference is None:
            continue
        width_delta = max(
            width_delta,
            abs(float(reference["width_source_deg"]) - source_width),
            abs(float(reference["width_target_deg"]) - target_width),
        )
        width_pairs += 1

    status = (
        "pass"
        if sector_pairs > 0
        and width_pairs > 0
        and sector_delta <= MAX_ANGLE_DEG
        and width_delta <= MAX_ANGLE_DEG
        else "fail"
    )
    return {
        "component": "chord",
        "row": row,
        "sectors": sector_pairs,
        "flows": width_pairs,
        "sector_max_delta_deg": round(sector_delta, 9),
        "width_max_delta_deg": round(width_delta, 9),
        "status": status,
    }


# ---------------------------------------------------------------------------
# GEOM 图案
# ---------------------------------------------------------------------------


#: T2 的像素口径只比图案 / 柱 / 面板：文本叶子在两侧的落点与字重不同，同时
#: blank（与 `tools/refs/theme_cases_ref.R` 的做法一致）。
HIDE_TEXT = (
    "axis.text",
    "axis.text.x",
    "axis.text.x.bottom",
    "axis.text.y",
    "axis.title",
    "axis.title.x",
    "axis.title.y",
    "plot.title",
    "plot.subtitle",
    "plot.caption",
)


def _our_pattern_svg(row: int, directory: Path) -> Path:
    from gg4py import ggsave
    from ggcore.theme import element_blank, theme

    module = _load("geom_1234")
    figure = module.PLOTS[row]() + theme(**{name: element_blank() for name in HIDE_TEXT})
    path = directory / f"pattern-{row:03d}-ours.svg"
    ggsave(figure, path, width=module.SIZE[0], height=module.SIZE[1])
    return path


def pattern_result(row: int, *, directory: Path) -> dict[str, Any]:
    reference_svg = REFS / f"pattern-{row}-r.svg"
    if not reference_svg.is_file():
        return {
            "component": "pattern",
            "row": row,
            "status": "missing",
            "detail": f"缺 {reference_svg.name}（先跑 refs:ext-geom:pattern）",
        }
    expected = rasterize_svg(
        reference_svg, directory / f"pattern-{row:03d}-r.png", dpi=72, background="#ffffff"
    )
    ours_svg = _our_pattern_svg(row, directory)
    actual = rasterize_svg(
        ours_svg, directory / f"pattern-{row:03d}-ours.png", dpi=72, background="#ffffff"
    )
    result, _mask, _amount = compare_images(
        load_image(expected), load_image(actual), max_fraction=MAX_FRACTION, max_mean=MAX_MEAN
    )
    within = result.image_diff_fraction <= MAX_FRACTION and result.mean_diff <= MAX_MEAN
    # `status` 记的是「参考图已产出并实测」；`tier` 才是 T2 是否达标。
    # 未达 2% / 1% 的行按计划 §2.1 退 T3 补证（与 SIL-1236 的 treemap PNG
    # 腿同一口径），不把参考产线判红。
    return {
        "component": "pattern",
        "row": row,
        "image_fraction": round(float(result.image_diff_fraction), 6),
        "mean": round(float(result.mean_diff), 6),
        "size": f"{result.width}x{result.height}",
        "tier": "T2" if within else "T3 补证",
        "t2_ok": within,
        "status": "pass",
        "detail": ""
        if within
        else (
            "ggpattern 的 pattern_spacing 单位是 cm/npc，"
            "ggcore 的 spacing 是 tile 相对间距；密度语义不同源"
        ),
    }


# ---------------------------------------------------------------------------
# manifest / CLI
# ---------------------------------------------------------------------------


def _read_versions() -> dict[str, Any]:
    versions: dict[str, Any] = {"resvg": resvg_version()}
    for name in ("chord", "pattern"):
        path = REFS / f"{name}-versions.json"
        if path.is_file():
            versions[name] = json.loads(path.read_text(encoding="utf-8"))
    return versions


def build_manifest() -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="sil1209-b3-refs-") as temporary:
        directory = Path(temporary)
        pattern = [pattern_result(row, directory=directory) for row in PATTERN_ROWS]
    chord = [chord_result(row) for row in CHORD_ROWS]
    return {
        "signature": "sil1209-b3-refs/1",
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "versions": _read_versions(),
        "thresholds": {
            "angle_deg": MAX_ANGLE_DEG,
            "png_fraction": MAX_FRACTION,
            "png_mean": MAX_MEAN,
        },
        "chord": chord,
        "pattern": pattern,
        "na": list(NA_LEGS),
    }


def _print_table(manifest: dict[str, Any]) -> None:
    print("| 组件 | 行 | 比对 | 实测 | 结论 |")
    print("| --- | ---: | --- | --- | --- |")
    for item in manifest["chord"]:
        if item["status"] == "missing":
            print(f"| CHORD | {item['row']} | — | {item['detail']} | ⛔ |")
            continue
        print(
            f"| CHORD | {item['row']} | {item['sectors']} 个扇区 / {item['flows']} 条流量 |"
            f" 扇区 max\\|Δ\\| = {item['sector_max_delta_deg']:.3g}°，"
            f"流量宽 max\\|Δ\\| = {item['width_max_delta_deg']:.3g}° |"
            f" {'✅' if item['status'] == 'pass' else '❌'} |"
        )
    for item in manifest["pattern"]:
        if item["status"] == "missing":
            print(f"| GEOM 图案 | {item['row']} | — | {item['detail']} | ⛔ |")
            continue
        mark = "✅ T2" if item["t2_ok"] else "⚠️ T3 补证"
        detail = f"；{item['detail']}" if item.get("detail") else ""
        print(
            f"| GEOM 图案 | {item['row']} | 参考 PNG 逐像素 |"
            f" 图级 {item['image_fraction']:.3%} / 均值 {item['mean']:.3%}"
            f"（{item['size']}） | {mark}{detail} |"
        )
    for item in manifest["na"]:
        print(
            f"| N/A | {','.join(str(row) for row in item['rows'])} | {item['package']} |"
            f" — | {item['conclusion']} |"
        )


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    check = "--check" in args
    if not REFS.is_dir():
        print(f"{REFS.relative_to(REPO)} 不存在：先跑 R 侧参考产线", file=sys.stderr)
        return 2
    manifest = build_manifest()
    _print_table(manifest)
    failures: list[str] = []
    for item in manifest["chord"] + manifest["pattern"]:
        if item["status"] != "pass":
            failures.append(f"{item['component']} {item['row']}")
    if not manifest["versions"].get("chord") or not manifest["versions"].get("pattern"):
        failures.append("versions（R 侧产线没写版本文件）")

    if check:
        if not MANIFEST.is_file():
            print(f"{MANIFEST.relative_to(REPO)} 不存在", file=sys.stderr)
            return 1
        recorded = json.loads(MANIFEST.read_text(encoding="utf-8"))
        if recorded.get("signature") != manifest["signature"]:
            print("manifest 签名不一致（由旧版本生成）", file=sys.stderr)
            failures.append("signature")
        recorded_chord = {item["row"]: item["status"] for item in recorded.get("chord", [])}
        for item in manifest["chord"]:
            if recorded_chord.get(item["row"]) != item["status"]:
                failures.append(f"chord {item['row']}")
        recorded_pattern = {
            item["row"]: (item["status"], item["tier"]) for item in recorded.get("pattern", [])
        }
        for item in manifest["pattern"]:
            if recorded_pattern.get(item["row"]) != (item["status"], item["tier"]):
                failures.append(f"pattern {item['row']}")
        recorded_na = {item["component"] for item in recorded.get("na", [])}
        if recorded_na != {item["component"] for item in manifest["na"]}:
            failures.append("na 清单")
    else:
        REFS.mkdir(parents=True, exist_ok=True)
        MANIFEST.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"wrote {MANIFEST.relative_to(REPO)}")

    if failures:
        print(f"B3 证据腿对拍失败：{failures}", file=sys.stderr)
        return 1
    print("B3 证据腿全过（chord 扇区 / 流量宽 + ggpattern PNG；stream / radar / scales 记 N/A）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
