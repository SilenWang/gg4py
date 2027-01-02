# 桑基 / 冲积高层入口（`gg4py.sankey`）：口径、边界与验收（SIL-1752）

状态：SIL-1752 已实现。实现与验收资产只在 **`gg4py-heatmap`** 分支上；PR 的
base 指向 `gg4py-heatmap`，标题带 `SIL-1752`，保持 OPEN 待审计，不自行合并
`main`。本文件记录与 `gg4py.heatmap` / `gg4py.upset` 同族的惰性子命名空间入口，
布局 helper 的语义保持原样。

## 1. 目标与边界

给桑基 / 冲积图补面向用户的高层入口：`ggsankey()` 收链路，`ggalluvial()` 收宽表
与类别列，都返回**标准 `ggplot`**，可继续 `+ theme()` / `+ geom_*()` / 参与
Patchwork。

- **不做**新的 layer 类型，**不改** IR / 渲染器 / 注册表语义；
- **不重算**几何：节点矩形、端口、流量带多边形全部来自
  `ggcore.layout.sankey.sankey_layout()` / `alluvial_layout()`（纯 numpy 布局
  helper，返回 `LayoutResult`）；
- 本模块只做**摆位与样式**：流量带（`geom_polygon`）、节点（`geom_rect`）、
  节点标签（`geom_text`）、配色、画布留白、冲积图列名；
- `gg4py.sankey` 不进入 `gg4py.__all__`，`import gg4py` 不加载它；顶层仍是
  ggplot2 4.0.3 注册表投影（见 [`public-api.md`](public-api.md) §1–§2）。

不在本 helper 范围内：有环流量图、每条链路单独配色（默认流量带继承源节点
颜色）、节点标签自动避让、交互式桑基、bump chart 的专用坐标轴（仍可用
`ggsankey` + 自定义数据 / 图层叠出）。

## 2. 入口与 API

```python
from gg4py import sankey

# 链路输入：[(source, target, value), ...] / {source, target, value} / ColumnTable
p = sankey.ggsankey(links, title="Energy flow")

# 冲积：宽表 + 相邻类别列，weight 省略时每行算 1
p = sankey.ggalluvial(
    {"Class": [...], "Sex": [...], "Survived": [...], "n": [...]},
    ["Class", "Sex", "Survived"],
    weight="n",
    title="Titanic",
)
```

`gg4py.sankey` 的公开面只有三个名字：

| 名字 | 说明 |
| --- | --- |
| `ggsankey(links, *, ...)` | 桑基图总入口；返回标准 `ggplot` |
| `ggalluvial(data, axes, *, weight=None, ...)` | 冲积图入口；同一套渲染引擎；返回标准 `ggplot` |
| `SankeyError` | 与 `ggcore.layout.sankey.SankeyError` 同一个类（布局层错误原样透传） |

`ggsankey` 参数分两组：

| 类别 | 参数 |
| --- | --- |
| 布局语义（原样转给 `sankey_layout()`） | `links`、`nodes`、`layers`、`labels`（显示名映射）、`order`、`xlim` / `ylim`、`node_width` / `node_gap`、`max_iterations`、`max_chord_error`、`min_segments` |
| 绘图层样式 | `palette`（颜色序列或 `{节点名: 颜色}`）、`band_alpha`、`node_linewidth`、`show_labels`、`label_size` / `label_colour` / `inside_label_colour`、`label_side`（`auto` / `inside` / `none`）、`label_pad`、`x_pad`、`title` / `title_size`、`legend`（`False` / `True` / 方位） |

`ggalluvial` 的布局参数是 `axes`、`weight`、`order`、`xlim` / `ylim`、
`node_width` / `node_gap` 与离散化参数；绘图参数与 `ggsankey` 同义，另有
`axis_titles` / `axis_title_size`（默认在画布下方留标题槽标出列名）。

`label_side="auto"`（默认）：首列节点标签放左外侧，末列放右外侧，中间列内嵌；
只有 1 层时全部内嵌。外侧标签的留白默认是布局 x 跨度的 20%，可用 `x_pad` 覆盖
（单位是布局坐标，传 0 可关闭）。

