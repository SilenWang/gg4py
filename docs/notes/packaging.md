# 打包与安装：一个 `gg4py`，两条分发路线（SIL-1420）

**一句话结论：gg4py 没有拆成好几个对外包，它对外只有 `gg4py` 一个；只是「画图引擎」
在 PyPI 侧是可选安装（`gg4py[render]`），在 prefix.dev 频道侧默认带齐。所以
`pip install gg4py` 裸装能构图、能导出 IR，但要存 PNG / SVG / PDF 得装
`pip install 'gg4py[render]'`；走 prefix.dev / pixi 装则不需要写 `[render]`。**

本文沉淀 SIL-1420 讨论过的问题，口径与已审结论一致（`main` @ `681db5d`，版本
0.1.2）。所有行号以该提交为准。

## 1. 包到底分了几层（现状事实）

| 层 | 实际情况 | 证据 |
| --- | --- | --- |
| PyPI 发行 | 只有 `gg4py` 一个项目（0.1.0–0.1.2）；每个版本一个 `py3-none-any` wheel + 一个 sdist | `pyproject.toml:6`；PyPI 0.1.2 只有 `gg4py-0.1.2-py3-none-any.whl`（1.12 MB）与 `.tar.gz` |
| 代码模块 | `ggcore` / `ggio` / `ggshape` / `ggskia` / `ggdiff` / `gg4py` 全部打进同一个 wheel；文档里那几个名字是**同一个包里的内部模块名**，不是独立发行 | `pyproject.toml:74-82`；PyPI 上 `ggcore` / `ggio` / `ggshape` / `ggskia` / `ggdiff` 均不存在（404） |
| 可选安装项（extras） | `render`（`skia-python` + `uharfbuzz`）、`data`（`pandas` + `pyarrow`）、`diff`（`pillow`）、`all`（三者并集）；另有开发用的 `dev` | `pyproject.toml:29-53` |
| prefix.dev 频道 | `recipe/recipe.yaml` 只定义**一个包 `gg4py`**；它的 `run` 依赖**已经包含** render + diff（`skia-python`、`uharfbuzz`、`pillow` 与四套受管字体），但**没有** pandas / pyarrow | `recipe/recipe.yaml:11-13`、`29-46` |
| 频道里的 `skia-python` | 不是本仓的第二个包，是 `SilenWang/Recipes` 从 PyPI 重打包、发到 `sylens` 频道的独立频道包 | `recipe/recipe.yaml:38-40`；`docs/dev/release.md:56-61` |
| 仓库自身环境 | 基础依赖就含 `skia-python` / `uharfbuzz` / `pillow`，`dev` 只再额外加 `pandas` / `pyarrow`；所以开发、门禁与频道安装都不缺渲染，**只有 PyPI 裸装缺** | `pixi.toml:187-199`、`579-585` |

对照 R：`install.packages("ggplot2")` 一步把语法、计算、画图全装齐。gg4py 在
Python 侧对外的发行也只有一个，区别只是画图引擎默认不跟着装，要在安装时点名
`gg4py[render]`——它不是另一个包，而是「安装 `gg4py`，顺便把画图引擎也装上」。

## 2. 为什么画图引擎可选

### 硬约束

1. **内核边界（X1 门禁）**：`src/ggcore/` 的 import 白名单只允许标准库 /
   `numpy` / `cbor2` / `contourpy` / 自身，`pandas`、`pyarrow`、`skia`、
   `uharfbuzz` 全部禁止（`tools/gates/check_import_whitelist.py:38-44`，
   `docs/notes/gates.md:48-60`）。所以 HarfBuzz 度量后端（`ggshape`）与 skia
   设备（`ggskia`）必须待在 `ggcore` 外，才能让内核作为纯 Python 代码在浏览器里
   运行（`src/ggshape/__init__.py:1-6`，`docs/notes/gates.md:108-111`）。
   注意：X1 只约束模块边界，**不要求拆发行包**。
