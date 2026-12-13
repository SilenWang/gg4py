# 布局层：输入 / 输出契约与聚类树叶序

本文记录 `src/ggcore/layout/` 的公共口径。第一批布局组件（VENN / TREE /
TREEMAP / PACK / PAIRS / HEATMAP）都按这里的契约接下游；各算法自己的取舍写在
模块 docstring 与本文对应小节里。

代码：`src/ggcore/layout/__init__.py`（骨架）、`src/ggcore/layout/tree.py`
（聚类树，SIL-1216）。计划：`SIL-1209` 执行计划 §5。

## 1. 输出契约：`LayoutResult`

布局层**只做几何**：输入是数据 / 树 / 层级，输出是坐标表，不碰 IR、不碰设备，
也不依赖 pandas 或绘图库（`gate:imports` 白名单只允许标准库 + numpy）。

```python
@dataclass(frozen=True)
class LayoutResult:
    kind: str  # "tree.rectangular" 这类点分名
    nodes: ColumnTable  # 每个节点一行
    segments: ColumnTable  # 每行一个直线段，可直接喂 geom_segment
    bounds: tuple[float, float, float, float]  # xmin, xmax, ymin, ymax
    meta: Mapping[str, Any]  # 叶序、投影参数等可 JSON 序列化的信息
```

- `nodes` 的公共列：`node` / `parent` / `leaf` / `height` / `is_leaf` /
  `leaf_order` / `x` / `y`；投影特有的列由布局追加（圆形树加 `angle` /
  `radius`）。
- `segments` 的公共列：`node` / `child` / `kind` / `x` / `y` / `xend` / `yend` /
  `height` / `heightend` / `angle` / `angleend`。`kind` 说明段的用途
  （`vertical` / `connector` / `radial` / `arc` / `diagonal`）。
- 坐标是**数据坐标**。下游用 `geom_segment()` 直接画段表、用
  `geom_text()` 画节点表；需要固定版面比例时由下游自己加 `coord_equal()`。
- `layout_table({...})` 统一按 numpy dtype 装配 `ColumnTable`（float / int /
  bool / str），避免每个布局模块各写一套装配代码。
- `LayoutResult.digest()` 对节点表 + 段表 + meta 算 sha256，用来做跨进程确定性
  断言（同一输入在不同 `PYTHONHASHSEED` 下必须相同）。

**不要**在布局模块里另建 `LayoutResult` / `ColumnTable`。新增布局只加
`src/ggcore/layout/<name>.py`，复用这里的骨架。

## 2. 聚类树（`tree.py`，SIL-1216）

### 2.1 输入

三种形态都归一成 `Tree`（叶 `0..n−1`，内部节点 `n..2n−2` 按创建顺序编号，
根是 `2n−2`）：

| 构造器 | 输入 | 用途 |
| --- | --- | --- |
| `tree_from_linkage(linkage)` | scipy 风格 `(n−1)×3`：`[left, right, distance]`，`0..n−1` 是叶、`n+i` 是第 i 行生成的内部节点 | 下游从 scipy / 自写聚类拿到的 linkage |
| `tree_from_hclust(merge, height)` | R `hclust` 的 `merge`（负数 `-k` 是第 k 个叶，正数 `j` 是第 j 行的簇）+ `height` | 与 R 逐位对拍、HEATMAP 的行/列聚类 |
| `tree_from_edges(parent, child, height)` | 父子边表 + 内部节点高度映射 | 任意层级（ggraph / 手工树） |

链路入口：`tree_layout(source, projection=...)` 同时接受 `Tree` 与
`(n−1)×3` linkage；`tree_projections(tree)` 一次给出三种投影：

| 投影 | 叶位 | 段 | 备注 |
| --- | --- | --- | --- |
| `rectangular` | 叶等距占 `[0, 1]`（第 k 个叶中心 `(k+0.5)/n`）；内部节点取子节点中点 | 每条边「竖段 + 父高度水平连接段」，共 `3(n−1)` 段 | 最常用；HEATMAP 取叶序投影 |
| `circular` | 叶等分圆周：第 k 个叶中心角 `360°·(k+0.5)/n`（0° 在 3 点钟、逆时针）；半径 `r = 1 − height/height_max`（叶在外圈、根在圆心） | 每条边「径向段 + 父半径上的圆弧折线」 | `nodes` 额外给 `angle`（度）/ `radius`（0..1） |
| `diagonal` | 与矩形同一套叶位 / 高度 | 每条边一根「子 → 父」直斜线，共 `2(n−1)` 段 | `geom_edge_diagonal` 的简化语义 |

圆形投影的圆弧按**弦高误差**离散（计划 §2「曲线离散」同一口径）：

```
step = 2·acos(1 − max_chord_error_pt / radius_pt)     # 单段允许的最大圆心角
```

