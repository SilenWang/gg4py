#!/usr/bin/env Rscript
#
# SIL-1431 · stage 8：复杂热图的 R ComplexHeatmap 参考产物（几何夹具 + PNG）。
#
#   pixi run -e refs-ext-heatmap refs:ext-heatmap
#
# 环境：R 4.5.3 + ComplexHeatmap 2.26.1（bioconda）+ svglite 2.3.0；与 refs /
# refs-ext-layout 同一 r-base 4.5.* pin。产物入库：
#
#   tests/fixtures/complexheatmap_parity.json   几何 / 顺序 / 切片夹具
#   examples/heatmap/refs/<case>.png            R 参考图（裁到内容包围盒）
#
# 同源输入矩阵与参数原样写进 JSON，Python 侧 `tools/refs/heatmap_parity.py`
# 用同一份矩阵 / 参数跑 gg4py；参考图不重新生成也能在 CI 里复算（不装 R）。
#
# 画布：先在足够大的 png 上 draw，再按非白包围盒裁到内容大小；这样页面偏移 /
# ComplexHeatmap 自动居中不会进入像素对拍口径。几何则按各 viewport 的本地单位
# 记录（pt），与页面居中无关。

suppressPackageStartupMessages({
  library(ComplexHeatmap)
  library(grid)
  library(jsonlite)
  library(png)
})

options(stringsAsFactors = FALSE)
out_dir <- "examples/heatmap/refs"
dir.create(out_dir, showWarnings = FALSE, recursive = TRUE)
fixture_path <- "tests/fixtures/complexheatmap_parity.json"

# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------

mat_rows <- function(m) {
  lapply(seq_len(nrow(m)), function(i) {
    row <- m[i, ]
    if (is.character(row)) unname(as.character(row)) else unname(as.numeric(row))
  })
}

as_order <- function(value) {
  if (is.list(value)) {
    out <- lapply(value, function(item) as.integer(item))
    names(out) <- names(value)
    out
  } else {
    as.integer(value)
  }
}

# 读取非白包围盒并裁图（保留 RGB/RGBA，按原始像素写回）。
crop_png <- function(path) {
  img <- readPNG(path)
  if (length(dim(img)) == 2) {
    rgb <- img
    slice <- function(r0, r1, c0, c1) img[r0:r1, c0:c1, drop = FALSE]
  } else {
    rgb <- img[, , seq_len(min(3, dim(img)[3])), drop = FALSE]
    slice <- function(r0, r1, c0, c1) {
      img[r0:r1, c0:c1, , drop = FALSE]
    }
  }
  mask <- apply(rgb, c(1, 2), function(px) any(px < 0.999))
  rows <- which(apply(mask, 1, any))
  cols <- which(apply(mask, 2, any))
  if (length(rows) == 0 || length(cols) == 0) {
    return(invisible(list(x0 = 0, y0 = 0, x1 = 0, y1 = 0, width = 0, height = 0)))
  }
  r0 <- min(rows); r1 <- max(rows); c0 <- min(cols); c1 <- max(cols)
  # png::readPNG 的行从上到下；裁完直接写回。
  writePNG(slice(r0, r1, c0, c1), path)
  invisible(list(x0 = c0 - 1, y0 = r0 - 1, x1 = c1 - 1, y1 = r1 - 1,
                 width = c1 - c0 + 1, height = r1 - r0 + 1))
}

grid_listing <- function() {
  listing <- grid.ls(viewports = TRUE, grobs = TRUE, print = FALSE)
  data.frame(
    name = listing$name,
    type = listing$type,
    vpPath = listing$vpPath,
    stringsAsFactors = FALSE
  )
}

hex_colours <- function(fill) {
  if (is.null(fill)) return(character())
  out <- as.character(fill)
  out[is.na(out)] <- NA_character_
  out
}

