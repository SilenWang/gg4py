# 布局层（`ggcore/layout/`）：坐标契约、确定性与逐组件口径

计划：`SIL-1209 gg4py 缺失模块执行计划（107 例 / 三批）` §5。本文件按组件分区
追加，先到先写；与 `docs/notes/geom.md` 的分工是：这里只写**布局算法**（输入
怎么变成坐标列），绘制仍走现有 `geom_*`。

## 1. 统一契约

### 1.1 依赖与输出

- **纯 numpy**：布局包只依赖 `numpy` 与 `ggcore.data`；不 import pandas /
  scipy / networkx（`pixi run gate:imports` 白名单）。
- **输出 `ColumnTable`**：每个图元一行，列名与现有 geom 对齐
  （`x` / `y` / `xmin` / `xmax` / `ymin` / `ymax` / `label` …）。布局**不新增
  geom、不改 `registry.py`、不改 IR / 渲染器**，示例用 `geom_rect` /
  `geom_polygon` / `geom_segment` / `geom_text` 画。

### 1.2 坐标空间（npc / 数据空间 / 页面 pt）

- 布局函数只认**调用方给的 `xlim` / `ylim`**：默认 `(0, 1)`（npc 口径），也
  可以传任意数据空间的范围（PACK 的 `root_radius`、HEATMAP 的 `body_width`
  都是这一类）；输出表的每一列都落在这个范围里，布局层不做单位换算。
- 布局**从不输出 pt / cm / 页面坐标**。示例统一 `scale_*_continuous(limits=…,
  expand=(0, 0))` + `coord_fixed()` 把它映射进面板；页边距、轴线槽位、字体
  是绘图层的事（`docs/notes/gtable.md`）。
- 两个组件有**显式例外**，只在本节与各自小节里生效：PACK 以原点为圆心、根圆
  半径 `root_radius` 为界（`|c| ≤ root_radius`，不是 (0,1) 方框）；HEATMAP 的
  矩阵本体用 pt、原点在左下角（`body_width × body_height`）。除这两处，读到
  的坐标一律按「调用方给的范围」理解，不能默认是 [0,1]。

### 1.3 顺序即语义

- 布局表的行序就是**放置顺序**；需要「原输入行序」的调用方用
  `LayoutResult.order`（或布局函数返回的 `order`）映射回去。
- 下标基准逐组件写死，不混用：TREE / TREEMAP / PACK / PAIRS 的表内下标是
  **0-based 原始行号**；HEATMAP 的 `row_order` / `col_order` 与
  `row_clusters` / `col_clusters` / `gaps_*` 跟 R `pheatmap` 一致用 **1-based**。

### 1.4 确定性

- 同输入跨进程 `sha256` 相同。禁止随机初值、禁止依赖 `PYTHONHASHSEED` 的
  顺序；并列一律有显式 tie-break（逐组件写在各自的「算法 / 并列」小节）。
- 迭代解（VENN 的椭圆、PACK 的松弛）固定初值与轮数，只承诺各组件列出的
  不变量（面积 / 包含 / 不重叠 / 半径比），不承诺与 R 包的位置逐点一致。

骨架（SIL-1215 先落，同批 TREE / TREEMAP / PACK / PAIRS / HEATMAP 共用）只有
三样：`LayoutResult`、`assemble_table()`（numpy 列 → `ColumnTable`；兼容别名
`column_table()`）、`tessellate()`（三次 Bézier 链 → 折线点）。`LayoutResult`
的基础字段是 `table` / `bounds` / `order`（TREE / TREEMAP 用），SIL-1215 追加
`kind` / `regions` / `layers` / `meta` 四个可选字段（区域表、附加图层、布局参数，
VENN 用）；`layer(name)` 取附加图层。新组件不要再往 `__init__.py` 加通用工具，
各写各的模块。

## 2. `B2-TREEMAP`：squarified 矩形树（SIL-1217，5 例；行 104 由 SIL-1227 补首帧）

代码：`src/ggcore/layout/treemap.py`；示例：`examples/sil1209/layout_treemap.py`
（行 101 / 102 / 103 / 134，以及 SIL-1227 的行 104 交互示例静态首帧——同一套
`treemapify()`，只取源站的数据 / 配色 / 嵌套，交互不在本轮范围）。

### 2.1 算法（逐条对齐 `treemapify` 2.5.x）

参考实现：`treemapify::treemap_squarified()` / `tile_row()` / `tile_column()` /
`worst_ar()` / `next_tile_f()`（Bruls, Huizing & van Wijk 1999）。本仓库的
`squarify()` 是它的逐条移植，**不是**「任意一种 squarify」：

1. **排序**：面积**降序 + 稳定**（R `order(-area)`）。相等面积保持输入行序。
   这是与其它 squarify 实现（例如 d3 的 `descending` 后 `slice`、或「保序 +
   最大余数」）最容易对不上的地方，固定成这一条。
2. **缩放**：`area_i * 画布面积 / Σarea`。
3. **方向**：剩余矩形 `宽 >= 高` 先铺一列，否则先铺一行（等号归列）。
4. **每行 / 列取几个**：对 `k = 1..剩余个数` 计算该组 tile 的**最差长宽比**
   `worst_ar(areas, long_dim) = max(max(r, 1/r))`，其中
   `short = Σarea / long_dim`、`r = area / short²`；取最小者。
5. **并列**：`worst_ar` 相等时取 **k 最小**（R `which.min` 取第一个）。
6. **递归**：每铺完一行 / 列，剩余矩形按第 3 条重新选方向，直到铺完。

`layout=` 另有两个变体：`scol` 强制第一块先列、`srow` 强制第一块先行，之后
仍按第 3 条选方向（与 R 一致）。`fixed` 布局不在本组件范围（顺序语义不同）。

### 2.2 嵌套与 padding

- 最多三级 `subgroup` / `subgroup2` / `subgroup3`。每一级先按分组求和、对该
  层做一次 squarify，再对每个分组的矩形递归。父矩形由子 tile **完全填满**，
  所以「分组包围盒 = 父矩形」成立，示例的白色分组边框直接取子 tile 的 bbox。
- 分组**聚合顺序**：对齐 R `split()`——`categorical` 按 levels 顺序，
  `str` 按字符升序；`treemapify()` 再按面积降序稳定排序。
- 输出**行序**：对齐 R `do.call(rbind, lapply(unique(...)))`——同级分组按
  **首次出现顺序**成块输出，块内按面积降序。
- `padding` 是 gg4py 的扩展（treemapify 没有）：按每个叶子 tile **短边**的
  比例四边内缩，默认 `0`。默认值与 R 逐坐标一致；非 0 时 tile 之间留缝，面积
  断言不再适用（面积让给缝）。`0 <= padding < 0.5`。
- `start`：`bottomleft`（默认）/ `topleft` / `topright` / `bottomright`，用
  `xlim[1] + xlim[2] - x` 镜像实现，与 R 相同。镜像在浮点上会越界 1 ULP
  （例如 `-2.22e-16`），出表前统一 `clip` 回 `xlim/ylim`——否则示例的
  `scale_*_continuous(limits=...)` 会把整行 censor 成 NA、静默少画一块。
- 非正 / NA 面积：R 在**嵌套聚合**时仍把非正面积计入分组和，到叶子层才丢；
  gg4py 先全局丢行再聚合（与 R 的文档口径一致）。这是对含非正面积输入的
  有意不同，普通数据上无差异。

### 2.3 对拍基准、数据与期望图来源

- **参考实现**：`treemapify` 2.5.x（计划 §5.3 的 T2 口径）。本仓库的
  `squarify()` 移植的是 `treemapify`，不是 R `treemap` 包。
- **101–103 的原始出处**：R Graph Gallery 那三张用的是 `treemap::treemap()`
  （mosaic 布局），**不是** treemapify。所以拿 treemapify 重绘 101–103 是
  **有意不同**（布局算法不同），只在「面积、包含、无重叠、降序稳定排序」这组
  契约上对齐，不复刻原站截图；行 134（SRplot）的计划口径本来就是推断的
  treemapify。`docs/notes/sil1209-examples.md` 的 TREEMAP 分区也写了这一条。
- **数据**：`examples/sil1209/layout_treemap.py` 的 `DATA` 字典是唯一来源；
  `--emit-data DIR` 导出 `row-101.csv` … `row-134.csv`，R 侧直接 `read.csv()`
  同一份，保证「数据同源」。
- **期望图来源**：`refs:ext-layout:treemap`（`tools/refs/layout_treemap_ref.R`）
  用同一份 CSV 出 4 张参考 PNG，入库在 `examples/sil1209/refs/treemap-<行号>-r.png`；
  逐 tile 坐标与像素差见 §2.4 / §8.3。参考脚本的口径（与下面的最小片段等价，
  多了标题 / 配色 / 固定版面）：

  ```r
  library(ggplot2); library(treemapify)
  df <- read.csv("row-101.csv")
  p <- ggplot(df, aes(area = gdp, fill = continent, label = country)) +
    geom_treemap() +
    geom_treemap_text(place = "centre", colour = "white", reflow = TRUE) +
    theme_void()
  png("expected.png", width = 4, height = 4, units = "in", res = 96)
  print(p); dev.off()
  ```

  该片段与 Python 侧的差异（4 个 `start` 角、`padding`、`layout="scol"`）在
  出参考图时逐例固定参数；口径写死后再把 `source` 从 `local` 改为
  `refs-ext:treemapify 2.5.x`。

### 2.4 验收口径

| 维度 | 门槛 | 实测（5 例，`pixi run examples:sil1209:treemap:check`） |
| --- | --- | --- |
| 面积误差 | ≤ 0.5% | 最大 `5.782e-16`（行 103，镜像后 clip），其余 `≤ 5.048e-16` |
| 不重叠 | 重叠面积 = 0 | `0.000e+00`，行 104/134 仅浮点 `5.338e-17` / `3.838e-17` |
| 包含 | 子 tile 在分组矩形内、全部在 `[0, 1]` | 5 例全 `yes` |
| 分区顺序 | 降序 + 稳定；嵌套按首次出现成块 | 单测 `tests/test_layout_treemap.py` 钉死金标准 |
| 单图 IR | ≤ 512 KiB | 1773 / 1805 / 1834 / 2025 / 2706 B |
| 渲染 tile 数 | == 布局行数 | 8/8、8/8、6/6、9/9、8/8（`--check` 从渲染 SVG 数调色板 fill） |
| numpy-only | `gate:imports` 通过 | 见 PR 复跑命令 |

对拍等级：计划 §5.3 写 **T2（`r-treemapify`）**；T2 要求「R 参考 + PNG 2% / 1%
+ 几何断言」三条同时成立。SIL-1236 已把 `refs-ext-layout-treemapify`（2.5.6）
解出，并用同源 CSV 出 4 张参考 PNG，但**像素腿实测 6.993% / 1.646%、
7.293% / 2.012%、48.281% / 25.815%、6.439% / 1.168%，没有一例 ≤2%，所以 4 例
仍记 T3**（不新增档位、不放宽阈值）。R 对拍数字保留为 **T3 的补证**：逐 tile
四边最大偏差 `8.88e-16 / 5.00e-16 / 7.22e-16 / 3.33e-16`；参考图与 CSV 入库
`examples/sil1209/refs/`（机读结论 `refs/manifest.json`），
`pixi run examples:sil1209:t2-refs:check` 不需要 R 也能复算。101 / 102 / 134 的
像素差几乎都在 R 的字体 / 描边；103 是 R 侧 `coord_fixed()` + 标题把上两格裁出
面板。行 104（SIL-1227 的交互首帧）不在本组 T2 参考范围，双渲染器证据见
`pixi run examples:sil1209:treemap:dual`。

### 2.5 复跑

```bash
pixi run test tests/test_layout_treemap.py       # 24 条：金标准 / 不变量 / 嵌套 / padding / start / 裁剪 / layout 下传
pixi run examples:sil1209:treemap:check          # 5 例几何 + IR 预算
pixi run examples:sil1209:treemap                # 逐例写 out/*.svg|png（不入库）
pixi run gate:imports                            # numpy-only
```

## 3. `B2-TREE`：聚类树布局（SIL-1216，6 例）

代码：`src/ggcore/layout/tree.py`；示例：`examples/sil1209/layout_tree.py`
（行 96 / 97 / 98 / 99 / 100 / 121）。坐标契约复用 §1 的 `LayoutResult` 骨架。

### 3.1 输入

三种形态都归一成 `Tree`（叶 `0..n−1`，内部节点 `n..2n−2` 按创建顺序编号，根是
`2n−2`）：

| 构造器 | 输入 | 用途 |
| --- | --- | --- |
| `tree_from_linkage(linkage)` | scipy 风格 `(n−1)×3`：`[left, right, distance]`，`0..n−1` 是叶、`n+i` 是第 i 行生成的内部节点 | 下游从 scipy / 自写聚类拿到的 linkage |
| `tree_from_hclust(merge, height)` | R `hclust` 的 `merge`（负数 `-k` 是第 k 个叶，正数 `j` 是第 j 行的簇）+ `height` | 与 R 逐位对拍、HEATMAP 的行/列聚类 |
| `tree_from_edges(parent, child, height)` | 父子边表 + 内部节点高度映射 | 任意层级（ggraph / 手工树） |

### 3.2 输出（不另立 `LayoutResult`）

- `tree_layout(source, projection=...)` → `LayoutResult`：
  `table` 是**段表**（每行一个 `geom_segment` 可画的直线段：`node` / `child` /
  `kind` / `x` / `y` / `xend` / `yend` / `height` / `heightend` / `angle` /
  `angleend`）；`order` 是**叶序**（原始叶号，`hclust$order` 口径）；`bounds`
  是 `(xmin, ymin, xmax, ymax)`。
- `tree_nodes(source, projection=...)` → `ColumnTable`：每节点一行（`node` /
  `parent` / `leaf` / `height` / `is_leaf` / `leaf_order` / `x` / `y`；圆形另加
  `angle` 度、`radius` 0..1）。HEATMAP / EDGE 取这张表，画分支用段表。
- `tree_projections(tree)` 一次给三种投影的段表。

| 投影 | 叶位 | 段 | 备注 |
| --- | --- | --- | --- |
| `rectangular` | 叶等距占 `[0, 1]`（第 k 个叶中心 `(k+0.5)/n`）；内部节点取子节点中点 | 每条边「竖段 + 父高度水平连接段」，共 `3(n−1)` 段 | 最常用；HEATMAP 取叶序 |
| `circular` | 叶等分圆周：第 k 个叶中心角 `360°·(k+0.5)/n`（0° 在 3 点钟、逆时针）；半径 `r = 1 − height/height_max`（叶在外圈、根在圆心） | 每条边「径向段 + 父半径上的圆弧折线」 | 节点表额外给 `angle` / `radius` |
| `diagonal` | 与矩形同一套叶位 / 高度 | 每条边一根「子 → 父」直斜线，共 `2(n−1)` 段 | `geom_edge_diagonal` 的简化语义 |

圆形投影的圆弧按**弦高误差**离散（§1 的口径）：

```
step = 2·acos(1 − max_chord_error_pt / radius_pt)     # 单段允许的最大圆心角
```

默认 `radius_pt = 200`、`max_chord_error_pt = 0.15`，调用方按实际版面覆盖。
弦高误差按物理半径算，所以离散段数不随数据尺度漂移。

### 3.3 叶序：R `hclust$order` 的逐位规则（**HEATMAP 必须照这个来**）

参考实现是 R 4.5.3 `stats::hclust`：C 例程 `hclust.f` 先做凝聚，再用 `HCASS2`
生成 `$merge` 与 `$order`。把 `HCASS2` 翻成树上的递归规则只有三条：

1. 两个子节点都是**叶**：原始叶号小的在左；
2. 一个**叶**、一个**内部节点**：叶在左；
3. 两个都是**内部节点**：**先合并出来的（合并行号小）在左**。

因为本模块的节点编号就是「叶 `0..n−1`、内部节点按创建顺序 `n..2n−2`」，三条
规则等价于**在每个内部节点把两个子节点按节点编号升序排列**，再对整棵树做先序
叶遍历：

```python
def leaf_order(tree):
    order, stack = [], [tree.root]
    while stack:
        node = stack.pop()
        if node < tree.n_leaves:
            order.append(node)
        else:
            left, right = sorted(tree.children[node])
            stack.extend((right, left))
    return order
```

验证：`tests/fixtures/tree_hclust_{monotone,ties,nonmonotone}.json` 共 34 个
case（R 4.5.3 生成，`pixi run -e refs refs:tree`），
`tests/test_layout_tree.py` 逐位比对 `hclust$order`，34/34 一致。

#### 并列高度 / 并列距离的 tie-break（修正计划 §5.2 的一处表述）

