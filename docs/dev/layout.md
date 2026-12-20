# 仓库布局、环境与任务

这份文档承接原 `README.md` 里面向开发者的部分：目录职责、pixi 环境、全部任务。
读代码前先看这里；口径本身在 `docs/notes/*.md`，索引见 [`docs/README.md`](../README.md)。

## 1. 目录

```
pixi.toml            # 唯一依赖与任务声明（+ pixi.lock，入库）
recipe/recipe.yaml   # prefix.dev 频道包（rattler-build），一条 tag 触发发布
pyproject.toml       # 构建与依赖元数据（hatchling；extras = render / data / diff / all / dev）
pytest.ini           # src 布局：pythonpath = src
ruff.toml            # lint 规则（E/F/W/I/UP/B/RUF，行长 100）
conftest.py          # pytest 引导：CONDA_PREFIX 对齐到当前解释器环境
README.md / README.zh-CN.md  # 双语首屏；本文件承接原 README 的开发部分
src/ggcore/          # 语法核心，纯 Python + numpy（X1 门禁守着这条边界）
  ir/                # IR v0：节点类型表 + CBOR 编解码（docs/notes/ir.md）
  aes.py eval.py     # aes 表达式：解析 / 白名单求值 / 数据掩码（docs/notes/aes.md）
  data.py            # 列式表 ColumnTable / Column：三种输入的归一结果（docs/notes/data.md）
  build.py layer.py  # 图层流水线：ggplot + Layer → 每层已算好的数据（docs/notes/build.md）
  scales*.py palettes.py palette_data.py   # 标度与色板（docs/notes/scales.md）
  stat*.py           # stat：identity / bin / density / boxplot / smooth / 2D 族 …
  geom/              # geom 绘制：grob 生成、hjust/na.rm 契约（docs/notes/geom.md）
  layout/            # 布局算法：treemap / tree / heatmap / venn / pack / pairs / network / chord / sankey / edge / voronoi / textpath（docs/notes/layout.md）
  position.py        # 位置调整：identity / stack / fill / dodge / jitter …（docs/notes/position.md）
  coord.py           # 坐标系：cartesian / fixed / flip / polar / radial / trans / sf / map / break
  facet.py           # 分面：null / wrap / grid（docs/notes/facet.md）
  guide.py axis*.py legend_draw.py         # 图例与主轴（docs/notes/guide.md）
  theme.py components.py                   # 主题、扩展基类（docs/notes/theme.md / extension.md）
  units.py           # grid::unit 对等单位系统（docs/notes/units.md）
  gtable.py          # 表格布局 + null 分配（docs/notes/gtable.md）
  viewport.py        # grid 视口栈：push/pop、变换、裁剪、gpar 继承（docs/notes/viewport.md）
  grobs.py           # grob 模型：18 个构造器 + 场景遍历 → IR（docs/notes/grobs.md）
  rich.py            # 富文本 runs 与自适应字号（docs/notes/sil1209-examples.md B3-RICH）
  metrics/           # 文本度量：run 切分 + MetricProvider + 兜底表（docs/notes/metrics-ledger.md）
  device.py          # 设备协议：open / draw_scene / close（docs/notes/device.md）
  io.py              # ggsave / save_ir / export_ir_json：落盘编排（docs/notes/io.md）
  plot.py            # 公开命名空间：ggplot()、geom_*、stat_*、scale_*、theme_* 都在这里导出
  sf.py sf_stat.py   # 空间数据（docs/notes/sf.md）
src/ggio/            # 输入适配层：pandas / Arrow / dict → ColumnTable（csv.py 免 pandas；image.py 读 PNG/JPEG 头）
src/gg4py/           # 面向用户的顶层入口：ggcore.plot 注册表的投影 + 惰性 ggsave（docs/notes/public-api.md）
src/ggshape/         # 形状后端（HarfBuzz），在 ggcore 之外：X1 白名单不允许 uharfbuzz
src/ggskia/          # skia 设备（PNG / SVG / PDF）与 render / ggsave 的 CLI
src/ggdiff/          # 差分：resvg 统一栅格 + 像素判据 + 报告
web/viewer/          # 浏览器查看器：TS + DOM SVG，零 wasm（docs/notes/viewer.md）
web/editor/          # 浏览器代码编辑器：CodeMirror 6 + Pyodide 执行 + 导出（docs/notes/editor.md）
web/runtime/         # 浏览器运行时页：Pyodide + Service Worker + demos（docs/notes/pyodide.md）
tools/gates/         # 横切门禁脚本（X1 / X5，见 docs/notes/gates.md）
tools/refs/          # R 侧参考值生成（units / gtable / viewport / 各 case 的 expected.svg / SIL-1209 扩展）
tools/cases/         # 可视化快照渲染（viewport / grob / 设备冒烟 / 阈值分档）
tools/upstream/      # 上游快照纳管与清单（snapshots.toml、import_snapshot_cases.py）
tools/metrics/       # 兜底度量表生成 + CanvasKit 度量脚本（门禁复用）
tools/viewer/        # 浏览器查看器与示例对拍（构建 / 抽样 / parity / gallery）
tools/editor/        # 浏览器代码编辑器的检查与本地服务
tools/pyodide/       # Pyodide 运行时资产与一致性检查
tools/perf/          # 性能基准（`perf:100k`）
tools/release/       # 发布包自检（`release:check`）
tools/gallery/       # 文档 / 示例画廊链接核对（`docs:links`）
tools/examples/      # 文档与验收用的 plot 模块（`ggsave` 的示例）
tools/audit/         # r-graph-gallery 35 图核对（docs/notes/gallery-audit.md）
tools/docs/          # 文档生成 / 校验（theme 派生区块、docs/guide 示例执行）
examples/            # 面向读者的示例：一图一目录，脚本 + PNG + SVG（docs/examples.md）
examples/sil1209/    # SIL-1209 的 107 例等价写法与组件示例（docs/notes/sil1209-examples.md）
scripts/             # 出口复现件（exit_report.py / .R）+ 文档围栏检查（check_doc_fences.py）
benchmarks/          # pytest-benchmark 基线
tests/               # 单元测试 + 门禁自测
tests/fixtures/      # R 逐值参考夹具（*_r_reference.json / device_render_r/ / theme_png/）
docs/guide/          # 用户指南：一页一个模块，代码块由 `docs:guide` 执行
docs/notes/          # 口径与对照表（索引：docs/README.md）
docs/cases/          # 案例资产（规格 / 参考图 / 基线，约定见 docs/cases/README.md）
docs/spike/          # M-1 可行性实验与结论
docs/dev/            # 开发文档（本文件、release.md）
.github/workflows/   # ci.yml（PR / push / dispatch）+ release.yml（tag / Release 双链发布）
```

