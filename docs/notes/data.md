# 输入适配口径：三种输入 → 一张列式表

M1-3 的流水线与 M1-2 的 aes 掩码都吃同一张列式表，所以 DataFrame-like 的解析
只做一次、只在一个地方定口径：

```
pandas.DataFrame ───────────────┐
pyarrow.Table    ───────────────┼─→ ggio.frame ─→ ggcore.data.ColumnTable ─→ aes / scale / IR
dict of arrays   ───────────────┤
ggio.datasets.load_dataset()  ──┘（内置名 / http(s) URL → ColumnTable）
```

- 表本身在 `src/ggcore/data.py`：纯 numpy，X1 门禁守着（不 import pandas /
  pyarrow，连函数体内也不行）；
- 适配层在 `src/ggio/`（新包，`ggcore` 之外）：pandas / pyarrow 是**可选导入**，
  缺包时抛 `ImportError` 并指向 dev 环境与 `pixi add`；
- `import ggio` 只需要 numpy：prod 环境（没有 dev 依赖）能 import，只是用不了
  `from_pandas` / `from_arrow` 两条路径。验证命令要带 `PYTHONPATH=src`
  （`PYTHONPATH=src pixi run -e prod python -c "import ggio"`）：开发环境不安装
  本仓库（`pyproject.toml` 的构建只服务发布），裸跑
  `pixi run -e prod python -c "import ggio"` 报 `ModuleNotFoundError` 是路径问题，
  不是 prod 环境的回归。

## 1. 入口

| 函数 | 输入 | 备注 |
| --- | --- | --- |
| `ggio.frame.to_column_table(obj)` | `ColumnTable` / dict / pandas / Arrow 都收；`ColumnTable` 原样返回 | 按类型分派，认不出就 `TypeError` 并列出支持的形态（`SUPPORTED_INPUTS`） |
| `ggio.frame.from_dict(data)` | 列名 → 一维数组的 mapping | 纯 numpy，不需要 pandas |
| `ggio.frame.from_pandas(frame)` | `pandas.DataFrame` | 保留列顺序与 `Categorical` 的 categories |
| `ggio.frame.from_arrow(table)` | `pyarrow.Table` / `RecordBatch` | 多 chunk 列先合并 |

三条路径共用同一套取值口径（`_column_from_array` 走 dtype 批量分支，
`_infer_objects` 处理 object 列），所以**同一份逻辑数据 + 同一份源端类型信息**
三路进来得到的表**逐列相等**，下游编出的 IR **逐字节相同**
（`tests/test_data_adapters.py` 的两条断言）。两条边界：数值缓冲跟随源端 dtype
（`float32` 三路都保 `float32`，`int` 一律以 `float64` 承载），全缺列见 §5。

## 2. `ColumnTable` / `Column` 契约

`ColumnTable`：有序列名 + `nrows`；`names` / `columns()` / `column(name)` 顺序
一致，缺列抛 `KeyError`（消息里列出已有列名）。所有列等长，重复列名直接报错。

`Column` 四件套：

| 字段 | 含义 |
| --- | --- |
| `kind` | `float` / `int` / `bool` / `str` / `categorical` / `datetime` / `date` / `timedelta` |
| `values` | 一维 bulk 缓冲；数值是 float32/float64，`int` 以 float64 承载，categorical 是 int32 code，`str` 是 numpy unicode 数组 |
| `levels` | 离散列的标度顺序（categorical 显式顺序；str 升序去重），不含 NA |
| `na_mask` | bool 数组，True = 缺失 |

缓冲建好即只读：`Column` 拿的是**自己的副本**（`values.setflags(write=False)`），
建成后连源数组的后续修改也影响不到表；`Column` / `ColumnTable` 的 `==` 是逐位
比较（kind + dtype + 形状 + 字节 + levels + mask），不是 `allclose`。

## 3. 分类顺序

