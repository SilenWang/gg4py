"""SIL-1428 · `gg4py.heatmap` 骨架：导入、公共入口签名与路线文档契约。

骨架阶段不实现绘图功能，测试只守三件事：

1. `gg4py.heatmap` 是惰性子命名空间，不进入 `gg4py.__all__`，不污染顶层；
2. 公共入口、签名、docstring 与 `NotImplementedError` 占位符合
   `docs/notes/heatmap.md` §5 写死的 API 边界；
3. 路线文档的核心章节齐全，且明确分支 / PR base 约束。
"""

from __future__ import annotations

import inspect
import os
import subprocess
import sys
from pathlib import Path

import pytest

import gg4py

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"
DOC = REPO / "docs" / "notes" / "heatmap.md"

EXPECTED_PUBLIC = (
    "HeatmapError",
    "color_ramp2",
    "ggheatmap",
    "ggheatmap_list",
    "heatmap_annotation",
)


def run_python(code: str) -> subprocess.CompletedProcess[str]:
    """在干净解释器里观察 `gg4py` 的导入副作用。"""
    env = dict(os.environ, PYTHONPATH=str(SRC))
    return subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def test_heatmap_is_a_lazy_sub_namespace_off_the_top_level_surface() -> None:
    result = run_python(
        "import sys\n"
        "import gg4py\n"
        "assert 'gg4py.heatmap' not in sys.modules, 'import gg4py 不该加载 heatmap'\n"
        "assert 'heatmap' not in gg4py.__all__\n"
        "assert 'ggheatmap' not in gg4py.__all__\n"
        "from gg4py import heatmap\n"
        "assert heatmap.__name__ == 'gg4py.heatmap'\n"
        "assert 'gg4py.heatmap' in sys.modules\n"
        "print('ok')\n"
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"


def test_public_api_is_fixed_and_absent_from_the_top_level() -> None:
    heatmap = gg4py.heatmap
    assert tuple(heatmap.__all__) == EXPECTED_PUBLIC
    for name in EXPECTED_PUBLIC:
        assert hasattr(heatmap, name), name
        assert name not in gg4py.__all__, name
    assert issubclass(heatmap.HeatmapError, ValueError)


@pytest.mark.parametrize(
    ("name", "keyword_only", "has_var_keyword"),
    [
        (
            "ggheatmap",
            ("color", "cluster_rows", "row_order", "annotation", "width"),
            True,
        ),
        ("heatmap_annotation", ("type", "name", "side"), True),
        ("ggheatmap_list", ("direction", "align_rows", "widths", "heights"), True),
        ("color_ramp2", ("space", "na_color"), False),
    ],
)
def test_entry_signatures_are_keyword_only_after_data(
    name: str, keyword_only: tuple[str, ...], has_var_keyword: bool
) -> None:
    function = getattr(gg4py.heatmap, name)
    parameters = inspect.signature(function).parameters
    for parameter_name in keyword_only:
        assert parameter_name in parameters, (name, parameter_name)
        assert parameters[parameter_name].kind is inspect.Parameter.KEYWORD_ONLY
    assert (
        any(parameter.kind is inspect.Parameter.VAR_KEYWORD for parameter in parameters.values())
        is has_var_keyword
    )


def test_docstrings_name_the_standard_return_contract_and_stage() -> None:
    assert "ggplot" in gg4py.heatmap.ggheatmap.__doc__
    assert "Patchwork" in gg4py.heatmap.ggheatmap.__doc__
    assert "Patchwork" in gg4py.heatmap.ggheatmap_list.__doc__
    assert "ggplot" in gg4py.heatmap.heatmap_annotation.__doc__
    assert "标准" in gg4py.heatmap.ggheatmap.__doc__
    assert "stage 2" in gg4py.heatmap.ggheatmap.__doc__
    assert "stage 3" in gg4py.heatmap.heatmap_annotation.__doc__
    assert "stage 4" in gg4py.heatmap.ggheatmap_list.__doc__


@pytest.mark.parametrize(
    ("name", "args", "kwargs"),
    [
        ("ggheatmap", ({"a": [1.0]},), {}),
        ("heatmap_annotation", ({"a": [1.0]},), {}),
        ("ggheatmap_list", (), {}),
        ("color_ramp2", (["white", "red"],), {}),
    ],
)
def test_skeleton_placeholders_point_at_the_route_doc(
    name: str, args: tuple[object, ...], kwargs: dict[str, object]
) -> None:
    with pytest.raises(NotImplementedError, match=r"docs/notes/heatmap\.md"):
        getattr(gg4py.heatmap, name)(*args, **kwargs)


def test_route_doc_has_the_required_sections_and_branch_constraints() -> None:
    text = DOC.read_text(encoding="utf-8")
    for heading in (
        "## 1. 目标与边界",
        "## 2. 本期不做清单",
        "## 3. 计算边界",
        "## 4. 实现路线",
        "## 5. 模块形态与命名",
        "## 6. 分支与合并约束（强制）",
        "## 7. 首期功能清单（按依赖排序）",
        "## 8. 验收口径",
    ):
        assert heading in text, heading
    for phrase in (
        "gg4py-heatmap",
        "base 指向 `gg4py-heatmap`",
        "不合并 `main`",
        "gg4py.heatmap",
        "numpy",
        "不做统计推断",
        "guide_custom",
    ):
        assert phrase in text, phrase
