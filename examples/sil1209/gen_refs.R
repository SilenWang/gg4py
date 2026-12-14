#!/usr/bin/env Rscript
# SIL-1211 · B1-EQ-GEOM 的参考图产线（ggplot2 4.0.3 + svglite 2.2.2）。
#
#   pixi run examples:sil1209:data && pixi run -e refs examples:sil1209:refs
#
# 输入：`examples:sil1209:data` 从 `examples/sil1209/eq_geoms.py` 导出的 CSV
# （每个 case 的几何列 + 一份 bounds）。R 侧只做「同样的核心 geom」：
# geom_polygon / geom_tile / geom_point / geom_rect / geom_segment，不加载任何
# 扩展包。产物写 `docs/cases/<slug>/expected.svg`（4 × 3 in）。
#
# 三条约束与历史产线一致：ggplot2 必须 4.0.3；UTF-8 locale；只新增/覆盖本组
# 10 个 case，不重写其它 expected.svg。

suppressPackageStartupMessages({
  library(ggplot2)
  library(svglite)
})

args <- commandArgs(trailingOnly = TRUE)
if (length(args) < 1) {
  stop("用法：Rscript examples/sil1209/gen_refs.R <data-dir>")
}
data_dir <- args[1]

if (!identical(as.character(packageVersion("ggplot2")), "4.0.3")) {
  stop(sprintf("ggplot2 必须是 4.0.3（上游 pin），当前是 %s", as.character(packageVersion("ggplot2"))))
}
if (!isTRUE(l10n_info()[["UTF-8"]])) {
  stop("R 不在 UTF-8 locale 下：用 LC_ALL=C.UTF-8 LANG=C.UTF-8 重跑")
}

repo <- normalizePath(".")
cases_dir <- file.path(repo, "docs", "cases")
pal <- c("#4C78A8", "#F58518", "#54A24B", "#E45756", "#72B7B2", "#B279A2", "#FF9DA6")
seq_blues <- c("#08306B", "#2171B5", "#4292C6", "#6BAED6", "#9ECAE1", "#C6DBEF")

slug_of <- c(
  "11" = "sil1209-eq-ridge-basic",
  "12" = "sil1209-eq-ridge-double",
  "131" = "sil1209-eq-ridge-joy",
  "15" = "sil1209-eq-beeswarm-basic",
  "16" = "sil1209-eq-beeswarm-grouped",
  "80" = "sil1209-eq-waffle-intro",
  "81" = "sil1209-eq-waffle-basic",
  "82" = "sil1209-eq-waffle-ggplot2",
  "83" = "sil1209-eq-waffle-groups",
  "132" = "sil1209-eq-waffle-srplot",
  "141" = "sil1209-eq-raincloud",
  "144" = "sil1209-eq-half-violin"
)

read_data <- function(stem) {
  read.csv(file.path(data_dir, paste0(stem, ".csv")), stringsAsFactors = FALSE)
}
read_bounds <- function(stem) {
  b <- read_data(paste0(stem, "-bounds"))
  list(x = c(b$xlo[1], b$xhi[1]), y = c(b$ylo[1], b$yhi[1]))
}
lock_group <- function(d, column = "group") {
  d[[column]] <- factor(d[[column]], levels = unique(d[[column]]))
  d
}

save_case <- function(row, plot) {
  slug <- slug_of[[as.character(row)]]
  path <- file.path(cases_dir, slug, "expected.svg")
  dir.create(dirname(path), recursive = TRUE, showWarnings = FALSE)
  svglite(path, width = 4, height = 3)
  on.exit(grDevices::dev.off(), add = TRUE)
  print(plot)
  cat(sprintf("row %-3s -> %s\n", row, sub(paste0(repo, "/"), "", path, fixed = TRUE)))
}

theme_case <- function() theme_void() + theme(legend.position = "none")

# --- 山脊（11 / 12 / 131） -------------------------------------------------

d <- lock_group(read_data("11-poly"))
bs <- read_bounds("11")
fills <- setNames(pal[seq_along(unique(d$group))], unique(d$group))
save_case(11, ggplot(d, aes(x, y, group = group, fill = group)) +
  geom_polygon(colour = "black", linewidth = 0.3) +
  scale_fill_manual(values = fills) +
  scale_x_continuous(limits = bs$x, expand = c(0, 0)) +
  scale_y_continuous(limits = bs$y, expand = c(0, 0)) +
  theme_case())

d <- lock_group(read_data("12-poly"))
d$year <- as.character(d$year)
bs <- read_bounds("12")
save_case(12, ggplot(d, aes(x, y, group = group, fill = year)) +
  geom_polygon(colour = "black", linewidth = 0.3) +
  scale_fill_manual(values = c("2023" = pal[1], "2024" = pal[2])) +
  scale_x_continuous(limits = bs$x, expand = c(0, 0)) +
  scale_y_continuous(limits = bs$y, expand = c(0, 0)) +
  theme_case())

d <- lock_group(read_data("131-poly"))
bs <- read_bounds("131")
fills <- setNames(seq_blues[seq_along(unique(d$group))], unique(d$group))
save_case(131, ggplot(d, aes(x, y, group = group, fill = group)) +
  geom_polygon(colour = "black", linewidth = 0.3) +
  scale_fill_manual(values = fills) +
  scale_x_continuous(limits = bs$x, expand = c(0, 0)) +
  scale_y_continuous(limits = bs$y, expand = c(0, 0)) +
  theme_case())

# --- 蜂群（15 / 16） -------------------------------------------------------

