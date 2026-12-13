# B2 33 例双渲染器对拍（SIL-1236）

<!-- 生成物：`pixi run examples:parity`。判据与 `viewer:parity` 同源
     （`tools/viewer/parity.py` 的 `run_scene()`）：涂色集合相等、墨迹包围盒
     四边 ≤ 1 pt / 重心 ≤ 1 pt、墨迹对称差 ≤ 0.5% / 均值 ≤ 1%。数字不要手改。 -->

- 生成时间：`2026-12-13T21:03:50Z`
- 命令：`pixi run examples:parity`
- 清单：33 例（VENN 5 / TREE 6 / TREEMAP 4 / PACK 8 / PAIRS 1 / HEATMAP 1 / GEOM 8）

| 行 | 组件 | 示例 | 档位 | 图级 | 均值 | 包围盒 | 重心 | 涂色 | 结论 |
| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| 106 | venn | `layout-upset-4sets` | T3 | 0.000% | 0.039% | 0.00 pt | 0.08 pt | 7:7 | ✅ pass |
| 119 | venn | `layout-upset-7sets` | T3 | 0.000% | 0.046% | 0.00 pt | 0.08 pt | 7:7 | ✅ pass |
| 126 | venn | `layout-venn-3sets` | T3 | 0.000% | 0.001% | 0.00 pt | 0.00 pt | 6:6 | ✅ pass |
| 129 | venn | `layout-flower` | T3 | 0.000% | 0.002% | 0.00 pt | 0.01 pt | 12:12 | ✅ pass |
| 147 | venn | `layout-chow-ruskey` | T3 | 0.000% | 0.004% | 0.00 pt | 0.00 pt | 20:20 | ✅ pass |
| 96 | tree | `sil1209-tree-rect` | T3 | 0.000% | 0.017% | 0.00 pt | 0.12 pt | 6:6 | ✅ pass |
| 97 | tree | `sil1209-tree-branches` | T3 | 0.000% | 0.017% | 0.00 pt | 0.08 pt | 6:6 | ✅ pass |
| 98 | tree | `sil1209-tree-interactive-first-frame` | T3 | 0.000% | 0.003% | 0.00 pt | 0.05 pt | 7:7 | ✅ pass |
| 99 | tree | `sil1209-tree-circular` | T3 | 0.000% | 0.001% | 0.00 pt | 0.02 pt | 6:6 | ✅ pass |
| 100 | tree | `sil1209-tree-diagonal` | T3 | 0.000% | 0.006% | 0.00 pt | 0.05 pt | 6:6 | ✅ pass |
| 121 | tree | `sil1209-tree-srplot-strip` | T3 | 0.000% | 0.001% | 0.00 pt | 0.00 pt | 6:6 | ✅ pass |
| 101 | treemap | `treemap-basic` | T3 | 0.000% | 0.001% | 0.00 pt | 0.00 pt | 6:6 | ✅ pass |
| 102 | treemap | `treemap-subgroups` | T3 | 0.000% | 0.000% | 0.00 pt | 0.00 pt | 7:7 | ✅ pass |
| 103 | treemap | `treemap-custom` | T3 | 0.000% | 0.001% | 0.00 pt | 0.00 pt | 8:8 | ✅ pass |
| 134 | treemap | `treemap-srplot` | T3 | 0.000% | 0.000% | 0.00 pt | 0.00 pt | 6:6 | ✅ pass |
| 88 | pack | `pack-basic-one-level` | T3 | 0.000% | 0.002% | 0.00 pt | 0.00 pt | 3:3 | ✅ pass |
| 89 | pack | `pack-custom-flat` | T3 | 0.000% | 0.001% | 0.00 pt | 0.00 pt | 6:6 | ✅ pass |
| 90 | pack | `pack-custom-flat-twins` | T3 | 0.000% | 0.001% | 0.00 pt | 0.00 pt | 6:6 | ✅ pass |
| 91 | pack | `pack-hierarchy` | T3 | 0.000% | 0.001% | 0.00 pt | 0.00 pt | 8:8 | ✅ pass |
| 92 | pack | `pack-custom-hierarchy` | T3 | 0.000% | 0.002% | 0.00 pt | 0.00 pt | 7:7 | ✅ pass |
| 93 | pack | `pack-hidden-first-level` | T3 | 0.000% | 0.001% | 0.00 pt | 0.00 pt | 5:5 | ✅ pass |
| 94 | pack | `pack-zoomable-first-frame` | T3 | 0.000% | 0.002% | 0.00 pt | 0.00 pt | 5:5 | ✅ pass |
| 157 | pack | `pack-srplot` | T3 | 0.000% | 0.001% | 0.00 pt | 0.00 pt | 8:8 | ✅ pass |
| 5 | pairs | `pairs` | T3 | 0.000% | 0.031% | 0.00 pt | 0.51 pt | 5:5 | ✅ pass |
| 124 | heatmap | `sil1209-heatmap-cluster` | T3 | 0.000% | 0.001% | 0.00 pt | 0.01 pt | 164:164 | ✅ pass |
| 95 | geom | `sil1221-likert` | T3 | 0.000% | 0.003% | 0.00 pt | 0.01 pt | 9:9 | ✅ pass |
| 107 | geom | `sil1221-bump-basic` | T3 | 0.000% | 0.034% | 0.00 pt | 0.01 pt | 10:10 | ✅ pass |
| 108 | geom | `sil1221-bump-custom` | T3 | 0.000% | 0.032% | 0.00 pt | 0.01 pt | 10:10 | ✅ pass |
| 109 | geom | `sil1221-bump-highlight` | T3 | 0.000% | 0.013% | 0.00 pt | 0.02 pt | 7:7 | ✅ pass |
| 122 | geom | `sil1221-circle-area` | T3 | 0.000% | 0.001% | 0.00 pt | 0.00 pt | 7:7 | ✅ pass |
| 123 | geom | `sil1221-half-circle-area` | T3 | 0.000% | 0.002% | 0.00 pt | 0.01 pt | 8:8 | ✅ pass |
| 128 | geom | `sil1221-pie-matrix` | T3 | 0.000% | 0.093% | 0.00 pt | 0.00 pt | 6:6 | ✅ pass |
| 156 | geom | `sil1221-pie-types` | T3 | 0.000% | 0.040% | 0.00 pt | 0.01 pt | 7:7 | ✅ pass |

