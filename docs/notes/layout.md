# 布局层（`ggcore/layout/`）：坐标契约、确定性与逐组件口径

计划：`SIL-1209 gg4py 缺失模块执行计划（107 例 / 三批）` §5。本文件按组件分区
追加，先到先写；与 `docs/notes/geom.md` 的分工是：这里只写**布局算法**（输入
怎么变成坐标列），绘制仍走现有 `geom_*`。

## 1. 统一契约

- **纯 numpy**：布局包只依赖 `numpy` 与 `ggcore.data`；不 import pandas /
  scipy / networkx（`pixi run gate:imports` 白名单）。
- **输出 `ColumnTable`**：每个图元一行，列名与现有 geom 对齐
  （`x` / `y` / `xmin` / `xmax` / `ymin` / `ymax` / `label` …）。布局**不新增
  geom、不改 `registry.py`、不改 IR / 渲染器**，示例用 `geom_rect` /
  `geom_polygon` / `geom_segment` / `geom_text` 画。
- **坐标空间**：默认 `xlim = ylim = (0, 1)` 的归一化画布（npc 口径）；调用方
  可以传任意数据空间的范围。示例统一 `scale_*_continuous(limits=(0, 1),
  expand=(0, 0))` + `coord_fixed()`，保证 tile 的宽高比不被页面尺寸拉伸。
- **确定性**：同输入跨进程 `sha256` 相同。禁止随机初值、禁止依赖
  `PYTHONHASHSEED` 的顺序；并列一律有显式 tie-break 并写进本文件。
- **顺序即语义**：布局表的行序就是**放置顺序**；需要「原输入行序」的调用方
  用 `LayoutResult.order`（或布局函数返回的 `order`）映射回去。

骨架（SIL-1215 先落，同批 TREE / TREEMAP / PACK / PAIRS / HEATMAP 共用）只有
三样：`LayoutResult`（坐标表 + 占用矩形 + 行序）、`assemble_table()`
（numpy 列 → `ColumnTable`）、`tessellate()`（三次 Bézier 链 → 折线点）。
新组件不要再往 `__init__.py` 加通用工具，各写各的模块。

## 2. `B2-TREEMAP`：squarified 矩形树（SIL-1217，4 例）

代码：`src/ggcore/layout/treemap.py`；示例：`examples/sil1209/layout_treemap.py`
（行 101 / 102 / 103 / 134）。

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
- **期望图来源（入库前）**：当前**没有**入库 `expected.png`（见 §2.4 的 T3
  兜底，参考未入库的理由就一条：`pixi.toml` 没有 `refs-ext-layout` feature）。
  `refs-ext-layout` 落地后按下面的 R 片段出 4 张 PNG，再走 `pixi run diff`：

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

| 维度 | 门槛 | 实测（4 例，`pixi run examples:sil1209:treemap:check`） |
| --- | --- | --- |
| 面积误差 | ≤ 0.5% | 最大 `5.782e-16`（行 103，镜像后 clip），其余 `≤ 4.822e-16` |
| 不重叠 | 重叠面积 = 0 | `0.000e+00`，行 134 仅浮点 `3.838e-17` |
| 包含 | 子 tile 在分组矩形内、全部在 `[0, 1]` | 4 例全 `yes` |
| 分区顺序 | 降序 + 稳定；嵌套按首次出现成块 | 单测 `tests/test_layout_treemap.py` 钉死金标准 |
| 单图 IR | ≤ 512 KiB | 1773 / 1805 / 2025 / 1834 B |
| 渲染 tile 数 | == 布局行数 | 8/8、8/8、6/6、8/8（`--check` 从渲染 SVG 数调色板 fill） |
| numpy-only | `gate:imports` 通过 | 见 PR 复跑命令 |

对拍等级：计划 §5.3 写 **T2（`r-treemapify`）**。当前 `pixi.toml` 还没有
`refs-ext-layout` feature，按计划 §2.1「解不出来时该组件自动退 T3」交付：
上面四条几何不变量 + 「渲染 tile 数 == 布局行数」断言 + 示例视觉签收，**不降
阈值**；**双渲染器 parity 与 33 例 T3 收口待 B2 收口项**（本容器被
`libatk-bridge` 挡掉，未拿来当证据）。
`pixi run examples:sil1209:treemap -- --emit-data DIR` 已经把与 R 参考图同源的
输入 CSV 导出好，环境解出后补 `expected.png` 即可，不改布局代码。

### 2.5 复跑

```bash
pixi run test tests/test_layout_treemap.py       # 24 条：金标准 / 不变量 / 嵌套 / padding / start / 裁剪 / layout 下传
pixi run examples:sil1209:treemap:check          # 4 例几何 + IR 预算
pixi run examples:sil1209:treemap                # 逐例写 out/*.svg|png（不入库）
pixi run gate:imports                            # numpy-only
```

## 3. 其它组件

（`B2-VENN` / `B2-TREE` / `B2-PACK` / `B2-PAIRS` / `B2-HEATMAP` 由各自任务追加。）

## 4. `B2-TREE`：聚类树布局（SIL-1216，6 例）

代码：`src/ggcore/layout/tree.py`；示例：`examples/sil1209/layout_tree.py`
（行 96 / 97 / 98 / 99 / 100 / 121）。坐标契约复用 §1 的 `LayoutResult` 骨架。

### 4.1 输入

三种形态都归一成 `Tree`（叶 `0..n−1`，内部节点 `n..2n−2` 按创建顺序编号，根是
`2n−2`）：

