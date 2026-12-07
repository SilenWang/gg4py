"""`ggsave` 命令行 —— pip 安装出来的入口，等价于 `pixi run ggsave`。

    ggsave examples/heatmap/plot.py:plot my-first-plot.png

参数解析与出图都在 `ggskia.cli.ggsave:main`；这里只多一层：`ggskia` 在 import
时就拉起 skia-python，没装 `render` extras 的环境要在入口处得到
`pip install 'gg4py[render]'`，而不是 skia 的 ModuleNotFoundError traceback。
"""

from __future__ import annotations

import sys

_RENDER_STACK = frozenset({"skia", "uharfbuzz"})


def main(argv: list[str] | None = None) -> int:
    """运行一条 `ggsave`；渲染栈缺席时打印与 `gg4py.ggsave` 相同的修复提示。"""
    try:
        from ggskia.cli.ggsave import main as ggsave_main
    except ModuleNotFoundError as exc:
        if exc.name not in _RENDER_STACK:
            raise
        from ggcore.io import NO_BACKEND_MESSAGE

        print(f"ggcore ggsave: {NO_BACKEND_MESSAGE}", file=sys.stderr)
        return 2
    return ggsave_main(argv)
