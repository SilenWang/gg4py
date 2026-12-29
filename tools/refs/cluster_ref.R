#!/usr/bin/env Rscript
#
# 生成计算 helper 的对拍夹具（SIL-1427 · stage 7）：
#
#   pixi run -e refs refs:cluster
#
# 三块，全部来自 R 4.5.3 的 base R（不装任何扩展包）：
#
#   1. dist_cases   —— `stats::dist` 六种 metric（euclidean / maximum /
#                     manhattan / canberra / binary / minkowski）的压缩距离
#                     向量；含 NA 缩放与「全零行」的边界；
#   2. hclust_cases —— `stats::hclust` 八种 method 的 merge / height / order，
#                      以及每个 k（1..n）的 `stats::cutree`；ties 用整数格点，
#                      centroid / median / mcquitty 用来守「高度可下降」；
#   3. kmeans_cases —— `stats::kmeans` 在分离良好的块数据上的分区 / 中心 /
#                      平方和（R 的 RNG 与 numpy 不同，只作分区口径对拍，
#                      不逐位对拍初始化）。
#
# `digits = NA` = 按 double 的最短往返精度输出，避免 R 侧打印截断把
# hclust 的高度 / cutree 的 h 边界吃掉。

suppressPackageStartupMessages(library(jsonlite))

invisible(pdf(NULL))

out_path <- "tests/fixtures/cluster_parity.json"

dist_cases <- list()
hclust_cases <- list()
kmeans_cases <- list()

add_dist <- function(name, mat, method = "euclidean", p = 2) {
  d <- if (method == "minkowski") {
    dist(mat, method = method, p = p)
  } else {
    dist(mat, method = method)
  }
  dist_cases[[length(dist_cases) + 1L]] <<- list(
    name = name,
    matrix = mat,
    method = method,
    p = p,
    expected = as.numeric(d)
  )
}

add_hclust <- function(name, mat, method = "complete") {
  tr <- hclust(dist(mat), method = method)
  n <- nrow(mat)
  hclust_cases[[length(hclust_cases) + 1L]] <<- list(
    name = name,
    matrix = mat,
    method = tr$method,
    n = n,
    merge = unname(tr$merge),
    height = unname(tr$height),
    order = as.integer(tr$order),
    cutree_k = lapply(seq_len(n), function(k) as.integer(cutree(tr, k)))
  )
}

add_kmeans <- function(name, mat, k, seed = 1427) {
  set.seed(seed)
  fit <- kmeans(mat, centers = k, nstart = 25, iter.max = 100)
  kmeans_cases[[length(kmeans_cases) + 1L]] <<- list(
    name = name,
    matrix = mat,
    k = k,
    seed = seed,
    cluster = as.integer(fit$cluster),
    centers = unname(fit$centers),
    size = as.integer(fit$size),
    withinss = unname(fit$withinss),
    tot_withinss = unname(fit$tot.withinss),
    totss = unname(fit$totss)
  )
}

# --- 1. dist：连续 / 整数格点 / NA / 全零行的边界 --------------------------
basic <- matrix(
  c(
    -1.5, 0.0, 2.25,
    0.5, 3.0, 4.0,
    2.0, -2.5, 1.0,
    0.0, 0.0, 0.0,
    7.5, 7.5, 7.5
  ),
  nrow = 5, byrow = TRUE
)
for (method in c("euclidean", "maximum", "manhattan", "canberra", "binary")) {
  add_dist(paste0("basic-", method), basic, method = method)
}
add_dist("basic-minkowski-p3", basic, method = "minkowski", p = 3)
add_dist("basic-minkowski-p1.5", basic, method = "minkowski", p = 1.5)

grid <- as.matrix(expand.grid(x = c(0, 1, 2), y = c(0, 1, 2)))
for (method in c("euclidean", "maximum", "manhattan", "canberra", "binary")) {
  add_dist(paste0("grid-", method), grid, method = method)
}
add_dist("grid-minkowski-p2", grid, method = "minkowski", p = 2)