- pandas `Categorical`：**保留 categories 顺序**，落成 `categorical` 列（int32
  code + `levels`）；`ordered=True/False` 不影响顺序，NA 的 code 是 `-1`，进
  `na_mask` 后缓冲里写 0。
- Arrow `dictionary`：保留 dictionary 顺序，同样落成 categorical。
- 普通字符串列（dict 的 `list[str]`、pandas object/string、arrow string）：
  `kind = "str"`，`levels` 是**升序去重**的非缺失值（ggplot2 离散标度的默认顺序）。
- NA 永远不进 `levels`；整列全空且源端不给类型（`[None, None]` 这类）时落成
  `float` + 全 True 的 mask（见 §5），不是「空 levels 的字符串列」；pandas
  datetime / bool / Categorical 与 arrow timestamp / boolean / dictionary 这类
  **带类型**的全缺列保原类型。

## 4. 时间

| 输入 | 落成 | 单位 |
| --- | --- | --- |
| numpy `datetime64[ns]` / pandas datetime（含 `DatetimeTZDtype`）/ arrow timestamp | `datetime` | float64 秒，自 1970-01-01 **UTC**（POSIXct） |
| 带时区的值 | 同上 | 先转 UTC 再算秒 |
| python `datetime.datetime` | `datetime` | 秒；naive 一律按 UTC 解释 |
| python `datetime.date` | `date` | **天**，自 1970-01-01 起 |
| arrow `date32/date64` | `date` | 天（走 python `date` 口径） |
| numpy `timedelta64` / pandas timedelta / python `timedelta` | `timedelta` | float64 秒 |

`date` 与 `datetime` 分成两个 kind 是为了**默认标度解析**（SIL-800）：前者选
`trans = "date"`、后者选 `trans = "time"`，与 R 的 `scale_type()` 区分 `Date` /
`POSIXct` 一致。pandas 的日期列只有 `datetime64`，所以 pandas 路径给的是
`datetime`（POSIXct 口径）；要 Date 口径请用 python `datetime.date` / arrow date。

秒数用 float64 承载，纳秒级精度在 2^53 之外会丢（2020 年已属正常范围），这是
「IR 只认 float32/float64 bulk 缓冲」的代价，也在 IR 之前就固定下来。

## 5. 缺失

- `NaN` / `None` / `pd.NA` / `NaT` / arrow null 一律进 `na_mask`；
- 数值缓冲里用 **0** 占位，bool 用 `False`，字符串用 `""`，categorical 用 code 0
  ——IR 侧只认 mask，占位值不参与计算；`Column` 构造时校验这条不变量；
- **带类型**的全缺列保留原类型：pandas `datetime64` / `boolean` / `Categorical`，
  arrow `timestamp` / `date` / `boolean` / `dictionary` → `datetime` / `date` /
  `bool` / `categorical` + 全 True 的 mask（pandas 与 arrow 两侧同一结果）；
- **没有类型信息**的全缺列（dict 的 `[None, None]`、pandas object 列、arrow
  `null` 类型）统一落成 `float` + 全 True 的 mask，三路一致；字符串全缺列
  （pandas string / arrow string）同样落 `float`（字符串没有可区分的标度类型）；
- 全缺的 `int64` / `Int64` 列按 §6 退化：`float` + 全 True 的 mask；
- 字符串列里 NA 不进 `levels`；numpy 的 `""` 是合法取值，不是缺失。

## 6. 整型

- arrow int / pandas int（含 `Int64` 等 nullable）/ numpy int 都保 `kind = "int"`；
  数值仍以 float64 bulk 缓冲承载（IR 的数值口径），`kind` 表示「语义上是整数」；
- **有缺失的整型列退化为 `float` + mask**：`[1, None, 3]` → `kind="float"`，
  `values=[1, 0, 3]`，`na_mask=[F, T, F]`。三条输入路径同一结果；
