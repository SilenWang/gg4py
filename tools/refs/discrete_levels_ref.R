#!/usr/bin/env Rscript
#
# 生成 tests/fixtures/discrete_levels_r_reference.json —— SIL-1132 的 R 侧参考值。
#
#   pixi run -e refs refs:discrete-levels
#
# 口径：显式 `scale_x_discrete(limits = ...)` 里含 NA（R 的 `NA`）或重复水平时，
# ggplot2 4.0.3 的水平表 / 位置号到底是什么。逐个 case 记两层：
#
#   scale$get_limits()                        原序（不去重，NA 原样）
#   scale$dimension(expand, limits)           面板范围（1..length(limits) 再 expand）
#   view_scale_primary()$breaks / $get_labels 面板断点 / 标签（去重保首次，NA 保留）
#   scale$map(values)                         位置号（`match()`：首次出现的下标 + 1）
#   ggplot_build()$data[[1]]$x                几何实际落点（与轴刻度同源的证据）
#   panel_params$x$get_breaks()               整图面板断点
#
# R 4.5.3 + ggplot2 4.0.3 实测（见 PR / docs/notes/scales.md §5）：
#
#   limits = c("b", NA, "a")           breaks b, NA, a ；bar x = 3, 1（a, b）
#   limits = c("a", "b", "b", "c")     breaks a, b, c ；bar x = 1, 2, 4（c 是 4 号）
#   limits = c(NA, "a", NA, "b")       breaks NA, a, b；bar x = 2, 4（b 是 4 号）
#
# 字段结构与 `tests/fixtures/scales_r_reference.json` 一致；`bars` /
# `panel_breaks` 是整图层的新增项（只为 SIL-1132 的「轴与几何同源」证据）。
# NA → null，数值用 %.17g。

suppressPackageStartupMessages(library(ggplot2))

if (!isTRUE(l10n_info()[["UTF-8"]])) {
  stop("R 不在 UTF-8 locale 下：用 `LC_ALL=C.UTF-8 LANG=C.UTF-8` 重跑")
}

out_path <- "tests/fixtures/discrete_levels_r_reference.json"

# ---------------------------------------------------------------------------
# 极简 JSON 输出（与 tools/refs/scales_ref.R 同一份）
# ---------------------------------------------------------------------------

json_escape <- function(text) {
  text <- gsub("\\", "\\\\", text, fixed = TRUE)
  text <- gsub("\"", "\\\"", text, fixed = TRUE)
  text <- gsub("\n", "\\n", text, fixed = TRUE)
  text <- gsub("\t", "\\t", text, fixed = TRUE)
  paste0("\"", text, "\"")
}

fmt_num <- function(value) {
  if (!is.finite(value)) stop("non-finite number in fixture: ", value)
  sprintf("%.17g", value)
}

to_json <- function(x, indent = 0L) {
  pad <- strrep("  ", indent)
  pad2 <- strrep("  ", indent + 1L)
  if (is.null(x)) {
    return("null")
  }
  if (is.logical(x) && length(x) == 1L) {
    if (is.na(x)) {
      return("null")
    }
    return(if (isTRUE(x)) "true" else "false")
  }
  if (is.numeric(x) && length(x) == 1L) {
    # 长度 1 的 NA（`param_json` 拆开的 `limits` 元素）也是缺失值。
    if (is.na(x)) {
      return("null")
    }
    return(fmt_num(x))
  }
  if (is.character(x) && length(x) == 1L) {
    if (is.na(x)) {
      return("null")
    }
    return(json_escape(x))
  }
  if (is.list(x)) {
    nm <- names(x)
    if (!is.null(nm)) {
      if (length(x) == 0L) {
        return("{}")
      }
      items <- vapply(seq_along(x), function(i) {
        paste0(pad2, json_escape(nm[[i]]), ": ", to_json(x[[i]], indent + 1L))
      }, character(1))
      return(paste0("{\n", paste(items, collapse = ",\n"), "\n", pad, "}"))
    }
    if (length(x) == 0L) {
      return("[]")
    }
    items <- vapply(x, function(el) paste0(pad2, to_json(el, indent + 1L)), character(1))
    return(paste0("[\n", paste(items, collapse = ",\n"), "\n", pad, "]"))
  }
  if (length(x) == 0L) {
    return("[]")
  }
  stop("to_json: unsupported value")
}

# 向量 → JSON 数组（NA → null）。因子先转字符，保持 R 的水平顺序。
vector_json <- function(values) {
  if (is.factor(values)) {
    values <- as.character(values)
  }
  lapply(seq_along(values), function(i) {
    value <- values[[i]]
    if (length(value) == 0L || (length(value) == 1L && is.na(value))) NULL else unname(value)
  })
}

mapped_json <- function(values) {
  lapply(seq_along(values), function(i) {
    value <- values[[i]]
    if (length(value) == 0L || (length(value) == 1L && is.na(value))) NULL else unname(value)
  })
}

param_json <- function(value) {
  if (is.null(value)) {
    return(NULL)
  }
  # `limits = NA` 是「只有 NA 一个槽位」，与「没写 limits」必须区分开，
  # 所以长度 1 的 NA 也落成数组（`[null]`）。
  if (length(value) == 1L && is.na(value)) {
    return(list(unname(value)))
  }
  if (length(value) == 1L) {
    return(unname(value))
  }
  as.list(unname(value))
}

# ---------------------------------------------------------------------------
# case 记录
# ---------------------------------------------------------------------------

# `train` 可以是字符向量（普通列）或 factor（categorical 列）。
record <- function(id, title, train, map, limits, label_values = NULL) {
  sc <- if (is.null(limits)) scale_x_discrete() else scale_x_discrete(limits = limits)
  if (!is.null(label_values)) {
    sc <- scale_x_discrete(limits = limits, labels = label_values)
  }
  sc$train(train)

