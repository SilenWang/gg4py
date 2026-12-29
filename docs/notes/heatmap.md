# 复杂热图（`gg4py.heatmap`）：路线、边界与首期功能清单

状态：stage 1 骨架（SIL-1428）、stage 2 单热图核心（SIL-1432）、stage 3 注释
轨道（SIL-1430）、stage 4 多热图拼接（SIL-1425）、stage 5 图例（SIL-1426）、
stage 6 图层期装饰（SIL-1429）、stage 7 计算 helper / 默认聚类（SIL-1427）与
stage 8 验收 / 分支汇总（SIL-1431）已落地。实现与验收资产只在 `gg4py-heatmap`
分支；逐项实测数字、R ComplexHeatmap 2.26.1 对拍、CPython / Pyodide 同源、
IR 预算与已知边界见 [`docs/notes/heatmap-acceptance.md`](heatmap-acceptance.md)。

来源：SIL-1423 调研与 SIL-1424 路线（用户于 2026-12-29 确认）。本文件是该路线的
落盘版本；范围、计算边界、实现路线、分支约束、本期不做清单与首期功能清单以
SIL-1424 描述为准，若后续需要调整，先改 issue 再同步本文件。

## 1. 目标与边界

在 gg4py 里绘制 **ComplexHeatmap 级别**的复杂热图（视觉与功能覆盖），并且：

- **不复刻其 grid 实现路径**：不新建 grid 子系统，不做 ComplexHeatmap API 克隆；
- **不引入不符合 grammar of graphics 的新语法**：不新增 layer 类型，不改 IR、
  渲染器与注册表语义；
- **不改变 `main` 的公开语义**与 ggplot2 4.0.3 对等 API 面；
- 返回对象是**标准 `ggplot` / `Patchwork`**，调用方可以继续 `+ theme()` /
  `+ geom_*()` / `+ guides()` / `|` / `/` 修改或拼接。

高层 helper 采用 **ggheatmap 式**写法：输入矩阵 / DataFrame-like，输出一张由
标准 `ggplot + geom_* + scale_* + theme_*` 与组合运算符拼起来的图；树、注释轨道、
切片、图例等组件都只是普通的小图或普通图层。

## 2. 本期不做清单

- OncoPrint、UpSet、pheatmap 兼容封装、3D 热图（Heatmap3D / bar3D）、
  交互（InteractiveComplexHeatmap）、基因组轨道体系（GRanges / EnrichedHeatmap）。
- 不复刻 `decorate_*` 的 draw 后追加语义；不支持 `cell_fun` / `layer_fun`
  的绘制期闭包（装饰改为图层期 / 组装期）。
- 注释轨道中的 `horizon`、`zoom` / `link`、`textbox` **本期直接后置**（stage 3
  登记，不在首期 13 种类型内；对拍 / 复现留给后续阶段，如要做再单独开 issue）：
  - `horizon`：需要按数值带做多层裁剪叠加（同一轨道内重复铺色 + 基线偏移）的
    绘制期语义，现有 `geom_*` / `coord_*` 不能直接表达；只能靠自定义 `Geom`
    （stage 6 / SIL-1429 的范围）或在数据准备里伪造成多图层，收益低、与
    「不新增 layer 类型」边界拉扯。
  - `zoom` / `link`：需要跨 panel 的联动坐标或绘制期连线（draw 后语义），与
    「切片用 composition 子图、不复刻 `decorate_*` 的 draw 后追加」边界冲突；
    单图静态导出里没有可执行的缩放交互目标。
  - `textbox`：需要随区域自动换行的富文本框模型（grid grob 排版），仓库现有
    `ggshape` 只提供文本度量、没有段落 / 换行盒模型；用 `geom_text` 近似会与
    ComplexHeatmap 的盒子几何不可对拍。
- 统计推断：显著性检验、p 值、多重比较一律不在 gg4py 内实现，沿用
  `annotate_signif()` 的现有边界（`p` / 星号 / 文案由调用方给）。
- 不引入 scipy / sklearn / pandas 作为内核依赖；`ggcore` 依赖白名单不变
  （stdlib + numpy + cbor2 + contourpy）。

## 3. 计算边界

允许的只有**图形布局 / 数据准备类计算**，且只纳入 numpy 能解决的部分：

| 类别 | 本期允许 | 口径 |
| --- | --- | --- |
| 距离 | `dist` 常用 metric（euclidean、manhattan、maximum、canberra、binary、minkowski 等） | 默认值与参数口径对齐 R `stats::dist` |
| 聚类 | `hclust` 常用 method（complete、average、single、ward / ward.D2、mcquitty、median、centroid 等） | 默认值与 tie-break 对齐 R `stats::hclust` |
| 切分 | `cutree`（k / h） | 复用 `ggcore.layout.heatmap.cutree`，与 R `stats::cutree` 一致 |
| kmeans | 最小确定性实现 | 用于 `row_km` / `column_km`；种子与初始化口径写清 |
| 布局 | 叶序、缝隙、tile / 轨道坐标、注释与图例排版、百分比等 | 只做摆位，不改 IR / 渲染器 |

硬约束：

- 调用方可以**传入预计算 linkage / order / 分组**，helper 直接使用，不重新聚类；
- numpy 解决不了的 metric / method 本期不做，并在 stage 7 文档登记；
- **不做统计推断**；描述性变换（行列 z-score、密度估计等）优先由调用方给或复用
  既有 `stat_*`，不在 heatmap 模块里另写统计模型。

## 4. 实现路线

- **ggheatmap 式高层 helper**：公共入口在 `gg4py.heatmap`，返回标准 `ggplot` /
  `Patchwork`，不返回自定义绘图对象。
- **组件拼装复用现有能力**：
  - `composition`：`wrap_plots`、`|`、`/`、`plot_layout(widths, heights)`、
    `insert_left/right/top/bottom`、`set_panel_spacing`、`guides="collect"`、
    `guide_area()`、`set_guide_area`、`set_guide_layout`、`align_scales()`；
  - `ggcore/layout/heatmap.py`：叶序、cutree 切片、缝隙与 tile / 轨道坐标；
  - `ggcore/layout/tree.py`：矩形 / 圆形 / 斜向树坐标 + `geom_segment`；
  - `guide_custom` 与自定义 key glyph、自定义 `Geom`；
  - `geom_raster` / `annotation_raster` / `geom_image`；
  - `ggshape` 文本度量（用于尺寸权重估算）。
- **切片用 composition 子图拼装**，不用 facet。
- **不新增 layer 类型、不改 IR、不改渲染器、不改注册表语义**。若某个视觉元素
  现有 `geom_*` 表达不了，优先用已有 geom + 坐标 / 数据准备，或在图层期用自定义
  `Geom`（stage 6），而不是登记新 layer。

## 5. 模块形态与命名

### 5.1 对现有扩展包形态的评估

仓库现有包按职责分层：

| 包 | 职责 | 与 heatmap helper 的关系 |
| --- | --- | --- |
| `ggcore` | grammar 内核、布局、IR；只依赖 numpy（X1 白名单） | 被调用方；不能反向 import `ggio` 或高层 helper |
| `ggio` | DataFrame-like → `ColumnTable` 的输入适配层 | 被调用方；不是绘图 helper 的归属层 |
| `ggshape` | 文本度量 | 被调用方 |
| `ggskia` | skia 渲染后端 | 不直接依赖 |
| `ggdiff` | 参考图对比 | 不直接依赖 |
| `gg4py` | 顶层投影（`ggcore.plot` 注册表）+ 子命名空间（`io` / `ir` / `diff`）+ 转发模块（`datasets` / `cli`） | 用户入口；子命名空间已有惰性转发先例 |

结论：**选择 `gg4py.heatmap` 惰性子命名空间**，实现放在
`src/gg4py/heatmap/`，不进 `gg4py.__all__`。

- 不选 `ggio.heatmap`：`ggio` 的职责是输入适配，把会 imports composition /
  layout 的高层 helper 放进去会模糊边界，也让 `ggio` 反向依赖更多绘图组件。
- 不选 `ggcore.heatmap`：`ggcore` 是 numpy-only 内核，不能 import `ggio`，
  也不该承载面向用户的 helper。
- 不新建顶层 `ggheatmap` 包：stage 1 没有独立发布 / 独立安装的需求；新增第六个
  wheel 包会牵动 `pyproject.toml`、Pyodide 挂载树、wheel 自检与 upstream-map
  门禁。若后续 heatmap 成熟到需要独立分发，再提升为 `src/ggheatmap`，由
  `gg4py.heatmap` 继续转发，公开入口不变。
- 与 `gg4py.io` / `gg4py.ir` / `gg4py.diff` 同级：首次访问 `gg4py.heatmap` 时才
  导入，`import gg4py` 不加载 heatmap 实现；`gg4py.__all__` 投影保持不变，
  不污染 ggplot2 4.0.3 对等公开面。

### 5.2 模块布局（骨架）

```
src/gg4py/heatmap/
    __init__.py     # 公共入口与 __all__（五个公开名字，保持惰性子命名空间）
    _errors.py      # HeatmapError
    _matrix.py      # 输入归一（numpy / dict / pandas / Arrow）、subset 与显式 order
    _scales.py      # color_ramp2() 与连续 / 离散色标的共享构造
    _single.py      # 单热图核心：layout/heatmap 坐标 + composition 子图拼版
    _annotations.py # 注释轨道：AnnotationTrack、13 种轨道类型与面板编译
    _list.py        # 多热图拼接：共享行 / 列框架、顺序统一、只拼注释、尺寸权重
    _legend.py      # 图例归一与 guide 映射（stage 5：colourbar / legend / guide_custom）
    _decorations.py # 图层期装饰（stage 6：标准 Layer 归一、data/cell/panel 坐标映射）
docs/notes/heatmap.md
tests/test_heatmap_skeleton.py
tests/test_heatmap_single.py
tests/test_heatmap_annotation.py
tests/test_heatmap_list.py
tests/test_heatmap_legend.py
tests/test_heatmap_decoration.py
```

后续阶段只在本包内增加模块（如矩阵准备、色标、树、切片、注释轨道、拼接、图例），
不新增顶层包名；`gg4py/__init__.py` 只需要把 `heatmap` 留在 `_SUBMODULES`。
stage 7（SIL-1427）的纯 numpy 计算 helper 落在内核 `src/ggcore/cluster.py`
（`dist` / `hclust` / `kmeans`；`cutree` 仍复用 `ggcore/layout/heatmap.py`），
由 `gg4py.heatmap` 公开转发，不新增第六个 wheel 包。

### 5.3 公共入口与 API 边界

`import gg4py; gg4py.heatmap`（或 `from gg4py import heatmap`）后可用：

