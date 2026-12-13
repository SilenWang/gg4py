# B3 各组件的 T2 / T3 证据腿（SIL-1240）

本文是第三批（stage 3，十三件 / 49 例）收口的证据台账：每个组件的 R 参考实现
解没解出、T2 门槛过没过、N/A 的检索证据，以及 49 例双渲染器的汇总入口。
数字全部来自实跑；生成物与命令逐条对应，不手改。

| 证据包 | 入口 | 入库产物 |
| --- | --- | --- |
| 49 例双渲染器 | `pixi run examples:sil1209:b3-dual` | `docs/notes/sil1209-b3-parity.md` |
| 双渲染器静态层 | `pixi run examples:sil1209:b3-dual:check` | — |
| R 参考值 / N/A | `pixi run examples:sil1209:b3-refs` / `:check` | `examples/sil1209/refs/manifest-b3.json` |
| 行 20 SCALES dual | `pixi run examples:sil1209:newscale:dual` | — |
| 行 27/28/34/36 CHORD dual | `pixi run examples:sil1209:chord:dual` | — |

## 1. 环境解算

`refs-ext-geom` 是新的一条 R 参考产线，**每个包一个 environment + 独立
solve-group**：一个包解不出只退掉该组件的参考图，不阻塞其余组件。

| 包 | 环境 / solve-group | 解出结果 | 用途 |
| --- | --- | --- | --- |
| `r-circlize` | `refs-ext-geom-circlize` | **0.4.18**（`r45hacb3a79_1`，R 4.5.3 / ggplot2 4.0.3 / svglite 2.2.x） | 弦图扇区角 / 流量宽（行 27/28/34/36） |
| `r-ggpattern` | `refs-ext-geom-ggpattern` | **1.3.1**（`r45hc72bb7e_0`，R 4.5.3 / ggplot2 4.0.3） | 图案参考图（行 23/111） |
| `r-ggstream` | — | **解不出**：conda-forge 0 条、bioconda 0 条；CRAN 2025-11-07 已归档（Archive 只到 0.1.0 / 2021-05-06） | 河流图（行 22/25）T2 N/A |
| `r-ggradar` | — | **解不出**：conda-forge 0 条、bioconda 0 条；CRAN 的 `packages/ggradar/index.html` 与 Archive 目录都 404 | 雷达（行 118/133）T2 N/A |

解不出的两个包**不建 environment**：lock 里不能有一条永远解不出的
solve-group。检索命令与完整证据写在 `manifest-b3.json` 的 `na` 段。

## 2. CHORD（行 27 / 28 / 34 / 36）：T2 ✅

`tools/refs/layout_chord_ref.R` 在 `refs-ext-geom-circlize` 里用**全矩阵**跑
`chordDiagram()`，导出扇区起止角与每条流量的角宽；比对在
`tools/refs/b3_refs.py`。门槛：扇区角 / 流量角宽 ≤ **0.05°**（计划 §6.1）。

| 行 | 扇区 | 流量 | 扇区角 max\|Δ\| | 流量宽 max\|Δ\| | 结论 |
| ---: | ---: | ---: | ---: | ---: | --- |
| 27 | 6 | 14 | 0.000° | 0.000° | ✅ T2 |
| 28 | 25 | 100 | 0.000° | 0.000° | ✅ T2 |
| 34 | 72（9 面板） | 152 | 0.000°（比角跨度） | 0.000° | ✅ T2 |
| 36 | 4 | 16 | 0.000° | 0.000° | ✅ T2 |

参考口径的三处差异（都写进 `docs/notes/layout.md` §15.3，不是放宽阈值）：

- 行 28 是非方阵：circlize 默认 `big.gap = 10`（行组 / 列组之间）+ `small.gap = 1`，
  本实现只有均匀 `gap_degree`，所以 R 侧把两者都设成示例的 gap；circlize 还会
  给非方阵加一个全局旋转（20×5 实测 +3.25°），参考脚本把首扇区归一化回 90°。
- 行 34 的 8×8 矩阵里有「行和为 0、只有入向」的扇区，circlize 把它们挪到列组之后
  （扇区顺序不同），所以这一例比每扇区的角跨度，不比起止角。
- 行 27 的 R 页面先 `subset(m > quantile(m, 0.6))` 再画，本仓库的 `reduce` 是
  「扇区不变、丢掉的流量留空档」；只比与 reduce 无关的扇区角 / 流量宽，不比
  流量的起止位置。ribbon 形状仍走 T3 视觉签收。

ribbon / 标签的双渲染器腿：`examples:sil1209:chord:dual`，四例图级
**0.000%**、均值 **0.002% / 0.004% / 0.002% / 0.002%**，过 0.5% / 1% 门槛。

## 3. GEOM 图案（行 23 / 111）：23 是 T2，111 是 T3 补证

`tools/refs/geom_pattern_ref.R` 在 `refs-ext-geom-ggpattern` 里出同图参考
（同数据、同参数、同 4×4 in，两侧同一个 resvg；文本叶子两侧同时
`element_blank()`，只比图案 / 柱 / 面板）。门槛：图级 2% / 均值 1%。

| 行 | 图级差 | 均值差 | 尺寸 | 结论 |
| ---: | ---: | ---: | ---: | --- |
| 23 | **1.052%** | **0.298%** | 288×288 | ✅ T2 |
| 111 | **26.424%** | **14.886%** | 288×288 | ⚠️ T3 补证（T2 未通过） |

行 111 不通过的原因是**单位语义不同源**：ggpattern 的 `pattern_spacing` 是
cm / npc，`TilePattern` 的 spacing 是 tile 的相对间距，同一组数值画出来的
纹理疏密不是一个量级。这是有意的记录，不改渲染器、不放宽阈值；几何断言
（`examples:sil1234:check`）与 dual 数字（`examples:sil1234:dual`）仍然有效。

## 4. N/A 的检索证据

| 组件 | 行 | 包 | 查过的渠道 | 结论 |
| --- | ---: | --- | --- | --- |
| 河流图 | 22 / 25 | `ggstream` | conda-forge `pixi search r-ggstream` → 0 条；bioconda → 0 条；CRAN index 显示 2025-11-07 归档 | T2 N/A，退 T3（几何 + dual + 源站截图签收） |
| 雷达 | 118 / 133 | `ggradar` | conda-forge → 0 条；bioconda → 0 条；CRAN package index 与 Archive 目录都 404 | T2 永久不可得，几何由 `examples:sil1234:check` 守 |
| 多色阶 | 20 | `ggnewscale` | conda-forge 0.5.2 与 ggplot2 4.0.3 组合会把 `group` 打散（面积图 36 组）；原 docstring 写的 T2 case 从未建 | T2 N/A，签收走 dual（`examples:sil1209:newscale:dual`） |

## 5. 49 例双渲染器

49 行（stage 3 十三件的行号并集）逐例过与 `viewer:parity` 同源的判据：
涂色集合相等、墨迹包围盒 ≤1 pt / 重心 ≤1 pt、墨迹对称差 ≤0.5%、均值 ≤1%。
全量结果（每行的图级差 / 均值差 / 结论，行 54 的 8 个主题取最差）在
`docs/notes/sil1209-b3-parity.md`；本文只摘 T2 证据，两者数字同源。

复跑时注意：`b3-dual` 需要 `viewer:build` + `viewer:browsers`（Chromium），
`b3-refs` 不需要 R（R 侧产物已入库），R 参考的重生成才需要 `refs-ext-geom-*`。