# 记录一个 viewport 内的矩形 / 点 / 线段 grob（本地 pt 坐标）。
extract_viewport <- function(vp_name, listing) {
  idx <- which(
    listing$type == "grobListing" &
      grepl(paste0("::", vp_name, "(::|$)"), listing$vpPath)
  )
  seekViewport(vp_name)
  on.exit(upViewport(0), add = TRUE)
  w <- convertWidth(unit(1, "npc"), "pt", valueOnly = TRUE)
  h <- convertHeight(unit(1, "npc"), "pt", valueOnly = TRUE)
  grobs <- list()
  for (i in idx) {
    nm <- listing$name[i]
    g <- try(grid.get(nm), silent = TRUE)
    if (inherits(g, "try-error")) next
    cls <- class(g)[1]
    if (cls == "rect") {
      x <- convertX(g$x, "pt", valueOnly = TRUE)
      y <- convertY(g$y, "pt", valueOnly = TRUE)
      gw <- convertWidth(g$width, "pt", valueOnly = TRUE)
      gh <- convertHeight(g$height, "pt", valueOnly = TRUE)
      n <- max(length(x), length(y), length(gw), length(gh))
      grobs[[length(grobs) + 1L]] <- list(
        name = nm,
        class = "rect",
        n = n,
        x = as.vector(x),
        y = as.vector(y),
        width = as.vector(gw),
        height = as.vector(gh),
        fill = hex_colours(g$gp$fill),
        col = hex_colours(g$gp$col)
      )
    } else if (cls == "points") {
      x <- convertX(g$x, "pt", valueOnly = TRUE)
      y <- convertY(g$y, "pt", valueOnly = TRUE)
      grobs[[length(grobs) + 1L]] <- list(
        name = nm,
        class = "points",
        n = max(length(x), length(y)),
        x = as.vector(x),
        y = as.vector(y),
        pch = as.vector(g$pch),
        size = as.vector(g$size),
        col = hex_colours(g$gp$col)
      )
    } else if (cls == "segments") {
      x0 <- convertX(g$x0, "pt", valueOnly = TRUE)
      y0 <- convertY(g$y0, "pt", valueOnly = TRUE)
      x1 <- convertX(g$x1, "pt", valueOnly = TRUE)
      y1 <- convertY(g$y1, "pt", valueOnly = TRUE)
      grobs[[length(grobs) + 1L]] <- list(
        name = nm,
        class = "segments",
        n = max(length(x0), length(x1), length(y0), length(y1)),
        x0 = as.vector(x0), y0 = as.vector(y0),
        x1 = as.vector(x1), y1 = as.vector(y1),
        col = hex_colours(g$gp$col)
      )
    }
  }
  list(name = vp_name, width = w, height = h, grobs = grobs)
}

collect_geometry <- function() {
  listing <- grid_listing()
  vps <- listing$name[listing$type == "vpListing"]
  body_names <- vps[grepl("heatmap_body", vps)]
  anno_names <- vps[grepl("^annotation_", vps)]
  bodies <- lapply(body_names, function(nm) extract_viewport(nm, listing))
  annos <- lapply(anno_names, function(nm) extract_viewport(nm, listing))
  list(bodies = bodies, annotations = annos)
}

# 画到临时大画布 → 记录几何 → 裁图 → 返回参考图相对路径 + 内容像素尺寸。
render_case <- function(name, build, canvas = c(5, 6), meta = list()) {
  tmp <- tempfile(fileext = ".png")
  open_device <- function(path) {
    png(path, width = canvas[1], height = canvas[2], units = "in", res = 72,
        bg = "white", type = "cairo")
  }
  open_device(tmp)
  drawn <- build()
  geometry <- collect_geometry()
  dev.off()

  out_path <- file.path(out_dir, paste0(name, ".png"))
  open_device(out_path)
  build()
  dev.off()

  cropped <- crop_png(out_path)
  payload <- c(
    list(name = name, image = out_path,
         image_width = cropped$width, image_height = cropped$height),
    meta,
    list(
      row_order = if (!is.null(drawn$row_order)) drawn$row_order else NULL,
      column_order = if (!is.null(drawn$column_order)) drawn$column_order else NULL,
      geometry = geometry
    )
  )
  payload
}

# ---------------------------------------------------------------------------
# 数据（与 Python 对拍脚本共享；写入夹具后按 JSON 原样重放）
# ---------------------------------------------------------------------------

CONTINUOUS <- matrix(
  c(1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12),
  nrow = 4, byrow = TRUE
)
CONTINUOUS_ANCHORS <- c(1, 6, 12)
CONTINUOUS_COLOURS <- c("#2166AC", "#F7F7F7", "#B2182B")

