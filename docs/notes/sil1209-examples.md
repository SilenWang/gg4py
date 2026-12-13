# `examples/sil1209/`：107 例等价写法索引（按组件分区）

计划：`SIL-1209 gg4py 缺失模块执行计划（107 例 / 三批）`（文档 id
`92451328-f67e-40ed-b7f8-d4eb9a49772b`）§4。本文件按组件分区追加，先到先写；
总索引与例数口径以计划 §8 为准。

    pixi run examples:sil1209                  # 重画本组件 11 例
    pixi run examples:sil1209 -- --only 8      # 只画第 8 行

产物：逐例写 `examples/sil1209/out/<行号>-<slug>.{svg,png}`（`.gitignore` 忽略，
不入库）；`examples/sil1209/plot.py` 再把 4 张代表图（行 4 / 8 / 18 / 113）拼成
画廊资产 `examples/sil1209/sil1209.{svg,png}`（入库，`docs:links` 的
`examples/<name>/plot.py + <name>.png + <name>.svg` 契约）。

## B1-EQ-ANNO · 等价标注写法与降级（11 例，SIL-1212）

代码 `examples/sil1209/eq_anno.py`；每例一个 `plot_<行号>()`，行号即 SIL-1196
158 行清单的 `seq`。全部是等价写法：只用 `wrap_plots()` / `plot_layout()` /
`plot_spacer()` / `align_scales()` / `annotate()` 与现有 geom，**内核零改动**。

| 行 | 原例（R Graph Gallery / SRplot） | 函数 | 档 | case / 产物 | 降级 |
| ---: | --- | --- | --- | --- | --- |
| 4 | The hourly heatmap | `plot_4` | T1 | `docs/cases/sil1209-anno-marginal-heatmap` | — |
| 8 | Marginal distribution with ggplot2 and ggExtra | `plot_8` | T1 | `docs/cases/sil1209-anno-marginal-density` | — |
| 148 | Scatter plot with marginal boxplot, density, histogram | `plot_148` | T1 | `docs/cases/sil1209-anno-marginal-boxplot` | — |
| 18 | Highlight specific elements in a line chart | `plot_18` | T1 | `docs/cases/sil1209-anno-highlight-line` | — |
| 85 | Waffle chart for evolution of energy mix | `plot_85` | T3 | `out/085-degraded.*` | 富文本压平 |
| 112 | Dumbbell chart with custom annotations | `plot_112` | T3 | `out/112-degraded.*` | 富文本压平 |
| 113 | Horizontal barplot with outlined text | `plot_113` | T3 | `out/113-degraded.*` | 描边 → 八向 halo |
| 114 | Extended Dumbbell Plot | `plot_114` | T3 | `out/114-degraded.*` | 富文本压平 |
| 115 | Grouped line chart with small multiple | `plot_115` | T3 | `out/115-degraded.*` | 富文本压平 |
| 116 | Mario Kart 64 World Records | `plot_116` | T3 | `out/116-degraded.*` | 富文本压平 |
| 117 | Circular lollipop plot | `plot_117` | T3 | `out/117-degraded.*` | 富文本压平 |

### T1：新增 4 个三文件 case

`docs/cases/sil1209-anno-*` 的来源是 `pixi run -e refs refs:cases`
（`tools/refs/cases_ref.R` 第 8 节，ggplot2 4.0.3 + svglite 4×3 in + patchwork
1.3.2）。四个 case 都走 `{"gtable": …}` 契约——`Patchwork` 没有 `layers`，三文件
case 的 `plot` 键要求非空图层，所以按裸 gtable 交（与 `upstream-guide-axis-*`
同一条渲染腿）。

`pixi run diff <expected> <current>` 实测（门槛 png 2% / 1%，`meta.toml` 声明
`png = 0.02`）：