| 入口 | 签名约定 | 返回 | 所属阶段 |
| --- | --- | --- | --- |
| `ggheatmap(data, *, ..., annotation=None, decorations=None, legend=None)` | 单张热图的总入口；矩阵 / DataFrame-like 输入，关键字参数覆盖行列顺序、聚类、切分、标签、色标、尺寸、注释挂载、图层期装饰、图例与主题；`decorations=` 接受标准 `Layer` / 选项 dict / 序列（见 §5.8），`legend=` 接受 bool / 方位字符串 / `Guide` / 选项 dict（见 §5.7） | 标准 `ggplot` 或 `Patchwork` | stage 2 已实现单热图核心；stage 3–6 扩展注释轨道 / 拼接 / 图例 / 装饰 |
| `heatmap_annotation(data, *, type="simple", name=None, side="top", ..., legend=True, decorations=None)` | 单条注释轨道（`HeatmapAnnotation` 等价 helper）；`type` 取 simple / points / lines / barplot / boxplot / histogram / density / text / numeric / image / block / empty / summary；`name` 是默认图例标题，`legend=` 与 `ggheatmap` 同一套选项（见 §5.7），`decorations=` 与 `ggheatmap` 同一套装饰取值（见 §5.8） | `AnnotationTrack`（`.plot` 是标准 `ggplot`） | stage 3 已实现；stage 5 扩展轨道图例选项；stage 6 追加装饰入口 |
| `AnnotationTrack` | 轨道对象（`type` / `name` / `side` / `axis` / `size_pt` / `n` / `decorations` / `plot` 与 `with_size()` / `with_side()` / `+`）；见 §5.5 / §5.8 | 可挂到 `ggheatmap(annotation=...)` 或 `insert_*` | stage 3 已实现；stage 6 追加 `decorations` |
| `ggheatmap_list(*items, *, direction="horizontal", align_rows=True, widths=None, heights=None, guides=None, row_order=None, column_order=None)` | 多热图横向 / 纵向拼接、行对齐、只拼注释、尺寸权重；`guides=` 在 stage 4 模式下追加选项 dict（`mode` / `area` / `layout`），见 §5.7 | 标准 `Patchwork` | stage 4 已实现；stage 5 扩展多图例排布 |
| `color_ramp2(colors, values=None, *, space="Lab", ...)` | `colorRamp2` 等价 helper，供 `ggheatmap(color=...)` 与注释轨道色标使用 | 标准 `ggcore.components.Scale`（`fill_gradientn`） | stage 2 已实现 |
| `dist(x, method="euclidean", *, p=2.0)` | R `stats::dist` 六种 metric（euclidean / maximum / manhattan / canberra / binary / minkowski）；默认值、NA 缩放与 `p` 口径对齐 R 4.5.3 | `(n, n)` 对称 float64 矩阵（= `as.matrix(dist(x))`） | stage 7 已实现 |
| `hclust(d, method="complete", *, labels=None)` | R `stats::hclust` 八种 method（ward.D / single / complete / average / mcquitty / median / centroid / ward.D2）；逐行移植 `hclust.f`，tie-break / 叶序对齐 R | R `hclust` 口径 dict（`merge` / `height` / `order` / `labels` / `method`），可直接喂 `ggheatmap(cluster_rows=...)` / `cutree()` | stage 7 已实现 |
| `kmeans(x, k, *, seed=0, n_init=10, max_iter=100, tol=1e-6)` | 确定性 Lloyd + k-means++（种子 / 初始化口径见 §5.9.3） | dict（`cluster` / `centers` / `size` / `withinss` / `totss` / `tot_withinss` / `betweenss` / `iter` / `seed` / `k`） | stage 7 已实现 |
| `cutree(tree, *, k=None, h=None)` | 复用 `ggcore.layout.heatmap.cutree`；新增接受 `Tree` / linkage / `hclust()` 返回的 dict | `(n,)` int64 簇号（1-based） | stage 2 已实现布局侧；stage 7 公开转发 |
| `HeatmapError` | 非法输入 / 冲突参数的显式异常 | `ValueError` 子类 | stage 2 起 |

边界规则：

- `ggheatmap()` / `ggheatmap_list()` 返回**标准 `ggplot` / `Patchwork`**，
  `color_ramp2()` 返回标准 scale；`heatmap_annotation()` 返回轨道载体
  `AnnotationTrack`，其 `.plot` 是**标准 `ggplot`**（stage 3 把轨道载体的公开面
  写死，见 §5.5）。不新增 layer 类型、不改 IR 节点类型。
- `gg4py.heatmap` 不进入 `gg4py.__all__`，也不注册新的 `geom_*` / `stat_*` /
  `scale_*` 名字到注册表；需要自定义绘制时走 stage 6 的图层期 / 自定义 `Geom`
  约定。
- stage 1–8 的公共入口均已落地，没有 `NotImplementedError` 占位；导入与契约由
  `tests/test_heatmap_skeleton.py` 守住，跨阶段验收见
  [`heatmap-acceptance.md`](heatmap-acceptance.md)。
- 新增关键字参数保持 keyword-only，避免锁死位置参数；稳定参数的完整清单在
  stage 2–6 实现时补进本节与 docstring（stage 4 见 §5.6，stage 5 见 §5.7，
  stage 6 见 §5.8，stage 7 见 §5.9）。stage 5 / stage 6 都不新增公共名字；
  stage 7 只为计算 helper 追加四个名字：`gg4py.heatmap.__all__` 与
  `tests/test_heatmap_skeleton.py::EXPECTED_PUBLIC` 从同一组 6 个名字扩展为
  10 个（`cutree` / `dist` / `hclust` / `kmeans`），仍不进 `gg4py.__all__`。

### 5.4 stage 2 单热图核心的稳定参数与边界

`ggheatmap` 的完整 keyword-only 参数清单（stage 2 落定，后续阶段只追加）：

| 类别 | 参数 |
| --- | --- |
| 色标 | `color`、`na_color`（连续：颜色序列 / `color_ramp2()` / `scale_fill_*`；离散：dict 或颜色序列） |
| 顺序 / 聚类 | `cluster_rows`、`cluster_columns`（`bool` / `Tree` / linkage / `{"merge", "height"}` / `hclust()` 返回值）、`row_order`、`column_order` |
| 切分 | `row_split`、`column_split`（`k` / `h` / 分组序列 / 顺序分组列表 / dict）、`row_km`、`column_km`（k-means 分组，stage 7）、`row_split_titles`、`column_split_titles`、`gap_pt`、`border`、`border_colour`、`border_linewidth` |
| 标签 / 标题 | `row_names`、`column_names`、`row_labels`、`column_labels`、`subset`、`row_names_side`、`column_names_side`、`row_names_rot`、`column_names_rot`、`row_names_colour`、`column_names_colour`、`row_title`、`column_title`、`row_title_side`、`column_title_side`、`row_title_rot`、`column_title_rot`、`label_size`、`title_size`、`row_names_width`、`column_names_height` |
| 尺寸 / raster | `width`、`height`（**热图本体** pt，与 `ggcore.layout.heatmap` 同单位）、`cell_size`、`use_raster` |
| 树 | `row_tree_style`、`column_tree_style`（`rectangular` / `diagonal` / `circular`）、`row_tree_width`、`column_tree_height`、`tree_colour`、`tree_linewidth` |
| 注释轨道（stage 3 起） | `annotation`（单个 `AnnotationTrack` 或它的序列；按轨道自身的 `side` 挂载，见 §5.5） |
| 图例（stage 5 起追加） | `legend`（bool / 方位字符串 / `Guide` / 选项 dict；见 §5.7） |
| 装饰（stage 6 起追加） | `decorations`（标准 `Layer` / 选项 dict / 序列；见 §5.8） |
| k-means 切片（stage 7 起追加） | `row_km`、`column_km`（正整数；k-means 分组即切片，见 §5.9.4） |

行为口径（stage 2）：

- **输入**：numpy 二维数组 / dict of arrays（列 → 一维数组）/ pandas.DataFrame（index → 行标签、columns → 列标签）/ pyarrow.Table / `ColumnTable`。数值 dtype 走连续色标；字符串 / 布尔等走离散色标，离散水平默认按 R `factor()`（字符串字典序、数值数值序），带 `None` / NaN 的格子映射到 `na_color`。导入与构图不拉 pandas / pyarrow / skia（`tests/test_heatmap_single.py` 用 import blocker 守）。
- **树**：`cluster_*=True` 且没有显式顺序时按 R 4.5.3 默认口径现算
  `hclust(dist(x), method="complete")`（行方向对矩阵本身、列方向对转置；
  欧氏距离 + complete linkage，与 `stats::hclust` / `pheatmap` 的默认一致）；
  也可传调用方预计算 linkage / `Tree` / `{"merge", "height"}` / `hclust()`
  返回值。坐标走 `ggcore.layout.heatmap.heatmap_layout` 与
  `ggcore.layout.tree` 的三种投影；矩形 / 斜向树的叶位与 tile 中心逐位相等
  （`tests/test_heatmap_single.py` 断言 0 偏差），圆形树在树格内按圆周投影、
  只保证叶的**角序**与 `hclust$order` 一致（不做线性 y 对齐）。单观测不画树；
  全缺失行 / 非有限值让默认距离出 NaN 时显式报 `HeatmapError` 并给出旁路
  （§5.9.4）。
- **顺序**：显式 `row_order` / `column_order` 接受索引或标签的完整排列；没有树时按该顺序排列矩阵（`layout` 自然序），有树时显示序来自 `tree.leaf_order()`。树与显式顺序同时给出报错；显式顺序优先于 `cluster_*=True` 的自动聚类（不画树）。
- **切分**：`k` / `h` 用 `ggcore.layout.heatmap.cutree` + `find_gaps`（与 `tests/fixtures/heatmap_cutree.json` 的 R 4.5.3 夹具逐位一致）；调用方分组在无树时可用，有树时报错（请改 `k` / `h`，或 `cluster_*=False`）。`row_km` / `column_km` 是 k-means 分组切片（§5.9.4）。切片按 composition 子图网格拼装，**不用 facet**；切片顺序 = 树序上的簇顺序或分组的给定顺序；切片标题默认分组名 / `Cluster k`；缝隙是真实坐标留白（`gap_pt`，默认 4 pt，与 `layout/heatmap.py` 的 `DEFAULT_GAP_PT` 一致）。
- **对齐与拼版**：每个子图的 `coord_cartesian` 范围与它在 composition 网格里的宽度 / 高度权重取同一段 pt 数（含 gap）；`theme_void()` + 零 panel margin + `guides="collect"` 让 panel 恰好占满格子，同一行 / 列的 body / 树 / 标签子图严格对齐。`border=True` 在每个切片本体四周画 4 条 `geom_segment` 边框。
- **raster**：`use_raster=True` 走 `geom_raster`，`False` 走 `geom_tile`，`None` 按格子数 ≥ 2000 自动选 raster；切片内单行 / 单列的子图自动回落 tile（等距像素在单格上无法定尺寸）。
- **标签 / 标题**：行列标签可放右 / 左、下 / 上并设旋转；总体 `row_title` / `column_title` 作为外侧条带 nesting 拼到网格外（不改变内部网格比例），旋转默认行 0°、列 90°；默认字号 10 pt / 12 pt。
- **图例**：stage 2 支持 `legend=None/True`（收集后的默认色标图例）与 `legend=False`（隐藏）；stage 5 追加非 bool 形态（方位 / `Guide` / 选项 dict、多图例二维排布与 `guide_custom` 兜底），见 §5.7。

### 5.5 stage 3 注释轨道的稳定 API 契约

这一节是 **stage 3（SIL-1430）写死的公开面**，stage 4（SIL-1425，只拼注释与行
对齐）与 stage 5（SIL-1426，图例排布）按它实现，不再改形态。

#### 5.5.1 轨道对象

`heatmap_annotation(data, *, type="simple", name=None, side="top", colors=None,
size=None, labels=None, na_color="#DDDDDD", limits=None, legend=True, **kwargs)`
返回不可变的 `AnnotationTrack`：

