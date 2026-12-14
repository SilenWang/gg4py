# B3 49 例双渲染器对拍（SIL-1240）

<!-- 生成物：`pixi run examples:sil1209:b3-dual`。判据与 `viewer:parity` 同源
     （`tools/viewer/parity.py` 的 `run_scene()`）：涂色集合相等、墨迹包围盒
     四边 ≤ 1 pt / 重心 ≤ 1 pt、墨迹对称差 ≤ 0.5% / 均值 ≤ 1%。数字不要手改。 -->

- 生成时间：`2026-12-13T22:29:58Z`
- 命令：`pixi run examples:sil1209:b3-dual`
- 清单：49 行（chord / edge / geom / label / network / rich / sankey / scales / signif / stream / theme / treemap / voronoi）
- 行 54 是 8 个主题预览，行级数字取最差的一份；逐主题数字见本节末。

| 行 | 组件 | 示例任务名 | 跑的命令 | 图级差 | 均值差 | 包围盒 | 涂色 | 结论 |
| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| 27 | chord | `027-chord-migration` | `pixi run examples:sil1209:b3-dual -- --row 27` | 0.000% | 0.002% | 0.00 pt | 16:16 | ✅ pass |
| 28 | chord | `028-chord-adjacency` | `pixi run examples:sil1209:b3-dual -- --row 28` | 0.000% | 0.004% | 0.00 pt | 21:21 | ✅ pass |
| 29 | chord | `029-circular-basic` | `pixi run examples:sil1209:b3-dual -- --row 29` | 0.000% | 0.285% | 0.00 pt | 4:4 | ✅ pass |
| 30 | chord | `030-circular-custom` | `pixi run examples:sil1209:b3-dual -- --row 30` | 0.000% | 0.229% | 0.00 pt | 5:5 | ✅ pass |
| 31 | chord | `031-circular-chart-types` | `pixi run examples:sil1209:b3-dual -- --row 31` | 0.000% | 0.079% | 0.00 pt | 8:8 | ✅ pass |
| 32 | chord | `032-circular-tracks` | `pixi run examples:sil1209:b3-dual -- --row 32` | 0.000% | 0.314% | 0.00 pt | 6:6 | ✅ pass |
| 33 | chord | `033-circular-links` | `pixi run examples:sil1209:b3-dual -- --row 33` | 0.000% | 0.001% | 0.00 pt | 15:15 | ✅ pass |
| 34 | chord | `034-chord-small-multiples` | `pixi run examples:sil1209:b3-dual -- --row 34` | 0.000% | 0.002% | 0.00 pt | 20:20 | ✅ pass |
| 35 | chord | `035-circular-partial` | `pixi run examples:sil1209:b3-dual -- --row 35` | 0.000% | 0.090% | 0.00 pt | 4:4 | ✅ pass |
| 36 | chord | `036-chord-interactive-frame` | `pixi run examples:sil1209:b3-dual -- --row 36` | 0.000% | 0.002% | 0.00 pt | 11:11 | ✅ pass |
| 37 | edge | `037-edge-bundle` | `pixi run examples:sil1209:b3-dual -- --row 37` | 0.000% | 0.023% | 0.00 pt | 5:5 | ✅ pass |
| 38 | edge | `038-edge-bundle-colours` | `pixi run examples:sil1209:b3-dual -- --row 38` | 0.000% | 0.004% | 0.00 pt | 8:8 | ✅ pass |
| 39 | edge | `039-edge-bundle-labels` | `pixi run examples:sil1209:b3-dual -- --row 39` | 0.000% | 0.024% | 0.00 pt | 11:11 | ✅ pass |
| 40 | sankey | `040-sankey-basic` | `pixi run examples:sil1209:b3-dual -- --row 40` | 0.000% | 0.001% | 0.00 pt | 16:16 | ✅ pass |
| 41 | sankey | `041-sankey-colours` | `pixi run examples:sil1209:b3-dual -- --row 41` | 0.000% | 0.002% | 0.00 pt | 16:16 | ✅ pass |
| 42 | sankey | `042-sankey-energy` | `pixi run examples:sil1209:b3-dual -- --row 42` | 0.000% | 0.001% | 0.00 pt | 29:29 | ✅ pass |
| 44 | sankey | `044-sankey-bump` | `pixi run examples:sil1209:b3-dual -- --row 44` | 0.000% | 0.003% | 0.00 pt | 15:15 | ✅ pass |
| 120 | sankey | `120-alluvial-titanic` | `pixi run examples:sil1209:b3-dual -- --row 120` | 0.000% | 0.001% | 0.00 pt | 17:17 | ✅ pass |
| 154 | sankey | `154-sankey-dotplot` | `pixi run examples:sil1209:b3-dual -- --row 154` | 0.000% | 0.007% | 0.00 pt | 252:252 | ✅ pass |
| 46 | network | `046-network-four-layouts` | `pixi run examples:sil1209:b3-dual -- --row 46` | 0.000% | 0.014% | 0.00 pt | 5:5 | ✅ pass |
| 47 | network | `047-network-chart-parameters` | `pixi run examples:sil1209:b3-dual -- --row 47` | 0.000% | 0.009% | 0.00 pt | 5:5 | ✅ pass |
| 48 | network | `048-network-node-link-features` | `pixi run examples:sil1209:b3-dual -- --row 48` | 0.000% | 0.010% | 0.00 pt | 5:5 | ✅ pass |
| 49 | network | `049-network-clustering` | `pixi run examples:sil1209:b3-dual -- --row 49` | 0.000% | 0.009% | 0.00 pt | 7:7 | ✅ pass |
| 50 | network | `050-network-degree-size` | `pixi run examples:sil1209:b3-dual -- --row 50` | 0.000% | 0.015% | 0.00 pt | 4:4 | ✅ pass |
| 51 | network | `051-network-any-input` | `pixi run examples:sil1209:b3-dual -- --row 51` | 0.000% | 0.010% | 0.00 pt | 5:5 | ✅ pass |
| 52 | network | `052-network-interactive-first-frame` | `pixi run examples:sil1209:b3-dual -- --row 52` | 0.000% | 0.009% | 0.00 pt | 5:5 | ✅ pass |
| 136 | voronoi | `136-voronoi-treemap` | `pixi run examples:sil1209:b3-dual -- --row 136` | 0.000% | 0.003% | 0.00 pt | 6:6 | ✅ pass |
| 104 | treemap | `104-treemap-interactive-first-frame` | `pixi run examples:sil1209:b3-dual -- --row 104` | 0.000% | 0.001% | 0.00 pt | 11:11 | ✅ pass |
| 1 | label | `001-label-textpath-trend` | `pixi run examples:sil1209:b3-dual -- --row 1` | 0.000% | 0.015% | 0.00 pt | 6:6 | ✅ pass |
| 2 | label | `002-label-repel-auto` | `pixi run examples:sil1209:b3-dual -- --row 2` | 0.000% | 0.019% | 0.00 pt | 5:5 | ✅ pass |
| 3 | label | `003-label-repel-regression` | `pixi run examples:sil1209:b3-dual -- --row 3` | 0.000% | 0.017% | 0.00 pt | 6:6 | ✅ pass |
| 7 | label | `007-label-repel-connected` | `pixi run examples:sil1209:b3-dual -- --row 7` | 0.000% | 0.013% | 0.00 pt | 6:6 | ✅ pass |
| 9 | label | `009-label-textpath-density` | `pixi run examples:sil1209:b3-dual -- --row 9` | 0.000% | 0.002% | 0.00 pt | 5:5 | ✅ pass |
| 17 | label | `017-label-repel-line-ends` | `pixi run examples:sil1209:b3-dual -- --row 17` | 0.000% | 0.019% | 0.00 pt | 8:8 | ✅ pass |
| 110 | label | `110-label-repel-parallel` | `pixi run examples:sil1209:b3-dual -- --row 110` | 0.000% | 0.017% | 0.00 pt | 17:17 | ✅ pass |
| 14 | rich | `014-rich-annotations` | `pixi run examples:sil1209:b3-dual -- --row 14` | 0.000% | 0.001% | 0.00 pt | 6:6 | ✅ pass |
| 19 | rich | `019-rich-text-sizes` | `pixi run examples:sil1209:b3-dual -- --row 19` | 0.000% | 0.021% | 0.00 pt | 7:7 | ✅ pass |
| 87 | rich | `087-rich-formatted-text` | `pixi run examples:sil1209:b3-dual -- --row 87` | 0.000% | 0.001% | 0.00 pt | 6:6 | ✅ pass |
| 105 | rich | `105-rich-treemap-labels` | `pixi run examples:sil1209:b3-dual -- --row 105` | 0.000% | 0.002% | 0.00 pt | 6:6 | ✅ pass |
| 10 | signif | `010-signif-violin` | `pixi run examples:sil1209:b3-dual -- --row 10` | 0.000% | 0.033% | 0.00 pt | 7:7 | ✅ pass |
| 84 | signif | `084-signif-bars` | `pixi run examples:sil1209:b3-dual -- --row 84` | 0.000% | 0.000% | 0.00 pt | 6:6 | ✅ pass |
| 22 | stream | `022-stream-xmen` | `pixi run examples:sil1209:b3-dual -- --row 22` | 0.000% | 0.010% | 0.00 pt | 12:12 | ✅ pass |
| 25 | stream | `025-stream-labelled` | `pixi run examples:sil1209:b3-dual -- --row 25` | 0.000% | 0.007% | 0.00 pt | 9:9 | ✅ pass |
| 20 | scales | `020-new-scale` | `pixi run examples:sil1209:b3-dual -- --row 20` | 0.000% | 0.016% | 0.00 pt | 270:270 | ✅ pass |
| 54 | theme | `054-ggthemes-eight` | `pixi run examples:sil1209:b3-dual -- --row 54` | 0.000% | 0.014% | 0.00 pt | 4:4 | ✅ pass（worst of 8: tufte: 0.000% / 0.009%; economist: 0.000% / 0.005%; fivethirtyeight: 0.000% / 0.004%; wsj: 0.000% / 0.008%; solarized: 0.000% / 0.007%; excel: 0.000% / 0.010%; stata: 0.000% / 0.014%; hc: 0.000% / 0.009%） |
| 23 | geom | `023-area-gradient` | `pixi run examples:sil1209:b3-dual -- --row 23` | 0.000% | 0.010% | 0.00 pt | 6:6 | ✅ pass |
| 111 | geom | `111-bar-textures` | `pixi run examples:sil1209:b3-dual -- --row 111` | 0.000% | 0.422% | 0.00 pt | 6:6 | ✅ pass |
| 118 | geom | `118-radar-ggradar` | `pixi run examples:sil1209:b3-dual -- --row 118` | 0.000% | 0.007% | 0.00 pt | 7:7 | ✅ pass |
| 133 | geom | `133-radar-srplot` | `pixi run examples:sil1209:b3-dual -- --row 133` | 0.000% | 0.006% | 0.00 pt | 9:9 | ✅ pass |

