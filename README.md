# gg4py

A Python port of **ggplot2 4.0.3** — the grammar of graphics rebuilt from scratch, with its
own intermediate representation and its own renderers (skia → PNG/SVG/PDF on the desktop,
TypeScript + DOM SVG in the browser). It is **not** a wrapper around matplotlib, plotnine or
any other plotting system: the grammar core depends only on `numpy`, `contourpy` and
`cbor2`.

中文版：[README.zh-CN.md](README.zh-CN.md)

## Install and first plot

gg4py is published on PyPI. The grammar core needs `numpy` + `contourpy` + `cbor2`; drawing
PNG / SVG / PDF needs the `render` extra (skia-python + uharfbuzz). Python 3.12+, Linux
x86-64 for now.

| Install | What you get |
| --- | --- |
| `pip install gg4py` | grammar + IR, `.ggir.cbor` / `.ir.json` export |
| `pip install 'gg4py[render]'` | the above + PNG / SVG / PDF through `gg4py.ggsave` |
| `pip install 'gg4py[data]'` | pandas / Arrow input adapters (`from_pandas`, `from_arrow`) |
| `pip install 'gg4py[diff]'` | reference-vs-output comparison (`gg4py.diff`) |
| `pip install 'gg4py[all]'` | `render` + `data` + `diff` |

```bash
pip install 'gg4py[render]'
```

No `import ggskia` is needed after installing the extra: `gg4py.ggsave` imports the
rendering backend lazily and registers it. One import brings in the whole
`library(ggplot2)` surface:

```python
import gg4py  # ggplot, aes, every geom_*/stat_*/scale_*, from_*, ggsave

df = gg4py.from_dict({"wt": [1.9, 2.6, 3.2, 3.5, 4.1], "mpg": [31, 26, 21, 18, 15]})
p = (
    gg4py.ggplot(df, gg4py.aes(x="wt", y="mpg"))
    + gg4py.geom_point(size=2)
    + gg4py.labs(title="First plot")
)
gg4py.ggsave(p, "first-plot.png", width=6, height=4, dpi=150)
```

`ggsave` picks the device from the extension (`.png`, `.svg`, `.pdf`); the data is any dict
of columns, a pandas DataFrame or an Arrow table.

The `render` extra also installs a `ggsave` command, so a plot module can be rendered
without a wrapper script — same `<module:plot_fn>` argument as `pixi run ggsave`:

```bash
pip install 'gg4py[render]'
ggsave plot_module:plot out.png        # .svg / .pdf work the same way
```

`plot_module:plot` is imported from the current directory (or `PYTHONPATH`); a file path
(`path/to/plot.py:plot`) works too. Without the `render` extra the command prints the
`pip install 'gg4py[render]'` hint instead of a skia traceback.

**Fonts.** Rendering reads the fonts your operating system provides — `/usr/share/fonts`,
`/usr/local/share/fonts` and `~/.local/share/fonts` on Linux, the system font folders on
macOS and Windows — so a plain `pip install` can draw on a normal desktop without any
environment variable. Latin text needs any sans font (`sudo apt install fonts-dejavu-core`);
CJK labels need a CJK font (`sudo apt install fonts-noto-cjk`) and emoji need an emoji font.
SVG and PDF draw glyphs as outlines, so emoji there need the **monochrome** Noto Emoji
(`fonts-noto-emoji`), not Noto Color Emoji: a host with only the color font gets a
`RuntimeWarning` naming the fix, and those emoji are left out of the vector output — PNG
still renders them in color. A missing CJK font only warns when the text actually contains
CJK, so ASCII-only plots stay quiet.
Text metrics are measured at runtime, so layout follows the families actually installed:
output can differ by a fraction of a point between machines. To reproduce this repository's
snapshots byte for byte, point `GG_FONT_DIR` at the managed font directory (for example
`$CONDA_PREFIX/fonts` inside a pixi environment).

**Working on gg4py itself** stays pixi-first — dependencies, environments and tasks are
declared in `pixi.toml`:

```bash
pixi install
pixi run ggsave examples/heatmap/plot.py:plot my-first-plot.png
```

Module boundaries — `gg4py.io` / `gg4py.ir` / `gg4py.diff` for IR, codecs and diffing —
are spelled out in [`docs/notes/public-api.md`](docs/notes/public-api.md); the old
`from ggcore.plot import …` paths keep working unchanged.

## What it draws

Four examples, each a self-contained `plot.py` using nothing but gg4py itself
(`pixi run examples:<name>` regenerates the files below). Skipped references and the
capabilities they need are listed in [`docs/examples.md`](docs/examples.md). There is also
`examples/sil1209/`: 107 more examples of equivalent idioms (layouts, extension geoms,
`new_scale_*`, ggthemes), indexed in [`docs/notes/sil1209-examples.md`](docs/notes/sil1209-examples.md)
and redrawn by `pixi run examples:sil1209`.