| 字段 / 方法 | 含义 |
| --- | --- |
| `type` | 13 种轨道类型之一（`simple` / `points` / `lines` / `barplot` / `boxplot` / `histogram` / `density` / `text` / `numeric` / `image` / `block` / `empty` / `summary`） |
| `name` | 轨道名；色标图例的标题 |
| `side` | `top` / `bottom`（注释列）或 `left` / `right`（注释行） |
| `axis` | 由 `side` 推出：`top` / `bottom` → `column`，`left` / `right` → `row` |
| `size_pt` | 轨道厚度（pt，与 `ggheatmap()` 的 width / height 同单位）；默认值见 5.5.2 |
| `n` | 轴位个数（列轨道的列数 / 行轨道的行数）；`empty` 为 `None`（不限） |
| `values` | 归一后的数据：一维 float / object 数组，或 `(n, k)` float64（分布类），或图片源元组，或 `None`（empty） |
| `numeric` / `levels` | 分类 / 数值信息；`simple` / `block` 用 `levels` 保持与主热图一样的 R `factor()` 水平序 |
| `scale` | 轨道自己的 `fill` 标度（`simple` / `numeric` / `block`） |
| `labels` | 调用方给的轴位标签（元数据，默认 `None`；长度必须等于 `n`） |
| `legend` | 是否保留轨道图例；stage 5 起可为图例选项（方位 / `Guide` / dict，见 §5.7） |
| `decorations` | 归一后的图层期装饰（stage 6 / §5.8；随轨道重编译与重排） |
| `plot` | 标准 `ggplot`；独立坐标系口径见 5.5.4 |
| `with_size(size_pt)` | 改厚度并重编译 `.plot`，返回新轨道（会丢弃之前靠 `+` 追加的图层 / 主题修改） |
| `with_side(side)` | 改挂载位置（同时换 `axis`）并重编译 `.plot`，返回新轨道（同上） |
| `track + theme(...)` / `+ geom_*()` | 作用在 `.plot` 上，返回新轨道（原轨道不变） |

`ggheatmap(annotation=...)` 接受：`None`、单个 `AnnotationTrack`、或
`AnnotationTrack` 的序列（list / tuple / 生成器）。别的类型（包括 dict、裸
`ggplot`）报 `HeatmapError`。

#### 5.5.2 每条轨道接什么数据（`type` 契约）

轴位 = 所注释轴上的一个位置：列轨道对应主热图的一列，行轨道对应一行。所有
类型都接受可迭代数据（含 NaN / None 缺失）；`labels` 是可选轴位标签元数据。
`(n, k)` 分布类允许不等长样本（按 NaN 补齐）。

| `type` | 数据形态 | 可选关键字（拼错报 `HeatmapError`） | 默认厚度 pt | 渲染（标准 geom） |
| --- | --- | --- | --- | --- |
| `simple` | 一维序列，一个轴位一个值（数值走连续色标；字符串 / bool 走离散色标） | `colors`、`na_color`、`limits`（连续） | 14 | `geom_tile` |
| `points` | 一维数值序列 | `point_size=1.5`、`colour="#333333"`、`alpha=1.0`、`limits` | 14 | `geom_point` |
| `lines` | 一维数值序列（按轴序连成折线） | `colour`、`linewidth=0.5`、`points=False`、`point_size`、`limits` | 14 | `geom_path`（+ `geom_point`） |
| `barplot` | 一维数值序列（从 `baseline` 起画矩形） | `fill="#BEBEBE"`、`colour=None`、`baseline=0.0`、`limits` | 20 | `geom_rect` |
| `boxplot` | `(n, k)` 数值（每个轴位 k 个观测；可不等长） | `fill="#FFFFFF"`、`colour="#333333"`、`linewidth=0.5`、`width=0.6`、`coef=1.5`、`outlier_size=1.5`、`limits` | 20 | `geom_rect` + `geom_segment` + `geom_point`（type 7 分位 + 1.5×IQR 须线，与 `stat_boxplot` 同口径） |
| `histogram` | `(n, k)` 数值 | `bins=10`、`fill`、`colour=None`、`height_fraction=0.9`、`normalize="global"\|"group"`、`limits` | 20 | `geom_rect`（每轴位一根直方条，沿值轴分箱、沿轴位中心对称展开频数） |
| `density` | `(n, k)` 数值 | `fill`、`colour=None`、`linewidth=0.5`、`bw="nrd0"`、`adjust=1.0`、`n=64`、`height_fraction=0.9`、`limits` | 20 | `geom_polygon`（核密度走 `ggcore.stat_longtail` 的 R `stats::density()` 复刻） |
| `text` | 一维序列（转字符串，缺失记 `""`） | `font_size=8.0`、`colour="#333333"`、`angle=0.0` | 14 | `geom_text` |
| `numeric` | 一维数值序列（色块 + 数值文案） | `colors`、`na_color`、`format="{:.2f}"`、`font_size=8.0`、`text_colour`、`show_value=True`、`limits` | 14 | `geom_tile` + `geom_text` |
| `image` | 图片源序列（路径 / bytes / `ggio.image.Image`；单个源按 `n=1`） | `interpolate=True` | 20 | `geom_image`（每个轴位一个图层，铺满该格） |
| `block` | 一维分组序列（相邻同值合并成一个矩形块） | `colors`、`na_color`、`show_label=True`、`font_size=8.0`、`text_colour`、`border=None` | 14 | `geom_rect` + `geom_text`（`fill` 映射分组，图例按 `levels`） |
| `empty` | 不接数据（必须是 `None`） | （无） | 8 | 空面板占位 |
| `summary` | `(n, k)` 数值或一维数值（按 `group` 汇总） | `group=None\|"index"\|序列`、`stat="mean_sd"\|"mean"\|"median"\|"median_iqr"\|"count"`、`font_size=8.0`、`colour`、`digits=2`、`sep="\n"` | 20 | `geom_text`（描述统计文案；不做统计推断） |

行为口径：

- 轨道**不做聚类**；主热图的最终行列顺序（`row_order` / `column_order`）与
  轴方向 limits 由 `ggheatmap(annotation=...)` 统一给出（默认聚类留给 stage 7）。
- 轨道厚度方向的「数值轴」（`points` / `lines` / `barplot` / `boxplot` /
  `histogram` / `density`）用数据值域当 limits：`points` / `lines` / `boxplot`
  两端各留 5% 余量（常量数据 ±0.5）；`barplot` 强制包含 `baseline`；
  `histogram` / `density` 用观测值域（`low..high`）；显式 `limits=(low, high)`
  优先。其余类型的厚度方向是 `0..size_pt` 的分类带。
- `histogram` / `density` 的频数 / 密度峰值按 `height_fraction × cell_span` 映射
  到轴位带宽（列轨道的 `cell_span` 是格子宽、行轨道是格子高）；`normalize="global"`
  下所有轴位共用一个全局峰值。
- `simple` / `numeric` / `block` 的 `colors` / `na_color` 含义与 `ggheatmap` 一致
  （dict / 颜色序列 / `Scale` / `color_ramp2()`）。
- 每种类型只接受自己表里的关键字；未知参数报 `HeatmapError`，不静默忽略。

#### 5.5.3 挂载位置与对齐

- `ggheatmap(annotation=track 或 [tracks])`：每条轨道按自身 `side` 进入网格——
  `top` / `bottom` 轨道占本体列范围的一行（与列切片对齐），`left` / `right`
  轨道占本体行范围的一列（与行切片对齐）。同一侧多条轨道按**声明序由内向外**
  排（第一条最贴近热图本体）。
- 对齐规则（与主热图逐位一致）：轨道在轴方向的 limits = 同一切片的本体面板
  limits（含切片 gap），轴位坐标 = `ggcore.layout.heatmap` 的 tile 中心；列/
  行切分时每条轨道按切片各出一个面板，缝隙与本体切片一致。轨道 `n` 必须等于
  主热图对应轴的轴位数（`nrow` / `ncol`），否则报 `HeatmapError`；`empty` 不限。
- 轨道与本体共用同一个 `ggcore.composition` 网格，`PreparedHeatmap.cells` 里
  的轨道格带 `kind="annotation_<side>"`、`track=<type>`、`track_name`、
  `track_side` 与 `geom`。
- 轨道图例只做到「**可被 `guides="collect"` / `guide_area()` 收集**」：
  `simple` / `numeric` / `block` 的图例标题取轨道 `name`；热图外层网格把收集到
  的图例放到顶层 guide-box；`set_guide_area(plot, "right" / "bottom" / ...)`
  可把收集后的 guide-box 放进 guide area。stage 5（SIL-1426）在其上追加轨道
  图例选项、二维排布与 `guide_custom` 兜底，见 §5.7（不改本节形态）。
- 返回的 `Patchwork` 可继续 `+ theme(...)`；轨道对象可 `+ theme(...)` /
  `+ geom_*()`（作用在 `.plot` 上）。`legend=False` 关闭该轨道图例。

#### 5.5.4 独立使用与 stage 4 的「只拼注释」载体

每条轨道的 `.plot` 本身就是标准 `ggplot`，用**轴位索引坐标**：

- 列轨道：`x = 0..n-1`（每格宽 1），`xlim = (-0.5, n-0.5)`；厚度方向
  `ylim = (0, size_pt)`（数值轨道是数据值域）。
- 行轨道：自顶向下 `y = n-1..0`，`ylim = (-0.5, n-0.5)`；厚度方向
  `xlim = (0, size_pt)`（数值轨道是数据值域）。

因此：

- **只拼注释（stage 4）**：同一轴、同一 `n` 的多条轨道直接
  `wrap_plots([t1.plot, t2.plot, ...], ncol=1, heights=[t.size_pt, ...], guides="collect")`
  即可按索引逐位对齐；`labels` / `n` / `axis` 留在轨道对象上供 stage 4 排版。
- `insert_left/right/top/bottom(data, track.plot, width=track.size_pt)`
  （top/bottom 用 `height=track.size_pt`）是允许的载体形态：轨道 `.plot` 是标准
  `ggplot`，宽度 / 高度权重就是轨道厚度（pt，与热图网格的权重同单位）。要按
  主热图行列顺序对齐时优先用 `ggheatmap(annotation=...)`（内部按显示序重编译）。

#### 5.5.5 本期验证口径与后置项

- 几何：轨道格与本体格的切片 limits **逐位相等**（偏差 0.0 pt）；R 产物
  `tests/fixtures/heatmap_cutree.json`（R 4.5.3 `hclust` + `cutree`）与
  `examples/sil1209/refs/heatmap-pheatmap.csv`（R pheatmap 1.0.13 的 36 行 /
  10 列叶序）用于锚定切分与顺序。
- 像素：离散矩阵 + 顶部 simple 轨道渲染 PNG，按绝对网格坐标采样轨道格与本体格
  中心，命中精确 RGB（`tests/test_heatmap_annotation.py`）；13 种类型逐个渲染成图。
- **ComplexHeatmap 参考图对拍（stage 8 / SIL-1431 已补齐）**：独立
  `refs-ext-heatmap` 环境（R 4.5.3 + `bioconductor-complexheatmap` 2.26.1）
  生成 `tests/fixtures/complexheatmap_parity.json` 与
  `examples/heatmap/refs/*.png`；`simple` 轨道的几何 / RGB 逐格一致，整套注释
  版面因 R 多 2 pt 间距记 T3，详见 [`heatmap-acceptance.md`](heatmap-acceptance.md) §3。
- `horizon` / `zoom` / `link` / `textbox` 的后置原因登记在 §2。

### 5.6 stage 4 多热图拼接与行对齐的稳定参数表

这一节是 **stage 4（SIL-1425）** 写死的 `ggheatmap_list()` 公开面；stage 5
（SIL-1426，图例）按它继续，不改形态。

#### 5.6.1 参数表

```text
ggheatmap_list(
    *items,
    direction="horizontal",   # "horizontal"（并排）| "vertical"（上下）
    align_rows=True,          # True：共享框架 + 统一顺序 / 尺寸；False：整图拼接
    widths=None,              # 横向拼接 / 行轨道的组件权重
    heights=None,             # 纵向拼接 / 列轨道的组件权重
    guides=None,              # None -> "collect"；或 "auto" / "collect" / "keep"
    row_order=None,           # 横向拼接的共享行顺序（标签或索引的完整排列）
    column_order=None,        # 纵向拼接的共享列顺序（标签或索引的完整排列）
    **kwargs                  # 未知参数一律 HeatmapError
)
```