计划 §5.2 的风险栏写「`hclust` 的并列高度排序规则（按均值）要对齐」。按 R
4.5.3 的实现核对，这个说法**不成立**，需要在下游复用前讲清楚：

- `HCASS2` 的入参只有 `ia` / `ib`（合并历史），**没有 `height`**。叶序不可能按
  高度排序；高度并列时也不会去找「均值」。
- 两个内部子树高度并列时，左右由**合并行号**（谁先产生）决定，与高度数值无关；
  两个叶并列时按原始叶号；叶与内部节点并列时叶在左。`nonmonotone` 组
  （centroid / median / mcquitty，会出现高度倒挂）也逐位一致，正面证明叶序不读
  `height`。
- 「均值」出现在 **average linkage 的距离更新公式**里
  （`D(i∪j,k) = (|i|D(i,k) + |j|D(j,k)) / (|i|+|j|)`），不是叶序 tie-break。
  如果以后实现「从距离矩阵自建 hclust」，并列最小距离的 tie-break 要照
  `hclust.f` 的扫描顺序：`DMIN .GT. DISS` 是严格大于，扫描 `i = 1..n−1`、
  `j = i+1..n`，所以取**最先扫到的 `(i, j)`**，也不是均值。
- HEATMAP（SIL-1220）复用本模块时，行/列顺序一律以 `hclust$order`（即
  `tree_layout(...).order` / `tree.leaf_order()`）为准；不要另写一套「按高度
  均值」的排序，否则与 R `pheatmap` 对不上。

### 3.4 验收与 T3 补证

- 叶序：3 组 R 夹具逐位一致（34/34）；
- 高度：相对误差 ≤ `1e-9`（夹具按 double 精度输出）；
- 矩形段端点：4 in × 3 in 版面换算后 ≤ `0.1 pt`（测试按解析式逐段核对）；
- 圆形角度：叶角等分 `360°/n`、内部节点取子树角跨度中点，误差 ≤ `0.05°`；
- 圆弧离散：弦高 ≤ `0.15 pt`；
- 跨进程两次构建 sha256 相同（测试里起两个子进程核对）。

对拍等级：**T3**。计划 §5.2 的 T2 要求「R 参考 + PNG 2% / 1% + 几何断言」三条
同时成立；`r-dendextend` 1.19.1 已解出，但参考图由 `r-ggraph` 的版式驱动，与
示例的矩形 / 圆形 / 斜向三种投影不是同一张图，**像素腿没有共同基准**，所以 6 例
不记 T2。R 对拍保留为 **T3 的补证**：`refs:ext-layout:tree` 用示例的 24 个点
自己算距离 + average linkage，`pixi run examples:sil1209:t2-refs` 实测叶序
**24/24 逐位一致**、23 个合并高度的最大相对误差 **3.75e-15**（门槛 1e-9）。
双渲染器门槛与源站截图见 §8。

### 3.5 下游怎么接

- **HEATMAP（SIL-1220）**：用 `tree_layout(...).order` 定行/列顺序（§3.3），用
  `tree_nodes(..., "rectangular")` 画树状图，用 `tree_layout(...).table` 画分支；
  行/列聚类各一棵 `Tree`。
- **EDGE / 层次边捆绑（SIL-1223）**：直接用
  `tree_nodes(..., "circular" | "diagonal")`（节点坐标 + 半径 + 角度），捆绑控制点
  从同一张表插值；不要重新算叶序。
- **交互首帧（SIL-1216 行 98）**：`tree_layout(tree)` 的静态坐标就是首帧；zoom /
  brush 属于下游交互层，不在布局层。

## 4. `B2-HEATMAP`：聚类热图（SIL-1220，1 例）

代码：`src/ggcore/layout/heatmap.py`；示例：`examples/sil1209/layout_heatmap.py`
（行 124 `Cluster, heatmap`，SRplot / pheatmap）。坐标表复用 §1 的
`LayoutResult` 骨架，**不新增 IR 图元，也不改 `registry.py` 与两个渲染器**。

### 4.1 输入与坐标契约

`heatmap_layout(matrix, ...)` 的输出单位是 **pt**（设计尺寸下的点），原点在
矩阵本体左下角：本体占 `(0, 0) − (body_width, body_height)`，行按 `row_order`
自上而下、列按 `col_order` 自左向右。

| 参数 | 语义 | pheatmap 对应 |
| --- | --- | --- |
| `row_tree` / `col_tree` | `Tree` 或 `(n−1)×3` linkage；`None` = 不聚类 | `cluster_rows/cols` |
| `cutree_rows/cols` | 切 `k` 簇 | `cutree_rows/cols` |
| `cutree_rows_h/cols_h` | 按高度切（R `cutree(h=)`） | 无（pheatmap 只暴露 k） |
| `gaps_row` / `gaps_col` | 未聚类时的缝隙位置 | `gaps_row/gaps_col` |
| `row_annotation` / `col_annotation` | `{名称: 每行/列一个值}` | `annotation_row/col` |
| `body_width/height`、`cell_size` | 版面尺寸，或按正方形格子反推 | `cellwidth/cellheight` |
| `gap_pt`（4）、`track_thickness`（10）、`track_gap`（2）、`track_offset`（3） | 版面常数 | `unit(4/10/2/3, "bigpts")` |

**顺序的唯一来源是 §4 的 `Tree.leaf_order()`**（R `hclust$order`）。本模块不做
距离计算、不做 linkage 更新，也不写第二套聚类；示例里的 complete linkage 只是
造数据用（pheatmap 默认 `clustering_method = "complete"`）。

### 4.2 切分：`cutree(k / h)` 的语义（按 R 4.5.3 对齐）

`cutree(tree, k=..., h=...)` 逐位对齐 R 4.5.3 `stats::cutree` 与
`hclust-utils.c`：

1. **保留哪几行合并**：`k` 簇 = 保留前 `n − k` 行（`hclust` 的行序就是高度
   升序，所以等价于「在某个高度处切」）；`k = 1` 全 1，`k = n` 全单点。
2. **簇号编号**：C 代码在填结果时按 **原始观测号 `1..n`** 扫描（不是
   `tree$order` 树序！），第一次遇到的簇依次编号 1、2、3……所以簇号由「簇内最小
   的原始叶号」决定。`tests/test_layout_heatmap.py` 用 R 夹具逐位守这一条。
3. **`h` 换算**：`k = n + 1 − which.max(height > h)`，等价于
   `k = n − #{height ≤ h}`；高度**恰好等于** `h` 的合并算进低的一侧。`h` 小于
   最小高度得 `k = n`，大于等于最大高度得 `k = 1`。
   - R-devel 在换算前给 `h` 加 `1e-8`（注释写的是 S+6 的 `k(h+)` 口径）；
     **本仓钉的是 R 4.5.3，没有这个 epsilon**，夹具也来自 4.5.3，所以这里不加。
   - `h` 换算要求高度单调不减（R 的 `is.unsorted()` 检查）；centroid / median
     这类会倒挂的方法请直接用 `k`。
4. **pheatmap 的调用方式**是 `cutree(tree, k)` 位置参数，本仓用关键字
   `k=` / `h=`，两者只能给一个。

### 4.3 缝隙（gaps）与「占位语义」

`pheatmap::find_gaps()`：

```r
v <- cutree(tree, k)[tree$order]
which((v[-1] - v[-length(v)]) != 0)
```

即**叶序上相邻两格簇号变化处**，位置是 1-based 的第 i 与 i+1 格之间。切分
**不重排**行列（pheatmap 的 `mat = mat[tree$order, ]` 只用叶序），簇在叶序上
本来就是连续块，所以缝隙恰好落在块边界上。

缝隙**吃掉的是真实的版面空间**，不是叠一条白线：

```
cell   = (总宽 − 缝隙数 × gap_pt) / n
start_k = (k−1)·cell + gap_pt·#{缝隙 < k}        # 第 k 格左/上边界
```

所以本体总宽恒为 `n·cell + #{缝隙}·gap_pt`（默认 `gap_pt = 4`，即 pheatmap 的
`unit(4, "bigpts")`）。两条与 pheatmap 对齐的边界规则：

- 聚类时显式 `gaps_row/gaps_col` **不生效**：pheatmap 的聚类分支会把它置 NULL，
  再用 `cutree` 结果覆盖；本模块同样只在「未聚类」时使用显式 `gaps_*`。
- 未聚类时 `cutree_*` **被忽略**（pheatmap 的 cutree 分支只在聚类时为真）。

### 4.4 注释轨道

- 列轨道在矩阵**上方**、行轨道在矩阵**左侧**（pheatmap 的 `annot_col` 在
  t=3、`annot_row` 在 l=2）；离矩阵最近的是传入 mapping 的第一条，向外依次
  间隔 `track_gap`。矩阵边到第一条轨道近边 `track_offset`，轨道厚度
  `track_thickness`。
- **每一格的轴边界与对应 tile 的列/行宽共用同一个边界函数**（`_cell_starts`），
  所以轨道边界与 tile 边界在浮点上逐位相等（实测 0，验收门槛 0.1 pt）。
- 轨道类型：数值列按 **continuous**（`value` 是原值），其余按 **discrete**
  （`level` 是离散标签本身；`value` 是按 `sorted(unique)` 定的 level 下标）。缺失值进
  `value` 的 `na_mask`、`level` 为空串，颜色由调用方给（pheatmap `na_col`）。
- 轨道名不画：pheatmap 的 `annotation_names_*` 是装饰项，调用方按需补 ``text``
  节点；布局只给坐标。

### 4.5 树

复用 §3 的 rectangular 投影段表，只做一次仿射映射（不重算叶序）：

- 列树在**注释轨道之上**（pheatmap 的 t=2 在 t=3 上），根在上、叶端贴着轨道块；
  高度缩到 `height / (height_max × 1.05)`（pheatmap 的 `1.05` 留头，根不贴边）。
- 行树在矩阵**左侧**：高度沿 −x 生长（叶端在右、贴着行轨道），叶位沿 y 自上而下。
- 叶端 x（列）/ y（行）落在对应 tile 中心，实测偏差 0 pt（门槛 0.1 pt）。

### 4.6 验收口径与 T3 补证

`tests/test_layout_heatmap.py` 的数字断言：

- `cutree(k)` / `cutree(h)` / `find_gaps` 与 R 4.5.3 夹具逐位一致
  （`tests/fixtures/heatmap_cutree.json`，5 个 case：块结构、整数格点并列、
  n=4 手可核、转置（列方向）、ward.D2）；
- tile 矩形与 `find_coordinates()` 解析式的偏差 ≤ **0.1 pt**（实测 ≤1e-9）；
- 每个 tile 恰好 `cell_w × cell_h`；
- 缝隙吃掉恰好 `gap_pt`（≤ 0.1 pt）；
- 注释轨道边界与 tile 列/行宽偏差 ≤ **0.1 pt**（实测 0）；
- 树端与 tile 中心偏差 ≤ 0.1 pt（实测 0）；
- `bounds` 覆盖全部表、`cell_size` 给正方形格子、NA 不丢行列。

**T3 的补证（不构成 T2）**：`r-pheatmap` 1.0.13
（`refs-ext-layout-pheatmap`）已解出；`refs:ext-layout:heatmap` 用同一份 36×10
矩阵重跑 complete linkage，`pixi run examples:sil1209:t2-refs` 实测行序
**36/36**、列序 **10/10** 逐位一致（`cutree_rows = 4` / `cutree_cols = 2`
同参）。但 T2 的像素腿不成立：pheatmap 用 grid 版面（自带色阶图例 / 树高比例 /
字体），与示例的手工 `theme_void` 版面没有共同基准，2% 阈值无法判定；**缝隙也
不比**（pheatmap 1.0.13 不回传 `cutree` 的 gaps，仍由 base R 夹具守）。本模块
记 **T3**。双渲染器与源站截图见 §8。

**不改验收阈值**：2% / 1% 没有放宽，也没有为凑档位新增参考图。

复跑：

```bash
pixi run test -- tests/test_layout_heatmap.py   # cutree / 几何 / 轨道对齐
pixi run examples:sil1209:heatmap:check         # IR ≤ 512 KiB + 轨道↔tile ≤ 0.1 pt
pixi run -e refs refs:heatmap                   # 重生成 cutree 夹具（需 R 4.5.3）
pixi run examples:sil1209                       # 重画画廊（含热图）
```

## 5. `B2-VENN`：集合交集布局（SIL-1215，5 例）

代码：`src/ggcore/layout/venn.py`；示例：`examples/sil1209/layout_venn.py`
（行 106 / 119 / 126 / 129 / 147）。坐标契约与确定性统一走 §1；下面只写这个组件
自己的算法与验收口径。

### 5.1 `venn_layout()` 的分派

| 集合数 | 走法 | 依据 |
| ---: | --- | --- |
| 2 | 两圆解析解 | 半径由集合大小给出，圆心距由透镜面积二分反解 |
| 3 | 三圆解析解（两两透镜 + 三边定位） | 同上，第三个圆取正 y 的分支 |
| 4 | 4 个椭圆的坐标下降拟合 | 圆无法实现 4 集合的 15 个区域；椭圆可以 |
| > 4 | `upset_layout()` | 5 集合以上的面积正比 Venn 不可读，转 UpSet 矩阵 |

输入统一是「命名集合」：`{名字: 元素}` 或元素序列的序列（自动命名 `A`、`B`、…）。
同一元素出现在多个集合里就落在对应的交集区域——**区域计数完全由输入决定**，
不存在「输入计数与几何对不上」的中间状态。

### 5.2 2 / 3 集合的解析解

面积单位 = 计数（1 个元素 = 1 个面积单位），于是：

- 半径：`r_i = sqrt(|set_i| / π)`；
- 两两交叠：`|set_i ∩ set_j|`，用圆透镜面积公式反解圆心距 `d_ij`——固定
  **200 次二分**（不按误差提前退出，保证同一输入逐位可复现）；
- 2 集合：圆心在 `(±d/2, 0)`；
- 3 集合：`c0 = (0, 0)`、`c1 = (d01, 0)`、`c2 = (x, sqrt(d02² − x²))`，其中
  `x = (d01² + d02² − d12²) / (2·d01)`；取正 y 分支（写死）。
- 退化：两集合完全相同时 `d = 0`，两个圆重合；完全不相交时 `d = r1 + r2`。
  三集合的 `d01` 小于 `1e-6·√T` 时用一个极小值兜底，避免除零。

可行解条件：三个半径与三个两两交叠必须能落成一个三圆排布。**不满足时几何仍然
画得出来，但区域面积对不上**——残差照实写进 `meta`（见 §5.7），不静默、不伪造。

### 5.3 4 集合：椭圆迭代（固定参数化，跨进程 sha256 一致）

4 集合有 15 个区域，圆做不到，用 4 个椭圆拟合。解不唯一（不同实现摆出来的椭圆
完全不同），所以**参数化写死**：

1. **初值**：四个椭圆按 45° 风车摆放，`a = 1.2k`、`b = 0.6k`、圆心距原点
   `0.5k`、旋转角 `45° + i·90°`，其中 `k = sqrt(T / 5.484412838552033)`，`T` 是
   15 个区域的计数总和。`5.484412838552033` 是这族椭圆（k=1 时）在 4096×4096
   网格上的区域面积总和，`tests/test_layout_venn.py` 的 4 集合夹具直接用它。
2. **采样网格**：`[-half, half]²`，`half = 1.41·k`，边长 **320** 的等距网格；
   点在椭圆内按 `u = ((x−cx)cosθ + (y−cy)sinθ)/a`、`v = (−(x−cx)sinθ + (y−cy)cosθ)/b`、
   `u² + v² ≤ 1` 判定；区域面积按掩码累加（第 0 项「谁都不在」置 0）。
3. **参数顺序**：椭圆 0..3 × `(cx, cy, a, b, theta)`，共 20 个参数；每轮按这个
   顺序逐个坐标下降。
4. **迭代**：每轮每参数扫 **9 个候选值**（±span 内等距），接受使目标函数下降的
   那个；`span` 逐轮 ×0.7，共 **4 轮**。步长初值：圆心 `0.35k`、长短轴
   `0.2·|值|`、旋转 `0.2 rad`。
5. **夹取**：长短轴夹在 `[1e-6, 0.95·half]`，圆心按逐轴外接框收进网格
   （`|cx| ≤ half − sqrt((a cosθ)² + (b sinθ)²)`，y 同理），保证目标函数不会
   因为椭圆越界被裁而失真。
6. **目标函数**：`Σ((area_i − count_i) / T)²`（15 个区域），无随机数、无早停。

同输入 → 同参数 → 同字节：`tests/test_layout_venn.py`（见测试文件）用两个独立
Python 进程各算一次，sha256 必须相等；进程内两次调用也逐位相等。

