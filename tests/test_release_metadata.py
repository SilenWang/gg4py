"""`tools/gates/check_version.py`: one version, and dependency lists that agree."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "gates"))

import check_version

PIXI = """\
[workspace]
name = "gg4py"
version = "{pixi_version}"

[dependencies]
python = "3.12.*"

[pypi-dependencies]
numpy = ">=2.5.4, <3"

[feature.dev.pypi-dependencies]
pytest = ">=9.2.0, <10"
"""

PYPROJECT = """\
[tool.hatch.version]
path = "src/ggcore/__init__.py"

[project]
name = "gg4py"
dynamic = ["version"]
requires-python = ">=3.12"
dependencies = ["numpy>=2.5.4,<3"]

[project.optional-dependencies]
dev = ["pytest>=9.2,<10", "gg4py[all]"]
"""

RECIPE = """\
context:
  version: "{recipe_version}"

requirements:
  run:
    # comments and blank lines in the list must not hide entries
    - python >=3.12
    - numpy >=2.5.4,<3
"""


@pytest.fixture()
def tree(tmp_path: Path) -> Path:
    (tmp_path / "src" / "ggcore").mkdir(parents=True)
    (tmp_path / "src" / "ggcore" / "__init__.py").write_text('__version__ = "0.1.0"\n')
    (tmp_path / "recipe").mkdir(parents=True)
    (tmp_path / "pixi.toml").write_text(PIXI.format(pixi_version="0.1.0"))
    (tmp_path / "pyproject.toml").write_text(PYPROJECT)
    (tmp_path / "recipe" / "recipe.yaml").write_text(RECIPE.format(recipe_version="0.1.0"))
    return tmp_path


def test_repo_metadata_is_consistent() -> None:
    assert check_version.check() == "0.1.0"


def test_version_mismatch_is_rejected(tree: Path) -> None:
    (tree / "pixi.toml").write_text(PIXI.format(pixi_version="0.1.1"))
    with pytest.raises(SystemExit, match="version mismatch"):
        check_version.check(tree)


def test_pyproject_dependency_missing_from_pixi_is_rejected(tree: Path) -> None:
    (tree / "pyproject.toml").write_text(
        PYPROJECT.replace('dependencies = ["numpy>=2.5.4,<3"]', 'dependencies = ["numpy", "cbor2"]')
    )
    with pytest.raises(SystemExit, match="not declared to pixi"):
        check_version.check(tree)


def test_channel_run_dep_missing_from_pyproject_is_rejected(tree: Path) -> None:
    (tree / "recipe" / "recipe.yaml").write_text(
        RECIPE.format(recipe_version="0.1.0") + "    - skia-python >=144.1\n"
    )
    with pytest.raises(SystemExit, match="not in pyproject or CHANNEL_ONLY"):
        check_version.check(tree)


def test_channel_only_dependencies_are_an_explicit_allowlist(tree: Path) -> None:
    # The managed fonts and system libs are not Python distributions; declaring a
    # new one has to be a deliberate edit of CHANNEL_ONLY, not a silent pass.
    (tree / "recipe" / "recipe.yaml").write_text(
        RECIPE.format(recipe_version="0.1.0") + "    - font-ttf-noto\n    - libgl\n"
    )
    with pytest.raises(SystemExit, match=r"\['libgl'\]"):
        check_version.check(tree)


def test_runtime_dependency_missing_from_channel_package_is_rejected(tree: Path) -> None:
    # Dropping numpy from the recipe's run deps used to pass silently: the check
    # was one-way (recipe ⊆ pyproject), so a `pixi add gg4py` install would miss it.
    (tree / "recipe" / "recipe.yaml").write_text(
        RECIPE.format(recipe_version="0.1.0").replace("    - numpy >=2.5.4,<3\n", "")
    )
    with pytest.raises(SystemExit, match="runtime deps missing from the channel package"):
        check_version.check(tree)


def test_python_floor_mismatch_is_rejected(tree: Path) -> None:
    (tree / "pyproject.toml").write_text(
        PYPROJECT.replace('requires-python = ">=3.12"', 'requires-python = ">=3.10"')
    )
    with pytest.raises(SystemExit, match="python floor mismatch"):
        check_version.check(tree)
