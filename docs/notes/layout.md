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
三样：`LayoutResult`、`assemble_table()`（numpy 列 → `ColumnTable`；兼容别名
`column_table()`）、`tessellate()`（三次 Bézier 链 → 折线点）。`LayoutResult`
的基础字段是 `table` / `bounds` / `order`（TREE / TREEMAP 用），SIL-1215 追加
`kind` / `regions` / `layers` / `meta` 四个可选字段（区域表、附加图层、布局参数，
VENN 用）；`layer(name)` 取附加图层。新组件不要再往 `__init__.py` 加通用工具，
各写各的模块。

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

（`B2-VENN` 见 §5；`B2-TREE` 见 §4；`B2-PACK` / `B2-PAIRS` / `B2-HEATMAP`
由各自任务追加。）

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

### 5.8 验收：T3（T2 待打开）

计划 §5.1 的 T2 是 r-VennDiagram / r-UpSetR 的 PNG 2% / 1% 对拍。当前 `refs`
环境（`pixi.toml` 的 `[environments.refs]`）只钉了 R + sf / aplot，**没有
r-VennDiagram / r-UpSetR**；把它们加进 `refs` 会改共享的 `pixi.lock`，而第二批是
六路并行改同一份 lock。因此本轮按计划 §4.3 的兜底条款走 **T3**：

```
pixi run test -- tests/test_layout_venn.py     # 24 个用例：计数 / 面积 / 确定性 / 退化输入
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

以后打开 T2 的步骤（不在本轮范围）：把 `r-venndiagram` / `r-upsetr` 加进
`[environments.refs]` → 用 svglite 生成 5 例的参考 PNG → 在 `docs/cases/` 建
`tolerance = { png = 0.02 }` 的 T2 case，并把 `meta.toml` 的 `ref` 指到 R 脚本。

### 5.9 已知限制

- **4 集合椭圆**：只承诺区域面积与标签；对不可精确表示的输入残差可能 >1%，
  写进 `meta`（不隐藏）。不承诺椭圆参数、朝向、摆放。
- **Chow-Ruskey**：矩形排布是本仓库固定的「按位递归切分」，不是 SRplot 的螺旋；
  只承诺面积与标签。集合轮廓（把每个集合的矩形并集描边）本轮没做。
- **花瓣图**：花瓣面积是集合大小、中心圆是交集大小，两者视觉重叠（plotrix 的
  原意），不是面积划分；环放大后花瓣与中心圆之间有缝隙，用 `stems` 线连接。
- **UpSet**：只画出现过的交集组合；全零交集不画柱（`regions` 里也不会出现）。
