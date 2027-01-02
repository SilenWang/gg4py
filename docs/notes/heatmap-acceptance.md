# 复杂热图首期验收与分支汇总（SIL-1431 · stage 8）

本文是 `gg4py.heatmap` 首期功能（SIL-1424 路线功能清单 1–7）的跨阶段验收记录：
R ComplexHeatmap 参考对拍（几何 + 像素 T2 / T3）、CPython / Pyodide 同源、
IR 预算、示例与文档、分支汇总与已知边界 / 后置项。实现在 `src/gg4py/heatmap/`
与 `src/ggcore/cluster.py`，路线与 API 边界见
[`docs/notes/heatmap.md`](heatmap.md)。

所有命令都在仓库根目录执行，统一走 pixi；默认环境是 `pixi run -e default …`，
R 参考环境是 `pixi run -e refs-ext-heatmap …`。

## 1. 分支汇总

实测时间：2026-12-29（UTC）；以下 SHA 均为 `git rev-parse` / `git log` 实测值。

| 项 | 值 |
| --- | --- |
| 分支 | `gg4py-heatmap`（远端 `origin/gg4py-heatmap`；stage 8 在 PR #208 分支，base = `gg4py-heatmap`） |
| 分支 merge-base | `681db5df65135d45dbf59b9a7c4f231ff889bf03`（`main` 切出点） |
| `gg4py-heatmap` head（stage 1–7 收口） | `4e10fd4953ee6ba72c392728722611ab93e6e0fc` |
| `origin/main` | `d2ee53ab8624866e02ef0883ab31d80501d845c2` |
| stage 1–7 分支相对 merge-base | 26 个文件，+14474 / −11；19 个提交（含 7 个 merge commit） |
| `main` 上与本分支无关的提交 | `37eaae7`（PR #201，SIL-1420）只改 `docs/README.md`、`docs/notes/packaging.md`：**无复杂热图改动**，`main` 零改动 |
| stage 8 | PR #208（SIL-1431，OPEN，base = `gg4py-heatmap`）；不合并 `main` |

stage 1–7 的 PR / merge commit（全部以 `gg4py-heatmap` 为 base）：

| stage | issue | PR | merge commit | 交付 |
| --- | --- | --- | --- | --- |
| 1 | SIL-1428 | #200 | `f433a7d` | 分支、路线文档、`gg4py.heatmap` 骨架 |
| 2 | SIL-1432 | #202 | `e505976` | 单热图核心：色标 / 标题 / 标签 / 顺序 / 尺寸 / subset / 树 / 切分与 gap |
| 3 | SIL-1430 | #203 | `11ba4a6` | 13 种注释轨道 + `AnnotationTrack` 契约 + 对齐 |
| 4 | SIL-1425 | #204 | `f9cb74c` | 多热图拼接与行对齐 / 只拼注释 / 尺寸权重 |
| 5 | SIL-1426 | #205 | `9860183` | 图例：连续 / 离散 / 方向 / 二维排布 / `guide_custom` 兜底 |
| 6 | SIL-1429 | #206 | `b1a530b` | 图层期装饰：`annotate` / 图层 / `annotation_raster` / 自定义 `Geom` |
| 7 | SIL-1427 | #207 | `4e10fd4` | numpy `dist` / `hclust` / `kmeans` / `cutree` + 预计算入口 + 默认聚类 |

复跑命令：

```bash
git rev-parse origin/main origin/gg4py-heatmap
git log --oneline --merges origin/main..origin/gg4py-heatmap
git diff --stat origin/main...origin/gg4py-heatmap
git log --oneline origin/gg4py-heatmap..origin/main
git show --stat --oneline 37eaae7
```

结论：全部实现、示例、文档与验收资产只在 `gg4py-heatmap` 分支；`main` 上没有
任何复杂热图提交。stage 8 的 PR 保持 OPEN 待审计，不自行合并、不合并 `main`。

## 2. R 参考实现与环境

仓库 `refs-ext-heatmap` 是独立 feature + solve-group，只在出参考值时使用，
不进 dev / prod / refs；`bioconductor-complexheatmap` 只发布在 bioconda，所以
在 feature 内局部加了 `channels = ["conda-forge", "bioconda"]`（不污染其它环境）。

