# 复杂热图（`gg4py.heatmap`）：路线、边界与首期功能清单

状态：stage 1 骨架（SIL-1428）与 stage 2 单热图核心（SIL-1432）已落地。实现按
stage 3–8 串行推进，所有改动只在 `gg4py-heatmap` 分支，详见 §6。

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
- 注释轨道中的 `horizon`、`zoom` / `link`、`textbox` 视工作量后置或不做；若不做，
  在 stage 3 的交付说明与本文件登记原因。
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
docs/notes/heatmap.md
tests/test_heatmap_skeleton.py
tests/test_heatmap_single.py
```

后续阶段只在本包内增加模块（如矩阵准备、色标、树、切片、注释轨道、拼接、图例），
不新增顶层包名；`gg4py/__init__.py` 只需要把 `heatmap` 留在 `_SUBMODULES`。

### 5.3 公共入口与 API 边界

`import gg4py; gg4py.heatmap`（或 `from gg4py import heatmap`）后可用：

| 入口 | 签名约定 | 返回 | 所属阶段 |
| --- | --- | --- | --- |
| `ggheatmap(data, *, ...)` | 单张热图的总入口；矩阵 / DataFrame-like 输入，关键字参数覆盖行列顺序、聚类、切分、标签、色标、尺寸、注释挂载、图例与主题 | 标准 `ggplot` 或 `Patchwork` | stage 2 已实现单热图核心（stage 3+ 扩展可选组件） |
| `heatmap_annotation(data, *, type="simple", ...)` | 单条注释轨道（`HeatmapAnnotation` 等价 helper）；`type` 取 simple / points / lines / barplot / boxplot / histogram / density / text / numeric / image / block / empty / summary | 标准 `ggplot` 或 `Patchwork` | stage 3 |
| `ggheatmap_list(*heatmaps, *, direction="horizontal", ...)` | 多热图横向 / 纵向拼接、行对齐、尺寸权重 | 标准 `Patchwork` | stage 4 |
| `color_ramp2(colors, values=None, *, space="Lab", ...)` | `colorRamp2` 等价 helper，供 `ggheatmap(color=...)` 与注释轨道色标使用 | 标准 `ggcore.components.Scale`（`fill_gradientn`） | stage 2 已实现 |
| `HeatmapError` | 非法输入 / 冲突参数的显式异常 | `ValueError` 子类 | stage 2 起 |

边界规则：

- 以上入口只返回**标准 `ggplot` / `Patchwork` / 标准 scale 对象**；不定义新的
  绘图对象、不新增 layer 类型、不改 IR 节点类型。
- `gg4py.heatmap` 不进入 `gg4py.__all__`，也不注册新的 `geom_*` / `stat_*` /
  `scale_*` 名字到注册表；需要自定义绘制时走 stage 6 的图层期 / 自定义 `Geom`
  约定。
- 骨架阶段的占位函数统一抛出 `NotImplementedError`（消息指向本文件与对应
  stage），不返回假对象；导入与契约由 `tests/test_heatmap_skeleton.py` 守住。
- 新增关键字参数保持 keyword-only，避免锁死位置参数；稳定参数的完整清单在
  stage 2–5 实现时补进本节与 docstring。

### 5.4 stage 2 单热图核心的稳定参数与边界

`ggheatmap` 的完整 keyword-only 参数清单（stage 2 落定，后续阶段只追加）：

| 类别 | 参数 |
| --- | --- |
| 色标 | `color`、`na_color`（连续：颜色序列 / `color_ramp2()` / `scale_fill_*`；离散：dict 或颜色序列） |
| 顺序 / 聚类 | `cluster_rows`、`cluster_columns`（`bool` / `Tree` / linkage / `{"merge", "height"}`）、`row_order`、`column_order` |
| 切分 | `row_split`、`column_split`（`k` / `h` / 分组序列 / 顺序分组列表 / dict）、`row_split_titles`、`column_split_titles`、`gap_pt`、`border`、`border_colour`、`border_linewidth` |
| 标签 / 标题 | `row_names`、`column_names`、`row_labels`、`column_labels`、`subset`、`row_names_side`、`column_names_side`、`row_names_rot`、`column_names_rot`、`row_names_colour`、`column_names_colour`、`row_title`、`column_title`、`row_title_side`、`column_title_side`、`row_title_rot`、`column_title_rot`、`label_size`、`title_size`、`row_names_width`、`column_names_height` |
| 尺寸 / raster | `width`、`height`（**热图本体** pt，与 `ggcore.layout.heatmap` 同单位）、`cell_size`、`use_raster` |
| 树 | `row_tree_style`、`column_tree_style`（`rectangular` / `diagonal` / `circular`）、`row_tree_width`、`column_tree_height`、`tree_colour`、`tree_linewidth` |
| 预留（本阶段报错） | `row_km`、`column_km`（stage 7 / SIL-1427）、`annotation`（stage 3 / SIL-1430）、`legend` 非 bool（stage 5 / SIL-1426） |

行为口径（stage 2）：

- **输入**：numpy 二维数组 / dict of arrays（列 → 一维数组）/ pandas.DataFrame（index → 行标签、columns → 列标签）/ pyarrow.Table / `ColumnTable`。数值 dtype 走连续色标；字符串 / 布尔等走离散色标，离散水平默认按 R `factor()`（字符串字典序、数值数值序），带 `None` / NaN 的格子映射到 `na_color`。导入与构图不拉 pandas / pyarrow / skia（`tests/test_heatmap_single.py` 用 import blocker 守）。
- **树**：本阶段只接受调用方传入的 linkage / `Tree`（`cluster_*=True` 且没有显式顺序会报 `HeatmapError` 并指向 SIL-1427）。坐标走 `ggcore.layout.heatmap.heatmap_layout` 与 `ggcore.layout.tree` 的三种投影；矩形 / 斜向树的叶位与 tile 中心逐位相等（`tests/test_heatmap_single.py` 断言 0 偏差），圆形树在树格内按圆周投影、只保证叶的**角序**与 `hclust$order` 一致（不做线性 y 对齐）。
- **顺序**：显式 `row_order` / `column_order` 接受索引或标签的完整排列；没有树时按该顺序排列矩阵（`layout` 自然序），有树时显示序来自 `tree.leaf_order()`。树与显式顺序同时给出报错；显式顺序优先于 `cluster_*=True` 的自动聚类占位（不画树）。
- **切分**：`k` / `h` 用 `ggcore.layout.heatmap.cutree` + `find_gaps`（与 `tests/fixtures/heatmap_cutree.json` 的 R 4.5.3 夹具逐位一致）；调用方分组在无树时可用，有树时本阶段报错（请改 `k` / `h`，或 `cluster_*=False`）。切片按 composition 子图网格拼装，**不用 facet**；切片顺序 = 树序上的簇顺序或分组的给定顺序；切片标题默认分组名 / `Cluster k`；缝隙是真实坐标留白（`gap_pt`，默认 4 pt，与 `layout/heatmap.py` 的 `DEFAULT_GAP_PT` 一致）。
- **对齐与拼版**：每个子图的 `coord_cartesian` 范围与它在 composition 网格里的宽度 / 高度权重取同一段 pt 数（含 gap）；`theme_void()` + 零 panel margin + `guides="collect"` 让 panel 恰好占满格子，同一行 / 列的 body / 树 / 标签子图严格对齐。`border=True` 在每个切片本体四周画 4 条 `geom_segment` 边框。
- **raster**：`use_raster=True` 走 `geom_raster`，`False` 走 `geom_tile`，`None` 按格子数 ≥ 2000 自动选 raster；切片内单行 / 单列的子图自动回落 tile（等距像素在单格上无法定尺寸）。
- **标签 / 标题**：行列标签可放右 / 左、下 / 上并设旋转；总体 `row_title` / `column_title` 作为外侧条带 nesting 拼到网格外（不改变内部网格比例），旋转默认行 0°、列 90°；默认字号 10 pt / 12 pt。
- **图例**：stage 2 只支持 `legend=None/True`（收集后的默认色标图例）与 `legend=False`（隐藏）；排布属 stage 5。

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
| 3 | SIL-1430 | 注释轨道族 |
| 4 | SIL-1425 | 多热图拼接与行对齐 |
| 5 | SIL-1426 | 图例与 guide 布局 |
| 6 | SIL-1429 | 图层期装饰 |
| 7 | SIL-1427 | 计算 helper 与默认聚类接入 |
| 8 | SIL-1431 | 验收与汇总（对拍、双端、IR 预算、示例文档） |
