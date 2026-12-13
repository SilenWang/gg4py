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
  `xlim[1] + xlim[2] - x` 镜像实现，与 R 相同。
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
| 面积误差 | ≤ 0.5% | 最大 `4.822e-16`（行 101），其余 `≤ 3.747e-16` |
| 不重叠 | 重叠面积 = 0 | `0.000e+00`，行 134 仅浮点 `3.838e-17` |
| 包含 | 子 tile 在分组矩形内、全部在 `[0, 1]` | 4 例全 `yes` |
| 分区顺序 | 降序 + 稳定；嵌套按首次出现成块 | 单测 `tests/test_layout_treemap.py` 钉死金标准 |
| 单图 IR | ≤ 512 KiB | 1773 / 1805 / 2025 / 1834 B |
| numpy-only | `gate:imports` 通过 | 见 PR 复跑命令 |

对拍等级：计划 §5.3 写 **T2（`r-treemapify`）**。当前 `pixi.toml` 还没有
`refs-ext-layout` feature，按计划 §2.1「解不出来时该组件自动退 T3」交付：
上面四条几何不变量 + 双渲染器门槛 + 示例视觉签收，**不降阈值**；
`pixi run examples:sil1209:treemap -- --emit-data DIR` 已经把与 R 参考图同源的
输入 CSV 导出好，环境解出后补 `expected.png` 即可，不改布局代码。

### 2.5 复跑

```bash
pixi run test tests/test_layout_treemap.py       # 21 条：金标准 / 不变量 / 嵌套 / padding / start
pixi run examples:sil1209:treemap:check          # 4 例几何 + IR 预算
pixi run examples:sil1209:treemap                # 逐例写 out/*.svg|png（不入库）
pixi run gate:imports                            # numpy-only
```

## 3. 其它组件

（`B2-VENN` / `B2-PAIRS` / `B2-HEATMAP` 由各自任务追加；TREE 见 §4、PACK 见 §5。）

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

## 5. `B2-PACK`：圆装箱（SIL-1218，8 例）

代码：`src/ggcore/layout/pack.py`；示例：`examples/sil1209/layout_pack.py`
（行 88 / 89 / 90 / 91 / 92 / 93 / 94 / 157）。

### 5.1 口径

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

### 5.2 算法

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

### 5.3 输出与顺序

`PackResult` 的 `x` / `y` / `r` / `value` / `depth` / `parent` / `label` 按
**输入顺序**（层级是 DFS 顺序）排；`order` 是放置顺序（`order[k]` = 第 k 个放下
的圆在输入里的下标）。`to_column_table()` 按 §1 的契约把行重排成**放置顺序**，
调用方用 `order` 映射回原行。层级结果里 `parent` 是扁平数组下标，顶层为 `-1`。

### 5.4 性能

| 场景 | 门禁 | 实测 |
| --- | ---: | ---: |
| 1k 圆（lognormal，σ=0.75） | ≤ 1.2 s（1 s + 20% 余量，3 次取最好） | **0.56 s** |
| 5k 圆（同上） | 只要求不崩、不卡死 | **≈ 10 s** |

门槛是 `benchmarks/test_layout_pack.py`，任务名 `pixi run bench:layout-pack`；
**不挂进 `pixi run check`**：性能数字随 runner 抖动，当 CI 门禁只会让红绿取决于
机器（与 `pyodide:timing` 同一条理由）。5k 只留一个 180 s 的防死循环兜底。
几何门槛 `pixi run examples:sil1209:pack:check` 是确定性的，已挂进 `check`。

### 5.5 与上游的对照口径

T2（`r-packcircles`）只比「包含 / 半径」，位置走 T3 视觉签收——迭代解不唯一，
逐点对拍没有意义。仓库里**没有** `refs-ext`（r-packcircles）参考环境，与 SIL-1211
蜂群两例、SIL-1216 树布局同一兜底：几何断言（包含 / 非祖先不重叠 / 半径比）+
双渲染器门槛 + 源站截图视觉签收；`refs-ext` 解出后再把 8 例升到 T2。

### 5.6 API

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