实测版本（`pixi run -e refs-ext-heatmap Rscript -e '...'`）：

| 组件 | 版本 |
| --- | --- |
| R | 4.5.3 |
| ComplexHeatmap | 2.26.1（bioconda `bioconductor-complexheatmap-2.26.1-r45hdfd78af_0`） |
| grid | 4.5.3 |
| svglite | 2.3.0（环境 pin，PNG 参考走 `png(type="cairo")` / 72 dpi） |
| Python / numpy / cbor | CPython 3.12.16 / numpy 2.5.4 / cbor2；Pyodide 314.0.7（Python 3.14.2 / numpy 2.4.6 / `ggcore.ir._cbor`） |

参考产物（入库，CI 不装 R）：

- `tests/fixtures/complexheatmap_parity.json`：11 个 case 的同源矩阵 / 参数、
  R 实测顺序、每个 viewport 的本地 pt 几何（格中心 / 宽高 / 填充色）；
- `examples/heatmap/refs/*.png`：11 张 R 参考图（裁到非白内容包围盒）。

重生成：

```bash
pixi run -e refs-ext-heatmap refs:ext-heatmap
```

脚本：`tools/refs/heatmap_complex_ref.R`。对拍脚本：`tools/refs/heatmap_parity.py`。

## 3. 对拍口径与实测数字

沿用仓库现行口径（`docs/notes/snapshot-tiers.md`、`src/ggdiff/compare.py`）：

- **几何**：同一 viewport 本地 pt 坐标的逐格中心 / 宽高最大绝对误差 ≤ 0.1 pt；
- **像素 T2**：图级差异（单像素最大通道差 > 4/255 的像素占比）≤ 2%，平均差异
  ≤ 1%，且几何通过；
- **T3**：几何 / 顺序 / RGB 采样通过，但整套 R 版面与 gg4py 的 composition
  版面不同源（尺寸或版式模型不同），不记 T2、不放宽阈值。

复跑命令与实测输出（`pixi run examples:heatmap:parity:check`）：

```text
R 参考：R 4.5.3 + ComplexHeatmap 2.26.1 + grid 4.5.3
case                tier   geom Δpt   body PNG 图级   body 均值                  整套 PNG
body_continuous     T2       0.0000       0.0000%   0.0000%              不可比（尺寸未记录）
body_discrete_na    T2       0.0000       0.0000%   0.0000%              不可比（尺寸未记录）
body_grid_4x4       T2       0.0000       0.0000%   0.0000%              不可比（尺寸未记录）
body_discrete_grid  T2       0.0000       0.0000%   0.0000%              不可比（尺寸未记录）
cluster_default     T2       0.0000       0.0000%   0.0000%              不可比（尺寸未记录）
split_gap           T2       0.0000       0.0000%   0.0000%              不可比（尺寸未记录）
annotation_simple   T3       0.0000       0.0000%   0.0000%      不可比 94×94 vs 96×96
annotation_13       T3       0.0000       0.0000%   0.0000%   不可比 94×234 vs 168×270
list_two            T3       0.0000       0.0000%   0.0000%    不可比 120×80 vs 126×80
legend_continuous   T3       0.0000       0.0000%   0.0000%              不可比（尺寸未记录）
decoration_cell     T3       0.0000       0.0000%   0.0000%       2.6094% / 0.5237%
```

逐条说明（T2 6 条 / T3 5 条）：

