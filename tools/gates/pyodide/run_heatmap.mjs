// SIL-1431 · 在 Pyodide 里跑 `run_heatmap.py`（与 CPython 侧是同一个文件）。
//
// 挂载子树：src/{ggcore,ggio,gg4py}（含 metrics/data 度量表），不挂 ggskia /
// ggdiff / docs/cases。运行时资产复用 `pixi run spike:e1:assets` 落到本地目录的
// 副本，不碰 CDN。
//
// 用法：
//   pixi run node tools/gates/pyodide/run_heatmap.mjs --out .gate-heatmap/pyodide.json
//   ... [--inject-case heatmap-single]   负向自测：改掉某条摘要一个字符

import { mkdirSync, readFileSync, readdirSync, statSync, writeFileSync } from "node:fs";
import { dirname, join, resolve, sep } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO = resolve(HERE, "..", "..", "..");
const ASSETS = join(REPO, "docs", "spike", "e1_coldstart", "static", "pyodide");
const SRC = join(REPO, "src");
const APP = "/app";

function parseArgs(argv) {
  const args = { out: null, injectCase: null };
  for (let i = 0; i < argv.length; i += 1) {
    const flag = argv[i];
    if (flag === "--out") args.out = argv[++i];
    else if (flag === "--inject-case") args.injectCase = argv[++i];
    else throw new Error(`unknown argument: ${flag}`);
  }
  if (!args.out) throw new Error("--out is required");
  return args;
}

function requireAssets() {
  for (const name of ["pyodide.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]) {
    try {
      statSync(join(ASSETS, name));
    } catch {
      throw new Error(`missing ${name} in ${ASSETS} — run \`pixi run spike:e1:assets\``);
    }
  }
  if (!readdirSync(ASSETS).some((name) => /^numpy-.*\.whl$/.test(name))) {
    throw new Error(`no numpy wheel in ${ASSETS} — run \`pixi run spike:e1:assets\``);
  }
}

function packageTree(root) {
  const files = [];
  const walk = (dir) => {
    for (const entry of readdirSync(dir)) {
      if (entry === "__pycache__") continue;
      const full = join(dir, entry);
      if (statSync(full).isDirectory()) walk(full);
      else files.push([full.slice(root.length + 1), readFileSync(full)]);
    }
  };
  walk(root);
  return files;
}

function writeFiles(pyodide, base, files) {
  for (const [relative, bytes] of files) {
    const target = join(base, relative);
    pyodide.FS.mkdirTree(dirname(target));
    pyodide.FS.writeFile(target, bytes);
  }
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  requireAssets();
  const { loadPyodide } = await import(pathToFileURL(join(ASSETS, "pyodide.mjs")).href);
  const started = performance.now();
  const pyodide = await loadPyodide({ indexURL: ASSETS + sep });
  const bootMs = performance.now() - started;

  const loadStart = performance.now();
  await pyodide.loadPackage(["numpy"]);
  const packagesMs = performance.now() - loadStart;

  const mountStart = performance.now();
  for (const name of ["ggcore", "ggio", "gg4py"]) {
    writeFiles(
      pyodide,
      join(APP, "src"),
      packageTree(join(SRC, name)).map(([relative, bytes]) => [join(name, relative), bytes]),
    );
  }
  pyodide.FS.mkdirTree(join(APP, "tools", "gates", "pyodide"));
  pyodide.FS.writeFile(
    join(APP, "tools", "gates", "pyodide", "run_heatmap.py"),
    readFileSync(join(HERE, "run_heatmap.py")),
  );
  pyodide.FS.mkdirTree("/out");
  const mountMs = performance.now() - mountStart;

  const runStart = performance.now();
  pyodide.runPython(`
import sys
sys.path.insert(0, "/app/src")
sys.path.insert(0, "/app/tools/gates/pyodide")
import run_heatmap
run_heatmap.main(["--out", "/out/pyodide.json"])
`);
  const runMs = performance.now() - runStart;

  const report = JSON.parse(pyodide.FS.readFile("/out/pyodide.json", { encoding: "utf8" }));
  Object.assign(report, {
    pyodide: pyodide.version,
    node: process.version,
    boot_ms: round(bootMs),
    packages_ms: round(packagesMs),
    mount_ms: round(mountMs),
    run_ms: round(runMs),
  });
  if (args.injectCase) {
    const entry = report.cases[args.injectCase];
    if (!entry) throw new Error(`inject-case: ${args.injectCase} not in report`);
    entry.sha256 = entry.sha256.slice(0, -1) + (entry.sha256.endsWith("0") ? "1" : "0");
    console.error(`inject-case: flipped last nibble of ${args.injectCase} digest`);
  }
  mkdirSync(dirname(resolve(args.out)), { recursive: true });
  writeFileSync(resolve(args.out), JSON.stringify(report, null, 1) + "\n");
  console.log(
    `${Object.keys(report.cases).length} cases via pyodide ${pyodide.version} ` +
      `(numpy ${report.numpy}, metrics ${report.metrics})`,
  );
}

const round = (value) => Math.round(value * 1000) / 1000;

main().catch((error) => {
  console.error(`run_heatmap.mjs: ${error.message}`);
  process.exit(1);
});
