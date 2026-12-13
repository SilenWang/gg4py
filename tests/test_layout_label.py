"""B3-LABEL-AVOID（SIL-1228）：标签避让布局的几何契约。

验收口径（计划 §6.7，T3）：

- 标签 bbox **两两不重叠**，且留 1 pt 余量；布局自己的 ``meta`` 与测试里独立
  复算的 bbox 两条路都要过（不许只信实现自己报的数）；
- 收紧不动时如实置 ``converged = False`` 并报出残余重叠，不静默返回「已收敛」；
- 确定性：同一输入两次调用（含子进程）结果逐位相同——ggrepel 3 类位置随机的
  行为在 T3 下不比，所以「同输入同输出」是本模块自己的硬约束。

坐标口径见 ``docs/notes/layout.md`` §9：``panel`` 是含 expand 的
``panel_params.x_range`` / ``y_range``，``panel_size_pt`` 是面板物理尺寸。
"""

from __future__ import annotations

import hashlib
import math
import pathlib
import subprocess
import sys
import textwrap

import numpy as np
import pytest

from ggcore.layout import LabelError, label_sizes, repel_labels

PANEL = (0.0, 10.0, 0.0, 10.0)
SIZE_PT = (288.0, 216.0)


class FakeMetrics:
    """只用固定 em 宽度的假度量：让 bbox 断言不依赖字体表。"""

    def __init__(self, em: float = 0.5) -> None:
        self.em = em

    def strwidth(
        self, text: str, *, fontsize: float, cex: float = 1.0, font: str = "sans"
    ) -> float:
        del font
        return self.em * float(fontsize) * float(cex) * len(str(text)) / 72.0

    def strheight(
        self, text: str, *, fontsize: float, cex: float = 1.0, font: str = "sans"
    ) -> float:
        del text, font
        return 0.72 * float(fontsize) * float(cex) / 72.0

    def descent(self, *, fontsize: float, cex: float = 1.0, font: str = "sans") -> float:
        del font
        return 0.22 * float(fontsize) * float(cex) / 72.0


def boxes(result, metrics=None, size_pt: float = SIZE_PT[0]) -> np.ndarray:
    """独立复算每个标签的 ``(cx, cy, half_w, half_h)``（pt，y 向下）。

    刻意**不**调用布局内部的任何函数：从 ``table`` 的 ``x`` / ``y`` / ``angle``
    与 ``bounds`` 反推，避免实现里的符号错误被同一份代码掩盖。
    """
    table = result.table
    width, height = result.meta["panel_size_pt"]
    xmin, ymin, xmax, ymax = result.bounds
    scale_x = width / (xmax - xmin)
    scale_y = height / (ymax - ymin)
    widths, heights = label_sizes(
        table.column("label").values,
        size_pt=float(result.meta["size_pt"]),
        metrics=metrics,
    )
    angles = np.radians(np.asarray(table.column("angle").values, dtype=np.float64))
    half_w = (widths * np.abs(np.cos(angles)) + heights * np.abs(np.sin(angles))) / 2.0
    half_h = (widths * np.abs(np.sin(angles)) + heights * np.abs(np.cos(angles))) / 2.0
    cx = (np.asarray(table.column("x").values, dtype=np.float64) - xmin) * scale_x
    cy = (ymax - np.asarray(table.column("y").values, dtype=np.float64)) * scale_y
    return np.column_stack([cx, cy, half_w, half_h])


def min_gap(result, margin_pt: float = 1.0, metrics=None) -> tuple[float, int]:
    """外扩半格余量后两两比较：返回 (最小间隙 pt, 重叠对数)。"""
    box = boxes(result, metrics)
    worst = math.inf
    overlaps = 0
    for left in range(box.shape[0]):
        for right in range(left + 1, box.shape[0]):
            pen_x = box[left, 2] + box[right, 2] + margin_pt - abs(box[left, 0] - box[right, 0])
            pen_y = box[left, 3] + box[right, 3] + margin_pt - abs(box[left, 1] - box[right, 1])
            if pen_x > 0.0 and pen_y > 0.0:
                overlaps += 1
                worst = min(worst, -min(pen_x, pen_y))
            else:
                worst = min(worst, math.hypot(max(-pen_x, 0.0), max(-pen_y, 0.0)))
    return worst, overlaps


# ---------------------------------------------------------------------------
# 度量
# ---------------------------------------------------------------------------


def test_label_sizes_scales_with_font_size() -> None:
    small, _ = label_sizes(["hello"], size_pt=10.0, metrics=FakeMetrics())
    large, _ = label_sizes(["hello"], size_pt=20.0, metrics=FakeMetrics())
    assert large[0] == pytest.approx(2.0 * small[0])


