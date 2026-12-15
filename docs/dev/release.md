# 发布：0.1.0 与后续版本

从 0.1.0 起 gg4py 对外分发三件产物：PyPI 的 wheel / sdist、prefix.dev 频道
[`sylens`](https://prefix.dev/channels/sylens) 上的频道包，以及 GitHub Release 附件。
三件都从同一份 sdist 派生——`build:dist` 是唯一产物入口，频道包从
`dist/gg4py-<version>.tar.gz` 构建，所以两条分发链不会是两份不同的文件集合。

工具链是 **pixi / rattler-build / prefix.dev**；仓库里没有 conda recipe，也不调用
`conda`。频道包的 recipe 在 [`recipe/recipe.yaml`](../../recipe/recipe.yaml)。

## 1. 版本号：一处写，三处对齐

唯一事实源是 [`src/ggcore/__init__.py`](../../src/ggcore/__init__.py) 的 `__version__`。

- `pyproject.toml` 不写版本号：`dynamic = ["version"]` + `[tool.hatch.version]` 读上面那行；
- `pixi.toml` 的 `[workspace] version` 与 `recipe/recipe.yaml` 的 `context.version`
  是另外两份副本；
- `pixi run version:check` 断言三处同号（已挂在 `pixi run check` 里，CI 会拦），
  并顺带核对 pyproject 依赖 ⊆ pixi 声明、频道包 run 依赖 ⊆ pyproject ∪ 显式白名单
  （字体与系统库不是 Python 包）、三处 Python 下限一致。

发下一个版本时：改 `ggcore/__init__.py` + `pixi.toml` + `recipe/recipe.yaml` 三行，
`pixi run version:check` 过，然后打 `v<version>` tag，发布工作流会自动构建与上传
（见 §4）。tag 名与代码里的版本号不一致时，工作流第一步就红。

## 2. 本地产物与自检

| 任务 | 产物 | 自检 |
| --- | --- | --- |
| `pixi run build:dist` | `dist/gg4py-<v>-py3-none-any.whl`、`dist/gg4py-<v>.tar.gz` | 构建（`--no-isolation`，hatchling 由 pixi 提供，不联网） |
| `pixi run release:check` | — | 按 `pyproject.toml` 的包清单核对 wheel **与** sdist，并要求 sdist 带上 wheel 的全部 `.py` 模块；校验 Metadata（`packaging` + `twine check`）；把 wheel 解到空目录，从那里 import 每个包并真画一张 PNG |
| `pixi run publish:pypi` | — | `uv publish --trusted-publishing automatic`：CI 里用 OIDC，本地有 `UV_PUBLISH_TOKEN` 时用 token |
| `pixi run package:channel` | `dist/channel/noarch/gg4py-<v>-*.conda` | `rattler-build --test native`：import 测试 + `pip check` + 构图出图冒烟（**会真的 `ggsave` 一张 PNG**，所以 skia 与字体必须装得起来） |

0.1.0 发布时的实测值（2026-12-07，`main` @ `95e6739`）：wheel 909,657 B（sha256
`ce44c454ec07583d4b0a630fdf9d49c8371141603abfd2a4aec1727d5ad789ee`）、sdist
848,932 B（sha256 `2e1731d923ec9743303a0d715570f17d4a72a2754e9174cc1d15677286feceb5`）、
频道包 129 个文件（119 content + 10 metadata）；`release:check` 与
`package:channel` 全绿，频道包测试环境里 `ggsave` 产出的 PNG 头校验通过。

0.1.1 的实测值（2026-12-08 发布，tag `v0.1.1`）：wheel 920,527 B（sha256
`f51978daa72c83bb499ac4e3fd2318e2535372924279957f8d60052c4370ffbf`）、sdist
858,634 B（sha256 `340cedab0a91b277dd46101cca8f4787e245dd1325fbc1f5ae38defe217f0211`）、
频道包 722,159 B。两个文件都稳定可复现：在 `v0.1.1` 上重跑 `build:dist` 两次，
字节数与 sha256 相同，且与 PyPI / GitHub Release 上已发布的附件逐字节一致。
（频道包只对齐文件数——字节不可复现的原因见 §6。）

当前 0.1.2 的实测值（tag `v0.1.2`，2026-12-16）：wheel 1,123,156 B（sha256
`9ce42d006f78cea5630cb46b83e006b6cb0226babef0f5504b381e8c7e43fc15`）、sdist
1,048,743 B（sha256 `211d069590c6146a847da7d0e2b740aa0f0e0db4b00cca3fa8acedebe83dbaf5`）、
频道包 867,019 B、157 个文件（147 content + 10 metadata，比 0.1.1 多出的是
SIL-1209 收口的模块）；`release:check`（wheel 装进空目录画 PNG、sdist 带齐 wheel 的
134 个模块、`twine check`）与 `package:channel`（import + `pip check` + `ggsave` 出图
PNG 头校验）全绿。

## 3. 频道包依赖的 skia-python

`skia-python` 在 conda-forge / anaconda 上都没有构建，而 gg4py 出图离不开它。它不由
本项目维护，所以它的 recipe 放在频道仓库
[`SilenWang/Recipes`](https://github.com/SilenWang/Recipes) 的 `skia-python/`：
把 PyPI 的 manylinux / macOS wheel 重新打包成频道包（每个 CPython 小版本一个）。

消费方按顺序给两个 channel，`gg4py` 的 `run` 依赖就能解出来：

```toml
[workspace]
channels = ["https://prefix.dev/sylens", "conda-forge"]

[dependencies]
gg4py = "0.1.2.*"
```

（反过来，`skia-python` 有问题就去 Recipes 仓库改，不要在本仓库里绕。）

## 4. tag / Release 触发的发布工作流

两种触发跑同一条链：**推送 `v*` tag**，或在 GitHub 上**发布**一个同名 Release。
[`.github/workflows/release.yml`](../../.github/workflows/release.yml) 跑：

1. tag 名 == 代码版本号 == `pixi.toml` == `recipe.yaml`（`version:check`）；
2. `release:check` 构建并自检 wheel / sdist；
3. `package:channel` 从同一份 sdist 构建频道包并跑 recipe 测试；
4. 上传 PyPI（`publish:pypi`，**OIDC Trusted Publishing，不需要 token**）与
   prefix.dev（`publish:prefix`，仍要 `PREFIX_DEV_TOKEN`）；
5. 建 GitHub Release 并附上三件产物。

仓库需要配好：

| 类型 | 名字 | 用途 |
| --- | --- | --- |
| PyPI 设置 | Trusted Publisher | 在 pypi.org → Your projects → Publishing 添加：owner `SilenWang`、repo `gg4py`、workflow `release.yml`、environment `pypi`。项目还不存在时用 **pending publisher**，第一次成功上传后自动建项目 |
| secret | `PREFIX_DEV_TOKEN` | prefix.dev 频道写权限（与 Recipes 仓库同名 secret） |
| secret 或 variable | `PREFIX_CHANNEL` | `sylens`；两处都读（先 variable，后 secret），放哪个都行 |

换频道时要改**两处**：CI 的 `PREFIX_CHANNEL`（上传到哪）与 `pixi.toml` 的
`package:channel` 里 `-c https://prefix.dev/sylens`（从哪解 skia-python）。
后者是 solve 用的，硬编码是为了本地不设变量也能构建。

因为两个触发可能先后各跑一次（先推 tag 再建 Release），上传步骤是幂等的：
PyPI 用 `uv publish --check-url`，prefix.dev 用 `rattler-build upload -s`，
已存在的文件跳过而不是报错。

## 5. 手工发布

```bash
rm -rf dist                       # 旧版本的 glob 会被一起传上去
pixi run release:check
pixi run package:channel          # 需要能访问 prefix.dev/sylens

# TestPyPI（可选但建议；OIDC 只在 GitHub Actions 里可用）
UV_PUBLISH_TOKEN=<testpypi-token> pixi run publish:pypi:test

# PyPI：OIDC 只在 GitHub Actions 里能用；本地需要 token
UV_PUBLISH_TOKEN=<pypi-token> pixi run publish:pypi

# prefix.dev
pixi auth login prefix.dev --token "$PREFIX_DEV_TOKEN"
PREFIX_CHANNEL=sylens pixi run publish:prefix
```

正常情况下**不需要**手工上传——推 `v<version>` tag（或在 GitHub 上发布该 Release）
就会走完整条链，见 §4。

## 6. 发布前要接受的限制

- **平台**：`pixi.toml` 只声明 `linux-64`，`requires-python = ">=3.12"`。wheel 标
  `py3-none-any`（纯 Python），但运行时依赖 skia-python 的平台包与
  fontconfig / glib 等系统库；实测只覆盖 Linux x86-64。
- **twine 必须 ≥ 7**（只用于 `release:check` 里的元数据校验）：twine 6.2 的
  `twine/package.py` 把 `packaging.metadata` 的版本表猴补成只到 2.4，而 hatchling 写的是
  `Metadata-Version: 2.5`（PEP 639 license 表达式），在 6.x 上 `twine check` 与
  `twine upload` 都会本地失败。上传已经改用 `uv publish`，不依赖 twine。
- **频道包字节不可复现**：rattler-build 会把打包时间写进 `info/index.json` 和包内
  mtime，所以同一版本重跑会得到差几十字节的 `.conda`；文件数（129）稳定。重传同版本
  前先确认是不是真的改了内容。
- **不进包**：`web/`（viewer / editor / Pyodide 资产）、`docs/cases/`、R 夹具、
  `tools/`。`diff` extra 的 SVG 光栅化要 `resvg` 可执行文件（repo 里由 pixi 提供）。
- **纯 pip 安装的字体**：不再是限制——渲染读系统字体，普通 `pip install` 不需要
  环境变量；要复现本仓库快照才需要 `GG_FONT_DIR`（README 的「Fonts」一节、
  `docs/notes/metrics-ledger.md` §M0-7）。
- **出图入口**：`gg4py.ggsave()`、`render` extra 装出的 `ggsave` 命令，以及
  `python -m ggskia.cli.ggsave`。

## 7. 每次发布的顺序

1. 改版本（三处）→ `pixi run version:check`
2. `pixi run release:check`
3. `pixi run package:channel`
4. TestPyPI 预发 → 装一遍试画图
5. 打 `v<version>` tag，等 `release.yml` 把 PyPI / prefix.dev / GitHub Release 都发完
6. 验收：`pixi search gg4py -c https://prefix.dev/sylens` 与
   `pip index versions gg4py` 都能看到新版本