`src/` 布局由 `pyproject.toml` 的 hatchling 构建（发布用，见
[`release.md`](release.md)），频道包的 recipe 在 `recipe/recipe.yaml`（rattler-build，
不是 conda）。**开发时不装进环境**：`pytest.ini` 的
`pythonpath = src` 与任务里的 `PYTHONPATH=src` 负责把包放上路径。要跑一段临时代码时
用 `pixi run python -c ...` 之前先拼上 `PYTHONPATH=src`
（例如 `PYTHONPATH=src pixi run python -c ...`）。

## 2. 环境

| 环境 | 内容 | 用途 |
| --- | --- | --- |
| `default` / `dev` | 运行期依赖 + pytest / pytest-benchmark / ruff / playwright / pandas / pyarrow | `pixi run check` 的解析对象 |
| `prod` | 只留运行期依赖（无 pytest、无 ruff、无 playwright） | 发布侧冒烟；CI 断言测试与 lint 工具没漏进来 |
| `refs` | R 4.5.3 + ggplot2 4.0.3 + svglite（独立 solve-group） | 生成上游参考值与参考图，CI 不装 R |
| `refs-ext-theme` | `refs` + ggthemes 7.0.0（独立 solve-group） | 生成 ggthemes 8 个主题的 R 参考值（`refs:theme:ext` / `refs:theme:png`） |
| `refs-ext-layout-*`（8 个：`ggraph` / `dendextend` / `treemapify` / `packcircles` / `venn` / `upset` / `pheatmap` / `ggally`） | `refs` + 各自的 R 扩展包（各一个独立 solve-group） | 生成布局组件的 R 参考（`refs:ext-layout:*`；SIL-1209 之后） |
| `refs-ext-geom-*`（2 个：`circlize` / `ggpattern`） | `refs` + 各自的 R 扩展包（各一个独立 solve-group） | 生成扩展 geom 的 R 参考（`refs:ext-geom:*`） |

