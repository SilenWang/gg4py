"""SIL-1221：`geom_bump()` 的 ggbump 逐段 logistic 夹具与确定性。

参考实现是 `ggbump::geom_bump()` → `StatBump` → `rank_sigmoid()` →
`sigmoid(smooth = 8, n = 100)`：每对相邻控制点之间是一条 logistic S 曲线，
段端在 `s = ±8`，所以曲线**渐近**经过控制点（端点差 = 段差 × 0.000335），
段与段之间保留重复端点。这里固定四条验收口径：

1. **与 ggbump 公式逐点一致**：本实现的顶点与独立写出的 `sigmoid()` 参考数组
   完全相等（`atol = 1e-12`）；
2. **对 logistic 参考曲线最大 |Δy| ≤ 0.15 pt**：把 100 点/段的折线插值到
   2000 点/段的解析 logistic 参考线上，按 4×3 in 面板的 36 pt/单位折算；
3. **控制点误差 ≤ 0.15 pt**：控制点处最近的顶点与 `y_i` 的差；
4. **跨进程确定性**：两个不同 `PYTHONHASHSEED` 的子进程构建 IR，sha256 相同。

另外覆盖不越界、行序无关与参数校验。
"""

from __future__ import annotations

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
#: 交替上下、段差很大的一组名次（审计用的最坏排列）。
Y = np.array([4.0, 1.0, 5.0, 2.0, 6.0, 3.0])


def _ggbump_reference(
    x: np.ndarray,
    y: np.ndarray,
    *,
    smooth: float = BUMP_SMOOTH,
    n: int = SAMPLES_PER_SEGMENT,
) -> tuple[np.ndarray, np.ndarray]:
    """独立复刻 ggbump `rank_sigmoid()` 的拼接（不做端点去重）。"""
    xs: list[np.ndarray] = []
    ys: list[np.ndarray] = []
    for index in range(x.size - 1):
        s = np.linspace(-smooth, smooth, n)
        weight = np.exp(s) / (np.exp(s) + 1.0)
        xs.append((s + smooth) / (smooth * 2.0) * (x[index + 1] - x[index]) + x[index])
        ys.append(weight * (y[index + 1] - y[index]) + y[index])
    return np.concatenate(xs), np.concatenate(ys)


def _analytic_reference(grid: np.ndarray, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """解析 logistic 参考：逐段把 x 映射回 `s ∈ [-smooth, smooth]`。"""
    values = np.empty_like(grid)
    for index in range(x.size - 1):
        mask = (grid >= x[index]) & (grid <= x[index + 1])
        ratio = (grid[mask] - x[index]) / (x[index + 1] - x[index])
        s = ratio * 2.0 * BUMP_SMOOTH - BUMP_SMOOTH
        values[mask] = np.exp(s) / (np.exp(s) + 1.0) * (y[index + 1] - y[index]) + y[index]
    return values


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
    """ggbump 的 smooth=8 / n=100 写死（计划 §5.7 要求记档）。"""
    assert BUMP_SMOOTH == 8.0
    assert SAMPLES_PER_SEGMENT == 100


def test_bump_matches_ggbump_sigmoid_point_for_point() -> None:
    xs, ys = bump_curve(X, Y)
    reference_x, reference_y = _ggbump_reference(X, Y)
    assert xs.size == (X.size - 1) * SAMPLES_PER_SEGMENT
    np.testing.assert_allclose(xs, reference_x, rtol=0.0, atol=1e-12)
    np.testing.assert_allclose(ys, reference_y, rtol=0.0, atol=1e-12)


def test_bump_logistic_deviation_is_within_015_pt() -> None:
    """100 点/段的折线插值到 2000 点/段的解析 logistic，最大 |Δy| ≤ 0.15 pt。"""
    grid = np.linspace(X[0], X[-1], 2000)
    reference = _analytic_reference(grid, X, Y)
    sampled_x, sampled_y = bump_curve(X, Y)
    error_pt = float(np.max(np.abs(np.interp(grid, sampled_x, sampled_y) - reference))) * (
        Y_PT_PER_UNIT
    )
    assert error_pt <= 0.15, f"bump 对 logistic 参考的偏差 {error_pt:.6f} pt > 0.15 pt"


def test_bump_meets_every_control_point_within_015_pt() -> None:
    """logistic 端点是渐近的：控制点处最近顶点与 y_i 的差 ≤ 0.15 pt。"""
    xs, ys = bump_curve(X, Y)
    offsets = []
    for cx, cy in zip(X, Y, strict=True):
        near = ys[np.isclose(xs, cx, rtol=0.0, atol=1e-12)]
        assert near.size >= 1
        offsets.append(float(np.min(np.abs(near - cy))))
    assert max(offsets) * Y_PT_PER_UNIT <= 0.15
    # ggbump 的端点差上限：段差 × 1/(1+e^8)（名次差最大 5）。
    assert max(offsets) <= 5.0 / (1.0 + np.exp(BUMP_SMOOTH))


def test_bump_does_not_overshoot_the_rank_range() -> None:
    _, ys = bump_curve(X, Y)
    assert float(ys.min()) >= Y.min() - 0.002
    assert float(ys.max()) <= Y.max() + 0.002


def test_bump_curve_is_order_independent() -> None:
    shuffled = np.array([3.0, 0.0, 5.0, 1.0, 4.0, 2.0], dtype=np.int64)
    xs, ys = bump_curve(X[shuffled], Y[shuffled])
    reference_x, reference_y = bump_curve(X, Y)
    np.testing.assert_array_equal(xs, reference_x)
    np.testing.assert_array_equal(ys, reference_y)


def test_bump_keeps_duplicate_endpoints_between_segments() -> None:
    xs, _ = bump_curve(X, Y)
    # 段与段在内部 4 个控制点处各拼接一次，x 非降序且恰有 4 个重复点。
    assert np.all(np.diff(xs) >= 0.0)
    assert int(np.count_nonzero(np.diff(xs) == 0.0)) == X.size - 2


def test_bump_curve_rejects_duplicate_x_and_bad_parameters() -> None:
    with pytest.raises(GeomError, match="互不相同"):
        bump_curve([1.0, 1.0, 2.0], [1.0, 2.0, 3.0])
    with pytest.raises(GeomError, match="至少需要 2 个控制点"):
        bump_curve([1.0], [1.0])
    with pytest.raises(GeomError, match="smooth"):
        bump_curve([1.0, 2.0], [1.0, 2.0], smooth=0.0)
    with pytest.raises(GeomError, match="samples"):
        bump_curve([1.0, 2.0], [1.0, 2.0], samples=1)


def test_bump_renderer_emits_one_logistic_polyline_per_group() -> None:
    scene = scene_from_plot(_plot(), **SIZE)
    polylines = _nodes(scene, ir.NodeKind.POLYLINE)
    assert len(polylines) == 1
    points = np.asarray(polylines[0].bufs["points"])
    assert points.shape[0] == (X.size - 1) * SAMPLES_PER_SEGMENT
    # 页面坐标是 y 向下的：x 非降序，曲线不会回头。
    assert np.all(np.diff(points[:, 0]) >= 0.0)


def test_bump_legend_key_uses_path_glyph() -> None:
    from ggcore.legend_draw import default_key_glyph

    assert default_key_glyph("bump") == "path"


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