默认 `radius_pt = 200`、`max_chord_error_pt = 0.15`，调用方按实际版面覆盖。
弦高误差按物理半径算，所以离散段数不随数据尺度漂移。

### 2.2 叶序：R `hclust$order` 的逐位规则（**HEATMAP 必须照这个来**）

参考实现是 R 4.5.3 `stats::hclust`：C 例程 `hclust.f` 先做凝聚，再用
`HCASS2` 生成 `$merge` 与 `$order`。把 `HCASS2` 翻成树上的递归规则只有三条：

1. 两个子节点都是**叶**：原始叶号小的在左；
2. 一个**叶**、一个**内部节点**：叶在左；
3. 两个都是**内部节点**：**先合并出来的（合并行号小）在左**。

因为本模块的节点编号就是「叶 `0..n−1`、内部节点按创建顺序 `n..2n−2`」，
三条规则等价于**在每个内部节点把两个子节点按节点编号升序排列**，再对整棵树
做先序叶遍历：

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
case（R 4.5.3 生成），`tests/test_layout_tree.py` 逐位比对 `hclust$order`，
34/34 一致。

#### 并列高度 / 并列距离的 tie-break（修正计划 §5.2 的一处表述）

计划 §5.2 的风险栏写「`hclust` 的并列高度排序规则（按均值）要对齐」。按 R
4.5.3 的实现核对，这个说法**不成立**，需要在下游复用前讲清楚：

- `HCASS2` 的入参只有 `ia` / `ib`（合并历史），**没有 `height`**。叶序不可能
  按高度排序；高度并列时也不会去找「均值」。
- 两个内部子树高度并列时，左右由**合并行号**（谁先产生）决定，与高度数值无关；
  两个叶并列时按原始叶号；叶与内部节点并列时叶在左。`nonmonotone` 组
  （centroid / median / mcquitty，会出现高度倒挂）也逐位一致，正面证明叶序
  不读 `height`。
- 「均值」出现在 **average linkage 的距离更新公式**里
  （`D(i∪j,k) = (|i|D(i,k) + |j|D(j,k)) / (|i|+|j|)`），不是叶序 tie-break。
  如果以后实现「从距离矩阵自建 hclust」，并列最小距离的 tie-break 要照
  `hclust.f` 的扫描顺序：`DMIN .GT. DISS` 是严格大于，扫描 `i = 1..n−1`、
  `j = i+1..n`，所以取**最先扫到的 `(i, j)`**，也不是均值。
- HEATMAP（SIL-1220）复用本模块时，行/列顺序一律以 `hclust$order`
  （即 `tree.leaf_order()`）为准；不要另写一套「按高度均值」的排序，否则与
  R `pheatmap` 对不上。

`digest` 与跨进程确定性：树只由 linkage / merge 决定，所有数组按固定顺序
写入，`meta` 用 `json.dumps(sort_keys=True)`，因此同一输入在不同
`PYTHONHASHSEED` 的进程里 sha256 相同（测试里起两个子进程核对）。

### 2.3 验收与 T2 兜底

- 叶序：3 组 R 夹具逐位一致（上文 34/34）；
- 高度：相对误差 ≤ `1e-9`（夹具本身按 double 精度输出）；
- 矩形段端点：4 in × 3 in 版面换算后 ≤ `0.1 pt`（测试按解析式逐段核对）；
- 圆形角度：叶角等分 `360°/n`、内部节点取子树角跨度中点，误差 ≤ `0.05°`；
- 圆弧离散：弦高 ≤ `0.15 pt`；
- 跨进程两次构建 sha256 相同。

计划 §5.2 的 T2 参考是 `r-dendextend` / `r-ggraph`，需要 `refs-ext-layout`
（`pixi.toml` 里尚未解出）。按计划 §2.1 的兜底条款，本组件以 **T3** 口径交付：
几何夹具 + 不变量 + 双渲染器门槛 + 源站截图人工签收；`refs-ext-layout` 解出后
再把 6 例升到 T2（PNG 2% / 1%），不改本模块的坐标契约。

## 3. 下游怎么接

- **HEATMAP（SIL-1220）**：用 `tree.leaf_order()` 定行/列顺序（§2.2），用
  `rectangular(tree)` 的节点表画树状图，用 `segments` 画分支；行/列聚类各自
  一棵 `Tree`。
- **EDGE / 层次边捆绑（SIL-1223）**：直接用 `circular(tree)` 或
  `diagonal(tree)` 的 `nodes`（节点坐标 + 半径 + 角度），捆绑控制点从同一张表
  插值；不要重新算叶序。
- **交互首帧（SIL-1216 行 98）**：`tree_layout(tree)` 的静态坐标就是首帧；
  zoom / brush 属于下游交互层，不在布局层。