**只承诺区域面积与标签一致，不承诺椭圆摆放位置**：不同实现（eulerr / VennDiagram
/ 本仓库）给出的椭圆参数可以完全不同，验收只比区域面积、区域标签与计数。对
「本来就不可能被 4 个椭圆精确表示」的输入（例如某个区域计数为 0，或大小比例
极端），拟合残差如实写进 `meta`，不做二次美化。

### 5.4 Chow-Ruskey：嵌套矩形划分（行 147）

`chow_ruskey_layout()` 从整块正方形（边长 `√T`）开始，按集合顺序逐位二分：第 k
位把当前每块矩形按「含 / 不含第 k 个集合」的计数比例切开，切分轴逐层交替
（先竖后横）。每块最终恰好对应一个交集区域，所以：

- 每个非空交集恰好一个矩形，面积 = `width × height` **严格正比**于计数（浮点
  相对误差 ≤ 1e-15，测试按 1e-9 断言）；
- 所有矩形是正方形的一个划分：互不重叠、总和 = T、都在 `[0, √T]²` 内。

与 SRplot 的 ChowRuskey 的差异：它的矩形沿嵌套环排布、集合轮廓是螺旋带；这里是
按位递归切分，矩形是「嵌套矩形」而不是螺旋。**只承诺区域面积与标签**，不承诺
排布与集合轮廓。5 个集合以上（`2^n` 个矩形）显式报错，请改用 UpSet。

### 5.5 花瓣图（行 129）

`flower_layout()`：中心圆 = 全体交集，外圈每集合一片椭圆花瓣（长轴沿径向，
长短轴比固定 0.55），花瓣面积 `πab` ∝ 集合大小，中心圆面积 ∝ `core`。
`regions["area"]` 是**几何面积**（`π·a·b` / `π·r²`），没有归一因子：半轴由面积
反解、全程不缩放，所以几何面积与计数只差浮点误差（实测 ≤3e-16），`meta` 三项
误差由这组几何面积算出，不硬写 0。

**避让只放大环半径，不缩放花瓣**。初始每个花瓣的圆心距原点 `core_radius + a_i`、
朝向按 `2πi/n` 均分；两片之间的间距用椭圆在「中心连线方向」上的支撑半径
`h(u) = sqrt((a·cosφ)² + (b·sinφ)²)` 表示（两片各自落在一条垂直于 `u` 的分割线
两侧是不重叠的充分条件），对**所有** `i < j` 取所需倍数并留 2% 余量，得到
`ring_scale ≥ 1`；圆心距整体乘 `ring_scale`，花瓣半轴与中心圆半径保持不变。
面积因此按构造成立，与放大倍数无关。

代价是环拉开后花瓣内端与中心圆之间出现缝隙；`layers["stems"]` 给出从中心圆边缘
到花瓣内端的连接线段（只影响观感，不参与面积与验收）。

`core` 可以显式给定（必须 ≤ 最小集合大小），否则取 `|∩ sets|`；`core = 0` 时不画
中心圆。

花瓣图**不是划分**：花瓣面积是集合大小，中心圆是交集大小，两者视觉上重叠，这是
plotrix / SRplot 的原意（读法：先看圆心，再扫花瓣）。

### 5.6 UpSet 矩阵（行 106 / 119）

`upset_layout()` 只列**出现过的**交集组合，按「频次降序、掩码升序」排序（掩码是
成员集合的位串），`top=` 可以只留前 N 列。

- 主表是交集柱：`xmin/xmax/ymin/ymax/label/count`，`ymax − ymin` 与 `count`
  **逐位相等**（不是 allclose）；柱高就是交集频次，不做归一化。
- `layers["matrix"]`：集合 × 交集的点阵（`filled` 区分实点 / 空点，空点也给出，
  UpSetR 默认会画）；
- `layers["segments"]`：一列里实点之间的连线（≥2 个成员才有）；
- `layers["set_sizes"]`：每个集合的大小（= `len(set)`，与柱高来自同一份计数）；
- `layers["labels"]`：柱顶计数的文本锚点。

### 5.7 误差口径

每个布局的 `meta` 都带三个数（`docs/notes/layout.md` 与测试同口径）：

| 键 | 定义 | 用途 |
| --- | --- | --- |
| `max_area_error` | `max_i |area_i − count_i| / T` | 图级误差，恒有界，用来抓「整块区域漂了」 |
| `max_region_error` | 计数 ≥ 1%·T 的区域里 `|area_i − count_i| / count_i` 的最大值 | 「区域面积误差 ≤1%」的验收口径 |
| `total_area_error` | `Σ_i |area_i − count_i| / T` | 整体积分口径 |

小于 1%·T 的区域不进 `max_region_error`：它们低于网格积分（320² / 640²）的分辨
率，单看相对误差只会测到离散化噪声。2 / 3 集合的解析解在测试夹具上 ≤ 0.4%
（含小区域），4 集合椭圆对可实现的输入 ≤ 1%。

### 5.8 验收：T3（T2 参考不可比）

计划 §5.1 的 T2 是 r-VennDiagram / r-UpSetR 的 PNG 2% / 1% 对拍。SIL-1236 已把
两个包解进 `refs-ext-layout-venn` / `refs-ext-layout-upset`（R 4.5.3），但**像素
腿仍不成立**，逐例理由：

- 行 106 / 119（UpSet）：UpSetR 的柱 / 点阵几何由它自己的 `upset()` 摆位，与
  我们的布局表不是同一套坐标；能对的只有交集计数，而计数已经逐位断言。
- 行 126（3 集合）：VennDiagram 的圆摆放是「够用即可」的 Euler 近似，**不是
  面积比例**解；拿它当 2% 参考会把两套不同的契约混在一起。
- 行 129（花瓣图）：参考实现是 plotrix，不在本环境清单。
- 行 147（Chow-Ruskey）：没有对应 R 扩展包。

因此 5 例保持 **T3** 口径（几何 / 面积 / 计数断言见上），双渲染器与源站截图
见 §8。复跑：

```
pixi run test -- tests/test_layout_venn.py     # 25 个用例：计数 / 面积 / 确定性 / 退化输入
pixi run examples:sil1209:venn:check           # 5 例的 T3 断言
pixi run gate:imports                          # numpy-only
pixi run docs:upstream-map:check               # 新增模块已登记
```

T3 判据（5 例逐条）：

| 行 | 口径 | 断言 |
| ---: | --- | --- |
| 106 | T3 | UpSet 柱高 = 交集频次（逐位）；13 个区域计数与成员统计一致 |
| 119 | T3 | 同上，7 集合 / 17 个交集；>4 集合走 UpSet 的分派有单测 |
| 126 | T3 | 3 圆解析解；7 个区域计数一致、面积误差 ≤1%（实测 0.21%） |
| 129 | T3 | 8 花瓣专用夹具（`ring_scale > 1`，覆盖避让分支）+ 示例：几何面积 ∝ 计数（≤1e-9）、任意两片重叠 ≤0.5%（8 片示例实测 0.0000%、ring_scale 1.4619）、core 计数一致 |
| 147 | T3 | 15 个矩形区域面积严格正比（≤1e-9）、互不重叠、合计 = 总数 |

T2 若要打开（不在本轮范围）：需要 R 侧给出与示例同源的面积比例几何
（VennDiagram 不提供，UpSetR 只给计数），再在 `docs/cases/` 建
`tolerance = { png = 0.02 }` 的 case；本轮不做，5 例保持 T3。

### 5.9 已知限制

- **4 集合椭圆**：只承诺区域面积与标签；对不可精确表示的输入残差可能 >1%，
  写进 `meta`（不隐藏）。不承诺椭圆参数、朝向、摆放。
- **Chow-Ruskey**：矩形排布是本仓库固定的「按位递归切分」，不是 SRplot 的螺旋；
  只承诺面积与标签。集合轮廓（把每个集合的矩形并集描边）本轮没做。
- **花瓣图**：花瓣面积是集合大小、中心圆是交集大小，两者视觉重叠（plotrix 的
  原意），不是面积划分；环放大后花瓣与中心圆之间有缝隙，用 `stems` 线连接。
- **UpSet**：只画出现过的交集组合；全零交集不画柱（`regions` 里也不会出现）。

## 6. `B2-PACK`：圆装箱（SIL-1218，8 例）

代码：`src/ggcore/layout/pack.py`；示例：`examples/sil1209/layout_pack.py`
（行 88 / 89 / 90 / 91 / 92 / 93 / 94 / 157）。

### 6.1 口径

| 约束 | 数值 | 怎么保证 |
| --- | --- | --- |
| 半径 ∝ √value | 相对误差 ≤ 1e-6（实测 2.2e-16） | 所有圆共用同一个缩放因子，半径比只剩浮点误差 |
| 包含于根圆 | `max(|c_i| + r_i) == root_radius` | 包围盒平移到原点后按最大包围圆等比缩放 |
| 不重叠 | 交叠面积 ≤ 1e-6（根圆半径 1 的口径） | 每个新圆放下前对**全部**已放圆做间隙检查；松弛再兜底 |
| 层级包含 | `dist(c_child, c_parent) + r_child ≤ r_parent` | 父圆半径 = 子圆包围半径 × `(1 + padding)` |

根圆圆心在原点、半径 `root_radius`（默认 1.0），所以 PACK 的画布是圆盘
`|c| ≤ root_radius`，不是 §1 的 (0,1) 方框；示例只补 `coord_fixed()`，不写
`scale_*_continuous(limits=)`。

层级布局里父圆**按设计**包住子圆，所以「不重叠」只约束**非祖先关系**的圆对；
`tests/test_layout_pack.py` 与示例的 `audit()` 都按这个口径断言。

### 6.2 算法

1. **front-chain 初排**。圆按半径从大到小（并列按输入序，`argsort(kind="stable")`）
   依次放下。链是已放圆按**边界顺序**排成的一条路径；每个新圆对所有相邻链对求
   「与两圆都外切」的位置（两个解，取与已放圆**质心**异侧的那个），候选按离质心
   由近到远排，**二分**找出第一个与全部已放圆都不相交的位置，插进链里。位置由
   两个相切条件解析解出，没有迭代试位。
2. **固定轮数排斥松弛**（`relax_rounds`，默认 8）。空间网格加速的成对排斥，把
   浮点相切留下的微观交叠（以及兜底路径放下的圆）推开；某轮没有交叠时提前退出。
3. **归一化**。包围盒平移到原点，按最大包围圆等比缩放；等比缩放不改变半径比与
   交叠关系。

三个实现细节值得写下来，否则很容易踩回去：

- **链不能剪枝。** 试过「把退到内部的链节点摘掉」把链长压到凸包大小，结果新圆
  只能贴着链端长：1k 个圆排成一条密度 0.005 的螺旋线。保留全链、靠二分找位置，
  密度 0.53–0.75，1k 仍只要 0.6 s。
- **「外侧」以质心为参照，不是原点。** 第一颗圆固定在原点，原点几乎总在布局
  边缘；用原点判外侧会把靠近原点的链对判反，候选位置大批落进已放区域。
- **层级要先给子布局重新居中。** 初排是从第一颗圆往外长出来的，包围盒中心不在
  原点；不把子圆挪回原点就量子圆包围半径，父圆会大约一倍（画出来就是大灰圈里
  缩着一小簇子圆）。

### 6.3 输出与顺序

`PackResult` 的 `x` / `y` / `r` / `value` / `depth` / `parent` / `label` 按
**输入顺序**（层级是 DFS 顺序）排；`order` 是放置顺序（`order[k]` = 第 k 个放下
的圆在输入里的下标）。`to_column_table()` 按 §1 的契约把行重排成**放置顺序**，
调用方用 `order` 映射回原行。层级结果里 `parent` 是扁平数组下标，顶层为 `-1`。

### 6.4 性能

| 场景 | 门禁 | 实测 |
| --- | ---: | ---: |
| 1k 圆（lognormal，σ=0.75） | ≤ 1.2 s（1 s + 20% 余量，3 次取最好） | **0.72 s**（空载时 0.56 s） |
| 5k 圆（同上） | 只要求不崩、不卡死 | **≈ 10.7 s** |

门槛是 `benchmarks/test_layout_pack.py`，任务名 `pixi run bench:layout-pack`；
**不挂进 `pixi run check`**：性能数字随 runner 抖动，当 CI 门禁只会让红绿取决于
机器（与 `pyodide:timing` 同一条理由）。5k 跑完后超过 180 s 判失败（真挂死时靠
pytest / CI 的进程超时，不靠这条断言）。
几何门槛 `pixi run examples:sil1209:pack:check` 是确定性的，已挂进 `check`。

### 6.5 与上游的对照口径

**T3**：计划 §5.4 的 T2 要求 PNG 2% / 1%，而 packcircles 的迭代解不唯一
（位置不能逐点对齐），**像素腿没有共同基准**，所以 8 例记 T3。
`r-packcircles` 0.3.7 已解进 `refs-ext-layout-packcircles`；T3 的数值补证由
`examples:sil1209:pack:check` 的 8 例断言承担（包含于根圆 / 非祖先不重叠 /
半径 ∝ √value），位置走人工视觉签收。没有拿 R 的圆心坐标做逐点对拍：两套算法
的松弛顺序不同，逐点比会把「解不唯一」误判成缺陷。

### 6.6 API

```python
from ggcore.layout import pack_circles, pack_hierarchy, PackNode

flat = pack_circles([40, 25, 16, 9, 4], labels=["a", "b", "c", "d", "e"])
tree = [
    PackNode(label="g1", children=(PackNode(9.0, "a"), PackNode(4.0, "b"))),
    PackNode(label="g2", children=(PackNode(16.0, "c"),)),
]
nested = pack_hierarchy(tree, padding=0.03)
nested.to_column_table()  # x / y / r / value / depth / parent / label（放置顺序）
```

`relax_overlaps()` 单独导出，方便其他布局复用同一套成对排斥。

## 7. `B2-PAIRS`：n×n 散点矩阵（SIL-1219，1 例；SIL-1196 行 5）

代码：`src/ggcore/layout/pairs.py`；示例：`examples/sil1209/layout_pairs.py`
（行 5 `Correlogram with the car package`）。

### 7.1 几何

`pairs_layout(features, *, xlim=(0, 1), ylim=(0, 1), gap=0)` 铺 n×n 等分格：

| 列 | 含义 |
| --- | --- |
| `row` / `col` | 0 起的行列号；行 0 在最上、列 0 在最左（阅读顺序） |
| `xmin` / `xmax` / `ymin` / `ymax` | 格子矩形，单位同 `xlim` / `ylim` |
| `x` / `y` | 格子中心（文本锚点用） |
| `is_diagonal` | `row == col` |
| `label` | 对角线格 = 变量名；其余为空串 |

- 扣掉 `gap × (n−1)` 之后**严格等分**：所有格子宽高逐位相等，相邻格共享边
  （`gap=0` 时前一格 `xmax` 与后一格 `xmin` 是同一个浮点表达式）。
- `bounds` 是整个矩阵的占用矩形，`order` 是行优先顺序（恒等）。
- 变量名非空、唯一（对角线标签要能区分子图）；`gap` 大到格子放不下时直接
  报 `PairsError`，不静默夹到 0。

### 7.2 行/列共享范围

`pairs_ranges(data, features=None)` 给每个变量一个 `(min, max)`：**第 j 列的
x 范围**与**第 j 行的 y 范围**都取 `ranges[j]`。于是：

- `pairs_limits(ranges, row, col) = (ranges[col], ranges[row])`；
- 交叉格 `(i, j)` 的 x 范围恒等于 `(j, i)` 的 y 范围（同一变量只量一次）；
- 非有限值（NaN / ±inf）忽略；整列没有有限值、非数值列、缺列都报
  `PairsError`；
- 常量列按 5% 对称撑开（0 用 ±0.5）——否则 `limits=(c, c)` 会把面板范围压成
  一个点、坐标轴退化。这条是**布局自己的口径**，写死以保确定性。

### 7.3 组合接线（复用 #163 的辅助函数）

布局层不 import `ggcore.composition`；示例按行/列调用
`align_scales(axis="x" | "y", limits="explicit", expand="first")` 把范围绑死后，
`wrap_plots(..., ncol=n, byrow=True)` + `plot_layout(widths=…, heights=…)` 拼网格。

- `plot_layout` 的 `widths` / `heights` 是**相对权重**（null unit），不是绝对
  长度；n×n 的格子边界是靠「每格固定槽位完全相同 + 权重相同」保证的，不是靠
  传等分长度。
- 外沿变量名（左侧竖排全名、顶部短名）做成**独立文本格**，不放进矩阵面板：
  这样每个矩阵面板的轴槽位都是零，18×15 规范化后列宽/行高才严格相等。
- 对角线只放变量名（`scatterplotMatrix(diagonal = FALSE)` 口径）。上游 car 默认
  `diagonal = "density"` 的单变量密度不在本轮：密度需要每条对角线自己的 y
  范围，会破坏「同行/同列共享范围」的契约；car 默认的 smooth / ellipse 回归线
  也不做（不引入统计拟合）。刻度数字同理留在外层（本轮只保留变量名）。