- `uint64` 超过 2^53 的值在 float64 里会丢精度，属于已知边界（ggplot2 的连续
  标度本身也是 double）。

## 7. 性能

数值 / bool / 字符串 / datetime 的 numpy 数组走 dtype 批量分支，1e6 行的
`dict → ColumnTable` 不做逐元素 Python 循环（`tests/test_data_adapters.py` 有一条
宽松的 `< 5s` 断言，不做门禁）。object 数组（含 python `date` / `datetime` 的混合
列）天生只能逐元素判断，这条路径慢是预期内的，数值列请直接给 typed numpy 数组；
`Decimal` 暂不支持（`_classify` 只认 `numbers.Real`，会抛 `TypeError`）。

## 8. 测试

- `tests/test_data.py`：`Column` / `ColumnTable` 的校验、只读（含源数组快照）、
  相等语义；
- `tests/test_data_adapters.py`：三路同表、**三路同 IR 字节**
  （`test_three_inputs_encode_identical_ir_bytes`）、分类顺序、时区、`NaT`、
  全缺列的带类型 / 不带类型两态、float32 三路一致、有缺失的整型、缺失哨兵、
  可选依赖文案、1e6 行批量。

## 9. 数据集入口：`ggio.datasets`

统一入口 `ggio.datasets.load_dataset(ref, *, delimiter=None, timeout=30, max_bytes=32 MiB, sha256=None)`
（`gg4py.datasets` 顶层再导出）按 `ref` 分两类：

- `http://` / `https://` 开头：远程 URL；下载后解析为 `ColumnTable`（可直接喂
  `ggplot`），CSV / TSV 复用 `ggio.csv.read_csv`，不引入 pandas；
- 其余：按包内 manifest 名查找。manifest 是 `ggio/datasets/manifest.json`（或
  `ggio/datasets/data/manifest.json`），数据文件在 `ggio/datasets/data/<file>`，
  用 `importlib.resources` 读。

### 9.1 manifest 形状（写死一种）

顶层**固定为包装器**：

```json
{
  "schema": 1,
  "datasets": {
    "mpg": {
      "file": "mpg.csv",
      "sha256": "…64 位十六进制…",
      "format": "csv",
      "license": "MIT",
      "size": 13216
    },
    "diamonds": {
      "file": "diamonds.csv",
      "url": "datasets/diamonds-243996d7.csv",
      "sha256": "…",
      "format": "csv",
      "license": "MIT",
      "size": 2448483
    }
  }
}
```

- `datasets` 是包装键名（保留，不作数据集名）；`schema` 记 manifest 版本，当前
  只认 `1`。这样即使将来出现同名字典也不会被 `_normalise_manifest` 误判为包装器。
- 每个条目显式写 `format`（`csv` / `tsv`）；`file+url` 回退时按 `format` 选分隔符，
  不再依赖 `info.file` 扩展名（stage 1 审计遗留第 3 条）。
- 条目字段：`file`（`data/` 下相对路径）、`url`（绝对 `http(s)://`，或相对
  base URL 的路径 `datasets/<name>-<sha8>.csv`）、`sha256`、`format`、`license`、
  `size`（字节）。`sha256` / `size` 在加载时与内容逐字节校验；`format` 在 manifest
  校验阶段拒绝未知值。两者至少要有 `file` / `url` 之一。
- 源码里 `tests/test_datasets.py` 仍可用 stage 1 的扁平 manifest 注入（兼容旧
  测试），但**随包资产只写包装器形状**；`docs/notes/licenses.md` 逐条登记来源与
  许可。

### 9.2 内置数据集与大小分界

小/大数据集以 **64 KiB（65,536 字节）原始 CSV 大小**为界：