DISCRETE <- matrix(
  c("a", "b", "c", "d",
    "b", "a", NA, "d",
    "c", "d", "a", "b",
    "d", "c", "b", "a"),
  nrow = 4, byrow = TRUE
)
DISCRETE_COLOURS <- c(a = "#1B9E77", b = "#D95F02", c = "#7570B3", d = "#E7298A")
NA_COLOUR <- "#DDDDDD"

set.seed(1431)
CLUSTER_MATRIX <- matrix(round(rnorm(8 * 5), 4), nrow = 8)
# 让行列都有可辨识的块结构（不依赖 RNG 的实现细节；同源矩阵写进 JSON）。
CLUSTER_MATRIX[1:4, 1:3] <- CLUSTER_MATRIX[1:4, 1:3] + 2.5
CLUSTER_MATRIX[5:8, 4:5] <- CLUSTER_MATRIX[5:8, 4:5] - 1.8

SPLIT_MATRIX <- matrix(round(sin(seq_len(16) * 0.7) * 3 + seq_len(16) * 0.2, 4),
                       nrow = 4, byrow = TRUE)
SPLIT_GROUPS <- c("A", "A", "B", "B")

ANNOT_MATRIX <- matrix(
  c(1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16),
  nrow = 4, byrow = TRUE
)

LIST_MATRIX_1 <- matrix(c(1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12), nrow = 4, byrow = TRUE)
LIST_MATRIX_2 <- matrix(c(12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1), nrow = 4, byrow = TRUE)

# ---------------------------------------------------------------------------
# 参考图与夹具
# ---------------------------------------------------------------------------

cases <- list()

# 1. 连续色标、无聚类 / 无标签 / 无图例：整张参考图就是热图本体。
cases$body_continuous <- render_case(
  "body-continuous",
  function() {
    ht <- Heatmap(
      CONTINUOUS,
      name = "value",
      col = circlize::colorRamp2(CONTINUOUS_ANCHORS, CONTINUOUS_COLOURS, space = "LAB"),
      cluster_rows = FALSE, cluster_columns = FALSE,
      show_row_names = FALSE, show_column_names = FALSE,
      show_heatmap_legend = FALSE, rect_gp = gpar(col = NA),
      width = unit(60, "pt"), height = unit(80, "pt")
    )
    ht <- draw(ht, padding = unit(c(0, 0, 0, 0), "pt"))
    list(row_order = as_order(row_order(ht)), column_order = as_order(column_order(ht)))
  },
  meta = list(
    kind = "body",
    matrix = mat_rows(CONTINUOUS),
    anchors = CONTINUOUS_ANCHORS,
    colours = CONTINUOUS_COLOURS,
    space = "LAB",
    width_pt = 60, height_pt = 80
  )
)

# 2. 离散色标 + NA。
cases$body_discrete_na <- render_case(
  "body-discrete-na",
  function() {
    ht <- Heatmap(
      DISCRETE,
      name = "class",
      col = DISCRETE_COLOURS,
      na_col = NA_COLOUR,
      cluster_rows = FALSE, cluster_columns = FALSE,
      show_row_names = FALSE, show_column_names = FALSE,
      show_heatmap_legend = FALSE, rect_gp = gpar(col = NA),
      width = unit(80, "pt"), height = unit(80, "pt")
    )
    ht <- draw(ht, padding = unit(c(0, 0, 0, 0), "pt"))
    list(row_order = as_order(row_order(ht)), column_order = as_order(column_order(ht)))
  },
  meta = list(
    kind = "body",
    matrix = mat_rows(DISCRETE),
    colours = as.list(DISCRETE_COLOURS),
    na_colour = NA_COLOUR,
    width_pt = 80, height_pt = 80
  )
)