  resolved <- sc$get_limits()
  expand <- ggplot2:::default_expansion(sc)
  expanded <- sc$dimension(expand = expand, limits = resolved)
  view <- ggplot2:::view_scale_primary(sc, resolved, expanded)
  breaks <- view$breaks
  if (is.factor(breaks)) {
    breaks <- as.character(breaks)
  }
  labels <- view$get_labels()
  mapped <- sc$map(map)

  # 整图层：geom_col 的 x 落点 + 面板断点。数据行的 NA 也保留在 `$data` 里
  # （ggplot2 4.0.3 只把越界映射成 NA，不删行）。
  frame <- data.frame(g = train, y = seq_along(train))
  plot <- ggplot(frame, aes(x = g, y = y)) + geom_col()
  if (!is.null(limits)) {
    plot <- plot + scale_x_discrete(limits = limits)
  }
  built <- suppressWarnings(ggplot_build(plot))
  bars <- built$data[[1]]$x
  panel <- built$layout$panel_params[[1]]$x
  panel_breaks <- panel$get_breaks()

  list(
    id = id,
    title = title,
    scale = "x_discrete",
    aesthetic = "x",
    trans = "identity",
    params = if (is.null(limits)) {
      list()
    } else if (is.null(label_values)) {
      list(limits = param_json(limits))
    } else {
      list(limits = param_json(limits), labels = param_json(label_values))
    },
    train = vector_json(train),
    map = vector_json(map),
    limits = vector_json(resolved),
    expand = vector_json(expand),
    expanded_limits = vector_json(expanded),
    breaks = if (is.null(breaks)) NULL else vector_json(breaks),
    labels = if (is.null(labels)) NULL else vector_json(labels),
    mapped = mapped_json(mapped),
    bars = mapped_json(bars),
    panel_breaks = if (is.null(panel_breaks)) NULL else vector_json(panel_breaks)
  )
}

cases <- list(
  record(
    "na_first",
    "显式 limits：NA 在首位（breaks NA, b, a；a 是 3 号）",
    train = c("a", "b", "c"),
    map = c("a", "b", "c", NA),
    limits = c(NA, "b", "a")
  ),
  record(
    "na_middle",
    "显式 limits：NA 在中间（breaks b, NA, a；a 是 3 号）",
    train = c("a", "b", "c"),
    map = c("a", "b", "c", NA),
    limits = c("b", NA, "a")
  ),
  record(
    "na_last",
    "显式 limits：NA 在末位（breaks b, a, NA）",
    train = c("a", "b", "c"),
    map = c("a", "b", "c", NA),
    limits = c("b", "a", NA)
  ),
  record(
    "na_middle_with_unseen",
    "显式 limits：NA 与数据里没出现的水平混用（b, NA, z, a）",
    train = c("a", "b", "c"),
    map = c("a", "b", "c", NA),
    limits = c("b", NA, "z", "a")
  ),
  record(
    "duplicate_levels",
    "显式 limits：重复水平只留首次出现，但占过的槽位保留（c 是 4 号）",
    train = c("a", "b", "c"),
    map = c("a", "b", "c", NA),
    limits = c("a", "b", "b", "c")
  ),
  record(
    "duplicate_at_start",
    "显式 limits：重复水平在首位（a, a, b, c；b 是 3 号）",
    train = c("a", "b", "c"),
    map = c("a", "b", "c", NA),
    limits = c("a", "a", "b", "c")
  ),
  record(
    "na_and_duplicate",
    "显式 limits：NA 重复出现（NA, a, NA, b；b 是 4 号）",
    train = c("a", "b"),
    map = c("a", "b", NA),
    limits = c(NA, "a", NA, "b")
  ),
  record(
    "na_with_categorical",
    "显式 limits + categorical 列（factor levels c, b, a）",
    train = factor(c("a", "b", "c"), levels = c("c", "b", "a")),
    map = c("a", "b", "c", NA),
    limits = c("b", NA, "a")
  ),
  record(
    "data_na_without_limits",
    "无显式 limits：数据里的 NA 排在最后（a, b, NA）",
    train = c("a", NA, "b"),
    map = c("a", NA, "b"),
    limits = NULL
  ),
  record(
    "labels_duplicate",
    "显式 limits + labels：标签按 limits 原序取（a,b,b,c → L1, L2, L4）",
    train = c("a", "b", "c"),
    map = c("a", "b", "c", NA),
    limits = c("a", "b", "b", "c"),
    label_values = c("L1", "L2", "L3", "L4")
  ),
  record(
    "labels_na_middle",
    "显式 limits + labels：NA 槽有自己的标签（b, NA, a）",
    train = c("a", "b", "c"),
    map = c("a", "b", "c", NA),
    limits = c("b", NA, "a"),
    label_values = c("Lb", "Lna", "La")
  ),
  record(
    "na_only",
    "显式 limits 只有 NA：所有数据水平都越界成 NA",
    train = c("a", "b", "c"),
    map = c("a", "b", "c"),
    limits = c(NA)
  )
)

document <- list(
  generated_by = "tools/refs/discrete_levels_ref.R",
  r_version = R.version.string,
  ggplot2_version = as.character(packageVersion("ggplot2")),
  locale = "C.UTF-8",
  cases = cases
)

dir.create(dirname(out_path), recursive = TRUE, showWarnings = FALSE)
writeLines(to_json(document), out_path)
cat(sprintf(
  "wrote %s (%d cases, ggplot2 %s)\n",
  out_path, length(cases), document$ggplot2_version
))