| 名字 | 大小（原始） | 来源批次 | 许可 | 载体 |
| --- | ---: | --- | --- | --- |
| `mtcars` | 1,700 B | R `datasets`（行名落成 `model` 列） | GPL-2.0-or-later | 随包进 `gg4py.tar` |
| `iris` | 3,716 B | R `datasets` | GPL-2.0-or-later | 随包进 `gg4py.tar` |
| `mpg` | 13,216 B | ggplot2 4.0.3 | MIT | 随包进 `gg4py.tar` |
| `economics` | 22,119 B | ggplot2 4.0.3 | MIT | 随包进 `gg4py.tar` |
| `midwest` | 95,559 B | ggplot2 4.0.3 | MIT | 排除出 tar；`url` 按需 |
| `txhousing` | 508,991 B | ggplot2 4.0.3 | MIT | 排除出 tar；`url` 按需 |
| `diamonds` | 2,448,483 B | ggplot2 4.0.3 | MIT | 排除出 tar；`url` 按需 |

界线的依据是首屏预算（`tools/pyodide/bytes_report.py`，`BOOT_BUDGET_BYTES = 7,000,000`）：
SIL-1358 实测首屏线上 **6,895,669 B**，预算 7,000,000 B，余量 104,331 B（约
102 KiB；统计口径见 `docs/notes/pyodide.md` 字节账）；4 个 ≤ 64 KiB 的数据集
（`mtcars` / `iris` / `mpg` / `economics`）合计 40,751 B 原始、brotli 后约
16 KiB，仍在余量内，且全部内置名在本地 CPython 离线可用。`midwest`（95.6 KiB）、
`txhousing`（0.5 MB）和 `diamonds`（2.4 MB）若进 tar，按线上字节分别会吃掉余量的
约 2/5、全部与 4 倍多，首访多等或直接破 7 MB 预算，因此按「有 `url` 即大数据集」规则排除
出 `gg4py.tar`；它们在 wheel / sdist 里仍随 `src/ggio/datasets/data/` 发货，本地
CPython 与断网环境读包内文件不受影响。

### 9.3 读取顺序、回退与 base URL

- 只有 `file`：只读 `importlib.resources.files("ggio.datasets")/data/<file>`；
  文件不存在报 `DatasetNotFoundError`。
- 只有 `url`：`load_dataset("name")` 直接按 URL 拉取。
- 两者都有：先读包内文件；读不到时才回退到 `url`。浏览器首屏 `gg4py.tar` 排除了
  大数据集文件，所以浏览器里 `load_dataset("midwest")` / `load_dataset("txhousing")` /
  `load_dataset("diamonds")` 走 `url`；`mpg` / `mtcars` 等小数据集仍读 tar 内文件，
  完全离线。
- 相对 `url` 的 base URL 由 `ggio.datasets.set_base_url(base_url)` 或环境变量
  `GGIO_DATASETS_BASE_URL` 配置；`get_base_url()` 读当前值。两者都没配时回退相对
  URL 报 `DatasetError`（文案提示配置方式）。浏览器 `web/runtime/worker.js` 启动时
  会把 `GGIO_DATASETS_BASE_URL` 设成同源 `vendor/` 目录，所以 `diamonds` 的
  `datasets/diamonds-243996d7.csv` 落到 `vendor/datasets/…`；换 R2 / CDN 时只改
  base URL，不改 manifest 与数据。
- `pixi run pyodide:assets`（`tools/pyodide/stage_assets.py`）按 manifest 自动做了
  两件事：① `source_files()` 跳过所有带 `url` 的数据文件；② `stage_datasets()` 把
  它们按内容寻址复制到 `web/runtime/vendor/datasets/<name>-<sha8>.csv`（并校验
  sha256 / size / manifest url 一致）。三个大数据集落到 vendor 后仍按
  `stage_brotli` 预压缩，计入 `manifest.json` 的 `files` / `total_bytes`，但**不进**
  `BOOT_FILES`，因此不影响首屏字节与首屏加载。

### 9.4 部署与 CORS 要求