# 3. 默认聚类（euclidean + complete）：R 叶序与本体格颜色。
cases$cluster_default <- render_case(
  "cluster-default",
  function() {
    ht <- Heatmap(
      CLUSTER_MATRIX,
      name = "value",
      col = circlize::colorRamp2(CONTINUOUS_ANCHORS, CONTINUOUS_COLOURS, space = "LAB"),
      show_row_names = FALSE, show_column_names = FALSE,
      show_row_dend = FALSE, show_column_dend = FALSE,
      row_dend_reorder = FALSE, column_dend_reorder = FALSE,
      show_heatmap_legend = FALSE, rect_gp = gpar(col = NA),
      width = unit(80, "pt"), height = unit(80, "pt")
    )
    ht <- draw(ht, padding = unit(c(0, 0, 0, 0), "pt"))
    list(row_order = as_order(row_order(ht)), column_order = as_order(column_order(ht)))
  },
  meta = list(
    kind = "cluster",
    matrix = mat_rows(CLUSTER_MATRIX),
    anchors = CONTINUOUS_ANCHORS,
    colours = CONTINUOUS_COLOURS,
    space = "LAB",
    width_pt = 80, height_pt = 80
  )
)

# 4. 行切分 + gap（无树，分组用 factor 给）。
cases$split_gap <- render_case(
  "split-gap",
  function() {
    ht <- Heatmap(
      SPLIT_MATRIX,
      name = "value",
      col = circlize::colorRamp2(CONTINUOUS_ANCHORS, CONTINUOUS_COLOURS, space = "LAB"),
      cluster_rows = FALSE, cluster_columns = FALSE,
      row_split = SPLIT_GROUPS,
      row_gap = unit(4, "pt"),
      row_title = rep("", 2),
      show_row_names = FALSE, show_column_names = FALSE,
      show_heatmap_legend = FALSE, rect_gp = gpar(col = NA),
      width = unit(80, "pt"), height = unit(80, "pt")
    )
    ht <- draw(ht, padding = unit(c(0, 0, 0, 0), "pt"))
    list(row_order = as_order(row_order(ht)), column_order = as_order(column_order(ht)))
  },
  meta = list(
    kind = "split",
    matrix = mat_rows(SPLIT_MATRIX),
    anchors = CONTINUOUS_ANCHORS,
    colours = CONTINUOUS_COLOURS,
    space = "LAB",
    width_pt = 80, height_pt = 80,
    row_split = SPLIT_GROUPS,
    gap_pt = 4
  )
)

# 4b. 4x4 连续 / 离散 80x80 本体（注释 / 装饰案例的像素对拍基准）。
cases$body_grid_4x4 <- render_case(
  "body-grid-4x4",
  function() {
    ht <- Heatmap(
      ANNOT_MATRIX,
      name = "value",
      col = circlize::colorRamp2(CONTINUOUS_ANCHORS, CONTINUOUS_COLOURS, space = "LAB"),
      cluster_rows = FALSE, cluster_columns = FALSE,
      show_row_names = FALSE, show_column_names = FALSE,
      show_heatmap_legend = FALSE, rect_gp = gpar(col = NA),
      width = unit(80, "pt"), height = unit(80, "pt")
    )
    ht <- draw(ht, padding = unit(c(0, 0, 0, 0), "pt"))
    list(row_order = as_order(row_order(ht)), column_order = as_order(column_order(ht)))
  },
  meta = list(
    kind = "body",
    matrix = mat_rows(ANNOT_MATRIX),
    anchors = CONTINUOUS_ANCHORS,
    colours = CONTINUOUS_COLOURS,
    space = "LAB",
    width_pt = 80, height_pt = 80
  )
)

cases$body_discrete_grid <- render_case(
  "body-discrete-grid",
  function() {
    ht <- Heatmap(
      DISCRETE,
      name = "class",
      col = DISCRETE_COLOURS,
      na_col = NA_COLOUR,
      cluster_rows = FALSE, cluster_columns = FALSE,
      show_row_names = FALSE, show_column_names = FALSE,
      show_heatmap_legend = FALSE, rect_gp = gpar(col = NA),
      width = unit(80, "pt"), height = unit(80, "pt")
    )
    ht <- draw(ht, padding = unit(c(0, 0, 0, 0), "pt"))
    list(row_order = as_order(row_order(ht)), column_order = as_order(column_order(ht)))
  },
  meta = list(
    kind = "body",
    matrix = mat_rows(DISCRETE),
    colours = as.list(DISCRETE_COLOURS),
    na_colour = NA_COLOUR,
    width_pt = 80, height_pt = 80
  )
)