| case | tier | 几何 / 顺序 | 像素 | 说明 |
| --- | --- | --- | --- | --- |
| `body_continuous` | T2 | 12 格中心 / 宽高 Δ0.0000 pt | 60×80 PNG 图级 0.0000%、均值 0.0000% | 连续色标 `colorRamp2` / `color_ramp2` 同锚点同 Lab 插值 |
| `body_discrete_na` | T2 | 16 格 Δ0.0000 pt | 80×80 PNG 0.0000% / 0.0000% | 离散 + NA，颜色逐格一致 |
| `body_grid_4x4` | T2 | 16 格 Δ0.0000 pt | 80×80 PNG 0.0000% / 0.0000% | 注释 / 装饰案例的本体像素基准 |
| `body_discrete_grid` | T2 | 16 格 Δ0.0000 pt | 80×80 PNG 0.0000% / 0.0000% | 12 轨案例的本体像素基准 |
| `cluster_default` | T2 | 8×5 顺序逐位一致（行 `6,7,4,5,2,3,0,1`，列 `3,4,1,0,2`，0 起）；Δ0.0000 pt | 80×80 PNG 0.0000% / 0.0000% | R 侧设 `row_dend_reorder = FALSE, column_dend_reorder = FALSE`：ComplexHeatmap 默认会按均值旋转树枝，gg4py 按 `hclust$order`，见 §5 |
| `split_gap` | T2 | 2 切片各 2 行；gap 4 pt；Δ0.0000 pt | 80×80 PNG 0.0000% / 0.0000% | 切片用 composition 子图拼装，与 R `row_split` + `row_gap` 逐像素一致 |
| `annotation_simple` | T3 | 本体 Δ0.0000 pt、顶 / 左 simple 轨道 Δ0.0000 pt；轨道格 RGB 8/8 | 本体 80×80 PNG 0.0000% / 0.0000%；整套 94×94 vs R 96×96 | R 在注释与本体之间多 2 pt 间距，整套不可比；轨道格几何与 RGB 逐格一致 |
| `annotation_13` | T3 | 顶轨 11 条厚度逐条一致（11/12）；本体 Δ0.0000 pt | 本体 80×80 PNG 0.0000% / 0.0000%；整套 94×234 vs R 168×270 | `numeric` 在 R 是行注释、宽度模型不同；`summary` 语义不同，见 §5 |
| `list_two` | T3 | 两张热图本体行 y 中心逐位一致（Δ0.0000 pt） | 本体 60×80 PNG 0.0000% / 0.0000%；整套 120×80 vs R 126×80 | R `HeatmapList` 外圈多 6 pt 边距；行对齐与本体像素一致 |
| `legend_continuous` | T3 | 本体几何 Δ0.0000 pt | 本体 60×80 PNG 0.0000% / 0.0000%；整套不可比 | R 是 grid `Legend` 模型（91×80），gg4py 走 ggplot guide-box，页宽模型不同；既有 guide 夹具继续锚定（§5.7） |
| `decoration_cell` | T3 | 本体 Δ0.0000 pt；装饰格中心与 R `cell_fun` 的 16 个格中心一致 | 本体 80×80 PNG 0.0000% / 0.0000%；整套 80×80 PNG 图级 2.6094%、均值 0.5237% | 文字 "x" 的字体 / 抗锯齿差异让图级差异略超 2%，按 T3 记；阈值未放宽 |

补充证据（`tests/test_heatmap_acceptance.py` 逐条断言）：

- `cluster_default`：gg4py 默认 `cluster_rows=True` / `cluster_columns=True` 的
  `row_order` / `column_order` 与 R 夹具 8/8、5/5 逐位一致；
- `annotation_simple`：在 gg4py 整图按绝对 pt 坐标采样上轨 4 格 + 左轨 4 格，
  8/8 命中精确 RGB（`#FF0000` / `#00FF00` / `#0000FF` / `#FFAA00`）；
- `decoration_cell`：整页 80×80 的图级差异 2.6094% > 2%，只按 T3 记，不宣称 T2；
- 参考 PNG 的尺寸 / 路径与夹具的 `image_width` / `image_height` 一致。

## 4. CPython 与 Pyodide 同源

门禁：`pixi run gate:pyodide:heatmap`（负向自测：`pixi run gate:pyodide:heatmap:selftest`）。
两端跑同一份 `tools/gates/pyodide/run_heatmap.py`、同一份 `TableMetrics` 兜底
度量、同一份输入：

| case | IR 字节 | 节点 | sha256（前 16） | CPython / Pyodide |
| --- | ---: | ---: | --- | --- |
| `heatmap-single`（聚类 + 切分 + 注释 + 图例 + 装饰） | 81,945 | 733 | `cf4d024581e2c637` | 逐字节一致 |
| `heatmap-annotations-13`（13 种轨道 + NA） | 53,710 | 401 | `283346c057796370` | 逐字节一致 |
| `heatmap-list`（两热图横拼 / 行对齐） | 9,173 | 67 | `04e2ac63a2e4a54c` | 逐字节一致 |
| `heatmap-annotation-list`（只拼注释 / 厚度权重） | 3,021 | 20 | `51c09c54893aa84f` | 逐字节一致 |
| 合计 | 147,849 | 1,221 | — | 4/4 一致 |