- **同源静态资源（默认）**：`web/runtime/vendor/datasets/` 与页面同源，不需要
  CORS。静态托管需对 `*.csv` / `*.csv.br` 正确回放 `Content-Encoding: br`，并建议给
  `datasets/` 配 `Cache-Control: public, max-age=31536000, immutable`（文件名带
  sha256 前 8 位，可长期缓存）。`pixi run pyodide:runtime` / `editor:check` 的本地
  静态服务器已按 `Accept-Encoding: br` 回放，可直接验证。
- **Cloudflare R2 / 独立 CDN**：把 `vendor/datasets/` 整目录同步到桶里（保持
  `datasets/<name>-<sha8>.csv` 路径），桶上配 CORS 规则放行站点源站的 `GET`（如
  `AllowedOrigins = ["https://<pages-domain>"]`、`AllowedMethods = ["GET", "HEAD"]`、
  `AllowedHeaders = ["*"]`；页面若需要读 `Content-Type` 可加 `ExposeHeaders`）。
  然后把 `GGIO_DATASETS_BASE_URL` 设为桶自定义域根（带末尾 `/`，例如
  `https://data.example.com/gg4py/`）。manifest 里的相对 url 与 sha256 不变，
  内容寻址 + sha256 校验保证远端字节不可漂移。仓库本身不存 R2 凭据，CI 默认走
  同源静态资源；没有凭据时不要把托管配置写进测试。
- **任意第三方 URL**：`load_dataset("https://…")` 仍受浏览器 CORS 限制；这属于
  对方站点的配置，gg4py 不代理。错误会以 `DatasetNetworkError` / `DatasetFormatError`
  暴露，不会静默解析成空表。

### 9.5 运行时与错误

分派规则只在 `ggio.datasets` 内部：CPython 走 `urllib.request`（带 `timeout` 与
`max_bytes` 上限），Pyodide（`sys.platform == "emscripten"`）走同步
`pyodide.http.pyxhr`，两边都不把 `fetch` / `urllib` 泄漏进绘图脚本。

错误都是 `DatasetError` 的子类，文案带名称 / URL：`DatasetNotFoundError`、
`DatasetHTTPError`（404 等非 2xx）、`DatasetTimeoutError`、
`DatasetNetworkError`、`DatasetTooLargeError`、`DatasetFormatError`（非 UTF-8 /
HTML / JSON / 表头无数据行等，不再把 URL 当 CSV 文本静默解析）、
`DatasetChecksumError`、`DatasetManifestError`。`sha256=` 可带 `sha256:` 前缀；
远程内容寻址场景用它钉版本；manifest 的 `sha256` / `size` 不符时报
`DatasetChecksumError` / `DatasetError`。

`list_datasets()` 返回按名称排序的 `DatasetInfo` 列表（`file` / `url` / `format` /
`sha256` / `license` / `size`）；远程条目也列出元信息，`url` 保留 manifest 原文。

### 9.6 测试与首屏字节实测

- `tests/test_datasets.py`：URL 分派、CPython / Pyodide 两条路径（Pyodide 用替身
  模块）、错误分支、sha256、manifest 注入与校验；
- `tests/test_datasets_assets.py`：随包 manifest 形状 / 字段 / sha256 / size /
  format、全部内置名本地离线加载、相对 url + base URL 解析与回退错误、坏 manifest；
- `tests/test_pyodide_runtime.py`：`gg4py.tar` 排除带 `url` 的大数据集、保留小数据集
  与 manifest、`stage_datasets()` 内容寻址落盘、首屏字节预算审计。

首屏字节沿用现有口径：`pixi run pyodide:assets` 生成
`web/runtime/vendor/manifest.json`，`pixi run pyodide:bytes` 打印逐文件原始 / 线上
字节与合计，`pixi run pyodide:bytes:check` 守 `BOOT_FILES` 预压缩与
`BOOT_BUDGET_BYTES = 7,000,000`。SIL-1358 实测数字见完成评论与
`docs/notes/pyodide.md` 的字节账记录。