def test_label_sizes_empty_label_is_zero() -> None:
    widths, heights = label_sizes(["", "x"], metrics=FakeMetrics())
    assert widths[0] == 0.0 and heights[0] == 0.0
    assert widths[1] > 0.0 and heights[1] > 0.0


def test_label_sizes_height_includes_descent() -> None:
    cap_only = label_sizes(["gy"], metrics=FakeMetrics(), descent=False)[1][0]
    with_descent = label_sizes(["gy"], metrics=FakeMetrics(), descent=True)[1][0]
    assert cap_only == pytest.approx(0.72 * 10.99)
    assert with_descent == pytest.approx(cap_only + 0.22 * 10.99)


def test_label_sizes_rejects_non_positive_size() -> None:
    with pytest.raises(LabelError):
        label_sizes(["x"], size_pt=0.0)
    with pytest.raises(LabelError):
        label_sizes(["x"], size_pt=float("nan"))


# ---------------------------------------------------------------------------
# 避让：核心不变量
# ---------------------------------------------------------------------------


def test_repel_four_crowded_labels_do_not_overlap() -> None:
    result = repel_labels(
        [5.0, 5.0, 5.0, 5.0],
        [5.0, 5.0, 5.0, 5.0],
        ["alpha", "bravo", "charlie", "delta"],
        panel=PANEL,
        panel_size_pt=SIZE_PT,
        metrics=FakeMetrics(),
    )
    assert result.kind == "repel"
    assert bool(result.meta["converged"])
    assert int(result.meta["iterations"]) <= 200
    gap, overlaps = min_gap(result, metrics=FakeMetrics())
    assert overlaps == 0
    assert gap >= -1e-9
    assert result.meta["max_overlap_pt"] == 0.0


def test_repel_keeps_every_label_inside_the_panel() -> None:
    result = repel_labels(
        [0.0, 10.0, 0.0, 10.0, 5.0],
        [0.0, 10.0, 10.0, 0.0, 5.0],
        ["corner", "corner", "corner", "corner", "middle"],
        panel=PANEL,
        panel_size_pt=SIZE_PT,
        point_padding_pt=0.0,
        metrics=FakeMetrics(),
    )
    box = boxes(result, FakeMetrics())
    width, height = result.meta["panel_size_pt"]
    assert (box[:, 0] - box[:, 2]).min() >= -1e-9
    assert (box[:, 1] - box[:, 3]).min() >= -1e-9
    assert (box[:, 0] + box[:, 2]).max() <= width + 1e-9
    assert (box[:, 1] + box[:, 3]).max() <= height + 1e-9


def test_repel_leaders_only_for_displaced_labels() -> None:
    result = repel_labels(
        [1.0, 9.0],
        [1.0, 9.0],
        ["left", "right"],
        panel=PANEL,
        panel_size_pt=SIZE_PT,
        metrics=FakeMetrics(),
    )
    leaders = result.layer("leaders")
    shifted = np.asarray(result.table.column("shift_pt").values, dtype=np.float64)
    moved = shifted > float(result.meta.get("leader_min_pt", 1.5))
    assert leaders.nrows == int(moved.sum())
    # 引线从原始锚点连到 bbox 边缘，所以一定有一个端点在锚点上。
    assert np.allclose(
        np.asarray(leaders.column("x").values, dtype=np.float64),
        np.asarray(result.table.column("anchor_x").values, dtype=np.float64)[moved],
    )


def test_repel_anchor_first_direction_is_unchanged_when_room() -> None:
    """空场面板上第一个标签仍会被推离锚点（留 point padding），方向朝右。"""
    result = repel_labels(
        [1.0],
        [5.0],
        ["only"],
        panel=PANEL,
        panel_size_pt=SIZE_PT,
        metrics=FakeMetrics(),
    )
    assert float(result.table.column("x").values[0]) > 1.0
    assert float(result.table.column("y").values[0]) == pytest.approx(5.0)


def test_repel_reports_failure_instead_of_faking_convergence() -> None:
    """面板放不下：给 0 轮松弛，必须如实置 ``converged = False``。"""
    labels = ["a very long label"] * 12
    result = repel_labels(
        np.linspace(0.0, 1.0, 12),
        np.full(12, 0.5),
        labels,
        panel=(0.0, 1.0, 0.0, 1.0),
        panel_size_pt=(40.0, 40.0),
        max_iterations=0,
        max_rings=1,
        metrics=FakeMetrics(em=0.9),
    )
    assert bool(result.meta["converged"]) is False
    assert float(result.meta["max_overlap_pt"]) > 0.0
    assert int(result.meta["iterations"]) == 0


