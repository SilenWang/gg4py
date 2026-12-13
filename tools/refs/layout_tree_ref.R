#!/usr/bin/env Rscript
# SIL-1236 · B2-TREE 的 T2 参考（dendextend + base R hclust）
#
#   pixi run examples:sil1209:layout-data
#   pixi run -e refs-ext-layout-dendextend refs:ext-layout:tree
#
# 输入：`.pixi/sil1209-layout-data/tree-points.csv`（示例的 4 组 × 6 个二维点）。
# R 侧自己做距离 + average linkage；`dendextend::as.dendrogram()` 只用来取叶序，
# 与 `ggcore.layout.tree` 的 `hclust$order` 口径对拍。
#
# 产物（入库）：`examples/sil1209/refs/tree-hclust-order.csv` /
# `tree-hclust-heights.csv`。合并高度也写出来：叶序对但高度错，说明链路更新
# （UPGMA 的加权平均）口径不一致，光看叶序会漏。

suppressPackageStartupMessages({
  library(dendextend)
})

args <- commandArgs(trailingOnly = TRUE)
if (length(args) < 2) {
  stop("用法：Rscript tools/refs/layout_tree_ref.R <data-dir> <out-dir>")
}
data_dir <- args[1]
out_dir <- args[2]
dir.create(out_dir, recursive = TRUE, showWarnings = FALSE)

points <- read.csv(file.path(data_dir, "tree-points.csv"), stringsAsFactors = FALSE)
hc <- stats::hclust(stats::dist(cbind(points$x, points$y)), method = "average")
dend <- as.dendrogram(hc)
leaf_order <- stats::order.dendrogram(dend)  # 1-based 原始叶号，口径同 hclust$order

write.csv(
  data.frame(
    position = seq_along(leaf_order),
    leaf_index = leaf_order,
    label = points$label[leaf_order]
  ),
  file.path(out_dir, "tree-hclust-order.csv"),
  row.names = FALSE
)
write.csv(
  data.frame(merge = seq_along(hc$height), height = hc$height),
  file.path(out_dir, "tree-hclust-heights.csv"),
  row.names = FALSE
)
cat(sprintf(
  "tree: %d leaves, dendextend %s, order = %s\n",
  nrow(points), as.character(packageVersion("dendextend")),
  paste(leaf_order, collapse = " ")
))
