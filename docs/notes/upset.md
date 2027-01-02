# UpSet 高层入口（`gg4py.upset`）：口径、边界与验收（SIL-1752）

状态：SIL-1752 已实现。实现与验收资产只在 **`gg4py-heatmap`** 分支上；PR 的
base 指向 `gg4py-heatmap`，标题带 `SIL-1752`，保持 OPEN 待审计，不自行合并
`main`。本文件记录与 `gg4py.heatmap` 同族的惰性子命名空间入口，布局 helper 的
语义保持原样。

## 1. 目标与边界

在 `gg4py.heatmap` 的先例（[`docs/notes/heatmap.md`](heatmap.md) §5.1）之后，
给 UpSet 图补一个面向用户的高层入口：输入若干命名集合，返回**标准 `ggplot`**，
调用方还能继续 `+ theme()` / `+ geom_*()` / 参与 Patchwork。

- **不做**新的 layer 类型，**不改** IR / 渲染器 / 注册表语义；
- **不重算**交集：计数、交集排序、点阵、连接线、集合大小全部来自
  `ggcore.layout.venn.upset_layout()`（纯 numpy 布局 helper，返回
  `LayoutResult`）；
- 本模块只做**摆位与样式**：交集柱、点阵、连接线、集合大小条、频次文字；
- `gg4py.upset` 不进入 `gg4py.__all__`，`import gg4py` 不加载它；顶层仍是
  ggplot2 4.0.3 注册表投影（见 [`public-api.md`](public-api.md) §1–§2）。

不在本 helper 范围内：Venn / 花瓣图 / Chow-Ruskey（仍是
`ggcore.layout.venn` 的布局 helper，配 `examples/sil1209/layout_venn.py` 的
内联画法）、统计显著性、交互式 UpSet、UpSetR 的逐列查询 / 高亮。

## 2. 入口与 API

```python
from gg4py import upset

p = upset.ggupset(
    {"Action": [...], "Comedy": [...], "Drama": [...], "Romance": [...]},
    top=20,
    title="UpSet plot",
)
```

`gg4py.upset` 的公开面只有两个名字：

| 名字 | 说明 |
| --- | --- |
| `ggupset(sets, *, top=None, bar_fill=..., ..., title=None)` | 总入口；返回标准 `ggplot` |
| `UpSetError` | 入参 / 样式错误（`ValueError` 子类；布局层的 `VennError` 会转换） |

参数分两组：

| 类别 | 参数 |
| --- | --- |
| 布局语义（原样转给 helper） | `sets`（`{名字: 元素}` 或元素序列的序列）、`top`（只显示前 N 个非空交集） |
| 绘图层样式 | `bar_fill` / `bar_colour` / `bar_linewidth`、`dot_filled_colour` / `dot_empty_colour` / `dot_size`、`connector_colour` / `connector_linewidth`、`show_counts` / `count_size` / `count_colour`、`set_label_size` / `set_label_colour`、`show_set_sizes` / `set_bar_fill` / `set_count_size` / `set_count_colour`、`title` / `title_size` |

`top`、集合顺序、交集顺序完全沿用 `upset_layout()`：交集按「频次降序、掩码
升序」，柱高与频次严格相等；`top=None` 显示全部非空交集。

## 3. 图层结构（`ggupset()` 返回的 `ggplot.layers`）

| 序号 | geom | 数据来源 | 用途 |
| ---: | --- | --- | --- |
| 0 | `rect` | `upset_layout().table` | 交集柱（`ymax-ymin` = `count`） |
| 1 | `segment` | `layers["segments"]` | 交集列内多个实心点的连接线 |
| 2 | `point` | `layers["matrix"]` 的空点 | 未包含集合的浅灰点 |
| 3 | `point` | `layers["matrix"]` 的实心点 | 该交集包含的集合 |
| 4 | `text` | `layers["labels"]` | 柱顶频次 |
| 5 | `text` | `layers["set_sizes"]` | 左侧集合名 |
| 6 | `rect` | `layers["set_sizes"]` | 集合大小条（长度 ∝ `len(set)`） |
| 7 | `text` | `layers["set_sizes"]` | 集合大小数字 |

`show_set_sizes=False` 去掉 6/7，`show_counts=False` 去掉 4。空点与实心点分成
两个图层，方便调用方按自己的配色覆盖；两个 `point` 图层的 `filled` 列分别全
`False` / 全 `True`。

## 4. 示例与实测

示例：`examples/upset/plot.py`；产物 `upset.png` / `upset.svg`（4 集合）与
`upset-7sets.png` / `upset-7sets.svg`（7 集合）。

```bash
pixi run examples:upset          # 重画 4 张产物
pixi run examples:upset:check    # 计数 / 柱高 / 点阵 / 连接线 / 集合大小条 / IR
pixi run test -- tests/test_upset.py
```

2026-01-02 本机实测（`pixi run examples:upset:check`）：

- 4 集合：13 个非空交集，总频次 504，实心点 26，连接线 9，集合大小条 4，
  单图 IR 2958 B（预算 512 KiB）；
- 7 集合：17 个非空交集，总频次 229，实心点 32，连接线 10，集合大小条 7，
  单图 IR 3765 B；
- PNG：720×570（4 集合）/ 870×660（7 集合），150 dpi；
- `tests/test_upset.py`：**14 passed**；
- 两次 `build_scene` + `encode` 的字节数相同（构建确定性）。

## 5. 惰性加载与公开面

`import gg4py` 后：

```python
import sys, gg4py

"gg4py.upset" not in sys.modules  # True
"upset" not in gg4py.__all__  # True
"ggupset" not in gg4py.__all__  # True

from gg4py import upset  # 首次访问才导入
```

`tests/test_upset.py` 在干净解释器里守这三条；`_SUBMODULES` 只新增名字，顶层
`gg4py.__all__` 仍从 `ggcore.plot.__all__` 现算，注册表没有任何新名字。

## 6. 已知限制

- **只画 UpSet**：Venn / 花瓣图 / Chow-Ruskey 不在这里；它们继续走布局 helper。
- **样式是固定排版**：左侧标签槽宽度按最长集合名做文本长度估算（不是
  `ggshape` 逐字度量）。集合名很长、字号很大时可能贴近画布边缘，建议缩短名字
  或调小 `set_label_size`。
- **集合大小条是线性比例**：与布局返回的 `set_sizes` 计数成正比，不取对数；
  极端悬殊的集合大小会让小条很短。
- **没有交互 / 查询 / 高亮**：纯静态 `ggplot`；需要人机交互请用浏览器编辑器
  的另一套能力。
- **不做统计推断**：没有显著性 / p 值 / 多重比较；交集计数就是输入的集合
  成员关系。
- **标签不自动避让**：交集很多时柱顶频次可能拥挤，可关 `show_counts` 或用
  `top` 截断。

## 7. 验收口径

- `pixi run test -- tests/test_upset.py` 全绿；
- `pixi run examples:upset:check` 全绿，打印上面的实测数字；
- `gg4py.upset` 惰性、不进 `gg4py.__all__`；`ggcore.layout.venn` 无改动；
- PR 标题带 `SIL-1752`，base = `gg4py-heatmap`，保持 OPEN，审计通过后由审计方
  合并。