| 参数 | 稳定口径 |
| --- | --- |
| `*items` | `ggheatmap()` **直接返回**的 `ggplot` / `Patchwork`；或全部是 `AnnotationTrack`（只拼注释）。经 `+` / `|` / `/` 修改后的对象丢失拼版配方，报 `HeatmapError`。注释轨道与热图不能混在同一列表里（挂到主热图用 `ggheatmap(annotation=...)`）。 |
| `direction` | `horizontal` 并排、`vertical` 上下。只拼注释时方向由轨道 `axis` 决定（列轨道 `ncol=1` 纵向堆叠、行轨道 `nrow=1` 横向并排），`direction` 不参与判断。 |
| `align_rows` | `True`（默认）合并共享框架并统一共享轴顺序 / 本体尺寸；横向的共享轴是**行**（y），纵向的是**列**（x）。`False` 时不做框架合并，直接 `wrap_plots()` 各热图的最终 `plot`（保留各图总体 `row_title` / `column_title`）。 |
| `widths` | 横向拼接（或行轨道）的组件权重，长度 = 热图数 / 轨道数、均为正数；省略时：横向热图用各图 `grid_width`（标签槽位换成 §5.6.3 的文本度量），行轨道用 `size_pt`。 |
| `heights` | 纵向拼接（或列轨道）的组件权重，语义与 `widths` 对称。传错方向（横向给 `heights`）报 `HeatmapError`。 |
| `guides` | `None` 等同 `"collect"`（本阶段的目标形态）；`"auto"` / `"collect"` / `"keep"` 原样交给组合层。 |
| `row_order` / `column_order` | 共享轴顺序；横向用 `row_order`、纵向用 `column_order`（给错方向报错）。省略时取第一张热图的**显示序**（可能是树序 / 调用方顺序）；`align_rows=False` 时不允许。 |
| `**kwargs` | 拼错参数报 `HeatmapError`，不静默忽略。 |

`ggheatmap_list()` 只返回标准 `Patchwork`，不新增 layer、不改 IR / 渲染器 /
注册表语义；返回对象可继续 `+ theme()`、`|`、`/` 或交给 `ggsave()`。

#### 5.6.2 共享框架与行对齐（`align_rows=True`）

- **横向拼接**：各热图保留自己的列侧条带（行树 / 行标签 / 左右注释）与本体列块，
  拼版列按列表顺序首尾相接；拼版行合并成一张**共享行框架**：
  `column_slice_title → column_tree → column_names(top) → annotation_top(由外向内)
  → body 切片 → annotation_bottom(由内向外) → column_names(bottom)`。同一槽位在
  多张热图里出现时行高取**最大值**，缺的槽位补 `plot_spacer()`。因此每张热图的
  本体都落在同一组拼版行上。
- **纵向拼接**：对列框架做对称处理（`row_slice_title → row_tree → row_names(left)
  → annotation_left → body 切片 → annotation_right → row_names(right)`），行按
  列表顺序首尾相接。
- **顺序统一**：横向对齐时，若各热图的行标签集合一致，共享顺序默认取第一张热图
  的显示序，也可由 `row_order` 指定；需要重排的热图用该顺序**重建**（显式
  `row_order` 与树冲突，因此重排时去掉它自己的树；顺序本就一致的第一张热图保留
  自己的树）。纵向同理（`column_order` / `column_labels`）。
- **共享 limits**：行标签一致且行数相同时，把各热图本体高度统一到最大值，于是
  各本体面板的 y limits 逐位相等、逐行对齐；列数相同时纵向把本体宽度统一到最大
  值，x limits 逐位相等、逐列对齐。
- **不同行数 / 列数**：共享顺序无法定义时 `shared_order=None`，不按行身份对齐，
  只让本体面板的上下沿（横向）/ 左右沿（纵向）对齐——合并框架里本体行 / 列取
  最大权重，各本体铺满同一面板，格子按各自行列数拉伸。
- **切片结构**：对齐要求共享轴上的切片数一致；行标签一致时还要求切片的
  `start / stop` 一致（同一 `row_split` / `column_split`）。否则报 `HeatmapError`
  并提示统一切分或改用 `align_rows=False`。
- **总体标题**：`align_rows=True` 按网格合并，stage 4 不支持带总体 `row_title` /
  `column_title` 条带的热图（条带在各图网格之外，无法无损并入共享框架），会
  报 `HeatmapError`；这类图用 `align_rows=False` 整图拼接。

#### 5.6.3 组件尺寸权重（ggshape 文本度量）

省略 `widths` / `heights` 时，标签槽位不沿用 stage 2 的「字符数 × 0.56 em」估算，
而是走仓库现有文本度量：

```python
from ggcore.axis import text_width_cm
from ggcore.metrics.fallback import default_metrics

width_pt = text_width_cm(label, label_size, default_metrics()) * 72.0 / 2.54
```

- 行标签（水平文字）列宽 = `max(width_pt) + 2 × 3 pt`，且不小于 `1.4 × label_size`；
- 列标签（默认旋转 270°）行高 = `max(width_pt) + 2 × 3 pt`，且不小于
  `1.4 × label_size`；
- 调用方显式给 `row_names_width` / `column_names_height` 时以显式值为准；
- 其余槽位（本体、树、轨道）沿用 `ggcore.layout.heatmap` 给出的 pt 权重，最后按
  `widths` / `heights`（若给）对整个热图块做等比缩放。

`default_metrics()` 是 CPython / Pyodide 两端一致的 ggshape 兜底度量表，因此同一
标签在两端量出同一个宽度，拼版权重与 IR 才有同源保证。

#### 5.6.4 只拼注释（annotation-only 入口形态）

全部位置参数都是 `AnnotationTrack` 时进入只拼注释模式，直接复用 §5.5.4 的载体：

- 列轨道（`top` / `bottom`）：
  `wrap_plots([t1.plot, t2.plot, ...], ncol=1, heights=[t.size_pt, ...],
  guides="collect")`；
- 行轨道（`left` / `right`）：
  `wrap_plots([t1.plot, t2.plot, ...], nrow=1, widths=[t.size_pt, ...],
  guides="collect")`；
- 所有轨道必须同 `axis`、同 `n`（`empty` 的 `n=None` 不限）；顺序就是列表声明序；
  厚度权重默认 `size_pt`，可由 `heights`（列轨道）/ `widths`（行轨道）覆盖；
- 只拼注释不再接受 `row_order` / `column_order`：轨道已按轴位索引坐标对齐，要按
  主热图显示序重排请挂到 `ggheatmap(annotation=...)`。

#### 5.6.5 图例与参考图对拍边界

- 图例本阶段只做到 **`guides="collect"` 可收集**（`ggheatmap_list()` 默认
  `guides=None → "collect"`）；多图例二维排布、`guide_area` 的具体位置与
  `guide_custom` 兜底在 stage 5（SIL-1426）以**追加**方式接入，见 §5.7，
  本节形态不变。
- **stage 8 已补参考环境（SIL-1431）**：`refs-ext-heatmap` 的
  `HeatmapList` 参考图（`list-two`）实测共享行 y 中心逐位一致；R 外圈多 6 pt
  边距，整套记 T3、行对齐与本体像素按实测数字记录（见
  [`heatmap-acceptance.md`](heatmap-acceptance.md) §3）。
- 本阶段沿用 stage 3 口径，用**既有 R 夹具**锚定顺序与对齐：
  `tests/fixtures/heatmap_cutree.json`（R 4.5.3 `hclust` + `cutree`）与
  `examples/sil1209/refs/heatmap-pheatmap.csv`（R pheatmap 1.0.13 的 36 行 /
  10 列叶序）；几何 / 像素实测数字见 5.6.6。

#### 5.6.6 本阶段实测数字（`tests/test_heatmap_list.py`）

几何：

- **pheatmap 叶序**：36 行 / 10 列夹具；两张热图的初始行序一张取夹具叶序、另一张
  取逆序，`ggheatmap_list()` 后 `shared_order` 与两张热图的 `row_order` 都等于
  夹具叶序（36 个索引逐位相等），共享本体行权重 `720.0 pt`（36 行 × 20 pt）。
- **cutree 切分**：`block-8x5` + `k=2`（R 4.5.3 夹具）→ 显示序
  `(7, 5, 4, 6, 1, 3, 0, 2)`、缝隙 `(4,)`、两个切片；两张热图切片 y limits
  逐位相等：`slice 0 = (80.0, 164.0)`、`slice 1 = (0.0, 80.0)`（本体重叠 4 pt
  缝隙）。
- **横向不同标签宽度**：行标签槽位权重 `14.8916015625 pt`（`r1` / `r2` / `r3`）
  与 `123.28515625 pt`（三个长标签）不同，但两张热图本体 y limits 都是
  `(0.0, 60.0)`；拼版本体行权重 `60.0 pt`。
- **横向不同行数**：3 行 vs 5 行的本体 y limits 分别是 `(0.0, 60.0)` /
  `(0.0, 100.0)`；共享本体行权重 `100.0 pt`，两块面板上下沿对齐（`body_rows=1`）。
- **纵向不同标签宽度**：行标签槽位合并成一个，权重取较大者
  `128.28515625 pt`（另一张 `32.1279296875 pt`）；两张热图本体 x limits 都是
  `(0.0, 60.0)`。
- **尺寸度量**：10 pt 的 `WWWWWWWWWW` 实测宽 `94.384765625 pt`，行 / 列标签槽位
  = `100.384765625 pt`（+2 × 3 pt pad）；同一标签按旧「字符数 × 0.56 em」估算只有
  `62.0 pt`，测试断言实测值 > 旧估算 + 5 pt。

像素（`ggsave` PNG，按拼版权重把网格比例换算成像素坐标采样；坐标取本体格子中心，
避开格子交界的抗锯齿像素）：

- **横向行对齐**：2 张 3 行离散热图（行编码 RGB 红 / 绿 / 蓝），6 个采样点
  （2 张 × 3 行）全部命中精确 RGB：`(255, 0, 0)` / `(0, 255, 0)` / `(0, 0, 255)`。
- **横向不同行数**：3 行 vs 5 行，各取首行、末行颜色，4 个采样点命中各自精确 RGB；
  两块面板上下沿一致。
- **纵向列对齐**：2 张 2 行 × 3 列离散热图（列编码），6 个采样点（2 张 × 3 列）
  全部命中精确 RGB：`(255, 0, 0)` / `(0, 255, 0)` / `(0, 0, 255)`。
- **只拼注释**：3 轴位列轨道按 `heights=(14.0, 20.0)` 堆叠、行轨道按
  `widths=(20.0, 18.0)` 并排；`guides="collect"` 可被 `set_guide_area()` 使用。

### 5.7 stage 5 图例的稳定参数与边界

这一节是 **stage 5（SIL-1426）** 写死的图例公开面；不改 §5.4–§5.6 的形态，只在
既有 `legend` / `guides` 参数上追加可取值。**不新增公共名字**（`gg4py.heatmap.__all__`
仍是 `AnnotationTrack` / `HeatmapError` / `color_ramp2` / `ggheatmap` /
`ggheatmap_list` / `heatmap_annotation`），也**不新造 guide 体系**：所有图例都落到
`src/ggcore/guide.py` 的 `guide_colourbar()` / `guide_legend()` / `guide_custom()`。

#### 5.7.1 统一图例选项（`ggheatmap(legend=...)` 与 `AnnotationTrack(legend=...)`）

`ggheatmap` 与 `heatmap_annotation` 的 `legend=` 接受同一套取值：