with_na <- matrix(
  c(
    1.0, NA, 3.0,
    2.0, 5.0, 6.0,
    NA, 8.0, 9.0,
    4.0, 9.0, 12.0
  ),
  nrow = 4, byrow = TRUE
)
for (method in c("euclidean", "maximum", "manhattan", "canberra", "binary")) {
  add_dist(paste0("na-", method), with_na, method = method)
}
add_dist("na-minkowski-p3", with_na, method = "minkowski", p = 3)

zero_rows <- matrix(c(0, 0, 0, 0, 1, 2, 0, 0, 0), nrow = 3, byrow = TRUE)
add_dist("zero-rows-canberra", zero_rows, method = "canberra")
add_dist("zero-rows-binary", zero_rows, method = "binary")

# --- 2. hclust：八种 method + ties 组 --------------------------------------
set.seed(1427)
continuous <- matrix(rnorm(8 * 3), nrow = 8, ncol = 3)
for (method in c("complete", "average", "single", "ward.D", "ward.D2",
                 "mcquitty", "median", "centroid")) {
  add_hclust(paste0("continuous-n8-", method), continuous, method = method)
}
# 列方向的默认聚类 = hclust(dist(t(mat)), "complete")（pheatmap 的 cluster_cols 口径）。
add_hclust("continuous-cols-complete", t(continuous), method = "complete")

set.seed(20261427)
ties <- matrix(sample(0:2, 10 * 2, replace = TRUE), nrow = 10, ncol = 2)
for (method in c("complete", "average", "single", "mcquitty", "median", "centroid")) {
  add_hclust(paste0("ties-n10-", method), ties, method = method)
}

# --- 3. kmeans：分离良好的块数据 ------------------------------------------
blobs3 <- rbind(
  matrix(rep(c(0.0, 0.0), each = 4), ncol = 2, byrow = TRUE) + matrix(rnorm(8, sd = 0.05), ncol = 2),
  matrix(rep(c(8.0, 8.0), each = 4), ncol = 2, byrow = TRUE) + matrix(rnorm(8, sd = 0.05), ncol = 2),
  matrix(rep(c(-8.0, 8.0), each = 4), ncol = 2, byrow = TRUE) + matrix(rnorm(8, sd = 0.05), ncol = 2)
)
set.seed(99)
add_kmeans("blobs3-2d", blobs3, k = 3)

blobs4 <- rbind(
  matrix(rep(c(0, 0, 0), each = 4), ncol = 3, byrow = TRUE) + matrix(rnorm(12, sd = 0.05), ncol = 3),
  matrix(rep(c(9, 0, 0), each = 4), ncol = 3, byrow = TRUE) + matrix(rnorm(12, sd = 0.05), ncol = 3),
  matrix(rep(c(0, 9, 0), each = 4), ncol = 3, byrow = TRUE) + matrix(rnorm(12, sd = 0.05), ncol = 3),
  matrix(rep(c(0, 0, 9), each = 4), ncol = 3, byrow = TRUE) + matrix(rnorm(12, sd = 0.05), ncol = 3)
)
set.seed(101)
add_kmeans("blobs4-3d", blobs4, k = 4)

line1d <- matrix(c(0.0, 0.1, 0.2, 5.0, 5.1, 5.2, 10.0, 10.1, 10.2), ncol = 1)
add_kmeans("line1d", line1d, k = 3)

payload <- list(
  source = paste0(
    "R ", getRversion(),
    " stats::dist / stats::hclust / stats::cutree / stats::kmeans（base R）"
  ),
  note = paste0(
    "dist 存压缩距离向量（R 的 as.numeric(dist(x)) 顺序）；hclust 存 R merge 编码 + ",
    "height + hclust$order（1-based）；kmeans 只作分离良好数据的分区 / 中心对拍，",
    "R 的 RNG 与 numpy 不同，不逐位对拍初始化。"
  ),
  dist_cases = dist_cases,
  hclust_cases = hclust_cases,
  kmeans_cases = kmeans_cases
)

json <- toJSON(payload, auto_unbox = TRUE, digits = NA, pretty = TRUE, na = "null")
writeLines(json, out_path)
cat(
  "wrote", out_path, "-",
  length(dist_cases), "dist cases,",
  length(hclust_cases), "hclust cases,",
  length(kmeans_cases), "kmeans cases\n"
)