| 构造器 | 输入 | 用途 |
| --- | --- | --- |
| `tree_from_linkage(linkage)` | scipy 风格 `(n−1)×3`：`[left, right, distance]`，`0..n−1` 是叶、`n+i` 是第 i 行生成的内部节点 | 下游从 scipy / 自写聚类拿到的 linkage |
| `tree_from_hclust(merge, height)` | R `hclust` 的 `merge`（负数 `-k` 是第 k 个叶，正数 `j` 是第 j 行的簇）+ `height` | 与 R 逐位对拍、HEATMAP 的行/列聚类 |
| `tree_from_edges(parent, child, height)` | 父子边表 + 内部节点高度映射 | 任意层级（ggraph / 手工树） |

### 4.2 输出（不另立 `LayoutResult`）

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

### 4.3 叶序：R `hclust$order` 的逐位规则（**HEATMAP 必须照这个来**）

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

### 4.4 验收与 T2 兜底

- 叶序：3 组 R 夹具逐位一致（34/34）；
- 高度：相对误差 ≤ `1e-9`（夹具按 double 精度输出）；
- 矩形段端点：4 in × 3 in 版面换算后 ≤ `0.1 pt`（测试按解析式逐段核对）；
- 圆形角度：叶角等分 `360°/n`、内部节点取子树角跨度中点，误差 ≤ `0.05°`；
- 圆弧离散：弦高 ≤ `0.15 pt`；
- 跨进程两次构建 sha256 相同（测试里起两个子进程核对）。

计划 §5.2 的 T2 参考是 `r-dendextend` / `r-ggraph`，需要 `refs-ext-layout`
（`pixi.toml` 里尚未解出）。按计划 §2.1 的兜底条款，本组件以 **T3** 口径交付：
几何夹具 + 不变量 + 双渲染器门槛 + 源站截图人工签收；`refs-ext-layout` 解出后
再把 6 例升到 T2（PNG 2% / 1%），不改本模块的坐标契约。

### 4.5 下游怎么接

- **HEATMAP（SIL-1220）**：用 `tree_layout(...).order` 定行/列顺序（§4.3），用
  `tree_nodes(..., "rectangular")` 画树状图，用 `tree_layout(...).table` 画分支；
  行/列聚类各一棵 `Tree`。
- **EDGE / 层次边捆绑（SIL-1223）**：直接用
  `tree_nodes(..., "circular" | "diagonal")`（节点坐标 + 半径 + 角度），捆绑控制点
  从同一张表插值；不要重新算叶序。
- **交互首帧（SIL-1216 行 98）**：`tree_layout(tree)` 的静态坐标就是首帧；zoom /
  brush 属于下游交互层，不在布局层。

## 5. `B2-HEATMAP`：聚类热图（SIL-1220，1 例）

代码：`src/ggcore/layout/heatmap.py`；示例：`examples/sil1209/layout_heatmap.py`
（行 124 `Cluster, heatmap`，SRplot / pheatmap）。坐标表复用 §1 的
`LayoutResult` 骨架，**不新增 IR 图元，也不改 `registry.py` 与两个渲染器**。

### 5.1 输入与坐标契约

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

### 5.2 切分：`cutree(k / h)` 的语义（按 R 4.5.3 对齐）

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

### 5.3 缝隙（gaps）与「占位语义」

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

### 5.4 注释轨道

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

### 5.5 树

复用 §4 的 rectangular 投影段表，只做一次仿射映射（不重算叶序）：

- 列树在**注释轨道之上**（pheatmap 的 t=2 在 t=3 上），根在上、叶端贴着轨道块；
  高度缩到 `height / (height_max × 1.05)`（pheatmap 的 `1.05` 留头，根不贴边）。
- 行树在矩阵**左侧**：高度沿 −x 生长（叶端在右、贴着行轨道），叶位沿 y 自上而下。
- 叶端 x（列）/ y（行）落在对应 tile 中心，实测偏差 0 pt（门槛 0.1 pt）。

### 5.6 验收口径与 T2 兜底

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

**T2 兜底**：计划 §5.6 的 T2 参考是 `r-pheatmap`，需要 `refs-ext` 环境；
本仓 `pixi.toml` 只有 `refs`（`r-base` + `jsonlite` 等），**没有 `refs-ext`，
也没有 `r-pheatmap`**，所以拿不到 pheatmap 自己的 PNG 参考（2% / 1%）。按计划
§2.1 的兜底条款走 **T3**，两条证据腿的现状分开写清楚：

- **权威夹具 + 几何断言 = 已交付**：cutree/缝隙夹具由 base R 4.5.3 生成，
  tile / 轨道边界 / 树端的数值断言见上；
- **双渲染器 + 源站截图 = 待 B2 收口**：行 124 还没有 `docs/cases` 条目，
  双渲染器（parity）复跑与源站截图人工签收要等 `refs-ext-layout`
  （`refs-ext` 环境 + parity 复跑）。

**不改验收阈值**；`refs-ext` 落地后补两档 PNG（2% / 1%），并把上面待收口的
两条证据腿补上。

复跑：

```bash
pixi run test -- tests/test_layout_heatmap.py   # cutree / 几何 / 轨道对齐
pixi run examples:sil1209:heatmap:check         # IR ≤ 512 KiB + 轨道↔tile ≤ 0.1 pt
pixi run -e refs refs:heatmap                   # 重生成 cutree 夹具（需 R 4.5.3）
pixi run examples:sil1209                       # 重画画廊（含热图）
```