2. **画图引擎的体积、平台与系统库**：按项目 pin 的版本，`skia-python==144.1`
   的 cp312 manylinux x86_64 wheel 约 **14.7 MB**，`uharfbuzz==0.57.0` 约
   **2.1 MB**，合计约 16.9 MB（PyPI wheel 下载体积实测，非安装后体积）。
   `skia-python` 在 conda-forge 没有构建，只能由 `sylens` 频道重打包
   （`docs/dev/release.md:56-61`）；它运行时依赖 fontconfig / glib 等系统库，
   项目只验证 Linux x86-64（`docs/dev/release.md:126-128`，classifier 也只有
   POSIX Linux：`pyproject.toml:21`）；并且**没有浏览器（wasm）构建**。
3. **浏览器打包预算**：浏览器端只打 `ggcore` + `ggio`
   （`tools/pyodide/stage_assets.py:74-75`），预编译后 `gg4py.tar` 约 1.02 MB
   （`tools/pyodide/stage_assets.py:32-34`）；首访线上字节 9.49 MB、冷启动
   11.78 s（预算 12 s）、warm 2.86 s（预算 3 s）（`docs/notes/pyodide.md:342-348`）。
   skia 进不去浏览器，pandas 在浏览器里也是按需加载（`docs/notes/editor.md:23-24`）。
4. **`data` / `diff` 的体量**：按 pin 的版本，`pandas==3.1.2` 约 12.0 MB、
   `pyarrow==26.0.0` 约 53.9 MB（PyPI wheel 实测）；dict 输入不需要它们，
   `ggio` 里 pandas / Arrow 本就是函数内可选导入（`src/ggio/__init__.py:1-6`）。
   `diff` 需要 Pillow（约 7.1 MB）且 SVG 光栅化依赖 PATH 上的外部可执行文件
   `resvg`（`pyproject.toml:40-41`，`docs/dev/release.md:136-137`），本身是仓内
   对拍/验收工具，不是普通用户出图所需。

### 历史选择

- 五个内部模块名在打包之前就存在；`pyproject.toml` 是 SIL-1115（2026-12-06，
  `16d5909`）首次创建的，当时就把它们一起放进同一个 wheel 并划了 extras，
  并没有经历「多个 PyPI 发行再合并」。
- `diff` 作为公开 extra 最勉强：主要服务仓内快照/对拍
  （`src/ggdiff/__init__.py:1-22`），普通用户几乎用不到。
- `gg4py` 顶层入口（一条 `import gg4py` 拿到 `library(ggplot2)` 公开面）是
  较新的写法（SIL-911，`f4672cf`，2026-11-09；`docs/notes/public-api.md:1-24`）。

## 3. 两条安装路线对比

| 目的 | PyPI（pip） | prefix.dev 频道（pixi / conda 家族） |
| --- | --- | --- |
| 只构图、导 IR | `pip install gg4py` | 不存在「只装核心」的频道包；频道装就是完整版 |
| 出 PNG / SVG / PDF | `pip install 'gg4py[render]'` | 自动带，无需也无法写 `[render]` |
| 读 pandas / Arrow 表 | `pip install 'gg4py[data]'` | 不自动带：另行 `pixi add pandas pyarrow` |
| 参考图/产物对比 | `pip install 'gg4py[diff]'`（另需 `resvg`） | Pillow 已随包带；`resvg` 仍要另行 `pixi add resvg` |
| 一次装齐 | `pip install 'gg4py[all]'` | 频道包 = render + diff 的 Python 部分；data 与 `resvg` 另加 |

### prefix.dev / pixi 的频道配置

必须配**两个频道**，缺一个就解不出来：

- `https://prefix.dev/sylens`：放重新打包的 `skia-python`（conda-forge 没有它）；
- `conda-forge`：提供 Python、numpy、字体等常规依赖。

`pixi.toml` 片段（照抄即可）：

```toml
[workspace]
channels = ["https://prefix.dev/sylens", "conda-forge"]
platforms = ["linux-64"]

[dependencies]
python = "3.12.*"
gg4py = "0.1.2.*"
```

