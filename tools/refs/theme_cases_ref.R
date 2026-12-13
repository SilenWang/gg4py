#!/usr/bin/env Rscript
#
# SIL-1233 · B3-THEME：8 个 ggthemes 主题的 T2 参考图（行 54）。
#
#   pixi run -e refs-ext-theme refs:theme:png
#
# 与 `examples/sil1209/theme_ggthemes.py` 的 `preview_plot()` 是同一张图：
# 同一份数据、同一组 geom / 标度 / labs，只换主题。SVG 写进
# `tests/fixtures/theme_png/<name>.svg`，随后由
# `tools/refs/theme_png_rasterize.py` 用 resvg 落成 `expected.png`——两侧同一
# 个光栅器，字体只认 pixi 受管的 DejaVu / Noto。
#
# 只写这 8 张，不碰历史 `docs/cases/*/expected.svg`。

library(ggplot2)
library(svglite)

out_dir <- "tests/fixtures/theme_png"
dir.create(out_dir, showWarnings = FALSE, recursive = TRUE)

# 与 Python 侧 `DATA_X` / `DATA_Y` / `DATA_G` 逐值相同。
data <- data.frame(
  x = 1:10,
  y = c(2, 4, 3, 6, 5, 8, 7, 9, 8, 11),
  g = rep(c("A", "B"), each = 5)
)

# 字体口径：T2 的像素比需要两侧解析到同一份字面。R 的 fontconfig 会把
# `"sans"` 解析成 Noto Sans CJK（pixi 里装了 noto-cjk），ggcore 的 catalog 解析成
# DejaVu Sans；这里显式钉到 pixi 受管的 DejaVu 族，主题本身仍然按上游默认
# `sans` / `serif` / `mono` 透传（字体族是本次「跳过项」，理由见
# docs/notes/theme.md）。
FONT <- "DejaVu Sans"
TITLE_FONT <- "DejaVu Sans Mono"
SERIF <- "DejaVu Serif"

#: T2 像素图里隐去的文本叶子（字体是跳过项）。
HIDE_TEXT <- c(
  "axis.text", "axis.text.x", "axis.text.x.top", "axis.text.x.bottom",
  "axis.text.y", "axis.text.y.left", "axis.text.y.right", "axis.text.r",
  "axis.title", "axis.title.x", "axis.title.x.top", "axis.title.x.bottom",
  "axis.title.y", "axis.title.y.left", "axis.title.y.right",
  "plot.title", "plot.subtitle", "plot.caption", "plot.tag",
  "legend.text", "legend.title"
)

# 预览图**不映射 colour**：图例盒的尺寸/方向在两侧依赖 guide 布局，属于另一个
# 子系统的差异；主题的颜色/线宽/网格/字号由参数表逐项对拍，T2 只比单面板的
# 主题外观（背景、网格、轴、标题、边距）。
preview <- function(base_theme) {
  ggplot(data, aes(x = x, y = y)) +
    geom_line(linewidth = 1, colour = "#F8766D") +
    geom_point(size = 3, colour = "#F8766D") +
    labs(title = "Available theme for ggplot2", x = "x", y = "y") +
    base_theme +
    # 字体是本次的「跳过项」（仓库不打包上游主题点名的字体，见
    # docs/notes/theme.md）。T2 的像素口径只比背景 / 面板 / 网格 / 轴线 /
    # 边距；文本颜色与字号由主题参数表逐项对拍，不靠 PNG。
    # `HIDE_TEXT` 列到的是**叶子**元素（`axis.text.x` / `axis.title.y` 等），
    # 直接 `element_blank()` 每一条：只 blank 父元素不够，子元素会按自己的
    # 定义继续画。Python 侧 `theme_ggthemes.py` 用同一张表、同样 blank。
    do.call(theme, stats::setNames(
      lapply(HIDE_TEXT, function(name) element_blank()),
      HIDE_TEXT
    ))
}

themes <- list(
  tufte = ggthemes::theme_tufte(base_family = SERIF),
  economist = ggthemes::theme_economist(base_family = FONT),
  fivethirtyeight = ggthemes::theme_fivethirtyeight(base_family = FONT),
  wsj = ggthemes::theme_wsj(base_family = FONT, title_family = TITLE_FONT),
  solarized = ggthemes::theme_solarized(base_family = FONT),
  excel = ggthemes::theme_excel(base_family = FONT),
  stata = ggthemes::theme_stata(base_family = FONT),
  hc = ggthemes::theme_hc(base_family = FONT)
)

for (name in names(themes)) {
  path <- file.path(out_dir, paste0(name, ".svg"))
  ggsave(
    plot = preview(themes[[name]]),
    filename = path,
    device = svglite::svglite,
    width = 6,
    height = 4,
    units = "in"
  )
  cat("wrote", path, "\n")
}
