"""Check the built wheel and sdist, then draw a plot from the wheel.

    pixi run release:check

Catches the packaging failures a source-tree test run cannot see: a subpackage
left out of the wheel, `ggcore/metrics/data/*` missing, or `gg4py` importing
something that only exists in the checkout. Run from a temp cwd with PYTHONPATH
pointing at the install target, so nothing from `src/` can leak in.

Metadata is validated with `packaging.metadata` rather than `twine check`:
twine 6.2 monkeypatches that list down to metadata 2.4 and rejects the 2.5
headers hatchling writes for PEP 639 license expressions (uploading is
unaffected; only its local `check` command is stale).
"""

from __future__ import annotations

import os
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

from packaging.metadata import Metadata

ROOT = Path(__file__).resolve().parents[2]

SCRIPT = """
import pathlib, sys
import gg4py

here = pathlib.Path(gg4py.__file__).resolve()
assert here.is_relative_to(pathlib.Path(sys.argv[1])), here
assert gg4py.__version__ == sys.argv[2], gg4py.__version__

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
    expected = (ROOT / "src" / "ggcore" / "__init__.py").read_text(encoding="utf-8")
    expected = expected.split('__version__ = "', 1)[1].split('"', 1)[0]

    # A wheel is a zip; unpacking it gives the same importable tree an installer
    # would create, without needing pip inside the pixi environment.
    installed = Path(tempfile.mkdtemp(prefix="gg4py-wheel-"))
    with zipfile.ZipFile(wheels[-1]) as wheel:
        raw = wheel.read(next(n for n in wheel.namelist() if n.endswith(".dist-info/METADATA")))
        _check_metadata("wheel", raw, expected)
        wheel.extractall(installed)
    with tarfile.open(sdists[-1]) as sdist:
        member = next(m for m in sdist.getmembers() if m.name.endswith("/PKG-INFO"))
        _check_metadata("sdist", sdist.extractfile(member).read(), expected)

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
            [sys.executable, "-c", SCRIPT, str(installed), version, cwd],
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


if __name__ == "__main__":
    raise SystemExit(main())
