"""示例：`gg4py.sankey.ggsankey()` 与 `ggalluvial()` 的高层桑基 / 冲积图。

两张图都用确定性数据，不下载任何外部数据；同一台机器上重跑得到逐字节相同的
PNG / SVG：

- `sankey`：能源 → 载体 → 部门的三阶段桑基（8 节点、12 条流量带），端点外侧
  标签、中间列节点内嵌标签，默认重心排序。
- `alluvial`：Titanic 的 Class × Sex × Survived 冲积图（8 节点、12 条流量带，
  2201 人），权重列 `n`，类别按首次出现顺序、底部标出列名。

    pixi run examples:sankey          # 重画 sankey.* / alluvial.*
    pixi run examples:sankey:check    # 节点 / 流量比例 / 端口 / IR 预算断言
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

import numpy as np

from gg4py.sankey import ggalluvial, ggsankey
from ggcore.ir import encode
from ggcore.layout.sankey import alluvial_layout, sankey_layout
from ggcore.plotspec import build_scene

HERE = Path(__file__).resolve().parent
SIZE_IN = (4.9, 3.7)
ALLUVIAL_SIZE_IN = (5.4, 4.0)
IR_BUDGET = 512 * 1024

#: 行 40 / 41 的三阶段能源流（入出平衡，共 150 单位 / 级）。
ENERGY: list[tuple[str, str, float]] = [
    ("Coal", "Electricity", 40.0),
    ("Coal", "Heat", 20.0),
    ("Gas", "Electricity", 35.0),
    ("Gas", "Heat", 15.0),
    ("Oil", "Electricity", 15.0),
    ("Oil", "Heat", 25.0),
    ("Electricity", "Industry", 40.0),
    ("Electricity", "Homes", 30.0),
    ("Electricity", "Transport", 20.0),
    ("Heat", "Industry", 15.0),
    ("Heat", "Homes", 20.0),
    ("Heat", "Transport", 25.0),
]

#: R `datasets::Titanic` 的 16 个组合（总数 2201）。
TITANIC = {
    "Class": ["1st"] * 4 + ["2nd"] * 4 + ["3rd"] * 4 + ["Crew"] * 4,
    "Sex": ["Male", "Male", "Female", "Female"] * 4,
    "Survived": ["No", "Yes", "No", "Yes"] * 4,
    "n": [
        118.0,
        62.0,
        4.0,
        141.0,
        154.0,
        25.0,
        13.0,
        93.0,
        422.0,
        88.0,
        106.0,
        90.0,
        670.0,
        192.0,
        3.0,
        20.0,
    ],
}

ENERGY_PALETTE = {
    "Coal": "#4C78A8",
    "Gas": "#F58518",
    "Oil": "#54A24B",
    "Electricity": "#E45756",
    "Heat": "#72B7B2",
    "Industry": "#B279A2",
    "Homes": "#FF9DA6",
    "Transport": "#9D755D",
}


def plot() -> object:
    """三阶段能源桑基图（主示例：`sankey.png` / `sankey.svg`）。"""
    return ggsankey(
        ENERGY,
        palette=ENERGY_PALETTE,
        label_size=2.0,
        title="Energy flow: sources → carriers → sectors",
    )


def plot_alluvial() -> object:
    """Titanic 冲积图（`alluvial.png` / `alluvial.svg`）。"""
    return ggalluvial(
        TITANIC,
        ["Class", "Sex", "Survived"],
        weight="n",
        label_size=2.0,
        title="Titanic survivors by class and sex (alluvial)",
    )


def _ir_bytes(figure: object, size: tuple[float, float]) -> int:
    scene = build_scene({"plot": figure, "size": list(size)})
    return len(encode(scene))


def _check_layout(
    label: str, result: object, *, expected_nodes: int, expected_links: int, expected_layers: int
) -> str:
    """布局层面的硬断言：节点 / 链路 / 分层、带宽 ∝ 流量、节点高 ∝ 节点值、端口不出节点。"""
    meta = result.meta
    if int(meta["n_nodes"]) != expected_nodes:
        raise AssertionError(f"{label}: 节点数 {meta['n_nodes']} != {expected_nodes}")
    if int(meta["n_links"]) != expected_links:
        raise AssertionError(f"{label}: 链路数 {meta['n_links']} != {expected_links}")
    if int(meta["n_layers"]) != expected_layers:
        raise AssertionError(f"{label}: 层数 {meta['n_layers']} != {expected_layers}")
    links = result.layer("links")
    nodes = result.table
    values = np.asarray(links.column("value").values, dtype=np.float64)
    thickness = np.asarray(links.column("thickness").values, dtype=np.float64)
    ky = float(meta["ky"])
    if not np.allclose(thickness, values * ky, rtol=0.0, atol=1e-12):
        raise AssertionError(f"{label}: 流量带厚度 != value × ky")
    node_values = np.asarray(nodes.column("value").values, dtype=np.float64)
    node_heights = np.asarray(nodes.column("ymax").values) - np.asarray(nodes.column("ymin").values)
    if not np.allclose(node_heights, node_values * ky, rtol=0.0, atol=1e-12):
        raise AssertionError(f"{label}: 节点高度 != 节点值 × ky")
    # 端口几何落在节点矩形内（出边在右边界，入边在左边界）。
    node_xmin = np.asarray(nodes.column("xmin").values, dtype=np.float64)
    node_xmax = np.asarray(nodes.column("xmax").values, dtype=np.float64)
    for row in range(links.nrows):
        x0 = float(links.column("x0").values[row])
        x1 = float(links.column("x1").values[row])
        source = int(links.column("source").values[row])
        target = int(links.column("target").values[row])
        source_row = int(np.flatnonzero(np.asarray(nodes.column("id").values) == source)[0])
        target_row = int(np.flatnonzero(np.asarray(nodes.column("id").values) == target)[0])
        if abs(x0 - node_xmax[source_row]) > 1e-12:
            raise AssertionError(f"{label}: 出边 x0 不在源节点右边界")
        if abs(x1 - node_xmin[target_row]) > 1e-12:
            raise AssertionError(f"{label}: 入边 x1 不在目标节点左边界")
    bands = result.layer("bands")
    if len(set(bands.column("group").values.tolist())) != expected_links:
        raise AssertionError(f"{label}: 流量带多边形组数 != 链路数")
    return (
        f"{label}: {int(meta['n_layers'])} 层, {expected_nodes} 节点, {expected_links} 链路, "
        f"带宽/值={ky:.6f}, 交叉 {int(meta['crossings'])}, 多边形顶点 {bands.nrows}"
    )


def check() -> str:
    """断言并返回实测摘要。"""
    notes: list[str] = []
    for label, size, figure, result, expected in (
        (
            "sankey",
            SIZE_IN,
            plot(),
            sankey_layout(ENERGY),
            (8, 12, 3),
        ),
        (
            "alluvial",
            ALLUVIAL_SIZE_IN,
            plot_alluvial(),
            alluvial_layout(TITANIC, ["Class", "Sex", "Survived"], weight="n"),
            (8, 12, 3),
        ),
    ):
        notes.append(
            _check_layout(
                label,
                result,
                expected_nodes=expected[0],
                expected_links=expected[1],
                expected_layers=expected[2],
            )
        )
        if len(figure.layers) < 3:
            raise AssertionError(f"{label}: helper 应至少包含流量带 / 节点 / 标签三层")
        geom_names = [layer.geom.name for layer in figure.layers]
        if geom_names[:2] != ["polygon", "rect"] or "text" not in geom_names:
            raise AssertionError(f"{label}: 图层组成不符合预期：{geom_names}")
        ir = _ir_bytes(figure, size)
        if ir > IR_BUDGET:
            raise AssertionError(f"{label}: IR {ir} > {IR_BUDGET}")
        if _ir_bytes(figure, size) != ir:
            raise AssertionError(f"{label}: IR 两次构建不一致")
        notes[-1] += f", IR {ir} B"
    return "; ".join(notes)


def render() -> None:
    from gg4py import ggsave

    for slug, figure, size in (
        ("sankey", plot(), SIZE_IN),
        ("alluvial", plot_alluvial(), ALLUVIAL_SIZE_IN),
    ):
        width, height = size
        png = ggsave(figure, HERE / f"{slug}.png", width=width, height=height, dpi=150)
        ggsave(figure, HERE / f"{slug}.svg", width=width, height=height)
        print(
            f"{slug}: {png.size_px[0]}×{png.size_px[1]} px, "
            f"{png.bytes} B png, IR {_ir_bytes(figure, size)} B"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="gg4py.sankey 示例")
    parser.add_argument("--check", action="store_true", help="跑断言（不出图）")
    args = parser.parse_args(argv)
    if args.check:
        print(check())
        return 0
    render()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
