"""`annotation` / 边际图：小时热图 + 顶部柱状边际（SIL-1212，行 4）。

R（`tools/refs/cases_ref.R` 的同名分支）：

```r
main <- ggplot(grid, aes(hour, day, fill = band)) +
  geom_tile(colour = "white", linewidth = 0.7) +
  scale_fill_manual(values = c(b1 = "#1F3B73", b2 = "#3F6FB0",
                               b3 = "#8FB3DD", b4 = "#DCE6F2")) +
  theme_void() + theme(legend.position = "none", plot.margin = margin(0, 0, 0, 0))
top <- ggplot(totals, aes(hour, n)) +
  geom_col(fill = "#4C78A8", width = 0.9) +
  theme_void() + theme(plot.margin = margin(0, 0, 0, 0))
print(((top / main) + plot_layout(heights = c(1, 4))) &
      theme(plot.margin = margin(0, 0, 0, 0)))
```

组合走 `{"gtable": …}` 契约：`Patchwork` 不是 ggplot 对象，三文件 case 的
`plot` 键要求非空 `layers`，所以按裸 gtable 交（与 `upstream-guide-axis-*` 同路）。
`pixi run -e refs refs:cases` 出同纸 4×3 in 的 `expected.svg`。
"""

from ggcore.composition import plot_layout, wrap_plots
from ggcore.plot import aes, geom_col, geom_tile, ggplot, scale_fill_manual
from ggcore.theme import margin, theme, theme_void
from ggio.frame import to_column_table

SIZE_IN = (4.0, 3.0)

HOURS = ("00", "04", "08", "12", "16", "20")
DAYS = ("Mon", "Tue", "Wed", "Thu")
BANDS = {
    "b1": "#1F3B73",
    "b2": "#3F6FB0",
    "b3": "#8FB3DD",
    "b4": "#DCE6F2",
}
ZERO = theme(**{"plot.margin": margin(0, 0, 0, 0)})


def _grid() -> tuple[list[str], list[str], list[str], list[float], list[float]]:
    """4 天 × 6 小时：`band` 按行主序取模，顶部边际是每小时的天数合计。"""
    hour: list[str] = []
    day: list[str] = []
    band: list[str] = []
    for row, name in enumerate(DAYS):
        for col, label in enumerate(HOURS):
            hour.append(label)
            day.append(name)
            band.append(f"b{((row * len(HOURS) + col) % 4) + 1}")
    top_total = [
        float(sum(((row * len(HOURS) + col) % 4) + 1 for row in range(len(DAYS))))
        for col in range(len(HOURS))
    ]
    return hour, day, band, list(HOURS), top_total


def build(metrics=None):
    hour, day, band, top_hour, top_total = _grid()
    main = (
        ggplot(
            to_column_table({"hour": hour, "day": day, "band": band}),
            aes(x="hour", y="day", fill="band"),
        )
        + geom_tile(colour="white", linewidth=0.7)
        + scale_fill_manual(values=BANDS)
        + theme_void()
        + ZERO
        + theme(**{"legend.position": "none"})
    )
    top = (
        ggplot(
            to_column_table({"hour": top_hour, "n": top_total}),
            aes(x="hour", y="n"),
        )
        + geom_col(fill="#4C78A8", width=0.9)
        + theme_void()
        + ZERO
    )
    figure = (wrap_plots(top, main, ncol=1) + plot_layout(heights=[1.0, 4.0])) + ZERO
    return {
        "gtable": figure.gtable(metrics=metrics, width_in=SIZE_IN[0], height_in=SIZE_IN[1]),
        "size": list(SIZE_IN),
    }
