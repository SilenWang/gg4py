# SIL-1209 §4.1 · 等价 geom 写法（12 例）

本页记录 `B1-EQ-GEOM`（SIL-1211）的 12 个示例：它们只用 ggplot2 4.0.3 已有
的核心 geom 就能画出来，因此 `ggcore` / `ggskia` / viewer 一行不改。实现与资产：

| 落点 | 内容 |
| --- | --- |
| `examples/sil1209/eq_geoms.py` | 每例一个 `plot_<行号>()`；几何列（多边形顶点、tile 中心、蜂群坐标）显式算好 |
| `examples/sil1209/gen_refs.R` | 参考图产线；R 侧只 `library(ggplot2)` + `library(svglite)` |
| `docs/cases/sil1209-eq-*` | 12 个三文件 case（`plot.py` + `expected.svg` + `meta.toml`） |
| `docs/cases/_fixtures.py` | 12 条 case 共用的纯几何函数（山脊 / 蜂群 / 华夫 / 云雨 / 半小提琴）；Pyodide 门禁会挂这个文件 |
| `pixi.toml` | `examples:sil1209`（索引图）、`examples:sil1209:check`、`examples:sil1209:data`、`examples:sil1209:refs` |

## 12 例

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

## 做法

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

## 验收与实测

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

## 蜂群两例为什么是 T3 兜底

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

## 复现

```bash
pixi run examples:sil1209                   # 重画 examples/sil1209/sil1209.png|svg（4×3 索引图）
pixi run examples:sil1209:check             # IR 预算 + 蜂群不重叠断言
pixi run examples:sil1209:data              # 导出 .pixi/sil1209-data/*.csv
pixi run gate:pyodide                       # 544 条 case 在 CPython / Pyodide 两端逐字节一致
pixi run -e refs examples:sil1209:refs      # 重画 12 张 expected.svg（需 R 4.5.3）
pixi run cases:matrix                       # 逐例渲染 + 像素对拍 + 重写 matrix.md
```
