#!/usr/bin/env Rscript
#
# SIL-1096（批次 6/8）：SRplot 10 例复刻的参考图产线。
#
#   pixi run -e refs Rscript tools/refs/srplot_cases_ref.R            # 全量
#   pixi run -e refs Rscript tools/refs/srplot_cases_ref.R <case> ...  # 单条
#
# 每个 case 与 `docs/cases/<case>/plot.py` 一一对应：同一份内联数据、同一组
# 美学映射与主题参数。改一边必须改另一边。尺寸与 `plot.py` 的 `SIZE` 相同（英寸）。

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
  stop("R 不在 UTF-8 locale 下：用 LC_ALL=C.UTF-8 LANG=C.UTF-8 重跑")
}

repo <- normalizePath(".")
cases_dir <- file.path(repo, "docs", "cases")
only <- commandArgs(trailingOnly = TRUE)

save_case <- function(name, plot, width = 4, height = 3) {
  if (length(only) > 0 && !(name %in% only)) {
    return(invisible(NULL))
  }
  path <- file.path(cases_dir, name, "expected.svg")
  dir.create(dirname(path), recursive = TRUE, showWarnings = FALSE)
  svglite(path, width = width, height = height)
  on.exit(grDevices::dev.off(), add = TRUE)
  print(plot)
  cat(sprintf("wrote %s\n", sub(paste0(repo, "/"), "", path, fixed = TRUE)))
}

# --- 51 gene fold change bar plot -------------------------------------------

fold_genes <- c("miR-1", "miR-2", "miR-3", "miR-4", "miR-5", "miR-6")
fold_fc <- c(3.3, 2.5, 2.3, -2.2, -3.4, -3.8)
fold_dat <- data.frame(
  gene = factor(fold_genes, levels = fold_genes),
  fc = fold_fc,
  direction = factor(ifelse(fold_fc > 0, "up", "down"), levels = c("up", "down"))
)

save_case("srplot-gene-fold-change-bar", {
  ggplot(fold_dat, aes(gene, fc, fill = direction)) +
    geom_col(width = 0.7) +
    geom_hline(yintercept = 0, linewidth = 0.4, colour = "black") +
    scale_fill_manual(values = c(up = "#E64B35", down = "#00A087"), drop = FALSE) +
    scale_y_continuous(limits = c(-4.5, 4.5), expand = c(0, 0)) +
    labs(x = NULL, y = "log2 fold change") +
    theme_bw() +
    theme(
      legend.position = "none",
      axis.text.x = element_text(angle = 45, hjust = 1),
      panel.grid.major.x = element_blank(),
      panel.grid.minor = element_blank()
    )
}, width = 4, height = 3)

# --- 52 Expression connection lines -----------------------------------------

conn_normal <- c(1.2, 2.2, 1.2, 2.2, 2.3, 2.4, 1.8)
conn_cancer <- c(8.5, 9.1, 11.2, 10.2, 14.5, 13.4, 11.5)
conn_dat <- data.frame(
  sample = factor(rep(c("Normal", "Cancer"), each = 7), levels = c("Normal", "Cancer")),
  value = c(conn_normal, conn_cancer),
  rep = factor(rep(paste0("rep", 1:7), 2), levels = paste0("rep", 1:7))
)

save_case("srplot-expression-connection-lines", {
  ggplot(conn_dat, aes(sample, value, group = rep)) +
    geom_line(colour = "grey60", linewidth = 0.5) +
    geom_point(aes(colour = sample, shape = sample), size = 2.4) +
    scale_colour_manual(values = c(Normal = "#4C78A8", Cancer = "#E64B35"), drop = FALSE) +
    scale_shape_manual(values = c(Normal = 15, Cancer = 16), drop = FALSE) +
    scale_y_continuous(limits = c(0, 16), expand = c(0, 0)) +
    labs(x = NULL, y = "Expression of METTL3") +
    theme_classic() +
    theme(legend.position = "none")
}, width = 4, height = 5)

# --- 53 x4 proportional square area chart -----------------------------------

square_dat <- data.frame(
  gene = factor(c("geneA", "geneB", "geneC", "geneD"), levels = c("geneA", "geneB", "geneC", "geneD")),
  total = c(26.6, 33.0, 23.0, 15.0),
  xmin = c(0.1005, 0.52, 0.1130, 0.5850),
  xmax = c(0.4595, 0.92, 0.4470, 0.8550),
  ymin = c(0.5405, 0.52, 0.1130, 0.1450),
  ymax = c(0.8995, 0.92, 0.4470, 0.4150),
  xc = c(0.28, 0.72, 0.28, 0.72),
  yc = c(0.72, 0.72, 0.28, 0.28),
  label = c("geneA 26.6", "geneB 33.0", "geneC 23.0", "geneD 15.0")
)