`default` / `dev` / `prod` 共用同一个 solve-group，锁文件里只有一套
numpy / skia 版本；只有包集合不同。`refs-ext-*` 各自独立 solve-group，互不干扰，
也不进 `dev` / `prod`。

## 3. 任务

任务名一律 `pixi run <name>`；`refs:*` 要带 `-e refs`（`refs:theme:ext` / `refs:theme:png`
与 `refs:ext-*` 用各自的 `refs-ext-*` 环境，见 §2）。任务都定义在 `pixi.toml` 的任务表里
（`[tasks]` 122 个、`[feature.refs.tasks]` 34 个、`[feature.refs-ext-*.tasks]` 7 个、
`[feature.dev.tasks]` 30 个，共 193 个），这里是索引。

### 3.1 日常

| 任务 | 作用 |
| --- | --- |
| `check` | `lint` + `test` + 全部门禁 + 查看器对拍 + 示例/文档门禁（共 54 个依赖任务）；CI 跑的就是它 |
| `lint` | `ruff check . && ruff format --check .` |
| `test` | `pytest`（`tests/`） |
| `bench` | pytest-benchmark 基线（`.benchmarks/`，不入库） |
| `bench:layout-pack` / `bench:layout-network` | 布局组件的性能基准（pack / network） |
| `version:check` | 版本号三处同号（`ggcore` / `pixi.toml` / `recipe/recipe.yaml`），挂在 `check` 里 |

### 3.1.1 发布（0.1.0 起）

口径、凭据与已知限制见 [`release.md`](release.md)。

| 任务 | 作用 |
| --- | --- |
| `build:dist` | 构建 wheel + sdist 到 `dist/` |
| `release:check` | 校验产物元数据，并把 wheel 装进空目录真画一张 PNG |
| `package:channel` | 用 rattler-build 从 sdist 构建 `dist/channel/noarch/*.conda`，并跑 recipe 测试 |
| `publish:pypi` / `publish:pypi:test` | 上传到 PyPI / TestPyPI（token 或 Trusted Publishing） |
| `publish:prefix` | 上传 `dist/channel/noarch/*.conda` 到 prefix.dev 频道（API key + `PREFIX_CHANNEL`） |

### 3.2 出图与诊断

| 任务 | 作用 |
| --- | --- |
| `ggsave` | `<module:plot_fn> out.png\|svg\|pdf\|ir.cbor\|ir.json`，`--width/--height/--units/--dpi`（`docs/notes/io.md`） |
| `render` | `--scene <file.ggir.cbor> --out x.png\|svg\|pdf`，或 `render <case-dir> --format svg --out <case>/current` |
| `diff` | 参考图 × 实测图：图级差异 + 平均差异 + 热图 + `--json`（`docs/notes/diff.md`） |
| `ir:size` | 10k 点 path 的 IR vs 逐元素 JSON 体积（`docs/notes/ir.md`） |
| `examples:<slug>` | 重画 `examples/<slug>/` 的 PNG + SVG（`docs/examples.md`） |
| `perf:100k` | 10 万点端到端实测（cold / warm / 降采样 + 缓存命中率，`docs/notes/performance.md`） |
| `perf:100k:check` | 同上，但 cold 中位数 ≥ 300 ms 即非 0（预算门禁，不挂进 `check`） |

