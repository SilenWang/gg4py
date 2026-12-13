"""SIL-1226 · B3-VORONOI：1 例 Voronoi 树图（计划 §6.5，SIL-1196 行 136）。

布局在 ``src/ggcore/layout/voronoi.py``（纯 numpy：Bowyer–Watson Delaunay +
半平面裁剪 + 固定轮数 Lloyd），本文件只负责把 ``LayoutResult`` 交给现有的
``geom_polygon`` / ``geom_path`` / ``geom_text`` 画出来：**不改内核、不新增 geom、
不改注册表**。

数据是 SRplot 行 136 的两级结构（类别 → 条目 → 计数），确定性合成值，
用来核对层级与标签，不声称是真实统计。

**无权版本的口径**：每个父区域内的单元面积只由种子位置决定，接近相等；
``value`` 只用于标签与「加权版本应占多少面积」的对照（``regions.area_error``），
**不驱动单元大小**。源站用加性加权 Voronoi，差异见
``docs/notes/layout.md`` §12.4；加权版不在 SIL-1226 范围内。

命令：

```
pixi run examples:sil1209:voronoi          # 写 out/136-voronoi-treemap.{svg,png}
pixi run examples:sil1209:voronoi:check    # 面积和 / 凸性 / 种子包含 / IR 预算 / 确定性
```
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_SRC = _HERE.parents[1] / "src"
for _path in (str(_SRC), str(_HERE)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import numpy as np

from ggcore.ir import encode
from ggcore.layout import LayoutResult
from ggcore.layout.voronoi import voronoi_treemap
from ggcore.plot import (
    aes,
    coord_fixed,
    geom_path,
    geom_polygon,
    geom_text,
    ggplot,
    scale_fill_manual,
    scale_x_continuous,
    scale_y_continuous,
    theme_void,
)
from ggcore.plotspec import build_scene
from ggcore.theme import margin, theme
from ggio.frame import to_column_table

SIZE = (4.6, 4.6)
IR_LIMIT = 512 * 1024
#: 计划 §6.5 的门槛：单元面积和 = 父区域，误差 ≤ 0.5%。
AREA_TOL = 0.005
ROW = 136
SLUG = "voronoi-treemap"
ROWS = (ROW,)

#: SRplot 行 136 的两级数据（类别 → 条目 → 计数）。值刻意取在相近量级：
#: 无权 Voronoi 的单元面积近似相等，值差太大时图上会明显不成比例；加权版才是
#: 源站的严格口径（§12.4）。条目名用短名，避免小单元里标签溢出。
DATA: dict[str, list[object]] = {
    "class": [
        "Amino acids",
        "Amino acids",
        "Amino acids",
        "Amino acids",
        "Amino acids",
        "Fatty acids",
        "Fatty acids",
        "Fatty acids",
        "Fatty acids",
        "Fatty acids",
        "Carbohydrates",
        "Carbohydrates",
        "Carbohydrates",
        "Carbohydrates",
        "Carbohydrates",
        "Nucleotides",
        "Nucleotides",
        "Nucleotides",
        "Nucleotides",
        "Nucleotides",
    ],
    "compound": [
        "Ala",
        "Gly",
        "Ser",
        "Pro",
        "Leu",
        "C16:0",
        "C18:1",
        "C18:2",
        "C14:0",
        "C20:4",
        "Glc",
        "Fru",
        "Suc",
        "Mal",
        "Lac",
        "ATP",
        "GTP",
        "NAD",
        "FAD",
        "CoA",
    ],
    "count": [
        15.0,
        14.0,
        12.0,
        10.0,
        9.0,
        14.0,
        13.0,
        11.0,
        10.0,
        8.0,
        13.0,
        12.0,
        11.0,
        9.0,
        7.0,
        12.0,
        11.0,
        10.0,
        9.0,
        8.0,
    ],
}

#: 顶层类别的配色（与既有 B2 示例同一套柔和色）。
GROUP_COLOURS = {
    "Amino acids": "#4C72B0",
    "Fatty acids": "#DD8452",
    "Carbohydrates": "#55A868",
    "Nucleotides": "#C44E52",
}


def build_layout() -> LayoutResult:
    """行 136 的布局（每次调用都重新算，便于确定性对拍）。"""
    return voronoi_treemap(
        to_column_table(DATA),
        "count",
        levels=("class", "compound"),
        xlim=(0.0, 1.0),
        ylim=(0.0, 1.0),
    )


LAYOUT = build_layout()


def _group_fill(result: LayoutResult) -> dict[str, list[object]]:
    parents = result.table.column("parent").values.tolist()
    names = list(dict.fromkeys(parents))
    fallback = ("#8172B3", "#937860", "#DA8BC3", "#B07AA1")
    colours = {
        name: GROUP_COLOURS.get(name, fallback[index % len(fallback)])
        for index, name in enumerate(names)
    }
    frame = {
        name: result.table.column(name).values.tolist()
        for name in ("x", "y", "group", "label", "value", "parent", "path")
    }
    frame["fill"] = [colours[parent] for parent in parents]
    return frame


def _outline_frame(result: LayoutResult) -> dict[str, list[object]]:
    """父区域轮廓（每个父多边形闭合），用于画大洲边界。"""
    table = result.layer("parents")
    xs = table.column("x").values
    ys = table.column("y").values
    groups = table.column("group").values.tolist()
    frame: dict[str, list[object]] = {"x": [], "y": [], "group": []}
    for group in dict.fromkeys(groups):
        indices = [index for index, name in enumerate(groups) if name == group]
        ring_x = [float(xs[index]) for index in indices]
        ring_y = [float(ys[index]) for index in indices]
        frame["x"].extend(ring_x + ring_x[:1])
        frame["y"].extend(ring_y + ring_y[:1])
        frame["group"].extend([group] * (len(ring_x) + 1))
    return frame


def _text_frame(result: LayoutResult, layer: str) -> dict[str, list[object]]:
    table = result.layer(layer)
    return {
        "x": table.column("x").values.tolist(),
        "y": table.column("y").values.tolist(),
        "label": table.column("label").values.tolist(),
    }


def _group_text_frame(result: LayoutResult) -> dict[str, list[object]]:
    """类别标签放在父区域左上角的内缩位置，避开内部单元边界。"""
    parents = _polygon_map(result.layer("parents"), key="path")
    table = result.layer("groups")
    paths = table.column("path").values.tolist()
    labels = table.column("label").values.tolist()
    values = table.column("value").values
    seen: dict[str, int] = {}
    for index, path in enumerate(paths):
        seen.setdefault(path, index)
    frame: dict[str, list[object]] = {"x": [], "y": [], "label": []}
    for path, index in seen.items():
        polygon = parents[path]
        xmin, ymin = polygon.min(axis=0)
        xmax, ymax = polygon.max(axis=0)
        frame["x"].append(float(xmin + 0.03 * (xmax - xmin)))
        frame["y"].append(float(ymax - 0.03 * (ymax - ymin)))
        frame["label"].append(f"{labels[index]}\n{values[index]:.1f}")
    return frame


def plot_136() -> ggplot:
    """行 136 · Voronoi treemaps：两级嵌套 + 类别边界 + 条目标签。"""
    frame = _group_fill(LAYOUT)
    fills = {colour: colour for colour in dict.fromkeys(frame["fill"])}
    groups = _group_text_frame(LAYOUT)
    compounds = _text_frame(LAYOUT, "labels")
    outline = _outline_frame(LAYOUT)
    plot = (
        ggplot(
            to_column_table(frame),
            aes(x="x", y="y", group="group", fill="fill"),
        )
        + geom_polygon(colour="#FFFFFF", linewidth=0.35)
        + geom_path(
            data=to_column_table(outline),
            mapping=aes(x="x", y="y", group="group"),
            inherit_aes=False,
            colour="#2F2F2F",
            linewidth=0.55,
        )
        + scale_fill_manual(values=fills)
        + geom_text(
            data=to_column_table(groups),
            mapping=aes(x="x", y="y", label="label"),
            inherit_aes=False,
            size=2.2,
            colour="#FFFFFF",
            fontface="bold",
            hjust=0.0,
            vjust=1.0,
        )
        + geom_text(
            data=to_column_table(compounds),
            mapping=aes(x="x", y="y", label="label"),
            inherit_aes=False,
            size=1.35,
            colour="#FFFFFF",
        )
        + coord_fixed()
        + scale_x_continuous(limits=(0.0, 1.0), expand=(0.0, 0.0))
        + scale_y_continuous(limits=(0.0, 1.0), expand=(0.0, 0.0))
        + theme_void()
        + theme(
            **{
                "legend.position": "none",
                "plot.margin": margin(4, 4, 4, 4),
            }
        )
    )
    return plot


# ---------------------------------------------------------------------------
# 几何审计 / 渲染 / CLI
# ---------------------------------------------------------------------------


def _area(polygon: np.ndarray) -> float:
    x = polygon[:, 0]
    y = polygon[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def _inside(polygon: np.ndarray, point: np.ndarray) -> bool:
    for index in range(polygon.shape[0]):
        a = polygon[index]
        b = polygon[(index + 1) % polygon.shape[0]]
        cross = (b[0] - a[0]) * (point[1] - a[1]) - (b[1] - a[1]) * (point[0] - a[0])
        if cross < -1e-12:
            return False
    return True


def _polygon_map(table, key: str = "group") -> dict[str, np.ndarray]:
    keys = table.column(key).values.tolist()
    xs = table.column("x").values
    ys = table.column("y").values
    polygons: dict[str, list[list[float]]] = {}
    for name, x, y in zip(keys, xs, ys, strict=True):
        polygons.setdefault(name, []).append([float(x), float(y)])
    return {name: np.asarray(points) for name, points in polygons.items()}


def audit(result: LayoutResult) -> tuple[list[str], dict[str, float]]:
    """三条硬约束 + IR 预算；返回问题列表与实测数字。"""
    problems: list[str] = []
    regions = result.regions
    areas = regions.column("area").values
    paths = regions.column("path").values.tolist()
    groups = regions.column("group").values.tolist()
    seeds_x = regions.column("seed_x").values
    seeds_y = regions.column("seed_y").values
    polygons = _polygon_map(result.table)
    regions_by_group = dict(zip(groups, range(len(groups)), strict=True))

    root_area = float(result.meta["root_area"])
    area_error = abs(float(areas.sum()) - root_area) / root_area
    if area_error > AREA_TOL:
        problems.append(f"面积和误差 {area_error:.3e} > {AREA_TOL}")

    # 每个父区域：子单元面积和 == 父区域面积。
    parent_table = result.layer("parents")
    parent_paths = parent_table.column("path").values.tolist()
    parent_areas = parent_table.column("area").values
    parent_area: dict[str, float] = {}
    for path, area in zip(parent_paths, parent_areas, strict=True):
        parent_area[path] = float(area)
    children_area: dict[str, float] = {}
    for path, area in zip(paths, areas, strict=True):
        parent = path.rsplit("/", 1)[0]
        children_area[parent] = children_area.get(parent, 0.0) + float(area)
    parent_error = max(
        (abs(children_area[path] - total) / total for path, total in parent_area.items()),
        default=0.0,
    )
    if parent_error > AREA_TOL:
        problems.append(f"父区域面积误差 {parent_error:.3e} > {AREA_TOL}")

    # 单元凸：每个叶子多边形相邻边的叉积不得为负。
    violation = 0.0
    for polygon in polygons.values():
        for index in range(polygon.shape[0]):
            a = polygon[index]
            b = polygon[(index + 1) % polygon.shape[0]]
            c = polygon[(index + 2) % polygon.shape[0]]
            cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            violation = min(violation, float(cross))
    if violation < -1e-9:
        problems.append(f"凸性失败：最小叉积 {violation:.3e} < -1e-9")

    # 种子包含：每个叶子的种子必须落在它自己的多边形内。
    contained = 0
    for group, index in regions_by_group.items():
        if _inside(polygons[group], np.array([float(seeds_x[index]), float(seeds_y[index])])):
            contained += 1
    if contained != len(groups):
        problems.append(f"种子包含失败：{contained}/{len(groups)}")

    # 单元面积与多边形面积一致。
    polygon_area_error = max(
        abs(_area(polygons[group]) - float(areas[index]))
        for group, index in regions_by_group.items()
    )
    if polygon_area_error > 1e-12:
        problems.append(f"多边形面积与区域表不一致：{polygon_area_error:.3e}")

    numbers = {
        "area_error": area_error,
        "parent_error": parent_error,
        "convexity_violation": violation,
        "seeds_contained": float(contained),
        "leaf_count": float(len(groups)),
        "max_area_share_error": float(result.meta["max_area_target_error"]),
        "polygon_area_error": polygon_area_error,
    }
    return problems, numbers


def check() -> int:
    problems: list[str] = []
    result = LAYOUT
    found, numbers = audit(result)
    problems.extend(found)

    second = build_layout()
    digest_first = hashlib.sha256(
        np.concatenate([result.table.column("x").values, result.table.column("y").values]).tobytes()
    ).hexdigest()
    digest_second = hashlib.sha256(
        np.concatenate([second.table.column("x").values, second.table.column("y").values]).tobytes()
    ).hexdigest()
    if digest_first != digest_second:
        problems.append("确定性失败：两次布局的顶点不同")

    scene = build_scene({"plot": plot_136(), "size": list(SIZE)})
    ir_size = len(encode(scene))
    if ir_size > IR_LIMIT:
        problems.append(f"单图 IR {ir_size} B > {IR_LIMIT} B")

    print(f"row {ROW}: {numbers['leaf_count']:.0f} 个叶子单元")
    print(
        f"面积和误差 {numbers['area_error']:.3e} | 父区域面积误差 {numbers['parent_error']:.3e} | "
        f"凸性最小叉积 {numbers['convexity_violation']:.3e} | "
        f"种子包含 {numbers['seeds_contained']:.0f}/{numbers['leaf_count']:.0f} | "
        f"多边形面积误差 {numbers['polygon_area_error']:.3e}"
    )
    print(
        f"无权版与加权版的面积份额差：max {100.0 * numbers['max_area_share_error']:.1f}%"
        "（不参与验收；见 docs/notes/layout.md §12.4）"
    )
    print(f"IR {ir_size} B | 两次构建 sha256 {'一致' if digest_first == digest_second else '不同'}")
    if problems:
        for problem in problems:
            print(f"FAIL {problem}", file=sys.stderr)
        return 1
    print("ok: 面积和 / 凸性 / 种子包含 / IR 预算 / 确定性全部通过")
    return 0


def render(directory: Path) -> int:
    from gg4py import ggsave

    directory.mkdir(parents=True, exist_ok=True)
    figure = plot_136()
    for suffix in ("svg", "png"):
        target = directory / f"{ROW:03d}-{SLUG}.{suffix}"
        ggsave(figure, target, width=SIZE[0], height=SIZE[1])
        print(f"row {ROW:>3}  → {target}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument(
        "--out", type=Path, default=_HERE / "out", metavar="DIR", help="逐例产物目录"
    )
    options = parser.parse_args(argv)
    if options.check:
        return check()
    return render(options.out)


if __name__ == "__main__":
    raise SystemExit(main())