档位：33 例**全部 T3**（T2 = 0）。R 参考的坐标 / 数值对拍是 T3 的补证，
不构成 T2（依据见 `docs/notes/layout.md` §8.3）；像素腿 2% / 1% 没有一例
通过，也没有放宽阈值。

## 归口（T2 / T3）

| 行 | 组件 | 档位 | 理由 |
| ---: | --- | --- | --- |
| 106 | venn | T3 | UpSetR 已解出，但柱 / 点阵由 upset() 自己摆位，与布局表不同源 |
| 119 | venn | T3 | 同上；7 集合 >6 走 UpSetR 的默认上限分支 |
| 126 | venn | T3 | VennDiagram 的圆是 Euler 近似、非面积比例，没有共同像素基准 |
| 129 | venn | T3 | 花瓣图参考实现是 plotrix，不在 refs-ext-layout 清单 |
| 147 | venn | T3 | Chow-Ruskey 没有对应 R 扩展包；面积契约由夹具守 |
| 96 | tree | T3 | dendextend 叶序 24/24 + 高度 ≤3.75e-15（T3 补证）；三种投影无共同像素基准 |
| 97 | tree | T3 | 同上；分支着色是本仓库的扩展 |
| 98 | tree | T3 | 同上；交互示例只画首帧 |
| 99 | tree | T3 | 同上；圆形投影只复用叶序 |
| 100 | tree | T3 | 同上；斜向投影在 dendextend 无同名版式 |
| 121 | tree | T3 | 同上；SRplot 版式只复用叶序 / 高度 |
| 101 | treemap | T3 | treemapify 坐标 8.88e-16（T3 补证）；参考 PNG 6.99% 未过 2% |
| 102 | treemap | T3 | 同上；坐标 5.00e-16、PNG 7.29% |
| 103 | treemap | T3 | 同上；坐标 7.22e-16、PNG 48.28%（R 侧裁切） |
| 134 | treemap | T3 | 同上；坐标 3.33e-16、PNG 6.44% |
| 88 | pack | T3 | packcircles 已解出；迭代解不唯一，位置不可逐点对齐（数值断言在 pack:check） |
| 89 | pack | T3 | 同上 |
| 90 | pack | T3 | 同上 |
| 91 | pack | T3 | 同上；层级版只比父圆包含 |
| 92 | pack | T3 | 同上 |
| 93 | pack | T3 | 同上 |
| 94 | pack | T3 | 同上；交互示例只画首帧 |
| 157 | pack | T3 | 同上 |
| 5 | pairs | T3 | ggpairs 对角密度 / 平滑语义与示例的 car 口径不同，像素不可比 |
| 124 | heatmap | T3 | pheatmap 行序 36/36（T3 补证）；grid 版面没有共同像素基准 |
| 95 | geom | T3 | r-ggstatsplot 不在 refs-ext-layout 清单 |
| 107 | geom | T3 | r-ggbump 不在 refs-ext-layout 清单 |
| 108 | geom | T3 | 同上 |
| 109 | geom | T3 | 同上 |
| 122 | geom | T3 | r-ggforce 不在 refs-ext-layout 清单 |
| 123 | geom | T3 | 同上 |
| 128 | geom | T3 | r-scatterpie 不在 refs-ext-layout 清单 |
| 156 | geom | T3 | r-tastypie 不在 refs-ext-layout 清单 |

