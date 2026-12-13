#!/usr/bin/env Rscript
#
# 生成聚类树叶序夹具（SIL-1216 · B2-TREE）：
#
#   pixi run -e refs refs:tree
#
# 三组夹具对应三条要守住的口径（R 4.5.3 的 stats::hclust）：
#
#   1. tree_hclust_monotone.json    complete / average / single / ward.D2
#                                   —— 常规单调方法，高度随合并递增；
#   2. tree_hclust_ties.json        整数格点坐标，距离大量并列
#                                   —— 叶序在并列高度下仍由合并行号决定；
#   3. tree_hclust_nonmonotone.json centroid / median / mcquitty
#                                   —— 高度可能下降，证明叶序不读 height。
#
# 每个 case 记录 `n` / `method` / `merge`（R 编码：负数 -k 是第 k 个叶，
# 正数 j 是第 j 行合并出的簇）/ `height` / `order`（hclust$order，1-based）。
# Python 侧 `tests/test_layout_tree.py` 读夹具逐位比对，CI 不需要 R。
#
# `digits = NA` = 按 double 的最短往返精度输出，避免 R 侧打印截断导致
# 「相对误差 ≤ 1e-9」被夹具本身破坏。

suppressPackageStartupMessages(library(jsonlite))

invisible(pdf(NULL))

out_dir <- "tests/fixtures"

emit <- function(path, cases, note) {
  payload <- list(
    source = paste0(
      "R ", getRversion(), " stats::hclust (complete/average/single/ward.D2/",
      "mcquitty/median/centroid)"
    ),
    note = note,
    cases = cases
  )
  json <- toJSON(payload, auto_unbox = TRUE, digits = NA, pretty = TRUE)
  writeLines(json, path)
  cat("wrote", path, "-", length(cases), "cases\n")
}

case_of <- function(name, n_label, hc) {
  list(
    name = name,
    labels = as.character(n_label),
    n = length(hc$order),
    method = hc$method,
    merge = unname(hc$merge),
    height = unname(hc$height),
    order = unname(hc$order)
  )
}

# --- 1. 单调方法：连续坐标，无并列 -----------------------------------------
set.seed(1216)
monotone <- list()
for (n in c(5L, 8L, 12L, 20L)) {
  x <- matrix(rnorm(n * 3L), ncol = 3L)
  d <- dist(x)
  for (method in c("complete", "average", "single", "ward.D2")) {
    hc <- hclust(d, method = method)
    name <- sprintf("monotone_n%d_%s", n, method)
    monotone[[length(monotone) + 1L]] <- case_of(name, seq_len(n), hc)
  }
}
emit(
  file.path(out_dir, "tree_hclust_monotone.json"),
  monotone,
  "连续坐标、无并列距离；覆盖四种单调连接方法。"
)

# --- 2. 并列：整数格点，距离/高度大量并列 ------------------------------------
set.seed(20261216)
ties <- list()
for (n in c(6L, 10L, 16L)) {
  x <- matrix(sample(0:2, n * 2L, replace = TRUE), ncol = 2L)
  d <- dist(x)
  for (method in c("complete", "average", "single")) {
    hc <- hclust(d, method = method)
    name <- sprintf("ties_n%d_%s", n, method)
    ties[[length(ties) + 1L]] <- case_of(name, seq_len(n), hc)
  }
}
emit(
  file.path(out_dir, "tree_hclust_ties.json"),
  ties,
  "0..2 整数格点：距离大量并列，叶序由合并行号（而非高度均值）决定。"
)

# --- 3. 非单调：centroid / median / mcquitty 的高度可以下降 -----------------
set.seed(4242)
nonmonotone <- list()
for (n in c(7L, 11L, 15L)) {
  x <- matrix(rnorm(n * 2L), ncol = 2L)
  d <- dist(x)
  for (method in c("centroid", "median", "mcquitty")) {
    hc <- hclust(d, method = method)
    name <- sprintf("nonmonotone_n%d_%s", n, method)
    nonmonotone[[length(nonmonotone) + 1L]] <- case_of(name, seq_len(n), hc)
  }
}
emit(
  file.path(out_dir, "tree_hclust_nonmonotone.json"),
  nonmonotone,
  "非单调方法：height 可下降，叶序仍与 hclust$order 逐位一致。"
)
