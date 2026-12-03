"""示例：子弹图（bullet chart，`geom_rect` 区间背景 + 实际值横条）。

对应参考图 <https://www.bioinformatics.com.cn/plot_basic_bullet_chart_078_en>（SRplot）。
六个质控指标：每行铺三段性能区间（0–60 / 60–85 / 85–100），实际值画成一根从 0
拉起的细横条，目标值画成一条竖直短线。数据手写，重跑得到逐字节相同的 PNG / SVG。

    pixi run examples:bullet-chart      # 重画本目录下的 bullet-chart.png / .svg
"""

from __future__ import annotations

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from gg4py import (
    aes,
    from_dict,
    geom_rect,
    geom_segment,
    ggplot,
    labs,
    scale_y_continuous,
    theme_bw,
)
from ggcore.theme import element_blank, theme

SLUG = "bullet-chart"
SIZE_IN = (7.6, 4.4)

#: 6 行 × 4 列：指标、实际值、目标值、单位。
METRICS = ["Read depth", "Mapping rate", "Duplication", "Q30 bases", "GC content", "Coverage"]
ACTUAL = [72.4, 91.2, 54.8, 88.6, 61.3, 78.5]
TARGET = [80.0, 95.0, 60.0, 90.0, 55.0, 85.0]
#: 统一的性能区间（百分比），三段颜色由浅到深。
BANDS = [(0.0, 60.0, "#EDEDED"), (60.0, 85.0, "#F6D9B8"), (85.0, 100.0, "#CFE8CF")]


def data():
    """长表：每个指标一行实际值 / 目标值，y 用数值位置方便叠矩形。"""
    return from_dict(
        {
            "metric": METRICS,
            "position": [float(i) for i in range(len(METRICS))],
            "actual": ACTUAL,
            "target": TARGET,
        }
    )


def bands():
    """每个指标 × 三段区间，共 6 × 3 = 18 个矩形。"""
    rows = {"xmin": [], "xmax": [], "ymin": [], "ymax": [], "band": []}
    for i in range(len(METRICS)):
        for low, high, _ in BANDS:
            rows["xmin"].append(low)
            rows["xmax"].append(high)
            rows["ymin"].append(i - 0.32)
            rows["ymax"].append(i + 0.32)
            rows["band"].append(f"{low:g}-{high:g}")
    return from_dict(rows)


def bars():
    """每个指标一根 0 → actual 的横条，共 6 个矩形。"""
    n = len(METRICS)
    return from_dict(
        {
            "xmin": [0.0] * n,
            "xmax": ACTUAL,
            "ymin": [i - 0.15 for i in range(n)],
            "ymax": [i + 0.15 for i in range(n)],
        }
    )


def plot() -> ggplot:
    bands_data = bands()
    return (
        ggplot(data(), aes(x="actual", y="position"))
        # 区间背景：单独一份数据，不继承底图的 x / y 映射。
        + geom_rect(
            mapping=aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax", fill="band"),
            data=bands_data,
            inherit_aes=False,
            colour="white",
            linewidth=0.4,
        )
        # 实际值：0 → actual 的横条（用矩形而不是 geom_col，见 PR 说明）。
        + geom_rect(
            mapping=aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax"),
            data=bars(),
            inherit_aes=False,
            fill="#3C6E9E",
        )
        # 目标标记：一条跨过柱高的竖线。
        + geom_segment(
            aes(x="target", xend="target", y="ymin_metric", yend="ymax_metric"),
            data=from_dict(
                {
                    "target": TARGET,
                    "ymin_metric": [i - 0.4 for i in range(len(METRICS))],
                    "ymax_metric": [i + 0.4 for i in range(len(METRICS))],
                }
            ),
            inherit_aes=False,
            linewidth=1.6,
            colour="#1F1F1F",
        )
        + scale_y_continuous(
            breaks=[float(i) for i in range(len(METRICS))],
            labels=METRICS,
        )
        + labs(title="QC performance against targets", x="Score (%)", y=None)
        + theme_bw()
        + theme(
            **{
                "panel.grid": element_blank(),
                "legend.position": "top",
                "legend.title": element_blank(),
            }
        )
    )


def main() -> None:
    from gg4py import ggsave  # 顶层入口惰性加载 skia 后端（X1 约束不变）

    here = Path(__file__).resolve().parent
    width, height = SIZE_IN
    p = plot()
    result = ggsave(p, here / f"{SLUG}.png", width=width, height=height, dpi=150)
    ggsave(p, here / f"{SLUG}.svg", width=width, height=height)
    print(f"{result.path.name}: {result.size_px[0]}×{result.size_px[1]} px, {result.bytes} bytes")


if __name__ == "__main__":
    main()
