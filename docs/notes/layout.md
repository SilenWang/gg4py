# `ggcore.layout`：布局坐标契约与各组件

`src/ggcore/layout/` 是 SIL-1209 计划 §5 的 A 族落点。布局层只做一件事：把
「节点 + 值」变成一组图元坐标，**不碰 IR、不碰设备、不依赖 pandas**。绘制的职责
仍然在现有 geom 上——布局产出 `ggcore.data.ColumnTable`，图层用 `geom_polygon` /
`geom_segment` / `geom_tile` / `geom_text` 画出来。

本文件按组件分节，先到先写；共享契约写在最前面，任何组件都不能偏离。

## 1. 坐标契约

1. **单位是数据空间，不是像素。** 布局输出的是「根圆半径 = `root_radius`」的
   无量纲坐标，`root_radius` 默认 1.0。根圆圆心恒在原点。
2. **两种落点，一种表。** 单层组件的坐标直接进 `ggplot(data, aes(...))`；
   需要锁住长宽比的组件（圆、饼、雷达）由调用方补 `coord_fixed()`。布局层不写
   `coord_*`，也不写 `theme_*`。
3. **输出列名稳定。** 每个组件提供一个 `to_column_table()`（或直接返回
   `ColumnTable`），至少含 `x` / `y`，其余列名写在该组件的函数文档里。
   bulk 缓冲用 float64 计算、交付时按需求转 float32；禁止逐元素 JSON。
4. **顺序可复现。** 输出数组与输入顺序一一对应（层级组件是 DFS 顺序），
   调用方可以按输入下标取坐标；需要「从大到小」等排序时，用
   `np.argsort(-values, kind="stable")`，**并列按输入序**。
5. **确定性是硬指标。** 不写裸 `random`、不用 `set` / `dict` 的迭代序决定坐标、
   不依赖 `id()`；同一输入在两个进程里逐字节相同（`tests/test_layout_pack.py`
   真起两个子进程比 sha256）。
6. **迭代解不唯一时不承诺位置。** 迭代布局不保证与 R 侧逐点相同，验收只承诺
   文档里写清的不变量（包含、不重叠、角度/半径误差），位置差异走 T3 视觉签收。

## 2. PACK · 圆装箱（SIL-1218，计划 §5.4）

代码 `src/ggcore/layout/pack.py`；8 个示例见 `examples/sil1209/layout_pack.py`。

### 2.1 口径

| 约束 | 数值 | 怎么保证 |
| --- | --- | --- |
| 半径 ∝ √value | 相对误差 ≤ 1e-6（实测 2.2e-16） | 所有圆共用同一个缩放因子，半径比只剩浮点误差 |
| 包含于根圆 | `max(|c_i| + r_i) == root_radius` | 包围盒平移到原点后按最大包围圆等比缩放 |
| 不重叠 | 交叠面积 ≤ 1e-6（根圆半径 1 的口径） | 每个新圆在放下前对**全部**已放圆做间隙检查；松弛再兜底 |
| 层级包含 | `dist(c_child, c_parent) + r_child ≤ r_parent` | 父圆半径 = 子圆包围半径 × `(1 + padding)` |

层级布局里父圆**按设计**包住子圆，所以「不重叠」只约束**非祖先关系**的圆对；
`tests/test_layout_pack.py` 与示例的 `audit()` 都是按这个口径断言的。

### 2.2 算法

1. **front-chain 初排**。圆按半径从大到小（并列按输入序，稳定）依次放下。
   链是已放圆按**边界顺序**排成的一条路径；每个新圆对所有相邻链对求「与两圆都
   外切」的位置（两个解，取与已放圆质心异侧的那个），候选按离质心由近到远排，
   二分找出第一个与全部已放圆都不相交的位置，插进链里。位置由两个相切条件解析
   解出，没有迭代试位。
2. **固定轮数排斥松弛**（`relax_rounds`，默认 8）。空间网格加速的成对排斥，把
   浮点相切留下的微观交叠（以及兜底路径放下的圆）推开；某轮没有交叠时提前退出。
3. **归一化**。包围盒平移到原点，按最大包围圆等比缩放；等比缩放不改变半径比与
   交叠关系。

两个实现细节值得写下来，否则很容易踩回去：

- **链不能剪枝。** 试过「把退到内部的链节点摘掉」来把链长压到凸包大小，结果
  新圆只能贴着链端长：1k 个圆排成一条密度 0.005 的螺旋线。保留全链、用二分找
  位置，密度 0.53–0.75，并且 1k 只要 0.6 s。
- **「外侧」以质心为参照，不是原点。** 第一颗圆固定在原点，原点几乎总在布局
  边缘；用原点判外侧会把靠近原点的链对判反，候选位置大批落进已放区域。

### 2.3 性能（本机 linux-64，CPython 3.12，numpy 2.5）

| 场景 | 门禁 | 实测 |
| --- | ---: | ---: |
| 1k 圆（lognormal，σ=0.75） | ≤ 1.2 s（1 s + 20% 余量，3 次取最好） | **0.56 s** |
| 5k 圆（同上） | 只要求不崩、不卡死 | **≈ 10 s** |

门槛是 `benchmarks/test_layout_pack.py`，任务名 `pixi run bench:layout-pack`；
**不挂进 `pixi run check`**：性能数字随 runner 抖动，当 CI 门禁只会让红绿取决于
机器（与 `pyodide:timing` 同一条理由）。5k 只留一个 180 s 的防死循环兜底。

### 2.4 与上游的对照口径

T2（`r-packcircles`）只比「包含 / 半径」，位置走 T3 视觉签收——迭代解不唯一，
逐点对拍没有意义。仓库里**没有** `refs-ext`（r-packcircles）参考环境，与 SIL-1211
蜂群两例同一兜底：几何断言（包含 / 不重叠 / 半径比）+ 双渲染器门槛 + 视觉基线，
口径写在 `docs/notes/sil1209-examples.md` 的 PACK 一节。

### 2.5 API

```python
from ggcore.layout import pack_circles, pack_hierarchy, PackNode

flat = pack_circles([40, 25, 16, 9, 4], labels=["a", "b", "c", "d", "e"])
tree = [
    PackNode(label="g1", children=(PackNode(9.0, "a"), PackNode(4.0, "b"))),
    PackNode(label="g2", children=(PackNode(16.0, "c"),)),
]
nested = pack_hierarchy(tree, padding=0.03)
nested.to_column_table()  # x / y / r / value / depth / parent / label
```

`PackResult` 的数组按输入顺序（层级是 DFS 顺序）；`parent` 是扁平数组下标，顶层
为 `-1`。`relax_overlaps()` 单独导出，方便其他布局复用同一套成对排斥。
