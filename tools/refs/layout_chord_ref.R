#!/usr/bin/env Rscript
# SIL-1240 · B3-CHORD 的 T2 参考（circlize 0.4.18）
#
#   pixi run examples:sil1209:chord-data      # 先从示例导出 row-027/028/034/036.csv
#   pixi run -e refs-ext-geom-circlize refs:ext-geom:chord
#
# 输入：`.pixi/sil1209-data/row-<行号>.csv`（`examples/sil1209/layout_chord.py`
# 的 `--emit-data` 导出，与示例的矩阵 / 边表逐值相同）。R 侧用**全矩阵**跑
# `chordDiagram()`——行 27 的 R 页面先 `subset(m > quantile(m, 0.6))` 再画，扇区
# 会跟着缩小；本仓库的 `reduce` 口径是「扇区不变、丢掉的流量留空档」，所以
# T2 只比两件与 reduce 无关的量：
#
#   1. 扇区起止角（扇区大小 ∝ 行和 + 列和，与 reduce 无关）；
#   2. 每条流量的角宽（= value / 扇区总流量 × 扇区角跨度，两侧同式）。
#
# 流量在圆上的**起止位置**不可比（R 页面先 subset，弧位是连续铺的；我们是留空档
# 的），所以不写进参考。ribbon 形状按 `docs/notes/layout.md` §15.3 走 T3 视觉
# 签收，不在本脚本范围。
#
# 产物（入库，给 `pixi run examples:sil1209:b3-refs` 读）：
#
#   examples/sil1209/refs/chord-<行号>-sectors-r.csv
#   examples/sil1209/refs/chord-<行号>-links-r.csv
#
# 口径钉死：circlize 0.4.18、`start.degree = 90`、`clock.wise = TRUE`，
# `gap.degree` 与示例逐例同值（27: 4 / 28: 1 / 34: 2 / 36: 2）。

suppressPackageStartupMessages({
  library(circlize)
})

args <- commandArgs(trailingOnly = TRUE)
if (length(args) < 2) {
  stop("用法：Rscript tools/refs/layout_chord_ref.R <data-dir> <out-dir>")
}
data_dir <- args[1]
out_dir <- args[2]
dir.create(out_dir, recursive = TRUE, showWarnings = FALSE)

version <- as.character(packageVersion("circlize"))
if (!startsWith(version, "0.4.18")) {
  stop(sprintf("circlize 必须钉在 0.4.18（示例的移植基准），当前是 %s", version))
}

# 与 layout_chord.py 的 `_mini_chord()` 同参数（gap 2 / start 90）。
MINI_GAP <- 2.0

read_flows <- function(path) {
  read.csv(path, stringsAsFactors = FALSE)
}

build_matrix <- function(flows) {
  source_names <- unique(as.character(flows$source))
  target_names <- unique(as.character(flows$target))
  matrix <- matrix(
    0,
    nrow = length(source_names), ncol = length(target_names),
    dimnames = list(source_names, target_names)
  )
  for (index in seq_len(nrow(flows))) {
    source <- as.character(flows$source[index])
    target <- as.character(flows$target[index])
    matrix[source, target] <- matrix[source, target] + as.numeric(flows$value[index])
  }
  matrix
}

#: circlize 的扇区顺序：行名在前，只在列里出现的名字按列序追加——与
#: `chord_layout()` 的 `union(row_names, col_names)` 同一口径。
sector_order <- function(matrix) {
  rows <- rownames(matrix)
  cols <- colnames(matrix)
  c(rows, cols[!(cols %in% rows)])
}

