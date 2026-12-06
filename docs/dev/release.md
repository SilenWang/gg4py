# 发布：0.1.0 与后续版本

从 0.1.0 起 gg4py 对外分发三件产物：PyPI 的 wheel / sdist，以及 prefix.dev 频道上的
noarch conda 包。三件都从同一份 sdist 派生——`build:dist` 是唯一产物入口，conda 包
从 `dist/gg4py-<version>.tar.gz` 构建，所以两条分发链不会是两份不同的文件集合。

## 1. 版本号：一处写，三处对齐

唯一事实源是 [`src/ggcore/__init__.py`](../../src/ggcore/__init__.py) 的 `__version__`。

- `pyproject.toml` 不写版本号：`dynamic = ["version"]` + `[tool.hatch.version]` 读上面那行；
- `pixi.toml` 的 `[workspace] version` 与 `packaging/conda/recipe.yaml` 的
  `context.version` 是另外两份副本；
- `pixi run version:check` 断言三处同号（已挂在 `pixi run check` 里，CI 会拦）。

发下一个版本时：改 `ggcore/__init__.py` + `pixi.toml` + `recipe.yaml` 三行，然后
`pixi run version:check`。

## 2. 本地产物与自检

| 任务 | 产物 | 自检 |
| --- | --- | --- |
| `pixi run build:dist` | `dist/gg4py-<v>-py3-none-any.whl`、`dist/gg4py-<v>.tar.gz` | 构建（`--no-isolation`，hatchling 由 pixi 提供，不联网） |
| `pixi run release:check` | — | 按 `pyproject.toml` 的包清单核对 wheel **与** sdist，并要求 sdist 带上 wheel 的全部 `.py` 模块；校验 Metadata（`packaging` + `twine check`）；把 wheel 解到空目录，从那里 import 每个包并真画一张 PNG |
| `pixi run package:conda` | `dist/conda/noarch/gg4py-<v>-*.conda` | `rattler-build --test native`：import 测试 + `pip check` + 构图 / IR 冒烟 |

0.1.0 实测（2026-12-06）：wheel 909,657 B、sdist 848,479 B、conda 713,088 B
（129 个文件 = 119 content + 10 metadata），三件产物 `release:check` /
`package:conda` 全绿。

## 3. 发布前必须准备（需要仓库所有者提供）

### PyPI

1. **名字**：确认 `gg4py` 在 pypi.org 上未被他人占用（`pip index versions gg4py`）。
2. **认证**，二选一：
   - API token（推荐 fine-grained、scope 只给 `gg4py`），上传时
     `TWINE_USERNAME=__token__ TWINE_PASSWORD=<token>`；
   - Trusted Publishing：pypi.org → 项目 → Publishing → 添加 GitHub publisher
     （repo `SilenWang/gg4py`、workflow `release.yml`、environment `pypi`）。首次发布时
     项目还不存在，需要在「pending publisher」里先登记，且仍要有账号。
3. **先发 TestPyPI**（`--repository testpypi`）验元数据与 README 渲染，再发正式。

### prefix.dev

1. 账号，并先建好频道，例如 `https://prefix.dev/silenseek14/gg4py`；
2. API key（至少该频道的写权限）：`pixi auth login prefix.dev --token <key>`，
   或上传时给 `PREFIX_API_KEY`；
3. 频道名给 `PREFIX_CHANNEL=<user>/<channel>`（`pixi upload` 直接读这个变量）。

### GitHub

tag `v0.1.0` + release，附上三件产物。也可以把发布写进
`.github/workflows/release.yml`（`prefix-dev/setup-pixi` → `pixi run release:check` →
`pixi run publish:pypi` / `pixi run publish:prefix`，凭据放 repository secrets）——
0.1.0 先手工发，工作流等有凭据后再补。

## 4. 上传命令

```bash
# TestPyPI（可选但建议）
TWINE_USERNAME=__token__ TWINE_PASSWORD=<testpypi-token> pixi run publish:pypi:test

# PyPI
pixi run publish:pypi                     # twine upload dist/*.whl dist/*.tar.gz

# prefix.dev 频道（先构建 + 跑 recipe 测试，再上传）
PREFIX_CHANNEL=<user>/<channel> pixi run publish:prefix
```

上传前先 `rm -rf dist` 再 `pixi run build:dist`：`dist/` 里留着的旧版本包会被
`publish:*` 的 glob 一起传上去。

## 5. 发布前要接受的限制

- **conda 包不含渲染后端**：`skia-python` 在 conda-forge 和 anaconda 上都没有构建
  （2026-12-06 实测 `pixi search skia-python` 为空），所以 prefix.dev 的包只带语法
  核心、IR、输入适配和 `ggdiff`。pixi 用户要出图，在 `pixi.toml` 里补一条 PyPI 依赖：

  ```toml
  [dependencies]
  gg4py = "0.1.0.*"

  [pypi-dependencies]
  skia-python = ">=144.1,<145"
  ```

  要让 `conda install gg4py` 直接能出图，只能在自己的频道里再发一个 `skia-python`
  的 conda 包（把 PyPI 的 manylinux wheel 重新打包）；0.1.0 不做这件事。
- **平台**：`pixi.toml` 只声明 `linux-64`，`requires-python = ">=3.12"`。wheel 标
  `py3-none-any`（纯 Python），但运行时依赖 skia-python 的平台轮子与
  fontconfig / glib 等系统库；实测只覆盖 Linux x86-64。
- **twine 必须 ≥ 7**：twine 6.2 的 `twine/package.py` 把 `packaging.metadata` 的版本表
  猴补成只到 2.4，而 hatchling 写的是 `Metadata-Version: 2.5`（PEP 639 license 表达式）。
  `twine upload` 与 `twine check` 走同一个 `PackageFile.from_filename()`，所以在 6.x 上
  **上传本身就会本地失败**；twine 7.0.0 删掉了这段猴补。`pixi.toml` 与 `pyproject.toml`
  的 dev extra 都钉在 `>=7,<8`，`release:check` 末尾也会跑一次 `twine check`。
- **不进包**：`web/`（viewer / editor / Pyodide 资产）、`docs/cases/`、R 夹具、
  `tools/`。`diff` extra 的 SVG 光栅化要 `resvg` 可执行文件（repo 里由 pixi 提供）。
- **没有 console script**：0.1.0 的出图入口是 `gg4py.ggsave()` 与
  `python -m ggskia.cli.ggsave`。

## 6. 每次发布的顺序

1. 改版本（三处）→ `pixi run version:check`
2. `pixi run release:check`
3. `pixi run package:conda`
4. TestPyPI 预发 → 装一遍试画图
5. PyPI 正式 + prefix.dev
6. GitHub tag `v<version>` / release，附 `dist/*.whl`、`dist/*.tar.gz`、
   `dist/conda/noarch/*.conda`
