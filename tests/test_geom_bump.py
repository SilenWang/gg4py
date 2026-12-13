"""SIL-1221：`geom_bump()` 的 xspline 等价实现与确定性夹具。

`ggbump::geom_bump()` 在 R 侧用 `grid::xsplineGrob(shape = 1)` 平滑；本仓库用
cardinal 三次 Hermite（同一族曲线）实现。这里固定三条验收口径：

1. **穿过控制点**：插值曲线在每个控制点处 `y == y_i`（xspline 的定义性质）；
2. **采样误差 ≤ 0.15 pt**：`samples = 32` 的折线与细采样参考线在同一 x 网格上
   的最大 y 偏差，按 4×3 in 面板的 36 pt/单位折算后不超过 0.15 pt；
3. **跨进程确定性**：同一份数据在两个不同 `PYTHONHASHSEED` 的子进程里构建，
   `.ggir.cbor` 的 sha256 相同。

另外覆盖参数校验（重复 x / 少于两点 / 负 smooth）与行序无关性。
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import numpy as np
import pytest

from ggcore import ir
from ggcore.geom.base import GeomError
from ggcore.geom.bump import BUMP_SMOOTH, SAMPLES_PER_SEGMENT, bump_curve
from ggcore.geom.scene import scene_from_plot
from ggcore.plot import (
    aes,
    geom_bump,
    ggplot,
    scale_x_continuous,
    scale_y_continuous,
    theme_void,
)
from ggio.frame import to_column_table

ROOT = Path(__file__).resolve().parents[1]
SIZE = dict(width_in=4.0, height_in=3.0)
#: 4×3 in = 288×216 pt；x / y 都是 6 个单位跨度，y 每单位 36 pt。
X_LIMITS = (0.5, 6.5)
Y_LIMITS = (0.5, 6.5)
Y_PT_PER_UNIT = 216.0 / (Y_LIMITS[1] - Y_LIMITS[0])

X = np.array([1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
#: 交替上下、曲率很大的一组名次（逐点排列里采样误差最大的一类）。
Y = np.array([4.0, 1.0, 5.0, 2.0, 6.0, 3.0])


def _plot(y: np.ndarray = Y, *, colour: str | None = None) -> object:
    data = {"x": X.tolist(), "y": y.tolist()}
    mapping = {"x": "x", "y": "y"}
    if colour is not None:
        data["g"] = [colour] * X.size
        mapping["colour"] = "g"
    return (
        ggplot(to_column_table(data), aes(**mapping))
        + geom_bump()
        + scale_x_continuous(limits=X_LIMITS, expand=(0, 0))
        + scale_y_continuous(limits=Y_LIMITS, expand=(0, 0))
        + theme_void()
    )


def _nodes(scene: ir.Scene, kind: ir.NodeKind) -> list[ir.Node]:
    return [node for node in ir.walk(scene.root) if node.kind is kind]


def test_bump_constants_are_pinned() -> None:
    """平滑与采样步长写死（计划 §5.7 要求记档，不允许随环境自适应）。"""
    assert BUMP_SMOOTH == 1.0
    assert SAMPLES_PER_SEGMENT == 32


def test_bump_curve_passes_through_every_control_point() -> None:
    xs, ys = bump_curve(X, Y)
    assert xs.size == (X.size - 1) * SAMPLES_PER_SEGMENT + 1
    # 每个控制点的 x 都在顶点里，且对应 y 与输入完全相等（只差浮点舍入）。
    for cx, cy in zip(X, Y, strict=True):
        index = int(np.flatnonzero(np.isclose(xs, cx, rtol=0.0, atol=1e-12))[0])
        assert ys[index] == pytest.approx(cy, abs=1e-12)


def test_bump_curve_x_is_strictly_increasing() -> None:
    xs, _ = bump_curve(X, Y)
    assert np.all(np.diff(xs) > 0.0)


def test_bump_sampling_error_is_within_015_pt() -> None:
    """16/32/64 段采样 vs 细采样参考线；默认步长必须落在 0.15 pt 内。"""
    grid = np.linspace(X[0], X[-1], 4000)
    reference_x, reference_y = bump_curve(X, Y, samples=2048)
    reference = np.interp(grid, reference_x, reference_y)
    sampled_x, sampled_y = bump_curve(X, Y, samples=SAMPLES_PER_SEGMENT)
    error_pt = float(np.max(np.abs(np.interp(grid, sampled_x, sampled_y) - reference))) * (
        Y_PT_PER_UNIT
    )
    assert error_pt <= 0.15, f"bump 采样误差 {error_pt:.4f} pt > 0.15 pt"


def test_bump_curve_is_order_independent() -> None:
    shuffled = np.array([3.0, 0.0, 5.0, 1.0, 4.0, 2.0], dtype=np.int64)
    xs, ys = bump_curve(X[shuffled], Y[shuffled])
    reference_x, reference_y = bump_curve(X, Y)
    np.testing.assert_array_equal(xs, reference_x)
    np.testing.assert_array_equal(ys, reference_y)


def test_bump_curve_rejects_duplicate_x_and_short_input() -> None:
    with pytest.raises(GeomError, match="互不相同"):
        bump_curve([1.0, 1.0, 2.0], [1.0, 2.0, 3.0])
    with pytest.raises(GeomError, match="至少需要 2 个控制点"):
        bump_curve([1.0], [1.0])
    with pytest.raises(GeomError, match="smooth"):
        bump_curve([1.0, 2.0], [1.0, 2.0], smooth=-1.0)
    with pytest.raises(GeomError, match="samples"):
        bump_curve([1.0, 2.0], [1.0, 2.0], samples=0)


def test_bump_renderer_emits_one_smoothed_polyline_per_group() -> None:
    scene = scene_from_plot(_plot(), **SIZE)
    polylines = _nodes(scene, ir.NodeKind.POLYLINE)
    assert len(polylines) == 1
    points = np.asarray(polylines[0].bufs["points"])
    assert points.shape[0] == (X.size - 1) * SAMPLES_PER_SEGMENT + 1
    # 页面坐标是 y 向下的：一条 x 单调的 bump 曲线在屏幕上不会回头。
    assert np.all(np.diff(points[:, 0]) > 0.0)


def test_bump_legend_key_uses_path_glyph() -> None:
    from ggcore.legend_draw import default_key_glyph

    assert default_key_glyph("bump") == "path"


def _sha_of_bump_scene() -> str:
    scene = scene_from_plot(_plot(colour="a"), **SIZE)
    return hashlib.sha256(ir.encode(scene)).hexdigest()


def test_bump_ir_is_identical_across_processes() -> None:
    """计划 §5.7：跨进程两次构建 sha256 一致（采样步长不许依赖哈希序）。"""
    script = textwrap.dedent(
        f"""
        import hashlib, sys
        sys.path.insert(0, {str(ROOT / "src")!r})
        from ggcore import ir
        from ggcore.geom.scene import scene_from_plot
        from ggcore.plot import (aes, geom_bump, ggplot, scale_x_continuous,
                                 scale_y_continuous, theme_void)
        from ggio.frame import to_column_table
        x = {X.tolist()!r}
        y = {Y.tolist()!r}
        plot = (
            ggplot(to_column_table({{"x": x, "y": y, "g": ["a"] * len(x)}}),
                   aes(x="x", y="y", colour="g"))
            + geom_bump()
            + scale_x_continuous(limits={X_LIMITS!r}, expand=(0, 0))
            + scale_y_continuous(limits={Y_LIMITS!r}, expand=(0, 0))
            + theme_void()
        )
        scene = scene_from_plot(plot, width_in=4.0, height_in=3.0)
        print(hashlib.sha256(ir.encode(scene)).hexdigest())
        """
    )
    digests = []
    for seed in ("0", "1"):
        env = {**os.environ, "PYTHONHASHSEED": seed, "PYTHONPATH": str(ROOT / "src")}
        result = subprocess.run(
            [sys.executable, "-c", script],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        digests.append(result.stdout.strip())
    assert digests[0] == digests[1]