| 取值 | 稳定口径 |
| --- | --- |
| `None` / `True` | 默认图例：连续色标 → `guide_colourbar()`，离散色标 → `guide_legend()`；方位默认 `right` |
| `False` | 不画图例（同 `"none"` / `guide_none()`） |
| `"right"` / `"left"` / `"top"` / `"bottom"` / `"none"` | 方位；`"none"` 关闭。`top` / `bottom` 默认横排，`left` / `right` 默认竖排 |
| `Guide` | `guide_colourbar()` / `guide_legend()` / `guide_bins()` / `guide_coloursteps()` / `guide_custom()` / `guide_none()` 原样接入 |
| 选项 dict | 只接受下表键；未知键报 `HeatmapError` |

选项 dict 的稳定键（全部可选，keyword-only 语义）：

| 键 | 口径 |
| --- | --- |
| `position` | `right`（默认）/ `left` / `top` / `bottom` / `none` |
| `direction` | `horizontal` / `vertical`；不写时按方位默认（`top` / `bottom` → 横排，`left` / `right` → 竖排） |
| `title` | 字符串或 `None`（`None` 去掉标题）；不写时沿用默认标题（热图是映射列名，轨道优先 `name`） |
| `guide` | `Guide` 实现，或名字 `legend` / `colourbar` / `bins` / `coloursteps` / `none`；与 `custom` 互斥 |
| `custom` | `guide_custom()` 或 grob（内部包成 `guide_custom()`）；用于现有 guide 覆盖不到的自定义 / 组合 / 轨道图例兜底 |
| `ticks` | `bool`，只与 `guide_colourbar` / 连续色标一起用 |
| `nbin` | `int >= 2`，只与 `guide_colourbar` / 连续色标一起用 |
| `breaks` | 连续色标的刻度序列（写入已有 `Scale.params["breaks"]`）；离散热图不接受（键来自离散水平） |
| `labels` | 刻度标签：连续时长度必须等于 `breaks`；离散时长度必须等于水平数（写入 `Scale.params["labels"]`） |

行为口径：

- **连续 / 离散默认映射**：连续（`fill_gradientn`）默认 `guide_colourbar`；离散
  （`fill_manual`）默认 `guide_legend`。对离散色标显式给 `guide_colourbar()` 报
  `HeatmapError`；对离散给 `ticks` / `nbin` 报 `HeatmapError`。
- **标题 / 刻度**：`title` 写进 guide 的 `title`；`breaks` / `labels` 写进既有
  `Scale.params`，不新建标度类型。`name` 仍是 `heatmap_annotation()` 的默认图例
  标题，显式 `legend={"title": ...}` 优先。
- **横纵方向**：`position` 写进面板主题 `legend.position` 与顶层 `Patchwork`
  注释主题（收集后的 guide-box 摆位）；`direction` 写进 guide 自身的 `direction`。
- **`guide_custom` 兜底**：`legend={"custom": ...}`（或 `legend=guide_custom(...)`）
  在面板上同时 `guides(fill = "none", __heatmap_custom__ = guide_custom(...))`，
  因此自定义 / 组合 / 轨道图例不会被默认色标图例顶掉；它仍是既有 `GuideCustom`。
- **轨道图例**：`heatmap_annotation(..., legend=..., name=...)` 的图例同样是
  标准 `fill` 色标 guide（或 `guide_custom`），可被 `ggheatmap(annotation=...)`
  与 `ggheatmap_list()` 的 `guides="collect"` 收集。
- **改后的对象**：`ggheatmap()` / `ggheatmap_list()` 仍返回标准 `ggplot` /
  `Patchwork`；`Patchwork + theme(legend.*)` 走既有注释主题；`Patchwork + guides(...)`
  把图例设置下发给每个子图（组合层 `__add__` 的追加分支，嵌套组合递归），
  收集后仍按结构去重。测试直接断言改后的标题 / 方位 / 隐藏效果。

#### 5.7.2 `ggheatmap_list(guides=...)` 的追加选项

stage 4 的 `None` / `"auto"` / `"collect"` / `"keep"` 保持原义；stage 5 追加选项
dict（`ggheatmap_list()` 的返回仍是标准 `Patchwork`）：

| 键 | 口径 |
| --- | --- |
| `mode` | `"collect"`（默认）/ `"auto"` / `"keep"`，写进 `wrap_plots(guides=)` |
| `area` | `set_guide_area()` 的方位：`top-right` / `top-left` / `bottom-right` / `bottom-left` / `right` / `left` / `top` / `bottom`；要求 `mode` 为 `collect` |
| `layout` | dict，键与 `ggcore.composition.set_guide_layout()` 一致：`guides_ncol` / `guides_byrow` / `guides_direction` / `legend_*` |
| `guides_*` / `legend_*` | 直接写在 `guides` dict 顶层的快捷写法，等价于放进 `layout` |

多图例二维排布全部复用 `ggcore.composition` 的 `guide_area()` / `set_guide_area()`
/ `set_guide_layout()` / `guides="collect"`：`area` 调 `set_guide_area(plot, ...)`，
`layout` 调 `set_guide_layout(plot, ...)`；组合层的 `ComposeError` 转成
`HeatmapError`。多个子图共享同一 `legend.position` 时，合并后的顶层组合继承该方位
（默认 `right`）。只拼注释同样支持。

#### 5.7.3 参考图对拍口径与原因

- **stage 8 已补参考环境（SIL-1431）**：`refs-ext-heatmap` 的连续图例参考图
  （`legend-continuous`，91×80）与 gg4py 的 ggplot guide-box 页宽模型不同，
  整套记 T3（本体 PNG 0.0000% / 0.0000% 已过 T2）；图例几何 / 像素继续由既有
  guide 夹具与 `tests/test_heatmap_legend.py` 锚定，见
  [`heatmap-acceptance.md`](heatmap-acceptance.md) §3。
- 图例几何 / 像素证据改用**仓库现有 guide 夹具与上游快照用例**锚定：
  `tests/fixtures/guide_r_reference.json`（R 4.5.3 / ggplot2 4.0.3 的
  `theme_void` 离散图例尺寸）、`tests/test_guide.py`（`legend.key.size` = 1.2
  lines = 0.6096 cm）与 `docs/cases/upstream-guides-legend-on-right/expected.svg`
  / `docs/cases/guide-colourbar/expected.svg`（上游 guide 快照：键底框
  `17.28pt × 17.28pt`、色条 `17.28pt × 86.40pt`）。

#### 5.7.4 本阶段实测数字（`tests/test_heatmap_legend.py`）

几何（`ShaperMetrics()`；`tests/test_heatmap_legend.py` 逐项断言）：

- **R 夹具锚定**：3 水平离散（`4` / `6` / `8`、标题 `cyl`）在热图 `theme_void`
  面板下实测图例宽 × 高 = `0.9755572973149733 cm × 2.3692185863774733 cm`；
  R 夹具 `theme_void` 为 `0.979432891933029 cm × 2.38609900304414 cm`，偏差
  `0.0038756 cm` / `0.0168804 cm`（均 ≤ 0.05 cm 容差）。
- **key 尺寸**：`legend.key.size` 实测键框 `0.6096 cm × 0.6096 cm`（1.2 lines
  = `17.28pt × 17.28pt`），与上游快照 `upstream-guides-legend-on-right` 的键底框
  `width='17.28' height='17.28'` 逐值相等。
- **横向图例**：`legend={"position": "top"}` 与 `direction="horizontal"` 实测
  `3.980849637839493 cm × 0.6096 cm`，方向 `horizontal`。
- **连续色标**：`breaks=(0, 4, 8, 11)`、`labels=(low, q1, q3, high)`、`nbin=32`
  实测图例 `1.389836919710807 cm × 3.5884185863774733 cm`，色条
  `0.6096 cm × 3.048 cm` = `17.28pt × 86.40pt`（与上游快照
  `guide-colourbar` 的 `width='17.28' height='86.40'` 逐值相等），4 个刻度标签
  逐项等于给定 labels。
- **`guide_custom` 兜底**：1 cm 方块 + 标题 `Custom` 实测图例
  `1.33697265625 cm × 1.5588 cm`；`legend={"custom": ...}` / `{"guide": ...}` /
  裸 `guide_custom()` 三种写法都是 `GuideCustom`。
- **轨道图例**：`heatmap_annotation(["a", "b", "c", "a"], type="simple",
  name="cat", side="top", legend={"position": "bottom", "direction": "horizontal",
  "title": "Group"})` 实测 `4.567669977466229 cm × 0.6096 cm`（标题 `Group`
  覆盖 `name`）；`legend={"guide": guide_colourbar(nbin=32, title="Score"),
  "position": "top"}` 落到 `GuideColourbar` + `horizontal`。
- **多图例二维排布**：3 条列轨道 + `guides={"mode": "collect", "area": "right",
  "layout": {"guides_ncol": 2, "guides_byrow": True, "guides_direction": "horizontal"}}`
  实测 guide-box `2.3377203784960043 cm × 5.125042956621004 cm`（2 列 × 2 行）；
  三个图例位置 / 尺寸逐项为 `(0.0, 2.755824370243531, 0.9755572973149733,
  2.3692185863774733)`、`(1.3621630811810312, 2.755824370243531,
  0.9755572973149733, 2.3692185863774733)`、`(0.0, 0.0, 0.9755572973149733,
  2.3692185863774733)`。直接调用 `set_guide_area(set_guide_layout(...))` 得到同一组
  数字；`wrap_plots(..., guide_area(), guides="collect")` 也能把两条轨道图例收进
  guide area。
- **主图例 + 轨道图例收集**：两张热图各带主图例 `main` 与轨道图例 `top0` / `top1`，
  `guides={"mode": "collect", "area": "right", "layout": {"guides_ncol": 1,
  "guides_direction": "vertical"}}` 收集到 3 条（`main` 去重成 1 条），guide-box 竖排
  高 > 宽。

像素（`gg4py.ggsave` PNG，`width=4 in, height=3 in`，轨道独立图 `height=2 in`；
扫描只出现在图例里的颜色，断言包围盒与中心像素精确 RGB）：

- **离散图例键**（`override_aes={"fill": "#123456"}`）：`784` 像素，包围盒
  `x=261..276, y=90..140`，中心 `(18, 52, 86)`。
- **热图 `guide_custom`**（`#ABCDEF` 方块）：`676` 像素，包围盒
  `x=237..262, y=117..142`，中心 `(171, 205, 239)`。
- **独立轨道图例**（`#654321`）：`784` 像素，包围盒 `x=261..276, y=54..104`，
  中心 `(101, 67, 33)`；轨道自定义图例（`#ABCDEF`）`676` 像素，包围盒
  `x=237..262, y=81..106`。
- **热图里的轨道图例**（主图例关闭，`#654321`）：`784` 像素，包围盒
  `x=261..276, y=90..140`，中心 `(101, 67, 33)`。

### 5.8 stage 6 图层期装饰的稳定参数与边界

这一节是 **stage 6（SIL-1429）** 写死的图层期装饰公开面；不改 §5.4–§5.7 的
形态，只在既有 `ggheatmap()` 与 `heatmap_annotation()` 上追加 keyword-only
参数 `decorations=`。**不新增公共名字**：`gg4py.heatmap.__all__` 与
`tests/test_heatmap_skeleton.py::EXPECTED_PUBLIC` 仍是同一组 6 个名字，
`gg4py.__all__` 与注册表不变；装饰全部是既有标准 `Layer`，**不新增 layer
类型、不改 IR / 渲染器 / 注册表语义**。

#### 5.8.1 入口与参数表

```text
ggheatmap(data, *, ..., annotation=None, decorations=None, legend=None, ...)
heatmap_annotation(data, *, type="simple", ..., legend=True, decorations=None, **kwargs)
```

`decorations=` 接受：`None`；单个标准 `Layer` / `LayerGroup`（来自
`annotate()`、`geom_*()`、`annotation_raster()` 或自定义 `Geom` 的 `Layer`）；
选项 dict；或它们的序列（嵌套序列会展开）。选项 dict 的全部键（keyword-only
语义；未知键报 `HeatmapError`，不静默忽略）：