实测输出：

```text
CPython: python 3.12.16 / numpy 2.5.4 / cbor cbor2 / TableMetrics
Pyodide: pyodide 314.0.7 / python 3.14.2 / numpy 2.4.6 / cbor ggcore.ir._cbor / TableMetrics
heatmap-annotation-list          3021     20  51c09c54893aa84f  是
heatmap-annotations-13          53710    401  283346c057796370  是
heatmap-list                     9173     67  04e2ac63a2e4a54c  是
heatmap-single                  81945    733  cf4d024581e2c637  是
check: pass —— 4 组同源热图两端 IR 逐字节一致
```

Pyodide 侧只挂 `src/{ggcore,ggio,gg4py}` + `run_heatmap.py`（不挂 `ggskia` /
`ggdiff` / `docs/cases`），运行时资产来自本地 `spike:e1:assets` 副本，不碰 CDN。
IR 逐字节一致意味着同一份 IR 交给 skia / 浏览器查看器 / 导出 SVG 时几何与图元
逐字段相同；这也覆盖了 `gg4py.heatmap` 在浏览器里的导入与构图路径。

## 5. IR 预算

度量命令：`pixi run examples:heatmap:complex:check`（`ShaperMetrics`，生产路径：
ggplot 走 `build_scene()`，`Patchwork` 走 `to_scene()`；预算上限与
`examples/sil1209/*` 一致 = 512 KiB = 524,288 B）。

| 示例图 | IR 字节 | 占 512 KiB 上限 | 两次渲染 PNG / SVG 逐字节相同 |
| --- | ---: | ---: | --- |
| `complex`（单图：聚类 / 切分 / 树 / 4 轨道 / 图例 / 装饰） | 91,948 B | 17.54% | 是（`516613161c7569f8…` / `b0f5bc5b4ed4f573…`） |
| `annotations`（13 种注释轨道） | 52,638 B | 10.04% | 是（`aa212ffc7d47053f…` / `23a9b8e37b57f1bd…`） |
| `list`（两热图横拼 / 行对齐 / 两图例） | 74,056 B | 14.12% | 是（`9cb4597244b85fc2…` / `0c5c255aadf57544…`） |
| `annotation-list`（只拼注释 / 厚度权重） | 3,027 B | 0.58% | 是（`a96aa11e9b16b8a7…` / `bea6cb0f266dae71…`） |

结论：四组示例单图 IR 最大 91,948 B，远低于既有 512 KiB 上限（17.54%），
没有突破 IR 预算与体积限制；`gg4py.heatmap` 不新增 layer / IR 节点 / 渲染器，
输出全部由标准 `ggplot` / `Patchwork` 组件编码。

## 6. 示例与文档

示例脚本：`examples/heatmap/complex.py`；产物入库在 `examples/heatmap/`：

- `complex.png` / `complex.svg`：12×8 连续矩阵、默认行列聚类 + 行列各切 2 片、
  gap / 边框、行列标签与标题、连续色标图例、顶部 simple + points 轨道、左侧
  numeric + barplot 轨道、按输入序单元格定位的图层期装饰；
- `annotations.png` / `annotations.svg`：离散 + NA 本体上的 13 种注释轨道全量；
- `list.png` / `list.svg`：两张 8×4 热图横向拼接、共享行顺序 / 行框架 / 尺寸权重；
- `annotation-list.png` / `annotation-list.svg`：三条顶部轨道纵向拼接（只拼注释 /
  不同厚度权重）。

命令：

```bash
pixi run examples:heatmap:complex          # 重画四组 PNG / SVG
pixi run examples:heatmap:complex:check    # IR 预算 + 逐字节确定性
pixi run examples:heatmap:parity:check     # R 对拍复算
pixi run -e refs-ext-heatmap refs:ext-heatmap  # 重生成 R 夹具 / 参考图
```