### 7.4 验收与实测

`pixi run examples:sil1209:pairs:check`（已挂进 `pixi run check` 的
`depends-on`）复跑三条断言并打印数字：

- 格子边界：36 格，实测 `94.948 × 94.948 pt`，**宽高最大偏差 0.000e+00 pt**
  （门槛 0.1 pt）；
- 行/列共享范围：36 个交叉格全部满足「同列 x 相同、同行 y 相同、
  `(i, j).x == (j, i).y`」；
- 标注不重叠：对角线标注最大 `25.62 pt`、左侧全名最大 `77.50 pt`，都小于
  94.948 pt 的格子宽/高（再留 1.6 pt margin）。

**T3**：计划 §5.5 的 T2 要求 PNG 2% / 1%，但 `ggpairs()` 默认对角线是密度、
非对角带 smooth / 相关系数，示例是 car 口径的「纯散点 + 对角变量名」；两者不是
同一张图，**没有共同像素基准**。`r-GGally` 2.5.0 已解进
`refs-ext-layout-ggally`（留作以后按 GGally 口径另立示例时用），本例保持 T3：
几何断言（格子边界 / 共享范围 / 标注）+ 双渲染器门槛 + 人工签收 PNG，
**没有新增 `docs/cases` 基线**，532 例快照不动。

### 7.5 复现

```bash
pixi run examples:sil1209:pairs          # 写 examples/sil1209/out/005-pairs.svg|png
pixi run examples:sil1209:pairs:check    # 几何 / 共享范围 / 标注放得下
pixi run test                            # tests/test_layout_pairs.py
pixi run gate:imports                    # 布局包仍是 numpy-only
```

## 8. 第二批 33 例收口（SIL-1236）

第二批的 7 个子任务（VENN 5 / TREE 6 / TREEMAP 4 / PACK 8 / PAIRS 1 / HEATMAP 1
/ GEOM 8）交付时仓库没有 `refs-ext-layout`，各自按计划 §2.1 退 T3。本节把四件
收口证据一次写清：环境、双渲染器、T2 参考、逐例归口。

### 8.1 `refs-ext-layout` 环境（8 个，各自 solve-group）

`pixi.toml` 新增 `[feature.refs-ext-layout]` 与 8 个 environment，每个包单独
`solve-group`：单个包解不出来只退那一组参考产线，不影响其它组。版本来自
`pixi.lock`（r-base 4.5.3 + ggplot2 4.0.3，与 `refs` 同 pin）：

| 包 | 锁定版本 | environment | 用途 |
| --- | --- | --- | --- |
| `r-ggraph` | 2.2.1 | `refs-ext-layout-ggraph` | B3-EDGE 的树投影参考（本批不取图） |
| `r-dendextend` | 1.19.1 | `refs-ext-layout-dendextend` | TREE：叶序 + 合并高度 |
| `r-treemapify` | 2.5.6 | `refs-ext-layout-treemapify` | TREEMAP：tile 坐标 + 参考 PNG |
| `r-packcircles` | 0.3.7 | `refs-ext-layout-packcircles` | PACK：包含 / 半径口径 |
| `r-VennDiagram` | 1.8.2 | `refs-ext-layout-venn` | VENN：3 集合对照（非面积比例） |
| `r-UpSetR` | 1.4.1 | `refs-ext-layout-upset` | VENN：UpSet 计数对照 |
| `r-pheatmap` | 1.0.13 | `refs-ext-layout-pheatmap` | HEATMAP：行/列顺序 |
| `r-GGally` | 2.5.0 | `refs-ext-layout-ggally` | PAIRS 口径对照（本批不取图） |

8 个 environment 全部 solve 成功（`pixi lock` 通过）；本批实际取 R 参考值的
**三个**组件：`refs:ext-layout:treemap` / `:tree` / `:heatmap`。PACK 不做 R 取图
（迭代解不唯一），由 `examples:sil1209:pack:check` 的数值断言承担。

### 8.2 33 例双渲染器

`pixi run examples:parity`（判据与 `viewer:parity` 同一个 `run_scene()`：涂色
集合相等、墨迹包围盒四边 ≤ 1 pt / 重心 ≤ 1 pt、墨迹差 ≤ 0.5% / 均值 ≤ 1%）：

- **33/33 pass**；图级差全部 `0.000%`，均值最大 `0.093%`（行 128 饼图矩阵），
  包围盒 / 重心最大 `0.0 pt` / `0.51 pt`（行 5 PAIRS），涂色集合逐例相等；
- 逐例数字与 T2/T3 归口在生成物 `docs/notes/sil1209-examples-parity.md`；
- 6 例最初报 `ValueError: could not broadcast`（VENN 4.4 in、PAIRS 8.6 in 这类
  小数英寸在 skia / resvg 两条光栅腿上差 1 px），已在 `run_scene()` 里补白到
  公共画布后复跑——不是布局或渲染缺陷。

### 8.3 T3 的补证：与 R 实现的数值对拍（不构成 T2）

R 侧脚本：`tools/refs/layout_{treemap,tree,heatmap}_ref.R`；输入 CSV 由
`pixi run examples:sil1209:layout-data` 导出；比对入口
`pixi run examples:sil1209:t2-refs[:check]`（`--check` 不需要 R）。

| 组件 | R 实现 | 比对 | 实测 | 归档 |
| --- | --- | --- | --- | --- |
| TREEMAP 101/102/103/134 | treemapify 2.5.6 | tile 四边坐标 | max\|Δ\| = 8.88e-16 / 5.00e-16 / 7.22e-16 / 3.33e-16 | T3 补证 |
| TREE（6 例共用） | dendextend 1.19.1 + `hclust("average")` | 叶序 + 23 个高度 | 叶序 24/24，高度 ≤ 3.75e-15 | T3 补证 |
| HEATMAP 124 | pheatmap 1.0.13 | 行序 / 列序 | 36/36、10/10 | T3 补证 |

参考资产：`examples/sil1209/refs/` 的 R 参考（4 张 PNG + 坐标 / 叶序 / 行序
CSV + `manifest.json`）合计 **29,113 B ≈ 28 KiB**；1221 的签收基线
`manifest-1221.json`（3,993 B）另计。

**T2 没有成立，档位不新增**：T2 的构成条件里 PNG 2% / 1% 是硬条件。treemap 的
4 张参考 PNG 实测图级 / 均值 = 6.993% / 1.646%、7.293% / 2.012%、
48.281% / 25.815%、6.439% / 1.168%，**没有一例 ≤2%，也不放宽**；101 / 102 / 134
的差几乎都在 R 的 `geom_text` 字宽与描边，103 是 R 侧 `coord_fixed()` + 标题把
上两格裁出面板。TREE / HEATMAP / PACK / PAIRS 的像素腿更不成立：R 包的版式与
示例的手工 `theme_void` 不是同一张图。所以 **33 例归口 T2 = 0 / T3 = 33**。上面
三组 R 对拍与 `examples/sil1209/refs/` 里的 4 张 PNG 都是**对照证据，不构成
T2**；机读结论见 `refs/manifest.json` 的 `tier` / `note` 字段。

### 8.4 逐例归口（33 例）

| 档位 | 例数 | 组件（行号） | 依据 |
| --- | ---: | --- | --- |
| T2 | 0 | — | 像素腿 2% / 1% 没有一例通过，不放宽 |
| T3 | 33 | VENN 106/119/126/129/147；TREE 96/97/98/99/100/121；TREEMAP 101/102/103/134；PACK 88–94/157；PAIRS 5；HEATMAP 124；GEOM 95/107/108/109/122/123/128/156 | 像素腿无共同基准或未过阈值；R 数值对拍只作 T3 补证（§8.3） |

双渲染器 33/33 全过，T3 的第二条证据腿在 33 例上都已补齐；剩下的是人工视觉
签收（各组件小节里的源站截图清单）。归口表由
`docs/notes/sil1209-examples-parity.md` 的机读摘要守着（`tiers = T2 0 / T3 33`）。

### 8.5 SIL-1221 的 8 例 T3 腿（双渲染器已交付，签收包待人工）

1221 已 `done`，这里补它交付时缺的两条证据腿：

- **双渲染器 = 已交付**：`pixi run examples:parity -- --component geom` 8/8 pass
  （逐例图级 0.000%、均值 0.001%–0.093%）。
- **源站截图签收 = 待人工**：仓库里没有这 8 例的源站图 URL，源站资产也未入库，
  本轮**没有取得源站侧截图**；下面 8 张是**我们的自渲染 PNG**（4×3 in / 72 dpi，
  288×216 px），只作并置基线，**不是源站截图，也不算 item 3 已签收**。
  `examples/sil1209/refs/manifest-1221.json` 记录每例的自渲染 PNG sha256、像素
  尺寸与 `signoff = "pending_manual"`。

| 行 | 自渲染基线（288×216 px） | 源站 | 签收要点（待人工） |
| ---: | --- | --- | --- |
| 95 | `.pixi/sil1221/95-sil1221-likert.png` | R Graph Gallery · likert | 双层轴 5+5 刻度、中性类中点 = 0 |
| 107 | `.pixi/sil1221/107-sil1221-bump-basic.png` | R Graph Gallery · ggbump | 名次 1..6 不越界、曲线在控制点相切 |
| 108 | `.pixi/sil1221/108-sil1221-bump-custom.png` | R Graph Gallery · ggbump | 末点标签贴控制点 |
| 109 | `.pixi/sil1221/109-sil1221-bump-highlight.png` | R Graph Gallery · ggbump | 高亮 2 层、图例只留 2 个系列 |
| 122 | `.pixi/sil1221/122-sil1221-circle-area.png` | R Graph Gallery · ggforce | 圆面积比 = 数值比 |
| 123 | `.pixi/sil1221/123-sil1221-half-circle-area.png` | R Graph Gallery · ggforce | 半圆张角 = π |
| 128 | `.pixi/sil1221/128-sil1221-pie-matrix.png` | SRplot · pie matrix | 6 饼 × 4 扇区、图例合并 4 键 |
| 156 | `.pixi/sil1221/156-sil1221-pie-types.png` | SRplot · 2D pie | 全圆 / 甜甜圈 / 半圆三类、图例 4 键 |

入口命令（重画基线后按上表并置；签收结论由人工补写，PR 不代签）：

```bash
pixi run examples:sil1221                       # 写 .pixi/sil1221/<行号>-<slug>.{svg,png}，288×216 px
pixi run examples:sil1221 -- --check            # 几何断言 + IR 预算 + 确定性
pixi run examples:parity -- --component geom    # 8 例双渲染器逐例数字
pixi run examples:sil1209:refs:1221-manifest   # 重写 manifest-1221.json（sha256 / 尺寸 / pending）
```

签收口径：并置只看三件事——①图形类别与扇区 / 圆的数量；②图例键数与合并方式；
③标注与轴的层级（双层轴、末点标签、半圆开口方向）。位置不逐像素比（ggforce /
ggbump / scatterpie / tastypie 不在 `refs-ext-layout` 清单，见 §8.1），所以这 8
例保持 **T3**，且 item 3 记为「双渲染器已交付、签收包待人工」。

## 9. `B3-LABEL-AVOID` · 标签避让（SIL-1228，5 例；SIL-1196 行 2 / 3 / 7 / 17 / 110）

代码：`src/ggcore/layout/label.py`；示例：`examples/sil1209/layout_label.py` 的
`plot_2` / `plot_3` / `plot_7` / `plot_17` / `plot_110`。纯 numpy，不 import
pandas / 渲染库；`ggcore.layout` 顶层只多导出了 `LABEL_DEFAULT_SIZE_PT`、
`LabelError`、`label_sizes`、`repel_labels`（不动已有导出）。

### 9.1 坐标契约

```python
from ggcore.layout import repel_labels

result = repel_labels(
    x,
    y,
    labels,  # 标签锚点：数据坐标，等长一维
    panel=(xmin, xmax, ymin, ymax),  # 含 expand 的 panel_params.x_range / y_range
    panel_size_pt=(width_pt, height_pt),  # plot_layout(build).panel_boxes[panel] × 72/2.54
    size_pt=8.5,  # 与 geom_text(size=) 同一字号（pt）
)
result.table  # x / y / label / angle / shift_pt / moved / anchor_x / anchor_y
result.layer("leaders")  # x / y / xend / yend，直接喂 geom_segment()
result.meta  # iterations / converged / max_overlap_pt / max_shift_pt / …
```

`panel` 的顺序是 `(xmin, xmax, ymin, ymax)`，不是 `(xmin, ymin, xmax, ymax)`——
与 `ggplot_build()$layout$panel_params` 一致。示例不是手填这个范围：先构建
**不含标签层**的基础图，用 `plot_layout()` 量面板物理尺寸、从 `panel_params`
读范围；基础图又用 `coord_cartesian()` 锁死范围，所以加标签不会反过来改变面板
几何。

`label_sizes()` 的宽度 / 高度来自仓库既有度量（`metrics.strwidth()` /
`strheight()`，英寸 ×72），高度再加 `descent()`；**没有新建字体表**。`metrics`
可注入，接口与 `ggcore.metrics.fallback.default_metrics()` 相同即可。

### 9.2 算法与确定性

1. **贪心候选**：按输入顺序逐条标签，在「锚点 + 8 个固定方向 × `step_pt` 的
   1…`max_rings` 环」里找第一个不与已放标签相撞、且不出面板的位置。方向顺序
   写死（右、左、上、下、四个斜向），没有排序、没有随机数。
2. **成对排斥松弛**：如果贪心仍有交叠，用 Jacobi 更新（位移先累加到 `delta`、
   再统一落位，与遍历顺序无关）互相推开，最多 `max_iterations = 200` 轮。
   落位后夹回面板内。
3. **引线**：位移超过 `leader_min_pt` 的标签记一条 `leaders` 行，从原始锚点连到
   bbox 上离锚点最近的点；位移很小的标签不会画出 0.2 pt 的毛刺。

全过程没有 RNG、没有依赖哈希顺序的容器；`tests/test_layout_label.py` 起两个
**独立子进程**重算同一份输入并比 sha256，示例的 `--check` 也在同进程重建两次。

`meta` 的口径：

| 键 | 含义 |
| --- | --- |
| `iterations` | 实际执行的松弛轮数；首轮就无交叠时为 `0`（不是「没算」） |
| `converged` | 1 pt 余量下是否已两两分开；200 轮后仍有交叠就是 `False` |
| `max_overlap_pt` | 收敛后仍差多少 pt 才分开；收敛时严格 `0.0` |
| `max_shift_pt` / `n_moved` / `n_leaders` | 最大位移、被推离锚点的条数、引线条数 |

**不会假装收敛**：面板放不下时返回 `converged=False` 与真实的
`max_overlap_pt`，不静默夹到「看起来没重叠」。这条由
`test_repel_reports_failure_instead_of_faking_convergence` 守着。

示例的基础图额外加了 `theme(plot.margin = margin(4, 4, 4, 4))`：避让只保证
标签不出**面板**，标签贴到面板边时字形的抗锯齿外沿会顶到**页面**边；4 pt
页边距给这圈外沿留余量。它改变面板物理尺寸，所以 §9.3 的数字都按加边距后
的版面实测（改边距会改变最小间隙，不要拿旧数字对比）。

### 9.3 验收与实测

`pixi run examples:sil1209:label:check`（已挂进 `pixi run check` 的
`depends-on`）逐例复算几何并打印数字。判据只用「两两 bbox 不重叠 + 1 pt
余量」，不比对 ggrepel 的具体位置（T3，见 §9.4）。

| 行 | 标签数 | 迭代 | 收敛 | 最小实际间隙（含 1 pt 余量） | 设备度量再量 | 引线 | IR |
| ---: | ---: | ---: | :---: | ---: | ---: | ---: | ---: |
| 2 | 16 | 0 | ✅ | **+1.217 pt**（余量后 +0.217） | +1.490 pt | 15 | 1,831 B |
| 3 | 8 | 0 | ✅ | **+11.889 pt**（+10.889） | +12.162 pt | 8 | 2,433 B |
| 7 | 12 | 0 | ✅ | **+5.011 pt**（+4.011） | +5.268 pt | 12 | 1,842 B |
| 17 | 4 | 0 | ✅ | **+21.143 pt**（+20.143） | +21.410 pt | 4 | 2,609 B |
| 110 | 6 | 0 | ✅ | **+1.531 pt**（+0.531） | +1.775 pt | 6 | 3,581 B |