save_case("srplot-x4-proportional-squares", {
  ggplot(square_dat) +
    geom_rect(aes(xmin = xmin, xmax = xmax, ymin = ymin, ymax = ymax, fill = gene)) +
    geom_text(aes(x = xc, y = yc, label = label), size = 3.4, colour = "white") +
    scale_fill_manual(values = c(
      geneA = "#E64B35", geneB = "#4DBBD5", geneC = "#00A087", geneD = "#3C5488"
    ), drop = FALSE) +
    scale_x_continuous(limits = c(0, 1), expand = c(0, 0)) +
    scale_y_continuous(limits = c(0, 1), expand = c(0, 0)) +
    theme_void() +
    theme(legend.position = "right")
}, width = 4, height = 4)

# --- 54 Dumbbell chart -------------------------------------------------------

dumbbell_genes <- c(
  "BMPER", "SLC26A4", "DDC", "ORM2", "TNNC2", "KCNS1", "ACTN2", "ACTA1",
  "SAA2", "POU2F1", "KRT75", "KRT6B", "KRT6A", "KRT5", "KCNJ15", "RDH16",
  "PGC", "MYOT", "SERPINA3", "SLC6A14", "KRT16", "COL17A1", "AQP9"
)
dumbbell_del <- c(
  1.0163, 2.6423, 2.2358, 2.2358, 2.6423, 2.4390, 7.9268, 8.9431,
  2.6423, 5.2846, 4.2683, 4.2683, 4.2683, 4.2683, 5.4878, 4.2683,
  5.0813, 6.0976, 8.1301, 6.7073, 9.9593, 16.0569, 11.5854
)
dumbbell_amp <- c(
  20.7317, 20.3252, 19.7154, 11.9919, 7.5203, 7.5203, 6.3008, 5.8943,
  5.6911, 5.6911, 5.0813, 5.0813, 5.0813, 5.0813, 4.8780, 4.6748,
  4.2683, 4.0650, 3.2520, 2.8455, 1.6260, 1.6260, 1.2195
)
dumbbell_dat <- data.frame(
  gene = factor(dumbbell_genes, levels = rev(dumbbell_genes)),
  deletion = dumbbell_del,
  amplification = dumbbell_amp
)

dumbbell_long <- data.frame(
  gene = factor(rep(dumbbell_genes, 2), levels = rev(dumbbell_genes)),
  value = c(dumbbell_del, dumbbell_amp),
  series = factor(
    rep(c("Deletion", "Amplification"), each = length(dumbbell_genes)),
    levels = c("Deletion", "Amplification")
  )
)

save_case("srplot-dumbbell-chart", {
  ggplot() +
    geom_segment(
      data = dumbbell_dat,
      aes(y = gene, yend = gene, x = deletion, xend = amplification),
      colour = "grey75", linewidth = 0.7
    ) +
    geom_point(
      data = dumbbell_long,
      aes(x = value, y = gene, colour = series), size = 2.4
    ) +
    scale_colour_manual(
      values = c(Deletion = "#E64B35", Amplification = "#4DBBD5"), drop = FALSE
    ) +
    scale_x_continuous(limits = c(0, 22), expand = c(0, 0)) +
    labs(x = "CNV frequency", y = NULL, colour = NULL) +
    theme_classic() +
    theme(
      legend.position = "right",
      axis.text.y = element_text(size = 8)
    )
}, width = 10, height = 12)

# --- 59 donut chart ----------------------------------------------------------

donut_dat <- data.frame(
  cls = factor(c("A", "T", "C", "G"), levels = c("A", "C", "G", "T")),
  value = c(30, 40, 50, 60)
)

save_case("srplot-donut-chart", {
  ggplot(donut_dat, aes(x = 2, y = value, fill = cls)) +
    geom_col(width = 1) +
    scale_fill_manual(values = c(
      A = "#E64B35", T = "#4DBBD5", C = "#00A087", G = "#3C5488"
    ), drop = FALSE) +
    scale_x_continuous(limits = c(0.5, 2.5), expand = c(0, 0)) +
    coord_polar(theta = "y", start = 0, direction = -1) +
    theme_void() +
    theme(legend.position = "right")
}, width = 4, height = 4)

# --- 55 dual Y bars (population pyramids) -----------------------------------

pyr_ages <- c(
  "0-4", "5-9", "10-14", "15-19", "20-24", "25-29", "30-34", "35-39", "40-44",
  "45-49", "50-54", "55-59", "60-64", "65-69", "70-74", "75-79", "80-84", "85+"
)
pyr_male <- c(
  4.1, 4.3, 4.2, 4.0, 3.9, 3.8, 3.7, 3.6, 3.4, 3.2, 2.9, 2.6, 2.2, 1.8, 1.4, 1.0, 0.6, 0.3
)
pyr_female <- c(
  3.9, 4.1, 4.0, 3.9, 3.8, 3.7, 3.6, 3.5, 3.4, 3.3, 3.1, 2.9, 2.6, 2.3, 1.9, 1.5, 1.1, 0.7
)
pyr_dat <- data.frame(
  age = factor(rep(pyr_ages, 2), levels = pyr_ages),
  sex = factor(rep(c("Men", "Women"), each = length(pyr_ages)), levels = c("Men", "Women")),
  pop = c(pyr_male, -pyr_female)
)