| case | 图级 | 均值 |
| --- | ---: | ---: |
| `sil1209-anno-marginal-heatmap` | 0.0000% | 0.0000% |
| `sil1209-anno-marginal-density` | 1.3616% | 0.0922% |
| `sil1209-anno-marginal-boxplot` | 1.1863% | 0.0897% |
| `sil1209-anno-highlight-line` | 0.7861% | 0.2397% |

热图那条逐像素为 0：R 侧把 `plot.margin` 和 `legend.position` 都清零/关掉之后，
patchwork 与 `wrap_plots()` 的 gtable 是同一张。其余三条的差值集中在文字
（`theme_minimal()` 的轴标签）与密度/直方图的抗锯齿边缘，均在 2% 档内。

### 组合层的两条已知差异（有意不同，写在这里备查）

1. **patchwork 默认 5.5 pt 外沿 margin**：R 侧 `wrap_plots()` 会给组合对象留
   5.5 pt 外边距（`docs/notes/composition.md` §6 的槽位差异同源）。case 与本组
   示例都显式 `theme(plot.margin = margin(0, 0, 0, 0))`（Python 侧
   `_ZERO_MARGIN`），让 panel 铺满整页——这样 R 与我们的 gtable 才是同纸同格。
2. **`coord_flip()` 与部分 geom 的组合**：`geom_density()` / `geom_boxplot()`
   在 `coord_flip()` 下会因缺「对侧位置列」报 `CoordError`（`coord.py:837`）。
   右侧边际因此统一用 `geom_histogram()` + `coord_flip()`；顶部箱线按四分位手搭
   `geom_rect` + `geom_segment`（R 侧同一组图元）。这是等价写法，不是渲染器缺口。

### 7 例 T3 的降级清单（人工签收）

只进 `examples/`，不进 `docs/cases`（`source = local` 只允许配 `ci = false`，
自录基线会永远绿，不能用）。验收 = 双渲染器门槛 + 本文这张清单人工签收。

1. **行 85（能源结构华夫图）**：类别标签原本是彩色 + 粗体的富文本 span；这里
   压平成白色粗体单字 + `scale_fill_manual` 的单色图例。
2. **行 112（哑铃图 + 自定义注释）**：`**bold**` 与彩色 `span` 不再解析，注释是
   单一字重 / 单一颜色的 `annotate("text")`。
3. **行 113（横向条形 + 描边文字）**：`text` 节点没有 `stroke`（计划 §1.3 的
   备选），用**八向 halo** 近似——8 个白色偏移 `geom_text` 垫在实心彩色字下面，
   视觉上是一圈 2 pt 白边，不是真正的描边。
4. **行 114（扩展哑铃图）**：变化量标签的「正负用不同颜色 + 粗体」压平成一档
   红色粗体。
5. **行 115（分组折线小多图）**：面板注释的粗体/彩色混排压平为单色粗体。
6. **行 116（Mario Kart 64 世界纪录）**：记录保持者名字的彩色 span 压平；曲线
   仍按赛道分色（那是标度映射，不是富文本）。
7. **行 117（环形棒棒糖图）**：数值标签的「粗体 + 主题色」压平为单色粗体。

富文本本身在 B3-RICH（SIL-1229）按「一个 run 一个 `text` 节点」实现；本组件
不做，所以这里的降级是**有意不同**，不是待修缺口。

### 复跑方式

```bash
pixi run examples:sil1209 -- --only 148      # 单例
pixi run render docs/cases/sil1209-anno-marginal-density --out /tmp/out/
pixi run diff docs/cases/sil1209-anno-marginal-density/expected.svg \
               docs/cases/sil1209-anno-marginal-density/current/*.svg
```

`examples:sil1209` 依赖题材（`pixi.toml` 的 `examples:*` 组）与 SIL-1211 的
`examples/sil1209/` 共用：任务名只定义一次，文件名各用各的前缀
（`eq_anno.py` / `eq_geoms.py`），互不覆盖。