「迭代 0」= 贪心候选一次就满足了 1 pt 余量，松弛循环没有执行——这五例的
`converged` 都是 `True`、`max_overlap_pt` 都是 `0.0`。最挤的是行 2（16 个
车型标签，最小实际间隙 +1.217 pt）与行 110（平行坐标右端 6 条，+1.531 pt），
都大于 1 pt 门槛；没有一例需要引线短于 1.5 pt。

**两条度量口径都量了一遍**：布局用兜底表
（`ggcore.metrics.fallback.default_metrics()`），设备侧用 `ggskia` 的
`ShaperMetrics`（PNG / SVG 真正排字的那份）。这 7 例的拉丁标签宽度两者
**逐位一致**（最大差 `2.8e-14 pt`，相对 `4.4e-16`）；示例的 `--check` 仍把
设备口径的 bbox 独立再量一遍，避免「布局自己说没重叠」的自证。

> 注意：`build_scene()` **不传** `metrics=` 时用的是场景构建器的粗兜底
> `_FallbackMetrics`（0.6 em/字符）。它比真实字宽保守得多（`Toyota Corolla`
> 71.67 pt vs 兜底表 / 设备 54.70 pt，+31%），会同时改变 IR 的 `text.width` 与
> 版面。本组示例的 IR 用 `metrics=default_metrics()` 量、PNG/SVG 用 `ggsave`
> （`ShaperMetrics`），两边一致；调用方若拿裸 `build_scene()` 的 IR 去比这里的
> 数字，必须显式传同一份度量，否则数字没有可比性。

### 9.4 与 ggrepel 的观感差距（逐条）

本任务没有 `refs-ext`（r-ggrepel / r-geomtextpath）环境，按计划 §2.1 退
**T3**：只比「无重叠 + bbox / 墨迹」，不逐点比对位置。差距按影响从大到小：

1. **只避标签，不避数据点**：ggrepel 会把标签从同一层的点上也推开
   （`point.padding` / `box.padding`），本模块只保证**标签之间**不撞；被别的点
   压住时不会自动再挪。
2. **没有全局力模型与重排优先级**：ggrepel 每轮按重叠数重排标签、随机扰动，
   再用模拟退火求整体更均衡的解；本模块是「输入顺序 + 固定方向贪心 + 成对
   推开」。前者观感更均匀，后者可复现。T3 不比位置，正是为了不把这种非唯一解
   判成红。
3. **候选位置少**：ggrepel 在扩张的圆 / 椭圆上采样大量候选；本模块只有 8 个
   方向 × 24 环（192 个候选），复杂拥挤场景会更快用尽，然后靠松弛硬推。
4. **不丢标签**：ggrepel 有 `max.overlaps`，放不下时丢弃并警告；本模块从不
   丢标签，放不下就如实 `converged=False`。示例里 5 例都收敛，没有触发。
5. **引线只有直线段**：没有曲线 / 折线绕障碍、没有 `arrow`、没有
   `min.segment.length` 的省略策略；只有「位移 > 1.5 pt 才画」这一档。
6. **不做标签旋转拟合**：`angle` 由调用方给定（本组都是 0°）；ggrepel 也主要
   靠用户指定，但它的候选布局会随旋转框变化。
7. **不做 `position_dodge` / `nudge_*` 的组合语义**：避让发生在布局层，输入是
   已经算好的锚点；与 `position_*` 的叠加要调用方自己按顺序组合。
8. **没有 `seed` 可调**：确定性是硬约束，重复运行逐位相同；代价是同一份数据
   永远得到同一个「够用但不最优」的布局。

这些差距不影响验收：验收只看 1 pt 余量下是否零重叠、引线与 bbox 是否一致、
IR 是否在预算内。

### 9.5 复现

```bash
pixi run examples:sil1209:label            # 逐例写 out/<行号>-<slug>.{svg,png}
pixi run examples:sil1209:label -- --only 2
pixi run examples:sil1209:label:check      # bbox / 迭代 / 引线 / IR / 确定性
pixi run pytest -q tests/test_layout_label.py
pixi run gate:imports                      # 布局包仍是 numpy-only
```

## 10. `B3-LABEL-AVOID` · 沿路径文字（SIL-1228，2 例；SIL-1196 行 1 / 9）

代码：`src/ggcore/layout/textpath.py`；示例：`plot_1`（散点 + 两条趋势线）与
`plot_9`（三条密度曲线）。只产出坐标表，**不改 IR、不改渲染器**：逐 glyph 的
`x` / `y` / `angle` 直接喂现有 `geom_text(angle=)`。

### 10.1 坐标契约

```python
from ggcore.layout import textpath_layout

result = textpath_layout(
    path,  # (m, 2) 数据坐标折线；m ≥ 2
    "label" | ["a", "b"],  # 一条或多条（首尾相接）
    panel=(xmin, xmax, ymin, ymax),
    panel_size_pt=(width_pt, height_pt),
    size_pt=8.5,
    offset_pt=0.0,  # 正 = 屏幕上方；0 = 锚点落在路径上
    just="centre",  # left / centre / right
    upright=True,  # 切线朝左时翻正
)
result.table  # x / y / label（单 glyph）/ angle / label_id / glyph_index / arc_pt
result.meta  # n_labels / n_glyphs / advance_pt / kerning_delta_pt / …
```

`panel` / `panel_size_pt` 与 §9.1 完全同一口径；弧长、advance、偏移全部在 pt
里算，再回数据坐标。

### 10.2 弧长采样与 upright

1. 折线先按 `max_step_pt = 0.25 pt` 线性加密（只增加采样点，不改变几何），
   累计弧长后按「弧长 → 点」反演；反演误差记在 `meta["max_anchor_error_pt"]`。
2. 每条标签的整段 advance 在路径上居中（`just="centre"`），逐 glyph 的锚点取
   **自身 advance 的中点**，而不是字符起点；这样旋转围绕字形中心，视觉上不会
   整体偏半格。
3. `angle` 用局部切线的**版面斜率**：pt 空间 `atan2(-dy, dx)`（页面 y 向下，
   IR 角度逆时针）。所以数据 y 增大（屏幕上向上）时角度为正；面板不是正方形时
   对角线不是 45°，而是 `atan2(height_pt, width_pt)`。
4. `upright=True`：若标签中点切线朝左（`cos(angle) < 0`），整段旋转 180° 并
   **倒序**排 glyph，文字仍从左往右读。`upright=False` 时保留「沿路径倒着走」
   （角度 180°、x 随字符顺序递减），两者在测试里各钉一条。

### 10.3 度量与 kerning

逐 glyph 的 advance 来自 `metrics.strwidth()`（兜底表），**不做跨字 shaping**：
`"AV"` 这类字对的 kerning 会被逐字相加多算一点。整段 advance 与逐字之和的差
记在 `meta["kerning_delta_pt"]`，不静默吞掉：

| 行 | 标签 | 整段 advance | 路径长度 | `kerning_delta_pt` |
| ---: | --- | ---: | ---: | ---: |
| 1 | `linear trend` | 45.377 pt | 281.962 pt | −7.1e−15 pt |
| 1 | `quadratic trend` | 60.505 pt | 285.153 pt | −1.4e−14 pt |
| 9 | `Group A, n=12` | 55.524 pt | 189.004 pt | **+0.315 pt**（0.57%） |
| 9 | `Group B, n=12` | 55.524 pt | 123.867 pt | 0 pt |
| 9 | `Group C, n=12` | 55.993 pt | 104.145 pt | 0 pt |

只有 `Group A, n=12` 有可测的差异（`A,` 字对），0.315 pt 远小于 0.5 pt 的锚点
门槛；其余两条为 0。不做 shaping 与 `docs/notes/metrics-ledger.md` 的兜底表能力
边界一致，浏览器与 CPython 量出同一个数。

### 10.4 验收与实测

| 行 | 标签 / glyph | IR | text 节点 | glyph 锚点偏差 | offset 偏差 | 点到原始折线偏差 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 2 / 27 | 5,693 B | 18 | **2.84e−14 pt** | 9.77e−15 pt | 3.47e−05 pt |
| 9 | 3 / 39 | 18,538 B | 40 | **1.42e−14 pt** | 1.33e−14 pt | 3.52e−03 pt |

- 「glyph 锚点偏差」= 弧长反演出的点与请求弧长处的点之差，门槛 0.5 pt。
- 「offset 偏差」= 实际偏移距离与 `|offset_pt|` 之差，门槛 0.5 pt。
- 「点到原始折线偏差」由示例独立复算：把 glyph 锚点和**未加密的原始折线**都
  换成 pt，量最短距离；它同时验证了「加密只加采样点、不改变几何」。最大值
  3.52e−3 pt 出现在行 9 的折线拐点附近，仍远小于 0.5 pt。

**IR 体积**：一条 100 字标签最坏会拆成 100 个 `text` 节点（角度全不同），所以
任务要求盯预算。本组最大是行 9 的 18,538 B（39 个 glyph，密度曲线角度逐字变化，
每个 glyph 一个节点），行 1 只有 5,693 B（直线段角度相同，场景构建器把同角度
的连续 glyph 合成一条 `text` 节点：27 个 glyph → 18 个节点）；都低于 100 KiB。
节点合并不改变语义，也不会把不同角度的 glyph 合到一起。

### 10.5 与 geomtextpath 的差距（逐条）

1. **逐 glyph 定位，不走 SVG `textPath`**：浏览器 / skia 都按单值 `rot` 画字，
   所以路径上每个 glyph 一个 `text` 节点；`geomtextpath` 用 `textPath` 一次画完，
   IR 更小。代价已量化（§10.4），100 KiB 预算内可接受。
2. **没有跨字 shaping / kerning**：只有逐字 advance；差异记进
   `kerning_delta_pt`（最大 +0.315 pt）。`geomtextpath` 走设备 shaping，连写与
   字对重排完整。
3. **没有富文本**：粗体 / 斜体 / 上下标 / plotmath 一律按纯文本排；`geomtextpath`
   的 `rich_text` 不在本轮。行 17 的富文本标签按纯文本降级（见
   `docs/notes/sil1209-examples.md`）。
4. **参数子集**：只支持 `offset` / `just` / `upright` / `gap` / `size`；
   `spacing`、`padding`、`halign`、`vjust`、`text_smoothing`、
   `remove_long`、`gap` 的 em 口径都没有。标签比路径长时直接报
   `TextPathError`，不截断、不缩字号。
5. **没有多子路径 / 闭合环的特殊语义**：折线按输入顺序排字；闭合环需要调用方
   自己给出起点与方向。
6. **没有标签间避让**：`gap_pt` 只管同一次调用里多条标签的间距；不同调用之间
   的 glyph 重叠不检测（行 9 的三条曲线由调用方按曲线分开）。
7. **没有 `angle` 覆盖 / 逐字偏移**：角度完全由切线决定；`geomtextpath` 允许
   用户覆盖与沿路径微调。
8. **没有 `vjust` 基线控制**：glyph 基线固定为 `middle`，偏移只沿法线方向。

### 10.6 复现

```bash
pixi run examples:sil1209:label -- --only 1 9
pixi run examples:sil1209:label:check
pixi run pytest -q tests/test_layout_textpath.py
pixi run viewer:parity:report:check:measure   # 双渲染器门槛（全量 549 例）
```

`viewer:parity` 只枚举 `docs/cases/*`（`ci = true`）的案例，本组 7 例没有参考图、
不是 `docs/cases` 条目，因此**这道门槛不覆盖本组**；它是仓库级的双渲染器回归，
用来保证「同一份 IR 在 skia 与浏览器 DOM SVG 两条腿上仍然一致」。本组自己的
证据是 `--check` 的几何断言 + IR 预算 + 逐例 SVG/PNG 视觉签收。要把本组也纳入
双渲染器逐例对拍，需要先有 `refs-ext` 参考图并把 7 例建成三文件 case。

## 11. `B3-NETWORK`：网络布局 FR / KK / circle / layered（SIL-1225，7 例；SIL-1196 行 46–52）

代码：`src/ggcore/layout/network.py`；示例：`examples/sil1209/layout_network.py`。
本组件只做纯 numpy 数值：输入节点 / 边，输出 `LayoutResult`；节点走
`geom_point`、边走 `geom_segment`、标签走 `geom_text`，**没有新增注册名、
没有改 IR / 渲染器**，既有 549 例基线零位移（见 §11.7 的证据）。

### 11.1 输入与输出契约

```python
graph = network_graph(nodes, edges, weights=None, sizes=None, layers=None)
result = network_layout(graph, layout="fr", node_radius=None)
```

- `nodes`：标签序列（转字符串；重复标签报错）。`None` 时从边推导：整数边取
  `0..max`，字符串边取 `sorted` 后的唯一标签。
- `edges`：`(E, 2)`；元素可以是节点下标或标签，不能混用。自环与重边**保留**。
- `weights`：非负有限；缺省全 1。`sizes`：正的有限；用于默认半径
  `0.5·√(size / max(size))`（最大值对应 0.5）。
- `layers`：`layered` 的显式层号（非负整数）；其余布局只把它原样输出到
  `layer` 列，不参与坐标。
- 主表列：`x` / `y` / `label` / `size` / `radius` / `degree`（`layered` 多
  `layer`）。附加图层：`edges`（`x` / `y` / `xend` / `yend` / `weight` /
  `from` / `to`；自环已剔除）、`labels` 和 `self_loops`。
- `degree` 与 igraph 一致：自环在端点上计两次、重边各算一条。
- `LayoutResult.order` 只在 `layered` 里给出放置顺序（按层、层内 rank）；
  FR / KK / circle 的行序就是输入下标。

**坐标**：布局先在单位间距空间里算，然后按包围盒把位置与半径**同除**一个
因子，归一化到 `[-0.5, 0.5]`。半径比值在归一化前后不变，所以
「中心距 ≥ 两半径之和」的契约与画布尺寸无关。

**不重叠**：`separate=True`（默认）时跑一次空间网格检查，取所有可能相交点对
的最大需求比 `(r_i + r_j) / dist` 作为放大因子，**一次性整体等比放大**
（位置 ×factor、半径不动）。等比放大不改变布局形状，但一次就消除全部穿透；
残余穿透 ≤1e-6（实测 `max_overlap = 0`）。半径显式给定时，`node_radius` 与
面板宽度的换算写在示例里：`radius = size_mm / 2 × (72/25.4) / panel_width_pt`，
所以布局断言与「画出来两圆不重叠」是同一套口径。

### 11.2 初值、迭代轮数与收敛判据

| 布局 | 初值 | 默认轮数 | 收敛判据 |
| --- | --- | --- | --- |
| FR | 行主序网格，间距 1，整体居中（`grid_positions()`） | 小图（n ≤ `EXACT_PAIR_LIMIT = 512`）50 轮；大图 20 轮（`LARGE_ITERATIONS`） | 连续 3 轮最大位移 < 1e-3 个长度单位就提前退出 |
| KK | 同一份网格 | 50 轮（`DEFAULT_ITERATIONS`） | 连续 3 轮最大位移 < 1e-9（stress majorization 已基本不动） |
| circle | 圆周，12 点方向起逆时针，相邻弦长 = 1 | 0 | 解析解 |
| layered | 最长路径分层 + 层内输入序 | 4 轮重心上下扫描（下 / 上交替） | 固定扫描轮数；没有连续判据 |

- **FR 力模型**：斥力 `k² / d`、边吸引 `d² / k`（`k = 1`），温度从 2 线性降到
  0，每轮位移按 `min(|F|, T)` 截断。小图精确 O(n²)；大图用**等距抽样的 64 个
  斥力源**（每个源代表 `n / 64` 个节点）近似远场，再加空间网格上截断半径 1.5
  的近场精确斥力，避免抽样远场漏掉局部导致塌缩。抽样点由
  `np.linspace(0, n-1, 64).round()` 唯一化，没有随机数。
- **KK**：全 1 权重走 BFS 最短路，带权走逐源 Dijkstra（邻接表按
  `(下标, 权重)` 排序，浮点累加顺序与输入边序无关）。节点数上限
  `KK_MAX_NODES = 1000`（n×n 最短路矩阵的内存），超过显式报 `NetworkError`
  并提示改用 `fr` / `layered` / `circle`，不静默降级。
- **并列 tie-break**：网格初值按输入下标排；FR / KK 的力按边序累加，但
  `network_layout` 内部先把边按 `(min(u,v), max(u,v), weight)` 排序，所以
  **边的输入顺序不影响结果**；`layered` 的重心排序键是
  `(重心值, 输入下标)`，同层全连接时所有重心相等 → 层内保持输入顺序。
- **收敛只影响提前退出**，不影响确定性：同一输入在同一份 numpy 上跑到同一轮。
  大图的 20 轮是固定上限，不是「跑到收敛」。

### 11.3 退化输入的行为

