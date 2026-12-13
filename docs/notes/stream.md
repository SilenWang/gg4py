# `geom_stream()`：河流图的语义、参数与验收（SIL-1231 / 计划 §6.10）

`src/ggcore/geom/stream.py` 实现河流图（streamgraph）几何，覆盖 SIL-1196 158 行
清单的行 22（X-Men 出场年表）与行 25（带内标签的堆叠线图）两例。绘制产物是现有
的 `polygon` 图元：**不新增 IR 节点、不改 `ggskia`、不改 `web/viewer`、不动
`layout/`**。

```python
ggplot(df, aes(x="year", y="n", fill="group")) + geom_stream()
```

## 1. 语义：stream 是 geom，不是 position

这是本组件最容易误读的地方，单独写清楚：

| | `geom_stream()` | `geom_area()` + `position_stack()` |
| --- | --- | --- |
| 堆叠发生在 | **geom 的 `draw()` 里**（绘制期） | `PositionStack$compute_panel()`（stat 之后、绘制之前） |
| 图层默认 `position` | `identity` | `stack` |
| 基线 | 由**平滑后的高度曲线**累加得到，是一条曲线 | 原始 `y` 的逐点累计和，折点即数据点 |
| 居中 | `mirror` 关于 `y = 0` 严格对称 | 永远从 0 往上铺 |
| 参数挂在哪 | geom 的参数（`bandwidth` / `n_grid` / `type`） | position 的参数（`vjust` / `reverse`） |

因此：

- `geom_stream(position="stack")` **不会**再叠一次——位置调整保持惰性，堆叠已经
  在 geom 里做完了。这不是「漏接线」，是 stream 的定义（上游 `ggstream` 同）。
- `position_stream` 不存在，也不该存在：位置调整拿不到平滑所需的整条 x 序列
  （`PositionStack` 逐 x 分组后就地累加），把它做成 position 会强迫每个 x 上的
  调用彼此独立，平滑无从谈起。
- `GEM_SPECS["stream"].stat` / `.position` 都是 `identity`，`tests/test_geom_stream.py`
  有专门一条守着这个口径。

## 2. 参数口径（固定默认值）

| 参数 | 缺省 | 语义 |
| --- | --- | --- |
| `bandwidth` | `STREAM_BANDWIDTH = 0.06` | 高斯核的标准差，单位是 **x 数据跨度的比例**（无量纲）。乘 `max(x) - min(x)` 得到核的实际宽度。 |
| `n_grid` | `STREAM_N_GRID = 256` | 平滑曲线在 x 上的采样点数；每条带的多边形顶点数 = `2 × n_grid`。只控制折线密度，**不改变曲线本身**。 |
| `type` | `"mirror"` | `"mirror"` 关于 0 对称；`"ridge"` 从 0 往上堆。 |

`bandwidth` 用**跨度比例**而不是数据单位，是因为 x 可能是年份（1975–2019）也可能
是序号（1–10），同一个默认值要对两者都给出量级合理的平滑。

`ggstream::geom_stream(bw = 0.75)` 的 `bw` **不是**带宽：它是
`stats::smooth.spline(spar =)`（拟合平滑样条的自由度参数）。两者不可换算，所以
这里换了名字（`bandwidth` 而不是 `bw`），避免让人以为参数可以照抄。

## 3. 算法（纯 numpy，确定性）

1. **成表**：同一个 `x` 上的多行相加（与 stat 对同一 x 求和同口径），在
   `[min(x), max(x)]` 上等距取 `n_grid` 个点，对每组的高度序列做**线性插值**。
2. **核回归**：与标准差 `bandwidth` 的高斯核卷积，再除以「常数 1 与同一核的卷积」
   ——这就是 Nadaraya–Watson：**只用落在网格内的核权重归一化**。两端因此不会被
   当成 0 拉低，而且归一化只依赖网格内权重，所以曲线与 `n_grid` 无关。核截断在
   ±4σ，两个端点的格宽按梯形法则折半（否则边界值会随步长线性漂移）。
3. **居中堆叠**：第 `i` 组的下界 `= -Σh/2 + Σ_{j>i} h_j`、上界 `= 下界 + h_i`。
   第 1 组在最上面，相邻两组严格相接（`ymax[i+1] == ymin[i]`），整体关于 0 对称
   （`max(ymax) + min(ymin) == 0`）。
4. **离散**：每组一条 `polygon`（沿下界正序 + 上界逆序），顶点先过 `munch_xy()`
   再交给 `polygon_grob`，与 `geom_area` / `geom_ribbon` 同一套坐标口径。

与 `ggstream` 实现的差异（都是**有意**的，写在 PR 描述里）：

- **平滑器**：`ggstream` 用 `smooth.spline(spar = bw)` 对吸附到网格的稀疏序列拟合
  平滑样条，再用均值比做一次整体缩放；这里是带宽固定的核回归。两者都能得到
  「平滑基线」，但没有逐像素等价关系。
- **没有 `extra_span` / `true_range`**：`ggstream` 把网格向两侧外扩再裁回真实范围，
  taper 的形状取决于外扩比例；这里网格恰好铺满数据范围，两端由核回归归一化收口。
  所以本实现**没有** `extra_span` / `true_range` 两个参数。
- **没有 `center_fun` / `sorting` / `geom_stream_label`**：居中函数固定（`mirror`
  对称）、堆叠顺序固定为 `group` 升序、带内标签用现有 `geom_text` 自己摆
  （示例 `plot_25` 就是这么做的）。
