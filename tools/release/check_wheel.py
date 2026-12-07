"""Check the built wheel and sdist, then draw a plot from the wheel.

    pixi run release:check

Catches the packaging failures a source-tree test run cannot see: a package
left out of the wheel or the sdist, `ggcore/metrics/data/*` missing, or `gg4py`
importing something that only exists in the checkout. Run from a temp cwd with
PYTHONPATH pointing at the install target, so nothing from `src/` can leak in.

The package list comes from `pyproject.toml` instead of a hand-written copy, and
both artifacts must contain the same top-level packages — the channel recipe builds
from the sdist, so an sdist-only gap ships to prefix.dev as well.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile
from pathlib import Path

from packaging.metadata import Metadata

ROOT = Path(__file__).resolve().parents[2]

SCRIPT = """
import importlib, pathlib, sys

root = pathlib.Path(sys.argv[1])
for name in sys.argv[4].split(","):
    source = pathlib.Path(importlib.import_module(name).__file__).resolve()
    assert source.is_relative_to(root), (name, source)

import gg4py
from gg4py.diff import compare_images
from gg4py.cli import main as ggsave_main
from ggshape import harfbuzz_provider

here = pathlib.Path(gg4py.__file__).resolve()
assert here.is_relative_to(root), here
assert gg4py.__version__ == sys.argv[2], gg4py.__version__
assert callable(compare_images) and callable(harfbuzz_provider)
# The console script declared by pyproject's [project.scripts] must resolve to a
# callable, otherwise `pip install` produces a `ggsave` that dies on entry.
assert callable(ggsave_main)

data = pathlib.Path(gg4py.__file__).parent.parent / "ggcore" / "metrics" / "data"
for name in ("metrics_table_v2.bin", "metrics_table_v2.json", "rules.json", "scripts.json"):
    assert (data / name).is_file(), name

df = gg4py.from_dict({"wt": [1.9, 2.6, 3.2, 3.5, 4.1], "mpg": [31, 26, 21, 18, 15]})
p = gg4py.ggplot(df, gg4py.aes(x="wt", y="mpg")) + gg4py.geom_point() + gg4py.labs(title="smoke")
out = pathlib.Path(sys.argv[3]) / "smoke.png"
gg4py.ggsave(p, out, width=4, height=3, dpi=72)
assert out.read_bytes()[:8] == b"\\x89PNG\\r\\n\\x1a\\n"
print(f"wheel ok: gg4py {gg4py.__version__}, {out.stat().st_size} B PNG from {gg4py.__file__}")
"""


def main() -> int:
    wheels = sorted((ROOT / "dist").glob("*.whl"))
    sdists = sorted((ROOT / "dist").glob("*.tar.gz"))
    if not wheels:
        sys.exit("dist/*.whl missing - run `pixi run build:dist` first")
    if not sdists:
        sys.exit("dist/*.tar.gz missing - run `pixi run build:dist` first")
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    packages = [
        Path(entry).name
        for entry in pyproject["tool"]["hatch"]["build"]["targets"]["wheel"]["packages"]
    ]
    expected = (ROOT / "src" / "ggcore" / "__init__.py").read_text(encoding="utf-8")
    expected = expected.split('__version__ = "', 1)[1].split('"', 1)[0]

    # A wheel is a zip; unpacking it gives the same importable tree an installer
    # would create, without needing pip inside the pixi environment.
    installed = Path(tempfile.mkdtemp(prefix="gg4py-wheel-"))
    with zipfile.ZipFile(wheels[-1]) as wheel:
        wheel_names = wheel.namelist()
        raw = wheel.read(next(n for n in wheel_names if n.endswith(".dist-info/METADATA")))
        _check_metadata("wheel", raw, expected)
        _check_console_scripts("wheel", wheel, wheel_names, pyproject)
        _check_packages(
            "wheel", packages, wheel_names, lambda entry, name: entry.startswith(f"{name}/")
        )
        shipped = {n for n in wheel_names if n.endswith(".py")}
        wheel.extractall(installed)
    with tarfile.open(sdists[-1]) as sdist:
        names = sdist.getnames()
        member = next(m for m in sdist.getmembers() if m.name.endswith("/PKG-INFO"))
        _check_metadata("sdist", sdist.extractfile(member).read(), expected)
        _check_packages(
            "sdist", packages, names, lambda entry, name: entry.endswith(f"/src/{name}/__init__.py")
        )
        # Same module set, not just the package directories: the channel recipe
        # builds from this sdist, so a module missing here would ship to prefix.dev
        # even though the wheel has it.
        in_sdist = {n.split("/src/", 1)[1] for n in names if "/src/" in n and n.endswith(".py")}
        not_in_sdist = sorted(shipped - in_sdist)
        if not_in_sdist:
            sys.exit(f"sdist is missing modules the wheel ships: {not_in_sdist}")
        print(f"sdist ships the wheel's {len(shipped)} modules")

    env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
    env["PYTHONPATH"] = str(installed)
    with tempfile.TemporaryDirectory(prefix="gg4py-cwd-") as cwd:
        version = subprocess.run(
            [sys.executable, "-c", "import ggcore; print(ggcore.__version__)"],
            cwd=cwd,
            env=env,
            text=True,
            capture_output=True,
            check=True,
        ).stdout.strip()
        subprocess.run(
            [sys.executable, "-c", SCRIPT, str(installed), version, cwd, ",".join(packages)],
            cwd=cwd,
            env=env,
            check=True,
        )
    return 0


def _check_metadata(kind: str, raw: bytes, expected: str) -> None:
    meta = Metadata.from_email(raw)
    assert meta.name == "gg4py", meta.name
    assert str(meta.version) == expected, (kind, str(meta.version), expected)
    assert meta.requires_dist, f"{kind}: no Requires-Dist"
    print(f"{kind} metadata ok: gg4py {meta.version}, Metadata-Version {meta.metadata_version}")


def _check_console_scripts(
    kind: str, wheel: zipfile.ZipFile, entries: list[str], pyproject: dict
) -> None:
    """`[project.scripts]` must reach `entry_points.txt`, or pip users get no `ggsave`."""
    scripts = pyproject.get("project", {}).get("scripts", {})
    if not scripts:
        return
    name = next(n for n in entries if n.endswith(".dist-info/entry_points.txt"))
    text = wheel.read(name).decode("utf-8")
    for script, target in scripts.items():
        assert f"{script} = {target}" in text, (kind, script, target, text)
    print(f"{kind} console scripts ok: {', '.join(scripts)}")


def _check_packages(kind: str, packages: list[str], entries: list[str], present) -> None:
    missing = [name for name in packages if not any(present(entry, name) for entry in entries)]
    if missing:
        sys.exit(f"{kind} is missing packages declared in pyproject.toml: {missing}")
    print(f"{kind} packages ok: {', '.join(packages)}")


if __name__ == "__main__":
    raise SystemExit(main())