### 6.1 R → gg4py 对照说明

| R（ComplexHeatmap 2.26.1 / stats） | gg4py | 说明 |
| --- | --- | --- |
| `Heatmap(mat, col = colorRamp2(...))` | `ggheatmap(mat, color = color_ramp2(...))` | 颜色锚点 / Lab 插值对齐；返回标准 `ggplot` / `Patchwork` |
| `cluster_rows = TRUE`（euclidean + complete） | `cluster_rows = True`（`dist` + `hclust`） | 叶序对拍需关掉 ComplexHeatmap 默认 `row_dend_reorder = TRUE`；gg4py 用 `hclust$order` |
| `row_split` / `column_split` + `row_gap` | `row_split` / `column_split` + `gap_pt` | 切片用 composition 子图拼装，不用 facet |
| `cutree(..., k / h)` | `cutree(tree, k= / h=)` | 复用 `ggcore.layout.heatmap.cutree`，与 R 4.5.3 夹具逐位一致 |
| `row_km` / `column_km` | `row_km` / `column_km` | 确定性 Lloyd + k-means++（seed=0）；不画每片子树，见 §7 |
| `HeatmapAnnotation(simple/points/lines/barplot/boxplot/histogram/density/text/numeric/image/block/empty/summary)` | `heatmap_annotation(type=...)` + `ggheatmap(annotation=...)` | 13 种轨道；轨道按主热图显示序重编译并逐位对齐 |
| `Heatmap(mat1) + Heatmap(mat2)` | `ggheatmap_list(h1, h2)` | 标准 `Patchwork`；共享行框架 / 行对齐 / 只拼注释 / 尺寸权重 |
| `draw(..., heatmap_legend_side=...)` / `Legend(...)` | `legend=...` / `guides=...` / `guide_custom()` | 连续 / 离散 / 方向 / 多图例二维排布；R grid legend 与 ggplot guide-box 的页宽模型不同（T3） |
| `cell_fun` / `layer_fun` / `decorate_*` | `decorations=`（标准 `Layer` / `annotate()` / `annotation_raster()` / 自定义 `Geom`） | 图层期 / 组装期语义，不是 draw 后回调；`cell_fun` / `layer_fun` 不支持的边界见 §2 |
| `stats::dist` / `stats::hclust` / `stats::cutree` / `stats::kmeans` | `dist()` / `hclust()` / `cutree()` / `kmeans()` | `dist` 6 metric、`hclust` 8 method 对齐 R 4.5.3；`kmeans` 口径不同（见 §7 / heatmap.md §5.9） |

### 6.2 首期功能清单覆盖

| # | 路线功能 | 实现 | 单测 / 证据 | 示例图 | R 对拍 |
| --- | --- | --- | --- | --- | --- |
| 1 | 单热图：矩阵 / 色标 / NA / 标签 / 顺序 / 尺寸 / subset / 树 / cutree 切分与 gap | `src/gg4py/heatmap/_single.py`、`_matrix.py`、`_scales.py` | `tests/test_heatmap_single.py`、`tests/test_cluster.py` | `complex` | `body_*`、`cluster_default`、`split_gap`（T2） |
| 2 | 注释轨道 13 种 | `src/gg4py/heatmap/_annotations.py` | `tests/test_heatmap_annotation.py` | `annotations` | `annotation_simple`（T3 几何 + RGB）、`annotation_13`（T3 参考图 / 11 轨厚度） |
| 3 | 多热图拼接：横 / 纵 / 行对齐 / 只拼注释 / 尺寸权重 | `src/gg4py/heatmap/_list.py` | `tests/test_heatmap_list.py` | `list`、`annotation-list` | `list_two`（T3 行对齐 + 本体像素） |
| 4 | 图例：连续 / 离散 / 方向 / 二维排布 / `guide_custom` 兜底 | `src/gg4py/heatmap/_legend.py` | `tests/test_heatmap_legend.py` + 既有 guide 夹具 | `complex`、`list` | `legend_continuous`（T3 版面不可比，本体 T2） |
| 5 | 装饰：`annotate` / 图层 / `annotation_raster` / 自定义 `Geom` | `src/gg4py/heatmap/_decorations.py` | `tests/test_heatmap_decoration.py` | `complex` | `decoration_cell`（T3；整套 2.6094%） |
| 6 | 计算 helper：`dist` / `hclust` / `kmeans` / `cutree` + 预计算入口 + 默认聚类 | `src/ggcore/cluster.py` + `_single.py` | `tests/test_cluster.py`、`tests/fixtures/cluster_parity.json` | `complex` 默认聚类 | `cluster_default`（T2 顺序 / 本体） |
| 7 | 验收：R 对拍 / 双端同源 / IR 预算 / 示例文档 | `tools/refs/heatmap_complex_ref.R`、`heatmap_parity.py`、`tools/gates/check_heatmap_pyodide.py`、`examples/heatmap/complex.py` | `tests/test_heatmap_acceptance.py` | 四组示例 | 本文 §3–§6 |

