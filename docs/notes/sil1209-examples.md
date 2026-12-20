# `examples/sil1209/`：107 例等价写法索引（按组件分区）

计划：`SIL-1209 gg4py 缺失模块执行计划（107 例 / 三批）`（文档 id
`92451328-f67e-40ed-b7f8-d4eb9a49772b`）§4。本文件按组件分区追加，先到先写；
总索引与例数口径以计划 §8 为准。

    pixi run examples:sil1209                  # 重画本组件 11 例
    pixi run examples:sil1209 -- --only 8      # 只画第 8 行

产物：逐例写 `examples/sil1209/out/<行号>-<slug>.{svg,png}`（`.gitignore` 忽略，
不入库）；`examples/sil1209/plot.py` 再把 4 张 ANNO 代表图（行 4 / 8 / 18 / 113）
与 12 张 GEOM 图拼成画廊资产 `examples/sil1209/sil1209.{svg,png}`（入库，
`docs:links` 的 `examples/<name>/plot.py + <name>.png + <name>.svg` 契约）。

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

## B1-EQ-GEOM · 等价 geom 写法（12 例，SIL-1211）

本页记录 `B1-EQ-GEOM`（SIL-1211）的 12 个示例：它们只用 ggplot2 4.0.3 已有
的核心 geom 就能画出来，因此 `ggcore` / `ggskia` / viewer 一行不改。实现与资产：

| 落点 | 内容 |
| --- | --- |
| `examples/sil1209/eq_geoms.py` | 每例一个 `plot_<行号>()`；几何列（多边形顶点、tile 中心、蜂群坐标）显式算好 |
| `examples/sil1209/gen_refs.R` | 参考图产线；R 侧只 `library(ggplot2)` + `library(svglite)` |
| `docs/cases/sil1209-eq-*` | 12 个三文件 case（`plot.py` + `expected.svg` + `meta.toml`） |
| `docs/cases/_fixtures.py` | 12 条 case 共用的纯几何函数（山脊 / 蜂群 / 华夫 / 云雨 / 半小提琴）；Pyodide 门禁会挂这个文件 |
| `pixi.toml` | `examples:sil1209`（索引图）、`examples:sil1209:check`、`examples:sil1209:data`、`examples:sil1209:refs` |

### 12 例

| 行号 | 图形 | `plot.py` / case | 对拍 |
| ---: | --- | --- | --- |
| 11 | 山脊图（单峰） | `sil1209-eq-ridge-basic` | T1，SVG 参考 |
| 12 | 双峰山脊图 | `sil1209-eq-ridge-double` | T1，SVG 参考 |
| 131 | joyplot（6 组强重叠） | `sil1209-eq-ridge-joy` | T1，SVG 参考 |
| 15 | 蜂群图（单分组） | `sil1209-eq-beeswarm-basic` | T3 兜底（见下） |
| 16 | 蜂群图（分组） | `sil1209-eq-beeswarm-grouped` | T3 兜底（见下） |
| 80 | 华夫图入门（10×10） | `sil1209-eq-waffle-intro` | T1，SVG 参考 |
| 81 | 基础华夫图（10×10） | `sil1209-eq-waffle-basic` | T1，SVG 参考 |
| 82 | 华夫图 ggplot2 版（15×15） | `sil1209-eq-waffle-ggplot2` | T1，SVG 参考 |
| 83 | 华夫图：组 / 子组 | `sil1209-eq-waffle-groups` | T1，SVG 参考 |
| 132 | 华夫图 SRplot（12×12） | `sil1209-eq-waffle-srplot` | T1，SVG 参考 |
| 141 | 云雨图 | `sil1209-eq-raincloud` | T1，SVG 参考 |
| 144 | 半小提琴 | `sil1209-eq-half-violin` | T1，SVG 参考 |

### 做法

- **case 自包含（Pyodide 门禁）**：`docs/cases/<case>/plot.py` 不 import
  `examples/`（Pyodide 的挂载树只有 `src/ggcore`、`src/ggio`、case 的
  `plot.py` 与 `docs/cases/_fixtures.py`）。几何函数放在 `_fixtures.py`，每条
  case 自带数据与图层，只算自己那一份；`examples/sil1209/eq_geoms.py` 保留为
  12 例的索引/断言入口，两边允许重复，像素对拍保证一致。
- **数据同源**：`eq_geoms.py` 里的 `_ridge_polygons` / `_waffle_frame` /
  `_swarm_columns` / `_raincloud_layers` / `_half_violin_layers` 先把「要画的
  几何」算成列；`--emit-data` 把同一批列写成 CSV，`gen_refs.R` 读 CSV 后用
  `geom_polygon` / `geom_tile` / `geom_point` / `geom_rect` / `geom_segment`
  重画。参考图因此测的是「等价写法 + 我们的绘制管线」，不是 R 的第三方扩展包。
- **山脊参数**：高斯核密度（固定带宽 `0.9 × pstdev`，下限 0.18），每组按自身
  峰值归一到峰高；行 11 基线间距 1.00 / 峰高 1.05，行 12 每组两条错开 0.20、
  峰高 0.80，行 131 基线 0.72 / 峰高 1.10。x 轴不画（`theme_void()`）。
- **华夫取整**：`_largest_remainder` —— 先 `floor(份额)`，再把差的格数按
  `余数降序、出现顺序稳定` 补齐；口径写死在这个函数里，5 个华夫例共用。
  组 / 子组例（83）的组大小取 30/30/20/20，保证组边界正好落在整行，粗线用
  `geom_segment` 画在行边界上。
- **云雨 / 半小提琴**：密度用同一套高斯核；抖动偏移用黄金比低差异序列
  （`(i × 0.618…) mod 1`），**不引入随机数**，两次渲染坐标完全相同。
- **蜂群**：`_swarm_columns` 按值排序贪心占位，候选偏移 `0, ±3r, ±6r, …`，
  与已放点的欧氏距离必须 ≥ `2r`；`r` 由点直径（1.6 mm）换算成 pt。

### 验收与实测

`pixi run examples:sil1209:check`（已挂进 `pixi run check` 的 `depends-on`）：

- 12 例 IR 均 ≤ 512 KiB（实测 1.4–15.3 KiB）；
- 蜂群两例组内任两点中心距 ≥ `2×半径 − 0.05 pt`（断言直接在 `--check` 里跑，
  点半径按 1.6 mm 折 2.27 pt）。

`pixi run cases:matrix` 的逐例像素差（resvg 72 dpi，图级阈值 2%，均值 1%）：

| case | 图级 | 均值 |
| --- | ---: | ---: |
| ridge-basic | 0.045% | 0.012% |
| ridge-double | 0.035% | 0.004% |
| ridge-joy | 0.297% | 0.024% |
| beeswarm-basic | 1.058% | 0.031% |
| beeswarm-grouped | 1.558% | 0.040% |
| waffle-intro / basic / ggplot2 / groups / srplot | 0.000% | ≤0.016% |
| raincloud | 1.680% | 0.060% |
| half-violin | 0.026% | 0.010% |

阈值仍是 case 自己的 `tolerance = { png = 0.02 }`，**没有改全局阈值**。

### 蜂群两例为什么是 T3 兜底

计划 §2.1 把蜂群归到 **T2**（`refs-ext-geom` 的 `r-ggbeeswarm`）。本仓库的
`pixi.toml` 还没有 `refs-ext` feature/environment，且 SIL-1211 的改动面限定为
「examples + cases + notes + pixi 任务」，所以没有在本任务里声明新环境。按计划
§2.1 的兜底条款，蜂群两例退 **T3** 交付：

- 布局是显式、确定性的几何夹具（不靠随机数）；
- 不重叠是**数值断言**，不是肉眼签收：见 `_swarm_overlap_failures()`；
- 参考图仍由 R 核心 `geom_point` 画同一份坐标，所以「点绘制 + 版面」过了双渲染器
  与像素门槛，缺的只是「与 ggbeeswarm 的列算法一致」这一维。

`refs-ext` 落地后应补两条真正 T2 的 PNG 参考（2% / 1%），并把上面两例的
`source` 从 `svglite:` 改成 `refs-ext:`；这条遗留已写进 PR 描述。

### 复现

```bash
pixi run examples:sil1209                   # 重画 examples/sil1209/sil1209.png|svg（4×3 索引图）
pixi run examples:sil1209:check             # IR 预算 + 蜂群不重叠断言
pixi run examples:sil1209:data              # 导出 .pixi/sil1209-data/*.csv
pixi run gate:pyodide                       # 544 条 case 在 CPython / Pyodide 两端逐字节一致
pixi run -e refs examples:sil1209:refs      # 重画 12 张 expected.svg（需 R 4.5.3）
pixi run cases:matrix                       # 逐例渲染 + 像素对拍 + 重写 matrix.md
```

## B2-TREEMAP · 矩形树布局（5 例，SIL-1217；行 104 由 SIL-1227 补首帧）

代码 `src/ggcore/layout/treemap.py`（纯 numpy，逐条对齐 `treemapify` 2.5.x 的
squarified 算法；排序 / 并列 / 嵌套口径见 `docs/notes/layout.md` §2），示例
`examples/sil1209/layout_treemap.py`。5 例都只输出 `ColumnTable`，用现有
`geom_rect` + `geom_text` 绘制，**内核零改动、不新增 geom / IR / 渲染器**。

| 行 | 原例（R Graph Gallery / SRplot） | 函数 | 布局 | 验收 |
| ---: | --- | --- | --- | --- |
| 101 | Most basic treemap with R | `plot_101` | squarified，单层 8 tile | T3（补证：与 treemapify 对拍 tile 坐标 8.88e-16；PNG 腿 6.99%） |
| 102 | Treemap with subgroups | `plot_102` | squarified + `subgroup="continent"` | T3（补证：坐标 5.00e-16） |
| 103 | Customize your R treemap | `plot_103` | `start="topright"`，`layout="scol"` | T3（补证：坐标 7.22e-16；PNG 腿被 R 裁切） |
| 104 | Interactive Treemap in R（**静态首帧**） | `plot_104` | squarified + `subgroup="group"` | T3（交互不在本轮范围） |
| 134 | treemap（SRplot） | `plot_134` | squarified + `subgroup="region"` | T3（补证：坐标 3.33e-16） |

### 实测（`pixi run examples:sil1209:treemap:check`）

| 行 | tile 数 | 渲染 | 面积误差 | 重叠面积 | 分组包含 | 单图 IR |
| ---: | ---: | ---: | ---: | ---: | --- | ---: |
| 101 | 8 | 8/8 | 4.822e-16 | 0 | yes | 2025 B |
| 102 | 8 | 8/8 | 2.411e-16 | 0 | yes | 1805 B |
| 103 | 6 | 6/6 | 5.782e-16 | 0 | yes | 1834 B |
| 104 | 9 | 9/9 | 5.048e-16 | 0（仅浮点 5.338e-17） | yes | 2706 B |
| 134 | 8 | 8/8 | 3.747e-16 | 0 | yes（仅浮点 3.838e-17） | 1773 B |

门槛：面积误差 ≤ 0.5%、无重叠、子 tile 在分组矩形与 `[0, 1]` 内、单图 IR
≤ 512 KiB。24 条单测在 `tests/test_layout_treemap.py`（金标准坐标、稳定降序、
嵌套顺序、padding、四种 start、丢 NA / 非正值）。

### 行 104：交互示例的静态首帧（SIL-1227）