# 5. 顶 / 左 simple 注释轨道。
cases$annotation_simple <- render_case(
  "annotation-simple",
  function() {
    top <- HeatmapAnnotation(
      group = c("x", "y", "x", "y"),
      col = list(group = c(x = "#FF0000", y = "#00FF00")),
      show_annotation_name = FALSE, show_legend = FALSE,
      simple_anno_size = unit(14, "pt")
    )
    left <- HeatmapAnnotation(
      class = c("p", "q", "p", "q"),
      col = list(class = c(p = "#0000FF", q = "#FFAA00")),
      which = "row",
      show_annotation_name = FALSE, show_legend = FALSE,
      simple_anno_size = unit(14, "pt")
    )
    ht <- Heatmap(
      ANNOT_MATRIX,
      name = "value",
      col = circlize::colorRamp2(CONTINUOUS_ANCHORS, CONTINUOUS_COLOURS, space = "LAB"),
      cluster_rows = FALSE, cluster_columns = FALSE,
      top_annotation = top, left_annotation = left,
      show_row_names = FALSE, show_column_names = FALSE,
      show_heatmap_legend = FALSE, rect_gp = gpar(col = NA),
      width = unit(80, "pt"), height = unit(80, "pt")
    )
    ht <- draw(ht, padding = unit(c(0, 0, 0, 0), "pt"))
    list(row_order = as_order(row_order(ht)), column_order = as_order(column_order(ht)))
  },
  meta = list(
    kind = "annotation_simple",
    matrix = mat_rows(ANNOT_MATRIX),
    anchors = CONTINUOUS_ANCHORS,
    colours = CONTINUOUS_COLOURS,
    space = "LAB",
    width_pt = 80, height_pt = 80,
    track_pt = 14,
    top = list(values = c("x", "y", "x", "y"), colours = list(x = "#FF0000", y = "#00FF00")),
    left = list(values = c("p", "q", "p", "q"), colours = list(p = "#0000FF", q = "#FFAA00"))
  )
)

# 6. 13 种注释轨道：同一条顶轨序列，覆盖路线功能清单 2。
ANNOT_GROUPS <- list(
  c(1.0, 2.5, 1.2, 3.4),
  c(2.0, 0.8, 2.8, 1.6),
  c(0.5, 1.5, 2.5, 3.5),
  c(3.2, 2.4, 1.2, 2.0)
)
ANNOT_VALUES <- vapply(ANNOT_GROUPS, mean, numeric(1))
ANNOT_TEXT <- c("alpha", "beta", "gamma", "delta")
ANNOT_DISCRETE <- c("g1", "g2", "g1", "g2")
ANNOT_BLOCK <- c("A", "A", "B", "B")
tmp_img_dir <- tempfile("heatmap-anno-images-")
dir.create(tmp_img_dir, showWarnings = FALSE, recursive = TRUE)
img_paths <- character(length(ANNOT_VALUES))
img_cols <- c("#E41A1C", "#377EB8", "#4DAF4A", "#984EA3",
              "#FF7F00", "#A65628", "#F781BF", "#999999")
for (i in seq_along(img_paths)) {
  p <- file.path(tmp_img_dir, paste0("img-", i, ".png"))
  writePNG(array(grDevices::col2rgb(img_cols[i]) / 255, dim = c(1, 1, 3)), p)
  img_paths[i] <- p
}

ANNOT_DISCRETE_MATRIX <- matrix(
  c("a", "b", "c", "d",
    "b", "a", "d", "c",
    "c", "d", "a", "b",
    "d", "c", "b", "a"),
  nrow = 4, byrow = TRUE
)