### 3.3 横切门禁（X1 / X5）

逐条口径见 [`docs/notes/gates.md`](../notes/gates.md)。

| 任务 | 拦截什么 |
| --- | --- |
| `gate:imports` | `src/ggcore/` 里出现白名单外的 import |
| `gate:contourpy-lazy` | contourpy 泄漏到非等值线路径 |
| `gate:ir-json` | ggcore 里出现逐元素 JSON 序列化 |
| `gate:determinism` | 同输入序列化出不同字节 |
| `gate:metrics` | 双端文本度量不一致（uharfbuzz × CanvasKit，X5） |
| `gate:pyodide` | CPython 与 Pyodide 的 plot→IR 字节不一致 |
| `gate:pyodide:selftest` | 负向对照：故意差 1 比特，门禁必须红 |
| `gate:libm-noise` | IR 里还留着宿主 libm 的末位噪声（换机器就红，SIL-824 / SIL-864） |
| `gate:libm-noise:selftest` | 负向对照：注入粗噪声后门禁必须红 |
| `gate:libm-noise:seeds` | seed 空间的证据表（只出证据，不进 `check`） |
| `gate:cbor` | `_cbor` 与 cbor2 canonical 不等价 |
| `api:coverage:check` | v4.0.3 的 NAMESPACE 导出掉到 90% 以下，或有缺口没登记 |
| `snapshots:check` | 上游 311 份 SVG 快照有未处置条目，或已纳管 case 与上游不再逐字节相同 |
| `snapshots:report:check` | 清单没重生成，或三处口径对不上 |
| `tiers:check` | 某个 case 声明的容差超过它所在文本负载档位的上限 |

### 3.4 案例与快照

| 任务 | 作用 |
| --- | --- |
| `cases:viewport` | 重画 `docs/cases/viewport-*` 的 PNG 快照（`--check` 只比对） |
| `cases:grob` | 重画 `docs/cases/grob-*` 的 PNG 快照 |
| `cases:device` | 一张手搓图三路出图到 `docs/cases/device-smoke/current/` |
| `cases:coord` | 等比例验证：量面板像素宽高比，产物进 `.coord-aspect/`（不入库） |
| `cases:matrix` | 扫三文件 case，真跑 render + diff，写 `docs/cases/matrix.md` |
| `cases:matrix:check` | 只做静态校验：契约错或矩阵过期即非 0 |
| `cases:audit` | 案例审计：逐条核对 `audit-baseline.txt` 的基线（挂在 `check` 里） |
| `svg:stats` | 量 SVG 体积 / 文本负载（`pixi run svg:stats -- a.svg b.svg`） |
| `snapshots:fetch` / `refresh` / `import` | 按 pin 拉上游快照、刷新清单、导入成 case |
| `snapshots:report` | 重写快照清单与 burndown（`docs/notes/snapshot-inventory.md`） |
| `tiers:measure` | 量 text_load / 墨量并重写 `docs/notes/snapshot-tiers.md` |
| `api:coverage` | 重写 `docs/notes/api-coverage.md` |
| `docs:theme` / `docs:theme:check` | 主题文档的两个派生区块（生成 / 守新鲜度） |
| `docs:guide` / `docs:guide:check` | 执行 `docs/guide/*.md` 的 Python 示例（逐块打印 / 只打汇总，挂在 `check` 里） |
| `docs:upstream-map:check` | `docs/notes/upstream-map.md` 的模块 ↔ 上游对照表双向核对（表里有能 import、源码有表里也有） |
| `docs:fences:check` | 全仓 Markdown 代码围栏配对 + 被吞标题扫描（SIL-1238） |
| `docs:links` | 文档 / 示例画廊的链接与命令检查（外链 + 本地 + `pixi run` 任务名；不挂进 `check`，避免外站抽风） |

