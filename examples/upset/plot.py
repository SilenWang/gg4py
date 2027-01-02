"""示例：`gg4py.upset.ggupset()` 的高层 UpSet 图（4 集合 / 7 集合）。

数据是确定性的合成集合（按交集组合铺元素，不下载外部数据）：同一台机器上重跑
得到逐字节相同的 PNG / SVG。左边是集合大小条，上半是交集柱（柱高 = 交集频次，
柱顶标数字），下半是点阵（实心点 = 该交集包含集合）与连接线。

    pixi run examples:upset          # 重画本目录的 upset.png / upset.svg 与 upset-7sets.*
    pixi run examples:upset:check    # 计数 / 柱高 / 点阵 / 集合大小条 / IR 预算断言
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from gg4py.upset import ggupset
from ggcore.ir import encode
from ggcore.layout.venn import upset_layout
from ggcore.plotspec import build_scene

HERE = Path(__file__).resolve().parent
SLUG = "upset"
SIZE_IN = (4.8, 3.8)
SIZE_7_IN = (5.8, 4.4)
IR_BUDGET = 512 * 1024

#: 4 集合：13 个非空交集（与 `examples/sil1209/layout_venn.py` 的用例同源）。
UP_SET_4: dict[int, int] = {
    0b0001: 120,
    0b0010: 90,
    0b0100: 60,
    0b1000: 40,
    0b0011: 55,
    0b0101: 35,
    0b0110: 30,
    0b0111: 25,
    0b1001: 12,
    0b1010: 8,
    0b1011: 6,
    0b1100: 5,
    0b1111: 18,
}

#: 7 集合：17 个非空交集，共享一个小核心。
UP_SET_7: dict[int, int] = {
    0b0000001: 36,
    0b0000010: 31,
    0b0000100: 27,
    0b0001000: 24,
    0b0010000: 21,
    0b0100000: 18,
    0b1000000: 15,
    0b0000011: 9,
    0b0000110: 8,
    0b0001100: 7,
    0b0011000: 6,
    0b0110000: 5,
    0b1100000: 4,
    0b0001001: 3,
    0b0010001: 2,
    0b0100001: 2,
    0b1111111: 11,
}


def _sets_from_regions(names: tuple[str, ...], regions: dict[int, int]) -> dict[str, list[str]]:
    """``{掩码: 计数}`` → ``{集合名: 元素 id}``。"""
    members: dict[str, list[str]] = {name: [] for name in names}
    for mask, count in regions.items():
        for index in range(int(count)):
            item = f"g{mask}-{index}"
            for bit, name in enumerate(names):
                if mask >> bit & 1:
                    members[name].append(item)
    return members


def case_4() -> dict[str, list[str]]:
    return _sets_from_regions(("Action", "Comedy", "Drama", "Romance"), UP_SET_4)


def case_7() -> dict[str, list[str]]:
    return _sets_from_regions(("BRCA", "LUAD", "COAD", "PRAD", "HNSC", "LIHC", "KIRC"), UP_SET_7)


def plot() -> object:
    """4 集合 UpSet（主示例：`upset.png` / `upset.svg`）。"""
    return ggupset(case_4(), title="UpSet plot · 4 sets")


def plot_7sets() -> object:
    """7 集合 UpSet（`upset-7sets.png` / `upset-7sets.svg`）。"""
    return ggupset(case_7(), title="UpSet plot · 7 sets")


def _ir_bytes(figure: object, size: tuple[float, float]) -> int:
    scene = build_scene({"plot": figure, "size": list(size)})
    return len(encode(scene))


def _membership_counts(members: dict[str, list[str]]) -> dict[str, int]:
    """独立的交集计数（不复用布局代码）：``"A&B" -> 数量``。"""
    names = list(members)
    codes: dict[str, int] = {}
    for bit, name in enumerate(names):
        for item in set(members[name]):
            codes[item] = codes.get(item, 0) | (1 << bit)
    out: dict[str, int] = {}
    for code in codes.values():
        label = "&".join(names[bit] for bit in range(len(names)) if code >> bit & 1)
        out[label] = out.get(label, 0) + 1
    return out


def check() -> str:
    """断言并返回实测摘要（4 集合 / 7 集合各一份）。"""
    notes: list[str] = []
    for label, members, regions, size, figure in (
        ("4sets", case_4(), UP_SET_4, SIZE_IN, plot()),
        ("7sets", case_7(), UP_SET_7, SIZE_7_IN, plot_7sets()),
    ):
        result = upset_layout(members)
        bars = result.table
        counts = bars.column("count").values
        heights = bars.column("ymax").values - bars.column("ymin").values
        if not (heights == counts.astype(float)).all():
            raise AssertionError(f"{label}: 交集柱高与频次不严格相等")
        expected = _membership_counts(members)
        got = dict(
            zip(
                result.regions.column("label").values.tolist(),
                result.regions.column("count").values.tolist(),
                strict=True,
            )
        )
        if got != expected:
            raise AssertionError(f"{label}: 交集计数与独立统计不一致")
        # 独立校验 helper 的图层结构：交集柱 / 实心点 / 连接线 / 集合大小条。
        rect_layers = [layer for layer in figure.layers if layer.geom.name == "rect"]
        point_layers = [layer for layer in figure.layers if layer.geom.name == "point"]
        segment_layers = [layer for layer in figure.layers if layer.geom.name == "segment"]
        if len(rect_layers) != 2 or len(point_layers) != 2 or len(segment_layers) != 1:
            raise AssertionError(f"{label}: 图层数量不符合预期")
        bar_layer, size_layer = rect_layers
        heights = bar_layer.data.column("ymax").values - bar_layer.data.column("ymin").values
        if not (heights == counts).all():
            raise AssertionError(f"{label}: 柱图层高度 != 频次")
        filled_points = sum(
            layer.data.nrows
            for layer in point_layers
            if bool(layer.data.column("filled").values.all())
        )
        # 每个交集列的实心点数 = 该交集掩码里的集合数（与频次无关）。
        expected_dots = sum(mask.bit_count() for mask in regions)
        matrix = result.layer("matrix")
        filled_count = int(matrix.column("filled").values.sum())
        if filled_points != filled_count or filled_count != expected_dots:
            raise AssertionError(f"{label}: 实心点数不符合预期")
        if int(segment_layers[0].data.nrows) != int(result.layer("segments").nrows):
            raise AssertionError(f"{label}: 连接线数量不符合预期")
        if int(size_layer.data.nrows) != len(members):
            raise AssertionError(f"{label}: 集合大小条数量 != 集合数")
        sizes = result.layer("set_sizes")
        expected_sizes = [len(set(group)) for group in members.values()]
        if sizes.column("count").values.tolist() != expected_sizes:
            raise AssertionError(f"{label}: 集合大小计数与输入集合不一致")
        ir = _ir_bytes(figure, size)
        if ir > IR_BUDGET:
            raise AssertionError(f"{label}: IR {ir} > {IR_BUDGET}")
        if _ir_bytes(figure, size) != ir:
            raise AssertionError(f"{label}: IR 两次构建字节数不一致")
        notes.append(
            f"{label}: {int(result.meta['columns'])} 交集, 总频次 {int(counts.sum())}, "
            f"实心点 {filled_count}, 连接线 {int(result.layer('segments').nrows)}, "
            f"集合大小条 {len(members)}, IR {ir} B"
        )
    return "; ".join(notes)


def render() -> None:
    from gg4py import ggsave

    for slug, figure, size in (
        (SLUG, plot(), SIZE_IN),
        ("upset-7sets", plot_7sets(), SIZE_7_IN),
    ):
        width, height = size
        png = ggsave(figure, HERE / f"{slug}.png", width=width, height=height, dpi=150)
        ggsave(figure, HERE / f"{slug}.svg", width=width, height=height)
        print(
            f"{slug}: {png.size_px[0]}×{png.size_px[1]} px, "
            f"{png.bytes} B png, IR {_ir_bytes(figure, size)} B"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="gg4py.upset 示例")
    parser.add_argument("--check", action="store_true", help="跑断言（不出图）")
    args = parser.parse_args(argv)
    if args.check:
        print(check())
        return 0
    render()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