源站 [Interactive Treemap in R](https://r-graph-gallery.com/237-interactive-treemap)
（#237）用 `treemap` + `d3treeR` 画一张可点击 zoom 的 d3 图：`group` 三个、
`subgroup` 九个（13/5/22/12/11/7/3/1/23），`palette = "Set2"`、`type = "index"`。
**交互本身不在本轮范围**（计划 §6.6 / §9 的「4 例交互只画静态首帧」），这里只取
它的**数据、配色与嵌套结构**：

- 数据：9 行原样进 `DATA[104]`；`subgroup` 编号跨组重新开始，所以配色键是
  `tile = "group/subgroup"`（布局列本身不改）。
- 配色：组基色是 Set2 的 `#66C2A5` / `#FC8D62` / `#8DA0CB`；9 个 tile 的色阶取自
  d3tree2 导出的 widget JSON（`#4BAF7F`…`#747DB7`），不是按基色重新插值猜的。
- 嵌套：`subgroup="group"` 两层，分组包围盒用白色边线；组名标在分组左上角。
- 最小 tile（value = 1、3 与 value = 5 的扁条）短边 < 0.12 npc，文字层省略
  （tile 照画）——源站 treemap 对放不下的标签同样省略，这里只是把规则写死。

双渲染器证据用 `pixi run examples:sil1209:treemap:dual` 复跑：同一份 IR 分别走
`SkiaSvgDevice → resvg` 与浏览器查看器 → Chromium，两张 288 × 288 PNG 并排拼成
`out/dual/side-by-side.png`，并打印墨迹包围盒 / 重心差与二值墨迹对称差。入库的
证据图在 `examples/sil1209/evidence/`；几何断言数字只认
`examples:sil1209:treemap:check`。

### T3 的补证：与 R 实现做过数值对拍（不构成 T2）

`refs-ext-layout-treemapify` 已解出（treemapify 2.5.6）。**4 例（101 / 102 /
103 / 134）的 R 对拍是 T3 的补证，不构成 T2**：逐 tile 四边坐标
`max|Δ| = 8.88e-16 / 5.00e-16 / 7.22e-16 / 3.33e-16`，但参考 PNG 图级 / 均值 =
6.993% / 1.646%、7.293% / 2.012%、48.281% / 25.815%、6.439% / 1.168%，
**没有一例 ≤2%，也不放宽**（差异在 R 的字体 / 描边，103 还有 R 侧
`coord_fixed()` + 标题的裁切）。行 104 是 SIL-1227 的交互首帧，没有 R 参考。
机读结论 `examples/sil1209/refs/manifest.json`（`tier = T3`），复跑
`pixi run examples:sil1209:t2-refs`。
布局本身仍按 treemapify 源码逐条移植，金标准坐标在
`tests/test_layout_treemap.py`。复审补了两处：`start` 镜像的 1 ULP
越界在出表前裁回 `xlim/ylim`（行 103 的 "Other" 因此不再被 scale censor 丢掉），
`layout=` 已从 `treemapify()` 下传到 `squarify()`（srow/scol 与 `squarify()` 逐
坐标一致，9 组随机夹具 `max|Δ| ≤ 2.44e-15`）。

参考实现的基准要写清：**行 101–103 的原始出处是 R Graph Gallery 用
`treemap::treemap()`（mosaic）画的，不是 treemapify**；拿 treemapify 当 T2
参考是「有意不同」，只比布局契约（面积 / 包含 / 不重叠 / 降序稳定排序），
不复刻原站截图。行 134 的计划口径本来就是推断的 treemapify。4 张参考 PNG 与
同源 CSV 由 `pixi run -e refs-ext-layout-treemapify refs:ext-layout:treemap`
产出（入库 `examples/sil1209/refs/`），布局代码不用改。

### 复现

```bash
pixi run test tests/test_layout_treemap.py       # 24 条单测
pixi run examples:sil1209:treemap:check          # 5 例几何 + IR 预算
pixi run examples:sil1209:treemap                # 写 examples/sil1209/out/*.svg|png
pixi run examples:sil1209:treemap -- --emit-data .pixi/sil1209-data
```

## B2-TREE · 聚类树布局（6 例，SIL-1216）

代码 `examples/sil1209/layout_tree.py`；每例一个 `plot_<行号>()`，布局全部走
`ggcore.layout.tree`（计划 §5.2）。示例数据是固定的 4 组 × 6 个二维点
（`default_rng(1216)`），average linkage 在示例里用 numpy 现算成 `(n−1)×3`
linkage——**内核只接收现成的树，不做距离计算**。

| 行 | 原例 | 函数 | 投影 | 画法 |
| ---: | --- | --- | --- | --- |
| 96 | Introduction to tree diagram with R and ggraph | `plot_96` | rectangular | 叶端散点 + 4 个切分簇着色 |
| 97 | Dendrogram customization with R and ggraph | `plot_97` | rectangular | 分支按簇着色、线宽加大（dendextend 风格） |
| 98 | Interactive dendrogram with R | `plot_98` | rectangular | **静态首帧**：只高亮被 hover 的叶，zoom/brush 不在本轮 |
| 99 | Circular dendrogram with R and ggraph | `plot_99` | circular | 叶标签沿切线旋转 |
| 100 | Customized dendrogram with R and dendextend | `plot_100` | diagonal | 斜向边（`geom_edge_diagonal` 简化语义）+ 着色分支 |
| 121 | Dendrogram（SRplot） | `plot_121` | rectangular | 叶端一列簇色条，热图（SIL-1220）前置 |

几何口径与夹具（叶序与 R `hclust$order` 34/34 逐位一致；矩形段 ≤0.1 pt、圆形
角度 ≤0.05°、圆弧弦高 ≤0.15 pt、跨进程 sha256 相同）写在
`docs/notes/layout.md` §2 与 `tests/test_layout_tree.py`。

**档位**：**T3**。`r-dendextend` 1.19.1 已解出，R 对拍（叶序 24/24、23 个合并
高度 ≤3.75e-15）是 T3 的补证，不构成 T2——三种投影的版式与 `r-ggraph` 默认
输出不同源，PNG 2% / 1% 没有共同基准。双渲染器见 `docs/notes/layout.md` §8.2。

画廊入口会把 6 张树图拼进 `sil1209.{svg,png}`（总览改为 5 列）：

```bash
pixi run examples:sil1209                        # 重画总览（含 6 张树图）
pixi run examples:sil1209:tree                    # 只写 out/ 下 6 例
pixi run examples:sil1209:tree:check              # 单图 IR ≤ 512 KiB
pixi run -e refs refs:tree                       # 重生成 3 组 hclust 夹具（需 R）
pixi run test -- tests/test_layout_tree.py       # 叶序 / 几何 / 确定性
```

## B2-HEATMAP · 聚类热图（1 例，SIL-1220）

代码 `examples/sil1209/layout_heatmap.py`（行 124 `Cluster, heatmap`，SRplot /
pheatmap）。示例数据是固定的 4 个基因块 × 2 个样本组（`default_rng(1220)`，
36 × 10 矩阵），complete linkage 在示例里用 numpy 现算成 `(n−1)×3` linkage
（pheatmap 默认 `clustering_method = "complete"`）——**布局层只接收现成的树**。

图的结构照 pheatmap：行树（左）+ 行注释轨道（`Gene class` 离散、`Mean` 连续）
+ 热图本体（4 个行切分块、2 个列切分块，缝隙 4 pt）+ 列注释轨道（`Group`）+
列树（上）+ 行列标签 + 右侧色阶与注释图例。配色是 pheatmap 默认的
`rev(brewer.pal(7, "RdYlBu"))` 线性插值（低蓝高红），NA 用 `#DDDDDD`；
轨道配色是固定表（pheatmap 用 `hue_pal()` + `set.seed(3453)` 随机取色，
色值不参与验收）。

几何与切分口径写在 `docs/notes/layout.md` §4；数值断言在
`tests/test_layout_heatmap.py`：`cutree(k/h)` 与 `find_gaps` 由 R 4.5.3 夹具
逐位守（5 个 case），tile 矩形 ≤0.1 pt，注释轨道边界与对应 tile 列/行宽
**实测 0 pt**（门槛 0.1 pt），树端与 tile 中心实测 0 pt。

**档位**：**T3**。`r-pheatmap` 1.0.13 已解进 `refs-ext-layout-pheatmap`，行序
36/36、列序 10/10 是 T3 的补证，不构成 T2（pheatmap 的 grid 版面与示例手工
版面没有共同像素基准）。缝隙不比——pheatmap 1.0.13 不回传 `cutree` 的 gaps，
仍由 R 4.5.3 的 base R 夹具 + `tests/test_layout_heatmap.py` 守。双渲染器：
`pixi run examples:parity -- --row 124`。

画廊入口会把这张热图拼进 `sil1209.{svg,png}`（总览 23 张）：

```bash
pixi run examples:sil1209                          # 重画总览（含热图）
pixi run examples:sil1209:heatmap                  # 只写 out/124-sil1209-heatmap-cluster.{svg,png}
pixi run examples:sil1209:heatmap:check            # IR ≤ 512 KiB + 轨道↔tile ≤ 0.1 pt
pixi run -e refs refs:heatmap                     # 重生成 cutree 夹具（需 R 4.5.3）
pixi run test -- tests/test_layout_heatmap.py      # cutree / 几何 / 轨道对齐
```

## B2-GEOM · 独立 geom：bump / arc / pie / likert（8 例，SIL-1221）

计划 §5.7。代码 `examples/sil1209/geom_1221.py`（每例一个 `plot_<行号>()`），
内核新增 4 个模块 + 5 个注册名：

| 注册名 | 模块 | 新增内容 |
| --- | --- | --- |
| `geom_bump` | `src/ggcore/geom/bump.py` | ggbump 的逐段 logistic S 曲线（`smooth = 8`、`n = 100` 写死） |
| `geom_arc` | `src/ggcore/geom/arc.py` | 圆弧（弧度制 `start` / `end`；`fill` 非 NA 时按弦闭合） |
| `geom_circle` | `src/ggcore/geom/arc.py` | 数据坐标 `x` / `y` / `r` 的圆 |
| `geom_pie` | `src/ggcore/geom/pie.py` | 饼 / 甜甜圈 / 半圆；多饼共享一份图例 |
| `geom_likert` | `src/ggcore/geom/likert.py` | 以中性类别为中心的发散堆叠条 + 0 中线 |

`registry.py` 的 `GEOM_SPECS` 与 `geom/__init__.py` 的 `GEOM_RENDERERS` 各按字母序
插入 5 行；`legend_draw.DEFAULT_KEY_GLYPHS` 给 arc / bump 配 `path`、给
circle / likert / pie 配 `polygon`。既有 52 个 geom 的登记顺序与输出不变。

### 8 例与对拍口径

| 行 | 示例 | 函数 | 计划口径 | 实际 | 几何断言（T3 兜底） |
| ---: | --- | --- | --- | --- | --- |
| 95 | Barplot for likert type items | `plot_95` | T2 `likert` | **T3** | 每个 item 的条宽和 = 该 item 自己的计数和；中性类别中点在 0；双层轴 5 + 5 个刻度 |
| 107 | Basic bump plot | `plot_107` | T2 `ggbump` | **T3** | 对 ggbump logistic 参考最大 \|Δy\| ≤ 0.15 pt；控制点误差 ≤ 0.15 pt；不越出 1..6 |
| 108 | Customized bump plot | `plot_108` | T2 `ggbump` | **T3** | 同上 + 末点标签位置对齐控制点 |
| 109 | Bump plot with highlights | `plot_109` | T2 `ggbump` | **T3** | 同上 + 高亮两层分别绘制、图例只留 2 个高亮系列 |
| 122 | proportional square/circle area chart | `plot_122` | T2 `ggforce` | **T3** | 圆面积比 = 数值比（半径按 `sqrt` 缩放） |
| 123 | Proportional half circle area chart | `plot_123` | T2 `ggforce` | **T3** | 半圆张角 = π；弧端点角度误差 ≤ 1e-3° |
| 128 | pie matrix | `plot_128` | T2 `scatterpie` | **T3** | 6 饼 × 4 扇区 = 24 个 polygon；图例合并为 4 个键 |
| 156 | multi types of 2D pie | `plot_156` | T2 `tastypie` | **T3** | 3 种饼（全 / 甜甜圈 / 半圆）共 12 个 polygon；图例仍只有 4 个键 |

**为什么是 T3**：`likert` / `ggbump` / `ggforce` / `scatterpie` / `tastypie` 不在
SIL-1236 的 `refs-ext-layout` 清单里（清单是布局组件的 8 个包），没有 R 参考图。
按计划 §2.1 的兜底条款保持 T3，两条证据腿的现状：

- **权威夹具 + 几何断言 = 已交付**（本文与 `tests/test_geom_*.py`）；
- **双渲染器 = 已补齐**：`pixi run examples:parity -- --component geom` 8/8 pass；
- **源站截图人工签收 = 待人工确认**：入口命令、产物尺寸（288×216 px）与逐例
  签收要点在 `docs/notes/layout.md` §8.5。

这两条腿挂到父任务的 B2 收口项；`refs-ext` 落地后按 2% / 1% 补 PNG 对拍，
不是把几何阈值放宽。

### 三个已知难点的落地

1. **bump 的逐段 logistic 平滑**：对齐 `ggbump` 的
   `StatBump → rank_sigmoid() → sigmoid()`，`BUMP_SMOOTH = 8`、
   `SAMPLES_PER_SEGMENT = 100` 写死；每段 `seq(-8, 8, length = 100)`，顶点数 =
   `(控制点数 − 1) × 100`，控制点处保留两个重复端点（与参考包拼接方式一致）。
   以最坏的 5 点名次排列（`4,1,5,2,6,3`）实测：100 点/段折线对 2000 点/段解析
   logistic 参考线的最大 y 偏差 = **0.0447 pt**（4×3 in 面板的 36 pt/单位，
   均值 0.0083 pt），门槛 0.15 pt；控制点最近的顶点误差最大 **0.0362 pt**。
   曲线范围 `[1.0010, 5.9990]`，与 ggbump 的 `[1.001, 5.999]` 一致。
   `tests/test_geom_bump.py` 另有逐点公式对拍与两个不同 `PYTHONHASHSEED` 子进程
   的 IR `sha256` 对拍。
2. **饼图矩阵的图例合并**：`fill` 共享一张离散标度，饼的个数只影响 polygon 数，
   不影响图例。行 128 实测 24 个扇区 polygon + **4 个 rect 键**（North / South /
   East / West）；行 156 的三种饼也用同一张图例（12 polygon + 4 键）。
3. **likert 的双层轴**：几何层把中性类别中点平移到 0；轴层是
   `scale_x_continuous(labels=likert_axis_labels)`（负半轴显示绝对值）+
   `sec_axis(...)`（顶轴显示计数）两层刻度。**不改 `ggcore/axis.py`**；实测底轴
   `80% / 40% / 0% / 40% / 80%`，顶轴 `-80 / -40 / 0 / 40 / 80`。

### 实测数字

`pixi run examples:sil1221 -- --check`（4×3 in）：

| 行 | IR 字节 | 说明 |
| ---: | ---: | --- |
| 95 | 12,584 | likert 6 items × 5 档 + 双层轴 |
| 107 | 32,367 | bump 6 系列（100 点/段） |
| 108 | 33,492 | bump + 末点标签 |
| 109 | 33,682 | 高亮两层 |
| 122 | 10,795 | 比例圆 |
| 123 | 8,183 | 比例半圆（填充弦） |
| 128 | 14,488 | 饼图矩阵 |
| 156 | 9,934 | 三种饼 + 合并图例 |

单图 IR 都远低于 512 KiB；同进程两次构建的 `sha256` 一致（check 逐例打印）。
`tests/test_geom_arc.py` 里圆的 96 个顶点到圆心距离误差 ≈ 1e-5 pt（门槛 0.1 pt），
最大弦高 `r(1 − cos(π/96)) = 0.0385 pt`（r = 72 pt）。

### 复现

```bash
pixi run examples:sil1221              # 逐例写 .pixi/sil1221/<行号>-<slug>.svg|.png
pixi run examples:sil1221:check        # 几何断言 + IR 预算 + 构建确定性
pixi run pytest -q tests/test_geom_bump.py tests/test_geom_arc.py \
                     tests/test_geom_pie.py tests/test_geom_likert.py
pixi run snapshots:check               # 311/311，既有 549 例零位移
```

## B2-PACK · 圆装箱布局（8 例，SIL-1218）

代码 `examples/sil1209/layout_pack.py`；布局在 `src/ggcore/layout/pack.py`，
坐标契约与算法写在 `docs/notes/layout.md` §6。逐例一个 `plot_<行号>()`，
行号即 SIL-1196 158 行清单的 `seq`。

| 行 | 原例（R Graph Gallery / SRplot） | 函数 | 档 | 产物 | 说明 |
| ---: | --- | --- | --- | --- | --- |
| 88 | Basic circle packing with one level | `plot_88` | T3 | `out/088-pack-basic-one-level.*` | 15 个命名圆 + 根圆 |
| 89 | Circle packing customization with R | `plot_89` | T3 | `out/089-pack-custom-flat.*` | 按 4 类上色 |
| 90 | Circle packing customization with R（同名第二例） | `plot_90` | T3 | `out/090-pack-custom-flat-twins.*` | 按值分箱 + 粗描边 |
| 91 | Basic Circle packing with several hierarchy level | `plot_91` | T3 | `out/091-pack-hierarchy.*` | 3 组 / 7 子组 / 16 叶 |
| 92 | Customized Circle packing with R and ggraph | `plot_92` | T3 | `out/092-pack-custom-hierarchy.*` | 层级 + 全部叶子标签 |
| 93 | Circular packing with hidden first level of hierarchy | `plot_93` | T3 | `out/093-pack-hidden-first-level.*` | 只画叶子 + 组标签 |
| 94 | Zoomable circle packing with R and circlePacker | `plot_94` | T3 | `out/094-pack-zoomable-first-frame.*` | 只画前两层的静态首帧 |
| 157 | circle packing（SRplot） | `plot_157` | T3 | `out/157-pack-srplot.*` | 20 项单层 + 浅色 5 类 |

### 为什么整组走 T3

**T3**：计划 §5.4 的 T2 要求 PNG 2% / 1%，而迭代解不唯一（位置不能逐点对齐），
像素腿没有共同基准。`r-packcircles` 0.3.7 已解进
`refs-ext-layout-packcircles`；T3 的数值补证由下面的断言承担：

- 几何不变量是**数值断言**，不是肉眼签收：包含于根圆、非祖先不重叠（交叠面积
  ≤ 1e-6）、叶子半径比 ∝ √value（相对误差 ≤ 1e-6）；`--check` 逐例断言，
  `tests/test_layout_pack.py` 另有 25 条单测（含**真起两个子进程**比跨进程 sha256）；
- 这 8 例**不是** `docs/cases/` 下的 case；双渲染器证据由
  `pixi run examples:parity -- --component pack` 补齐（8/8 pass，判据与
  `viewer:parity` 同源），不再要求先建成 case；
- 位置差异仍按 T3 视觉签收，参考图是「同一份坐标用核心 geom 画出来」的视觉基线。

### 复现

```bash
pixi run examples:sil1209:pack            # 逐例写 out/<行号>-<slug>.{svg,png}
pixi run examples:sil1209:pack -- --only 91
pixi run examples:sil1209:pack:check      # IR ≤ 512 KiB + 包含 / 不重叠 / 半径比
pixi run bench:layout-pack                # 1k ≤ 1.2 s、5k 只要求不崩
```

性能实测（本机）：1k 圆 0.72 s（空载 0.56 s）、5k 圆 ≈ 10.7 s；口径与门槛写在
`docs/notes/layout.md` §6.4。**性能门槛不挂进 `check`**：数字随 runner 抖动。

## B3-LABEL-AVOID · 标签避让与沿路径文字（7 例，SIL-1228）

代码 `examples/sil1209/layout_label.py`；布局在 `src/ggcore/layout/label.py`
（确定性避让）与 `src/ggcore/layout/textpath.py`（逐 glyph 沿路径），坐标契约与
算法写在 `docs/notes/layout.md` §9 / §10。逐例一个 `plot_<行号>()`，行号即
SIL-1196 158 行清单的 `seq`。

| 行 | 原例 | 函数 | 能力 | 标签 / glyph | 档 | 产物 |
| ---: | --- | --- | --- | ---: | --- | --- |
| 1 | Scatter plot with trend lines and labels on top | `plot_1` | 沿路径文字 | 2 / 27 | T3 | `out/001-label-textpath-trend.*` |
| 2 | Scatterplot with automatic text repel | `plot_2` | 标签避让 | 16 | T3 | `out/002-label-repel-auto.*` |
| 3 | Scatter plot with regression line and labels | `plot_3` | 标签避让 | 8 | T3 | `out/003-label-repel-regression.*` |
| 7 | Connected scatter plot with labels | `plot_7` | 标签避让 | 12 | T3 | `out/007-label-repel-connected.*` |
| 9 | Density plot with labels on lines | `plot_9` | 沿路径文字 | 3 / 39 | T3 | `out/009-label-textpath-density.*` |
| 17 | Line chart with rich text labels at line ends | `plot_17` | 标签避让 | 4 | T3 | `out/017-label-repel-line-ends.*` |
| 110 | Parallel coordinates with labels at the right | `plot_110` | 标签避让 | 6 | T3 | `out/110-label-repel-parallel.*` |

### 做法

- **避让**（行 2/3/7/17/110）：`repel_labels()` 先按输入顺序做 8 方向 × 24 环的
  贪心候选，再用最多 200 轮 Jacobi 成对排斥；每步都夹回面板内。输出
  `x / y / label / angle / shift_pt / moved`，位移超过 1.5 pt 的另出
  `layers["leaders"]`（直接喂 `geom_segment()`）。没有 RNG，跨进程逐位相同。
- **沿路径**（行 1/9）：把数据坐标折线按 0.25 pt 加密，按弧长求每个 glyph 的
  锚点与局部切线角（IR 逆时针）；`upright` 在切线朝左时把整段翻正并倒序排字。
  一条标签拆成多个 `geom_text(angle=)` 行，**不改 IR、不改渲染器**。
- **面板几何不是估的**：先构建不含标签层的基础图，用 `plot_layout()` 量
  `panel_boxes` 的物理尺寸（cm → pt）、从 `panel_params.x_range` /
  `y_range` 读含 expand 的范围；基础图用 `coord_cartesian()` 锁死范围，加标签
  不会改变面板。行 9 的图例必须在**量面板之前**关掉，否则面板变窄、字形落不到
  最终曲线上。基础图另加 `plot.margin = margin(4, 4, 4, 4)`：避让只保证标签不出
  面板，贴边字形的外沿会顶到页面边，4 pt 页边距留这圈余量。

### 实测（`pixi run examples:sil1209:label:check`）

| 行 | 迭代 | 收敛 | 最小实际间隙（1 pt 余量后） | 设备度量再量 | 引线 | IR |
| ---: | ---: | :---: | ---: | ---: | ---: | ---: |
| 2 | 0 | ✅ | **+1.217 pt**（+0.217） | +1.490 pt | 15 | 1,831 B |
| 3 | 0 | ✅ | **+11.889 pt**（+10.889） | +12.162 pt | 8 | 2,433 B |
| 7 | 0 | ✅ | **+5.011 pt**（+4.011） | +5.268 pt | 12 | 1,842 B |
| 17 | 0 | ✅ | **+21.143 pt**（+20.143） | +21.410 pt | 4 | 2,609 B |
| 110 | 0 | ✅ | **+1.531 pt**（+0.531） | +1.775 pt | 6 | 3,581 B |

沿路径两例：glyph 锚点偏差 **2.84e−14 pt**（行 1）/ **1.42e−14 pt**（行 9），
点到原始折线偏差 3.47e−05 / 3.52e−03 pt，门槛都是 0.5 pt；IR 5,693 B /
18,538 B（text 节点 18 / 40），均低于 100 KiB。`kerning_delta_pt` 最大
+0.315 pt（行 9 的 `Group A, n=12`），其余 ≤1.4e−14 pt。两次构建 sha256 一致。

**度量口径**：布局与 IR 用 `default_metrics()` 兜底表，PNG/SVG 用 `ggsave`
的 `ShaperMetrics`；这 7 例两者宽度逐位一致（最大差 2.8e−14 pt）。`--check`
两边都量一遍，取更差的那个报出来。裸 `build_scene()` 不传 `metrics=` 会用
0.6 em/字符的粗兜底（同一标签 71.67 pt vs 54.70 pt，+31%），本组不使用该口径。

### 为什么是 T3

仓库没有 `refs-ext`（r-ggrepel / r-geomtextpath）环境，按计划 §2.1 退 **T3**：
ggrepel 的位置本身随迭代 / 随机扰动变化，逐点对拍没有意义，只比「无重叠 +
bbox / 墨迹」。证据是：

- `examples:sil1209:label:check` 的数值断言（两两 bbox、1 pt 余量、≤200 轮、
  glyph 锚点 ≤0.5 pt、IR < 100 KiB、两次构建 sha256）；
- `tests/test_layout_label.py`（16 条）与 `tests/test_layout_textpath.py`
  （13 条）：确定性跨进程、失败不假装收敛、旋转框、upright 翻转、退化输入；
- 逐例 SVG/PNG 人工视觉签收；
- `pixi run viewer:parity:report:check:measure` 作为仓库级双渲染器门槛复跑
  （它枚举 `docs/cases/*` 的 `ci = true` 案例，**不覆盖本组 7 例**——本组没有
  参考图、不是三文件 case）。

与 ggrepel / geomtextpath 的观感差距逐条写在 `docs/notes/layout.md` §9.4 /
§10.5：只避标签不避点、没有全局力模型与重排优先级、候选位置少、不丢标签、
引线只有直线段；沿路径没有 shaping / kerning、没有富文本、参数是子集。行 17
的富文本标签按纯文本降级，富文本属于 B3-RICH（SIL-1229）。


### 复现

```bash
pixi run examples:sil1209:label            # 逐例写 out/<行号>-<slug>.{svg,png}
pixi run examples:sil1209:label -- --only 1 9
pixi run examples:sil1209:label:check      # 几何 / IR 预算 / 确定性
pixi run pytest -q tests/test_layout_label.py tests/test_layout_textpath.py
pixi run gate:imports                      # 布局包仍是 numpy-only
```

## B3-RICH · 富文本 runs 与自适应字号（4 例，SIL-1229）

代码 `examples/sil1209/rich.py`；解析在 `src/ggcore/rich.py`，落字在
`ggcore.geom.text.rich_text_grobs()`（经 `geom_text(rich = TRUE)` 显式打开），
tile 字号自适应在 `ggcore.layout.treemap.fit_labels()`。

| 行 | 原例（R Graph Gallery） | 函数 | 图形 | 富文本 / 字号能力 | 档 |
| ---: | --- | --- | --- | --- | :---: |
| 14 | Ridgeline plot with inside plot and annotations | `plot_14` | 4 组山脊 + 顶部注解带 | 粗体 + 彩色 span + 上标 `R²` | T3 |
| 19 | Line chart with small multiple | `plot_19` | 3 面板折线小多图 | 每面板一条富文本注解（上标 / 彩色 span） | T3 |
| 87 | Waffle chart for evolution | `plot_87` | 10×10 华夫图 | 粗体类别 + 下标 `CO₂` | T3 |
| 105 | Treemap with annotations, labels and colors | `plot_105` | 10 tile 矩形树图 | 自适应字号 + 省略号截断 + 粗体国名 | T3 |

### 标记子集与降级

`ggcore/rich.py` 只认计划 §6.8 列出的最小子集：

| 标记 | 行为 |
| --- | --- |
| `**粗体**` / `<b>` / `<strong>` | `fontface = bold` |
| `*斜体*` / `<i>` / `<em>` | `fontface = italic` |
| `` `code` `` / `<code>` | 独立 run（**字族不变**，见下） |
| `<span style="color: …">` | 只认 `color`；嵌套 span 内层覆盖外层 |
| `<sup>` / `<sub>` | `0.7` 倍字号、基线 `±0.502em`（与 plotmath 的 `^` / `[` 同值） |

**未知 / 未闭合的标记按字面降级**：`<foo>`、`<br>`、配对不上的开闭标记、
空内容的 `****` 都原样留在 run 文本里，不抛异常、不吞字符；解析器还有 32 层
嵌套上限与 10 万步工作量预算，病态输入（64 层 `<sup>`）在毫秒级返回字面文本。

`code` 没有等宽字面可换——受管字体目录里没有 mono 族（`docs/notes/metrics-ledger.md`
的字体清单），所以只把 code 切成独立 run，字族保持调用方的默认族，视觉与正文
相同。这是**有意的降级**，不新增字体、不改度量。

### 落字口径

- **一个 run 一个 `text` 节点**：IR 的 `text` 节点一个节点一个字号 / 字面，
  所以富文本是多个节点拼出来，不扩 IR（与 plotmath 同一路数）。
- 横向：整块宽度 = 各 run 在 `字号 × cex` 下的 `strwidth` 之和，run 之间按
  **累计 advance** 衔接；`hjust` 折在整块宽度上。
- 纵向：`vjust` 折在整块高度（cap + descent + 上下标顶出来/压下去的那截）上；
  每段用 `hjust = 0 / vjust = 0`（左边界 + 基线）落位，不同字号互不影响。
- **opt-in**：只有 `geom_text(rich = TRUE)` 才走新 helper。默认路径一次都不调用
  `rich_text_grobs()`（`tests/test_rich.py::test_default_geom_text_never_calls_the_rich_helper`
  用 monkeypatch 守着），`rich = False` 与不传参数的 IR 逐字节相同。
- 单行 / 无旋转 / 无 `check_overlap` / 无 `parse` 之外的情况整层回退普通文本，
  不静默吞标记。多行富文本（`\n`）不在本轮范围。

### 行 105 的标签截断规则（签收口径）

`fit_labels(rects, labels, measure=…, max_size, min_size, step, inset)` 是
`layout/treemap.py` 里的**只读**钩子，纯几何、`measure` 由调用方注入（示例用
真实面板尺寸把英寸折成数据单位）：

1. 从 `max_size` 按 `step` 降到 `min_size`，取第一个宽高都落进内框的字号；
2. `min_size` 仍放不下 → 在最小字号下从长到短试 `前缀 + "…"`，取最长的放得下的；
3. 连省略号本身都放不下 → 隐藏（不落字）；
4. 空标签直接隐藏。

它不读写 `treemapify()` 的坐标，默认布局输出与已合入的 `treemapify` **逐位一致**；
`examples:sil1209:treemap:check` 仍是 4 例面积 / 不重叠 / 渲染 tile 数全绿。本组
10 个 tile 的字号落在 **4.00–10.00 pt**，**3 个**标签触发省略号截断。

### 实测（`pixi run examples:sil1209:rich:check`）

| 行 | text 节点 | IR（兜底度量） | IR（设备度量） | run 累计 advance 误差（兜底 / 设备） |
| ---: | ---: | ---: | ---: | ---: |
| 14 | 15 | 13,035 B | 13,035 B | 0.0000% / 0.0000% |
| 19 | 13 | 4,752 B | 4,752 B | 0.0000% / 0.0000% |
| 87 | 10 | 4,411 B | 4,411 B | 0.0000% / 0.0000% |
| 105 | 18 | 5,399 B | 5,399 B | 0.0000% / 0.0000% |

- 上/下标探针：基线上移 **5.020 pt**（10 pt 字号的 0.502em，两套度量一致），
  字号比 **0.7000**。
- `geom_text` 默认路径探针：默认落字 `["**A**"]`（标记原样），`rich = TRUE`
  落字 `["A"]`。
- 逐例断言：行 14 必须有上标样本、行 19 面板数 = 3、行 87 必须有下标样本且
  100 格、行 105 的可见标签必须落在 tile 内且字号在 `[4, 10]` pt；两次构建
  sha256 一致，单图 IR 远低于 512 KiB。

### 为什么是 T3，以及回退理由

计划 §2.1 的 T2 需要 `refs-ext-text`（`r-ggtext` 等）出参考图。核对 main（`c052bcd`）
后的 `pixi.toml`：**没有 `refs-ext-text` 的 feature / environment**（`refs-ext-layout`
的 8 个布局 environment 与本组无关），仓库也没有预置 `r-ggtext` 的 solve-group。按计划 §2.1
「解不出来时该组件自动退 T3，不阻塞整批」，本组**不改共享 lock、不新增
feature**，直接按 T3 交付。回退不是降低阈值：T3 的三条证据腿都给齐：

1. **逐例断言 + 双渲染器度量**：`--check` 对 4 例逐条断言（上表），并把同一份
   标签在兜底表（浏览器 / 服务端）与设备 `ShaperMetrics`（PNG/SVG 真正画字用
   的那份）下各量一遍，两条腿的 run 累计 advance 误差都 ≤0.5%；
2. **几何夹具**：`tests/test_rich.py`（23 条）＋`tests/test_layout_treemap.py`
   的 9 条 `fit_labels` 契约（最大字号、降级、截断、隐藏、非法入参、坐标不动）；
3. **源站截图人工签收**：`--check` 结束会打印 4 个入口，渲染后按行对图：

   | 行 | 源站图名 | 入口 |
   | ---: | --- | --- |
   | 14 | Ridgeline plot with inside plot and annotations | https://r-graph-gallery.com/ |
   | 19 | Line chart with small multiple | https://r-graph-gallery.com/ |
   | 87 | Waffle chart for evolution | https://r-graph-gallery.com/ |
   | 105 | Treemap with annotations, labels and colors | https://r-graph-gallery.com/ |

   源站没有公开的单图直链（`SIL-1209_mapping.csv` 的 `source` 列只写
   `R Graph Gallery`），入口给的是画廊首页 + 图名，签收时按标题检索。

### 已知差异（有意不同，人工签收时按此对照）

- 粗体 / 斜体是近似：Arimo 只有一份 `Arimo-Italic-VF.ttf`，粗体与常规同文件
  （`docs/notes/metrics-ledger.md` 记 0.13% / 0.86% 的字面差），本组不为此改度量；
  run 累计 advance 与整段文本的差在实测里是 0，因为同一份字面的 advance 相同。
- `code` 不是等宽（受管字体没有 mono 族，见上）。
- 富文本只做单行，不做自动换行 / `<br>`；没有 `ggtext` 的 `element_markdown()`
  那种主题级接线，只在 `geom_text` 图层上生效。
- 行 105 的截断按字符而不是 grapheme cluster；标签里没有组合记号 / emoji。
- 行 14 / 19 / 87 是**能力示例**（富文本落字、上下标、彩色 span），不是源站图
  的逐像素复刻：数据与配色是自造的迷你数据集，签收看的是富文本形态与布局，不是
  与源站逐点一致。

## B3-NETWORK · 网络布局（7 例，SIL-1225）

代码 `examples/sil1209/layout_network.py`；布局在 `src/ggcore/layout/network.py`，
坐标契约、初值 / 轮数 / 收敛判据 / 退化输入与 T3 口径写在
`docs/notes/layout.md` §11。逐例一个 `plot_<行号>()`，行号即 SIL-1196 158 行
清单的 `seq`。

| 行 | 原例（R Graph Gallery） | 函数 | 布局 | 档 | 产物 | 说明 |
| ---: | --- | --- | --- | --- | --- | --- |
| 46 | Network graph layouts with R and igraph | `plot_46` | FR / KK / circle / layered | T3 | `out/046-network-four-layouts.*` | 同一张网络的 2×2 四布局 |
| 47 | Network chart with R and igraph: chart parameters | `plot_47` | FR | T3 | `out/047-network-chart-parameters.*` | 节点配色 / 大小 / 标签 |
| 48 | Map variable to node and links feature | `plot_48` | FR | T3 | `out/048-network-node-link-features.*` | 边权映射到线宽 |
| 49 | Clustering result visualization with network diagram | `plot_49` | FR | T3 | `out/049-network-clustering.*` | 固定 4 社团着色，跨社团边变细 |
| 50 | Network with node size based on edge number | `plot_50` | FR | T3 | `out/050-network-degree-size.*` | 节点面积 ∝ 度数 |
| 51 | Network chart with R and igraph from any type of input | `plot_51` | FR | T3 | `out/051-network-any-input.*` | 边表 vs 邻接矩阵，同一布局 |
| 52 | Interactive network chart with R | `plot_52` | FR | T3 | `out/052-network-interactive-first-frame.*` | 只画静态首帧，交互不在范围 |

### 为什么整组走 T3

位置本身不能与源站逐点对齐（力导向 / 应力解不唯一），T2 需要
`r-igraph` / `r-ggraph` 的 `expected.png` 按 2% / 1% 对拍；`refs-ext-layout` 的
8 个 environment 已随 SIL-1236 / PR #176 落地（`r-ggraph` 2.2.1 在
`refs-ext-layout-ggraph`），但清单里没有 `r-igraph`、该组本轮也不取图，
R 数值腿只作 **T3 补证**。按计划 §2.1 退 **T3**：

- 几何不变量是数值断言：不重叠（中心距 ≥ 两半径和 − 1e-6）、边端点与节点
  坐标一致、同进程两次构建 IR 字节相同；`--check` 逐面板断言并打印数字，
  `tests/test_layout_network.py` 另有 54 条单测（含跨进程 sha256）；
- 节点半径与绘制尺寸同口径：示例把 `geom_point(size = s_mm)` 按面板宽度换算成
  布局单位再传给 `node_radius`，所以「布局说不重叠」与「画出来不重叠」一致；
- 这 7 例不是 `docs/cases/*/plot.py`，不新增 case 基线，`snapshots:check`
  仍是 311/311；视觉签收看 `out/*.svg|png`；
- 边穿点是**软断言**（行 46 的 layered 有 2 条跨层长边压过同列节点），
  只打印不判红；将来若要补 T2 的 PNG 2% / 1%，需先为 `r-igraph` 单立 solve-group。

### 复现

```bash
pixi run examples:sil1209:network          # 逐例写 out/<行号>-<slug>.{svg,png}
pixi run examples:sil1209:network -- --only 46
pixi run examples:sil1209:network:check    # IR ≤ 512 KiB + 不重叠 + 两种输入一致
pixi run bench:layout-network              # 10k/50k FR ≤ 1.5 s（3 次取最好）
```

性能实测（本机）：FR 10k 节点 / 50k 边 1.10 s；circle 10k 81 ms；layered
10k/50k 349 ms。门槛与实测同 `docs/notes/layout.md` §11.5。

## B3-SIGNIF · 显著性标注（2 例，SIL-1230）

代码 `examples/sil1209/signif.py`；`plot_10()` / `plot_84()` 只画标注，p 值与检验
由调用方给。括号走 `ggcore.geom.signif.annotate_signif()`：一对比 = 3 段现有
`segment`（左竖 / 横 / 右竖）+ 1 个现有 `text`，返回 `LayerGroup`，`p + 组` 按顺序
追加两层。**不新增 IR 图元、不改 ggskia 与 viewer**。

| 行 | 原例 | 函数 | 档 | 产物 | 文案（调用方映射） |
| ---: | --- | --- | :---: | --- | --- |
| 10 | Violin plot with ggstatsplot | `plot_10` | T1 | `out/010-signif-violin.*` | `***` / `*` / `ns` |
| 84 | Add statistical details to charts with ggstatsplot | `plot_84` | T1 | `out/084-signif-bar.*` | `***` / `**` / `p = 0.041` |

行 10 是三组小提琴 + 箱线 + 固定偏移的散点（不用随机抖动，两次构建逐字节相同），
三对比较分别架在 9.9 / 9.9 / 10.8；行 84 是三根柱 + 误差棒，两对同级比较 + 一对
跨级比较，最后一对故意用 `p = 0.041` 而不是星号，证明**符号映射在内核之外**。

### T1 口径：参考是核心 `geom_segment` + `annotate()`

规模更大的 ggstatsplot 参考不在本轮范围（计划 §6.9），所以 T1 的「上游」写成同一
张图用核心图元手搓：`annotate("segment", x=[x1, x1, x2], y=[y, top, top], …)`
+ `annotate("text", x=(x1+x2)/2, y=top, label=…)`。`tests/test_geom_signif.py`
用同一份 `signif_segments()` 生成参考，断言两路 **SVG 逐字节相等**、**IR 逐字节
相等**（含 3 个括号的图层顺序）。

`annotate_signif()` 的三处刻意收窄：

1. `p` 只校验 0..1 并记进 `LayerGroup.meta`；换 `p` 不换 `label` 时图逐字节不变
   （测试 `test_p_is_recorded_but_does_not_change_the_drawing`）；
2. 符号映射由调用方给：`*` / `**` / `***` / `ns` / `p = …` 都在示例里，
   内核没有阈值表、没有统计检验依赖（`gate:imports` 仍是 numpy-only）；
3. 坐标全在数据空间（`y` = 括号下端、`height` = 竖直段高、`text_offset` = 文字
   额外偏移）；不提供 npc，避免跨图复用时和数据的 expand 脱钩。

### 实测（`pixi run examples:sil1209:signif:check`）

端点偏差的算法：`build_plot()` 拿 `panel_params.x_range` / `y_range`，
`plot_layout()` 拿面板盒（cm），把数据坐标按**面板局部** pt 投出来（IR 原语挂在
`panel-1` 视口里，坐标不含页边距），再与 IR `segments` 缓冲逐分量比。

| 行 | 括号对数 | 最大端点偏差 | IR | sha256 前 12 位 |
| ---: | ---: | ---: | ---: | --- |
| 10 | 3 | 1.0e−5 pt | 30,587 B | `bb1078c9a327` |
| 84 | 3 | 4.0e−6 pt | 5,110 B | `afe25525a9d8` |

门槛 0.1 pt（计划 §6.9），实测最大 1.0e−5 pt（float32 量化），差 4 个数量级。
两例同进程两次构建 `sha256` 一致，单图 IR 均远低于 512 KiB。

### 与 ggsignif / ggstatsplot 的已知差异

- 不做检验、不做多重比较、不自动算 `y_position`（括号高度/位置由调用方在数据
  空间给）；也没有 `step_increase` 的自动叠放——多对比较的纵向排布写在示例里。
- 文本不做碰撞避让；标签重叠时应叠用 B3-LABEL-AVOID 的 `repel_labels()`，
  本组两例的括号间距已够。
- 括号只有「左竖 + 横 + 右竖」三段形态，没有 ggsignif 的 `tip_length = 0`
  单横线形态；需要单横线时直接用 `annotate("segment")`。

### 复现

```bash
pixi run examples:sil1209:signif            # 逐例写 out/<行号>-<slug>.{svg,png}
pixi run examples:sil1209:signif:check      # 端点 ≤0.1 pt / 文案 / IR 预算 / 确定性
pixi run test tests/test_geom_signif.py
pixi run gate:imports                      # 内核仍只依赖 numpy
```

## B3-SCALES · 多色阶 new_scale（1 例，SIL-1232）

代码 `examples/sil1209/new_scale.py`；行 20 `Lineplot and Stacked area chart`。
原例用 ggnewscale 在一张图上叠两套色阶，这里用同一个几何（`geom_area()` +
`geom_line()`），两套标度由 `new_scale_colour()` 分开：

```python
p = (
    ggplot(df, aes(x="x"))
    + geom_area(aes(y="value", fill="series", group="series"), position="stack", colour="white")
    + scale_fill_brewer(palette="Set2")
    + new_scale_colour()  # 之后的 colour 另起一套
    + geom_line(aes(y="temp", colour="temp", group="series"))
    + scale_colour_gradient(low="#2C7BB6", high="#D7191C")
)
```

| 行 | 原例 | 函数 | 档 | 产物 |
| ---: | --- | --- | --- | --- |
| 20 | Lineplot and Stacked area chart | `plot_20` | T3 | `out/020-new-scale.{svg,png}` |

**T3 口径（不是 T2）**：仓库的 `refs` 环境里没有可用的 ggnewscale 参考链——
实测 conda-forge 的 ggnewscale 0.5.2 与钉住的 ggplot2 4.0.3 组合会把 `group`
映射打散（面积图变成 36 个组、图例变成 36 个键，参考图不可信），而新增
`refs-ext-*` 环境不在本任务的落点里。所以本组按计划 §2.1 退 T3：

- `--check` 断言两套标度（fill 离散 3 水平 / colour@1 连续梯度）各自训练、
  两张图例（`Series` / `Temperature (°C)`）都在 IR 里、单图 IR ≤512 KiB、
  同进程两次构建 `sha256` 一致（实测 IR 53,429 B）；
- 双渲染器门槛**不能**指望全量 `viewer:parity`：549 例矩阵里没有行 20，
  parity 根本不渲染这张图。SIL-1240 补了 `pixi run examples:sil1209:newscale:dual`
  （`examples:sil1209:b3-dual -- --row 20`）：图级差 **0.000%** / 均值差
  **0.016%**（涂色 270:270），过与 `viewer:parity` 同源的四条判据；
- 零位移：不调用 `new_scale_*()` 的既有 549 例矩阵与 311 份上游快照逐字节不变，见 PR 里的
  `pixi run snapshots:check` 全量输出。参考图产线留给后续 `refs-ext-newscale`
  任务（与 SIL-1236 的 `refs-ext-layout` 同一套做法）。

## B3-GEOM · 图案填充 + 雷达图（4 例，SIL-1234）

代码 `examples/sil1209/geom_1234.py`；每例一个 `plot_<行号>()`。图案走
`ggcore.fills` 的 `TilePattern`（不新增 IR 类型、不改两个渲染器）；雷达只画
顶点 / 轴 / 网格 / 多边形。

| 行 | 原例（来源） | 函数 | 组件 | 档 | 产物 |
| ---: | --- | --- | --- | --- | --- |
| 23 | Area chart with gradient（R Graph Gallery） | `plot_23` | `geom_area_pattern(pattern="gradient")` | T2 | `out/023-area-gradient.*` |
| 111 | Black and white barchart with textures（R Graph Gallery） | `plot_111` | `geom_bar_pattern`（stripe / crosshatch / circle） | T3（T2 未通过，见下） | `out/111-bar-textures.*` |
| 118 | Radar chart with ggradar（R Graph Gallery） | `plot_118` | `geom_radar`（3 组 × 4 轴） | T3（T2 N/A） | `out/118-radar-ggradar.*` |
| 133 | radar chart（SRplot） | `plot_133` | `geom_radar`（3 组 × 6 轴，填充面积） | T3（T2 N/A） | `out/133-radar-srplot.*` |

### 档位：图案 23 是 T2，图案 111 与雷达是 T3

SIL-1240 建了 `refs-ext-geom` feature，`r-ggpattern` / `r-circlize` 各自一个
independent solve-group（`refs-ext-geom-ggpattern` / `refs-ext-geom-circlize`），
不阻塞其它组件：

- **行 23 图案 = T2**：R `ggpattern 1.3.1` 的同图参考（同数据、同参数、同
  4×4 in、两侧同一个 resvg 光栅器；标题 / 轴文字叶子两侧都 `element_blank()`，
  只比图案与面板），实测图级 **1.052%** / 均值 **0.298%**（门槛 2% / 1%）✅。
  参考产线 `pixi run -e refs-ext-geom-ggpattern refs:ext-geom:pattern`，
  比对 `pixi run examples:sil1209:b3-refs:check`。
- **行 111 图案 = T3 补证**：参考图能出，但 `pattern_spacing` 的单位不同源
  （ggpattern 是 cm / npc，`TilePattern` 是 tile 相对间距），实测图级
  **26.424%** / 均值 **14.886%**，不构成 T2；按计划 §2.1 记 T3，几何断言与
  dual 数字（`examples:sil1234:dual`）仍然有效。这是有意记录的不通过数字，
  不靠改阈值抹平。
- **行 118 / 133 雷达 = T2 N/A**：`r-ggradar` 在 conda-forge / bioconda 都是
  0 条（`pixi search`），CRAN 的 `packages/ggradar/index.html` 与 Archive 目录
  都是 404（只有 GitHub）；按 §2.1 记 N/A，几何由 `examples:sil1234:check`
  的角度 / 顶点断言守。检索证据在
  `examples/sil1209/refs/manifest-b3.json` 的 `na` 段。

整组仍保留 T3 的兜底：几何不变量 + 双渲染器门槛 + 源站截图人工签收。

### 几何实测（`pixi run examples:sil1234:check`）

| 行 | IR | 条目 |
| ---: | ---: | --- |
| 23 | 4 848 B | gradient 起点 `white` / 终点 `red`，自下而上 |
| 111 | 26 239 B | 5 个柱节点都吃到 `TilePattern`；tile 尺寸 / 原点 / 内容 bbox 偏差 ≤ 0.1 pt |
| 118 | 9 962 B | 角度误差 0.000000°（门槛 0.05°），顶点误差 0.000019 pt（门槛 0.1 pt） |
| 133 | 12 622 B | 角度误差 0.000013°，顶点误差 0.000013 pt |

4 例单图 IR 都 ≤ 512 KiB；同进程两次构建 sha256 一致。**tile = 层 bbox
（断言相等）**（与 SIL-833 的 `pattern()` 口径一致），内容首节点是铺满 bbox 的
底色矩形；条纹 / 圆点 / 方阵都裁在 bbox 内。

### 双渲染器实测（`pixi run examples:sil1234:dual`）

同一份 IR → skia SVG → resvg（72 dpi）与查看器 DOM SVG → Chromium，288×288 px：

| 行 | 图级像素差 | 墨迹对称差 | 最佳整数平移后 | 平移量 | bbox 偏移 | 重心偏移 |
| ---: | ---: | ---: | ---: | :---: | ---: | ---: |
| 23 | 1.1334% | 1.1188% | 0.9163% | (0, −1) | 4 pt | 0.260 pt |
| 111 | 2.7230% | 2.2871% | 1.9109% | (0, −1) | 4 pt | 2.282 pt |
| 118 | 1.5185% | 1.2406% | 0.9995% | (+1, −1) | 4 pt | 0.688 pt |
| 133 | 0.7937% | 0.5076% | 0.3870% | (+1, −1) | 4 pt | 0.344 pt |

这组数字对运行环境敏感（Chromium 构建、系统字体、resvg 版本），量级稳定但
小数位不可逐位复现，复跑以 `examples:sil1234:dual` 的实际输出为准。审计复跑
（2026-12-14，chromium-headless-shell 156.0.8078.4）四例墨迹差
0.8234% / 1.6975% / 0.8138% / 0.3074%，最佳整数平移后
0.5606% / 1.2948% / 0.5654% / 0.2038%，同样是「文字 + 图案相位」量级。

行 23 / 118 / 133 的残差集中在标题文字（skia 轮廓 vs Chromium 字体基线）与
抗锯齿；行 111 的 2.29% 主要是**图案相位差**：`docs/notes/ir.md` §6.1 记录的
resvg / Chromium `<pattern>` 整数像素步进，在 ±1 px 平移后降到 1.91%。按
SIL-1234 的约束**不为对齐改渲染器**，只把这条差异记在这里并在 dual 脚本里用
「最佳整数平移」量化。

### 与 ggpattern 的有意差异

1. `pattern = "gradient"` 不落 `TilePattern`：IR 的 `pattern.content` 只收纯色
   （`ir/nodes.py` 的 `TilePattern` 校验），R 的 gradient 图案在网格里是
   「pattern 内容塞一层 linearGradient」，本仓库没有这条嵌套。语义等价映射成
   `LinearGradient`（从下到上 `pattern_fill` → `pattern_fill2`），裁剪面相同。
2. 图例 key 仍是纯色块（`draw_key_polygon`），雷达 key 画一个迷你菱形雷达；
   图例只能表达「哪一组」，不能表达纹理 / 轴标签。
3. `pattern_spacing` 的 snpc 分母是**整层 bbox 的短边**（R 是每个 grob 的 bbox）；
   一层一个 bbox 是 `TilePattern` 的既有口径（SIL-833）。
4. 雷达不画多轴文字（变量名、0% / 50% / 100% 标注）：按任务边界留给 B3-RICH
   （SIL-1229）；需要时用 `geom_text()` 叠。

### 复现

```bash
pixi run examples:sil1209:newscale          # 写 out/020-new-scale.{svg,png}
pixi run examples:sil1209:newscale:check    # 两套标度 / 图例 / IR 预算 / 确定性
pixi run test tests/test_scales_new_scale.py
pixi run examples:sil1234                 # 逐例写 out/<行号>-<slug>.{svg,png}
pixi run examples:sil1234 -- --check      # tile / 角度 / 顶点 / IR 预算 / 确定性
pixi run examples:sil1234:dual            # T3 双渲染器 + 并排图（要 Chromium）
pytest -q tests/test_geom_pattern.py tests/test_geom_radar.py
```

源站截图人工签收：行 23 见 <https://r-graph-gallery.com/357-area-chart-with-gradient.html>，
行 111 见 <https://r-graph-gallery.com/368-black-and-white-barchart.html>，
行 118 见 <https://r-graph-gallery.com/web-radar-chart-with-R.html>，
行 133 见 SRplot「radar chart」（`plot_basic_radar_chart_plot_052_en`）。签收点：
渐变方向（白底 → 红顶）、五个柱的纹理与疏密、雷达的轴序（bill_length →
bill_depth → flipper_length → body_mass，自正上方顺时针）、网格圈数（3 圈 /
4 圈）与面积透明度。

## B3-STREAM · 河流图 geom_stream（2 例，SIL-1231）

代码 `src/ggcore/geom/stream.py`（居中堆叠 + 归一化高斯核回归的平滑基线，离散成
每条带一个 `polygon`）；示例 `examples/sil1209/geom_stream.py`。语义、参数口径与
和 `geom_area` + `position_stack` 的差别见 `docs/notes/stream.md`。

| 行 | 原例 | 函数 | 验收 |
| ---: | --- | --- | --- |
| 22 | Chris Claremont's X-Men comics exploration with streamcharts | `plot_22` | T3（几何 + 双渲染器；`r-ggstream` 解不出，理由见 stream.md §4.1） |
| 25 | Stacked line chart with inline labels | `plot_25` | T3（同上；带内标签用 `geom_text` 摆在带中心） |

### 实测（`pixi run examples:sil1231 -- --check`）

| 行 | 组数 | 网格点 | 顶点/带 | 基线采样偏差 | 单图 IR |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 22 | 8 | 256 | 512 | 0.0129 pt | 53 774 B |
| 25 | 5 | 256 | 512 | 0.0016 pt | 35 798 B |

门槛：基线采样偏差 ≤ 0.15 pt（计划 §6.10）、单图 IR ≤ 512 KiB、同进程两次构建
sha256 一致；另断言 `mirror` 对称（`top + bottom == 0`）、相邻带严格相接、无负带宽、
折线盖住整个数据范围。

双渲染器腿（`pixi run examples:sil1209:b3-dual -- --row 22 --row 25`，与
`viewer:parity` 同一份判据）实测：行 22 图级 **0.000%** / 均值 **0.010%**、
行 25 图级 **0.000%** / 均值 **0.007%**，两例都过 0.5% / 1% 门槛。

### 两例的降级说明

- 行 22 的原图用 ggstream 的 `geom_stream_label` 摆角色名；本组件没有这个 API，
  示例里不放标签（图例关掉），属**有意不同**。
- 行 25 的「inline labels」在 R 里是 `geom_text` 叠在堆叠面积上；这里同样用
  `geom_text`，位置由 `stream_bands()` 的带中心算出并夹在版心内。

```bash
pixi run examples:sil1231                  # 逐例写 .pixi/sil1231/<行号>-<slug>.svg|.png
pixi run examples:sil1231 -- --check       # 几何断言 + IR 预算 + 确定性
```

## B3-VORONOI · Voronoi 树图（1 例，SIL-1226）

代码 `examples/sil1209/layout_voronoi.py`；布局在 `src/ggcore/layout/voronoi.py`
（Bowyer–Watson Delaunay + 半平面裁剪 + 固定轮数 Lloyd），坐标契约、退化处理与
加权版差异写在 `docs/notes/layout.md` §12。行号即 SIL-1196 158 行清单的 `seq`。

| 行 | 原例 | 函数 | 数据 | 档 | 产物 |
| ---: | --- | --- | --- | --- | --- |
| 136 | Voronoi treemaps | `plot_136` | 4 类 / 20 条目，两级嵌套 | T3 | `out/136-voronoi-treemap.*` |

### 做法

- 布局返回 `LayoutResult`：叶子多边形进主表，类别多边形进
  `layers["parents"]`，标签锚点进 `layers["labels"]` / `layers["groups"]`。
  示例只接现有 `geom_polygon`（叶子填充）+ `geom_path`（类别边界）+
  `geom_text`（类别 / 条目标签），**不改 IR、不改渲染器、不新增注册名**。
- 类别标签放在父区域左上角的内缩位置，避免压在内部单元边界上；条目名用短名
  （`Ala` / `C16:0` / `ATP` …），小单元里也不会溢出。
- 行 136 的源站是 `SysbioTreemaps::voronoiTreemap` 的**加性加权** Voronoi；
  本轮按计划 §6.5 只做无权版本：单元面积近似相等，`value` 只进标签与
  `target_area` / `area_error` 对照。示例数据取在相近量级（7–15），实测最大
  面积份额差 **77.0%**，这个数字打印在 `--check` 里、**不作为验收门槛**；
  加权版留给独立任务。

### 实测（`pixi run examples:sil1209:voronoi:check`）

| 项 | 实测 | 门槛 |
| --- | ---: | ---: |
| 根面积和误差 | 2.220e−16 | ≤ 5e−3 |
| 父区域面积和误差（逐层最大） | 1.331e−15 | ≤ 5e−3 |
| 凸性最小叉积 | 0.0 | ≥ −1e−9 |
| 种子包含 | 20 / 20 | 全部 |
| 多边形面积 vs 区域表 | 0.0 | ≤ 1e−12 |
| 单图 IR | 6,101 B | ≤ 512 KiB |
| 两次构建 sha256 | 一致 | 一致 |

`tests/test_layout_voronoi.py` 共 31 条，其中退化用例 15 条（重合 6、共线 6、
单父区域 / 单种子 2、Delaunay 非法输入 1）。

### 为什么是 T3

源站是加权 Voronoi，仓库没有同口径的 R 参考包（`refs-ext-layout` 里也没有
`WeightedTreemaps`）；按计划 §2.1 退 **T3**：几何不变量 + 逐例 SVG/PNG 人工
视觉签收 + 仓库级双渲染器回归。`viewer:parity` 只枚举 `docs/cases/*` 的三文件
case，本组 1 例不是 case，不在这道门槛的逐例清单里。

### 复现

```bash
pixi run examples:sil1209:voronoi
pixi run examples:sil1209:voronoi:check
pixi run pytest -q tests/test_layout_voronoi.py
pixi run gate:imports
```

签收图（SIL-1226 附件 `136-voronoi-treemap.png`）是 **1012×1012**，按 **`dpi=300`**
重出：默认命令是 4.6 in 见方、72 dpi，只写 331×331；数据坐标与单元几何不变，
只是把页面折算成 `1012 / 300 = 3.3733 in` 后栅格成 1012×1012。复现：

```bash
PYTHONPATH=src pixi run python - <<'PY'
import sys
sys.path.insert(0, "examples/sil1209")
from layout_voronoi import plot_136
from gg4py import ggsave

ggsave(
    plot_136(),
    "examples/sil1209/out/136-voronoi-treemap.png",
    width=1012 / 300,
    height=1012 / 300,
    dpi=300,
)
PY
```


## B3-EDGE · 层次边捆绑（3 例，SIL-1223）

代码 `examples/sil1209/layout_edge.py`；布局在 `src/ggcore/layout/edge.py`，
坐标契约、默认强度依据与算法写在 `docs/notes/layout.md` §13。3 例共用同一棵树
（24 个叶 / 4 簇 / 每簇 6 个，固定 balanced linkage）与 66 条边（簇内全连接 +
簇间首叶两两相连），只改画法：

| 行 | 原例（R Graph Gallery） | 函数 | 画法 |
| ---: | --- | --- | --- |
| 37 | Introduction to Hierarchical Edge Bundling with R | `plot_37` | 树 + 单色半透明捆绑边（默认强度 0.85） |
| 38 | Customize Hierarchical Edge Bundling | `plot_38` | 按来源簇着色、按权重加粗、叶端节点圆 |
| 39 | Add labels to Hierarchical Edge Bundling | `plot_39` | 跨簇边标签：弧长锚点 + 切线角；**沿曲线排版待 `textpath`** |

### 画法与降级

- 树用 `tree_layout(..., "circular")` 的段表 + `geom_segment`；叶标签在
  `radius + 6 pt` 处按切线角旋转；边用 `geom_path(group=)`，**没有新增 geom**。
- 行 39 的标签只标 6 条跨簇边，并在弧长 20%–32% 处错开（它们都在圆心附近
  交汇，全放中点会叠成一团）。`geom_text(angle=)` 旋转的是**整段**标签，
  不是逐 glyph 沿曲线；真正的 `textpath`（B3-LABEL-AVOID，SIL-1228）已在
  main，但本组件还没接线，接的时候用 `edge_label_anchors()` 与
  `layers["controls"]` 两个接口。
- 档位 **T3**：计划 §6.2 的 T2（r-ggraph）没有同名参考图（`refs-ext-layout-ggraph`
  已随 SIL-1236 / PR #176 落地，但该组本轮不取图），R 数值腿只作 T3 补证；
  证据是数值不变量 + 3 张示例图人工签收，不降阈值。

### 实测数字

`pixi run examples:sil1209:edge:check`（4.6 × 4.2 in，66 条边 / 3082 个折线点）：

| 行 | 端点误差 | 控制点误差 | 弦高 | 最小节点圆穿透 | 单图 IR |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 37 | 9.33e-15 pt | 0 | 0.122 pt | −5.8e-15 pt | 53,298 B |
| 38 | 9.33e-15 pt | 0 | 0.122 pt | −5.8e-15 pt | 53,303 B |
| 39 | 9.33e-15 pt | 0 | 0.122 pt | −5.8e-15 pt | 54,463 B |

端点在叶端圆的半径 `120 − 3 = 117 pt` 上；门槛都是 ≤ 0.15 pt / ≤ 1e-6 pt，
单图 IR 门槛 512 KiB。`tests/test_layout_edge.py` 的 37 条单测独立复算端点、
控制点、弦高与节点圆穿透，并起两个子进程比 sha256。

### 复现

```bash
pixi run examples:sil1209:edge         # 写 out/037..039-<slug>.{svg,png}
pixi run examples:sil1209:edge:check   # 几何 + IR 预算（打印实测数字）
pixi run test -- tests/test_layout_edge.py
pixi run gate:imports
```

## B3-SANKEY · 桑基 / 冲积（6 例，SIL-1224）

代码 `src/ggcore/layout/sankey.py`（最长路径分层 + 重心排序 + 全局 ky 流量带；
口径见 `docs/notes/layout.md` §14），示例 `examples/sil1209/sankey.py`。6 例都只
输出 `ColumnTable`，用现有 `geom_polygon`（流量带）/ `geom_rect`（节点）/
`geom_text` 画，**内核零改动、不新增 geom / IR / 渲染器**。

| 行 | 原例（R Graph Gallery / SRplot） | 函数 | 布局 | 验收 |
| ---: | --- | --- | --- | --- |
| 40 | Most basic Sankey Diagram（networkD3） | `plot_40` | 3 列 / 8 节点 / 12 链路，重心排序 | T3 |
| 41 | Customize colors（networkD3） | `plot_41` | 同 40，自定义配色 | T3 |
| 42 | Energy consumption（networkD3） | `plot_42` | 4 列 / 15 节点 / 24 链路，重心排序 | T3 |
| 44 | Sankey bump chart（ggsankey + shadowtext） | `plot_44` | 5 年 × 6 队，`order="input"` 锁名次 + 八向 halo | T3 |
| 120 | Alluvial plot（SRplot，推断 ggalluvial） | `plot_120` | Titanic Class × Sex × Survived，`weight="n"` | T3 |
| 154 | sankey + dot plot（SRplot） | `plot_154` | 左冲积 + 右富集点图，`wrap_plots` 并排 | T3 |

### 实测（`pixi run examples:sil1209:sankey:check`）

| 行 | 节点 | 链路 | 单图 IR | 节点 y/高度偏差 | 端口对齐 | 带宽/计数偏差 | 交叉（输入→重心） |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 40 | 8 | 12 | 10 979 B | 2.725e-14 pt | 6.814e-15 pt | 8.674e-19 | 6 → 6 |
| 41 | 8 | 12 | 10 984 B | 2.725e-14 pt | 6.814e-15 pt | 8.674e-19 | 6 → 6 |
| 42 | 15 | 24 | 19 109 B | 1.682e-14 pt | 0 | 0 | 30 → 18 |
| 44 | 30 | 24 | 25 532 B | 0 | 0 | 0 | 8 → 8（input） |
| 120 | 8 | 12 | 14 614 B | 0 | 0 | 5.421e-20 | 7 → 7（input） |
| 154 | 14 | 17 | 59 600 B | 0 | 0 | 0 | 23 → 23（input） |

门槛：节点 y/高度 ≤ 0.1 pt、带宽 = `value·ky`（同一个 ky，≤1e-12）、端口对齐
≤0.1 pt、单图 IR ≤ 512 KiB、场景 polygon 组 == 链路数（6 例合计 101 组）。
另外一条是 2026-12-13 复审追加的**标签可读性门禁**：30 个白色内嵌标签（40/41 各
5、42 15、120 2、154 3）的 bbox 9 个采样点必须落在「节点 ∪ 流量带」内、且不出面板
`xlim`；halo / 深色字豁免。门禁先在 `f02dc80` 上红 2 条（40/41 的 `Transport`，
越出 `xlim` 0.89 pt），修完 40/41 末列标签（外置深色字）后全绿。

`--sha` 逐例 + 合并打印：合并摘要在 `PYTHONHASHSEED=0/12345/77` 三个进程里都是
`b6f976df381473c4054cf80521db3a6d152547f8e069441d9e4b35726424bfff`；逐例摘要里
42/44/120/154 与返工前逐字节相同（`0735536a…` / `a6205d83…` / `27109990…` /
`ea44967e…`），只有 40/41 因标签外置变化。

40/41 是 K₃,₂ 全连接（每个源 → 每个载能体各一条），3 次交叉在有序二分图里不可
避免；`--check` 只断言「不增」，重心法的下降证据是夹具（2 → 0）与行 42
（30 → 18）。120/154 用 `order="input"` 保留类别顺序，交叉数不参与下降断言。

### 为什么是 T3（参考未入库）

计划 §6.3 写 T2（`r-ggalluvial`），但 `refs-ext-layout` 的 8 个 environment
（SIL-1236 / PR #176）不含它，R 数值腿只作 T3 补证。按 2026-12-13 的裁决退
**T3**，两条证据腿的现状分开写清楚：

- **几何 / 排序 / 带宽 = 已交付**：`tests/test_layout_sankey.py` 38 条单测（含
  重心夹具、并列 tie-break、端口连续居中、往返构建逐字节相同）+ `--check` 的
  逐例断言（节点 y/高度、端口对齐、带宽比例、IR 预算、场景 polygon 计数）；
- **双渲染器 + 源站截图 = 待审计复跑**：本组 6 例不是 `docs/cases/` 下的 case，
  `pixi run gate:pyodide` 只枚举 `docs/cases/*/plot.py`，**不覆盖**它们（与
  PACK / VENN 同一处境）；PR 的完成评论给出 `viewer:parity:report:check` 的
  静态结论，`--check` 另用「场景 polygon 组 == 链路数」做渲染腿冒烟。源站截图
  人工签收的入口是 `out/<行号>-<slug>.png`（渲染命令见下）。

行 44 的描边文字是八向 halo（8 个白色 `text` 垫底 + 实心字），与
`examples/sil1209/eq_anno.py` 的 `plot_113` 同一口径；**没有**给 `text` 加
stroke、没有改 IR。若视觉签收认为 halo 不够，由 leader 评估是否扩 IR。

### 复现

```bash
pixi run examples:sil1209:sankey             # 逐例写 out/<行号>-<slug>.{svg,png}
pixi run examples:sil1209:sankey -- --only 44
pixi run examples:sil1209:sankey:check       # 6 例 T3 断言 + 实测数字
pixi run examples:sil1209:sankey -- --sha    # 跨进程比 IR sha256
pixi run test tests/test_layout_sankey.py    # 38 条单测
```

## B3-THEME · 主题库子集（8 个主题，SIL-1233；行 54）

对应 SIL-1196 158 行清单的行 54「Available theme for ggplot2」。8 个主题全部
定义在 `src/ggcore/theme.py`，示例在
`examples/sil1209/theme_ggthemes.py`（`preview_plot(name)` 逐主题出图）。

| 主题 | ggcore 入口 | 上游基础 | 视觉特征 |
| --- | --- | --- | --- |
| Tufte | `theme_tufte()` | `theme_bw()` | 去边框/网格/背景，只留轴线 |
| Economist | `theme_economist()` | 局部 `theme()` | 浅蓝底 + 白面板 + 上置图例 |
| FiveThirtyEight | `theme_fivethirtyeight()` | `theme_foundation()` | 浅灰底 + 灰色横向网格 |
| WSJ | `theme_wsj()` | `theme_foundation()` | 米色底 + 点线网格 + 粗体轴文字 |
| Solarized | `theme_solarized()` | `theme_bw()` | Solarized 浅色（`light=False` 深色） |
| Excel | `theme_excel()` | `theme_bw()` | 灰面板 + 黑色网格 |
| Stata | `theme_stata()` | `theme_foundation()` | 只复刻 `s2color` 默认 scheme |
| Highcharts | `theme_hc()` | 局部 `theme()` | 白底 + 只留横向网格 |

示例只展示「颜色 / 线宽 / 网格 / 字号」这一子集：上游主题点名的 serif / mono
字体仓库不打包，字形不承诺与 R 一致（详见 `docs/notes/theme.md`
「回退与跳过项」）。图注里也写明了这一点。

### 复跑

```
pixi run -e refs-ext-theme refs:theme:png   # 重生成 8 张 R 参考图（svglite → resvg）
pixi run examples:sil1209:theme             # 8 张 out/<name>.{svg,png}
pixi run examples:sil1209:theme -- --parity # 打印 T2 数字
pixi run examples:sil1209:theme:check       # IR ≤ 512 KiB + 两次构建 sha256 一致
```

### T2 实测（2% / 1% 原阈值）

字体是 issue 明确允许跳过的项，参考图与实测图都把文本叶子 blank 掉：PNG 比的是
主题的「背景 / 面板 / 网格 / 轴线 / 边距」，字号与颜色由
`tests/test_theme_r_parity.py` 的 146×8 个元素逐项对拍。

| 主题 | 图级差 | 均值差 | 判定 |
| --- | ---: | ---: | --- |
| `tufte` | 0.1929% | 0.0126% | PASS |
| `economist` | 0.2025% | 0.0142% | PASS |
| `fivethirtyeight` | 0.1487% | 0.0042% | PASS |
| `wsj` | 0.3537% | 0.0340% | PASS |
| `solarized` | 0.2098% | 0.0099% | PASS |
| `excel` | 0.1768% | 0.0125% | PASS |
| `stata` | 0.2154% | 0.0168% | PASS |
| `hc` | 0.1921% | 0.0125% | PASS |

参数表：8 个主题各 146 个元素，`tests/test_theme_r_parity.py` 全部通过
（含 21 个原有夹具键，数值不变）。既有 `theme_grey` / `bw` / `minimal` /
`void` 等 9 套主题的解析值由 `tests/test_theme_legacy_frozen.py` 的 sha256
冻结（`main@1a13fa3`），纯增量。

### 为什么参考图不进 `docs/cases/`

这 8 张是**主题**的 T2 参考图，不是新的图形 case：同一份数据/geom 只是换主题，
进 `docs/cases/` 会让矩阵与快照清单无谓增长。参考图与 SVG 都落在
`tests/fixtures/theme_png/`，由 `tests/test_theme_png_parity.py` 使用。

## B3-CHORD · 环状 / 弦图（10 例，SIL-1222）

计划 §6.1、行 27–36。代码 `src/ggcore/layout/chord.py`（纯 numpy：圆周分弧 +
间隙 + 排序 + 三次 Bézier ribbon），示例 `examples/sil1209/layout_chord.py`。
10 例是同一套「分弧 + 轨道 + 连线」的定制，所以是**一个 API + 10 个示例**：
`chord_layout()` 管矩阵 / 边表 → 弦图，`circular_layout()` 管通用环状轨道，
`circular_points()` / `circular_rect()` / `circular_axis()` / `link_ribbons()`
把数据列接到轨道与手动连线上。不改 IR / 渲染器、不新增 geom。

| 行 | 原例（R Graph Gallery） | 函数 | 画法 | 档 |
| ---: | --- | --- | --- | --- |
| 27 | Advanced chord diagram（migration，页面 122） | `plot_27` | 移民矩阵；严格 `> 60%` 分位裁到 14 条、按流量大小绘制、扇区白条 + 刻度 | T3 |
| 28 | Advanced chord diagram（adjacency，页面 123） | `plot_28` | 20×5 矩阵、25 扇区、半透明 ribbon | T3 |
| 29 | Introduction to the circlize package（224） | `plot_29` | 8 扇区圆环散点 + 刻度 | T3 |
| 30 | Circular chart customization（225） | `plot_30` | 加高轨道、浅紫背景、外置刻度 + 次刻度 | T3 |
| 31 | Available circular chart types（226） | `plot_31` | 2×2：散点 / 折线 / 竖线 / 直方图 | T3 |
| 32 | Circular chart with several tracks（227） | `plot_32` | 3 条轨道（散点 / 大点 / 竖线），只首轨带刻度 | T3 |
| 33 | Introduction to chord diagram（228） | `plot_33` | 8 扇区 + 三条手动 `circos.link()`（点→点、点→区、区→区） | T3 |
| 34 | Display several chord diagrams（229） | `plot_34` | 3×3 九宫格，每格一个 8×8 弦图 | T3 |
| 35 | Draw part of the circular chart only（230） | `plot_35` | 4 扇区、裁到第一象限，只显示扇区 a 的竖线与刻度 | T3 |
| 36 | Interactive chord diagram（chorddiag） | `plot_36` | 4×4 发色矩阵的**静态首帧**；交互不在本轮 | T3 |

### 实测（`pixi run examples:sil1209:chord:check`）

| 行 | 扇区 | 连线 | 总弧长 | ribbon 偏差 | 单图 IR |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 27 | 6 | 14 | 336.0° | 0.0721 pt | 76.0 KiB |
| 28 | 25 | 100 | 335.0° | 0.0688 pt | 127.5 KiB |
| 29 | 8 | — | 352.0° | — | 33.7 KiB |
| 30 | 8 | — | 352.0° | — | 35.1 KiB |
| 31 | 8 | — | 352.0° | — | 154.5 KiB（4 面板之和） |
| 32 | 8 | — | 352.0° | — | 87.4 KiB |
| 33 | 8 | 3 | 352.0° | — | 22.1 KiB |
| 34 | 8 | 152 | 344.0° | 0.0692 pt | 377.1 KiB（9 面板之和） |
| 35 | 4 | — | 360.0° | — | 7.7 KiB |
| 36 | 4 | 16 | 352.0° | 0.0741 pt | 41.6 KiB |

门槛：扇区起止角由公式直接算（0.05° 是构造性的）；ribbon 边界与理想 Bézier
偏差 ≤ 0.15 pt；标签锚点半径 ≥ 外圈 + `label_pad`；行 27 的 `links == 14`
是硬断言（R 的 `m > quantile(m, 0.6)` 是严格大于，示例用
`np.nextafter(q, inf)` 抬阈值，不改 API 的 `≥` 语义）；单图 IR ≤ 512 KiB。

### T2：circlize 扇区角 / 流量宽（SIL-1240 接上）

计划 §6.1 的 T2 是 `r-circlize`，只比「扇区起止角与流量宽度」。SIL-1240 建了
`refs-ext-geom-circlize`（`r-circlize 0.4.18` + `ggplot2 4.0.3`），
`tools/refs/layout_chord_ref.R` 用全矩阵跑 `chordDiagram()`，导出扇区角与每条
流量的角宽。实测（`pixi run examples:sil1209:b3-refs:check`）：

| 行 | 扇区 | 流量 | 扇区角 max\|Δ\| | 流量宽 max\|Δ\| | 结论 |
| ---: | ---: | ---: | ---: | ---: | --- |
| 27 | 6 | 14 | 0.000° | 0.000° | ✅ T2 |
| 28 | 25 | 100 | 0.000° | 0.000° | ✅ T2 |
| 34 | 72（9 面板） | 152 | 0.000°（比角跨度） | 0.000° | ✅ T2 |
| 36 | 4 | 16 | 0.000° | 0.000° | ✅ T2 |

门槛 0.05°。三处参考口径差异（行 28 的 `big.gap` / 全局旋转、行 34 的零行和
扇区顺序、行 27 的 reduce）写在 `docs/notes/layout.md` §15.3，不靠改阈值抹平。
ribbon 形状仍按 T3：dual（`examples:sil1209:chord:dual`）四例图级 **0.000%**、
均值 **0.002% / 0.004% / 0.002% / 0.002%**，过 0.5% / 1% 门槛。

**证据腿归口**：从 SIL-1236 转到这里——`refs-ext-geom` + `b3-refs` + `b3-dual`
都在本任务交付，不再只靠一句话挂着。

### 复现

```bash
pixi run examples:sil1209:chord                 # 10 例 → out/<行号>-<slug>.svg|png
pixi run examples:sil1209:chord:check           # 分弧 / ribbon / 标签 / IR
pixi run test -- tests/test_layout_chord.py     # 28 条单测
pixi run examples:sil1209:chord -- --emit-data .pixi/sil1209-data
```

行 31 / 34 是 `wrap_plots()` 的组合图，IR 预算按面板求和（`Patchwork` 不走
`build_scene()`）；出图仍是整张组合图。

## B2-VENN · 集合交集布局（5 例，SIL-1215）

代码 `examples/sil1209/layout_venn.py`；布局在 `src/ggcore/layout/venn.py`，坐标契约与算法
写在 [`layout.md`](layout.md) §5。5 例都只用布局表 + 现有 `geom_polygon` / `geom_rect` /
`geom_point` / `geom_segment` / `geom_text` 画，内核零改动：

| 行 | 原例（R Graph Gallery / SRplot） | 函数 | 图形 |
| ---: | --- | --- | --- |
| 106 | UpSet plot（4 集合） | `plot_106` | 13 个非空交集的 UpSet 柱 + 点阵 |
| 119 | UpSet plot（7 集合，> 6 组） | `plot_119` | 同上，7 集合 / 17 个交集 |
| 126 | Venn diagram（3 集合比例圆） | `plot_126` | 3 圆解析解，面积 ∝ 计数 |
| 129 | Flower plot（8 样本 + core） | `plot_129` | 8 花瓣 + 中心圆 |
| 147 | ChowRuskey venn diagram（4 集合） | `plot_147` | 15 个矩形区域按位递归切分 |

- 档位 **T3**（T2 像素参考不可比：UpSetR 柱位 / VennDiagram Euler 近似 / plotrix 不在清单 /
  Chow-Ruskey 无 R 包），断言是计数 / 面积 / 确定性，详见 `layout.md` §5.8。
- 输入集合是固定夹具（`_sets_from_regions()`），`pixi run examples:sil1209:venn:check` 与
  `tests/test_layout_venn.py` 逐位核对区域计数与面积。

## B2-PAIRS · n×n 散点矩阵（1 例，SIL-1219；行 5）

代码 `examples/sil1209/layout_pairs.py`；布局在 `src/ggcore/layout/pairs.py`，口径见
[`layout.md`](layout.md) §7。上游是 `Correlogram with the car package`：6 个数值变量
（mpg / disp / hp / drat / wt / qsec）铺 6×6 矩阵，对角线标变量名，行列共享范围。

- 只做组合接线：格子几何 / 共享范围来自 `pairs_layout()` / `pairs_ranges()`，拼接复用
  `wrap_plots()` / `plot_layout()` / `align_scales()`；不新增内核 API。
- 有意降级：对角线用变量名（等价 `scatterplotMatrix(diagonal = FALSE)`），不画 car 默认的
  对角线密度与 smooth/ellipse 回归线——那些会破坏「同行/同列共享范围」契约。
- 档位 **T3**：`ggpairs()` 的默认语义与 car 口径不是同一张图，无共同像素基准；断言是 36 格
  边界（宽高最大偏差 0.000e+00 pt）、行列共享范围、标注放得下（`examples:sil1209:pairs:check`）。

## B3-IMAGE · 图片背景 + 数据图层（1 例，SIL-1214；行 6）

代码 `examples/sil1209/image_bg.py`；图片入口 `ggio.image.read_image()`（只认容器头，不解像素），
`geom_image()` / `annotation_raster()` 把 `bg.png`（16×12，由 `make_bg.py` 生成）铺到数据坐标的
`0..4 × 0..3` 矩形上，再叠 `geom_line()` + `geom_point()`。图片范围参与标度训练，所以自带坐标
范围。设计稿见 `docs/notes/upstream-map.md` 的 `ggcore.geom.image` 行与
`docs/cases/sil1209-image-bg/` 三文件 case。

## B3-COORD-BREAK · 单面板断轴（1 例，行 152）

代码 `examples/sil1209/coord_break.py`；`coord_break(y=[(lo, hi)])` 是 opt-in 能力：把 y 轴的
一段区间挖掉、压成两段等高的面板，断口在 y 轴外沿画平行斜线，刻度与网格线在断口内自动消失。
示例是 6 组柱子的低/高两个量级（断口 `(300, 900)`）。不写 `coord_break()` 的图完全走
`coord_cartesian()` 原路径。产物：`out/coord-break.{svg,png}`。
