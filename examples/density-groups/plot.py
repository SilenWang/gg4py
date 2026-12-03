"""示例：多组密度曲线（`geom_density()` + 分组配色 + 曲线旁标注）。

对应参考图 <https://r-graph-gallery.com/135-stacked-density-graph.html> 里
「几组分布差别明显」的那张：四条密度曲线共享一个 x 轴，组名直接写在曲线旁，
不需要图例。参考图的外部数据（`probly.csv`）不下载，这里用四段固定种子的合成
样本复刻同样的分布形状（概率打分 0–100，n = 400/组）。

参考图的 `theme_ipsum()` 来自 `hrbrthemes`，不在 ggplot2 主包里；这里用本体的
`theme_minimal()` 对齐观感，不扩依赖。

    pixi run examples:density-groups    # 重画本目录下的 density-groups.png / .svg
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from gg4py import (
    aes,
    from_dict,
    geom_density,
    geom_text,
    ggplot,
    labs,
    scale_colour_viridis_d,
    scale_fill_viridis_d,
    theme_minimal,
)
from ggcore.theme import theme

SLUG = "density-groups"
SIZE_IN = (8.0, 4.8)

#: 四组分布的均值与标准差（0–100 的概率打分，参考图的四列数据）。
GROUPS = {
    "Almost No Chance": (6.0, 5.0),
    "About Even": (50.0, 14.0),
    "Probable": (65.0, 16.0),
    "Almost Certainly": (81.0, 12.0),
}
PER_GROUP = 400

#: 组名写在各自峰附近（x, y 是密度坐标）。
LABELS = {
    "Almost No Chance": (20.0, 0.085),
    "About Even": (33.0, 0.033),
    "Probable": (70.0, 0.030),
    "Almost Certainly": (88.0, 0.033),
}


def data():
    """四段固定种子的正态样本，夹到 0–100（概率打分的取值范围）。"""
    rng = np.random.default_rng(7)
    value: list[float] = []
    text: list[str] = []
    for name, (mean, sd) in GROUPS.items():
        sample = np.clip(rng.normal(mean, sd, PER_GROUP), 0.0, 100.0)
        value.extend(float(item) for item in sample)
        text.extend([name] * PER_GROUP)
    return from_dict({"value": value, "text": text})


def label_data():
    """组名的位置（x / y 是密度坐标）——和曲线颜色共用同一个 `text` 标度。"""
    return from_dict(
        {
            "x": [x for x, _ in LABELS.values()],
            "y": [y for _, y in LABELS.values()],
            "text": list(LABELS),
        }
    )


def plot() -> ggplot:
    return (
        ggplot(data(), aes(x="value", colour="text", fill="text"))
        + geom_density(adjust=1.0, alpha=0.6)
        + scale_fill_viridis_d()
        + scale_colour_viridis_d()
        + geom_text(
            data=label_data(),
            mapping=aes(x="x", y="y", label="text", colour="text"),
            inherit_aes=False,
            hjust=0,
            size=4.5,
        )
        + labs(x="Assigned Probability (%)", y=None)
        + theme_minimal()
        + theme(**{"legend.position": "none"})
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