def test_repel_rotated_labels_use_rotated_bbox() -> None:
    flat = repel_labels(
        [5.0, 5.0],
        [5.0, 6.0],
        ["wide label", "wide label"],
        panel=PANEL,
        panel_size_pt=SIZE_PT,
        metrics=FakeMetrics(),
    )
    tilted = repel_labels(
        [5.0, 5.0],
        [5.0, 6.0],
        ["wide label", "wide label"],
        panel=PANEL,
        panel_size_pt=SIZE_PT,
        angle=[90.0, 90.0],
        metrics=FakeMetrics(),
    )
    gap_flat, flat_overlaps = min_gap(flat, metrics=FakeMetrics())
    gap_tilted, tilted_overlaps = min_gap(tilted, metrics=FakeMetrics())
    assert flat_overlaps == 0 and tilted_overlaps == 0
    assert gap_flat >= -1e-9 and gap_tilted >= -1e-9
    # 旋转 90° 后框的纵向半高变成整段字宽，两个标签必须让得更远。
    assert gap_tilted < gap_flat


def test_repel_output_table_columns() -> None:
    result = repel_labels(
        [1.0, 2.0],
        [1.0, 2.0],
        ["a", "b"],
        panel=PANEL,
        panel_size_pt=SIZE_PT,
        metrics=FakeMetrics(),
    )
    assert result.table.names == (
        "x",
        "y",
        "label",
        "angle",
        "shift_pt",
        "moved",
        "anchor_x",
        "anchor_y",
    )
    assert result.meta["margin_pt"] == 1.0
    assert result.meta["size_pt"] == pytest.approx(10.99)


def test_repel_is_deterministic_across_processes() -> None:
    """子进程重算同一份输入：sha256 必须一致（没有 RNG、没有字典序漂移）。"""
    src = pathlib.Path(__file__).resolve().parents[1] / "src"
    script = textwrap.dedent(
        f"""
        import hashlib, sys
        sys.path.insert(0, {str(src)!r})
        import numpy as np
        from ggcore.layout import repel_labels

        result = repel_labels(
            [1.0, 1.4, 2.0, 2.5, 3.0, 3.3, 4.0, 4.2],
            [1.0, 1.3, 2.0, 2.2, 3.0, 3.4, 4.0, 4.6],
            ["one", "two", "three", "four", "five", "six", "seven", "eight"],
            panel=(0.0, 5.0, 0.0, 5.0),
            panel_size_pt=(288.0, 216.0),
        )
        payload = np.ascontiguousarray(
            np.column_stack(
                [result.table.column(name).values for name in ("x", "y", "shift_pt")]
            ),
            dtype=np.float64,
        )
        print(hashlib.sha256(payload.tobytes()).hexdigest())
        """
    )
    digests = {
        subprocess.run(
            [sys.executable, "-c", script],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        for _ in range(2)
    }
    assert len(digests) == 1

    result = repel_labels(
        [1.0, 1.4, 2.0, 2.5, 3.0, 3.3, 4.0, 4.2],
        [1.0, 1.3, 2.0, 2.2, 3.0, 3.4, 4.0, 4.6],
        ["one", "two", "three", "four", "five", "six", "seven", "eight"],
        panel=(0.0, 5.0, 0.0, 5.0),
        panel_size_pt=(288.0, 216.0),
    )
    payload = np.ascontiguousarray(
        np.column_stack([result.table.column(name).values for name in ("x", "y", "shift_pt")]),
        dtype=np.float64,
    )
    assert hashlib.sha256(payload.tobytes()).hexdigest() == digests.pop()


# ---------------------------------------------------------------------------
# 入参校验
# ---------------------------------------------------------------------------


def test_repel_rejects_mismatched_lengths() -> None:
    with pytest.raises(LabelError):
        repel_labels([1.0, 2.0], [1.0], ["a", "b"], panel=PANEL, panel_size_pt=SIZE_PT)
    with pytest.raises(LabelError):
        repel_labels([1.0], [1.0], ["a", "b"], panel=PANEL, panel_size_pt=SIZE_PT)


def test_repel_rejects_bad_panel() -> None:
    with pytest.raises(LabelError):
        repel_labels([1.0], [1.0], ["a"], panel=(0.0, 0.0, 0.0, 1.0), panel_size_pt=SIZE_PT)
    with pytest.raises(LabelError):
        repel_labels([1.0], [1.0], ["a"], panel=PANEL, panel_size_pt=(0.0, 10.0))


def test_repel_rejects_nan_anchor() -> None:
    with pytest.raises(LabelError):
        repel_labels([float("nan")], [1.0], ["a"], panel=PANEL, panel_size_pt=SIZE_PT)


def test_repel_rejects_empty_input() -> None:
    with pytest.raises(LabelError):
        repel_labels([], [], [], panel=PANEL, panel_size_pt=SIZE_PT)