（“T3 参考图 / 11 轨厚度”指 12 轨参考图中 11 条顶部轨道的厚度与 gg4py 逐位
相等；`numeric` 是 R 的行注释，宽度模型不同；“T3 本体像素 T2”指整套版面按 T3
但用同源本体参考图单独验过 T2 像素，见 §3 表。）

## 7. 已知边界与后置项

**本期不做（路线 §2，未变）**：OncoPrint、UpSet、pheatmap 兼容封装、3D 热图
（Heatmap3D / bar3D）、交互（InteractiveComplexHeatmap）、基因组轨道体系
（GRanges / EnrichedHeatmap）；统计推断（显著性 / p 值 / 多重比较）；不引入
scipy / sklearn / pandas 作为内核依赖。

**注释轨道后置项（已登记原因，见 heatmap.md §2）**：

- `horizon`：需要绘制期多层裁剪叠加，与「不新增 layer 类型」边界拉扯；
- `zoom` / `link`：需要跨 panel 联动 / draw 后连线，与切片 composition 子图边界冲突；
- `textbox`：缺段落 / 换行盒模型，`ggshape` 只提供文本度量。

**已验证的边界 / 后置候选**：

1. **draw 后回调**：不复刻 ComplexHeatmap `decorate_*` 的 draw 后追加语义；
   `cell_fun` / `layer_fun` 的绘制期闭包不支持，改用标准图层期 `decorations=`；
2. **聚类树枝旋转**：ComplexHeatmap 默认 `row_dend_reorder = TRUE` /
   `column_dend_reorder = TRUE`（按行 / 列均值旋转树枝）；gg4py 按 `hclust$order`
   画树。R 对拍时显式关掉 reorder 才能逐位比叶序；若后续要支持树枝旋转，
   走 `ggcore.layout.tree` 的新选项而不是改 IR；
3. **注释 / 本体间距**：R 在注释轨道与本体之间有 2 pt 间距（参考图 96×96），
   gg4py 当前紧贴（94×94）；整套注释图因此记 T3。若要对齐，需要改 `_single`
   的网格间距，属于后续优化而非验收缺口；
4. **图例模型**：R grid legend 与 ggplot guide-box 的页宽 / 键尺寸模型不同
   （R 参考 91×80），整套图例图记 T3；连续 / 离散 / 方向 / 二维排布与
   `guide_custom` 的契约由 `tests/test_heatmap_legend.py` + 既有 guide 夹具守；
5. **`summary` 轨道语义**：ComplexHeatmap `anno_summary` 是切片级汇总而非逐格
   轨道，gg4py `summary` 是按 `(n, k)` 逐轴位描述统计文案；参考图 12 轨不含
   summary，summary 由示例 / 单测覆盖（T3）；
6. **`kmeans` 口径**：gg4py 是确定性 Lloyd + k-means++（seed=0），不复刻 R
   Hartigan-Wong / R RNG；分离良好数据 3 个 case、37/37 标签一致（中心最大
   绝对误差 3.553e-15、`tot_withinss` 5.274e-16、`totss` 3.411e-13）；
7. **`row_km` / `column_km` 子树**：k-means 切片不画每片子树（需要树时用预计算
   linkage + `cutree(k/h)` 或关 `row_km`）；