d <- lock_group(read_data("15-point"))
bs <- read_bounds("15")
fills <- setNames(pal[seq_along(unique(d$group))], unique(d$group))
save_case(15, ggplot(d, aes(x, y, colour = group)) +
  geom_point(size = 1.6, shape = 19) +
  scale_colour_manual(values = fills) +
  scale_x_continuous(limits = bs$x, expand = c(0, 0)) +
  scale_y_continuous(limits = bs$y, expand = c(0, 0)) +
  theme_case())

d <- lock_group(read_data("16-point"), "subgroup")
bs <- read_bounds("16")
fills <- setNames(pal[seq_along(unique(d$subgroup))], unique(d$subgroup))
save_case(16, ggplot(d, aes(x, y, colour = subgroup)) +
  geom_point(size = 1.6, shape = 19) +
  scale_colour_manual(values = fills) +
  scale_x_continuous(limits = bs$x, expand = c(0, 0)) +
  scale_y_continuous(limits = bs$y, expand = c(0, 0)) +
  theme_case())

# --- 华夫（80 / 81 / 82 / 83 / 132） --------------------------------------

waffle <- function(row, side, colour, linewidth, segments = FALSE) {
  d <- read_data(paste0(row, "-tile"))
  bs <- read_bounds(row)
  fills <- setNames(pal[(seq_along(unique(d$fill)) - 1) %% length(pal) + 1], unique(d$fill))
  p <- ggplot(d, aes(x, y, fill = fill)) +
    geom_tile(width = 1, height = 1, colour = colour, linewidth = linewidth) +
    scale_fill_manual(values = fills) +
    scale_x_continuous(limits = bs$x, expand = c(0, 0)) +
    scale_y_continuous(limits = bs$y, expand = c(0, 0)) +
    coord_fixed() +
    theme_case()
  if (segments) {
    s <- read_data(paste0(row, "-segment"))
    p <- p + geom_segment(
      data = s, aes(x = x, y = y, xend = xend, yend = yend),
      inherit.aes = FALSE, colour = "#333333", linewidth = 1.2
    )
  }
  p
}

save_case(80, waffle(80, 10, "white", 0.5))
save_case(81, waffle(81, 10, "white", 0.5))
save_case(82, waffle(82, 15, "white", 0.4))

# 83：子组上色，填充名按字典序发色（与 Python `_fill_values(sorted(...))` 同规则）。
d <- read_data("83-tile")
bs <- read_bounds("83")
keys <- sort(unique(as.character(d$fill)), method = "radix")
fills <- setNames(pal[(seq_along(keys) - 1) %% length(pal) + 1], keys)
s <- read_data("83-segment")
save_case(83, ggplot(d, aes(x, y, fill = fill)) +
  geom_tile(width = 1, height = 1, colour = "white", linewidth = 0.4) +
  scale_fill_manual(values = fills) +
  geom_segment(
    data = s, aes(x = x, y = y, xend = xend, yend = yend),
    inherit.aes = FALSE, colour = "#333333", linewidth = 1.2
  ) +
  scale_x_continuous(limits = bs$x, expand = c(0, 0)) +
  scale_y_continuous(limits = bs$y, expand = c(0, 0)) +
  coord_fixed() +
  theme_case())

save_case(132, waffle(132, 12, "#F2F2F2", 0.6))

# --- 云雨 / 半小提琴（141 / 144） ------------------------------------------

d <- lock_group(read_data("141-polygon"))
bs <- read_bounds("141")
fills <- setNames(pal[seq_along(unique(d$group))], unique(d$group))
save_case(141, ggplot() +
  geom_polygon(
    data = d, aes(x, y, group = group, fill = group),
    colour = "black", linewidth = 0.4
  ) +
  geom_rect(
    data = read_data("141-rect"),
    aes(xmin = xmin, xmax = xmax, ymin = ymin, ymax = ymax),
    fill = "white", colour = "black", linewidth = 0.4
  ) +
  geom_segment(
    data = read_data("141-segment"),
    aes(x = x, y = y, xend = xend, yend = yend),
    colour = "black", linewidth = 0.4
  ) +
  geom_point(
    data = read_data("141-point"), aes(x, y, colour = group),
    size = 1.2, shape = 19
  ) +
  scale_fill_manual(values = fills) +
  scale_colour_manual(values = fills) +
  scale_x_continuous(limits = bs$x, expand = c(0, 0)) +
  scale_y_continuous(limits = bs$y, expand = c(0, 0)) +
  theme_case())

d <- lock_group(read_data("144-polygon"))
bs <- read_bounds("144")
fills <- setNames(pal[seq_along(unique(d$group))], unique(d$group))
save_case(144, ggplot() +
  geom_polygon(
    data = d, aes(x, y, group = group, fill = group),
    colour = "black", linewidth = 0.4
  ) +
  geom_rect(
    data = read_data("144-rect"),
    aes(xmin = xmin, xmax = xmax, ymin = ymin, ymax = ymax),
    fill = "white", colour = "black", linewidth = 0.4
  ) +
  geom_segment(
    data = read_data("144-segment"),
    aes(x, y, xend = xend, yend = yend),
    colour = "black", linewidth = 0.4
  ) +
  scale_fill_manual(values = fills) +
  scale_x_continuous(limits = bs$x, expand = c(0, 0)) +
  scale_y_continuous(limits = bs$y, expand = c(0, 0)) +
  theme_case())

cat("ok: 10 个 T1 参考图已写入 docs/cases/\n")