### 3.5 浏览器查看器与 Pyodide

| 任务 | 作用 |
| --- | --- |
| `viewer:build` | 导字体 + `tsc` 编译 `web/viewer`（产物不入库） |
| `viewer:browsers` | 把 Chromium 装进仓库（`$HOME` 只读） |
| `viewer:sample` / `viewer:shot` | 生成手测场景 / 截图 |
| `viewer:cases` / `viewer:cases:ci` | case → IR → DOM SVG → 与 expected.svg 像素对拍；CI 抽样 28 条（12 轮转 + 13 raster + 3 report） |
| `viewer:gallery` / `viewer:serve` | 静态画廊（不碰 Chromium）与本地静态服务（`gallery.html` 需要 fetch，`file://` 打不开） |
| `gallery:check` | 先 `viewer:cases` 生成 gallery，再逐条请求 gallery.html 的链接（含 scene IR）并核对卡片 ↔ case |
| `viewer:parity` / `viewer:parity:ci` | skia SVG 与 DOM SVG 两条腿的语义对拍（`docs/notes/viewer-parity.md`） |
| `viewer:parity:report` | 全量重生成入库报告（唯一生成入口，SIL-1017） |
| `viewer:parity:report:check` | 报告与 `docs/cases` 清单 / 计数 / 失败名单同源（静态层，几毫秒） |
| `viewer:parity:report:check:measure` | 真跑全量（≈1.5 min）再逐条比 status 与失败名单；`pixi run check` 里跑这个 |
| `pyodide:assets` / `pyodide:runtime` / `pyodide:timing` / `pyodide:bytes` / `pyodide:bytes:check` | Pyodide 运行时资产、浏览器冒烟、计时、字节一致性（`runtime` / `bytes:check` 挂 `check`） |
| `editor:build` / `editor:check` / `editor:serve` | 浏览器代码编辑器的构建、检查（挂 `check`）、本地静态服务 |
| `spike:corpus` / `spike:e1` / `e2` / `e3` / `spike:e1:assets` / `spike:e1:browsers` | M-1 可行性实验，见 `docs/spike/README.md` |
| `assets:canvaskit` / `spike:assets` | 取 CanvasKit（npm，wasm） |

### 3.6 R 参考值（`pixi run -e refs <task>`）

| 任务 | 生成什么 |
| --- | --- |
| `refs:cases` / `refs:viewer-cases` / `refs:gradient-cases` / `refs:matrix-cases` / `refs:date-default` / `refs:image-case` | `docs/cases/*/expected.svg`（ggplot2 4.0.3 + svglite）；`image-case` 是 SIL-1214 的图片背景 |
| `refs:units` / `refs:gtable` / `refs:viewport` / `refs:device` / `refs:device-render` | grid 单位、gtable 行列尺寸、视口、曲线求值、设备级渲染夹具 |
| `refs:text` / `refs:build` / `refs:theme` / `refs:coord` / `refs:scales` | 文字度量、图层流水线、主题解析、坐标面板参数、标度与色板 |
| `refs:facet` / `refs:position` / `refs:geom` / `refs:guide` / `refs:guide-long` | 分面布局、位置调整、geom 绘制、guide 键与尺寸 |
| `refs:stat` / `refs:stat-longtail` | stat 的逐列值与端到端参考图 |
| `refs:plot-gtable` / `refs:wrap-strip-cases` / `refs:align` / `refs:discrete-levels` | gtable 绘图版式、分面 strip 换行、刻度对齐、离散水平的 R 参考 |
| `refs:aplot-guide` / `refs:aplot-spacing` / `refs:compose` / `compose:report` | aplot / patchwork 组合对拍（guide area、spacing、组合报告，见 `docs/notes/composition.md`） |
| `refs:tree` / `refs:heatmap` | 树 / 热图布局的 R 参考（SIL-1209） |
| `refs:theme:ext` / `refs:theme:png` | ggthemes 8 个主题的 R 参考值与 PNG（`-e refs-ext-theme`） |
| `refs:ext-layout:treemap` / `refs:ext-layout:tree` / `refs:ext-layout:heatmap` | 布局组件的 R 参考数据（各用对应的 `-e refs-ext-layout-*` 环境） |
| `refs:ext-geom:chord` / `refs:ext-geom:pattern` | 弦图 / 图案 geom 的 R 参考（`-e refs-ext-geom-*` 环境） |
| `examples:sil1209:refs` | `examples/sil1209/` 107 例的 R 参考图（`docs/notes/sil1209-examples.md`） |

