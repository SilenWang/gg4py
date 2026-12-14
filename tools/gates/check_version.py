"""Release metadata agrees with itself: `pixi run version:check`.

`src/ggcore/__init__.py` holds the one version number. The pixi workspace version
and `recipe/recipe.yaml` (rattler-build, our prefix.dev channel package) carry
copies; a mismatch ships a release that claims one version and installs another.
The dependency lists drift the same way, so every name declared for PyPI must
also be known to pixi (the environment this repo actually tests in), and every
channel run dependency must be one of them — or an explicitly allowlisted
system/font package, which is not a Python distribution.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
NAME_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)")
PYTHON_FLOOR_RE = re.compile(r"(?:>=|==)?\s*(\d+)\.(\d+)")

#: Channel-only run dependencies: system libraries and the managed font set.
#: They are not Python distributions, so they never appear in pyproject.toml.
CHANNEL_ONLY = frozenset(
    {
        "python",
        "font-ttf-noto",
        "font-ttf-noto-cjk",
        "font-ttf-noto-emoji",
        "font-ttf-dejavu",
    }
)


def _core_version(root: Path) -> str:
    text = (root / "src" / "ggcore" / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r'^__version__ = "([^"]+)"$', text, re.MULTILINE)
    if match is None:
        raise SystemExit('src/ggcore/__init__.py: no `__version__ = "x.y.z"` line')
    return match.group(1)


def _pixi_version(root: Path) -> str:
    text = (root / "pixi.toml").read_text(encoding="utf-8")
    workspace = re.search(r"^\[workspace\]$(.*?)(?=^\[)", text, re.MULTILINE | re.DOTALL)
    if workspace is None:
        raise SystemExit("pixi.toml: no [workspace] section")
    match = re.search(r'^version = "([^"]+)"$', workspace.group(1), re.MULTILINE)
    if match is None:
        raise SystemExit("pixi.toml: [workspace] has no `version`")
    return match.group(1)


def _recipe(root: Path) -> dict[str, Any]:
    text = (root / "recipe" / "recipe.yaml").read_text(encoding="utf-8")
    version = re.search(r'^  version: "([^"]+)"$', text, re.MULTILINE)
    if version is None:
        raise SystemExit("recipe/recipe.yaml: no `context.version`")
    run = re.search(r"^  run:\n(.*?)(?=^\S|\Z)", text, re.MULTILINE | re.DOTALL)
    if run is None:
        raise SystemExit("recipe/recipe.yaml: no `requirements.run`")
    names = re.findall(r"^    - ([A-Za-z0-9][A-Za-z0-9._-]*)", run.group(1), re.MULTILINE)
    python = re.search(r"^    - python (.+)$", run.group(1), re.MULTILINE)
    if python is None:
        raise SystemExit("recipe/recipe.yaml: requirements.run has no `python` pin")
    return {"version": version.group(1), "run": set(names), "python": python.group(1).strip()}


def _floor(spec: str, where: str) -> tuple[int, int]:
    match = PYTHON_FLOOR_RE.search(spec)
    if match is None:
        raise SystemExit(f"{where}: cannot read a python floor from {spec!r}")
    return int(match.group(1)), int(match.group(2))


def _requirement_name(spec: str) -> str:
    match = NAME_RE.match(spec.strip())
    if match is None:
        raise SystemExit(f"cannot read a package name from {spec!r}")
    return match.group(1).lower()


def check(root: Path = ROOT) -> str:
    pixi = tomllib.loads((root / "pixi.toml").read_text(encoding="utf-8"))
    pyproject = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    recipe = _recipe(root)

    versions = {
        "src/ggcore/__init__.py": _core_version(root),
        "pixi.toml [workspace]": _pixi_version(root),
        "recipe/recipe.yaml": recipe["version"],
    }
    bad = {where: value for where, value in versions.items() if not VERSION_RE.match(value)}
    if bad:
        raise SystemExit(f"not x.y.z: {bad}")
    if len(set(versions.values())) != 1:
        detail = "\n".join(f"  {where}: {value}" for where, value in versions.items())
        raise SystemExit(f"version mismatch:\n{detail}")

    # pyproject.toml must read the version from ggcore, not carry a fourth copy.
    if pyproject["project"].get("dynamic") != ["version"] or (
        pyproject["tool"]["hatch"]["version"]["path"] != "src/ggcore/__init__.py"
    ):
        raise SystemExit(
            "pyproject.toml: version must stay `dynamic` and read src/ggcore/__init__.py"
        )

    project = pyproject["project"]
    pypi = {_requirement_name(spec) for spec in project["dependencies"]}
    for specs in project.get("optional-dependencies", {}).values():
        pypi |= {_requirement_name(spec) for spec in specs if not spec.startswith("gg4py[")}

    known: set[str] = set()
    for table in [pixi.get("pypi-dependencies", {})] + [
        feature.get("pypi-dependencies", {}) for feature in pixi.get("feature", {}).values()
    ]:
        known |= {name.lower() for name in table}
    missing = pypi - known
    if missing:
        raise SystemExit(f"pyproject dependencies not declared to pixi: {sorted(missing)}")

    unknown_run = recipe["run"] - pypi - CHANNEL_ONLY
    if unknown_run:
        raise SystemExit(
            f"channel run deps not in pyproject or CHANNEL_ONLY: {sorted(unknown_run)}"
        )

    # 反向：pyproject 声明的运行期依赖必须是频道包的 run 依赖，否则
    # `pixi add gg4py` 装出来的包缺东西（比如把 numpy 从 recipe 里删掉）。
    # 只查 `dependencies`：optional extras 是给 pip 用户的，不强制进频道包。
    absent = {_requirement_name(spec) for spec in project["dependencies"]} - recipe["run"]
    if absent:
        raise SystemExit(f"runtime deps missing from the channel package: {sorted(absent)}")

    # A channel package that claims an older Python than the wheel would install
    # install into an interpreter the code never ran on.
    floors = {
        "pyproject.toml requires-python": _floor(
            project["requires-python"], "pyproject.toml requires-python"
        ),
        "pixi.toml python": _floor(str(pixi["dependencies"]["python"]), "pixi.toml python"),
        "recipe/recipe.yaml python": _floor(recipe["python"], "recipe/recipe.yaml python"),
    }
    if len(set(floors.values())) != 1:
        detail = "\n".join(f"  {where}: {floor[0]}.{floor[1]}" for where, floor in floors.items())
        raise SystemExit(f"python floor mismatch:\n{detail}")
    return next(iter(versions.values()))


def main() -> int:
    print(f"version ok: {check()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
