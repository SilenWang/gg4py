"""示例：散点矩阵布局（SIL-1219 / 计划 §5.5；SIL-1196 行 5）。

上游是 R Graph Gallery 的 `Correlogram with the car package`：`car::scatterplotMatrix()`
对 6 个数值变量铺一张 n×n 散点矩阵，对角线标变量、行/列共享刻度。

本文件只做**组合接线**：格子几何与共享范围来自 `ggcore.layout.pairs`，拼接复用
`wrap_plots` / `plot_layout` / `align_scales`（#163 已合入的辅助函数），不新增
内核 API、不改 `registry.py`。

**T3 口径**（`r-GGally` 2.5.0 已解出，但 `ggpairs()` 的对角密度 / 平滑语义与
示例的 car 口径不是同一张图，像素参考不可比；见 `docs/notes/layout.md` §7.4）：

- 有意的降级：对角线用变量名（等价 `scatterplotMatrix(diagonal = FALSE)`），
  不画 car 默认的 `diagonal = "density"` 单变量密度——密度需要每条对角线自己
  的 y 范围，会破坏「同行/同列共享范围」的契约；也不画 car 默认的 smooth/ellipse
  回归线（需要统计拟合，本轮不引入）。
- 外沿变量名用独立文本格实现（左侧竖排 + 顶部横排），所以 n×n 个面板的
  固定槽位完全相同，格子才能严格等分；car 的逐格刻度数字同样不在本轮。
- 验收靠几何断言 + 双渲染器门槛 + 人工视觉签收，不新增 `docs/cases` 基线。

    pixi run examples:sil1209:pairs            # 写 out/005-pairs.svg|png
    pixi run examples:sil1209:pairs:check      # 复跑几何/共享范围断言并打印数字
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import numpy as np

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from gg4py import (
    aes,
    align_scales,
    annotate,
    from_dict,
    geom_point,
    ggplot,
    ggsave,
    plot_layout,
    plot_spacer,
    theme_void,
    wrap_plots,
)
from ggcore.composition import Patchwork
from ggcore.layout.pairs import pairs_layout, pairs_limits, pairs_ranges
from ggcore.theme import element_rect, margin, theme

OUT = Path(__file__).resolve().parent / "out"
SIZE_IN = (8.6, 8.6)

#: 6 个变量，顺序就是矩阵的行列顺序（和 car 示例的 `mpg + disp + hp + drat + wt + qsec` 对齐）。
FEATURES = ("mpg", "disp", "hp", "drat", "wt", "qsec")
#: 对角线 / 顶部用的短名（一格里放得下；与 `var.labels` 同义）。
SHORT = {
    "mpg": "MPG",
    "disp": "Disp",
    "hp": "HP",
    "drat": "Drat",
    "wt": "Wt",
    "qsec": "QSec",
}
#: 左侧外沿用的可读全名（竖排，行高放得下）。
LABELS = {
    "mpg": "Miles/(US) gallon",
    "disp": "Displacement (cu.in.)",
    "hp": "Gross horsepower",
    "drat": "Rear axle ratio",
    "wt": "Weight (1000 lbs)",
    "qsec": "1/4 mile time",
}

INK = "#333333"
MUTED = "#9AA0A6"
BLUE = "#3B6FB6"
DIAGONAL_FILL = "#EFEFEF"

#: `geom_text(size=)` 的单位是 mm（ggplot2 同义）；3.6 mm ≈ 10.2 pt。
_DIAGONAL_SIZE_MM = 3.6
_STRIP_SIZE_MM = 2.9
_PANEL_MARGIN_PT = 1.6
_PANEL_MARGIN = margin(_PANEL_MARGIN_PT, _PANEL_MARGIN_PT, _PANEL_MARGIN_PT, _PANEL_MARGIN_PT)
_CELL = theme(
    **{
        "plot.margin": _PANEL_MARGIN,
        "panel.background": element_rect(fill="#FFFFFF", colour=None),
        "panel.border": element_rect(fill=None, colour="#D5D5D5", linewidth=0.4),
    }
)
_DIAGONAL = theme(
    **{
        "plot.margin": _PANEL_MARGIN,
        "panel.background": element_rect(fill=DIAGONAL_FILL, colour=None),
        "panel.border": element_rect(fill=None, colour="#D5D5D5", linewidth=0.4),
    }
)
_STRIP = theme(**{"plot.margin": margin(0, 0, 0, 0)})


# ---------------------------------------------------------------------------
# 合成数据（固定种子，不下载任何外部数据；重跑逐字节一致）
# ---------------------------------------------------------------------------


def pairs_data(n: int = 72) -> dict[str, np.ndarray[Any, Any]]:
    """一辆车一行：weight 为主导变量，其余量按 mtcars 的直觉相关。

    线性模型 + 固定种子噪声；`mpg` 与 `wt`/`disp`/`hp` 负相关、`qsec` 与
    `wt` 负相关、`drat` 与 `wt` 负相关，散点矩阵才有可读的上下三角结构。
    """
    rng = np.random.default_rng(1219)
    weight = rng.normal(3.2, 0.62, n)
    return {
        "mpg": 36.5 - 5.1 * weight + rng.normal(0.0, 1.7, n),
        "disp": 38.0 + 92.0 * weight + rng.normal(0.0, 15.0, n),
        "hp": 38.0 + 31.0 * weight + rng.normal(0.0, 12.0, n),
        "drat": 4.22 - 0.27 * weight + rng.normal(0.0, 0.24, n),
        "wt": weight,
        "qsec": 22.3 - 1.02 * weight + rng.normal(0.0, 0.55, n),
    }


# ---------------------------------------------------------------------------
# 单格面板
# ---------------------------------------------------------------------------


def _scatter_panel(
    x: np.ndarray[Any, Any],
    y: np.ndarray[Any, Any],
    xlim: tuple[float, float],
    ylim: tuple[float, float],
) -> ggplot:
    frame = from_dict({"x": x.tolist(), "y": y.tolist()})
    return _with_limits(
        ggplot(frame, aes(x="x", y="y"))
        + geom_point(colour=BLUE, size=0.7, alpha=0.55, stroke=0)
        + theme_void()
        + _CELL,
        xlim,
        ylim,
    )


def _diagonal_panel(name: str, xlim: tuple[float, float], ylim: tuple[float, float]) -> ggplot:
    """对角线：变量名居中（car 的 `diagonal = FALSE` 口径）。"""
    return _with_limits(
        ggplot()
        + annotate(
            "text",
            x=(xlim[0] + xlim[1]) / 2.0,
            y=(ylim[0] + ylim[1]) / 2.0,
            label=SHORT.get(name, name),
            colour=INK,
            size=_DIAGONAL_SIZE_MM,
            fontface="bold",
        )
        + theme_void()
        + _DIAGONAL,
        xlim,
        ylim,
    )


def _strip_panel(label: str, *, angle: float) -> ggplot:
    """外沿变量名：独立文本格，保证矩阵格子的固定槽位完全相同。"""
    return (
        ggplot()
        + annotate("text", x=0.5, y=0.5, label=label, angle=angle, colour=INK, size=_STRIP_SIZE_MM)
        + theme_void()
        + _STRIP
    )


def _with_limits(plot: ggplot, xlim: tuple[float, float], ylim: tuple[float, float]) -> ggplot:
    """给一格绑死数据范围；`expand=(0, 0)` 让面板范围严格等于共享范围。"""
    from gg4py import scale_x_continuous, scale_y_continuous

    return (
        plot
        + scale_x_continuous(limits=xlim, expand=(0.0, 0.0))
        + scale_y_continuous(limits=ylim, expand=(0.0, 0.0))
    )


# ---------------------------------------------------------------------------
# 组合
# ---------------------------------------------------------------------------


def _compose(panels: list[list[ggplot]], ranges: tuple[tuple[float, float], ...]) -> Patchwork:
    """按行/列用 `align_scales` 绑死范围，再 `wrap_plots` 拼成网格。"""
    n = len(panels)
    for col in range(n):
        aligned = align_scales(
            [panels[row][col] for row in range(n)],
            axis="x",
            limits="explicit",
            x=ranges[col],
            expand="first",
        )
        for row, plot in enumerate(aligned):
            panels[row][col] = plot
    for row in range(n):
        aligned = align_scales(
            panels[row],
            axis="y",
            limits="explicit",
            y=ranges[row],
            expand="first",
        )
        panels[row] = list(aligned)

    ncol = n + 1
    # 行 0：左上角 spacer + 顶部变量名；行 1..n：左侧竖排变量名 + 矩阵行。
    plots: list[Any] = [plot_spacer(), *(_strip_panel(SHORT[name], angle=0.0) for name in FEATURES)]
    for row in range(n):
        plots.append(_strip_panel(LABELS[FEATURES[row]], angle=90.0))
        plots.extend(panels[row])
    widths = (0.32, *(1.0 for _ in range(n)))
    heights = (0.32, *(1.0 for _ in range(n)))
    return wrap_plots(*plots, ncol=ncol, byrow=True) + plot_layout(widths=widths, heights=heights)


def plot_pairs() -> tuple[Patchwork, tuple[float, float]]:
    """一行一车的数据 → n×n 散点矩阵（对角变量名 + 外沿变量名）。"""
    data = pairs_data()
    ranges = pairs_ranges(data, FEATURES)
    layout = pairs_layout(FEATURES)
    cells = layout.table
    n = len(FEATURES)
    # 格子的行列顺序是行优先（`order` 恒等）；对角线标注直接从布局表取，
    # 保证「布局说哪一格是哪个变量」和实际画出来的一致。
    assert layout.order == tuple(range(n * n))
    diagonal_label = {
        int(row): str(label)
        for row, col, label in zip(
            cells.column("row").values,
            cells.column("col").values,
            cells.column("label").values,
            strict=True,
        )
        if row == col
    }
    panels: list[list[ggplot]] = [[None] * n for _ in range(n)]  # type: ignore[list-item]
    for row in range(n):
        for col in range(n):
            xlim, ylim = pairs_limits(ranges, row, col)
            if row == col:
                panels[row][col] = _diagonal_panel(diagonal_label[row], xlim, ylim)
            else:
                panels[row][col] = _scatter_panel(
                    data[FEATURES[col]], data[FEATURES[row]], xlim, ylim
                )
    return _compose(panels, ranges), SIZE_IN


# ---------------------------------------------------------------------------
# 产物与验收
# ---------------------------------------------------------------------------


def figure() -> Patchwork:
    return plot_pairs()[0]


def render(out_dir: Path = OUT) -> list[Path]:
    figure_, size = plot_pairs()
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for suffix in ("svg", "png"):
        path = out_dir / f"005-pairs.{suffix}"
        ggsave(figure_, path, width=size[0], height=size[1], dpi=150)
        written.append(path)
    return written


def measure(figure_: Patchwork | None = None) -> dict[str, float]:
    """量表级 panel 矩形：矩阵格子的宽/高最大偏差（pt）与等分数。"""
    from ggcore.units import UnitContext
    from ggskia.text import ShaperMetrics

    if figure_ is None:
        figure_ = plot_pairs()[0]
    metrics = ShaperMetrics()
    ctx = UnitContext(metrics=metrics)
    width_in, height_in = SIZE_IN
    table = figure_.gtable(metrics=metrics, width_in=width_in, height_in=height_in)
    sizes = table.resolve(width_in * 2.54, height_in * 2.54, ctx=ctx)
    total_height = sum(sizes.heights_cm)
    boxes: dict[str, tuple[float, float, float, float]] = {}
    for row in table.layout:
        if not row.name.startswith("panel-area-"):
            continue
        boxes[row.name] = (
            sum(sizes.widths_cm[: row.l - 1]) * 72.0 / 2.54,
            (total_height - sum(sizes.heights_cm[: row.t])) * 72.0 / 2.54,
            sizes.widths_cm[row.l - 1] * 72.0 / 2.54,
            sizes.heights_cm[row.t - 1] * 72.0 / 2.54,
        )
    n = len(FEATURES)
    # 行 0 / 列 0 是外沿变量名，矩阵格子从 (2, 2) 开始。
    matrix = [boxes[f"panel-area-{row + 2}-{col + 2}"] for row in range(n) for col in range(n)]
    widths = [box[2] for box in matrix]
    heights = [box[3] for box in matrix]
    return {
        "n_panels": float(len(matrix)),
        "cell_width_pt": float(np.mean(widths)),
        "cell_height_pt": float(np.mean(heights)),
        "width_spread_pt": float(max(widths) - min(widths)),
        "height_spread_pt": float(max(heights) - min(heights)),
        "max_side_pt": float(max(max(widths) - min(widths), max(heights) - min(heights))),
    }


def check() -> dict[str, float]:
    """复跑几何 / 共享范围断言；返回实测数字（`main --check` 会打印）。"""
    figure_ = plot_pairs()[0]
    ranges = pairs_ranges(pairs_data(), FEATURES)
    result = measure(figure_)
    assert result["max_side_pt"] <= 0.1, result
    # 同一列 x 范围相同、同一行 y 范围相同；`(i, j)` 的 x 范围 == `(j, i)` 的 y 范围。
    n = len(FEATURES)
    grid = figure_.plots[1 + n :]  # 去掉顶部 spacer + n 个 x 标签；之后每 n+1 个一组
    panels = [grid[row * (n + 1) + 1 : (row + 1) * (n + 1)] for row in range(n)]
    for row in range(n):
        for col in range(n):
            panel = panels[row][col]
            assert panel.scales["x"].params["limits"] == ranges[col]
            assert panel.scales["y"].params["limits"] == ranges[row]
    pairs = 0
    for row in range(n):
        for col in range(n):
            assert (
                panels[row][col].scales["x"].params["limits"]
                == (panels[col][row].scales["y"].params["limits"])
            )
            pairs += 1
    result["shared_pairs"] = float(pairs)

    # 「轴标签不重叠」：用与渲染相同的 shaper 量文本宽度/高度，断言标注放得下。
    from ggcore.geom.base import POINT_PER_MM
    from ggskia.text import ShaperMetrics

    metrics = ShaperMetrics()

    def width_pt(text: str, size_mm: float) -> float:
        return metrics.strwidth(text, fontsize=size_mm * POINT_PER_MM, cex=1.0) * 72.0

    diagonal_pt = max(width_pt(SHORT[name], _DIAGONAL_SIZE_MM) for name in FEATURES)
    left_pt = max(width_pt(LABELS[name], _STRIP_SIZE_MM) for name in FEATURES)
    top_pt = diagonal_pt
    assert diagonal_pt <= result["cell_width_pt"] - 2.0 * _PANEL_MARGIN_PT
    assert left_pt <= result["cell_height_pt"] - 2.0 * _PANEL_MARGIN_PT
    assert top_pt <= result["cell_width_pt"]
    result["max_diagonal_label_pt"] = diagonal_pt
    result["max_left_label_pt"] = left_pt
    return result


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--check" in args:
        numbers = check()
        print(
            (
                "pairs: {n_panels:.0f} 格；cell {cell_width_pt:.3f}×{cell_height_pt:.3f} pt；"
                "宽高最大偏差 {max_side_pt:.3e} pt（门槛 0.1）；"
                "共享范围配对 {shared_pairs:.0f}；"
                "对角线标注 {max_diagonal_label_pt:.2f} pt / "
                "左侧标注 {max_left_label_pt:.2f} pt"
            ).format(**numbers)
        )
        return 0
    for path in render():
        print(path.relative_to(OUT.parent))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