cases$annotation_13 <- render_case(
  "annotation-13",
  function() {
    top <- HeatmapAnnotation(
      simple = anno_simple(ANNOT_DISCRETE, col = c(g1 = "#FF0000", g2 = "#0000FF"),
                           na_col = "#DDDDDD", height = unit(14, "pt")),
      points = anno_points(ANNOT_VALUES, height = unit(14, "pt"),
                           gp = gpar(col = "#1F78B4"), axis = FALSE),
      lines = anno_lines(ANNOT_VALUES, height = unit(14, "pt"),
                         gp = gpar(col = "#33A02C"), add_points = TRUE, axis = FALSE),
      barplot = anno_barplot(ANNOT_VALUES, height = unit(14, "pt"),
                             gp = gpar(fill = "#FF7F00"), axis = FALSE),
      boxplot = anno_boxplot(ANNOT_GROUPS, height = unit(14, "pt"),
                             gp = gpar(fill = "#B2DF8A"), axis = FALSE),
      histogram = anno_histogram(ANNOT_GROUPS, height = unit(14, "pt"),
                                 gp = gpar(fill = "#A6CEE3"), axis = FALSE),
      density = anno_density(ANNOT_GROUPS, height = unit(14, "pt"),
                             gp = gpar(fill = "#FB9A99"), axis = FALSE),
      text = anno_text(ANNOT_TEXT, height = unit(14, "pt"), rot = 0,
                       gp = gpar(fontsize = 7)),
      image = anno_image(img_paths, height = unit(14, "pt"), border = FALSE),
      block = anno_block(gp = gpar(fill = "#FBB4AE"),
                         height = unit(14, "pt")),
      empty = anno_empty(height = unit(14, "pt"), border = FALSE),
      show_annotation_name = TRUE,
      annotation_name_gp = gpar(fontsize = 6)
    )
    left <- HeatmapAnnotation(
      numeric = anno_numeric(ANNOT_VALUES, which = "row"),
      which = "row",
      show_annotation_name = TRUE,
      annotation_name_gp = gpar(fontsize = 6)
    )
    ht <- Heatmap(
      ANNOT_DISCRETE_MATRIX,
      name = "class",
      col = DISCRETE_COLOURS,
      cluster_rows = FALSE, cluster_columns = FALSE,
      top_annotation = top, left_annotation = left,
      show_row_names = FALSE, show_column_names = FALSE,
      show_heatmap_legend = FALSE, rect_gp = gpar(col = NA),
      width = unit(80, "pt"), height = unit(80, "pt")
    )
    ht <- draw(ht, padding = unit(c(0, 0, 0, 0), "pt"))
    list(row_order = as_order(row_order(ht)), column_order = as_order(column_order(ht)))
  },
  canvas = c(6, 7),
  meta = list(
    kind = "annotation_13",
    matrix = mat_rows(ANNOT_DISCRETE_MATRIX),
    colours = as.list(DISCRETE_COLOURS),
    width_pt = 80, height_pt = 80,
    track_types = c("simple", "points", "lines", "barplot", "boxplot",
                    "histogram", "density", "text", "numeric", "image",
                    "block", "empty"),
    values = ANNOT_VALUES,
    groups = ANNOT_GROUPS,
    text = ANNOT_TEXT,
    discrete = ANNOT_DISCRETE,
    image_colours = img_cols[seq_along(img_paths)]
  )
)

# 7. 横向两张热图 + 行对齐（HeatmapList）。
cases$list_two <- render_case(
  "list-two",
  function() {
    ht1 <- Heatmap(
      LIST_MATRIX_1,
      name = "m1",
      col = circlize::colorRamp2(CONTINUOUS_ANCHORS, CONTINUOUS_COLOURS, space = "LAB"),
      cluster_rows = FALSE, cluster_columns = FALSE,
      show_row_names = FALSE, show_column_names = FALSE,
      show_heatmap_legend = FALSE, rect_gp = gpar(col = NA),
      width = unit(60, "pt"), height = unit(80, "pt")
    )
    ht2 <- Heatmap(
      LIST_MATRIX_2,
      name = "m2",
      col = circlize::colorRamp2(CONTINUOUS_ANCHORS, CONTINUOUS_COLOURS, space = "LAB"),
      cluster_rows = FALSE, cluster_columns = FALSE,
      show_row_names = FALSE, show_column_names = FALSE,
      show_heatmap_legend = FALSE, rect_gp = gpar(col = NA),
      width = unit(60, "pt"), height = unit(80, "pt")
    )
    ht <- draw(ht1 + ht2, padding = unit(c(0, 0, 0, 0), "pt"))
    list(row_order = as_order(row_order(ht)), column_order = as_order(column_order(ht)))
  },
  meta = list(
    kind = "list",
    matrices = list(mat_rows(LIST_MATRIX_1), mat_rows(LIST_MATRIX_2)),
    anchors = CONTINUOUS_ANCHORS,
    colours = CONTINUOUS_COLOURS,
    space = "LAB",
    width_pt = 60, height_pt = 80
  )
)

