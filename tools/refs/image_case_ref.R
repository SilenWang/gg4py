#!/usr/bin/env Rscript
# SIL-1214 / SIL-1209 §4.4：`sil1209-image-bg` 的参考图（ggplot2 4.0.3 + svglite）。
#
#   pixi run -e refs refs:image-case
#
# 只写这一条 case 的 expected.svg，**不重写历史参考图**（与 refs:viewer-cases 等
# 新增脚本同一个约定）。像素矩阵与 `docs/cases/sil1209-image-bg/plot.py`、
# `examples/sil1209/make_bg.py` 共用：16×12、每 4×4 一个纯色块、从上到下三行
# 从左到右四列共 12 个颜色。
#
# R 这边不需要 PNG 解码器：`annotation_raster()` 收一个字符矩阵（颜色名），
# grid 自己把它当 raster 画。参考图与我们的 PNG 逻辑像素相同、PNG 编码器不同，
# 所以这个 case 比 PNG（2% / 均值 1%），不比 SVG 字节。

suppressPackageStartupMessages({
  library(ggplot2)
  library(svglite)
})

if (!identical(as.character(packageVersion("ggplot2")), "4.0.3")) {
  stop(sprintf(
    "ggplot2 必须是 4.0.3（上游 pin），当前是 %s",
    as.character(packageVersion("ggplot2"))
  ))
}
if (!isTRUE(l10n_info()[["UTF-8"]])) {
  stop("R 不在 UTF-8 locale 下：用 `LC_ALL=C.UTF-8 LANG=C.UTF-8` 重跑")
}

repo <- normalizePath(".")
path <- file.path(repo, "docs", "cases", "sil1209-image-bg", "expected.svg")
dir.create(dirname(path), recursive = TRUE, showWarnings = FALSE)

# 与 examples/sil1209/make_bg.py 的 PALETTE 逐项同值。
bg_palette <- c(
  "#BFE3F2", "#A6D8EE", "#8FCBE8", "#79BEDF",
  "#9CCC8F", "#7FB77E", "#68A36B", "#52955C",
  "#E0B080", "#D9A066", "#C68642", "#A9713B"
)

# 12 行（首行在上）× 16 列：行 r 用调色板第 (r %/% 4) 组的四个颜色，每个铺 4 列。
bg_pixels <- function() {
  t(vapply(
    0:11,
    function(row) rep(bg_palette[(row %/% 4) * 4 + 1:4], each = 4),
    character(16)
  ))
}

# 与 plot.py 的 DATA 同值。
df <- data.frame(
  x = c(0.4, 1.1, 1.8, 2.4, 3.1, 3.7),
  y = c(0.55, 0.95, 0.80, 1.60, 2.05, 2.50)
)

p <- ggplot(df, aes(x, y)) +
  annotation_raster(bg_pixels(), xmin = 0, xmax = 4, ymin = 0, ymax = 3, interpolate = FALSE) +
  geom_line(colour = "#203040", linewidth = 1.2) +
  geom_point(colour = "#FFFFFF", fill = "#203040", shape = 21, size = 3.2, stroke = 0.8) +
  scale_x_continuous(limits = c(0, 4), expand = c(0, 0)) +
  scale_y_continuous(limits = c(0, 3), expand = c(0, 0)) +
  theme_void()

svglite(path, width = 4, height = 3)
print(p)
dev.off()
cat(sprintf("wrote %s\n", sub(paste0(repo, "/"), "", path, fixed = TRUE)))