| 输入 | FR | KK | circle | layered |
| --- | --- | --- | --- | --- |
| **孤立点** | 正常参与斥力 | 不进应力计算；布局后按输入下标摆在主图外圈（半径 = 主图最大半径 + 1） | 正常入圆 | 与无边节点一起留在第 0 层 |
| **自环** | 忽略（不产生力）；`degree` +2；只进 `self_loops` 图层 | 同左 | 同左 | 同左；不算层内邻居 |
| **重边** | 吸引力按条数累加 | 最短路取最小权重；同权重没有影响 | 无影响 | 同向重边只算一次邻居关系 |
| **同层全连接** | 不涉及 | 不涉及 | 不涉及 | 重心全部并列 → 按输入下标稳定排序，层内保持输入顺序 |
| **环（有向）** | 力模型不关心方向 | 距离按无向图算 | 无影响 | 迭代 DFS 标记回边并丢弃，再按 DAG 最长路径分层（确定解） |
| **空图 / 单点** | 空表 / 原点 | 空表 / 原点 | 空表 / 原点 | 空表 / 原点 |

### 11.4 与上游 / 参考图的口径（T2 → T3）

行 46–52 的上游是 R Graph Gallery 的 igraph 示例（`layout_with_fr()` /
`layout_with_kk()` / `layout_in_circle()` / `layout_with_sugiyama()` 一类）。
**位置本身不可逐点对齐**：力导向 / 应力解依赖初值、温度调度与浮点路径，
不同实现之间只承诺「同一族的形状」。

- T2 需要 `r-igraph` / `r-ggraph` 产出 PNG 再按 2% / 1% 对拍；`refs-ext-layout`
  的 8 个 environment 已随 SIL-1236 / PR #176 落地（`r-ggraph` 2.2.1 在
  `refs-ext-layout-ggraph`），但清单里没有 `r-igraph`，且该组本轮不取图——所以
  本组件没有参考 PNG，R 数值腿只作 **T3 补证**。
- 所以 7 例按计划 §2.1 退 **T3**：数值断言（不重叠 / 端点一致 / 跨进程
  sha256）+ 双渲染器门槛 + 人工视觉签收（`examples/sil1209/out/*.svg|png`）。
  没有新增 `docs/cases` 基线（7 例不是 `docs/cases/*/plot.py`，`gate:pyodide`
  不枚举它们）。
- 若要补 T2，需先为 `r-igraph` 单立 solve-group 并把行 46 的四个面板与行 47–52
  的 `expected.png` 补进来（不在本轮范围）；位置差异仍只做 T3 签收。

### 11.5 性能（10k 节点 / 50k 边 ≤ 1.5 s）

`pixi run bench:layout-network`（`benchmarks/test_layout_network.py`，3 次取
最好、不进 CI）：

| 项 | 实测（本机 linux-64 / CPython 3.12.16 / numpy 2.5.4） | 门槛 |
| --- | ---: | ---: |
| FR 10k 节点 / 49,993 边，完整 `network_layout()`（20 轮） | **1.10 s** | ≤ 1.5 s |
| circle 10k | 81 ms | ≤ 1.5 s |
| layered 10k / 50k | 349 ms | ≤ 1.5 s |
| `circle_positions(10k)` | 0.2 ms | — |
| `layered_positions(10k, 50k)` | 224 ms | — |

大图 FR 的 O(n·m) 抽样路径与 §11.2 一致；小图精确路径实测：200 节点 68 ms、
512 节点 536 ms（均含分离与装表）。性能门槛不挂进 `check`：数字随 runner 抖动
（与 `bench:layout-pack` 同口径）。

### 11.6 边不穿过无关节点（软断言）

`edge_crossings(pos, edges, radii)` 逐边算「点到线段距离」，统计穿过无关节点
圆的边数；`audit_network(result)` 把它和最小中心距 / 最大穿透一起打包给示例
`--check` 用。这是**软断言**：力导向布局不能保证 0（行 46 layered 的
`0 → 6`、`2 → 8` 这类跨层长边会压过同列节点，实测 2 条），示例只打印不判红；
硬断言只有「不重叠 / 端点一致 / 跨进程 sha256」。

### 11.7 验收与复跑

```bash
pixi run test                          # 含 tests/test_layout_network.py（54 条）
pixi run examples:sil1209:network      # 写 out/<行号>-<slug>.{svg,png}
pixi run examples:sil1209:network:check  # IR ≤ 512 KiB + 不重叠 + 两种输入一致
pixi run bench:layout-network          # 10k / 50k 性能门槛（3 次取最好）
pixi run snapshots:check               # 311/311，既有 549 例零位移
pixi run lint                          # ruff check / format
```

示例不新增 `docs/cases` 基线（7 例不是 `docs/cases/*/plot.py`），双渲染器门槛
（`viewer:parity:report:check:measure`）不枚举它们；本组的双渲染证据由 7 例的
SVG/PNG 人工签收与本文件的坐标契约承担。

示例实测（`--check` 输出）：7 例 11 个面板的 IR 4.1–5.1 KiB（门槛 512 KiB），
最小中心距/半径和 12.5–30.3（门槛 ≥ 1 − 1e-6），最大穿透 0，边穿点
0 / 0 / 0 / 2（行 46 四个布局）其余 0；同进程两次构建 IR 字节相同。
跨进程 sha256 由 `tests/test_layout_network.py` 真起两个子进程覆盖四种布局。

## 12. `B3-VORONOI`：Voronoi 树图（SIL-1226，1 例；SIL-1196 行 136）

代码：`src/ggcore/layout/voronoi.py`；示例：`examples/sil1209/layout_voronoi.py`
（行 136，SRplot `Voronoi treemaps` 的两级结构）。输出沿用 §1 的
`LayoutResult`；示例只接 `geom_polygon` / `geom_path` / `geom_text`，**不改 IR、
不改渲染器、不新增 geom / 注册名**。`layout/__init__.py` 只在文件末尾追加导出。

### 12.1 坐标契约与输出

- **坐标空间**：根区域是 `xlim × ylim` 的矩形（默认 `(0, 1)²`，npc 口径）；
  每层子单元都是父凸多边形内的凸多边形。布局层不输出 pt / cm / 页面坐标。
- `voronoi_treemap(data, value, levels=(), labels=None, xlim=…, ylim=…, rounds=12, seed=0)`
  的 `levels` 从粗到细给层级列；空表示每行一个叶子。`value` 必须是正有限数，
  NA / 非正值按 `treemapify()` 同口径丢掉并计入 `meta.dropped_rows`。
- **主表**：每行一个叶子多边形的顶点，列 `x` / `y` / `group` / `label` /
  `value` / `parent` / `path` / `level`。`group` 唯一标识一个叶子；`path` 是
  层级键用 `/` 连接，`parent` 是去掉最后一层的前缀（根层为空串）。
- **区域表** `regions`：每行一个叶子，列 `group` / `label` / `value` / `area`
  / `target_area` / `area_error` / `x` / `y` / `parent` / `path` / `seed_x` /
  `seed_y` / `level`。`target_area` 是按 `value` 比例算出的「加权版应有面积」，
  `area_error = |area / target_area − 1|`，只用于量化无权版与源站的差异。
- **附加图层**：
  - `layers["labels"]`：叶子标签锚点（`x` / `y` / `label` / `value` / `area`
    / `level` / `group` / `path`）；
  - `layers["groups"]`：内部节点标签锚点；
  - `layers["parents"]`：内部节点多边形（`x` / `y` / `group` / `label` / `path`
    / `area` / `level`），给类别边界 / 面积核对用。
- `order` 是每个叶子的首个输入行下标（0-based），聚合到同一叶子键的多行取第一行；
  表内行序是**放置顺序**，不是输入行序。

### 12.2 算法

1. **Bowyer–Watson Delaunay**（`delaunay()`）：逆时针超级三角形、逐点找外接圆包含
   它的坏三角形、取坏三角形集合的边界边（内部边出现两次就删掉），把新点与边界边
   连成新三角形，最后丢掉含超级三角形顶点的三角形。输入要求 n ≥ 3 且不共线；
   退化输入由 `voronoi_cells()` 先处理。
2. **单元裁剪**（`voronoi_cells()`）：从父凸多边形出发，对每个 Delaunay 邻接点用
   垂直平分线做 Sutherland–Hodgman 半平面裁剪；每个单元是半平面交，所以恒为凸，
   且单元并集恰好覆盖父区域。n < 4 或 Delaunay 失败时改为对**全部其它点**两两
   裁剪——不依赖三角剖分，n = 2 / 3 的共线种子也能得到平行条带。
3. **Lloyd 松弛**（`lloyd_relax()`）：固定 `rounds`（默认 12），每轮把种子移到
   自己单元的质心；没有随机初值，轮数固定，所以跨进程逐字节一致。
4. **层级**：根矩形按 `levels` 逐层递归。每个父区域用确定性的 Vogel 螺旋放初始
   种子（按面积均匀），Lloyd 后把每个子单元继续递归。内部节点的面积就是它作为
   上一级子单元分到的凸多边形面积；叶子的面积和因此逐级满足「= 父区域」。

### 12.3 退化输入与确定性

| 输入 | 处理 | 测试 |
| --- | --- | --- |
| 重合种子 | 同一位置的第 k 个点按 `np.random.default_rng(seed)` 的固定偏移错开，幅度 `1e-3 × 父区域尺度`；出界的点沿「形心 → 点」拉回 | `test_coincident_seeds_are_perturbed_deterministically`（5 组 n）、`test_coincident_on_parent_boundary_pulled_inside` |
| 共线种子（n ≥ 4） | 用中心化点云的 SVD 主轴取法向，按固定 seed 做 `1e-3 × 尺度` 的法向扰动；`VoronoiCells.collinear` 记录 | `test_collinear_seeds_are_perturbed_with_fixed_seed`（3 组 n） |
| n < 4 | 不跑 Delaunay，直接两两裁剪；n = 1 的单元就是父多边形本身 | `test_n_less_than_four_handles_collinear_without_delaunay`（1/2/3）、`test_single_seed_returns_parent` |
| 单父区域 | 树图只有一个叶子 / 父区域只有一个子节点时，单元 = 父多边形，面积 1 | `test_treemap_single_row_is_single_parent_region` |
| Delaunay 浮点退化 | 邻接缺失或面积和超 `1e-9` 时回退到两两裁剪；`meta.fallback_parents` 记录次数，不抛异常 | 随机 / 共线 / 重合输入的不变量测试 |

确定性：退化扰动只用 `default_rng(seed)`，Lloyd 轮数固定，节点种子由层级键的
稳定字符哈希算出（不依赖 `PYTHONHASHSEED`）；`tests/test_layout_voronoi.py`
真起一个子进程比 `sha256`。

### 12.4 与加权 Voronoi 的差异（本轮不实现）

源站 SRplot 行 136 用 `SysbioTreemaps::voronoiTreemap`（`WeightedTreemaps`）的
**加性加权质心 Voronoi**：单元面积严格正比于节点权重。本组件是**无权版本**：

- 单元面积只由种子位置决定，同一个父区域内的单元趋于近似相等；
- `value` 不驱动单元大小，只进标签与 `target_area` / `area_error` 对照；
- 行 136 的示例数据刻意取在相近量级（7–15），实测最大面积份额差 **77.0%**
  （`examples:sil1209:voronoi:check` 打印），**不参与验收**；
- 要严格成正比需要 power diagram（乘性 / 加性加权 Voronoi）并调权重，属于
  独立任务；此外源站的随机种子 / 动画首帧、非凸父区域、洞也不在本轮。

这三条差异写进 PR 描述，不在代码里假装「加权」。

### 12.5 验收与实测

验收口径（计划 §6.5）：单元多边形凸、单元面积和 = 父区域（≤ 0.5%）、种子点
包含；T3 视觉签收（源站是加权版，无同口径 R 参考图）。

`pixi run examples:sil1209:voronoi:check`（本机实测）：

| 项 | 实测 | 门槛 |
| --- | ---: | ---: |
| 根面积和误差 | 2.220e−16 | ≤ 5e−3 |
| 父区域面积和误差（逐层最大） | 1.331e−15 | ≤ 5e−3 |
| 凸性最小叉积 | 0.0 | ≥ −1e−9 |
| 种子包含 | 20 / 20 | 全部 |
| 多边形面积 vs 区域表 | 0.0 | ≤ 1e−12 |
| 单图 IR | 6,101 B | ≤ 512 KiB |
| 两次构建 sha256 | 一致 | 一致 |

`tests/test_layout_voronoi.py` 共 **31 条**，其中退化用例 **15 条**（重合 6、
共线 6、单父区域 / 单种子 2、Delaunay 非法输入 1）。视觉签收见
`examples/sil1209/out/136-voronoi-treemap.png`（不入库，`pixi run
examples:sil1209:voronoi` 重新生成）。

### 12.6 复现

```bash
pixi run examples:sil1209:voronoi          # 写 out/136-voronoi-treemap.{svg,png}
pixi run examples:sil1209:voronoi:check    # 面积和 / 凸性 / 种子包含 / IR / 确定性
pixi run pytest -q tests/test_layout_voronoi.py
pixi run gate:imports                      # 布局包仍是 numpy-only
```

本组没有新增 R feature：`refs-ext-layout` 由 SIL-1236 建，Voronoi 是 T3，
不依赖它。`viewer:parity` 只枚举 `docs/cases/*` 的三文件 case，本组 1 例不是
case，双渲染器回归由仓库级 `viewer:parity:report:check:measure` 覆盖。

## 13. `B3-EDGE`：层次边捆绑（SIL-1223，3 例）

代码：`src/ggcore/layout/edge.py`；示例：`examples/sil1209/layout_edge.py`
（行 37 / 38 / 39）。坐标契约复用 §1 的 `LayoutResult`，**不新增 IR 图元、
不改 geom、不改渲染器**：每条边离散成一串 `(x, y)` 折线点，示例只用现有
`geom_path` / `geom_segment` / `geom_point` / `geom_text`。

### 13.1 输入与坐标

| 参数 | 语义 |
| --- | --- |
| `source` | `Tree` 或 scipy 风格 `(n−1)×3` linkage；叶序、节点角度/半径全部来自 §3 的 `tree_nodes(..., "circular")` |
| `edges` | `n×n` 邻接矩阵（`np.ndarray`，取上三角、0 表示无边），或 `[(u, v), (u, v, weight), (u, v, weight, label)]` / `BundleEdge` 序列 |
| `strength` | 捆绑强度 0..1，默认 **0.85** |
| `radius_pt` / `node_radius_pt` | 叶端外圈半径 / 叶端节点圆半径（pt），默认 120 / 3 |
| `spline_tension` | Catmull-Rom 切线权重，默认 1.0（标准均匀 Catmull-Rom） |
| `max_chord_error_pt` | 折线离散弦高上限，默认 0.15 pt |

单位是 **pt**，原点在圆形树圆心；叶端在半径 `radius_pt` 的外圈上。布局表是
**长表折线**（`x` / `y` / `group` / `edge` / `t` / `source` / `target` /
`weight`），`group == edge`，直接喂 `geom_path(aes(x=, y=, group=))`；`t` 是
每边 0..1 的采样参数（不是弧长比例；行 39 的标签锚点另按弧长取）。

三条附加图层：

- `layers["nodes"]`：圆形树节点表（`tree_nodes` 的 `x` / `y` 换算成 pt；
  `angle` 仍是度、`radius` 仍是 0..1）；
- `layers["edges"]`：每边一行的摘要（`source` / `target` / `weight` / `label` /
  `n_points` / `length` / `straight_length` / `bundling_ratio`）；
- `layers["controls"]`：每边的控制点（`edge` / `index` / `x` / `y` / `angle` /
  `role`）；`textpath` 接线后可直接吃这串点。

### 13.2 算法（Holten 2006）

1. **树路径**：叶 `u` → LCA → 叶 `v`。节点序列只来自 `Tree` 的父子数组，
   不重算叶序；`u` / `v` 的叶角、内部节点的角度与半径都来自 TREE 的圆形投影。
2. **控制点角度平滑**：路径上每个内部节点的角度取自身与左右邻居在单位圆上的
   加权平均 `(1, 2, 1) / 4`，重复 `angle_smoothing` 轮（默认 2），两个叶端点
   固定。单位圆平均是为了跨 0°/360° 接缝不出现 `180°` 抖动。
3. **捆绑强度**：控制点 `P_i` 与端点直弦上的同位点 `L_i` 混合，
   `B_i = strength·P_i + (1 − strength)·L_i`。`strength = 0` 退化成直线弦，
   `strength = 1` 完全沿层级路径走。
4. **控制点半径**：内部节点取 `min(r_node + node_radius + 2 pt,
   radius_pt − node_radius − 2 pt)`——贴着树枝走，但不压在分叉点上，也不跑出
   叶端圆。