# 8. 连续图例（ComplexHeatmap Legend 的几何锚点）。
cases$legend_continuous <- render_case(
  "legend-continuous",
  function() {
    ht <- Heatmap(
      CONTINUOUS,
      name = "value",
      col = circlize::colorRamp2(CONTINUOUS_ANCHORS, CONTINUOUS_COLOURS, space = "LAB"),
      cluster_rows = FALSE, cluster_columns = FALSE,
      show_row_names = FALSE, show_column_names = FALSE,
      heatmap_legend_param = list(title = "value", direction = "vertical"),
      rect_gp = gpar(col = NA),
      width = unit(60, "pt"), height = unit(80, "pt")
    )
    ht <- draw(ht, padding = unit(c(0, 0, 0, 0), "pt"))
    list(row_order = as_order(row_order(ht)), column_order = as_order(column_order(ht)))
  },
  meta = list(
    kind = "legend",
    matrix = mat_rows(CONTINUOUS),
    anchors = CONTINUOUS_ANCHORS,
    colours = CONTINUOUS_COLOURS,
    space = "LAB",
    width_pt = 60, height_pt = 80
  )
)

# 9. 图层期装饰的 R 等价物：cell_fun 在每个格子中心写 "x"。
cases$decoration_cell <- render_case(
  "decoration-cell",
  function() {
    ht <- Heatmap(
      ANNOT_MATRIX,
      name = "value",
      col = circlize::colorRamp2(CONTINUOUS_ANCHORS, CONTINUOUS_COLOURS, space = "LAB"),
      cluster_rows = FALSE, cluster_columns = FALSE,
      show_row_names = FALSE, show_column_names = FALSE,
      show_heatmap_legend = FALSE, rect_gp = gpar(col = NA),
      cell_fun = function(j, i, x, y, width, height, fill) {
        grid.rect(x, y, width, height, default.units = "npc",
                  gp = gpar(fill = fill, col = NA))
        grid.text("x", x, y, default.units = "npc",
                  gp = gpar(fontsize = 6, col = "white"))
      },
      width = unit(80, "pt"), height = unit(80, "pt")
    )
    ht <- draw(ht, padding = unit(c(0, 0, 0, 0), "pt"))
    list(row_order = as_order(row_order(ht)), column_order = as_order(column_order(ht)))
  },
  meta = list(
    kind = "decoration",
    matrix = mat_rows(ANNOT_MATRIX),
    anchors = CONTINUOUS_ANCHORS,
    colours = CONTINUOUS_COLOURS,
    space = "LAB",
    width_pt = 80, height_pt = 80,
    label = "x"
  )
)

payload <- list(
  source = paste0(
    "R ", getRversion(), " + ComplexHeatmap ",
    as.character(packageVersion("ComplexHeatmap")),
    " + grid ", as.character(packageVersion("grid"))
  ),
  versions = list(
    R = as.character(getRversion()),
    ComplexHeatmap = as.character(packageVersion("ComplexHeatmap")),
    grid = as.character(packageVersion("grid")),
    svglite = tryCatch(as.character(packageVersion("svglite")), error = function(e) NA)
  ),
  note = paste0(
    "同源矩阵 / 参数写进 cases；参考 PNG 裁到非白内容包围盒。",
    "几何坐标为各 viewport 本地 pt（原点左下），与该 viewport 是否被居中无关。",
    "ComplexHeatmap 的 anno_summary 是切片级汇总、不是逐格轨道，与 gg4py 的 summary",
    "轨道语义不同，故不放进 12 轨参考图；summary 由示例与单测单独覆盖（T3）。"
  ),
  cases = cases
)

json <- toJSON(payload, auto_unbox = TRUE, digits = NA, pretty = TRUE, null = "null", na = "null")
writeLines(json, fixture_path)
cat("wrote", fixture_path, "-", length(cases), "cases\n")
for (name in names(cases)) {
  cat(sprintf("  %-24s %4d x %4d px\n", name,
              cases[[name]]$image_width, cases[[name]]$image_height))
}
