#!/usr/bin/env Rscript
# SIL-1240 · B3-GEOM 的 T2 参考（ggpattern 1.3.1）
#
#   pixi run examples:sil1209:pattern-data
#   pixi run -e refs-ext-geom-ggpattern refs:ext-geom:pattern
#
# 输入：`.pixi/sil1209-data/pattern-row-023.csv` / `pattern-row-111.csv`
# （`examples/sil1209/geom_1234.py --emit-data` 导出，与示例逐值相同）。
#
# 参考图与实测图必须走同一个光栅器（`docs/notes/diff.md`）：R 侧 svglite 只写
# SVG，PNG 由 `tools/refs/b3_refs.py` 用 resvg 落盘；ggcore 侧同样先出 SVG 再用
# resvg 落盘，两侧字体只认 pixi 受管的 DejaVu Sans。
#
# 口径钉死：`geom_area_pattern()` / `geom_bar_pattern()` 的参数与
# `examples/sil1209/geom_1234.py` 的 `plot_23()` / `plot_111()` 一一对应；
# gradient 的 `pattern_fill2` 只在 ggpattern 里存在，ggcore 的 `TilePattern`
# 用同一组两端色（白 → 红）做线性渐变。
#
# 产物（入库）：`examples/sil1209/refs/pattern-<行号>-r.svg`。

suppressPackageStartupMessages({
  library(ggplot2)
  library(ggpattern)
  library(svglite)
})

args <- commandArgs(trailingOnly = TRUE)
if (length(args) < 2) {
  stop("用法：Rscript tools/refs/geom_pattern_ref.R <data-dir> <out-dir>")
}
data_dir <- args[1]
out_dir <- args[2]
dir.create(out_dir, recursive = TRUE, showWarnings = FALSE)

version <- as.character(packageVersion("ggpattern"))
if (!startsWith(version, "1.3")) {
  stop(sprintf("ggpattern 必须钉在 1.3.x（示例的移植基准），当前是 %s", version))
}

#: 与 ggcore 的默认字族同一份字面（见 docs/notes/metrics-ledger.md）。
FONT <- "DejaVu Sans"

#: T2 的像素口径只比图案 / 柱 / 面板：文本叶子在 R 与 ggcore 的落点、字重不同
#: （主题 T2 也是同一做法，见 `tools/refs/theme_cases_ref.R`），两侧同时 blank。
HIDE_TEXT <- c(
  "axis.text", "axis.text.x", "axis.text.x.bottom", "axis.text.y",
  "axis.title", "axis.title.x", "axis.title.y",
  "plot.title", "plot.subtitle", "plot.caption"
)
blank_text <- function() {
  do.call(theme, stats::setNames(lapply(HIDE_TEXT, function(name) element_blank()), HIDE_TEXT))
}

save_svg <- function(plot, path, width, height) {
  ggsave(
    filename = path, plot = plot, device = svglite::svglite,
    width = width, height = height, units = "in", bg = "white"
  )
  cat("wrote", path, "\n")
}

# --- 行 23：渐变面积图 ------------------------------------------------------
data_23 <- read.csv(file.path(data_dir, "pattern-row-023.csv"), stringsAsFactors = FALSE)
plot_23 <- ggplot(data_23, aes(x = xValue, y = yValue)) +
  geom_area_pattern(
    pattern = "gradient",
    pattern_fill = "white",
    pattern_fill2 = "red",
    colour = "black",
    linewidth = 0.5
  ) +
  labs(title = "Area chart with gradient", x = "", y = "") +
  theme_bw(base_family = FONT) +
  blank_text()
save_svg(plot_23, file.path(out_dir, "pattern-23-r.svg"), 4, 4)

# --- 行 111：黑白纹理柱状图 --------------------------------------------------
data_111 <- read.csv(file.path(data_dir, "pattern-row-111.csv"), stringsAsFactors = FALSE)
data_111$name <- factor(data_111$name, levels = data_111$name)
plot_111 <- ggplot(
  data_111,
  aes(
    x = name, y = val,
    pattern = kind, pattern_angle = angle, pattern_spacing = spacing
  )
) +
  geom_bar_pattern(
    stat = "identity",
    width = 0.45,
    fill = "white",
    colour = "black",
    pattern_density = 0.5,
    pattern_fill = "black",
    pattern_fill2 = "black",
    pattern_colour = "darkgrey",
    show.legend = FALSE
  ) +
  labs(title = "Black and white barchart with textures", x = "", y = "") +
  # 离散轴的顺序按示例的输入序（ggcore 的示例就是按这个序画的；ggplot2 默认
  # 会把因子按字典序排，那是两侧唯一一处轴序差）。
  scale_x_discrete(limits = as.character(data_111$name)) +
  # `pattern` 是离散标度：不加 identity 时 ggpattern 会按 levels 顺序发一套
  # 默认图案，和示例「kind 就是图案名」的口径不同。
  scale_pattern_identity() +
  theme_bw(base_family = FONT) +
  blank_text()
save_svg(plot_111, file.path(out_dir, "pattern-111-r.svg"), 4, 4)

writeLines(
  sprintf(
    '{"package": "ggpattern", "version": "%s", "ggplot2": "%s", "r": "%s"}',
    version, as.character(packageVersion("ggplot2")), as.character(getRversion())
  ),
  file.path(out_dir, "pattern-versions.json")
)
cat(sprintf("ggpattern %s / ggplot2 %s / R %s\n",
            version, as.character(packageVersion("ggplot2")), getRversion()))
