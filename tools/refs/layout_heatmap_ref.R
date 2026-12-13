#!/usr/bin/env Rscript
# SIL-1236 · B2-HEATMAP 的 T2 参考（pheatmap）
#
#   pixi run examples:sil1209:layout-data
#   pixi run -e refs-ext-layout-pheatmap refs:ext-layout:heatmap
#
# 输入：`.pixi/sil1209-layout-data/heatmap-matrix.csv` 与行列注释 CSV（示例的
# 36×10 矩阵）。R 侧用 pheatmap 默认的 complete linkage 重新聚类，取**行/列
# 顺序**。
#
# 缝隙不在这里比：pheatmap 1.0.13 的返回值只有 tree_row / tree_col / kmeans /
# gtable，`cutree_rows/cols` 算出的 gaps 不回传；缝隙位置由 `refs:heatmap` 的
# base R 夹具（`tests/fixtures/heatmap_cutree.json`）守。pheatmap 的 grid 版面 /
# 色阶图例与示例的手工版面不同源，像素腿也不成立（写进 manifest）。
#
# 产物（入库）：`examples/sil1209/refs/heatmap-pheatmap.csv`（行序 / 列序）。

suppressPackageStartupMessages({
  library(pheatmap)
})

args <- commandArgs(trailingOnly = TRUE)
if (length(args) < 2) {
  stop("用法：Rscript tools/refs/layout_heatmap_ref.R <data-dir> <out-dir>")
}
data_dir <- args[1]
out_dir <- args[2]
dir.create(out_dir, recursive = TRUE, showWarnings = FALSE)

matrix <- as.matrix(read.csv(
  file.path(data_dir, "heatmap-matrix.csv"),
  row.names = 1, check.names = FALSE
))
row_annotation <- read.csv(
  file.path(data_dir, "heatmap-row-annotations.csv"),
  row.names = 1, check.names = FALSE
)
col_annotation <- read.csv(
  file.path(data_dir, "heatmap-col-annotations.csv"),
  row.names = 1, check.names = FALSE
)

# `Mean` 是连续注释（pheatmap 用不到它定顺序），只把离散轨道交给参考。
object <- pheatmap(
  matrix,
  clustering_method = "complete",
  cutree_rows = 4,
  cutree_cols = 2,
  annotation_row = row_annotation["Gene class"],
  annotation_col = col_annotation["Group"],
  silent = TRUE
)

row_order <- object$tree_row$order
col_order <- object$tree_col$order
rows <- data.frame(
  kind = "row",
  position = seq_along(row_order),
  original = row_order,
  label = rownames(matrix)[row_order],
  stringsAsFactors = FALSE
)
cols <- data.frame(
  kind = "col",
  position = seq_along(col_order),
  original = col_order,
  label = colnames(matrix)[col_order],
  stringsAsFactors = FALSE
)
write.csv(rbind(rows, cols), file.path(out_dir, "heatmap-pheatmap.csv"), row.names = FALSE)
cat(sprintf(
  "heatmap: pheatmap %s, row order = %s, col order = %s\n",
  as.character(packageVersion("pheatmap")),
  paste(row_order, collapse = " "), paste(col_order, collapse = " ")
))