## 机读摘要

```json
{
  "signature": "sil1209-examples-parity/1",
  "counts": {
    "pass": 33,
    "fail": 0,
    "error": 0
  },
  "tiers": {
    "T2": 0,
    "T3": 33
  },
  "cases": [
    {
      "name": "106-layout-upset-4sets",
      "component": "venn",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.000393,
      "bbox_pt": 0.0,
      "centroid_pt": 0.080753,
      "detail": ""
    },
    {
      "name": "119-layout-upset-7sets",
      "component": "venn",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.000456,
      "bbox_pt": 0.0,
      "centroid_pt": 0.084496,
      "detail": ""
    },
    {
      "name": "126-layout-venn-3sets",
      "component": "venn",
      "status": "pass",
      "pixel": 0.0,
      "mean": 1.3e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.002115,
      "detail": ""
    },
    {
      "name": "129-layout-flower",
      "component": "venn",
      "status": "pass",
      "pixel": 0.0,
      "mean": 1.6e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.008424,
      "detail": ""
    },
    {
      "name": "147-layout-chow-ruskey",
      "component": "venn",
      "status": "pass",
      "pixel": 0.0,
      "mean": 3.6e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.004869,
      "detail": ""
    },
    {
      "name": "096-sil1209-tree-rect",
      "component": "tree",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.000174,
      "bbox_pt": 0.0,
      "centroid_pt": 0.12305,
      "detail": ""
    },
    {
      "name": "097-sil1209-tree-branches",
      "component": "tree",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.000167,
      "bbox_pt": 0.0,
      "centroid_pt": 0.084484,
      "detail": ""
    },
    {
      "name": "098-sil1209-tree-interactive-first-frame",
      "component": "tree",
      "status": "pass",
      "pixel": 0.0,
      "mean": 3e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.045916,
      "detail": ""
    },
    {
      "name": "099-sil1209-tree-circular",
      "component": "tree",
      "status": "pass",
      "pixel": 0.0,
      "mean": 1.1e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.017191,
      "detail": ""
    },
    {
      "name": "100-sil1209-tree-diagonal",
      "component": "tree",
      "status": "pass",
      "pixel": 0.0,
      "mean": 6.1e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.046302,
      "detail": ""
    },
    {
      "name": "121-sil1209-tree-srplot-strip",
      "component": "tree",
      "status": "pass",
      "pixel": 0.0,
      "mean": 9e-06,
      "bbox_pt": 0.0,
      "centroid_pt": 0.002272,
      "detail": ""
    },
    {
      "name": "101-treemap-basic",
      "component": "treemap",
      "status": "pass",
      "pixel": 0.0,
      "mean": 8e-06,
      "bbox_pt": 0.0,
      "centroid_pt": 0.000655,
      "detail": ""
    },
    {
      "name": "102-treemap-subgroups",
      "component": "treemap",
      "status": "pass",
      "pixel": 0.0,
      "mean": 3e-06,
      "bbox_pt": 0.0,
      "centroid_pt": 0.000253,
      "detail": ""
    },
    {
      "name": "103-treemap-custom",
      "component": "treemap",
      "status": "pass",
      "pixel": 0.0,
      "mean": 6e-06,
      "bbox_pt": 0.0,
      "centroid_pt": 0.000427,
      "detail": ""
    },
    {
      "name": "134-treemap-srplot",
      "component": "treemap",
      "status": "pass",
      "pixel": 0.0,
      "mean": 1e-06,
      "bbox_pt": 0.0,
      "centroid_pt": 8.3e-05,
      "detail": ""
    },
    {
      "name": "088-pack-basic-one-level",
      "component": "pack",
      "status": "pass",
      "pixel": 0.0,
      "mean": 1.6e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.00078,
      "detail": ""
    },
    {
      "name": "089-pack-custom-flat",
      "component": "pack",
      "status": "pass",
      "pixel": 0.0,
      "mean": 1.2e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.000517,
      "detail": ""
    },
    {
      "name": "090-pack-custom-flat-twins",
      "component": "pack",
      "status": "pass",
      "pixel": 0.0,
      "mean": 1.2e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.000766,
      "detail": ""
    },
    {
      "name": "091-pack-hierarchy",
      "component": "pack",
      "status": "pass",
      "pixel": 0.0,
      "mean": 1.2e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.00037,
      "detail": ""
    },
    {
      "name": "092-pack-custom-hierarchy",
      "component": "pack",
      "status": "pass",
      "pixel": 0.0,
      "mean": 1.6e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 6.1e-05,
      "detail": ""
    },
    {
      "name": "093-pack-hidden-first-level",
      "component": "pack",
      "status": "pass",
      "pixel": 0.0,
      "mean": 1.4e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.000455,
      "detail": ""
    },
    {
      "name": "094-pack-zoomable-first-frame",
      "component": "pack",
      "status": "pass",
      "pixel": 0.0,
      "mean": 1.6e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.000545,
      "detail": ""
    },
    {
      "name": "157-pack-srplot",
      "component": "pack",
      "status": "pass",
      "pixel": 0.0,
      "mean": 1e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.001366,
      "detail": ""
    },
    {
      "name": "005-pairs",
      "component": "pairs",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.000309,
      "bbox_pt": 0.0,
      "centroid_pt": 0.511185,
      "detail": ""
    },
    {
      "name": "124-sil1209-heatmap-cluster",
      "component": "heatmap",
      "status": "pass",
      "pixel": 0.0,
      "mean": 1.4e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.010513,
      "detail": ""
    },
    {
      "name": "095-sil1221-likert",
      "component": "geom",
      "status": "pass",
      "pixel": 0.0,
      "mean": 3.4e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.00949,
      "detail": ""
    },
    {
      "name": "107-sil1221-bump-basic",
      "component": "geom",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.000342,
      "bbox_pt": 0.0,
      "centroid_pt": 0.006618,
      "detail": ""
    },
    {
      "name": "108-sil1221-bump-custom",
      "component": "geom",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.00032,
      "bbox_pt": 0.0,
      "centroid_pt": 0.013468,
      "detail": ""
    },
    {
      "name": "109-sil1221-bump-highlight",
      "component": "geom",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.000129,
      "bbox_pt": 0.0,
      "centroid_pt": 0.015486,
      "detail": ""
    },
    {
      "name": "122-sil1221-circle-area",
      "component": "geom",
      "status": "pass",
      "pixel": 0.0,
      "mean": 1.3e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.001645,
      "detail": ""
    },
    {
      "name": "123-sil1221-half-circle-area",
      "component": "geom",
      "status": "pass",
      "pixel": 0.0,
      "mean": 2e-05,
      "bbox_pt": 0.0,
      "centroid_pt": 0.005629,
      "detail": ""
    },
    {
      "name": "128-sil1221-pie-matrix",
      "component": "geom",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.000932,
      "bbox_pt": 0.0,
      "centroid_pt": 0.000623,
      "detail": ""
    },
    {
      "name": "156-sil1221-pie-types",
      "component": "geom",
      "status": "pass",
      "pixel": 0.0,
      "mean": 0.000402,
      "bbox_pt": 0.0,
      "centroid_pt": 0.005973,
      "detail": ""
    }
  ]
}
```