5. **离散**：`B_i` 之间用均匀 Catmull-Rom 转三次 Bézier，再交给
   `tessellate(max_chord_error=0.15 pt)` 采样成折线。Catmull-Rom **过控制点**，
   所以控制点误差按定义是 0；D3 `curveBundle` 用的是不过控制点的三次 B 样条，
   本仓选 Catmull-Rom 是为了让「控制点误差 ≤ 0.15 pt」能逐点断言。

### 13.3 默认值：捆绑强度没有唯一解

| 参数 | 默认值 | 依据 |
| --- | ---: | --- |
| `strength` | **0.85** | D3 `d3.curveBundle` 的 `beta` 默认就是 0.85；Holten 2006 的图示用 0.8–0.9。0 是每对叶的直弦（完全没有捆绑），1 是每条边完全沿层级路径（同路径的边会叠在一起、不同路径的边仍要能分辨）；0.85 是“看起来成束”与“可读”之间的折中，因此固定为默认值，不做自适应 |
| `angle_smoothing` | 2 | 1 轮只能削掉一个节点上的折角；2 轮足以让 4–12 个节点的路径不出现锯齿，再往上会把短路径的角度拉向叶角、削弱成束 |
| `radius_pt` | 120 | 4 in 宽（约 288 pt）的版面留得下外圈标签与 34 pt 边距 |
| `node_radius_pt` | 3 | 与 `geom_point(size=0.9)` 的墨迹相当；边端点收在圆周上 |
| `spline_tension` | 1.0 | 标准均匀 Catmull-Rom；0 会退化成折线，>1 会过冲 |
| `max_chord_error_pt` | 0.15 | 与 §1 / TREE 的曲线离散同一口径 |

### 13.4 验收与实测（3 例，`pixi run examples:sil1209:edge:check`）

| 维度 | 门槛 | 实测 |
| --- | --- | --- |
| 端点误差 | ≤ 0.15 pt | `9.326e-15 pt`（66 条边、132 个端点，独立从节点表复算） |
| 控制点误差 | ≤ 0.15 pt | `0.000e+00 pt`（Catmull-Rom 过控制点） |
| 离散弦高 | ≤ 0.15 pt | `0.122 pt`（65 点/段复采样的精确曲线到折线距离） |
| 边不进入叶端节点圆 | 穿透 ≤ 1e-6 pt | `-5.8e-15 pt`（即 0） |
| 边在叶端圆内 | ≤ 117 pt（`radius_pt − node_radius_pt`） | 折线最大 `117.000 pt`（叶端附着点正好在圆周上）；内部控制点最大 `116.35 pt` |
| 单图 IR | ≤ 512 KiB | 53,298 / 53,303 / 54,463 B（行 37/38/39） |

“节点圆”只指**叶端节点标记**（示例里 `geom_point` 画的圆）；内部节点是树枝的
分叉点，不是节点符号，也不在上面这条断言里。示例的 `--check` 从布局表与节点表
独立复算端点误差和穿透量，不只看 `meta`。

**档位**：计划 §6.2 的 T2 是 `r-ggraph` / `geom_edge_bundle` 的 PNG 2% / 1%。
`refs-ext-layout` 的 8 个 environment 已随 SIL-1236 / PR #176 落地（`r-ggraph`
2.2.1 在 `refs-ext-layout-ggraph`），但该组本轮不取图、边缘捆绑也没有同名参考图，
R 数值腿只作 **T3 补证**。按计划 §2.1 的兜底走 **T3**：几何 + 数值不变量 +
3 张示例图人工签收；要补 T2 需先为该组取图，不改布局代码。

### 13.5 已知限制

- **行 39 的沿曲线标签仍是 TODO**：B3-LABEL-AVOID 的
  `layout/textpath.py`（SIL-1228）已在 main，但本组件还没接线。当前
  `edge_label_anchors(result, t=)` 只给弧长比例处的锚点 + 切线角，示例用
  `geom_text(angle=)` 旋转**整段**标签，属于有意降级；后续把锚点交给
  `textpath_layout()` 换成逐 glyph 采样即可，`layers["controls"]` 已经提供路径点。
- **强度参数没有唯一解**：本仓固定 0.85，不提供“自动最优”；不同强度会得到
  不同形状，验收只守端点 / 控制点 / 弦高 / 节点圆四条数值不变量与视觉签收。
- **圆形投影**：本组件只接 `tree.py` 的 `circular` 投影（角度平滑需要角度）；
  矩形 / 斜向投影的边捆绑不在本轮范围。

### 13.6 复现

```bash
pixi run test -- tests/test_layout_edge.py     # 37 条：契约 / 误差 / 节点圆 / 强度 / 确定性
pixi run examples:sil1209:edge:check           # 3 例几何 + IR 预算（打印实测数字）
pixi run examples:sil1209:edge                 # 写 examples/sil1209/out/037..039-*.svg|png
pixi run gate:imports                          # 布局包仍是 numpy-only
```

## 14. `B3-SANKEY`：桑基 / 冲积（SIL-1224，6 例）

代码：`src/ggcore/layout/sankey.py`；示例：`examples/sil1209/sankey.py`
（行 40 / 41 / 42 / 44 / 120 / 154）；测试：`tests/test_layout_sankey.py`（38 条）。
本组件**没有第二套布局引擎**：桑基与冲积是同一份几何，冲积只是把宽表按相邻两列
计数成链路后交给同一个 `sankey_layout()`。

### 14.1 API

| 入口 | 输入 | 说明 |
| --- | --- | --- |
| `sankey_layout(links, ...)` | `(source, target, value)` 序列 / `{source, target, value}` 映射 / `ColumnTable` | 桑基主入口；同一 `(source, target)` 自动求和 |
| `alluvial_layout(data, axes, weight=...)` | 宽表 + 列名序列（+ 计数列） | 冲积图；类别顺序 = 首次出现顺序 |
| `SankeyGraph.from_links(...)` | 同上 + `nodes` / `layers` / `labels` | 校验过的图（节点、分层、聚合链路），供调用方自己算排序 |
| `barycenter_order(graph, *, initial=None, iterations=24)` | 图 | 返回 `Ordering(orders, crossings, initial_crossings, iterations)` |
| `link_crossings(graph, orders)` | 图 + 每列顺序 | 相邻两列之间的交叉数（只数同 gap 的链路对） |

`layers` 三种写法：`{节点名: 列号}`、`[[第 0 列…], [第 1 列…]]`、或省略（按最长
路径分层，源点在第 0 列；DAG 用 Kahn 拓扑序判定，有环直接报错）。给「每列一组」
的序列时，扁平化后的顺序同时是**节点初始顺序**。

`sankey_layout()` 返回 `LayoutResult`（复用 SIL-1215 的骨架）：

- `table`：节点矩形，一行一个节点，行序 = 放置顺序（列优先、列内从上到下）。
  列：`id` / `name` / `label` / `layer` / `index` / `value` / `xmin` / `xmax` /
  `ymin` / `ymax` / `x` / `y`。
- `layers["links"]`：端口表，一行一条（聚合后的）链路。列：`id` / `source` /
  `target` / `source_name` / `target_name` / `value` / `thickness` / `layer` /
  `layer_to` / `x0` / `x1` / `y0_top` / `y0_bottom` / `y1_top` / `y1_bottom` /
  `port0` / `port1`。
- `layers["bands"]`：流量带多边形（每行一个顶点，`group`/`link` 是同一条链路，
  `key` 是**源节点名**，供 `aes(fill=key)` 按源上色）；上沿从左端到右端、下沿
  从右端回左端，`geom_polygon` 直接吃。
- `meta`：`ky` / `xlim` / `ylim` / `node_width` / `node_gap` / `n_layers` /
  `n_nodes` / `n_links` / `max_thickness` / `iterations` / `crossings` /
  `initial_crossings` / `imbalance` / `orders` / `layer_totals`。
- `order`：节点 id 的放置顺序；`bounds`：节点占用矩形（裁回画布后）。

### 14.2 坐标契约

- **一个全局比例 `ky`**：节点高度 = `node_value · ky`，流量带厚度 =
  `value · ky`。`node_value = max(入, 出)`。`ky` 取各列都放得下的最大值：
  `ky = min_l (H − gap·(k_l − 1)) / Σ_l value`。因此「流量带宽严格等于计数
  比例」是**同一个常数**意义下的等式（不是逐列各自归一化，也不是 d3 的
  「每列各自撑满」）。
- 每列**整体垂直居中**：列内容高 `ky·Σvalue + gap·(k_l−1)`，从
  `ymin + (H + content)/2` 往下摞；`node_gap` 是列内相邻节点的缝（数据单位）。
- 列 x：第 `l` 列左边界 `xmin + l·(W − width)/(L−1)`，`width = node_width`。
  `node_width` 必须小到列间不重叠（`2·width < W/(L−1)`），否则报错。
- 端口：出边在节点右边界、入边在左边界；节点内按「对端在本列的顺序位置 →
  对端 id → 链路 id」排，两侧各自垂直居中。节点两侧流量和不等时（`imbalance`），
  较小的一侧在上下各留一半空；**端口不越过节点边界**。
- 流量带：一条水平切线的三次 Bézier 上沿 + 反向的下沿，用骨架的
  `tessellate()` 按弦高误差离散（默认 `max_chord_error=5e-4`，按 288 pt 面板
  折算 ≈ 0.14 pt；`min_segments=16`）。坐标在出表前裁回 `xlim`/`ylim`——Bézier
  在浮点上会越界 1 ULP，裁掉才不会让 `scale_*_continuous(limits=…)` 把整条带的
  点 censor 成 NA（与 §2.2 的 TREEMAP 同一处理）。
- 确定性：无随机数、无 `set`/哈希序遍历；两次构建逐字节相同（`--sha` 跨进程
  可用，见 9.6）。

### 14.3 分层与重心排序

1. **分层**：`layers` 省略时按最长路径：源点 `0`，其余
   `layer[v] = max(layer[u]) + 1`（`u → v`）。Kahn 拓扑序同时负责有环判定；
   链路必须 `layer[source] < layer[target]`（只许从左到右）。
2. **重心**：前向扫描按「前驱位置（按链路 value 加权）的平均」排，后向扫描按
   后继排；没有邻居的节点重心取**当前位置**（不会因为没有偏好被扔到列首）。
   每层排完立刻更新位置（逐层 Gauss–Seidel，标准 Sugiyama）。
3. **并列**：`np.lexsort((input_index, barycenter))`——先比重心值、再比节点
   输入索引，**与遍历历史无关**。这是「同层顺序与重心法夹具一致」的口径。
4. **收敛与选轮**：最多 `iterations` 轮「前向 + 后向」；交叉数不增的一轮才收，
   相等时取更晚的一轮（否则「本来就不交叉」的图会原地返回输入顺序、重心法等于
   没跑）；只有排序让交叉数变多时才退回初始顺序。`order="input"` 完全不排。
5. 交叉数只统计**相邻两列之间**的链路（跨多列的链路不计入）。

夹具（测试与 `--check` 共用同一张图）：

```text
A→E  B→D  C→F   D→G  E→H  F→G     （3 列：ABC / DEF / GH）
输入顺序: [A,B,C] [D,E,F] [G,H]    交叉 2
重心顺序: [A,B,C] [E,D,F] [H,G]    交叉 0（2 轮收敛）
```

### 14.4 冲积图（`alluvial_layout`）

- 输入是**宽表**（每行一个观测）；`axes` 是类别列序列（≥ 2），`weight` 是计数
  列（省略时每行算 1）。相邻两列的 (类别, 类别) 计数就是链路；同一组合求和。
- 类别顺序 = **首次出现顺序**（不是字母序），跨进程稳定；节点 `name` 是
  `"<列名>#<类别>"`、`label` 是类别本身，节点表额外带 `axis` 列（= 列号）。
  列名或类别里出现 `#` 会直接报错（分隔符有歧义）。
- 缺失（`na_mask` / NaN / None）或 `weight <= 0` 的行**整行丢掉**，条数记在
  `meta["dropped"]`。
- `order` 默认 `"input"`：冲积图的类别顺序通常有语义（否 / 是、1st / 2nd）；
  要交叉最小化时显式传 `order="barycenter"`。桑基默认相反。
- 因为每行的观测在每个轴只计一次，相邻两列的链路总量严格相等（Titanic 夹具
  2201 / 2201），节点值 = 该轴该类别的计数。

### 14.5 6 例与已知差异

| 行 | 示例 | 布局用法 | 与源站的有意差异 |
| ---: | --- | --- | --- |
| 40 | Most basic Sankey（networkD3） | `sankey_layout`，重心排序 | 用 gg4py 的配色 / 间距；前两列标签内嵌白字、**末列标签外置**（深色字，右侧 0.13 单位标签槽） |
| 41 | Customize colors（networkD3） | 同上，换色板 | 流量按**源**上色（networkD3 可按链路给色，本轮不做逐链路色板）；末列标签同 40 |
| 42 | Energy consumption（networkD3） | 4 列、重心排序 | 数据是等价的确定性合成集（320 单位，级级平衡），不是原站数据 |
| 44 | Sankey bump chart（ggsankey + shadowtext） | 5 列等权节点，`order="input"` 锁名次 | 名次=列内顺序；文字用**八向 halo**（8 个白色 `text` + 实心字），不是真 `stroke`（IR 无该字段） |
| 120 | Alluvial plot（SRplot / ggalluvial） | `alluvial_layout` + `weight="n"` | 类别顺序按首次出现（ggalluvial 默认按因子水平）；中间轴名内嵌 |
| 154 | sankey + dot plot（SRplot） | 左冲积 + 右富集点图，`wrap_plots` 并排 | 点图只复刻 GeneRatio / Count / p.adjust 三个通道，检验与多重比较不在本轮 |

2026-12-13 复审追加了**标签可读性门禁**：`--check` 用 `default_metrics()` 量每个
**白色内嵌标签**的 bbox（9 个采样点：四角 + 边中点 + 中心），断言每点都被「节点
矩形 ∪ 流量带」覆盖、且 bbox 不出面板 `xlim`；halo / 深色字不进判定，豁免名单为
空。它拦住的正是 40/41 的旧毛病：末列节点贴着画布右缘，白字 `Transport` 居中后
越过节点落在白页上（最远越出 `xlim` 0.89 pt）。修法是末列标签改用外置深色字
（同 120 的两端列），`LAYOUT_X` 留 0.13 单位的右侧标签槽、`SCALE_X` 放到 1.07；
只有 40/41 的 IR 因此变化，42/44/120/154 的逐例 sha256 不变（见 §14.6）。

行 44 的 halo 口径与 `examples/sil1209/eq_anno.py` 的 `plot_113` 一致：8 个偏移
各画一层白色 `text`，再画实心字；偏移用数据单位，1.2 pt ≈ 0.0018（5.6×4.0 in
面板）。**不改 IR**；若视觉签收过不了这一关，由 leader 评估给 `text` 加 stroke，
不在本任务里扩 IR。

### 14.6 验收：T3（T2 待打开）

计划 §6.3 的 T2 是 `r-ggalluvial` 的 PNG 2% / 1%。`refs-ext-layout` 的 8 个
environment 已随 SIL-1236 / PR #176 落地，但清单里没有 `r-ggalluvial`，本组件
没有参考 PNG，R 数值腿只作 **T3 补证**；按 2026-12-13 的裁决走 **T3**：

```
pixi run test tests/test_layout_sankey.py      # 38 条：几何 / 端口 / 排序 / 冲积 / 确定性
pixi run examples:sil1209:sankey:check         # 6 例的 T3 断言（挂在 pixi run check）
pixi run examples:sil1209:sankey -- --sha      # 逐例 + 合并 sha256（跨进程各跑一次）
pixi run gate:imports                          # numpy-only
pixi run gate:determinism                      # 序列化确定性（占位 scene；本组件另有 --sha）
pixi run docs:upstream-map:check               # 新模块已登记
```

`--check` 的实测（`4.8×3.6` / `5.9×4.4` / `7.0×4.4` / `5.4×4.0` / `9.4×4.3` in，
dpi 150，面板尺寸从 gtable 实测后换算 pt）：

| 行 | 节点 | 链路 | 单图 IR | 节点 y/高度偏差（≤0.1 pt） | 端口对齐 | 带宽/计数偏差（≤1e-12） | 交叉（输入→重心） | 场景 polygon 组 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: |
| 40 | 8 | 12 | 10 979 B | `2.725e-14 pt` | `6.814e-15 pt` | `8.674e-19` | 6 → 6 | 12 |
| 41 | 8 | 12 | 10 984 B | `2.725e-14 pt` | `6.814e-15 pt` | `8.674e-19` | 6 → 6 | 12 |
| 42 | 15 | 24 | 19 109 B | `1.682e-14 pt` | `0` | `0` | 30 → 18 | 24 |
| 44 | 30 | 24 | 25 532 B | `0` | `0` | `0` | 8 → 8（`order="input"`） | 24 |
| 120 | 8 | 12 | 14 614 B | `0` | `0` | `5.421e-20` | 7 → 7（`input`） | 12 |
| 154 | 14 | 17 | 59 600 B | `0` | `0` | `0` | 23 → 23（`input`） | 17 |