| 键 | 稳定口径 |
| --- | --- |
| `layer` | **必需**。一个标准 `Layer` / `LayerGroup`，或它们的序列。`annotate()` / `geom_*()` / `annotation_raster()` 与自定义 `Geom` 都走这一条路径，不新造 layer 类型。 |
| `coords` | 坐标约定：`"data"`（默认）/ `"cell"` / `"panel"`；口径见 5.8.2。 |
| `slices` | 可省略。只把装饰追加到选中的切片面板：主热图给 `{"row": ..., "column": ...}`（值为 0 起的切片下标 int 或序列，键可省；不接受裸下标）；注释轨道给 int / 序列（沿轨道的轴）或单键 dict（`row` 轨道只能给 `row`、`column` 轨道只能给 `column`；给错轴报 `HeatmapError`）。 |

`AnnotationTrack` 对象新增只读字段 `decorations`（归一后的装饰元组，默认
空）；`with_size()` / `with_side()` 重编译 `.plot` 时保留它，挂到
`ggheatmap(annotation=...)` 时随主热图的行列顺序与切片重编译。

行为口径：

- **图层期，不是 draw 后回调**：装饰在 helper 组装阶段用既有
  `ggplot + layer` 追加到目标面板（本体或轨道），位于基础 geom / 标度之后；
  不注册 layer、不改 IR 节点、不碰渲染器。**明确不复刻 ComplexHeatmap
  `decorate_*` 的 draw 后追加当前视口语义**，也**不支持 `cell_fun` /
  `layer_fun` 的绘制期闭包**；装饰在图层期 / 组装期一次完成，坐标是组装时
  已确定的面板坐标。
- **只改写标准位置美学**：`coords="cell"` / `"panel"` 会改写图层数据里的
  `x` / `y` / `xmin` / `xmax` / `ymin` / `ymax` / `xend` / `yend`；非位置列
  （`fill` / `colour` / `label` …）与图层参数原样保留。`coords="data"` 在
  **主热图本体**上不改写图层、原样追加；在**注释轨道**上，轴方向坐标按
  §5.5.4 的输入序轴位索引解释（列轨道 `x=0..n-1`，行轨道 `y=n-1..0`），
  组装时按 `row_order` / `column_order` / 切片映射到全局 pt，厚度轴原样保留
  （见 5.8.2，不是把轴值原样保留）。
  `coords="cell"` / `"panel"` 要求图层自带数据（`data=...`）且位置列是数值列；
  轨道上的 `coords="data"` 同样需要图层自带数据（轴坐标要按顺序映射）；没有
  数据或非数值报 `HeatmapError`。自定义 `Geom` 若使用这些标准位置列即可按
  cell / panel 坐标映射；用别的位置列时请走 `coords="data"` 自己换算。
- **返回对象仍标准**：`ggheatmap()` / `ggheatmap_list()` 仍返回标准
  `ggplot` / `Patchwork`，`+ theme()` / `+ guides()` 可继续改；装饰后的本体
  面板与轨道 `.plot` 仍是标准 `ggplot`，`+ layer` / `+ theme()` 可继续改
  （`track + layer` 仍返回 `AnnotationTrack`）。
- 装饰图层的图例 / 映射按标准 `Layer` 语义处理；helper 不额外改写
  `show.legend`。

#### 5.8.2 坐标约定（data / cell / panel）

| `coords` | 主热图本体 | 注释轨道 | 是否重排 / 切分跟随 |
| --- | --- | --- | --- |
| `"data"` | 本体面板原生数据坐标：`ggcore.layout.heatmap` 的全局 pt 坐标（含切片 gap，`x` 为列 tile 中心、`y` 为行 tile 中心） | §5.5.4 的独立坐标系：列轨道 `x=0..n-1`（输入序轴位索引）、行轨道自顶向下 `y=n-1..0`（y 向上），厚度轴是 `0..size_pt` 或数值值域 | 主热图：原样追加，切片靠 `coord_cartesian` 裁剪；轨道：按 `row_order` / `column_order` / 切片把输入序轴位索引映射到全局 pt，厚度轴原样 |
| `"cell"` | **输入序单元格编号**：`x` 是列号（0 起、自左向右），`y` 是行号（0 起、自上而下）；第 `k` 格占 `[k-0.5, k+0.5]` | 轴方向用**输入序轴位编号**（列轨道 `x` 为列号、行轨道 `y` 为行号，均自上/左起 0 起）；厚度方向仍用轨道的数据坐标（`0..size_pt` 或数值值域） | 按 `row_order` / `column_order` 与切片布局映射到全局 pt，**重排 / 切分 / 拼接后跟随原行列** |
| `"panel"` | 每个本体切片面板的归一化 `[0, 1] × [0, 1]`（y 向上），按该面板的 `xlim` / `ylim` 映射 | 轨道面板的归一化 `[0, 1] × [0, 1]`（x 向右、y 向上），按轨道格/切片的 `xlim` / `ylim` 映射 | 每个被选中的切片面板各画一份；切分后随面板 limits 缩放 |

轨道 `coords="data"` 与 `coords="cell"` 的差别只在**轴方向的编号口径**：
列轨道两者都取输入序列号 `0..n-1`；行轨道 `data` 取 §5.5.4 的 `y=n-1..0`
（y 向上），`cell` 取自顶向下的行号 `0..n-1`。两者挂到主热图后都会按
`row_order` / `column_order` / 切片映射到全局 pt，而不是保留轴值原样；
厚度轴（列轨道 y / 行轨道 x）在 `data` / `cell` 下都按轨道数据坐标原样保留。
例如独立顶部轨道 `coords="data"` 的源列 1 为 `x=0.5..1.5`，在
`column_order=(1, 0, 2)` 下挂到热图后变为 `x=0..20`。

cell 坐标的边界取法（与测试逐字对应）：第 `k` 格占据 `[k-0.5, k+0.5]`；
`xmin` / `ymin` 是编号区间的下界（几何左沿 / 上沿，按 `floor(v+0.5)` 取格），
`xmax` / `ymax` 是编号区间的上界（几何右沿 / 下沿，按 `ceil(v-0.5)` 取格），
所以 `xmin=j-0.5, xmax=j+0.5` 正好覆盖第 `j` 格（不含格间 gap），跨格矩形
则包含中间的完整 gap。行轨道 `coords="data"` 的 y 是几何 y 向上（`n-1..0`），
helper 会先换回输入序行号再映射；行轨道的 `ymin` / `ymax` 按几何下沿 / 上沿
取边界。`cell` / `panel` 坐标越界（cell 超出 `-0.5..n-0.5`、panel 超出
`0..1`）报 `HeatmapError`。

#### 5.8.3 与切分 / 拼接的对齐和边界

- **重排**：`row_order` / `column_order`（含 `ggheatmap_list()` 统一顺序后的
  重建）不改变 cell 坐标的“输入序”语义；helper 用 `row_order` /
  `column_order` 的逆映射把源行号 / 列号落到新的显示位。
- **切片**：`row_split` / `column_split` 后本体拆成多个 composition 子图。
  主热图本体上的 cell / data 坐标装饰按**全局 pt 坐标**追加到被选中的每个
  本体面板，由各面板的 `coord_cartesian` 裁剪，只出现在它所属切片；panel
  坐标装饰按每个切片面板自己的 limits 映射后追加（`slices=` 可限定只画在
  其中几个）。轨道上的装饰同样按主热图切片重编译：data / cell 轴的输入序
  轴位索引映射到全局轨道坐标，panel 坐标按轨道切片面板映射，厚度轴原样。
- **拼接**：`ggheatmap_list()` 重建热图时保留 `decorations`（顺序统一 /
  共享本体尺寸都重新映射 cell / panel 坐标）；`|` / `/` 直接拼接标准
  `Patchwork` / `ggplot` 子图，装饰随各自面板一起缩放对齐；需要按行列身份
  对齐用 `ggheatmap_list(align_rows=True)` 或把装饰挂在 `ggheatmap` 上再拼。
- **边界**：不复刻 ComplexHeatmap `decorate_*` 的 draw 后追加语义；
  `cell_fun` / `layer_fun` 的绘制期闭包**不支持**（要“按单元格画自定义内容”
  请用标准 `Layer` 的 `coords="cell"` 在图层期声明，或在组装前后用既有
  `geom_*` / 自定义 `Geom` 表达）。不新增 layer 类型、不改 IR / 渲染器 /
  注册表；不新增公共名字。

#### 5.8.4 参考图对拍口径与原因

- **stage 8 已补 Bioconductor / ComplexHeatmap 参考环境（SIL-1431）**：
  `decoration-cell` 参考图（`cell_fun` 逐格写 "x"）与本体的格中心几何逐位一致，整套 80×80 PNG 图级差异
  2.6094% / 均值 0.5237%（文字字体 / 抗锯齿差异），按 T3 记、未放宽 2% 阈值；
  见 [`heatmap-acceptance.md`](heatmap-acceptance.md) §3。
- 装饰的几何 / 像素证据沿用 stage 3 / 4 / 5 口径，用仓库现有夹具与快照锚定：
  `tests/fixtures/heatmap_cutree.json`（R 4.5.3 `hclust` + `cutree`）与
  `examples/sil1209/refs/heatmap-pheatmap.csv`（R pheatmap 1.0.13 的 36 行 /
  10 列叶序）锚定顺序 / 切分，装饰的绝对网格坐标与精确 RGB 由
  `tests/test_heatmap_decoration.py` 逐位断言。

#### 5.8.5 本阶段实测数字（`tests/test_heatmap_decoration.py`）

几何（`PreparedHeatmap` / 装饰图层 `data` 列逐位断言）：

- **重排跟随**：3×3 离散热图矩阵（`a` / `b` / `c`），`row_order=(2, 0, 1)`、
  `column_order=(1, 2, 0)`；源 `row=2 / col=1` 落在显示第 0 行 / 第 0 列，
  装饰 `xmin/xmax = 0.0 / 20.0`、`ymin/ymax = 60.0 / 40.0`，与 `ord_row=0,
  ord_col=0` 的 tile 边界（`x 0..20`、`y 40..60`）逐值相等。
- **重排 / 切分拼接后的面板坐标**：4×4 离散热图、`row_split` 两组 /
  `column_split` 两组、本体 `100 pt`、`gap_pt=20`；`coords="panel"` 的
  `0.4..0.6` 方块在四个切片面板上分别为
  `(24.0, 36.0, 64.0, 76.0)`、`(76.0, 84.0, 64.0, 76.0)`、
  `(24.0, 36.0, 16.0, 24.0)`、`(76.0, 84.0, 16.0, 24.0)`。
- **切分对齐**：同一 4×4 切分图上，源 `row=1 / col=1` 的 cell 装饰
  `xmin/xmax = 20.0 / 40.0`、`ymin/ymax = 80.0 / 60.0`；`slices={"row": 1,
  "column": 1}` 时只有切片 `(1, 1)` 的本体面板带装饰层，源 `row=3 / col=3`
  落在 `xmin/xmax = 80.0 / 100.0`、`ymin/ymax = 20.0 / 0.0`。
- **轨道重排**：2×3 矩阵 + 顶部 3 轴位 simple 轨道（20 pt），
  `column_order=(1, 0, 2)`；源列 1 的装饰独立 `.plot` 为 `x = 0.5..1.5`，
  挂到热图重编译后为 `x = 0.0..20.0`（与本体 tile 对齐；`coords="cell"`
  与列轨道 `coords="data"` 都是这组数字，见下一条）。
