"""`annotation` / 条件高亮：灰底折线 + 一条高亮线 + 直接标注（SIL-1212，行 18）。

R（`tools/refs/cases_ref.R` 的同名分支）：

```r
i <- 0:23
series <- do.call(rbind, lapply(0:9, function(s) data.frame(
  t = i, v = 10 + s * 1.3 + ((i * 7 + s * 3) %% 11) * 0.6, series = s)))
hi <- data.frame(t = i, v = 12 + 1.2 * i)
ggplot(series, aes(t, v, group = series)) +
  geom_line(colour = "grey70", linewidth = 0.45) +
  geom_line(data = hi, aes(t, v), inherit.aes = FALSE,
            colour = "#C44E52", linewidth = 1.1) +
  annotate("text", x = 20, y = 26, label = "campaign launched",
           colour = "#C44E52", size = 3, fontface = "bold", hjust = 0) +
  labs(title = "Conditional highlight", x = "month", y = "value") +
  theme_minimal(base_size = 10)
```

单图形态（不需要组合层），`plot` 走 ggplot 对象。
"""

from ggcore.plot import (
    aes,
    annotate,
    geom_line,
    ggplot,
    labs,
    theme_minimal,
)
from ggcore.theme import margin, theme
from ggio.frame import to_column_table

SIZE_IN = (4.0, 3.0)
RED = "#C44E52"
ZERO = theme(**{"plot.margin": margin(0, 0, 0, 0)})


def _lines() -> tuple[list[float], list[float], list[float], list[float], list[float]]:
    """10 条背景线 + 1 条高亮线（R 同式，逐元素相同）。"""
    t: list[float] = []
    v: list[float] = []
    series: list[float] = []
    for step in range(10):
        for index in range(24):
            t.append(float(index))
            v.append(round(10.0 + step * 1.3 + ((index * 7 + step * 3) % 11) * 0.6, 2))
            series.append(float(step))
    hi_t = [float(index) for index in range(24)]
    hi_v = [round(12.0 + 1.2 * index, 2) for index in range(24)]
    return t, v, series, hi_t, hi_v


def build(metrics=None):
    t, v, series, hi_t, hi_v = _lines()
    base = (
        ggplot(
            to_column_table({"t": t, "v": v, "series": series}),
            aes(x="t", y="v", group="series"),
        )
        + geom_line(colour="grey70", linewidth=0.45)
        + annotate(
            "text",
            x=20,
            y=26,
            label="campaign launched",
            colour=RED,
            size=3,
            fontface="bold",
            hjust=0,
        )
        + labs(title="Conditional highlight", x="month", y="value")
        + theme_minimal(base_size=10)
        + ZERO
    )
    highlighted = to_column_table({"t": hi_t, "v": hi_v})
    plot = base + geom_line(
        data=highlighted,
        mapping=aes(x="t", y="v"),
        inherit_aes=False,
        colour=RED,
        linewidth=1.1,
    )
    return {"plot": plot, "size": list(SIZE_IN)}
