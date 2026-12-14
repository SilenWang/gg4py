"""SIL-1231：`geom_stream()` 的居中堆叠、平滑基线夹具与采样偏差实测。

验收（计划 §6.10 / 本 issue）：

- **基线曲线采样偏差 ≤ 0.15 pt**——本文件直接量，不是看图：把绘制用的折线顶点
  线性插值到 16 倍网格的参考曲线上，按 4×3 in 面板的 pt/单位折算；
- `mirror` 关于 0 严格对称、相邻带严格相接、高度非负；
- 平滑是**归一化核回归**（Nadaraya–Watson），用独立的数值积分参考核对；
- 堆叠顺序 = 首次出现顺序，重复 `(x, group)` 求和，缺失行丢弃；
- 渲染层：每组一个 `polygon`、顶点数 = 2 × `n_grid`，且顶点与实测带边界是
  同一条曲线的仿射像（量到的就是画出来的）；
- `position` 保持 `identity`（stream 是 geom，不是 position）；
- 跨进程两次构建 sha256 一致。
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
from ggcore.geom.scene import scene_from_plot
from ggcore.geom.stream import (
    STREAM_BANDWIDTH,
    STREAM_N_GRID,
    kernel_smooth,
    stack_heights,
    stream_bands,
    stream_grid,
)
from ggcore.plot import (
    aes,
    geom_stream,
    ggplot,
    scale_x_continuous,
    scale_y_continuous,
    theme_void,
)
from ggio.frame import to_column_table

ROOT = Path(__file__).resolve().parents[1]
SIZE = dict(width_in=4.0, height_in=3.0)
X_LIMITS = (0.0, 7.0)
Y_LIMITS = (-6.0, 6.0)
#: 4×3 in = 288×216 pt；y 跨度 12 个单位 → 18 pt / 单位。
Y_PT_PER_UNIT = 216.0 / (Y_LIMITS[1] - Y_LIMITS[0])

X = np.array([1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
GROUPS = {
    "a": [2.0, 3.0, 4.0, 3.0, 2.0, 1.0],
    "b": [1.0, 2.0, 2.5, 3.0, 3.5, 4.0],
    "c": [3.0, 2.5, 2.0, 1.5, 1.0, 0.5],
}
#: 每 x 的总高度（6 / 7.5 / 8.5 / 7.5 / 6.5 / 5.5）——`mirror` 的对称中心是 0。
ORDER = ("a", "b", "c")


def _flat() -> tuple[np.ndarray, np.ndarray, list[str]]:
    xs: list[float] = []
    ys: list[float] = []
    keys: list[str] = []
    for name in ORDER:
        for x, y in zip(X, GROUPS[name], strict=True):
            xs.append(float(x))
            ys.append(float(y))
            keys.append(name)
    return np.asarray(xs), np.asarray(ys), keys


def _rows() -> dict[str, list]:
    xs, ys, keys = _flat()
    return {"x": xs.tolist(), "y": ys.tolist(), "g": keys}


def _plot(**params: object) -> object:
    return (
        ggplot(to_column_table(_rows()), aes(x="x", y="y", fill="g"))
        + geom_stream(show_legend=False, **params)
        + scale_x_continuous(limits=X_LIMITS, expand=(0, 0))
        + scale_y_continuous(limits=Y_LIMITS, expand=(0, 0))
        + theme_void()
    )


def _nodes(scene: ir.Scene, kind: ir.NodeKind) -> list[ir.Node]:
    return [node for node in ir.walk(scene.root) if node.kind is kind]


def _bands(**kwargs: object):
    xs, ys, keys = _flat()
    return stream_bands(xs, ys, keys, **kwargs)


def test_stream_constants_are_pinned() -> None:
    """带宽与网格点数写死（计划 §6.10 要求参数固定默认值）。"""
    assert STREAM_BANDWIDTH == 0.06
    assert STREAM_N_GRID == 256


def test_stream_grid_spans_the_data_range_exactly() -> None:
    grid = stream_grid(X, n_grid=64)
    assert grid.size == 64
    assert grid[0] == float(X.min())
    assert grid[-1] == float(X.max())
    assert np.allclose(np.diff(grid), (X.max() - X.min()) / 63.0, rtol=0.0, atol=1e-12)


def _reference_smooth(
    grid: np.ndarray, xs: np.ndarray, ys: np.ndarray, bandwidth: float
) -> np.ndarray:
    """独立参考：在稠密网格上直接对分段线性插值做梯形积分（不截断核）。"""
    order = np.argsort(xs, kind="stable")
    unique, inverse = np.unique(xs[order], return_inverse=True)
    totals = np.bincount(inverse, weights=ys[order], minlength=unique.size)
    dense = np.linspace(unique[0], unique[-1], 40001)
    values = np.interp(dense, unique, totals)
    out = np.empty_like(grid)
    for index, point in enumerate(grid):
        weight = np.exp(-0.5 * ((point - dense) / bandwidth) ** 2)
        out[index] = np.trapezoid(values * weight, dense) / np.trapezoid(weight, dense)
    return out


def test_kernel_smooth_matches_an_independent_reference() -> None:
    """核回归 = 分段线性曲线在核下的加权平均：与稠密数值积分一致。"""
    xs = np.array([0.0, 1.0, 3.0, 4.0])
    ys = np.array([1.0, 4.0, 2.0, 3.0])
    grid = np.linspace(0.0, 4.0, 41)
    got = kernel_smooth(grid, xs, ys, bandwidth=0.8)
    want = _reference_smooth(grid, xs, ys, 0.8)
    np.testing.assert_allclose(got, want, rtol=0.0, atol=6e-3)


def test_kernel_smooth_sums_duplicate_x_and_drops_missing() -> None:
    grid = np.linspace(0.0, 2.0, 9)
    doubled = kernel_smooth(grid, [0.0, 1.0, 1.0, 2.0], [1.0, 2.0, 3.0, 1.0], bandwidth=0.4)
    merged = kernel_smooth(grid, [0.0, 1.0, 2.0], [1.0, 5.0, 1.0], bandwidth=0.4)
    np.testing.assert_allclose(doubled, merged, rtol=0.0, atol=1e-12)
    with_nan = kernel_smooth(grid, [0.0, np.nan, 2.0], [1.0, 99.0, 1.0], bandwidth=0.4)
    clean = kernel_smooth(grid, [0.0, 2.0], [1.0, 1.0], bandwidth=0.4)
    np.testing.assert_allclose(with_nan, clean, rtol=0.0, atol=1e-12)


def test_mirror_stack_is_centred_and_tiles_without_gaps() -> None:
    heights = np.array([[2.0, 3.0], [1.0, 1.0], [3.0, 2.0]])
    ymin, ymax = stack_heights(heights, center="mirror")
    # 关于 0 对称：最上面一条的上界 + 最下面一条的下界 == 0。
    np.testing.assert_allclose(ymax[0] + ymin[-1], 0.0, rtol=0.0, atol=1e-12)
    # 相邻带严格相接：第 i+1 条的上界 == 第 i 条的下界。
    for index in range(heights.shape[0] - 1):
        np.testing.assert_allclose(ymax[index + 1], ymin[index], rtol=0.0, atol=1e-12)
    # 带宽 = 输入高度，且第 1 组在最上面。
    np.testing.assert_allclose(ymax - ymin, heights, rtol=0.0, atol=1e-12)
    assert np.all(ymin[0] > ymin[-1])


def test_ridge_stack_starts_at_zero() -> None:
    heights = np.array([[2.0, 3.0], [1.0, 1.0]])
    ymin, ymax = stack_heights(heights, center="ridge")
    np.testing.assert_allclose(ymin[-1], 0.0, rtol=0.0, atol=1e-12)
    np.testing.assert_allclose(ymax[0], heights.sum(axis=0), rtol=0.0, atol=1e-12)


def test_stack_rejects_negative_heights_and_bad_centre() -> None:
    with pytest.raises(GeomError, match="不能为负"):
        stack_heights(np.array([[1.0, -1.0]]))
    with pytest.raises(GeomError, match="type"):
        stack_heights(np.array([[1.0, 2.0]]), center="proportional")
    with pytest.raises(GeomError, match="二维"):
        stack_heights(np.array([1.0, 2.0]))


def test_stream_bands_keeps_first_appearance_order_and_sums_duplicates() -> None:
    xs = np.array([1.0, 1.0, 2.0, 3.0, 1.0, 2.0, 3.0])
    ys = np.array([1.0, 2.0, 3.0, 1.0, 4.0, 5.0, 6.0])
    keys = ["b", "b", "b", "b", "a", "a", "a"]
    bands = stream_bands(xs, ys, keys)
    assert bands.groups == ("b", "a")
    assert bands.ymin.shape == (2, STREAM_N_GRID)
    # 同一 (x, group) 的多行相加：3 处的 b 组是 1 + 4 = 5。
    single = stream_bands(
        [1.0, 2.0, 3.0, 1.0, 2.0, 3.0], [3.0, 3.0, 1.0, 4.0, 5.0, 6.0], ["b"] * 3 + ["a"] * 3
    )
    np.testing.assert_allclose(bands.ymin, single.ymin, rtol=0.0, atol=1e-12)
    np.testing.assert_allclose(bands.ymax, single.ymax, rtol=0.0, atol=1e-12)


def test_stream_bands_rejects_bad_parameters() -> None:
    xs, ys, keys = _flat()
    with pytest.raises(GeomError, match="bandwidth"):
        stream_bands(xs, ys, keys, bandwidth=0.0)
    with pytest.raises(GeomError, match="n_grid"):
        stream_bands(xs, ys, keys, n_grid=1)
    with pytest.raises(GeomError, match="type"):
        stream_bands(xs, ys, keys, type="proportional")
    with pytest.raises(GeomError, match="跨度"):
        stream_bands([1.0, 1.0], [1.0, 2.0], ["a", "b"])
    with pytest.raises(GeomError, match="长度必须一致"):
        stream_bands([1.0, 2.0], [1.0], ["a", "b"])
    with pytest.raises(GeomError, match="没有数据"):
        stream_bands([np.nan, np.nan], [1.0, 2.0], ["a", "b"])


def test_stream_bands_tapers_nowhere_and_stays_finite() -> None:
    """端点用核回归归一化，不会被当成 0 拉低（与零填充核的差别）。"""
    bands = _bands(n_grid=129)
    assert np.all(np.isfinite(bands.ymin)) and np.all(np.isfinite(bands.ymax))
    heights = bands.ymax - bands.ymin
    assert float(heights.min()) >= 0.0
    # 每一组在两端都还是正的（不是被按到 0）。
    assert float(heights[:, 0].min()) > 0.0
    assert float(heights[:, -1].min()) > 0.0


def test_stream_sampling_deviation_is_within_015_pt() -> None:
    """绘制折线对同一平滑曲线的最大采样偏差 ≤ 0.15 pt（直接量）。"""
    coarse = _bands()
    # 参考曲线：16 倍网格的同一平滑（核回归与 n_grid 无关，所以这就是理想曲线）。
    reference = _bands(n_grid=STREAM_N_GRID * 16)
    inside = (reference.x >= coarse.x[0]) & (reference.x <= coarse.x[-1])
    worst = 0.0
    for index in range(len(coarse.groups)):
        for emitted, ideal in (
            (coarse.ymin[index], reference.ymin[index]),
            (coarse.ymax[index], reference.ymax[index]),
        ):
            drawn = np.interp(reference.x, coarse.x, emitted)
            worst = max(worst, float(np.max(np.abs(drawn[inside] - ideal[inside]))))
    error_pt = worst * Y_PT_PER_UNIT
    assert error_pt <= 0.15, f"基线采样偏差 {error_pt:.6f} pt > 0.15 pt"


def test_stream_deviation_shrinks_with_a_finer_grid() -> None:
    """采样偏差随网格加密单调下降（证明量到的是采样误差，不是模型差）。"""
    reference = _bands(n_grid=STREAM_N_GRID * 16)
    inside = (reference.x >= reference.x[0]) & (reference.x <= reference.x[-1])

    def worst(n_grid: int) -> float:
        coarse = _bands(n_grid=n_grid)
        inside_local = (reference.x >= coarse.x[0]) & (reference.x <= coarse.x[-1])
        values = []
        for index in range(len(coarse.groups)):
            drawn = np.interp(reference.x, coarse.x, coarse.ymin[index])
            values.append(
                float(np.max(np.abs(drawn[inside_local] - reference.ymin[index][inside_local])))
            )
        return max(values)

    assert worst(512) < worst(256)
    assert worst(1024) < worst(512)
    assert inside.any()


def test_stream_renderer_emits_one_polygon_per_group() -> None:
    scene = scene_from_plot(_plot(), **SIZE)
    polygons = _nodes(scene, ir.NodeKind.POLYGON)
    assert len(polygons) == len(ORDER)
    for polygon in polygons:
        points = np.asarray(polygon.bufs["points"])
        assert points.shape[0] == 2 * STREAM_N_GRID


def test_stream_polygons_are_an_affine_image_of_the_measured_bands() -> None:
    """画出来的顶点 == 实测带边界（同一曲线的平移 / 缩放）：量到的就是画到的。"""
    scene = scene_from_plot(_plot(), **SIZE)
    polygons = _nodes(scene, ir.NodeKind.POLYGON)
    bands = _bands()
    assert len(polygons) == len(bands.groups)
    data_x: list[float] = []
    data_y: list[float] = []
    page_x: list[float] = []
    page_y: list[float] = []
    for index, polygon in enumerate(polygons):
        points = np.asarray(polygon.bufs["points"])
        expected_y = np.concatenate((bands.ymin[index], bands.ymax[index][::-1]))
        expected_x = np.concatenate((bands.x, bands.x[::-1]))
        data_y.extend(expected_y.tolist())
        data_x.extend(expected_x.tolist())
        page_y.extend(points[:, 1].tolist())
        page_x.extend(points[:, 0].tolist())
    for data_axis, page_axis in ((data_x, page_x), (data_y, page_y)):
        slope, intercept = np.polyfit(np.asarray(data_axis), np.asarray(page_axis), 1)
        residual = np.max(
            np.abs((np.asarray(data_axis) * slope + intercept) - np.asarray(page_axis))
        )
        assert residual <= 1e-3, f"多边形顶点不是带边界的仿射像（残差 {residual:.6f} pt）"


def test_stream_position_stays_identity() -> None:
    """stream 是 geom，不是 position：`position` 保持 identity，也没有 position_stream。"""
    from ggcore import registry
    from ggcore.registry import GEOM_SPECS, POSITION_NAMES

    spec = GEOM_SPECS["stream"]
    assert spec.position == "identity"
    assert spec.stat == "identity"
    assert spec.required_aes == ("x", "y")
    assert "stream" not in POSITION_NAMES
    assert not hasattr(registry, "position_stream")
    assert registry.geom_stream is not None


def test_stream_legend_key_uses_polygon_glyph() -> None:
    from ggcore.legend_draw import default_key_glyph

    assert default_key_glyph("stream") == "polygon"


def test_stream_draws_nothing_for_empty_data() -> None:
    empty = to_column_table({"x": [], "y": [], "g": []})
    plot = (
        ggplot(empty, aes(x="x", y="y", fill="g"))
        + geom_stream()
        + scale_x_continuous(limits=X_LIMITS, expand=(0, 0))
        + scale_y_continuous(limits=Y_LIMITS, expand=(0, 0))
        + theme_void()
    )
    scene = scene_from_plot(plot, **SIZE)
    assert len(_nodes(scene, ir.NodeKind.POLYGON)) == 0


def test_stream_ir_is_identical_across_processes() -> None:
    script = textwrap.dedent(
        f"""
        import hashlib, sys
        sys.path.insert(0, {str(ROOT / "src")!r})
        from ggcore import ir
        from ggcore.geom.scene import scene_from_plot
        from ggcore.plot import (aes, geom_stream, ggplot, scale_x_continuous,
                                 scale_y_continuous, theme_void)
        from ggio.frame import to_column_table
        rows = {_rows()!r}
        plot = (
            ggplot(to_column_table(rows), aes(x="x", y="y", fill="g"))
            + geom_stream()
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