- **轨道 `coords="data"` 重排**：同上 2×3 矩阵 / 顶部 3 轴位轨道 /
  `column_order=(1, 0, 2)`；源列 1 的 `xmin/xmax = 0.5 / 1.5`（§5.5.4
  输入序轴位索引）挂到热图后为 `x = 0.0..20.0`，厚度轴 `ymin/ymax = 0.0 /
  20.0` 原样保留。
- **轨道切分**：4×4 + `row_split` 两行的左侧 4 轴位轨道，源 `row=2` 的装饰
  在两个轨道切片格里都是 `ymin/ymax = 40.0 / 20.0`（全局坐标，只在所属切片
  可见）。
- **`ggheatmap_list()` 重建**：第一张热图（单位行序）+ 第二张
  `row_order=(1, 0)` 且带 cell 装饰；合并后第二张重建为 `row_order=(0, 1)`，
  源 `row=1` 的装饰 `xmin/xmax = 20.0 / 40.0`、`ymin/ymax = 20.0 / 0.0`。

像素（`gg4py.ggsave` 按 pt→英寸渲染，72 dpi，绝对网格坐标采样；坐标取格子
中心，避开交界抗锯齿像素）：

- **主热图 `annotate()`**：2×2 离散热图（红 / 绿），源 `row=1 / col=1` 盖
  `#0000FF`；4 个采样点 `(10, 30)` / `(30, 30)` / `(10, 10)` / `(30, 10)`
  分别命中 `(255, 0, 0)` / `(0, 255, 0)` / `(0, 255, 0)` / `(0, 0, 255)`。
- **主热图 `annotation_raster()`**：4×4 像素的洋红 PNG 铺在 2×2 热图的源 `row=1 / col=1`
  上；采样 `(30, 10)` 命中 `(255, 0, 255)`。
- **自定义 `Geom`**：`draw()` 返回的 12 pt 方块 grob 画在源 `row=0 / col=1`
  的中心 `(30, 30)`，采样命中 `(255, 0, 255)`。
- **切分后（4×4 / 本体 `100 pt` / `gap_pt=20`）**：cell 装饰与 panel 装饰分别在
  `(30, 70)` 命中 `#FF00FF`；panel 坐标在四个面板中心 `(30, 70)`、`(80, 70)`、
  `(30, 20)`、`(80, 20)` 全部命中 `(255, 0, 255)`。
- **轨道重排**：2×3 矩阵 + 顶部轨道（60×60 pt）采样 `(10, 50)` 命中
  `(255, 0, 255)`、`(30, 50)` 命中 `(255, 0, 0)`。
- **轨道切分**：4×4 + 左侧轨道（60×100 pt）采样 `(10, 30)` 命中
  `(255, 0, 255)`、`(10, 90)` 命中 `(255, 0, 0)`、`(10, 70)` 命中
  `(0, 255, 0)`。
- **`ggheatmap_list()`**：两张 2×2 横排（80×40 pt）采样 `(70, 10)` 命中
  `(0, 0, 255)`、`(50, 10)` 命中 `(0, 255, 0)`、`(70, 30)` 命中 `(0, 255, 0)`。
- **`|` 拼接**：2×2（底列标签，80×54 pt）采样 `(30, 24)` 命中
  `(0, 0, 255)`、`(10, 24)` 命中 `(0, 255, 0)`、`(30, 44)` 命中 `(0, 255, 0)`、
  `(70, 24)` 命中 `(255, 0, 0)`。
- **`/` 拼接**：2×2（右行标签，54×80 pt）采样 `(30, 50)` 命中
  `(0, 0, 255)`、`(10, 50)` 命中 `(0, 255, 0)`、`(30, 70)` 命中 `(0, 255, 0)`、
  `(30, 10)` 命中 `(255, 0, 0)`。

### 5.9 stage 7 计算 helper 与默认聚类接入（SIL-1427）

这一节是 stage 7 写死的计算边界与默认聚类口径。实现落在
`src/ggcore/cluster.py`（`dist` / `hclust` / `kmeans`，numpy-only）与
`src/ggcore/layout/heatmap.py`（`cutree` 复用 + 接受 `hclust()` 的 dict），
`gg4py.heatmap` 公开转发；不新增 layer、不改 IR / 渲染器 / 注册表，依赖白名单
仍是 stdlib + numpy + cbor2 + contourpy（无 scipy / sklearn / pandas）。

#### 5.9.1 公开入口与返回口径

| 入口 | 签名 | 返回 |
| --- | --- | --- |
| `dist(x, method="euclidean", *, p=2.0)` | `x` 为 `(n, m)` 观测（一维按 `n×1`）；`method` 取 R `stats::dist` 六种；`p` 只服务 `minkowski`（有限正数） | `(n, n)` 对称 float64 矩阵，对角线 0（= R `as.matrix(dist(x))`） |
| `hclust(d, method="complete", *, labels=None)` | `d` 是 `(n, n)` 对称距离矩阵或 R 压缩向量（长度 `n(n−1)/2`，顺序与 R 一致）；`method` 取八种；`ward` 是 `ward.D` 的旧别名 | R `hclust` 口径 dict：`merge` `(n−1, 2)` int64（R 编码）/ `height` `(n−1,)` float64 / `order` `(n,)` int64（0-based，R `hclust$order` 减 1）/ `labels` / `method` |
| `kmeans(x, k, *, seed=0, n_init=10, max_iter=100, tol=1e-6)` | `x` 为 `(n, d)` 有限观测（一维按 `n×1`）；`k` 取 `1..n` | dict：`cluster` `(n,)` int64（1..k）/ `centers` `(k, d)` / `size` / `withinss` / `totss` / `tot_withinss` / `betweenss` / `iter` / `seed` / `k` |
| `cutree(tree, *, k=None, h=None)` | 复用 `ggcore.layout.heatmap.cutree`；`tree` 接受 `Tree` / linkage / `hclust()` 的 dict | `(n,)` int64 簇号（1-based；按原始叶号扫描编号，R `cutree` 同） |

`hclust()` 的 `merge` / `height` 可以直接给 `ggheatmap(cluster_rows=...)`、
`heatmap_layout(row_tree=...)` 或 `cutree()`；三者都识别 R 口径的
`{"merge", "height"}` dict。`gg4py.heatmap.__all__` 由 6 个名字扩为 10 个
（新增 `cutree` / `dist` / `hclust` / `kmeans`），仍不进 `gg4py.__all__`。

#### 5.9.2 `dist` / `hclust` 的 R 对齐口径

- **`dist`**：六种 metric 的公式、NA 缩放、边界逐位照 R 4.5.3
  `src/library/stats/src/distance.c`：
  - euclidean / manhattan / minkowski 只在两两都非 NA 的坐标上求和，
    `count != m` 时按 `count / m` 缩放（不是逐坐标缩放）；maximum 不缩放；
    一个坐标都不剩给 NaN；
  - **canberra 的分母只用保留列数（kept）**：只有 `|x| + |y| > DBL_MIN`
    或 `|x − y| > DBL_MIN` 的列才计入 kept 并累加 `|x − y| / (|x| + |y|)`；
    被跳过的列（两坐标都近似 0）与 NA 列都**不计入** kept，缩放用
    `dist × m / kept`（`m` 是总列数），全部被跳过（kept = 0）给 NaN。
    夹具 `zero-rows-canberra` 的 `[3, NaN, 3]` 即此口径：pair (0,1) 的
    m=3、kept=2、sum=2 → `2 × 3 / 2 = 3`（若被跳过的列也计数应为 2）；
  - binary 的分母是「至少一个非零」的坐标数、全零对全零给 0；
  - ±inf 直接报 `ClusterError`（R 的 binary 只 warning，这里拒绝静默换语义）。
- **`hclust`**：逐行移植 R 4.5.3 `src/library/stats/src/hclust.f`：初始
  `NN` / `DISNN` 最近邻链、主循环 `DISNN(I) < DMIN`（严格小于 → 并列取最小
  `I`）、初始最近邻 `DMIN > DISS`（严格大于 → 并列取最小 `J`）、更新距离与
  「修正指向 `i2` / `j2` 的最近邻」的扫描顺序都保持一致；`ward.D2` 先把距离
  平方、高度最后开方；`merge` 编码与 `HCASS2` 的左右序一致（叶在前、内部
  节点按合并行号），所以叶序直接复用 `Tree.leaf_order()`（R `hclust$order`
  口径）。tie-break 不按高度均值、不按输入距离矩阵的 `(i, j)` 全局扫描。
- **`cutree`**：仍复用既有实现（`docs/notes/layout.md` §4）；stage 7 只新增
  接受 `hclust()` dict，语义未改。
- **不支持 / 不做的**：除 R `stats::dist` 六种 metric 外的距离（如
  mahalanobis / gower）、除 `stats::hclust` 八种 method 外的连接法（如
  PAM / DBSCAN）、统计推断（显著性 / p 值 / 多重比较）一律不做，也不引入
  scipy / sklearn；需要这些能力时由调用方预计算 linkage / 分组后走预计算
  入口。

#### 5.9.3 `kmeans` 的种子与初始化口径（写死）

`kmeans()` 是**确定性**最小实现，不复刻 R 的 Hartigan-Wong / R RNG：

1. 初始中心用 **k-means++**：第一个中心由
   `numpy.random.default_rng(seed)` 均匀抽一个观测，之后按「到最近已有中心的
   平方距离」为权重抽下一个；所有点重合时退化为再均匀抽一个；
2. 重复 `n_init` 次（默认 10），取收敛后 **总平方误差（inertia）最小** 的
   一次；并列取先跑的那次（严格 `<`）；
3. Lloyd 迭代到「分配不再变化」或「中心最大平方位移 ≤ `tol`」（默认
   `1e-6`）或 `max_iter`（默认 100）；空簇把离自己中心最远的点移过去
   （并列取最小下标）；
4. 收敛后按「簇内最小原始观测下标」升序重编号 `1..k`，所以标签与初始中心
   顺序无关，同输入重复调用逐位相同（CPython / Pyodide 同源）。
5. 观测必须是有限值；`k > n`、`k < 1`、`bool` / 非整数、负 `seed`、
   `n_init < 1`、`max_iter < 1`、负 `tol` 都报 `ClusterError`。

R 的 `stats::kmeans` 默认 Hartigan-Wong、初始中心由 R RNG 抽，逐位对拍做不到，
所以对拍口径是「**分离良好数据上的分区 / 中心 / 平方和**」：3 组夹具
（`blobs3-2d` = 显式中心 `(0,0)/(8,8)/(-8,8)` + `N(0,0.05)` 噪声、每块 4 点；
`blobs4-3d` = 显式中心 `(0,0,0)/(9,0,0)/(0,9,0)/(0,0,9)` + `N(0,0.05)` 噪声、
每块 4 点；`line1d` = `0/5/10` 三组各 3 点）重标号后 37/37 个标签一致，中心
最大绝对误差 3.553e-15，`tot_withinss` 最大绝对误差 5.274e-16、`totss` 最大
绝对误差 3.411e-13，三个 case 的 `iter` 均为 2（§5.9.5）。

#### 5.9.4 单热图默认聚类与 `row_km` / `column_km`

- **默认聚类**：`cluster_rows=True` / `cluster_columns=True` 且没有显式顺序时，
  行方向对矩阵本身、列方向对转置现算
  `hclust(dist(x), method="complete")`（R `stats` / `pheatmap` 的默认
  euclidean + complete）。树照 stage 2 的 `layout/tree` 投影画；单观测不画树、
  自然顺序；部分 NA 按 R `dist` 的成对缩放仍可聚类，**某对观测没有共同有效坐标
  （如全缺失行）/ 非有限值**让距离出 NaN 时显式报 `HeatmapError`，旁路是
  先处理缺失值、传入预计算 linkage / `Tree`，或设 `cluster_*=False`。
