"""B3-LABEL-AVOID（SIL-1228）：沿路径文字布局的几何契约。

验收口径（计划 §6.7，T3）：

- 逐 glyph 一个锚点，锚点到**原始折线**的垂直距离等于 ``|offset_pt|``，误差
  不超过 0.5 pt（``--check`` 与这里的测试各量一遍）；
- 弧长位置单调、字距来自度量表（整段 advance 与逐字相加的差记在
  ``kerning_delta_pt``）；
- ``upright`` 的翻转规则：切线朝左时整段旋转 180° 并倒序排字，保证永远从左往右读。

坐标口径见 ``docs/notes/layout.md`` §10。角度是**IR 的逆时针角度**（页面 y
向下）：水平向右的路径是 0°，数据 y 递增（屏幕上向上）的 45° 斜线是 +45°。
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from ggcore.layout import TextPathError, textpath_layout

PANEL = (0.0, 10.0, 0.0, 10.0)
SIZE_PT = (288.0, 216.0)
#: 数据单位 → pt 的比例（x 轴：10 个单位铺 288 pt）。
SCALE_X = SIZE_PT[0] / (PANEL[1] - PANEL[0])


def glyphs(result) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    table = result.table
    return (
        np.asarray(table.column("x").values, dtype=np.float64),
        np.asarray(table.column("y").values, dtype=np.float64),
        np.asarray(table.column("angle").values, dtype=np.float64),
        np.asarray(table.column("arc_pt").values, dtype=np.float64),
    )


def to_pt(x: float, y: float) -> tuple[float, float]:
    # `panel` 的顺序是 (xmin, xmax, ymin, ymax)——与 ggplot_build 的
    # panel_params 一致，别按 (xmin, ymin, xmax, ymax) 拆。
    xmin, xmax, ymin, ymax = PANEL
    return (
        (x - xmin) / (xmax - xmin) * SIZE_PT[0],
        (ymax - y) / (ymax - ymin) * SIZE_PT[1],
    )


def distance_to_polyline(point: tuple[float, float], path: np.ndarray) -> float:
    """点到折线（pt）的最短距离——测试里独立实现，不共用布局内部的投影。"""
    starts = path[:-1]
    vectors = path[1:] - starts
    lengths = np.sum(vectors * vectors, axis=1)
    ratios = np.clip(
        np.sum((np.asarray(point) - starts) * vectors, axis=1)
        / np.where(lengths <= 0.0, 1.0, lengths),
        0.0,
        1.0,
    )
    feet = starts + vectors * ratios[:, None]
    return float(np.min(np.hypot(*(feet - point).T)))


def test_textpath_one_glyph_per_character() -> None:
    result = textpath_layout(
        [[0.0, 5.0], [10.0, 5.0]],
        "Hello",
        panel=PANEL,
        panel_size_pt=SIZE_PT,
    )
    assert result.kind == "textpath"
    assert result.table.nrows == 5
    assert list(result.table.column("label").values) == list("Hello")
    assert result.meta["n_glyphs"] == 5
    assert result.meta["n_labels"] == 1


def test_textpath_horizontal_path_is_unrotated_and_left_to_right() -> None:
    x, y, angle, _ = glyphs(
        textpath_layout([[0.0, 5.0], [10.0, 5.0]], "abc", panel=PANEL, panel_size_pt=SIZE_PT)
    )
    assert np.all(angle == 0.0)
    assert np.all(np.diff(x) > 0.0)
    assert np.allclose(y, 5.0)


def test_textpath_angle_follows_tangent_sign() -> None:
    """IR 角度逆时针、且按**版面**斜率算：面板 288×216 pt，对角线不是 45°。"""
    _, _, rising, _ = glyphs(
        textpath_layout([[0.0, 0.0], [10.0, 10.0]], "x", panel=PANEL, panel_size_pt=SIZE_PT)
    )
    _, _, falling, _ = glyphs(
        textpath_layout([[0.0, 10.0], [10.0, 0.0]], "x", panel=PANEL, panel_size_pt=SIZE_PT)
    )
    expected = math.degrees(math.atan2(SIZE_PT[1], SIZE_PT[0]))
    assert expected == pytest.approx(36.86989764584402)
    assert rising[0] == pytest.approx(expected, abs=1e-6)
    assert falling[0] == pytest.approx(-expected, abs=1e-6)


def test_textpath_upright_flips_reversed_path() -> None:
    """路径从右往左：默认把整段翻正（角度 0、仍从左往右读）。"""
    upright = textpath_layout([[10.0, 5.0], [0.0, 5.0]], "abc", panel=PANEL, panel_size_pt=SIZE_PT)
    x, _, angle, _ = glyphs(upright)
    assert np.all(np.diff(x) > 0.0)  # 视觉上仍是从左到右
    assert np.allclose(angle, 0.0)
    # 关掉 upright 就沿路径「倒着走」：角度 180°，x 随字符顺序递减。
    flipped = textpath_layout(
        [[10.0, 5.0], [0.0, 5.0]], "abc", panel=PANEL, panel_size_pt=SIZE_PT, upright=False
    )
    assert np.all(np.diff(glyphs(flipped)[0]) < 0.0)
    assert np.all(np.abs(glyphs(flipped)[2]) == pytest.approx(180.0))
    assert list(upright.table.column("label").values) == list("abc")


def test_textpath_anchor_sits_on_path_at_requested_offset() -> None:
    path = np.array([[0.0, 3.0], [4.0, 6.0], [8.0, 2.0], [10.0, 4.0]])
    offset = 3.0
    result = textpath_layout(
        path, "on the line", panel=PANEL, panel_size_pt=SIZE_PT, offset_pt=offset
    )
    x, y, _, _ = glyphs(result)
    line = np.array([to_pt(float(px), float(py)) for px, py in path])
    distances = [
        distance_to_polyline(to_pt(float(px), float(py)), line) for px, py in zip(x, y, strict=True)
    ]
    assert max(abs(distance - offset) for distance in distances) <= 0.5


def test_textpath_just_moves_the_whole_block() -> None:
    path = [[0.0, 5.0], [10.0, 5.0]]
    left = textpath_layout(path, "abc", panel=PANEL, panel_size_pt=SIZE_PT, just="left")
    centre = textpath_layout(path, "abc", panel=PANEL, panel_size_pt=SIZE_PT)
    right = textpath_layout(path, "abc", panel=PANEL, panel_size_pt=SIZE_PT, just="right")
    left_x = glyphs(left)[0]
    centre_x = glyphs(centre)[0]
    right_x = glyphs(right)[0]
    assert np.all(left_x < centre_x) and np.all(centre_x < right_x)
    # 只平移不缩放：三段的两两位移完全相同。
    shift_lc = centre_x - left_x
    shift_cr = right_x - centre_x
    assert np.allclose(shift_lc, shift_cr)
    # 左对齐时第一个 glyph 的中心就在自己的半个 advance 处。
    advance = left.meta["advance_pt"][0]
    first_half = (left_x[1] - left_x[0]) / 2.0
    assert left_x[0] - to_pt(0.0, 5.0)[0] == pytest.approx(first_half, abs=1e-6)
    assert advance > 0.0


def test_textpath_arc_lengths_are_monotone() -> None:
    result = textpath_layout(
        [[0.0, 0.0], [5.0, 5.0], [10.0, 0.0]],
        "wavy",
        panel=PANEL,
        panel_size_pt=SIZE_PT,
    )
    _, _, _, arc = glyphs(result)
    assert np.all(np.diff(arc) > 0.0)
    assert arc[0] > 0.0
    assert arc[-1] < float(result.meta["path_length_pt"])


def test_textpath_multiple_labels_are_laid_out_in_order() -> None:
    result = textpath_layout(
        [[0.0, 5.0], [10.0, 5.0]],
        ["first", "second"],
        panel=PANEL,
        panel_size_pt=SIZE_PT,
        gap_pt=4.0,
    )
    label_id = np.asarray(result.table.column("label_id").values, dtype=np.int64)
    assert set(label_id.tolist()) == {0, 1}
    x = glyphs(result)[0]
    assert x[label_id == 0].max() < x[label_id == 1].min()


def test_textpath_kerning_delta_records_per_glyph_vs_whole_string() -> None:
    result = textpath_layout(
        [[0.0, 5.0], [10.0, 5.0]], "AVATAR", panel=PANEL, panel_size_pt=SIZE_PT
    )
    deltas = np.asarray(result.meta["kerning_delta_pt"], dtype=np.float64)
    assert deltas.shape == (1,)
    # 逐字相加与整段量的差就是「没有 kerning」的代价：兜底表对 "AV" 这类
    # 字对有字偶调整，逐字累加会多出几个百分点。数值记进 meta，示例里报出来。
    assert 0.0 < deltas[0] < 0.1 * result.meta["advance_pt"][0]


def test_textpath_is_deterministic() -> None:
    path = [[0.0, 2.0], [3.0, 7.0], [9.0, 4.0]]
    first = textpath_layout(path, "deterministic", panel=PANEL, panel_size_pt=SIZE_PT)
    second = textpath_layout(path, "deterministic", panel=PANEL, panel_size_pt=SIZE_PT)
    for name in ("x", "y", "angle", "arc_pt"):
        assert np.array_equal(
            np.asarray(first.table.column(name).values),
            np.asarray(second.table.column(name).values),
        )


def test_textpath_rejects_label_longer_than_path() -> None:
    with pytest.raises(TextPathError, match="超过路径长度"):
        textpath_layout(
            [[0.0, 5.0], [0.2, 5.0]],
            "a much longer label than the path",
            panel=PANEL,
            panel_size_pt=SIZE_PT,
            size_pt=12.0,
        )


def test_textpath_rejects_degenerate_inputs() -> None:
    with pytest.raises(TextPathError):
        textpath_layout([[0.0, 0.0]], "x", panel=PANEL, panel_size_pt=SIZE_PT)
    with pytest.raises(TextPathError):
        textpath_layout([[1.0, 1.0], [1.0, 1.0]], "x", panel=PANEL, panel_size_pt=SIZE_PT)
    with pytest.raises(TextPathError):
        textpath_layout([], "x", panel=PANEL, panel_size_pt=SIZE_PT)
    with pytest.raises(TextPathError):
        textpath_layout([[0.0, 0.0], [1.0, 1.0]], "", panel=PANEL, panel_size_pt=SIZE_PT)
    with pytest.raises(TextPathError):
        textpath_layout(
            [[0.0, 0.0], [1.0, 1.0]],
            "x",
            panel=PANEL,
            panel_size_pt=SIZE_PT,
            just="middle",
        )


def test_textpath_offset_moves_glyphs_to_the_left_of_travel() -> None:
    """正偏移 = 行进方向左侧；屏幕 y 向下，向右走时左侧是上方。"""
    positive = textpath_layout(
        [[0.0, 5.0], [10.0, 5.0]], "x", panel=PANEL, panel_size_pt=SIZE_PT, offset_pt=4.0
    )
    negative = textpath_layout(
        [[0.0, 5.0], [10.0, 5.0]], "x", panel=PANEL, panel_size_pt=SIZE_PT, offset_pt=-4.0
    )
    assert glyphs(positive)[1][0] > 5.0  # 屏幕上方
    assert glyphs(negative)[1][0] < 5.0