save_case("srplot-population-pyramid", {
  ggplot(pyr_dat, aes(age, pop, fill = sex)) +
    geom_col(width = 0.8) +
    coord_flip() +
    scale_fill_manual(values = c(Men = "#4DBBD5", Women = "#E64B35"), drop = FALSE) +
    scale_y_continuous(
      breaks = c(-4, -2, 0, 2, 4),
      labels = c("4", "2", "0", "2", "4"),
      limits = c(-5, 5),
      expand = c(0, 0)
    ) +
    labs(x = "Age", y = "Population in millions", fill = NULL) +
    theme_classic() +
    theme(legend.position = "top")
}, width = 6, height = 7)

# --- 56 Stack bars with fill ------------------------------------------------

stack_segs <- c("5UTR", "StartC", "CDS", "StopC", "3UTR")
stack_cols <- c(
  "5UTR" = "#E64B35", "StartC" = "#4DBBD5", "CDS" = "#00A087",
  "StopC" = "#3C5488", "3UTR" = "#F39B7F"
)
stack_rect <- data.frame(
  seg = factor(c(
    "5UTR", "StartC", "CDS", "StopC", "3UTR", "5UTR", "StartC", "CDS", "StopC", "3UTR",
    "5UTR", "StartC", "CDS", "StopC", "3UTR", "5UTR", "StartC", "CDS", "StopC", "3UTR",
    "5UTR", "StartC", "CDS", "StopC", "3UTR"
  ), levels = stack_segs),
  xmin = c(
    0.7, 0.7, 0.7, 0.7, 0.7, 1.7, 1.7, 1.7, 1.7, 1.7, 2.7, 2.7, 2.7, 2.7, 2.7,
    3.7, 3.7, 3.7, 3.7, 3.7, 4.7, 4.7, 4.7, 4.7, 4.7
  ),
  xmax = c(
    1.3, 1.3, 1.3, 1.3, 1.3, 2.3, 2.3, 2.3, 2.3, 2.3, 3.3, 3.3, 3.3, 3.3, 3.3,
    4.3, 4.3, 4.3, 4.3, 4.3, 5.3, 5.3, 5.3, 5.3, 5.3
  ),
  ymin = c(
    0, 1.7, 18.1, 49.8, 64.9, 0, 2, 18.9, 44.8, 60.7, 0, 1.7, 17.5, 51.4, 66.9,
    0, 1.8, 17.7, 51.2, 67.6, 0, 2, 18.1, 52.2, 68.6
  ),
  ymax = c(
    1.7, 18.1, 49.8, 64.9, 100.1, 2, 18.9, 44.8, 60.7, 100, 1.7, 17.5, 51.4, 66.9, 100,
    1.8, 17.7, 51.2, 67.6, 100, 2, 18.1, 52.2, 68.6, 100
  )
)
stack_links <- data.frame(
  seg = factor(c(
    "5UTR", "StartC", "CDS", "StopC", "3UTR", "5UTR", "StartC", "CDS", "StopC", "3UTR",
    "5UTR", "StartC", "CDS", "StopC", "3UTR", "5UTR", "StartC", "CDS", "StopC", "3UTR"
  ), levels = stack_segs),
  x = c(
    1.3, 1.3, 1.3, 1.3, 1.3, 2.3, 2.3, 2.3, 2.3, 2.3, 3.3, 3.3, 3.3, 3.3, 3.3,
    4.3, 4.3, 4.3, 4.3, 4.3
  ),
  xend = c(
    1.7, 1.7, 1.7, 1.7, 1.7, 2.7, 2.7, 2.7, 2.7, 2.7, 3.7, 3.7, 3.7, 3.7, 3.7,
    4.7, 4.7, 4.7, 4.7, 4.7
  ),
  y = c(
    1.7, 18.1, 49.8, 64.9, 100.1, 2, 18.9, 44.8, 60.7, 100, 1.7, 17.5, 51.4, 66.9, 100,
    1.8, 17.7, 51.2, 67.6, 100
  ),
  yend = c(
    2, 18.9, 44.8, 60.7, 100, 1.7, 17.5, 51.4, 66.9, 100, 1.8, 17.7, 51.2, 67.6, 100,
    2, 18.1, 52.2, 68.6, 100
  )
)