## 3. 图层结构（返回的 `ggplot.layers`）

| 序号 | geom | 数据来源 | 用途 |
| ---: | --- | --- | --- |
| 0 | `polygon` | `layers["bands"]` | 流量带（每链路一个闭合多边形，`group` = 链路 id） |
| 1 | `rect` | `sankey_layout().table` | 节点矩形（节点高 = 节点值 × `ky`） |
| 2+ | `text` | 节点表 / 列名 | 外侧 / 内嵌标签；`ggalluvial` 默认追加一层列名 |

配色由 `scale_fill_manual` 统一驱动：节点用 `name`，流量带用 `key`（源节点
名），所以从同一节点出发的流量带与节点同色。`legend=False`（默认）隐藏图例；
需要节点图例时传 `legend=True` 或方位字符串。

## 4. 示例与实测

示例：`examples/sankey/plot.py`；产物 `sankey.png` / `sankey.svg` 与
`alluvial.png` / `alluvial.svg`。

```bash
pixi run examples:sankey          # 重画 4 张产物
pixi run examples:sankey:check    # 节点 / 带宽比例 / 端口 / 多边形 / IR 断言
pixi run test -- tests/test_sankey.py
```

2026-01-02 本机实测（`pixi run examples:sankey:check`）：

- 桑基（能源三阶段）：3 层、8 节点、12 链路；带宽 / 值 = 0.006400（每个链路
  `thickness == value × ky`，逐位相等）；节点高度 = 节点值 × `ky`；出边 x0 在
  源节点右边界、入边 x1 在目标节点左边界；流量带多边形 792 个顶点；单图 IR
  13830 B（预算 512 KiB）；
- 冲积（Titanic）：3 层、8 节点、12 链路；带宽 / 值 = 0.000427；流量带多边形
  856 个顶点；单图 IR 14788 B；
- PNG：735×555（桑基）/ 810×600（冲积），150 dpi；
- `tests/test_sankey.py`：**14 passed**；
- 两次 `build_scene` + `encode` 的字节数相同（构建确定性）。

## 5. 惰性加载与公开面

`import gg4py` 后：

```python
import sys, gg4py

"gg4py.sankey" not in sys.modules  # True
"sankey" not in gg4py.__all__  # True
"ggsankey" not in gg4py.__all__  # True
"ggalluvial" not in gg4py.__all__  # True

from gg4py import sankey  # 首次访问才导入
```

`tests/test_sankey.py` 在干净解释器里守这些断言；`_SUBMODULES` 只新增名字，顶层
`gg4py.__all__` 仍从 `ggcore.plot.__all__` 现算，注册表没有任何新名字。

## 6. 已知限制

- **有环图直接报错**：分层 / 拓扑排序要求 DAG，`SankeyError` 给出明确提示。
- **标签不自动避让**：同一列节点很多或节点很矮时，内嵌 / 外侧标签可能重叠；
  可 `show_labels=False`、减小 `label_size`，或把标签交给调用方自己加图层。
- **外侧标签可能被裁**：默认左右各扩 20% x 跨度；标签很长时可能超出，需显式
  调 `x_pad` 或 `scale_x_continuous(limits=...)`。
- **流量带继承源节点颜色**：没有逐链路独立配色 / 渐变；需要时可在返回图上用
  自定义图层覆盖。
- **默认不画图例**：节点多时图例很长；需要时传 `legend=True` / 方位字符串。
- **布局 / 数值口径不变**：节点值取 `max(入, 出)`、不平衡残差记录在布局的
  `meta["imbalance"]`；本 helper 不重新计算。
- **不做统计推断**，也不支持交互式高亮 / 拖拽。

## 7. 验收口径

- `pixi run test -- tests/test_sankey.py` 全绿；
- `pixi run examples:sankey:check` 全绿，打印上面的实测数字；
- `gg4py.sankey` 惰性、不进 `gg4py.__all__`；`ggcore.layout.sankey` 无改动；
- PR 标题带 `SIL-1752`，base = `gg4py-heatmap`，保持 OPEN，审计通过后由审计方
  合并。