run_case <- function(matrix, gap, label) {
  circos.clear()
  circos.par(start.degree = 90, gap.degree = gap, clock.wise = TRUE)
  # 不落在磁盘上的画布：只要坐标与角度，不需要图。
  pdf(NULL)
  on.exit({
    dev.off()
    circos.clear()
  }, add = TRUE)
  # 非方阵（行 28）的 circlize 默认是 `big.gap = 10`（行组与列组之间）+ 
  # `small.gap = 1`（组内）；本仓库的 `chord_layout()` 只有均匀的
  # `gap_degree`，所以 R 侧显式把两者都设成示例的 gap，才是同一口径。
  # 源站页面用默认 10/1，这一层版式差异写在 `docs/notes/layout.md` §15.3。
  links <- chordDiagram(
    matrix,
    annotationTrack = "grid", preAllocateTracks = 1,
    small.gap = gap, big.gap = gap
  )

  sectors <- sector_order(matrix)
  sector_rows <- do.call(rbind, lapply(sectors, function(name) {
    start <- get.cell.meta.data("cell.start.degree", sector.index = name, track.index = 1)
    end <- get.cell.meta.data("cell.end.degree", sector.index = name, track.index = 1)
    xlim <- get.cell.meta.data("cell.xlim", sector.index = name, track.index = 1)
    data.frame(
      panel = label,
      sector = name,
      start_deg = start,
      end_deg = end,
      span_deg = start - end,
      xmax = xlim[2] - xlim[1],
      stringsAsFactors = FALSE
    )
  }))

  # 非方阵（行 28）的 circlize 会把整个环再转一个小角度：20×5 实测 +3.25°，
  # 随 `nr - nc` 线性变化（`0.25 * (nr - nc) - 0.5`）。全局旋转不改变版式，
  # 但会让起止角整体错位，所以把首扇区归一化回 `start.degree`（90°）再写参考。
  # 这是「同一张图转了个角度」，不是布局差异，记在 §15.3。
  shift <- sector_rows$start_deg[1] - 90
  sector_rows$start_deg <- sector_rows$start_deg - shift
  sector_rows$end_deg <- sector_rows$end_deg - shift

  # 扇区角跨度按 R 的 `cell.start/end.degree` 算；流量角宽按 chordDiagram 返回的
  # `value1` / `value2` 与同扇区的 `xmax` 折算成度：R 的 xlim 就是
  # 行和 + 列和，所以 value / xmax × span 与扇形上的实际弧长等价。
  span_of <- stats::setNames(sector_rows$span_deg, sector_rows$sector)
  xmax_of <- stats::setNames(sector_rows$xmax, sector_rows$sector)
  keep <- links$value1 > 0
  link_rows <- data.frame(
    panel = label,
    source = as.character(links$rn[keep]),
    target = as.character(links$cn[keep]),
    value = as.numeric(links$value1[keep]),
    width_source_deg = as.numeric(links$value1[keep]) /
      xmax_of[as.character(links$rn[keep])] * span_of[as.character(links$rn[keep])],
    width_target_deg = as.numeric(links$value2[keep]) /
      xmax_of[as.character(links$cn[keep])] * span_of[as.character(links$cn[keep])],
    stringsAsFactors = FALSE
  )
  list(sectors = sector_rows, links = link_rows)
}

write_case <- function(row_number, result) {
  utils::write.csv(
    result$sectors,
    file.path(out_dir, sprintf("chord-%03d-sectors-r.csv", row_number)),
    row.names = FALSE
  )
  utils::write.csv(
    result$links,
    file.path(out_dir, sprintf("chord-%03d-links-r.csv", row_number)),
    row.names = FALSE
  )
  cat(sprintf(
    "row %d: %d sectors, %d links -> %s\n",
    row_number, nrow(result$sectors), nrow(result$links), out_dir
  ))
}

# --- 行 27：6 国移民矩阵（gap 4）------------------------------------------
flows <- read_flows(file.path(data_dir, "row-027.csv"))
write_case(27, run_case(build_matrix(flows), 4.0, "27"))

# --- 行 28：20 起点 × 5 终点（gap 1）--------------------------------------
flows <- read_flows(file.path(data_dir, "row-028.csv"))
write_case(28, run_case(build_matrix(flows), 1.0, "28"))

# --- 行 34：3×3 九宫格（每格 8×8，gap 2）----------------------------------
flows <- read_flows(file.path(data_dir, "row-034.csv"))
panels <- sort(unique(as.integer(flows$panel)))
sectors <- list()
links <- list()
for (panel in panels) {
  result <- run_case(
    build_matrix(flows[flows$panel == panel, , drop = FALSE]),
    MINI_GAP,
    as.character(panel)
  )
  sectors[[length(sectors) + 1]] <- result$sectors
  links[[length(links) + 1]] <- result$links
}
write_case(34, list(sectors = do.call(rbind, sectors), links = do.call(rbind, links)))

# --- 行 36：4×4 发色矩阵（gap 2）------------------------------------------
flows <- read_flows(file.path(data_dir, "row-036.csv"))
write_case(36, run_case(build_matrix(flows), 2.0, "36"))

writeLines(
  sprintf(
    '{"package": "circlize", "version": "%s", "r": "%s"}',
    version, as.character(getRversion())
  ),
  file.path(out_dir, "chord-versions.json")
)
cat(sprintf("circlize %s / R %s\n", version, getRversion()))