save_case("srplot-stack-bars-with-fill", {
  ggplot() +
    geom_rect(
      data = stack_rect,
      aes(xmin = xmin, xmax = xmax, ymin = ymin, ymax = ymax, fill = seg),
      colour = NA
    ) +
    geom_segment(
      data = stack_links,
      aes(x = x, xend = xend, y = y, yend = yend, colour = seg), linewidth = 0.5
    ) +
    scale_fill_manual(values = stack_cols, drop = FALSE) +
    scale_colour_manual(values = stack_cols, drop = FALSE) +
    scale_x_continuous(
      breaks = 1:5, labels = c("S1", "S2", "S3", "S4", "S5"),
      limits = c(0.4, 5.6), expand = c(0, 0)
    ) +
    scale_y_continuous(limits = c(0, 102), expand = c(0, 0)) +
    labs(x = "Samples", y = "Percentage", fill = NULL, colour = NULL) +
    theme_classic() +
    theme(legend.position = "right")
}, width = 7, height = 7)

# --- 57 multi-group scatter plots with regressions --------------------------

multi_x <- 1:10
multi_y <- c(240, 260, 270, 230, 200, 190, 150, 120, 100, 80)
multi_dat <- data.frame(
  x = multi_x,
  y = multi_y,
  group = factor(rep(c("g1", "g2"), c(4, 6)), levels = c("g1", "g2"))
)

save_case("srplot-multi-group-scatter", {
  ggplot(multi_dat, aes(x, y, colour = group, shape = group)) +
    geom_point(size = 2.4) +
    geom_smooth(method = "lm", formula = y ~ x, se = FALSE, linewidth = 0.7) +
    scale_colour_manual(values = c(g1 = "#E64B35", g2 = "#4DBBD5"), drop = FALSE) +
    scale_shape_manual(values = c(g1 = 16, g2 = 17), drop = FALSE) +
    scale_x_continuous(limits = c(0, 11), expand = c(0, 0)) +
    labs(x = "X", y = "Y", colour = NULL, shape = NULL) +
    theme_classic() +
    theme(legend.position = "top")
}, width = 4, height = 4)

# --- 58 Scatter plot with fold change lines ---------------------------------

fc_n <- 12500L
fc_i <- 0:(fc_n - 1)
fc_u <- ((fc_i * 2654435761) %% 1000003) / 1000003
fc_v <- ((fc_i * 40503 + 12345) %% 65521) / 65521
fc_x <- 0.5 + 9 * fc_u
fc_y <- fc_x + (fc_v - 0.55) * 6
fc_dat <- data.frame(
  x = fc_x,
  y = fc_y,
  grp = factor(
    ifelse(fc_y > fc_x + 1, "Up regulated",
      ifelse(fc_y < fc_x - 1, "Down regulated", "Not changed")
    ),
    levels = c("Up regulated", "Not changed", "Down regulated")
  )
)

save_case("srplot-scatter-fold-change-lines", {
  ggplot(fc_dat, aes(x, y, colour = grp)) +
    geom_point(shape = 15, size = 1.2, alpha = 0.55) +
    geom_abline(slope = 1, intercept = 1, colour = "#E64B35", linewidth = 0.6) +
    geom_abline(slope = 1, intercept = -1, colour = "#00A087", linewidth = 0.6) +
    scale_colour_manual(
      values = c(
        "Up regulated" = "#E64B35", "Not changed" = "#B0B0B0",
        "Down regulated" = "#00A087"
      ), drop = FALSE
    ) +
    scale_x_continuous(limits = c(0.5, 9.5), expand = c(0, 0)) +
    scale_y_continuous(limits = c(-4, 13), expand = c(0, 0)) +
    labs(x = "Control", y = "Treat", colour = NULL) +
    theme_classic() +
    theme(legend.position = "top")
}, width = 4, height = 4)

# --- 60 Scatter plot --------------------------------------------------------

scatter_dat <- data.frame(
  gene = c(
    "DAP3", "RHBG", "KHDC4", "ATP1A4", "NES", "BCAN", "CRP", "ARHGEF11", "RAB25", "HAPLN2"
  ),
  y = c(240, 260, 270, 230, 200, 190, 150, 120, 100, 80),
  x = 1:10
)

save_case("srplot-scatter-plot", {
  ggplot(scatter_dat, aes(x, y)) +
    geom_point(shape = 21, size = 2.8, fill = "#4C78A8", colour = "black", stroke = 0.6) +
    geom_smooth(method = "lm", formula = y ~ x, se = FALSE, colour = "#E64B35", linewidth = 0.7) +
    scale_x_continuous(limits = c(0, 11), expand = c(0, 0)) +
    scale_y_continuous(limits = c(60, 290), expand = c(0, 0)) +
    labs(x = "X", y = "Y") +
    theme_classic()
}, width = 4, height = 4)