**[Heatmap](examples/heatmap/plot.py)** — `geom_tile` + a viridis gradient over a
12-month × 8-year grid of synthetic temperatures.

![Heatmap](examples/heatmap/heatmap.png)

**[Bump chart](examples/bump-chart/plot.py)** — `geom_line` + `geom_point` with
`scale_y_reverse()`, so rank 1 sits at the top and crossings stay readable.

![Bump chart](examples/bump-chart/bump-chart.png)

**[Circular barplot with groups](examples/circular-barplot/plot.py)** — bars on a continuous
axis with a gap between groups, rolled into a ring by `coord_polar()`.

![Circular barplot](examples/circular-barplot/circular-barplot.png)

**[Mirrored density](examples/mirrored-density/plot.py)** — two densities sharing a zero
baseline: one drawn from `after_stat("density")`, the other from `after_stat("-density")`.

![Mirrored density](examples/mirrored-density/mirrored-density.png)

## How it works

| Layer | Responsibility |
| --- | --- |
| `src/ggcore/` | The grammar: aes, stats, geoms, scales, coords, facets, guides, themes, layouts. Pure Python + numpy (+ contourpy + cbor2), no pandas, no plotting library. Also runs in the browser under Pyodide. |
| IR (`ggcore.ir`) | Resolved geometry in float32 buffers, serialized as canonical CBOR. The single hand-off between the core and every renderer. |
| `src/ggio/` | Input adapters: pandas / Arrow / dict of arrays → one columnar table (plus `csv.py` and `image.py`). |
| `src/ggskia/` | skia-python device → PNG / SVG / PDF for desktop and server rendering. |
| `src/ggshape/` | HarfBuzz text shaping, kept outside ggcore (X1 whitelist forbids `uharfbuzz`). |
| `src/gg4py/` | Public entry point: projects the `ggcore.plot` registry to `gg4py` and lazily loads `ggsave`. |
| `web/viewer/` | TypeScript + DOM SVG viewer for the browser — no wasm, no bundler. |
| `web/editor/` | Browser code editor: CodeMirror 6 + Pyodide execution + the same DOM SVG renderer, plus SVG / PNG / JPG export. One static page, no backend ([docs/notes/editor.md](docs/notes/editor.md)). |
| `web/runtime/` | Browser Pyodide runtime page: Service Worker, worker and demos ([docs/notes/pyodide.md](docs/notes/pyodide.md)). |
| `src/ggdiff/` | Differential testing: R reference vs. our output, one rasterizer (resvg), pixel and ink metrics. |

The core is checked, not just claimed: X1 gates forbid any import outside
`numpy`/`contourpy`/`cbor2`/stdlib inside `ggcore`, and the same plot produces byte-identical IR on
CPython and Pyodide. Rendering parity is measured against 311 upstream SVG snapshots
generated by ggplot2 4.0.3 itself, plus the browser viewer's DOM output.

## Development

```bash
pixi run check     # lint + tests + gates + viewer parity (what CI runs)
pixi run test      # pytest
pixi run lint      # ruff check + ruff format --check
```

Layout, environments and the full task catalogue: [`docs/dev/layout.md`](docs/dev/layout.md).
User guide (one page per module, every snippet executed by `pixi run docs:guide`):
[`docs/guide/`](docs/guide/index.md) — start with the
[R → Python mapping](docs/guide/r-to-python.md) if you come from ggplot2.
Reference reading (module-by-module contracts, gates, snapshot policy): [`docs/README.md`](docs/README.md).

## How this was built

Every design decision, line of code, test and doc page here was produced by a **single
model — DeepSeek** ([deepseek-ai](https://github.com/deepseek-ai)) — working through
open-source agent tooling:

- [OpenCode](https://github.com/anomalyco/opencode) — terminal coding agent
- [Reasonix](https://github.com/esengine/DeepSeek-Reasonix) — coding agent
- [Codex](https://github.com/openai/codex) — OpenAI's terminal coding agent
- [Multica](https://github.com/multica-ai/multica) — issue board and agent orchestration

## License

MIT — see [`LICENSE`](LICENSE). © 2026 Sylens Wong.

## Attribution

gg4py is a Python port of [ggplot2](https://github.com/tidyverse/ggplot2) **4.0.3**
(commit `cc1444c10edb87650fbe0cb31d56f0da1a255634`, tag `v4.0.3`), © 2025 ggplot2 core
developer team, MIT. The grammar semantics, the R-side reference fixtures and the reference
plots in `docs/cases/` are ported from or generated by that project; its copyright notice is
reproduced here, as the MIT license requires. Third-party asset inventory:
[`docs/notes/licenses.md`](docs/notes/licenses.md) (fonts, wasm and browsers are fetched at
build time by pixi / npm, never committed).