- 「节点 y/高度」= 把布局表换算到实测面板高度后，与**独立重算**的「按
  `value·ky` 从列顶居中往下摞」逐节点比；偏差是浮点噪声级（门槛 0.1 pt）。
- 「带宽/计数偏差」= `max |thickness/value − ky|`；同一个 `ky` 是构造出来的。
- 「场景 polygon 组」= 从 IR 场景数 `polygon` 节点，与链路数严格相等（渲染腿的
  冒烟计数；节点矩形数 ≥ 节点数）。6 例合计 101 组。
- 「标签可读性」= 30 个白色内嵌标签（40/41 各 5、42 15、120 2、154 3）的 9 个采样
  点全部落在「节点 ∪ 流量带」内且不出 `xlim`。门禁先在 `f02dc80` 上红 2 条
  （40/41 的 `Transport`，越出 `xlim` 0.89 pt），修完末列标签后全绿——这条门禁
  就是为了让「白字落到白页上」不再靠肉眼发现。
- 确定性：`--sha` 在 `PYTHONHASHSEED=0/12345/77` 三个进程里合并摘要都是
  `b6f976df381473c4054cf80521db3a6d152547f8e069441d9e4b35726424bfff`。逐例摘要
  （`--sha` 每行一条）里 **42/44/120/154 与返工前逐字节相同**：
  `0735536a…` / `a6205d83…` / `27109990…` / `ea44967e…`；只有 40/41 变
  （`38572eec…` / `a42bccb9…`），因为末列标签移到了节点外。
- 40/41 是 K₃,₂ 全连接（每源每载各一条），两列各有 3 次不可避免的交叉，重心法
  不能降到 0——这不是回归，`--check` 只断言「不增」；夹具与 42 才是降到 0 / 18
  的证据。
- 120/154 用 `order="input"`，所以「交叉数」是类别顺序的真实交叉，不参与
  重心法的下降证据。

以后打开 T2 的步骤（不在本轮范围）：为 `r-ggalluvial` 单立 solve-group
（`refs-ext-layout` 的 8 个清单不含它）→ 用下面的片段对 6 例出 `expected.png` → 在
`docs/cases/` 建 `tolerance = { png = 0.02 }` 的 T2 case，`meta.toml` 的 `ref`
指到 R 脚本。布局代码不用改，数据已经是示例里唯一来源。

```r
library(ggplot2); library(ggalluvial)
df <- read.csv("row-120.csv")   # Class, Sex, Survived, n（与 Python 侧同源）
p <- ggplot(df, aes(axis1 = Class, axis2 = Sex, axis3 = Survived, y = n)) +
  geom_alluvium(aes(fill = Class)) +
  geom_stratum(width = 0.5, fill = "grey90", colour = "grey30") +
  geom_text(stat = "stratum", aes(label = after_stat(stratum))) +
  scale_x_discrete(limits = c("Class", "Sex", "Survived"), expand = c(.05, .05)) +
  theme_void()
png("expected.png", width = 5.4, height = 4.0, units = "in", res = 96)
print(p); dev.off()
```

### 14.7 已知限制

- 只支持**有向无环**、且链路一律从左到右；同层链路与自环直接报错。
- 端口顺序是「对端位置」的近似交叉最小化，不做真正的**端口级**交叉最小化
  （那需要排序变量与线性规划，超出本轮）。
- 跨多列的链路只画一条 S 形带，不拆成逐列分段（`networkD3` / `ggalluvial`
  都是逐列段）；本组的 6 例全是相邻列链路。
- `alluvial_layout` 只接受宽表 + 计数列，不读因子 levels（类别顺序 = 首次出现）；
  需要别的顺序时用 `sankey_layout` 自己给 `nodes` / `layers`。
- 冲积图的“正确”视觉顺序（stratum 标签位置、轴名）由示例层决定，布局层不管。

### 14.8 复现

```bash
pixi run examples:sil1209:sankey          # 写 examples/sil1209/out/<行号>-<slug>.{svg,png}
pixi run examples:sil1209:sankey -- --only 44
pixi run examples:sil1209:sankey:check    # 6 例 T3 断言 + 实测数字
pixi run examples:sil1209:sankey -- --sha # 跨进程比 IR sha256
pixi run test tests/test_layout_sankey.py
```

## 15. `B3-CHORD`：环状 / 弦图（SIL-1222，10 例；R Graph Gallery 行 27–36）

本节编号顺延在 §14（SANKEY）之后，与 §13（EDGE）/ §14 共用 `tessellate()` 与
「布局只输出列、绘制走现有 geom」的契约（§1.1 / §1.2）。

代码：`src/ggcore/layout/chord.py`；示例：`examples/sil1209/layout_chord.py`
（行 27–36）。10 例都是同一套「圆周分弧 + 轨道 + 连线」的定制，所以交付
**一个 API + 10 个示例**：`chord_layout()` 管矩阵 / 边表 → 弦图，
`circular_layout()` 管通用环状轨道，`circular_points()` / `circular_rect()` /
`circular_axis()` / `link_ribbons()` 把数据列接到轨道与手动连线上。

### 15.1 算法（对齐 circlize 的口径）

1. **扇区大小**：方阵取 `行和 + 列和`（circlize `chordDiagram()` 的
   `sum = rowSum + colSum`）；非方阵的纯起点扇区取行和、纯终点扇区取列和。
   `gap_degree` 是相邻扇区的角度缝，`n` 个扇区留 `n` 条缝，总弧长
   `360 - n·gap`；弧长按 `value` 精确分摊（端点角度由公式直接算，不走采样）。
2. **方向**：默认 `clockwise`（`clock.wise = TRUE`），从 `start_degree` 顺时针；
   `counterclockwise` 反过来。行 35 用 0° 逆时针，让扇区 a 正好落在第一象限。
3. **扇区内的 x 轴**：`[0, 行和 + 列和]`。**入向流量**占 `[0, 列和]`，**出向
   流量**占 `[列和, 列和 + 行和]`，两者各自按矩阵行 / 列序累加——这是行 122
   `circos.link()` 手写与行 123 `chordDiagram()` 共用的一套坐标。
4. **ribbon**：端点落在扇区内弧 `r = radius - track_height` 上，两条边界是三次
   Bézier，控制点 `(1 - link_height) × 端点`（默认 1 → 圆心）。离散统一走
   `ggcore.layout.tessellate()`，`max_chord_error` 按 **0.15 pt = 1/144×0.15
   npc** 传入，所以「ribbon 边界与理想曲线偏差」由构造保证 ≤ 0.15 pt。
   自环（`source == target`）连接同一扇区的出向半区与入向半区。
5. **`reduce`**：只画 `≥ reduce` 的流量；被丢掉的流量**不再占用弧位**（留空
   档），扇区大小仍按完整矩阵。与行 122 的「先定扇区、再按 60% 分位筛连线」
   一致。`link_order="value"` 按流量降序 + 稳定序画（行 27 用）。
6. **标签**：锚点在最外圈外 `label_pad`，沿切线旋转；`θ ∈ (90°, 270°)` 时翻
   180° 并把 `hjust` 置 1，文字不会倒置、也压不到弧。`label_pad` 是按字号
   取的经验值（不是断言）：取 `≥ 2 × 字号` 时视觉留白足够，3 pt 字号约
   0.042 npc，默认 0.05、行 27 取 0.09；`--check` 实际断言的是锚点半径
   ≥ `radius + label_pad` 与角度在 `[-90°, 90°]` 两条（见 §15.4）。
7. **刻度**（`circular_axis()`）：`major` 可以给数量（等分）或绝对刻度值
   （行 27 传 `np.arange(0, 75, 5)` 覆盖最大扇区，`circular_axis()` 再按各
   扇区 `xlim` 过滤，等价 R 的逐扇区 `seq(0, floor(xmax), 5)`：Australia 到
   60、China 到 45、Japan 到 55）；`direction="outside"` 是 `h="top"`，
   `"inside"` 是 `h="bottom"`（行 35）。刻度值不做 R 的 `pretty()`，等分口径
   写死在这里。

确定性：没有随机数、没有哈希序；同一输入跨进程 `sha256` 相同
（`tests/test_layout_chord.py` 用子进程对拍）。环状轮廓按 0.5° 步长采样，扇区
端点角度**不受采样影响**（公式直接算），所以 0.05° 门槛是构造性的。

### 15.2 输入形态

- `chord_layout(matrix)`：二维非负矩阵；`shape` 相同且 `names` 单列表时是方阵
  （行列共用一个扇区）。未命名的方阵默认名字 `1..n`；非方阵默认
  `row-*` / `col-*`，且行名、列名**不允许重名**（否则一个扇区同时代表起点和
  终点，语义有歧义）。
- `chord_layout(edges=[(src, dst, value)])`：边表 → 方阵；重复边按 `table()`
  口径**求和**；起点 / 终点集合必须一致。
- `{起点: {终点: 值}}` 的映射同样接受（缺项按 0）。
- `circular_layout({扇区: x 数据列})`：扇区弧长 ∝ `xmax - xmin`；`tracks`
  是每条轨道的高度（npc）或条数；`circular_points()` 的 `y` 用 `ylim` 归一化
  到轨道内 → 外。

### 15.3 数据与期望图来源（T2 已接入：扇区角 / 流量宽度）

- **原始出处**：R Graph Gallery 弦图页的 10 个例子——行 27/28 = 页面 122 /
  123（`migest` 移民矩阵与 20×5 邻接矩阵），29–32 = 224/225/226/227（基本
  环状图、定制、图表类型、多轨道），33 = 228（`circos.link()` 点 / 区 / 区），
  34 = 229（`layout(1:9)` 九宫格），35 = 230（`canvas.xlim/ylim` 局部圆），
  36 = chorddiag 交互首帧。
- **数据同源**：行 27 用页面 122 的移民矩阵（÷1e4）与 `r/g/b` 列配色，行 36
  用 chorddiag 文档的 4×4 发色矩阵，逐值与 R 源码一致；其余用固定 seed 的
  合成数据（`default_rng(行号)`），因为 R 原文本身就是 `sample()` /
  `runif()`。行 27 的流量裁剪按 R 的 `m > quantile(m, 0.6)`（**严格大于**）：
  API 的 `reduce` 语义是「≥ reduce」，示例把阈值取成 `np.nextafter(q, inf)`
  以保留 14 条；`--check` 对行 27 硬断言 `links == 14`，防止回退。
  `--emit-data DIR` 导出每例输入 CSV，R 侧直接 `read.csv()`。
- **T2 归口（SIL-1240 接上）**：计划 §6.1 的 T2 是 `r-circlize`，只比
  「扇区起止角与流量宽度」。SIL-1240 建了 `refs-ext-geom-circlize`
  environment（`r-circlize 0.4.18` + `ggplot2 4.0.3` + `svglite`，独立
  solve-group），`tools/refs/layout_chord_ref.R` 用 **全矩阵** 跑
  `chordDiagram()` 并导出扇区角与每条流量的角宽：

  - 行 27 / 36：方阵，`start.degree = 90`、`clock.wise = TRUE`、gap 4° / 2°，
    与 `chord_layout()` 的 `gap_degree` 同值；
  - 行 28：20×5 非方阵。circlize 的默认是 `big.gap = 10`（行组与列组之间）+
    `small.gap = 1`（组内），本实现只有均匀 `gap_degree`，所以 R 侧显式把
    `small.gap` / `big.gap` 都设成 1 才是同一口径；**源站页面用默认 10/1**，
    这一层版式差异记在这里。
  - 行 34：9 个 8×8 矩阵里有「行和为 0、只有入向」的扇区，circlize 会把它们从
    行组挪到列组之后（扇区顺序不同）；所以这一例比每个扇区的**角跨度**与流量
    角宽，不比起止角。非方阵还有一处全局旋转（20×5 实测 +3.25°，随
    `nr − nc` 线性变化），参考脚本把首扇区归一化回 90° 再写 CSV——全局旋转不是
    版式差异。
  - 行 27 的 R 页面先 `subset(m > quantile(m, 0.6))` 再画，扇区会跟着缩小；
    本仓库的 `reduce` 口径是「扇区不变、丢掉的流量留空档」，所以只比与 reduce
    无关的扇区角与流量角宽，**不比流量的起止位置**。

  实测（`pixi run examples:sil1209:b3-refs:check`）：行 27 / 28 / 34 / 36 的
  扇区角最大偏差 **0.000°**、流量角宽最大偏差 **0.000°**（门槛 0.05°），
  四例都是 ✅ T2。ribbon 形状仍按 T3 双渲染器 + 人工视觉签收。
- **证据腿归口**：ribbon 形状与标签的两渲染器腿归 **SIL-1240**
  （`examples:sil1209:b3-dual`，行 27/28/34/36 的 dual 数字见 §15.4），
  不再只靠本条文字挂着。
- 复跑命令：

  ```bash
  pixi run examples:sil1209:chord-data     # 导出 row-027/028/034/036.csv
  pixi run -e refs-ext-geom-circlize refs:ext-geom:chord
  pixi run examples:sil1209:b3-refs        # 重写 manifest-b3.json
  pixi run examples:sil1209:b3-refs:check   # 只复算、比对阈值
  ```

### 15.4 验收与实测

`pixi run examples:sil1209:chord:check`（已挂进 `pixi run check` 的
`depends-on`）复跑四条断言并打印数字：

| 行 | 扇区 | 连线 | 总弧长 | ribbon 偏差 | 单图 IR | 说明 |
| ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 27 | 6 | 14 | 336.0° | 0.0721 pt | 76.0 KiB | `> 60%` 分位裁到 14 条，gap 4° |
| 28 | 25 | 100 | 335.0° | 0.0688 pt | 127.5 KiB | 20×5 邻接矩阵 |
| 29 | 8 | — | 352.0° | — | 33.7 KiB | 圆环散点 + 刻度 |
| 30 | 8 | — | 352.0° | — | 35.1 KiB | 加高轨道 + 浅紫背景 |
| 31 | 8 | — | 352.0° | — | 154.5 KiB | 4 面板 IR 之和 |
| 32 | 8 | — | 352.0° | — | 87.4 KiB | 3 轨道 |
| 33 | 8 | 3 | 352.0° | — | 22.1 KiB | 3 条手动连线 |
| 34 | 8 | 152 | 344.0° | 0.0692 pt | 377.1 KiB | 9 面板 IR 之和 |
| 35 | 4 | — | 360.0° | — | 7.7 KiB | 局部圆（第一象限） |
| 36 | 4 | 16 | 352.0° | 0.0741 pt | 41.6 KiB | 静态首帧 |

门槛：扇区起止角由公式算出（0.05° 门槛是构造性的）；ribbon 偏差 ≤ 0.15 pt；
标签锚点半径 ≥ `radius + label_pad` 且角度在 `[-90°, 90°]`；行 27 的
`links == 14` 是硬断言；刻度上界也是硬断言：每扇区最大 major 刻度 =
`step × floor(xmax / step)`（即 R `tail(seq(0, floor(xmax), step), 1)`，行 27
实测 Australia 60 / China 45 / Japan 55）；单图 IR ≤ 512 KiB。
`tests/test_layout_chord.py` 另有 28 条单测：分弧 / 出向入向偏移 /
`reduce` 留空档 / 自环 / 边表与矩阵等价 / 非方阵 / 刻度 / 多边形闭合 /
跨进程 sha256。

组合图（行 31 的 2×2、行 34 的 3×3）是 `wrap_plots()` 的 `Patchwork`，不能
直接走 `build_scene()`，IR 预算按面板求和；出图仍是整张组合图。

双渲染器腿（`pixi run examples:sil1209:chord:dual`，同一份 `run_scene()` 口径：
涂色集合相等、墨迹包围盒 ≤1 pt、墨迹对称差 ≤0.5%、均值 ≤1%）：

| 行 | 图级差 | 均值差 | 涂色 | 结论 |
| ---: | ---: | ---: | ---: | --- |
| 27 | 0.000% | 0.002% | 16:16 | ✅ pass |
| 28 | 0.000% | 0.004% | 21:21 | ✅ pass |
| 34 | 0.000% | 0.002% | 20:20 | ✅ pass |
| 36 | 0.000% | 0.002% | 11:11 | ✅ pass |

### 15.5 复现

```bash
pixi run examples:sil1209:chord          # 10 例 → out/<行号>-<slug>.svg|png
pixi run examples:sil1209:chord:check    # 分弧 / ribbon / 标签 / IR 断言
pixi run test -- tests/test_layout_chord.py
pixi run gate:imports                    # 布局包仍是 numpy-only
pixi run examples:sil1209:chord -- --emit-data .pixi/sil1209-data
```