只在换 pin 或有意改口径时重跑；产物入库，CI 不装 R。`refs:theme:ext` / `refs:theme:png`
与 `refs:ext-*` 不在 `refs` 环境里，用 §2 表里对应的 `refs-ext-*` 环境。

### 3.7 上游与度量

| 任务 | 作用 |
| --- | --- |
| `upstream:diff` | 上游 `R/` 周 diff（X2） |
| `metrics:table` / `metrics:check-table` | 重新生成 / 校验兜底度量表（M0-7） |
| `metrics:advance` | 现有 case 的 hinted vs linear/HarfBuzz 推进差 |
| `audit:gallery` | r-graph-gallery 35 图核对（只写 `.gallery-audit/`，不挂进 check） |

### 3.8 示例与 SIL-1209 家族

`examples/` 的单图示例（`heatmap` / `bump-chart` / `circular-barplot` / `mirrored-density`）
就是 §3.2 的 `examples:<slug>` 四个任务；下面是 SIL-1209 起新增的批次示例与对拍任务。

| 任务 | 作用 |
| --- | --- |
| `examples:sil1209` / `examples:sil1209:check` | SIL-1209 的 107 例索引图（`examples/sil1209/plot.py`）+ 等价 geom 的 IR 预算检查 |
| `examples:sil1209:data` / `:layout-data` / `:chord-data` / `:pattern-data` | 导出 R 参考产线需要的输入数据（`.pixi/sil1209-*`） |
| `examples:sil1209:treemap` / `:venn` / `:tree` / `:heatmap` / `:pack` / `:label` / `:rich` / `:voronoi` / `:pairs` / `:chord` / `:edge` / `:network` / `:theme` / `:signif` / `:newscale` / `:sankey` | 各组件示例的重画 |
| `examples:sil1209:<组件>:check`（与上行逐一配对，均挂 `check`） | 各组件示例的几何 / IR 预算校验 |
| `examples:sil1209:treemap:dual` / `examples:sil1209:chord:dual` / `examples:sil1209:newscale:dual` / `examples:sil1209:b3-dual` | 双渲染器对拍（`b3-dual` 49 例，写 `docs/notes/sil1209-b3-parity.md`） |
| `examples:sil1209:t2-refs` / `:t2-refs:check` / `:b3-refs` / `:b3-refs:check` / `:refs:1221-manifest` | T2 参考值 / B3 证据腿 / 1221 清单（证据台账见 `docs/notes/sil1209-b3-evidence.md`） |
| `examples:sil1221` / `:check` | SIL-1221 的独立 geom 示例（bump / arc / pie / likert） |
| `examples:sil1234` / `:check` / `:dual` | SIL-1234 的图案填充 + 雷达图示例与双渲染器对拍 |
| `examples:sil1231` / `:check` / `:dual` | SIL-1231 的河流图示例与双渲染器对拍 |
| `examples:parity` / `examples:parity:check` | B2 33 例双渲染器对拍（写 `docs/notes/sil1209-examples-parity.md`，静态校验挂 `check`） |
