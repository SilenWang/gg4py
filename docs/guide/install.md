# 安装与快速开始

面向「第一次装 gg4py」的人：装什么、装完怎么出第一张图、装完怎么自查。语法与模块
细节从 [`index.md`](index.md) 读起；本页只讲安装与运行环境，内容与仓库 README 一致。

## 环境要求

- Python **3.12 及以上**（`pyproject.toml` 的 `requires-python = ">=3.12"`）；
- 平台：桌面 / 服务端渲染目前支持 **Linux x86-64**；浏览器端（Pyodide）见
  [`browser.md`](browser.md)；
- 只用语法与 IR 导出（`.ggir.cbor` / `.ir.json`）时，核心依赖只有
  `numpy` + `contourpy` + `cbor2`，不需要任何绘图库。

## 安装

gg4py 发布在 PyPI，按用途选 extra：

| 安装命令 | 得到什么 |
| --- | --- |
| `pip install gg4py` | 语法 + IR：构图、`.ggir.cbor` / `.ir.json` 导出 |
| `pip install 'gg4py[render]'` | 上述 + `ggsave` 出 PNG / SVG / PDF（skia-python + uharfbuzz） |
| `pip install 'gg4py[data]'` | pandas / Arrow 输入适配（`from_pandas`、`from_arrow`） |
| `pip install 'gg4py[diff]'` | 参考图与产物对比（`gg4py.diff`，需要 Pillow） |
| `pip install 'gg4py[all]'` | `render` + `data` + `diff` |

装了 `render` 之后**不需要** `import ggskia`：`gg4py.ggsave` 会惰性加载渲染后端并
注册。一个 `import gg4py` 带出整个 `library(ggplot2)` 语法面（`ggplot`、`aes`、
`geom_*` / `stat_*` / `scale_*`、`from_*`、`ggsave`）。

## 第一张图

```python
from gg4py import aes, geom_point, ggplot, ggsave, labs, to_column_table

data = to_column_table({"wt": [1.9, 2.6, 3.2, 3.5, 4.1], "mpg": [31.0, 26.0, 21.0, 18.0, 15.0]})
p = ggplot(data, aes(x="wt", y="mpg")) + geom_point(size=3) + labs(title="First plot")
ggsave(p, "first-plot.png", width=6, height=4, dpi=150)  # 900×600 px
```

`ggsave` 按文件后缀选设备：`.png` / `.svg` / `.pdf`。数据可以是 dict、pandas
DataFrame 或 Arrow 表——dict 输入不需要 `[data]` extra（pandas / Arrow 适配才需要）。
注意 `aes()` 的值是**字符串表达式**（`aes(x="wt")`），常量要再包一层引号
（`aes(colour="'red'")`）；`+` 返回新对象，`p` 本身不变。

`render` extra 还带一个 `ggsave` 命令行入口（与 `pixi run ggsave` 同一个 CLI）：

```bash
ggsave plot_module:plot out.png   # .svg / .pdf 同理；也可写 path/to/plot.py:plot
```

没装 `render` extra 时这条命令会打印安装提示，而不是抛 skia 的堆栈。

## 字体

渲染读取操作系统提供的字体（Linux 的 `/usr/share/fonts`、`/usr/local/share/fonts`、
`~/.local/share/fonts`，macOS / Windows 的系统字体目录），所以普通桌面上
`pip install` 完就能画，不需要设环境变量：

- 拉丁文：任一无衬线字体即可（如 `sudo apt install fonts-dejavu-core`）；
- CJK 标签：需要 CJK 字体（如 `sudo apt install fonts-noto-cjk`）；缺字体只在文本
  真含 CJK 时告警，纯 ASCII 图保持安静；
- emoji：PNG 用彩色 Noto Color Emoji 即可；SVG / PDF 把字形画成轮廓，需要**单色**
  的 `fonts-noto-emoji`，只有彩色字体时会收到点名修复方式的 `RuntimeWarning`，
  这些 emoji 会从矢量输出里省略。

文本度量在运行时测量，布局跟随实际安装的字体族，跨机器输出可能差零点几 pt。要逐
字节复现本仓库的快照，把 `GG_FONT_DIR` 指向受管字体目录（pixi 环境里例如
`$CONDA_PREFIX/fonts`）。

## 环境自检

先确认解释器与包：

```bash
python -c "import sys; print(sys.version)"   # 需要 3.12+
pip show gg4py
```

再跑下面的自检脚本：只依赖核心包，缺哪个 extra 就报哪个未安装，不抛错。

```python
import importlib.util
import sys

import gg4py

print("python:", sys.version.split()[0])
print("gg4py :", gg4py.__version__)
for extra, module in (("render", "skia"), ("data", "pandas"), ("diff", "PIL")):
    state = "已安装" if importlib.util.find_spec(module) else "未安装"
    print(f"extra {extra:<6} {state}（{module}）")
```

## 在仓库里开发 gg4py 本身

依赖、环境与任务全部走 pixi（`pixi.toml` 是唯一入口）：

```bash
pixi install
pixi run ggsave examples/heatmap/plot.py:plot my-first-plot.png
pixi run check    # lint + 测试 + 门禁 + viewer parity（CI 跑的同一条）
```

## 下一步

- [`index.md`](index.md)：指南总览、十分钟第一张图与全部页面；
- [`r-to-python.md`](r-to-python.md)：从 ggplot2 迁移过来的对照表；
- [`data.md`](data.md)：dict / pandas / Arrow 输入；
- [`export.md`](export.md)：`ggsave`、IR 与脚本执行的细节。