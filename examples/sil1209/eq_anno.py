"""示例：等价标注写法与降级（SIL-1212 / 计划 §4.2，11 例）。

行号对应 SIL-1196 的 158 行「因缺组件无法绘制」清单（`seq`）：

| 行 | 例 | 本文件 | 验收 |
| ---: | --- | --- | --- |
| 4 | The hourly heatmap（热图 + 顶部边际） | :func:`plot_4` | T1（`…-marginal-heatmap`） |
| 8 | Marginal distribution（散点 + 上/右边际密度） | :func:`plot_8` | T1（`…-marginal-density`） |
| 148 | Scatter with marginal boxplot / density | :func:`plot_148` | T1（`…-marginal-boxplot`） |
| 18 | Highlight specific elements in a line chart | :func:`plot_18` | T1（`…-highlight-line`） |
| 85 | Waffle chart for evolution of energy mix | :func:`plot_85` | T3（富文本降级） |
| 112 | Dumbbell chart with custom annotations | :func:`plot_112` | T3（富文本降级） |
| 113 | Horizontal barplot with outlined text | :func:`plot_113` | T3（描边文字降级） |
| 114 | Extended Dumbbell Plot | :func:`plot_114` | T3（富文本降级） |
| 115 | Grouped line chart with small multiple | :func:`plot_115` | T3（富文本降级） |
| 116 | Mario Kart 64 World Records | :func:`plot_116` | T3（富文本降级） |
| 117 | Circular lollipop plot | :func:`plot_117` | T3（富文本降级） |

**全部是等价写法**：只用已有的 `ggcore.composition`（`wrap_plots` /
`plot_layout` / `plot_spacer`）、`align_scales()`、`annotate()`、`geom_text` /
`geom_label` / `geom_*`，不新增内核 API。

7 例 T3 的**有意降级**（PR 描述里逐条列，人工签收）：

- 富文本（粗体 + 彩色 span 混排）被压平成**单一字重 / 单一颜色**的 `geom_text`；
  上游 markdown 标签里的 `**bold**`、`<span style="color:…">` 不解析。
- 行 113 的描边文字用**八向 halo** 近似（8 个白色偏移 `geom_text` 垫底 + 实心
  彩色字），`text` 节点本身没有 `stroke`——今终不新增 IR 参数（计划 §1.3）。

数据全部是**合成的**（固定种子），不下载任何外部数据，重跑逐字节一致。

    pixi run examples:sil1209                 # 重画 examples/sil1209/out/ 下的 11 对 SVG/PNG
    pixi run examples:sil1209 -- --only 8     # 只画其中一例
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
    align_scales,
    annotate,
    coord_flip,
    coord_polar,
    facet_wrap,
    from_dict,
    geom_col,
    geom_density,
    geom_histogram,
    geom_line,
    geom_point,
    geom_rect,
    geom_segment,
    geom_text,
    geom_tile,
    ggplot,
    ggsave,
    labs,
    plot_layout,
    plot_spacer,
    scale_colour_manual,
    scale_fill_manual,
    scale_fill_viridis_c,
    scale_x_continuous,
    scale_x_discrete,
    scale_y_continuous,
    theme_minimal,
    theme_void,
    wrap_plots,
)
from ggcore.theme import (
    element_blank,
    element_text,
    margin,
    theme,
)

OUT = Path(__file__).resolve().parent / "out"
_DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
SIZE_IN = (7.0, 4.6)

INK = "#222222"
MUTED = "#9AA0A6"
BLUE = "#3B6FB6"
RED = "#C44E52"
GREEN = "#55A868"
ORANGE = "#E69F00"

_ZERO_MARGIN = theme(**{"plot.margin": margin(0, 0, 0, 0)})
_STRIP = theme(
    **{
        "plot.margin": margin(3, 3, 3, 3),
        "strip.background": element_blank(),
        "strip.text": element_text(face="bold", size=9, colour=INK),
    }
)


# ---------------------------------------------------------------------------
# 行 4 / 8 / 148：边际图（3 例 T1）
# ---------------------------------------------------------------------------


def _hourly_heatmap_data() -> tuple[list[float], list[str], list[float]]:
    """7 天 × 24 小时的合成温度：日周期 + 天气系统 + 固定种子噪声。"""
    rng = np.random.default_rng(1212)
    hour: list[float] = []
    day: list[str] = []
    value: list[float] = []
    for di, name in enumerate(_DAYS):
        for h in range(24):
            cycle = 8.0 + 5.5 * np.sin((h - 8.0) / 24.0 * 2.0 * np.pi)
            hour.append(float(h))
            day.append(name)
            value.append(round(float(cycle + 1.4 * (di - 3) / 3 + rng.normal(0, 0.55)), 2))
    return hour, day, value


def plot_4() -> tuple[object, tuple[float, float]]:
    """行 4：小时热图 + 顶部 / 右侧边际（`align_scales()` 对齐离散水平）。"""
    hour, day, value = _hourly_heatmap_data()
    data = from_dict({"hour": hour, "day": day, "value": value})
    main = (
        ggplot(data, aes(x="hour", y="day", fill="value"))
        + geom_tile(colour="white", linewidth=0.4)
        + scale_fill_viridis_c(name="°C")
        + labs(x="hour of day", y=None)
        + theme_minimal()
    )
    top = ggplot(data, aes(x="hour", y="value")) + geom_col(fill=BLUE, width=0.9) + theme_void()
    right = (
        ggplot(data, aes(x="day", y="value"))
        + geom_col(fill=BLUE, width=0.9)
        + coord_flip()
        + theme_void()
    )
    aligned_x = align_scales([main, top], axis="x", limits="first")
    # 右侧条的数据轴是它的 x（= 主图的离散 y），跨轴不能走 `align_scales()`：
    # 直接把主图的水平序列写回右图（`coord_flip()` 之后这份序列变成纵向）。
    right = right + scale_x_discrete(limits=_DAYS)
    return (
        wrap_plots(aligned_x[1], plot_spacer(), aligned_x[0], right, ncol=2)
        + plot_layout(widths=[5.0, 1.2], heights=[1.0, 4.0]),
        SIZE_IN,
    )


def _scatter_data(n: int = 140) -> dict[str, list[float]]:
    rng = np.random.default_rng(812)
    x = rng.normal(50.0, 12.0, n)
    y = 0.55 * x + rng.normal(6.0, 7.5, n)
    return {"x": [round(float(v), 2) for v in x], "y": [round(float(v), 2) for v in y]}


def _quartiles(values: list[float]) -> tuple[float, float, float, float, float]:
    """Min / Q1 / median / Q3 / max（1.5×IQR 须线，与 `geom_boxplot` 同口径）。"""
    q1, median, q3 = np.percentile(np.asarray(values, dtype=float), [25.0, 50.0, 75.0])
    iqr = float(q3 - q1)
    low = min(value for value in values if value >= q1 - 1.5 * iqr)
    high = max(value for value in values if value <= q3 + 1.5 * iqr)
    return float(low), float(q1), float(median), float(q3), float(high)


def _horizontal_boxplot(
    values: list[float],
    *,
    fill: str,
    colour: str,
    box_y: tuple[float, float] = (0.28, 0.72),
    mid: float = 0.5,
) -> ggplot:
    """顶部边际的水平箱线图：`geom_rect` + `geom_segment` 手搭（等价写法）。

    `coord_flip()` 目前对 `geom_boxplot` 不可用（`coord.py` 要求对侧位置列），
    所以按四分位直接画矩形 + 须线；面板 y 轴固定 0..1、无 expand，箱体落在
    中间一条带子上。
    """
    low, q1, median, q3, high = _quartiles(values)
    y0, y1 = box_y
    rows = from_dict(
        {
            "xmin": [q1],
            "xmax": [q3],
            "ymin": [y0],
            "ymax": [y1],
            "low": [low],
            "q1": [q1],
            "q3": [q3],
            "high": [high],
            "mid": [mid],
            "median": [median],
        }
    )
    return (
        ggplot(rows, aes(xmin="xmin", xmax="xmax", ymin="ymin", ymax="ymax"))
        + geom_rect(fill=fill, colour=colour, linewidth=0.5)
        + geom_segment(
            mapping=aes(x="low", xend="q1", y="mid", yend="mid"),
            colour=colour,
            linewidth=0.5,
        )
        + geom_segment(
            mapping=aes(x="q3", xend="high", y="mid", yend="mid"),
            colour=colour,
            linewidth=0.5,
        )
        + geom_segment(
            mapping=aes(x="median", xend="median", y="ymin", yend="ymax"),
            colour=colour,
            linewidth=0.9,
        )
        + scale_y_continuous(limits=(0.0, 1.0), expand=(0.0, 0.0))
        + theme_void()
    )


def _marginal(
    main: ggplot,
    top: ggplot,
    right: ggplot | None = None,
    *,
    y_limits: tuple[float, float] | None = None,
    widths: tuple[float, float] = (5.0, 1.1),
    heights: tuple[float, float] = (1.1, 4.0),
) -> object:
    """`top / main (+ right)` 的 patchwork 式组合；先对齐范围再拼。

    右边的密度图 `coord_flip()` 之后，数据轴仍是它的 **x**（= 主图的 y），
    所以不能直接拿主图的 y 去 `align_scales()`；这里把主图 y 的范围显式写回
    右图（两端都带 ggplot2 默认 5% expansion，面板范围因此一致）。
    """
    main, top = align_scales([main, top], axis="x", limits="first")
    if right is None:
        return wrap_plots(top, plot_spacer(), main, plot_spacer(), ncol=2) + plot_layout(
            widths=widths, heights=heights
        )
    if y_limits is not None:
        right = right + scale_x_continuous(limits=y_limits)
    return wrap_plots(top, plot_spacer(), main, right, ncol=2) + plot_layout(
        widths=widths, heights=heights
    )


def plot_8() -> tuple[object, tuple[float, float]]:
    """行 8：ggExtra 式边际分布——散点 + 上/右边缘密度。"""
    raw = _scatter_data()
    df = from_dict(raw)
    main = (
        ggplot(df, aes(x="x", y="y"))
        + geom_point(colour=BLUE, alpha=0.75, size=1.8)
        + labs(x="x", y="y")
        + theme_minimal()
    )
    top = (
        ggplot(df, aes(x="x"))
        + geom_density(fill="#DCE6F2", colour=BLUE, linewidth=0.6)
        + theme_void()
    )
    right = (
        ggplot(df, aes(x="y"))
        + geom_histogram(bins=14, fill="#DCE6F2", colour=BLUE, linewidth=0.5)
        + coord_flip()
        + theme_void()
    )
    return _marginal(main, top, right, y_limits=(min(raw["y"]), max(raw["y"]))), SIZE_IN


def plot_148() -> tuple[object, tuple[float, float]]:
    """行 148：散点 + 顶部箱线 + 右侧密度（SRplot 的三边际版式）。"""
    raw = _scatter_data(120)
    raw["grp"] = ["all"] * len(raw["x"])
    df = from_dict(raw)
    main = (
        ggplot(df, aes(x="x", y="y"))
        + geom_point(colour=GREEN, alpha=0.7, size=1.7)
        + labs(x="x", y="y")
        + theme_minimal()
    )
    top = _horizontal_boxplot(raw["x"], fill="#E3F0E6", colour=GREEN)
    right = (
        ggplot(df, aes(x="y"))
        + geom_histogram(bins=14, fill="#E3F0E6", colour=GREEN, linewidth=0.5)
        + coord_flip()
        + theme_void()
    )
    return _marginal(main, top, right, y_limits=(min(raw["y"]), max(raw["y"]))), SIZE_IN


# ---------------------------------------------------------------------------
# 行 18：条件高亮（第 4 例 T1）
# ---------------------------------------------------------------------------


def _highlight_data() -> dict[str, list[float | str]]:
    rng = np.random.default_rng(18)
    series: list[str] = []
    t: list[float] = []
    v: list[float] = []
    for i in range(12):
        level = 20.0 + 3.0 * rng.normal()
        trend = 0.25 * rng.normal()
        for step in range(24):
            series.append(f"s{i:02d}")
            t.append(float(step))
            v.append(round(float(level + trend * step + rng.normal(0, 1.2)), 2))
    # 被高亮的那条：单调上升且明显高于其余
    for step in range(24):
        series.append("highlight")
        t.append(float(step))
        v.append(round(float(24.0 + 1.35 * step), 2))
    return {"series": series, "t": t, "v": v}


def _line_plot(data: object, *, base_size: float = 10.0) -> ggplot:
    return (
        ggplot(data, aes(x="t", y="v", group="series"))
        + geom_line(colour=MUTED, linewidth=0.45, alpha=0.7)
        + labs(x="month", y="value", title="Conditional highlight")
        + theme_minimal(base_size=base_size)
        + theme(**{"panel.grid.minor": element_blank()})
    )


def plot_18() -> tuple[object, tuple[float, float]]:
    """行 18：灰色背景线 + 一条高亮线 + 直接标注（`annotate()`）。"""
    data = from_dict(_highlight_data())
    base = _line_plot(data)
    highlighted = from_dict(
        {
            "series": ["highlight"] * 24,
            "t": list(range(24)),
            "v": [round(24.0 + 1.35 * step, 2) for step in range(24)],
        }
    )
    fig = (
        base
        + geom_line(data=highlighted, mapping=aes(x="t", y="v"), colour=RED, linewidth=1.1)
        + annotate(
            "text",
            x=20.5,
            y=51.0,
            label="campaign launched",
            colour=RED,
            size=3.2,
            fontface="bold",
            hjust=1.0,
        )
        + annotate("segment", x=21.0, xend=19.0, y=50.0, yend=44.0, colour=RED, linewidth=0.5)
    )
    return fig, SIZE_IN


# ---------------------------------------------------------------------------
# 行 85 / 112 / 113 / 114 / 115 / 116 / 117：富文本与描边降级（7 例 T3）
# ---------------------------------------------------------------------------


def _largest_remainder(shares: list[float], total: int) -> list[int]:
    """最大余数法取整（计划 §4.1 对华夫的要求）：份额和 1.0 → 整数格数。"""
    raw = [share * total for share in shares]
    counts = [int(np.floor(value)) for value in raw]
    remaining = total - sum(counts)
    order = sorted(range(len(raw)), key=lambda i: (-(raw[i] - counts[i]), i))
    for index in order[:remaining]:
        counts[index] += 1
    return counts


def _waffle_cells(counts: list[int], per_row: int = 10) -> dict[str, list[float | str]]:
    labels = ["Coal", "Gas", "Nuclear", "Hydro", "Wind", "Solar"]
    row: list[float] = []
    col: list[float] = []
    category: list[str] = []
    cell = 0
    for name, count in zip(labels, counts, strict=True):
        for _ in range(count):
            row.append(float(per_row - 1 - cell // per_row))
            col.append(float(cell % per_row))
            category.append(name)
            cell += 1
    return {"row": row, "col": col, "source": category}


def plot_85() -> tuple[object, tuple[float, float]]:
    """行 85：能源结构的华夫图（两年并排）；富文本标签压平为单色粗体。"""
    shares = {
        "2005": [0.40, 0.24, 0.11, 0.09, 0.11, 0.05],
        "2025": [0.18, 0.22, 0.09, 0.08, 0.27, 0.16],
    }
    palette = {
        "Coal": "#4D4D4D",
        "Gas": "#8C6D46",
        "Nuclear": "#7B6FC4",
        "Hydro": "#4C9BD6",
        "Wind": "#55A868",
        "Solar": ORANGE,
    }
    year: list[str] = []
    row: list[float] = []
    col: list[float] = []
    source: list[str] = []
    for name, weights in shares.items():
        cells = _waffle_cells(_largest_remainder(weights, 100))
        year.extend([name] * 100)
        row.extend(cells["row"])  # type: ignore[arg-type]
        col.extend(cells["col"])  # type: ignore[arg-type]
        source.extend(cells["source"])  # type: ignore[arg-type]
    data = from_dict(
        {
            "year": year,
            "row": [float(v) for v in row],
            "col": [float(v) for v in col],
            "source": source,
        }
    )
    # 每格写一个首字母：上游是彩色富文本，这里压平成同色粗体单字。
    initial = [value[:1] for value in source]
    cells = from_dict({"year": year, "row": row, "col": col, "source": source, "initial": initial})
    return (
        ggplot(data, aes(x="col", y="row", fill="source"))
        + geom_tile(colour="white", linewidth=0.5)
        + geom_text(
            data=cells,
            mapping=aes(x="col", y="row", label="initial"),
            colour="white",
            size=2.2,
            fontface="bold",
        )
        + scale_fill_manual(values=palette, name=None)
        + facet_wrap("year", ncol=2)
        + coord_flip()
        + labs(title="Energy mix, 2005 vs 2025", x=None, y=None)
        + theme_minimal(base_size=9)
        + _STRIP
        + theme(
            **{
                "panel.grid": element_blank(),
                "axis.text": element_blank(),
                "axis.ticks": element_blank(),
            }
        )
    ), (7.6, 4.6)


def _dumbbell_data() -> tuple[dict[str, list[float | str]], list[str]]:
    countries = ["Norway", "Japan", "Brazil", "India", "Nigeria", "Germany"]
    start = [78.9, 84.6, 71.7, 62.5, 46.1, 78.7]
    end = [82.9, 84.8, 75.9, 70.2, 54.7, 81.2]
    return {
        "country": countries + countries,
        "value": start + end,
        "when": ["2000"] * len(countries) + ["2020"] * len(countries),
    }, countries


def plot_112() -> tuple[object, tuple[float, float]]:
    """行 112：哑铃图 + 直接标注（`annotate()`，富文本压平）。"""
    raw, countries = _dumbbell_data()
    data = from_dict(raw)
    fig = (
        ggplot(data, aes(x="value", y="country"))
        + geom_segment(
            data=from_dict(
                {
                    "country": countries,
                    "x0": [v for v in raw["value"][: len(countries)]],
                    "x1": [v for v in raw["value"][len(countries) :]],
                }
            ),
            mapping=aes(x="x0", xend="x1", y="country", yend="country"),
            colour=MUTED,
            linewidth=1.1,
        )
        + geom_point(aes(colour="when"), size=3.2)
        + scale_colour_manual(values={"2000": BLUE, "2020": RED}, name=None)
        + annotate(
            "text",
            x=91.0,
            y=5.2,
            label="life expectancy at birth (years)",
            colour=MUTED,
            size=2.8,
            hjust=1.0,
        )
        + labs(title="Life expectancy: 2000 to 2020", x=None, y=None)
        + theme_minimal(base_size=10)
    )
    return fig, SIZE_IN


def plot_114() -> tuple[object, tuple[float, float]]:
    """行 114：扩展哑铃图（按方向着色 + 变化量标注；富文本压平）。"""
    raw, countries = _dumbbell_data()
    start = raw["value"][: len(countries)]
    end = raw["value"][len(countries) :]
    delta = [round(float(b) - float(a), 1) for a, b in zip(start, end, strict=True)]
    data = from_dict(raw)
    fig = (
        ggplot(data, aes(x="value", y="country"))
        + geom_segment(
            data=from_dict(
                {
                    "country": countries,
                    "x0": start,
                    "x1": end,
                }
            ),
            mapping=aes(x="x0", xend="x1", y="country", yend="country"),
            colour="#D0D0D0",
            linewidth=1.6,
        )
        + geom_point(aes(colour="when"), size=3.0)
        + geom_text(
            data=from_dict(
                {
                    "country": countries,
                    "x": [float(v) + 1.6 for v in end],
                    "label": [f"+{value:.1f}" for value in delta],
                }
            ),
            mapping=aes(x="x", y="country", label="label"),
            colour=RED,
            size=2.6,
            fontface="bold",
            hjust=0.0,
        )
        + scale_colour_manual(values={"2000": "#B8C4D6", "2020": RED}, name=None)
        + labs(title="Extended dumbbell plot", x=None, y=None)
        + theme_minimal(base_size=10)
    )
    return fig, SIZE_IN


def plot_113() -> tuple[object, tuple[float, float]]:
    """行 113：横向条形 + 描边文字——八向 halo 近似（不是真 `stroke`）。"""
    labels = ["Brazil", "China", "France", "India", "Japan", "Nigeria", "Norway", "USA"]
    values = [32.0, 74.0, 51.0, 28.0, 63.0, 19.0, 88.0, 66.0]
    data = from_dict({"country": labels, "value": values})
    base = (
        ggplot(data, aes(x="country", y="value"))
        + geom_col(fill="#E8EDF4", colour="#C9D4E3", linewidth=0.4, width=0.72)
        + labs(title="Horizontal barplot with outlined labels", x=None, y=None)
        + theme_minimal(base_size=10)
        + _ZERO_MARGIN
    )
    # 1pt 在这个 7.0x4.6in 的图上约 = 0.02 个离散水平 / 0.28 个数据单位；
    # 八向各偏移 1pt 就是一圈 2pt 宽的 halo（真 stroke 要改 IR，见文件头）。
    halo = [
        (-0.02, 0.0),
        (0.02, 0.0),
        (0.0, -0.28),
        (0.0, 0.28),
        (-0.014, -0.20),
        (-0.014, 0.20),
        (0.014, -0.20),
        (0.014, 0.20),
    ]
    for dx, dy in halo:
        base = base + geom_text(
            data=data,
            mapping=aes(x="country", y="value", label="value"),
            colour="white",
            size=3.2,
            fontface="bold",
            nudge_x=dx,
            nudge_y=dy,
        )
    fig = base + geom_text(
        data=data,
        mapping=aes(x="country", y="value", label="value"),
        colour=INK,
        size=3.2,
        fontface="bold",
    )
    return fig + coord_flip(), SIZE_IN


def _faceted_lines_data() -> dict[str, list[float | str]]:
    rng = np.random.default_rng(115)
    group: list[str] = []
    month: list[float] = []
    value: list[float] = []
    for name, level in (("alpha", 30.0), ("beta", 45.0), ("gamma", 22.0)):
        for step in range(12):
            group.append(name)
            month.append(float(step + 1))
            value.append(round(float(level + 2.2 * step + rng.normal(0, 1.4)), 2))
    return {"group": group, "month": month, "value": value}


def plot_115() -> tuple[object, tuple[float, float]]:
    """行 115：分组折线 + 小多图 + 富文本注释（压平）。"""
    data = from_dict(_faceted_lines_data())
    fig = (
        ggplot(data, aes(x="month", y="value", colour="group"))
        + geom_line(linewidth=0.7)
        + geom_point(size=1.4)
        + facet_wrap("group", ncol=3)
        + scale_colour_manual(values={"alpha": BLUE, "beta": RED, "gamma": GREEN}, name=None)
        + annotate(
            "text",
            x=9.6,
            y=56.0,
            label="peak season",
            colour=RED,
            size=2.8,
            fontface="bold",
        )
        + labs(title="Grouped line chart with small multiples", x="month", y="value")
        + theme_minimal(base_size=9)
        + _STRIP
    )
    return fig, (7.6, 4.6)


def _records_data() -> dict[str, list[float | str]]:
    tracks = ["Luigi Raceway", "Moo Moo Farm", "Koopa Troopa Beach", "Kalimari Desert"]
    year: list[float] = []
    seconds: list[float] = []
    track: list[str] = []
    for index, name in enumerate(tracks):
        base = 82.0 + index * 9.0
        best = base
        for step in range(9):
            best = best - 1.8 - 0.6 * (step % 3) - 0.2 * index
            year.append(float(1997 + step))
            seconds.append(round(float(best), 2))
            track.append(name)
    return {"track": track, "year": year, "seconds": seconds}


def plot_116() -> tuple[object, tuple[float, float]]:
    """行 116：世界纪录阶梯图 + 记录保持者标注（富文本压平）。"""
    data = from_dict(_records_data())
    fig = (
        ggplot(data, aes(x="year", y="seconds", colour="track"))
        + geom_line(linewidth=0.8)
        + geom_point(size=1.7)
        + scale_colour_manual(
            values={
                "Luigi Raceway": BLUE,
                "Moo Moo Farm": RED,
                "Koopa Troopa Beach": GREEN,
                "Kalimari Desert": ORANGE,
            },
            name=None,
        )
        + annotate(
            "text",
            x=1997.2,
            y=98.0,
            label="course records, Mario Kart 64",
            colour=INK,
            size=3.0,
            fontface="bold",
            hjust=0.0,
        )
        + labs(title="Mario Kart 64 world records", x="year", y="lap time (s)")
        + theme_minimal(base_size=10)
    )
    return fig, SIZE_IN


def plot_117() -> tuple[object, tuple[float, float]]:
    """行 117：环形棒棒糖图（`coord_polar()`）+ 标签（富文本压平）。"""
    labels = [
        "Jan",
        "Feb",
        "Mar",
        "Apr",
        "May",
        "Jun",
        "Jul",
        "Aug",
        "Sep",
        "Oct",
        "Nov",
        "Dec",
    ]
    values = [14.0, 18.0, 23.0, 31.0, 42.0, 55.0, 61.0, 57.0, 44.0, 33.0, 22.0, 16.0]
    data = from_dict({"month": labels, "value": values})
    fig = (
        ggplot(data, aes(x="month", y="value"))
        + geom_segment(
            mapping=aes(x="month", xend="month", y=0.0, yend="value"),
            colour="#C9D4E3",
            linewidth=0.9,
        )
        + geom_point(colour=RED, size=2.4)
        + geom_text(
            mapping=aes(x="month", y="value", label="value"),
            colour=INK,
            size=2.6,
            fontface="bold",
            nudge_y=4.0,
        )
        + coord_polar(theta="x")
        + labs(title="Circular lollipop", x=None, y=None)
        + theme_minimal(base_size=10)
        + theme(**{"axis.text.y": element_blank(), "panel.grid.minor": element_blank()})
    )
    return fig, (5.6, 5.6)


FIGURES = {
    4: plot_4,
    8: plot_8,
    18: plot_18,
    85: plot_85,
    112: plot_112,
    113: plot_113,
    114: plot_114,
    115: plot_115,
    116: plot_116,
    117: plot_117,
    148: plot_148,
}

#: 每例的 case 名 / 验收档（T1 有 docs/cases 三文件 case；T3 只在本目录）。
TIERS = {
    4: ("sil1209-anno-marginal-hist", "T1"),
    8: ("sil1209-anno-marginal-density", "T1"),
    18: ("sil1209-anno-highlight-line", "T1"),
    148: ("sil1209-anno-marginal-boxplot", "T1"),
    85: ("-", "T3"),
    112: ("-", "T3"),
    113: ("-", "T3"),
    114: ("-", "T3"),
    115: ("-", "T3"),
    116: ("-", "T3"),
    117: ("-", "T3"),
}


def render(row: int) -> list[Path]:
    """把一个例子写成 `out/<row>-<slug>.svg|png`，返回产物路径。"""
    figure, size = FIGURES[row]()
    slug = figure_slug(row)
    OUT.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for suffix in ("svg", "png"):
        path = OUT / f"{slug}.{suffix}"
        ggsave(figure, path, width=size[0], height=size[1])
        written.append(path)
    return written


def figure_slug(row: int) -> str:
    return f"{row:03d}-{TIERS[row][0] if TIERS[row][0] != '-' else 'degraded'}"


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    only: int | None = None
    if "--only" in args:
        index = args.index("--only")
        only = int(args[index + 1])
    rows = [only] if only is not None else sorted(FIGURES)
    for row in rows:
        if row not in FIGURES:
            raise SystemExit(f"没有第 {row} 行；可选：{', '.join(map(str, sorted(FIGURES)))}")
        paths = render(row)
        names = " ".join(str(path.relative_to(OUT.parent)) for path in paths)
        print(f"{row:>3} [{TIERS[row][1]}] {names}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