附：行 54 的 8 个主题逐份数字（取最差者上报）。

| 主题 | 图级差 | 均值差 | 结论 |
| --- | ---: | ---: | --- |
| `tufte` | 0.000% | 0.009% | pass |
| `economist` | 0.000% | 0.005% | pass |
| `fivethirtyeight` | 0.000% | 0.004% | pass |
| `wsj` | 0.000% | 0.008% | pass |
| `solarized` | 0.000% | 0.007% | pass |
| `excel` | 0.000% | 0.010% | pass |
| `stata` | 0.000% | 0.014% | pass |
| `hc` | 0.000% | 0.009% | pass |

## 档位与 T2 证据腿

49 行的双渲染器门槛全部按 T3 判；T2 参考（R 扩展包）的实测数字与 N/A
检索证据在 `docs/notes/sil1209-b3-evidence.md`，两处数字同源。

河流图行 22 / 25 的「源站截图人工签收」存档在 `docs/notes/stream.md` §4.3：
入口、复现命令、像素尺寸、签收人 / 日期与其他组件的签收记录同格式；本文只保留
这两行的 dual 数字（0.000% / 0.010% 与 0.000% / 0.007%），不重复签收结论。

## 机读摘要

```json
{
  "signature": "sil1209-b3-parity/1",
  "counts": {
    "pass": 49,
    "fail": 0,
    "error": 0
  },
  "rows": 49,
  "cases": [
    {
      "name": "027-chord-migration",
      "component": "chord",
      "status": "pass",
      "pixel": 0.0,
      "mean": 2.4e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.000928,
      "detail": ""
    },
    {
      "name": "028-chord-adjacency",
      "component": "chord",
      "status": "pass",
      "pixel": 0.0,
      "mean": 3.7e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.000625,
      "detail": ""
    },
    {
      "name": "029-circular-basic",
      "component": "chord",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.002853,
      "bbox_pt": 0.0,
      "centroid_pt": 0.133337,
      "detail": ""
    },
    {
      "name": "030-circular-custom",
      "component": "chord",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.002294,
      "bbox_pt": 0.0,
      "centroid_pt": 0.060154,
      "detail": ""
    },
    {
      "name": "031-circular-chart-types",
      "component": "chord",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.000789,
      "bbox_pt": 0.0,
      "centroid_pt": 0.386647,
      "detail": ""
    },
    {
      "name": "032-circular-tracks",
      "component": "chord",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.003142,
      "bbox_pt": 0.0,
      "centroid_pt": 0.030131,
      "detail": ""
    },
    {
      "name": "033-circular-links",
      "component": "chord",
      "status": "pass",
      "pixel": 0.0,
      "mean": 6e-06,
      "bbox_pt": 0.0,
      "centroid_pt": 0.000862,
      "detail": ""
    },
    {
      "name": "034-chord-small-multiples",
      "component": "chord",
      "status": "pass",
      "pixel": 0.0,
      "mean": 2.1e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.000564,
      "detail": ""
    },
    {
      "name": "035-circular-partial",
      "component": "chord",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.000901,
      "bbox_pt": 0.0,
      "centroid_pt": 0.122628,
      "detail": ""
    },
    {
      "name": "036-chord-interactive-frame",
      "component": "chord",
      "status": "pass",
      "pixel": 0.0,
      "mean": 1.6e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.001531,
      "detail": ""
    },
    {
      "name": "037-edge-bundle",
      "component": "edge",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.000234,
      "bbox_pt": 0.0,
      "centroid_pt": 0.16643,
      "detail": ""
    },
    {
      "name": "038-edge-bundle-colours",
      "component": "edge",
      "status": "pass",
      "pixel": 0.0,
      "mean": 4.3e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.00461,
      "detail": ""
    },
    {
      "name": "039-edge-bundle-labels",
      "component": "edge",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.000241,
      "bbox_pt": 0.0,
      "centroid_pt": 0.158288,
      "detail": ""
    },
    {
      "name": "040-sankey-basic",
      "component": "sankey",
      "status": "pass",
      "pixel": 0.0,
      "mean": 1.2e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.001973,
      "detail": ""
    },
    {
      "name": "041-sankey-colours",
      "component": "sankey",
      "status": "pass",
      "pixel": 0.0,
      "mean": 1.8e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.002159,
      "detail": ""
    },
    {
      "name": "042-sankey-energy",
      "component": "sankey",
      "status": "pass",
      "pixel": 0.0,
      "mean": 1.5e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.000963,
      "detail": ""
    },
    {
      "name": "044-sankey-bump",
      "component": "sankey",
      "status": "pass",
      "pixel": 0.0,
      "mean": 2.9e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.000972,
      "detail": ""
    },
    {
      "name": "120-alluvial-titanic",
      "component": "sankey",
      "status": "pass",
      "pixel": 0.0,
      "mean": 1e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.001529,
      "detail": ""
    },
    {
      "name": "154-sankey-dotplot",
      "component": "sankey",
      "status": "pass",
      "pixel": 0.0,
      "mean": 7.5e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.010555,
      "detail": ""
    },
    {
      "name": "046-network-four-layouts",
      "component": "network",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.000138,
      "bbox_pt": 0.0,
      "centroid_pt": 0.129394,
      "detail": ""
    },
    {
      "name": "047-network-chart-parameters",
      "component": "network",
      "status": "pass",
      "pixel": 0.0,
      "mean": 9.3e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.381812,
      "detail": ""
    },
    {
      "name": "048-network-node-link-features",
      "component": "network",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.000101,
      "bbox_pt": 0.0,
      "centroid_pt": 0.178611,
      "detail": ""
    },
    {
      "name": "049-network-clustering",
      "component": "network",
      "status": "pass",
      "pixel": 0.0,
      "mean": 9.1e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.246327,
      "detail": ""
    },
    {
      "name": "050-network-degree-size",
      "component": "network",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.000147,
      "bbox_pt": 0.0,
      "centroid_pt": 0.354466,
      "detail": ""
    },
    {
      "name": "051-network-any-input",
      "component": "network",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.000104,
      "bbox_pt": 0.0,
      "centroid_pt": 0.250362,
      "detail": ""
    },
    {
      "name": "052-network-interactive-first-frame",
      "component": "network",
      "status": "pass",
      "pixel": 0.0,
      "mean": 9.4e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.442444,
      "detail": ""
    },
    {
      "name": "136-voronoi-treemap",
      "component": "voronoi",
      "status": "pass",
      "pixel": 0.0,
      "mean": 2.6e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.00041,
      "detail": ""
    },
    {
      "name": "104-treemap-interactive-first-frame",
      "component": "treemap",
      "status": "pass",
      "pixel": 0.0,
      "mean": 1.1e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.000235,
      "detail": ""
    },
    {
      "name": "001-label-textpath-trend",
      "component": "label",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.000152,
      "bbox_pt": 0.0,
      "centroid_pt": 0.107617,
      "detail": ""
    },
    {
      "name": "002-label-repel-auto",
      "component": "label",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.000193,
      "bbox_pt": 0.0,
      "centroid_pt": 0.064248,
      "detail": ""
    },
    {
      "name": "003-label-repel-regression",
      "component": "label",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.000171,
      "bbox_pt": 0.0,
      "centroid_pt": 0.074221,
      "detail": ""
    },
    {
      "name": "007-label-repel-connected",
      "component": "label",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.00013,
      "bbox_pt": 0.0,
      "centroid_pt": 0.039762,
      "detail": ""
    },
    {
      "name": "009-label-textpath-density",
      "component": "label",
      "status": "pass",
      "pixel": 0.0,
      "mean": 1.6e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.022297,
      "detail": ""
    },
    {
      "name": "017-label-repel-line-ends",
      "component": "label",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.000194,
      "bbox_pt": 0.0,
      "centroid_pt": 0.154983,
      "detail": ""
    },
    {
      "name": "110-label-repel-parallel",
      "component": "label",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.000171,
      "bbox_pt": 0.0,
      "centroid_pt": 0.028322,
      "detail": ""
    },
    {
      "name": "014-rich-annotations",
      "component": "rich",
      "status": "pass",
      "pixel": 0.0,
      "mean": 7e-06,
      "bbox_pt": 0.0,
      "centroid_pt": 0.001699,
      "detail": ""
    },
    {
      "name": "019-rich-text-sizes",
      "component": "rich",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.000206,
      "bbox_pt": 0.0,
      "centroid_pt": 0.369121,
      "detail": ""
    },
    {
      "name": "087-rich-formatted-text",
      "component": "rich",
      "status": "pass",
      "pixel": 0.0,
      "mean": 6e-06,
      "bbox_pt": 0.0,
      "centroid_pt": 0.001209,
      "detail": ""
    },
    {
      "name": "105-rich-treemap-labels",
      "component": "rich",
      "status": "pass",
      "pixel": 0.0,
      "mean": 2.5e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.001878,
      "detail": ""
    },
    {
      "name": "010-signif-violin",
      "component": "signif",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.000335,
      "bbox_pt": 0.0,
      "centroid_pt": 0.043605,
      "detail": ""
    },
    {
      "name": "084-signif-bars",
      "component": "signif",
      "status": "pass",
      "pixel": 0.0,
      "mean": 4e-06,
      "bbox_pt": 0.0,
      "centroid_pt": 0.00211,
      "detail": ""
    },
    {
      "name": "022-stream-xmen",
      "component": "stream",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.0001,
      "bbox_pt": 0.0,
      "centroid_pt": 0.047521,
      "detail": ""
    },
    {
      "name": "025-stream-labelled",
      "component": "stream",
      "status": "pass",
      "pixel": 0.0,
      "mean": 6.7e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.026383,
      "detail": ""
    },
    {
      "name": "020-new-scale",
      "component": "scales",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.000162,
      "bbox_pt": 0.0,
      "centroid_pt": 0.159332,
      "detail": ""
    },
    {
      "name": "054-ggthemes-eight",
      "component": "theme",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.000137,
      "bbox_pt": 0.0,
      "centroid_pt": 0.170005,
      "detail": "worst of 8: tufte: 0.000% / 0.009%; economist: 0.000% / 0.005%; fivethirtyeight: 0.000% / 0.004%; wsj: 0.000% / 0.008%; solarized: 0.000% / 0.007%; excel: 0.000% / 0.010%; stata: 0.000% / 0.014%; hc: 0.000% / 0.009%"
    },
    {
      "name": "023-area-gradient",
      "component": "geom",
      "status": "pass",
      "pixel": 0.0,
      "mean": 9.5e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.04224,
      "detail": ""
    },
    {
      "name": "111-bar-textures",
      "component": "geom",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.004224,
      "bbox_pt": 0.0,
      "centroid_pt": 0.423284,
      "detail": ""
    },
    {
      "name": "118-radar-ggradar",
      "component": "geom",
      "status": "pass",
      "pixel": 0.0,
      "mean": 6.8e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.030821,
      "detail": ""
    },
    {
      "name": "133-radar-srplot",
      "component": "geom",
      "status": "pass",
      "pixel": 0.0,
      "mean": 5.6e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.00786,
      "detail": ""
    }
  ]
}
```
