#!/usr/bin/env Rscript
#
# 生成聚类热图夹具（SIL-1220 · B2-HEATMAP）：
#
#   pixi run -e refs refs:heatmap
#
# 本夹具守两件事，都是 pheatmap 的行/列顺序与切分口径：
#
#   1. `cutree` 的 k / h 两种切分——簇号按**原始观测号**扫描编号（R
#      `hclust-utils.c` 的 `for(l = 1; l <= n; ...)`），h 的换算按
#      `k = n − #{height ≤ h}`（高度恰好等于 h 的合并算进低的一侧；R 4.5.3
#      没有 R-devel 那个 `+1e-8`）；
#   2. `pheatmap::find_gaps()` 的缝隙位置——`cutree(tree, k)[tree$order]`
#      相邻两格簇号变化处（1-based）。
#
# 只依赖 base R（stats::hclust / stats::cutree），不装 pheatmap：
# `refs-ext` 环境在本仓尚未解出，pheatmap 自己的 PNG 参考（T2 的 2% / 1%）
# 等它落地后补，本夹具是 T3 兜底里的「权威切分参考」。
#
# `digits = NA` = 按 double 的最短往返精度输出，避免 R 侧打印截断把 h 的
# 边界（高度恰好等于 h 的那一层）吃掉。

suppressPackageStartupMessages(library(jsonlite))

invisible(pdf(NULL))

out_path <- "tests/fixtures/heatmap_cutree.json"

# pheatmap::find_gaps() 的逐字翻译（pheatmap 1.0.12）。
find_gaps <- function(tree, k) {
  v <- cutree(tree, k)[tree$order]
  which((v[-1] - v[-length(v)]) != 0)
}

# h 采样：0、每个高度本身、高度中点、以及在并列高度上 ±1e-9 / ±1e-7 的探针。
height_probes <- function(heights) {
  heights <- sort(unique(as.numeric(heights)))
  probes <- c(0, heights, max(heights) * 1.5)
  mids <- (heights[-1] + heights[-length(heights)]) / 2
  probes <- c(probes, mids)
  if (length(heights) > 0) {
    probes <- c(probes, heights - 1e-9, heights - 1e-7)
  }
  sort(unique(probes))
}

cases <- list()

add_case <- function(name, mat, method = "complete", note = "") {
  tr <- hclust(dist(mat), method = method)
  n <- nrow(mat)
  ks <- seq_len(n)
  hs <- height_probes(tr$height)
  cases[[length(cases) + 1]] <<- list(
    name = name,
    note = note,
    n = n,
    method = method,
    matrix = mat,
    merge = tr$merge,
    height = tr$height,
    order = as.integer(tr$order),
    k = ks,
    cutree_k = lapply(ks, function(k) as.integer(cutree(tr, k))),
    gaps_k = lapply(ks, function(k) as.integer(find_gaps(tr, k))),
    h = hs,
    cutree_h = lapply(hs, function(h) as.integer(cutree(tr, h = h)))
  )
  cat("case", name, "- n =", n, "k =", length(ks), "h =", length(hs), "\n")
}

set.seed(1220)

# 1. pheatmap 文档里的经典结构：两个块 + 背景噪声，n = 8。
block <- matrix(rnorm(8 * 5), nrow = 8)
block[1:4, 1:3] <- block[1:4, 1:3] + 2.5
block[5:8, 4:5] <- block[5:8, 4:5] - 1.8
rownames(block) <- paste0("Gene", 1:8)
colnames(block) <- paste0("S", 1:5)
add_case("block-8x5", block, note = "块结构 + 噪声；pheatmap(test) 的形状")

# 2. 整数格点：距离大量并列，守并列高度下的 cutree / 缝隙。
grid <- as.matrix(expand.grid(x = c(0, 1, 2), y = c(0, 1, 2)))
grid <- rbind(grid, grid)
grid <- grid + matrix(rep(0, nrow(grid) * 2), nrow = nrow(grid))
add_case("grid-ties", grid, note = "整数格点，并列距离")

# 3. 足够小、可以手核：n = 4。
small <- matrix(
  c(
    1.0, 2.0, 3.0,
    1.1, 2.1, 3.1,
    5.0, 5.5, 6.0,
    5.2, 5.4, 6.1
  ),
  nrow = 4, byrow = TRUE
)
add_case("small-4x3", small, note = "n = 4，手可核的簇号")

# 4. 列方向（pheatmap 的 cluster_cols 就是 hclust(dist(t(mat)))）。
add_case(
  "block-cols",
  t(block),
  note = "转置矩阵 = pheatmap 的列聚类"
)

# 5. ward.D2：高度尺度不同，守 h 换算不依赖方法。
add_case("block-ward", block, method = "ward.D2", note = "ward.D2 高度尺度")

payload <- list(
  source = paste0("R ", getRversion(), " stats::hclust + stats::cutree（base R）"),
  note = paste0(
    "cutree 的簇号按原始观测号编号；gaps 是 pheatmap::find_gaps() 的逐字实现。",
    "refs-ext / r-pheatmap 尚未解出，pheatmap 自身 PNG 参考未生成。"
  ),
  cases = cases
)

json <- toJSON(payload, auto_unbox = TRUE, digits = NA, pretty = TRUE)
writeLines(json, out_path)
cat("wrote", out_path, "-", length(cases), "cases\n")
