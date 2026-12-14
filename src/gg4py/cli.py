"""`ggsave` 命令行 —— pip 安装出来的入口，等价于 `pixi run ggsave`。

    ggsave examples/heatmap/plot.py:plot my-first-plot.png
    ggsave plot_module:plot out.png        # 模块名从当前目录找，同 `python -m`

参数解析与出图都复用 `ggskia.cli.ggsave`，这里只补两处 console script 与
`python -m` 的差别：

1. **cwd 进 `sys.path`**：console script 的 `sys.path[0]` 是 `venv/bin`，
   `python -m` 才是 cwd。不补的话 README 的 `plot_module:plot` 形态只能靠
   `PYTHONPATH` 才导入得到。
2. **没装 `render` extras 也能用**：`ggskia` 在 import 时就拉起 skia-python，
   直连 `ggskia.cli.ggsave:main` 会在 argparse 之前抛 ModuleNotFoundError。
   渲染栈缺席时按文件直接装载那个模块：解析、`.ggir.cbor` / `.ir.json` 导出
   都不依赖 skia，PNG / SVG / PDF 则由 `ggcore.io` 报出 stage 1 的
   `pip install 'gg4py[render]'` 提示。
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path
from types import ModuleType

#: 只有这两个包的缺席算「没装 render extras」；`ggskia` 自己的 bug 照旧抛出。
_RENDER_STACK = frozenset({"skia", "uharfbuzz"})


def _cli_module_without_skia() -> ModuleType:
    """不执行 `ggskia/__init__.py`（它 import skia）地装载 CLI 模块。

    `find_spec("ggskia")` 只看路径、不执行父包；`ggskia.cli.ggsave` 自己只
    import `ggcore`，所以按文件装载在纯核心安装里也能跑。
    """
    package = importlib.util.find_spec("ggskia")
    if package is None or not package.submodule_search_locations:
        raise ModuleNotFoundError("No module named 'ggskia'", name="ggskia")
    path = Path(next(iter(package.submodule_search_locations))) / "cli" / "ggsave.py"
    spec = importlib.util.spec_from_file_location("gg4py_ggsave_cli", path)
    if spec is None or spec.loader is None:  # pragma: no cover - 只有读不了时才发生
        raise ModuleNotFoundError("No module named 'ggskia.cli.ggsave'", name="ggskia")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _cli_module() -> ModuleType:
    """优先正常 import（顺带注册渲染后端），缺 extras 时退回纯文件装载。"""
    try:
        import ggskia.cli.ggsave as module
    except ModuleNotFoundError as exc:
        if exc.name not in _RENDER_STACK:
            raise
        return _cli_module_without_skia()
    return module


def main(argv: list[str] | None = None) -> int:
    """运行一条 `ggsave`；与 `python -m ggskia.cli.ggsave` 同参数、同输出。"""
    # 与 `python -m` 对齐：console script 的 sys.path[0] 是脚本目录，不是 cwd。
    cwd = os.getcwd()
    if cwd not in sys.path:
        sys.path.insert(0, cwd)
    return _cli_module().main(argv)