已有 pixi 项目时也可以用命令（频道是项目级的，`pixi add` 没有单独的频道参数，
所以先加频道再加包）：

```bash
pixi workspace channel add https://prefix.dev/sylens conda-forge
pixi add gg4py
```

配好后 `pixi install` / `pixi run ...` 会把整条依赖装好；Python 需要 3.12 及以上
（`recipe/recipe.yaml:26,32` 为 `>=3.12,<3.15`），目前主要按 Linux x86-64 验证。

**频道侧不支持 `[render]` 语法**：conda / pixi 的包规格不认识这种方形括号写法，
`pixi add "gg4py[render]"` 会在解析阶段直接报 `invalid bracket`。频道里只有
`gg4py` 一个名字，装它就已经带齐渲染依赖。

**频道不自动带的东西**：

- `pandas` / `pyarrow`：不在 `recipe/recipe.yaml:29-46` 的 `run` 里，要读
  pandas / Arrow 输入得另加 `pixi add pandas pyarrow`；
- `resvg`：外部命令行程序，不是 Python 依赖，也不在 `run` 里（仓库自身在
  `pixi.toml:183-185` 声明它）；需要 SVG 对比时另装。

## 4. 裸装时 `ggsave` 的行为

- `import gg4py` 成功，`gg4py.__all__` 里也有 `ggsave`；`gg4py.ggsave` 经模块级
  `__getattr__` 惰性解析（`src/gg4py/__init__.py:46`、`63-74`、`77-92`）。
- 缺 `render`（缺 `skia-python` / `uharfbuzz`）时，`import ggskia` 抛
  `ModuleNotFoundError: No module named 'skia'`，`_lazy_entry` 捕获后回落到设备
  无关的 `ggcore.io.ggsave`（`src/gg4py/__init__.py:67-73`）。
- 真正调用 `gg4py.ggsave(p, "out.png")` 时才报错：`ggcore.io.SaveError`
  （`ValueError` 子类，`src/ggcore/io.py:91`），信息在 `src/ggcore/io.py:193-202`
  ——「没有可用的渲染后端：PNG / SVG / PDF 需要 skia-python 与 uharfbuzz。
  装渲染 extras 即可：`pip install 'gg4py[render]'`……」，且不写出文件；
  `.png` / `.svg` / `.pdf` 三条路一样。
- `.ggir.cbor` / `.ir.json` 不需要后端，仍可导出；导出入口是 `ggsave` 命令行
  或 `save_ir()` / `export_ir_json()`（直接 `gg4py.ggsave(p, "x.ggir.cbor")`
  会因后缀不认识报 `SaveError`）。
- `ggsave` 命令行也随核心包装了（`pyproject.toml:55-59`），并非 `render` 专属：
  核心安装下 `ggsave --help` 与 IR 导出可用；出 PNG 返回退出码 2，stderr 打印
  同一句 `pip install 'gg4py[render]'` 提示且无 skia 堆栈
  （`src/gg4py/cli.py:27-28`、`49-57`；`src/ggskia/cli/ggsave.py:177-183`；
  `tests/test_io.py:513-514`）。
- **惰性加载是新写法**：它是 SIL-911 引入的顶层入口本体
  （`docs/notes/public-api.md:86-103`），不是旧包袱。之所以必须惰性，是 X1 不
  允许 `ggcore` 导入渲染后端，同时又要保证没有 skia 的环境也能 `import gg4py`。
  旧写法是直接 `from ggskia import ggsave`。
- 回归：`tests/test_public_api.py:106-124`（惰性且与 `ggcore.io.ggsave` 同一
  对象）、`tests/test_public_api.py:121-140`（无 skia 时 `import gg4py` 成功）、
  `tests/test_io.py:483-524`（命令行提示与退出码 2）。

## 5. 已知小不一致与未实施的改进建议