8. **装饰整套像素**：`decoration_cell` 整套 2.6094% / 0.5237%，略超 2% 图级阈值
   （字体 / 抗锯齿），记录为 T3，不为了凑 T2 放宽阈值；
9. **`dist` / `hclust` 覆盖**：只支持 R `stats::dist` 六种 metric 与 `stats::hclust`
   八种 method；mahalanobis / gower / PAM / DBSCAN 等由调用方预计算 linkage；
10. **Bioconductor 参考环境**：`refs-ext-heatmap` 新增了 bioconda channel（仅
    该 feature 内）与整份 `pixi.lock` 变更；环境只在 stage 8 参考产线使用，
    不进 dev / prod / refs，`prod env stays clean` 门禁继续守。

## 8. 既有资产复核与门禁

- 既有上游 SVG 快照清单：`pixi run snapshots:check` → `snapshots total=311
  imported=311 gaps=0 upstream snapshots OK`（与仓库现行清单一致；issue 描述里的
  314 与当前 `tools/upstream/snapshots.toml` 清单不一致，按实测 311/311 记录）；
- 完整 `pixi run test`（含新增 `tests/test_heatmap_acceptance.py`）：
  head 4485 passed / 基线 4477 passed（+8），其余 1 failed + 4 skipped +
  12 errors 在 head 与基线同数；`test_viewer*` 的环境性失败来自本工作区未构建
  `web/viewer/dist` / 浏览器，不是本次回归（见 §9）；
- `pixi run lint`、`pixi run docs:fences:check`、`pixi run docs:upstream-map:check`、
  `pixi run gate:imports` 通过；
- `pixi run gate:pyodide:heatmap` 通过（4/4 逐字节一致）；
- `pixi run gate:pyodide`（既有全量 case 门禁）通过：549/549 case、0 failed、
  4,858,753 B IR、diff none；未改 `ggcore` / `ggio` 的编码路径与既有 `docs/cases`。

## 9. 最终实测记录（本 PR head）

以下数字在本 PR 最终提交上复跑（环境：pixi default / refs-ext-heatmap）：

| 命令 | 结果（本 PR head 实测；基线 = 不含新增 `tests/test_heatmap_acceptance.py`） |
| --- | --- |
| `pixi run test` | head **4485 passed / 1 failed / 4 skipped / 12 errors**；基线 **4477 passed / 1 failed / 4 skipped / 12 errors**（+8 条新增验收测试）。那 1 failed + 12 errors 全是 `tests/test_viewer*.py` 对未构建 `web/viewer/dist` 的环境性依赖（本工作区未跑 `viewer:build` / `viewer:browsers`），head 与基线数量相同，不是本次回归 |
| `pixi run lint` | `ruff check . && ruff format --check .`：All checks passed（1054 files already formatted） |
| `pixi run docs:fences:check` | 78 个 Markdown 文件，618 行围栏，0 处未闭合，0 处代码块内标题 |
| `pixi run docs:upstream-map:check` | 表里 113 模块 / 源码 108（95 已实现 / 18 部分实现 / 0 刻意不做）；双向一致 |
| `pixi run gate:imports` | 108 file(s) ok |
| `pixi run docs:links -- --offline` | 本地 64/64、命令 104/104、失败 0（外链 skip 21） |
| `pixi run snapshots:check` | **total=311 imported=311 gaps=0**（仓库现行清单口径；issue 描述写 314，以工具实测清单 311 为准） |
| `pixi run gate:pyodide:heatmap` | 4/4 逐字节一致（合计 147,849 B / 1,221 节点） |
| `pixi run gate:pyodide:heatmap:selftest` | selftest: pass（注入一位差异被检出） |
| `pixi run gate:pyodide`（既有全量门禁） | 冒烟 1,848 B / 477 B edge 逐字节一致；**549/549 case，0 failed，4,858,753 B IR**，diff none（两端 sha256 `2e1b65b6af6a6837…`） |
| `pixi run examples:heatmap:complex:check` | 四图 IR 91,948 / 52,638 / 74,056 / 3,027 B，均 ≤512 KiB；PNG/SVG 两次逐字节相同 |
| `pixi run examples:heatmap:parity:check` | check: pass（11 case，T2 6 / T3 5，几何 Δ 全 0.0000 pt） |
