"""`annotation` / 边际图：散点 + 顶部密度 + 右侧直方图（SIL-1212，行 8）。

R（`tools/refs/cases_ref.R` 的同名分支）：

```r
main <- ggplot(d, aes(x, y)) + geom_point(size = 1.6, colour = "#3B6FB6") +
  theme_minimal() + theme(plot.margin = margin(0, 0, 0, 0))
top <- ggplot(d, aes(x)) + geom_density(fill = "#DCE6F2", colour = "#3B6FB6",
                                        linewidth = 0.6) +
  theme_void() + theme(plot.margin = margin(0, 0, 0, 0))
right <- ggplot(d, aes(y)) + geom_histogram(bins = 12, fill = "#DCE6F2",
                                            colour = "#3B6FB6", linewidth = 0.5) +
  coord_flip() + theme_void() + theme(plot.margin = margin(0, 0, 0, 0))
print((top + plot_spacer() + main + right +
       plot_layout(ncol = 2, widths = c(5, 1), heights = c(1, 4))) &
      theme(plot.margin = margin(0, 0, 0, 0)))
```

组合走 `{"gtable": …}` 契约（`Patchwork` 没有 `layers`）。数据是两段取模公式，
R 与 Python 逐元素相同（见 `_points()`），不读外部文件。
"""

from ggcore.composition import plot_layout, plot_spacer, wrap_plots
from ggcore.plot import (
    aes,
    coord_flip,
    geom_density,
    geom_histogram,
    geom_point,
    ggplot,
    theme_minimal,
    theme_void,
)
from ggcore.theme import margin, theme
from ggio.frame import to_column_table

SIZE_IN = (4.0, 3.0)
ZERO = theme(**{"plot.margin": margin(0, 0, 0, 0)})


def _points() -> tuple[list[float], list[float]]:
    """40 个点：`x = 20 + (i*7) % 60`、`y = 18 + (i*13) % 52`（R 同式）。"""
    x = [float(20 + (index * 7) % 60) for index in range(40)]
    y = [float(18 + (index * 13) % 52) for index in range(40)]
    return x, y


def build(metrics=None):
    x, y = _points()
    points = to_column_table({"x": x, "y": y})
    main = (
        ggplot(points, aes(x="x", y="y"))
        + geom_point(size=1.6, colour="#3B6FB6")
        + theme_minimal()
        + ZERO
    )
    top = (
        ggplot(points, aes(x="x"))
        + geom_density(fill="#DCE6F2", colour="#3B6FB6", linewidth=0.6)
        + theme_void()
        + ZERO
    )
    right = (
        ggplot(points, aes(x="y"))
        + geom_histogram(bins=12, fill="#DCE6F2", colour="#3B6FB6", linewidth=0.5)
        + coord_flip()
        + theme_void()
        + ZERO
    )
    figure = (
        wrap_plots(top, plot_spacer(), main, right, ncol=2)
        + plot_layout(widths=[5.0, 1.0], heights=[1.0, 4.0])
        + ZERO
    )
    return {
        "gtable": figure.gtable(metrics=metrics, width_in=SIZE_IN[0], height_in=SIZE_IN[1]),
        "size": list(SIZE_IN),
    }