- **不做 `proportional`**：`type` 只认 `mirror` / `ridge`，其他值报 `GeomError`。

## 4. 验收与实测数字

验收（本 issue）：**基线曲线采样偏差 ≤ 0.15 pt**，且要单测直接量。

`tests/test_geom_stream.py` 量的是「画出来的折线」与「同一平滑曲线」的差：

- 参考曲线 = 16 倍网格（`n_grid = 4096`）的同一平滑——因为核回归与 `n_grid` 无关，
  这就是理想曲线；
- 把绘制用的 256 点折线线性插值到参考网格上，逐点取 `|Δy|` 的最大值；
- 按 4×3 in 面板的 `18 pt / 单位` 折算成 pt，断言 `≤ 0.15 pt`。

`examples:sil1231 -- --check` 在真实的两例上复量（6×4 in 面板，按各自的 y 范围折算）：

| 例 | 组数 | 网格点 | 顶点/带 | 基线采样偏差 | 单图 IR |
| --- | ---: | ---: | ---: | ---: | ---: |
| 行 22 X-Men | 8 | 256 | 512 | **0.0129 pt** | 53 774 B |
| 行 25 带内标签 | 5 | 256 | 512 | **0.0016 pt** | 35 798 B |

同一脚本还断言：对称性（`top + bottom == 0`）、相邻带相接、无负带宽、折线盖住
整个数据范围、单图 IR ≤ 512 KiB、同进程两次构建 sha256 一致。网格加密时偏差单调
下降（256 → 512 → 1024），说明量到的是**采样误差**而不是模型差。

### 4.1 为什么是 T3（T2 没解出来）

计划 §6.10 把这两例归到 **T2**（`refs-ext-geom` 的 `r-ggstream`）。实际解不出，
按计划 §2.1 的兜底条款退 **T3**（几何夹具 + 双渲染器门槛 + 源站截图人工签收），
理由三条：

1. **conda-forge 没有 `r-ggstream`**：`https://api.anaconda.org/package/conda-forge/r-ggstream`
   返回 404（该包只在 CRAN 上）。pixi 只认 conda 频道，装不进 `refs` 环境。
2. **仓库还没有 `refs-ext-geom`**：`pixi.toml` 里只有 `refs`（ggplot2 4.0.3 +
   svglite + aplot）；建 `refs-ext-*` 是 SIL-1236 / 计划 §2.1 的独立任务，不在
   本任务的改动面里（本任务只允许新增 `geom/stream.py` + 注册 + 测试 + 示例 + notes）。
3. 即便硬装 CRAN 包，也要在运行时 `install.packages()`——那会绕开 pixi 的可复现
   锁定，按项目「pixi first」的约束不允许。

**阈值不放宽**：这里没有「用 2% / 1% 的近似通过」，而是根本没有 PNG 参考可对。
两例的 PNG / SVG 产物在 `examples:sil1231` 里可复现，T2 参考图等 `refs-ext-geom`
落地后补，口径仍是图级 2% / 均值 1%，不许改。

### 4.2 双渲染器那条腿（T3 证据）

`pixi run examples:sil1231:dual`（`examples/sil1209/stream_dual_render.py`）把行 25
的**同一份 IR** 分别交给两条腿：`SkiaSvgDevice → resvg 0.47.0` 与
`web/viewer → HeadlessChrome 156.0.8078.4`，两张 432 × 288 PNG 逐像素比，入库证据在
`examples/sil1209/evidence/stream-25-{resvg,chromium,dual}.png`。

实测（`dual.json`）：

| 指标 | 全图 | 标题带以外（y ≥ 48 px，河流图本体） |
| --- | ---: | ---: |
| 墨迹包围盒最大差 | 4 pt（标题文字宽度） | 4 px（底部轴标签的字面下降部） |
| 墨迹重心最大差 | 0.34 pt | 0.11 px |
| 二值墨迹对称差（1 px 容差） | 2.492% | **0.695%**（2 px 容差 0.433%） |
| 全通道均值差 | 2.199% | **0.846%** |

差值的来源是两处，都**不是几何**：

1. **标题带**：skia 把文字轮廓化、浏览器用同一份字体走 DOM `<text>`，字宽 / 基线
   本来就有既有差异（`docs/notes/viewer.md` §11），所以几何比对剔掉 y < 48 px；
2. **带边界 1–2 px 的抗锯齿**：两端 SVG 里同一条带的路径坐标**逐点相同**
   （`skia.svg` 的 `translate(38.8302 38.0853)` 加上路径本地坐标，正好等于
   `viewer.svg` 的绝对坐标），差别只在光栅化器（resvg vs Chromium/Skia）对斜边的
   覆盖率取整。

`geom_stream` 只产生既有的 `polygon` 图元，两个渲染器都不需要新分支。仓库已有的
全量双渲染器门禁 `pixi run viewer:parity:report:check:measure` 同时作为「既有 549 例
零位移」的证据跑过（见 PR）。

## 5. 已知限制

- 两端是**截断**的（核回归不外扩），不像某些 streamgraph 实现那样把带子收到 0；
  需要收口时把 `scale_x_continuous(expand=)` 留出余量即可（示例都这么做）。
- 不支持 `proportional`（归一化到 1）与 `sorting = "onset" / "inside_out"`。
- 一个图层只有一个 `bandwidth`：不同组不能有不同带宽。
- 堆叠顺序固定 `group` 升序；要换顺序请先给 `fill` 设定因子水平
  （`scale_fill_manual` 的顺序 / 数据行序）。
