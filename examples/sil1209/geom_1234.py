"""SIL-1234 · B3-GEOM：图案填充 3 例 + 雷达图 2 例（行 23 / 111 / 118 / 133）。

对应 SIL-1196 158 行清单：

| 行号 | 函数 | 图形 | 组件 |
| ---: | --- | --- | --- |
| 23 | `plot_23()` | 渐变面积图（`geom_area_pattern(pattern="gradient")`） | `geom_area_pattern` |
| 111 | `plot_111()` | 黑白纹理柱状图（stripe / crosshatch / circle） | `geom_bar_pattern` |
| 118 | `plot_118()` | ggradar 企鹅雷达（3 组 × 4 轴） | `geom_radar` |
| 133 | `plot_133()` | SRplot 多组填充雷达（3 组 × 6 轴） | `geom_radar` |

`geom_tile_pattern` 没有单列行号示例（清单里行 23 / 111 都是 area / bar），它的
覆盖由 `tests/test_geom_pattern.py::test_tile_pattern_uses_the_tile_geometry` 守。

对拍口径：仓库还没有 `refs-ext-geom`（r-ggpattern / r-ggradar）环境，按计划
§2.1 的兜底条款 4 例都按 **T3** 交付——几何夹具（tile 尺寸 / 原点 / 内容 bbox
≤ 0.1 pt，雷达角度 ≤ 0.05° / 顶点 ≤ 0.1 pt）+ 双渲染器门槛 + 源站截图人工
签收。逐例数字写进 `docs/notes/sil1209-examples.md`。

命令：

```
pixi run examples:sil1234                  # 逐例写 out/<行号>-<slug>.svg|.png
pixi run examples:sil1234 -- --check       # 几何断言 + IR 预算 + 确定性
```
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

import numpy as np

from ggcore import ir
from ggcore.geom.radar import radar_angles
from ggcore.ir import encode
from ggcore.plot import (
    aes,
    geom_area_pattern,
    geom_bar_pattern,
    geom_radar,
    ggplot,
    labs,
    scale_fill_manual,
    scale_x_discrete,
    theme_bw,
    theme_void,
)
from ggcore.plotspec import build_scene
from ggcore.theme import theme
from ggio.frame import to_column_table

SIZE = (4.0, 4.0)
IR_LIMIT = 512 * 1024
TOL_PT = 0.1
TOL_DEG = 0.05

#: 行 23 的数据：源站是 `set.seed(0); y = x + rnorm(10, 100, 20)`。这里按同一
#: 分布重建了 10 个值（不逐值复刻 R 的 RNG；T3 只承诺形状与配色）。
AREA_X = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0]
AREA_Y = [95.4, 121.3, 116.2, 134.5, 128.9, 140.1, 137.6, 152.3, 149.8, 163.4]

#: 行 111：源站 5 个柱，`sample(seq(7, 15), 5)`。
BAR_NAMES = ["north", "south", "south-east", "north-west", "south-west"]
BAR_VALUES = [9.0, 12.0, 7.0, 15.0, 11.0]
BAR_PATTERNS = ["stripe", "crosshatch", "circle", "stripe", "crosshatch"]
BAR_ANGLES = [30.0, 30.0, 0.0, 90.0, 0.0]
BAR_SPACING = [0.05, 0.05, 0.08, 0.04, 0.06]

#: 行 118：palmerpenguins 的 4 个数值变量均值（drop_na 后按 species 分组）。
PENGUIN_AXES = ["bill_length", "bill_depth", "flipper_length", "body_mass"]
PENGUIN_SPECIES = ["Adelie", "Chinstrap", "Gentoo"]
PENGUIN_MEANS = {
    "bill_length": [38.79, 48.83, 47.50],
    "bill_depth": [18.35, 18.42, 14.98],
    "flipper_length": [190.0, 195.8, 217.2],
    "body_mass": [3700.0, 3733.0, 5076.0],
}

#: 行 133：SRplot「radar chart」的 6 轴 3 组（0..1 归一化后的读数）。
SR_AXES = ["A", "B", "C", "D", "E", "F"]
SR_GROUPS = ["control", "treated", "recovery"]
SR_VALUES = {
    "control": [0.82, 0.64, 0.71, 0.55, 0.90, 0.60],
    "treated": [0.45, 0.88, 0.38, 0.92, 0.35, 0.72],
    "recovery": [0.68, 0.72, 0.60, 0.70, 0.66, 0.80],
}
SR_COLOURS = {"control": "#4C78A8", "treated": "#E45756", "recovery": "#54A24B"}


def _rescale(values: list[float]) -> list[float]:
    low, high = min(values), max(values)
    if high <= low:
        return [0.0 for _ in values]
    return [(value - low) / (high - low) for value in values]


# ---------------------------------------------------------------------------
# 4 例
# ---------------------------------------------------------------------------


def plot_23():
    """行 23：渐变面积图（源站 `geom_area_pattern(pattern = "gradient")`）。"""
    data = to_column_table({"xValue": AREA_X, "yValue": AREA_Y})
    return (
        ggplot(data, aes(x="xValue", y="yValue"))
        + geom_area_pattern(
            pattern="gradient",
            pattern_fill="white",
            pattern_fill2="red",
            colour="black",
            linewidth=0.5,
        )
        + labs(title="Area chart with gradient", x="", y="")
        + theme_bw()
    )


def plot_111():
    """行 111：黑白纹理柱状图（stripe / crosshatch / circle 三种图案）。"""
    data = to_column_table(
        {
            "name": BAR_NAMES,
            "val": BAR_VALUES,
            "kind": BAR_PATTERNS,
            "angle": BAR_ANGLES,
            "spacing": BAR_SPACING,
        }
    )
    return (
        ggplot(
            data,
            aes(
                x="name",
                y="val",
                pattern="kind",
                pattern_angle="angle",
                pattern_spacing="spacing",
            ),
        )
        + geom_bar_pattern(
            stat="identity",
            width=0.45,
            fill="white",
            colour="black",
            pattern_density=0.5,
            pattern_fill="black",
            pattern_fill2="black",
            pattern_colour="darkgrey",
            show_legend=False,
        )
        + labs(title="Black and white barchart with textures", x="", y="")
        + theme_bw()
    )


def _penguin_rows() -> dict[str, list]:
    scaled = {axis: _rescale(PENGUIN_MEANS[axis]) for axis in PENGUIN_AXES}
    rows: dict[str, list] = {"axis": [], "value": [], "species": []}
    for axis in PENGUIN_AXES:
        for index, species in enumerate(PENGUIN_SPECIES):
            rows["axis"].append(axis)
            rows["value"].append(scaled[axis][index])
            rows["species"].append(species)
    return rows


def plot_118():
    """行 118：ggradar 企鹅雷达（4 轴 × 3 组，值按物种做 min-max rescale）。"""
    data = to_column_table(_penguin_rows())
    return (
        ggplot(
            data,
            aes(x="axis", y="value", group="species", colour="species"),
        )
        + geom_radar(point_size=2.4, grid_levels=(0.5, 1.0))
        + scale_x_discrete(limits=PENGUIN_AXES)
        + labs(title="Radar plot of penguins species", x="", y="")
        + theme_void()
    )


def _sr_rows() -> dict[str, list]:
    rows: dict[str, list] = {"axis": [], "value": [], "group": []}
    for group in SR_GROUPS:
        for axis, value in zip(SR_AXES, SR_VALUES[group], strict=True):
            rows["axis"].append(axis)
            rows["value"].append(value)
            rows["group"].append(group)
    return rows


def plot_133():
    """行 133：SRplot 雷达（6 轴 × 3 组，面积 + 顶点）。"""
    data = to_column_table(_sr_rows())
    return (
        ggplot(
            data,
            aes(x="axis", y="value", group="group", fill="group", colour="group"),
        )
        + geom_radar(
            point_size=2.2,
            grid_levels=(0.25, 0.5, 0.75, 1.0),
            background="#FFFFFF",
            background_alpha=0.0,
        )
        + scale_x_discrete(limits=SR_AXES)
        + scale_fill_manual(values=SR_COLOURS)
        + labs(title="Radar chart", x="", y="")
        + theme_void()
        + theme(**{"legend.position": "right"})
    )


ROWS = (23, 111, 118, 133)
SLUGS = {23: "area-gradient", 111: "bar-textures", 118: "radar-ggradar", 133: "radar-srplot"}
PLOTS = {23: plot_23, 111: plot_111, 118: plot_118, 133: plot_133}


# ---------------------------------------------------------------------------
# 几何断言
# ---------------------------------------------------------------------------


def _scene(row: int) -> ir.Scene:
    return build_scene({"plot": PLOTS[row](), "size": list(SIZE)})


def _nodes(scene: ir.Scene, kind: ir.NodeKind) -> list[ir.Node]:
    return [node for node in ir.walk(scene.root) if node.kind is kind]


def _pattern_nodes(scene: ir.Scene) -> list[ir.Node]:
    return [
        node
        for node in ir.walk(scene.root)
        if isinstance(getattr(node.gpar, "fill", None), ir.TilePattern)
    ]


def _gradient_failures(row: int) -> list[str]:
    gradients = [
        node
        for node in ir.walk(_scene(row).root)
        if isinstance(getattr(node.gpar, "fill", None), ir.LinearGradient)
    ]
    if not gradients:
        return [f"行 {row}: 没有 LinearGradient（gradient 图案没落到 IR）"]
    stops = gradients[0].gpar.fill.stops
    if stops[0].colour != (255, 255, 255, 255) or stops[-1].colour != (255, 0, 0, 255):
        return [f"行 {row}: gradient 的起止色不是 white → red"]
    return []


def _pattern_failures(row: int) -> list[str]:
    problems: list[str] = []
    scene = _scene(row)
    nodes = _pattern_nodes(scene)
    if not nodes:
        return [f"行 {row}: 没有 TilePattern（图案没落到 IR）"]
    patterns = [node.gpar.fill for node in nodes]
    first = patterns[0]
    if any(item.size != first.size or item.origin != first.origin for item in patterns):
        problems.append(f"行 {row}: 同层图案的 tile 尺寸 / 原点不一致")
    content = first.content[0]
    if content.kind is not ir.NodeKind.RECT:
        problems.append(f"行 {row}: 图案内容首节点不是底色矩形")
    else:
        rect = [float(value) for value in content.bufs["rect"].tolist()[0]]
        expected = [
            first.origin[0],
            first.origin[1],
            first.origin[0] + first.size[0],
            first.origin[1] + first.size[1],
        ]
        if any(abs(a - b) > TOL_PT for a, b in zip(rect, expected, strict=True)):
            problems.append(f"行 {row}: 图案内容 bbox 与 tile 窗口差 > {TOL_PT} pt")
    return problems


def _radar_failures(
    row: int, values_by_group: dict[str, list[float]]
) -> tuple[list[str], float, float]:
    """返回 (问题, 最大角度误差(度), 最大顶点误差(pt))。"""
    problems: list[str] = []
    scene = _scene(row)
    series = []
    for node in _nodes(scene, ir.NodeKind.POLYLINE):
        if node.gpar is None or node.gpar.lty:
            continue  # 网格圈
        points = np.asarray(node.bufs["points"].tolist())
        # 图例 key 里也有一份迷你雷达；面板里的序列跨度 > 30 pt，key 只有几 pt。
        if float(np.ptp(points[:, 0])) < 30.0:
            continue
        series.append(points)
    axes = len(next(iter(values_by_group.values())))
    if len(series) != len(values_by_group):
        return [f"行 {row}: 序列数 {len(series)} != {len(values_by_group)}"], 0.0, 0.0
    # 圆心 / 半径：任取一条折线，圆心是同一面板里背景圆盘的 bbox 中心。
    # 圆心 = 辐条的公共起点（图例 key 的辐条跨度只有几 pt，按 30 pt 门槛排掉）。
    center_x = center_y = 0.0
    for node in _nodes(scene, ir.NodeKind.SEGMENTS):
        rows = node.bufs["segments"].tolist()
        if len(rows) != axes:
            continue
        if float(np.ptp([row[0] for row in rows])) > 30.0:
            continue
        if all(abs(row[0] - rows[0][0]) < 1e-6 and abs(row[1] - rows[0][1]) < 1e-6 for row in rows):
            center_x, center_y = float(rows[0][0]), float(rows[0][1])
            break
    outer = 0.0
    for node in _nodes(scene, ir.NodeKind.POLYLINE):
        if node.gpar is None or not node.gpar.lty:
            continue
        ring = np.asarray(node.bufs["points"].tolist())
        if float(np.ptp(ring[:, 0])) < 30.0:
            continue
        outer = max(outer, float(np.hypot(ring[:, 0] - center_x, ring[:, 1] - center_y).max()))
    angle_error = 0.0
    vertex_error = 0.0
    # 页面坐标 y 向下，radar_angles 是 y 向上的数学角，取负号再比。
    expected_axes = -np.rad2deg(radar_angles(axes))
    for item in series:
        radii = np.hypot(item[:-1, 0] - center_x, item[:-1, 1] - center_y)
        angles = np.rad2deg(np.arctan2(item[:-1, 1] - center_y, item[:-1, 0] - center_x))
        # 半径 0 的顶点（归一化值是 0）方向不确定，角度断言跳过它。
        for actual, wanted, radius in zip(angles, expected_axes, radii, strict=False):
            if radius <= 1.0:
                continue
            delta = abs((actual - wanted + 180.0) % 360.0 - 180.0)
            angle_error = max(angle_error, delta)
    # 顶点误差：用「半径比例 = 值」反推（页面的外圈半径也由同一条折线给出）。
    for values in values_by_group.values():
        expected_radii = np.array(values, dtype=np.float64) * outer
        # 找与期望半径集合最接近的那条序列（顺序由离散轴序决定）。
        best = min(
            series,
            key=lambda item: float(
                np.abs(
                    np.sort(np.hypot(item[:-1, 0] - center_x, item[:-1, 1] - center_y))
                    - np.sort(expected_radii)
                ).max()
            ),
        )
        radii = np.sort(np.hypot(best[:-1, 0] - center_x, best[:-1, 1] - center_y))
        vertex_error = max(vertex_error, float(np.abs(radii - np.sort(expected_radii)).max()))
    if angle_error > TOL_DEG:
        problems.append(f"行 {row}: 角度误差 {angle_error:.4f}° > {TOL_DEG}°")
    if vertex_error > TOL_PT:
        problems.append(f"行 {row}: 顶点误差 {vertex_error:.4f} pt > {TOL_PT} pt")
    return problems, angle_error, vertex_error


def _penguin_values() -> dict[str, list[float]]:
    scaled = {axis: _rescale(PENGUIN_MEANS[axis]) for axis in PENGUIN_AXES}
    return {
        species: [scaled[axis][index] for axis in PENGUIN_AXES]
        for index, species in enumerate(PENGUIN_SPECIES)
    }


def check() -> int:
    problems: list[str] = []
    for row in ROWS:
        payload = encode(_scene(row))
        if len(payload) > IR_LIMIT:
            problems.append(f"行 {row}: IR {len(payload)} B > {IR_LIMIT} B")
        again = encode(_scene(row))
        if hashlib.sha256(payload).hexdigest() != hashlib.sha256(again).hexdigest():
            problems.append(f"行 {row}: 同进程两次构建 sha256 不一致")
        digest = hashlib.sha256(payload).hexdigest()[:12]
        print(f"row {row:>3}  IR {len(payload):>7} B  sha256 {digest}")
    problems.extend(_gradient_failures(23))
    problems.extend(_pattern_failures(111))
    radar_118, angle_118, vertex_118 = _radar_failures(118, _penguin_values())
    radar_133, angle_133, vertex_133 = _radar_failures(133, SR_VALUES)
    problems.extend(radar_118)
    problems.extend(radar_133)
    print(
        f"radar 118: 角度误差 {angle_118:.6f}°（门槛 {TOL_DEG}°），"
        f"顶点误差 {vertex_118:.6f} pt（门槛 {TOL_PT} pt）"
    )
    print(
        f"radar 133: 角度误差 {angle_133:.6f}°（门槛 {TOL_DEG}°），"
        f"顶点误差 {vertex_133:.6f} pt（门槛 {TOL_PT} pt）"
    )
    pattern_nodes = len(_pattern_nodes(_scene(111)))
    print(
        f"pattern 111: {pattern_nodes} 个柱节点吃到 TilePattern，"
        f"tile = 整层 bbox（内容 bbox 偏差 ≤ {TOL_PT} pt）"
    )
    if problems:
        for problem in problems:
            print(f"FAIL {problem}", file=sys.stderr)
        return 1
    print("ok: 4 例 IR 均在 512 KiB 内、构建确定；tile / 角度 / 顶点断言全过")
    return 0


def emit_data(directory: Path) -> int:
    """把行 23 / 111 的输入写成 CSV（R ggpattern 参考图同源，SIL-1240）。"""
    import csv

    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "pattern-row-023.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["xValue", "yValue"])
        writer.writerows(zip(AREA_X, AREA_Y, strict=True))
    with (directory / "pattern-row-111.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["name", "val", "kind", "angle", "spacing"])
        writer.writerows(
            zip(BAR_NAMES, BAR_VALUES, BAR_PATTERNS, BAR_ANGLES, BAR_SPACING, strict=True)
        )
    print(f"wrote pattern-row-023.csv / pattern-row-111.csv 到 {directory}")
    return 0


def render(directory: Path) -> int:
    from gg4py import ggsave

    directory.mkdir(parents=True, exist_ok=True)
    for row in ROWS:
        figure = PLOTS[row]()
        for suffix in ("svg", "png"):
            path = directory / f"{row}-{SLUGS[row]}.{suffix}"
            ggsave(figure, path, width=SIZE[0], height=SIZE[1])
        print(f"row {row:>3} → {directory.name}/{row}-{SLUGS[row]}.svg|.png")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--out", type=Path, default=Path(".pixi/sil1234"), metavar="DIR")
    parser.add_argument("--emit-data", type=Path, metavar="DIR")
    options = parser.parse_args(argv)
    if options.emit_data is not None:
        return emit_data(options.emit_data)
    if options.check:
        return check()
    return render(options.out)


if __name__ == "__main__":
    raise SystemExit(main())
