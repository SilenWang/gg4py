"""SIL-1211 · 等价 geom 写法，行 16（sil1209-eq-beeswarm-grouped）。

定义在 `examples/sil1209/eq_geoms.py` 的 `plot_16()`，与参考图共用同一份
几何数据；R 侧只用核心 geom，见 `examples/sil1209/gen_refs.R`。
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "examples"))

from sil1209.eq_geoms import plot_16 as _plot

SIZE = [4, 3]


def build():
    return {"plot": _plot(), "size": SIZE}
