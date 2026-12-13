#!/usr/bin/env Rscript
# SIL-1236 · B2-TREEMAP 的 T2 参考（treemapify 2.5.x）
#
#   pixi run examples:sil1209:layout-data
#   pixi run -e refs-ext-layout-treemapify refs:ext-layout:treemap
#
# 输入：`.pixi/sil1209-layout-data/treemap-<行号>.csv`（`examples:sil1209:layout-data`
# 从 `examples/sil1209/layout_treemap.py` 的 `DATA` 导出，函数与示例共用）。
# 产物（入库，给 `pixi run examples:sil1209:refs:check` 读）：
#
#   examples/sil1209/refs/treemap-<行号>-r.csv   # treemapify 算出的 xmin/xmax/ymin/ymax
#   examples/sil1209/refs/treemap-<行号>-r.png   # 同数据、同版面的参考图（4×4 in / 72 dpi）
#
# 为什么坐标与 PNG 都出：坐标是 T2 的主证据（逐 tile 比对，`max|Δ|` 可比到 1e-15），
# PNG 是计划 §5.3 的 2% / 1% 像素腿。两者都写进 `refs/manifest.json`。
#
# 口径钉死：treemapify 2.5.x、降序稳定排序、`layout` / `start` 与示例同参；
# 参考图只画示例里同样的 rect + 居中标签，不引入 geom_treemap_text 的自动换行。

suppressPackageStartupMessages({
  library(ggplot2)
  library(treemapify)
})

args <- commandArgs(trailingOnly = TRUE)
if (length(args) < 2) {
  stop("用法：Rscript tools/refs/layout_treemap_ref.R <data-dir> <out-dir>")
}
data_dir <- args[1]
out_dir <- args[2]
dir.create(out_dir, recursive = TRUE, showWarnings = FALSE)

version <- as.character(packageVersion("treemapify"))
if (!startsWith(version, "2.5")) {
  stop(sprintf("treemapify 必须是 2.5.x（布局移植基准），当前是 %s", version))
}

cases <- data.frame(
  row = c(101L, 102L, 103L, 134L),
  area = c("gdp", "gdp", "share", "value"),
  # `group` 是 treemapify 的嵌套分层（只有 102 / 134 有 subgroup）；`fill` 是
  # 画图用的离散色列（4 例都有）。
  group = c("", "continent", "", "region"),
  fill = c("continent", "continent", "sector", "region"),
  label = c("country", "country", "sector", "item"),
  start = c("bottomleft", "bottomleft", "topright", "bottomleft"),
  layout = c("squarified", "squarified", "scol", "squarified"),
  title = c("Most basic treemap with R", "Treemap with subgroups",
            "Customize your R treemap", "treemap"),
  text_size = c(2.6, 2.4, 2.5, 2.3),
  stringsAsFactors = FALSE
)

palettes <- read.csv(file.path(data_dir, "treemap-palettes.csv"), stringsAsFactors = FALSE)

for (index in seq_len(nrow(cases))) {
  case <- cases[index, ]
  data <- read.csv(file.path(data_dir, sprintf("treemap-%d.csv", case$row)),
                   stringsAsFactors = FALSE)
  # 2.5.x 的接口：嵌套分层参数叫 `subgroup`（`group` 已弃用），`fill` / `label`
  # 也弃用了——输出保留输入的全部列，画图直接用列名。
  call_args <- list(
    data = data,
    area = case$area,
    start = case$start,
    layout = case$layout
  )
  if (nzchar(case$group)) {
    call_args$subgroup <- case$group
  }
  rects <- do.call(treemapify, call_args)
  write.csv(rects, file.path(out_dir, sprintf("treemap-%d-r.csv", case$row)),
            row.names = FALSE)

  palette <- palettes[palettes$row == case$row, ]
  values <- setNames(palette$colour, palette$key)
  plot <- ggplot(rects) +
    geom_rect(
      aes(xmin = xmin, xmax = xmax, ymin = ymin, ymax = ymax,
          fill = .data[[case$fill]]),
      colour = "white", linewidth = 0.8
    ) +
    geom_text(
      aes(x = (xmin + xmax) / 2, y = (ymin + ymax) / 2, label = .data[[case$label]]),
      size = case$text_size, colour = "white"
    ) +
    scale_fill_manual(values = values) +
    scale_x_continuous(limits = c(0, 1), expand = c(0, 0)) +
    scale_y_continuous(limits = c(0, 1), expand = c(0, 0)) +
    coord_fixed() +
    labs(title = case$title) +
    theme_void(base_size = 10) +
    theme(legend.position = "none")

  ggsave(
    file.path(out_dir, sprintf("treemap-%d-r.png", case$row)),
    plot,
    width = 4, height = 4, dpi = 72, bg = "white"
  )
  cat(sprintf(
    "row %d: treemapify %s, layout=%s, start=%s -> %d rects\n",
    case$row, version, case$layout, case$start, nrow(rects)
  ))
}