**已知小不一致（未修）**：`src/gg4py/__init__.py:69` 只捕获
`{"ggskia", "skia"}`，而 `src/gg4py/cli.py:28` 把 `{"skia", "uharfbuzz"}` 都
视为「没装渲染栈」。只装了 `skia-python` 却缺 `uharfbuzz` 的「半装状态」下，
`gg4py.ggsave` 会直接抛原始 `ModuleNotFoundError`，而不是回落到带安装提示的路径
——报错不友好。

**改进建议（均未实施；本 PR 只加文档）**：

1. 把 README 与 `docs/guide/install.md` 的桌面默认安装命令改成
   `pip install 'gg4py[render]'`，裸 `pip install gg4py` 明确标为「轻量版：仅
   语法 + IR，不能出 PNG/SVG/PDF」（现状表格首行仍是裸装：
   `README.md:17-24`、`docs/guide/install.md:18-24`）。
2. 修掉上面的 `uharfbuzz` 回落不一致，让任何缺渲染栈的组合都走同一条可执行提示。
3. 不建议把 `render` 并进默认依赖：会强制所有用户（含只做构图 / 浏览器场景）背
   约 16.9 MB 的桌面二进制，且 Pyodide / musl 环境会从「能装」变成「装不上」。
4. `diff` 继续保留但不在快速开始里宣传；它主要是仓内对拍工具。

## 6. 证据索引

| 事实 | 文件:行号 |
| --- | --- |
| 单一 PyPI 项目名、Python 下限、平台 classifier | `pyproject.toml:6`、`14`、`21` |
| 基础依赖 / extras / 命令行入口 / 同 wheel 的六个模块 / sdist 范围 | `pyproject.toml:29-53`、`55-59`、`74-82`、`84-88` |
| 频道只定义一个包 `gg4py`，`run` 含 render + 受管字体、不含 pandas/pyarrow | `recipe/recipe.yaml:11-13`、`24-46` |
| 频道包的 import + 出 PNG 冒烟测试 | `recipe/recipe.yaml:48-71` |
| `skia-python` 由 `sylens` 频道重打包；消费方 channels 片段 | `docs/dev/release.md:56-73` |
| 平台/系统库限制、`resvg` 不进包、出图入口 | `docs/dev/release.md:126-128`、`136-137`、`141-142` |
| 仓库基础依赖已含渲染栈；dev 才加 pandas/pyarrow | `pixi.toml:187-199`、`579-585` |
| X1 白名单与模块边界 | `tools/gates/check_import_whitelist.py:38-44`；`docs/notes/gates.md:48-60`、`108-111` |
| 惰性 `ggsave` 与回落 | `src/gg4py/__init__.py:46`、`63-74`、`77-92`；`docs/notes/public-api.md:86-103` |
| 无后端报错与 `SaveError` | `src/ggcore/io.py:91`、`193-202` |
| 命令行缺 render 仍可用 / 退出码 2 与提示 | `src/gg4py/cli.py:27-28`、`49-57`；`src/ggskia/cli/ggsave.py:177-183` |
| README / 安装指南裸装首行 | `README.md:17-27`；`docs/guide/install.md:18-24` |
| 核心安装回归 | `tests/test_public_api.py:106-124`、`121-140`；`tests/test_io.py:483-524` |
| 浏览器只打 `ggcore` + `ggio`；`gg4py.tar` 约 1.02 MB | `tools/pyodide/stage_assets.py:32-34`、`74-75` |
| 首访 9.49 MB / 冷 11.78 s（预算 12 s）/ warm 2.86 s（预算 3 s） | `docs/notes/pyodide.md:342-348` |
| 浏览器里 pandas / contourpy 按需加载 | `docs/notes/editor.md:23-24` |

体积数字为 PyPI wheel 元数据实测下载体积（skia-python 14.74 MB、uharfbuzz 2.14 MB、
pandas 12.03 MB、pyarrow 53.93 MB、Pillow cp312 manylinux 约 6.65–7.64 MB）；浏览器
预算数字引用仓内既有实测记录，本次未复跑浏览器 harness。