- **预计算入口不变**：`Tree` / `(n−1)×3` linkage / `{"merge", "height"}` /
  `hclust()` 返回值直接使用，不重算；显式 `row_order` / `column_order` 仍优先于
  `cluster_*=True`（不画树）；树与显式顺序同时给出仍报错。
- **`row_km` / `column_km`**：对行 / 列观测（行方向是矩阵本身、列方向是转置）
  做确定性的 `kmeans(seed=0)` 分组，每组一个切片、切片名 `Cluster 1..k`，
  组内保持输入序，该方向**不画整体树**，缝隙由切片大小给出。`row_km` /
  `column_km` 与同方向的 `row_split` / `column_split`、`row_order` /
  `column_order`、调用方 linkage / `Tree` 冲突时报 `HeatmapError`（两套分组
  口径不能并存）；`k` 必须是 `1..n` 的整数（`bool` / 浮点拒绝）。
- **本阶段登记的边界**：k-means 切片**不画每片的子树**（ComplexHeatmap 的
  `row_km` + `cluster_rows=TRUE` 会在每个 km 组内再聚类）；需要树时用
  预计算 linkage + `cutree(k/h)`，或关掉 `row_km`。这条边界在 stage 8 的
  参考图对拍里按「`row_km` + `cluster_rows=FALSE`」的等价形态取证。

#### 5.9.5 本阶段实测数字（`tests/test_cluster.py`）

R 夹具：`tests/fixtures/cluster_parity.json`，由
`pixi run -e refs refs:cluster`（`tools/refs/cluster_ref.R`，R 4.5.3 base R）
生成；21 个 dist case / 15 个 hclust case / 3 个 kmeans case。

- **dist**：21 个 case，773 个有限距离值 + 2 个 NaN 对；与 R 的最大绝对误差
  4.9738e-14、最大相对误差 4.5993e-15（测试阈值 `rtol=1e-12`、
  `atol=1e-14`）。
- **hclust**：15 个 case（8 种 method 在 8×3 连续矩阵、6 种 method 在 10×2
  整数格点 ties、1 个列方向转置 case）；`merge` 15/15 逐位相等、`order`
  15/15 逐位相等、112 个高度最大绝对误差 1.0658e-14 / 最大相对误差
  5.3250e-15；全部 method 的 `cutree(k=1..n)` 127/127 逐位相等。
- **既有夹具**：`tests/fixtures/heatmap_cutree.json` 的 5 个 case 用新的
  `dist` + `hclust` 重算后 `merge` / `height` / `order` 全部逐位相等，原有
  的 `cutree_k` / `cutree_h` / `gaps_k` 断言不变；`tests/fixtures/tree_hclust_*.json`
  的 34/34 叶序不受影响（`layout/tree.py` 未改）。
- **pheatmap 参考顺序**：示例矩阵（`examples/sil1209/layout_heatmap.py`）只给
  默认聚类（不传 linkage），复现 `examples/sil1209/refs/heatmap-pheatmap.csv`
  的 36/36 行序与 10/10 列序。
- **kmeans**：3 个 case、37 个观测（`blobs3-2d` 12 点 = 3 簇 × 4；`blobs4-3d`
  16 点 = 4 簇 × 4；`line1d` 9 点 = 3 簇 × 3），重标号后 37/37 标签与 R 一致；
  中心最大绝对误差 3.5527e-15；`tot_withinss` 最大绝对误差 5.2736e-16、
  `totss` 最大绝对误差 3.4106e-13；三个 case 的 `iter` 均为 2。夹具形态由
  `test_kmeans_fixture_really_has_separated_blobs` 守住：每个 blobs 簇恰 4 点、
  簇内最大成对距离 < 0.5、中心两两最小距离 > 4（防止 `each=` 误写把块打散）。
- **视觉**：默认聚类的 4×2 离散矩阵（A/A/B/B 交错）显示序为
  `(0, 2, 1, 3)`；40×80 pt 本体按 72 dpi 采样 tile 中心 4/4 命中
  `(255, 0, 0)` / `(0, 255, 0)`（不是输入序）。

### 5.10 stage 8 验收与分支汇总（SIL-1431）

完整记录、逐条命令与已知边界见
[`docs/notes/heatmap-acceptance.md`](heatmap-acceptance.md)；这里只列与路线
验收口径逐条对应的结论：

- **R 参考**：`pixi run -e refs-ext-heatmap refs:ext-heatmap`（R 4.5.3 +
  ComplexHeatmap 2.26.1 + grid 4.5.3；`refs-ext-heatmap` 是独立 feature /
  solve-group，bioconda channel 只加在该 feature 内）。夹具
  `tests/fixtures/complexheatmap_parity.json`、参考图 `examples/heatmap/refs/`
  入库；CI 不装 R。
- **对拍实测**（`pixi run examples:heatmap:parity:check`）：
  `body_continuous` / `body_discrete_na` / `body_grid_4x4` /
  `body_discrete_grid` / `cluster_default` / `split_gap` 6 条为 **T2**，几何
  Δ0.0000 pt、本体 PNG 图级 0.0000%、均值 0.0000%；`cluster_default` 的 8×5
  叶序逐位一致，`split_gap` 的 2 切片 + 4 pt gap 逐像素一致。
  `annotation_simple`（本体 + 轨道几何 Δ0.0000 pt、轨道 RGB 8/8，整套因 R 2 pt
  间距记 T3）、`annotation_13`（11/12 轨厚度一致、整套 T3）、`list_two`（行对齐
  Δ0.0000 pt、整套 T3）、`legend_continuous`（本体 T2、整套 T3）、
  `decoration_cell`（本体 T2、整套 2.6094% / 0.5237% 记 T3）5 条为 **T3**，
  原因逐条写清，未放宽阈值。
- **CPython / Pyodide 同源**：`pixi run gate:pyodide:heatmap` 四组热图
  （单图 81,945 B / 733 节点；13 轨道 53,710 B / 401；横拼 9,173 B / 67；只拼
  注释 3,021 B / 20）IR sha256 / 字节 / 节点逐条一致，合计 147,849 B；
  `:selftest` 注入一位差异按预期判红。
- **IR 预算**：四组示例单图 IR 最大 91,948 B（512 KiB 上限的 17.54%），依次
  91,948 / 52,638 / 74,056 / 3,027 B；PNG / SVG 两次渲染逐字节相同
  （`pixi run examples:heatmap:complex:check`）。
- **示例与文档**：`examples/heatmap/complex.py` 四组示例（`complex` /
  `annotations` / `list` / `annotation-list`）覆盖路线首期功能 1–6；
  R→gg4py 对照、已知边界与后置项见 acceptance 文档 §6–§7。
- **分支汇总**：`main` = `d2ee53a`（仅 PR #201 打包文档，无热图改动）；
  `gg4py-heatmap` stage 1–7 head = `4e10fd4`；7 个 PR（#200 / #202–#207）
  merge commit 与 26 文件 +14474 / −11 的统计见 acceptance 文档 §1；stage 8
  PR base = `gg4py-heatmap`、保持 OPEN、不合并 `main`。
- **既有资产**：`pixi run snapshots:check` → 311/311；`docs:upstream-map:check`、
  `docs:fences:check`、`gate:imports`、`lint` 通过；`pixi run test` 计数见
  acceptance 文档 §9（无 viewer 构建环境时的 `test_viewer*` 失败与基线一致）。

## 6. 分支与合并约束（强制）

- 全部实现、示例、文档与汇总只在独立分支 **`gg4py-heatmap`** 上进行；该分支
  stage 1 从 `main` 切出并推送。
- 相关 PR 的 **base 指向 `gg4py-heatmap`**；审计通过后合入该分支。
- **不合并 `main`**，是否启用等效果评估后再定；评估前 `main` 零改动。
- 实现期间不得改动 `main` 的公开语义、ggplot2 4.0.3 对等 API 面、现有 IR /
  渲染器契约。
- 每个 PR 标题带对应 issue key，保持 OPEN 待审计，不自行合并。

## 7. 首期功能清单（按依赖排序）

1. **单热图**：矩阵 → 表格 / raster；连续 / 离散 / NA 色标；行列标题、标签、
   位置、旋转；行列顺序；尺寸；subset；树绘制；cutree 切片与间隙。
2. **注释轨道**：simple、points、lines、barplot、boxplot、histogram、density、
   text、numeric、image、block、empty、summary。
3. **多热图拼接**：横向 / 纵向拼接、行对齐、只拼注释、组件尺寸权重计算。
4. **图例**：连续 / 离散 / 方向 / 多图例二维排布；覆盖不到的用 `guide_custom`
   兜底。
5. **装饰**：图层期 / 组装期装饰（`annotate()`、图层、`annotation_raster`、
   自定义 `Geom`）。
6. **计算 helper**：numpy 聚类最小集（`dist` / `hclust` / `kmeans` / `cutree`）
   + 预计算入口，默认值与 tie-break 对齐 R `stats`，沿用现有对拍夹具。
7. **验收**：同源数据与 R 参考图对拍（几何 + 像素阈值）、CPython / Pyodide
   同源、IR 预算；沿用仓库现行 T2 / T3 口径。

## 8. 验收口径

- 每个子任务：`pixi run test`、`pixi run lint` 通过；既有 SVG 快照与测试不回归
  （阶段验收以基线的实测计数为准，报告里写清实际执行的用例数 / 快照数）。
- 全部子任务完成后：同源数据与 R ComplexHeatmap 参考图对拍（几何 + 像素阈值，
  沿用仓库现行 T2 / T3 口径）有实测数字；CPython 与 Pyodide 产出 IR / 图一致；
  IR 预算达标。
- 全部改动只在 `gg4py-heatmap` 分支；`main` 零改动。
- 每个 PR 标题带对应 issue key，base = `gg4py-heatmap`，保持 OPEN 待审计；置
  `in_review` 时在同一条评论 @测试工程师-OpenCode 并写清 PR 链接、验收命令、
  实测数字，不自行合并。

## 9. 阶段与 issue 对照

| stage | issue | 交付 |
| --- | --- | --- |
| 1 | SIL-1428 | `gg4py-heatmap` 分支、本路线文档、`gg4py.heatmap` 模块骨架与导入 / 契约烟雾测试 |
| 2 | SIL-1432 | 单热图核心（色标、标题、标签、顺序、尺寸、subset、树、切分与 gap）；已实现 `ggheatmap()` / `color_ramp2()` |
| 3 | SIL-1430 | 注释轨道族（13 种类型、`AnnotationTrack` 契约、对齐与图例收集）；已实现 `heatmap_annotation()` |
| 4 | SIL-1425 | 多热图拼接与行对齐（横 / 纵拼接、只拼注释、尺寸权重）；已实现 `ggheatmap_list()` |
| 5 | SIL-1426 | 图例与 guide 布局；已实现 `ggheatmap(legend=...)` 非 bool、`AnnotationTrack(legend=/name=)` 与 `ggheatmap_list(guides=...)` 选项 |
| 6 | SIL-1429 | 图层期装饰（`decorations=`：标准 `Layer` / `annotate()` / `geom_*()` / `annotation_raster()` / 自定义 `Geom`，data / cell / panel 坐标与切分 / 拼接对齐）；已实现 |
| 7 | SIL-1427 | 纯 numpy 计算 helper（`dist` / `hclust` / `kmeans` / `cutree`）+ 预计算入口 + 单热图默认聚类 / k-means 切片；已实现 |
| 8 | SIL-1431 | 验收与汇总（对拍、双端、IR 预算、示例文档）；已实现：`refs-ext-heatmap` + 11 case 对拍（T2 6 / T3 5）、Pyodide 同源门禁、四组示例与 [`heatmap-acceptance.md`](heatmap-acceptance.md) |
