"""SIL-1227 · T3 视觉签收：行 104 静态首帧的同一份 IR，resvg 与 Chromium 各出一张图。

    pixi run examples:sil1209:treemap:dual            # → examples/sil1209/out/dual/
    pixi run examples:sil1209:treemap:dual -- --out DIR

两条腿（与 `pixi run viewer:parity` 同一套「同一份 IR、两个渲染端」的口径）：

1. **resvg**：IR → ``SkiaSvgDevice`` 的 SVG（文字已轮廓化）→ resvg 0.47 以
   72 dpi 栅格化成 PNG；
2. **Chromium**：IR → 浏览器查看器（``web/viewer`` 的 DOM SVG）→ Chromium 把
   ``#stage svg.gg-svg`` 按 1 px = 1 pt 截图成 PNG。

两张 PNG 都是 ``4 × 4 in`` 页面在 72 dpi 下的 288 × 288 px，所以可以直接逐像素
比；本脚本打印墨迹包围盒 / 重心差与二值墨迹对称差，并把两张图并排拼成
``side-by-side.png``（PR 的 T3 证据就用这一张）。几何断言（包含 / 无重叠 /
面积误差）不在这里复算，见 ``examples:sil1209:treemap:check``。

产物默认落在 ``examples/sil1209/out/dual/``（``out/`` 不入库）；提交到 PR 的
证据图是 ``side-by-side.png`` 加上两张单图。
"""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import sys
import threading
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
for _path in (str(REPO / "src"), str(REPO / "tools" / "viewer"), str(HERE)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import layout_treemap
import playwright_env

from ggcore import ir
from ggcore.plotspec import build_scene
from ggdiff.raster import rasterize_svg, resvg_version
from ggskia.skia import SkiaSvgDevice

SIZE_IN = (4.0, 4.0)
DPI = 72
#: 墨迹阈值（与 `tools/viewer/parity.py` 一致：任一通道 < 250 算有墨）。
INK_THRESHOLD = 250
#: 标题带的行数：面板从 y≈16 px 开始，标题只占上面这几十行；跨端比几何时
#: 把这一带剔掉（浏览器按 `dominant-baseline` 排标题，和 skia 轮廓有 5 px 级
#: 的基线差，见 `docs/notes/viewer.md` §11；tile 坐标不受影响）。
TITLE_BAND = 24


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        del format, args


def _scene():
    return build_scene({"plot": layout_treemap.plot_104(), "size": list(SIZE_IN)})


def _resvg_leg(scene, scene_bytes: bytes, directory: Path) -> Path:
    svg = SkiaSvgDevice(*scene.size, dpi=DPI).render(scene)
    source = directory / "skia.svg"
    source.write_bytes(svg)
    print(f"resvg 腿：{source.name} {len(svg)} B（IR {len(scene_bytes)} B）")
    return rasterize_svg(source, directory / "resvg.png", dpi=DPI, background="#ffffff")


def _chromium_leg(scene, scene_bytes: bytes, directory: Path) -> tuple[Path, str]:
    playwright_env.configure()
    from playwright.sync_api import sync_playwright

    cbor = directory / "scene.ggir.cbor"
    cbor.write_bytes(scene_bytes)
    width, height = (float(value) for value in scene.size)
    handler = functools.partial(_QuietHandler, directory=str(playwright_env.VIEWER))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(
                viewport={"width": int(width) + 80, "height": int(height) + 120}
            )
            page.goto(f"http://127.0.0.1:{server.server_address[1]}/index.html")
            page.set_input_files("#file", str(cbor))
            page.wait_for_selector("#status[data-state='ok']", timeout=30_000)
            page.wait_for_function("() => document.fonts.status === 'loaded'")
            payload = page.evaluate(
                """(size) => {
                  const svg = document.querySelector('#stage svg.gg-svg');
                  if (svg === null) return null;
                  // 1 px = 1 pt：与 resvg 的 72 dpi 对齐，两张图可以直接比。
                  svg.setAttribute('width', String(size[0]));
                  svg.setAttribute('height', String(size[1]));
                  svg.style.width = `${size[0]}px`;
                  svg.style.height = `${size[1]}px`;
                  const clone = svg.cloneNode(true);
                  clone.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
                  clone.setAttribute('xmlns:xlink', 'http://www.w3.org/1999/xlink');
                  const box = (clone.getAttribute('viewBox') || '0 0 0 0')
                    .trim().split(/\\s+/).map(Number);
                  const background = document.createElementNS(
                    'http://www.w3.org/2000/svg', 'rect');
                  background.setAttribute('x', String(box[0] || 0));
                  background.setAttribute('y', String(box[1] || 0));
                  background.setAttribute('width', String(box[2] || 0));
                  background.setAttribute('height', String(box[3] || 0));
                  background.setAttribute('fill', '#ffffff');
                  const defs = clone.querySelector('defs');
                  if (defs !== null) defs.after(background);
                  else clone.prepend(background);
                  return {
                    markup: new XMLSerializer().serializeToString(clone),
                    version: navigator.userAgent,
                  };
                }""",
                [width, height],
            )
            if payload is None:
                raise RuntimeError("查看器没有产出 svg.gg-svg")
            (directory / "viewer.svg").write_text(payload["markup"], encoding="utf-8")
            image = directory / "chromium.png"
            # 把查看器产出的 DOM SVG 放进一张只有它的空白页：不受 header / stage
            # 滚动与容器缩放影响，元素截图就是 1 px = 1 pt 的干净出图。
            page.set_content(
                "<style>"
                + _font_faces(server.server_address[1])
                + "html,body{margin:0;padding:0;background:#fff}"
                + "</style><div id='shot'>"
                + payload["markup"]
                + "</div>"
            )
            page.set_viewport_size({"width": int(width), "height": int(height)})
            page.evaluate("() => document.fonts.ready.then(() => true)")
            page.locator("#shot svg").screenshot(path=str(image))
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    _fit(image, (int(width), int(height)))
    print(f"Chromium 腿：viewer.svg {len(payload['markup'])} B → {image.name}")
    return image, _chromium_version(str(payload["version"]))


def _chromium_version(user_agent: str) -> str:
    marker = "HeadlessChrome/"
    index = user_agent.find(marker)
    if index < 0:
        return user_agent.split(") ")[-1]
    return "HeadlessChrome " + user_agent[index + len(marker) :].split(" ")[0]


def _fit(path: Path, size: tuple[int, int]) -> None:
    """截图是元素盒，可能多出 1 px 的取整余量；裁成与 resvg 腿同尺寸再比。"""
    from PIL import Image

    image = Image.open(path).convert("RGB")
    if image.size == size:
        return
    if image.width < size[0] or image.height < size[1]:
        raise SystemExit(f"Chromium 截图 {image.size} 小于目标 {size}")
    image.crop((0, 0, size[0], size[1])).save(path)


def _font_faces(port: int) -> str:
    """`web/viewer/fonts.css` 里的 @font-face，`fonts/...` 换成绝对 URL。"""
    css = (playwright_env.VIEWER / "fonts.css").read_text(encoding="utf-8")
    return css.replace('url("fonts/', f'url("http://127.0.0.1:{port}/fonts/')


def _load(path: Path) -> np.ndarray:
    from ggdiff.image import load_image

    return np.asarray(load_image(path))


def _ink(image: np.ndarray) -> np.ndarray:
    return (image < INK_THRESHOLD).any(axis=2)


def _bbox(mask: np.ndarray) -> tuple[int, int, int, int] | None:
    rows = np.flatnonzero(mask.any(axis=1))
    cols = np.flatnonzero(mask.any(axis=0))
    if rows.size == 0 or cols.size == 0:
        return None
    return int(cols[0]), int(rows[0]), int(cols[-1]), int(rows[-1])


def _centroid(mask: np.ndarray) -> tuple[float, float] | None:
    weights = mask.astype(np.float64)
    total = float(weights.sum())
    if total <= 0.0:
        return None
    rows, cols = np.indices(weights.shape)
    return float((cols * weights).sum() / total), float((rows * weights).sum() / total)


def _symmetric_ink(left: np.ndarray, right: np.ndarray, radius: int = 1) -> float:
    """二值墨迹的对称差（1 px 形态学容差），与 parity 的「墨迹差」同口径。"""
    height, width = left.shape
    grown = np.zeros_like(right)
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            shifted = np.zeros_like(right)
            shifted[
                max(0, -dy) : height + min(0, -dy),
                max(0, -dx) : width + min(0, -dx),
            ] = right[
                max(0, dy) : height + min(0, dy),
                max(0, dx) : width + min(0, dx),
            ]
            grown |= shifted
    grown_left = np.zeros_like(left)
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            shifted = np.zeros_like(left)
            shifted[
                max(0, -dy) : height + min(0, -dy),
                max(0, -dx) : width + min(0, -dx),
            ] = left[
                max(0, dy) : height + min(0, dy),
                max(0, dx) : width + min(0, dx),
            ]
            grown_left |= shifted
    only_left = left & ~grown
    only_right = right & ~grown_left
    return float(only_left.sum() + only_right.sum()) / float(left.size)


def _compose(resvg: Path, chromium: Path, out: Path, *, chromium_version: str) -> None:
    from PIL import Image, ImageDraw

    left = Image.open(resvg).convert("RGB")
    right = Image.open(chromium).convert("RGB")
    if left.size != right.size:
        right = right.resize(left.size, Image.Resampling.LANCZOS)
    gap, margin, caption = 18, 18, 30
    width = left.width + right.width + gap + 2 * margin
    height = left.height + caption + 2 * margin
    sheet = Image.new("RGB", (width, height), "#ffffff")
    sheet.paste(left, (margin, margin + caption))
    sheet.paste(right, (margin + left.width + gap, margin + caption))
    font = _font(caption - 12)
    small = _font(11)
    draw = ImageDraw.Draw(sheet)
    draw.text(
        (margin, margin // 2),
        "SIL-1227 · 行 104 静态首帧 · 同一份 IR 的两端出图",
        fill="#1d1d1b",
        font=font,
    )
    draw.text(
        (margin, margin + caption - 16),
        "resvg 0.47.0 · skia SVG 设备",
        fill="#555555",
        font=small,
    )
    draw.text(
        (margin + left.width + gap, margin + caption - 16),
        f"{chromium_version} · 查看器 DOM SVG",
        fill="#555555",
        font=small,
    )
    sheet.save(out)


def _font(size: int):
    from PIL import ImageFont

    candidates = [
        REPO / ".pixi" / "envs" / "dev" / "fonts" / "NotoSansCJKsc-VF.ttf",
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
        REPO / ".pixi" / "envs" / "dev" / "fonts" / "DejaVuSans.ttf",
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return ImageFont.truetype(str(candidate), size)
    return ImageFont.load_default()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--out", type=Path, default=HERE / "out" / "dual", metavar="DIR")
    options = parser.parse_args(argv)
    options.out.mkdir(parents=True, exist_ok=True)

    scene = _scene()
    scene_bytes = ir.encode(scene)
    print(
        f"IR {len(scene_bytes)} B，页面 {scene.size[0]:g} × {scene.size[1]:g} pt，"
        f"resvg {resvg_version()}"
    )
    resvg_png = _resvg_leg(scene, scene_bytes, options.out)
    chromium_png, chromium_version = _chromium_leg(scene, scene_bytes, options.out)

    left = _load(resvg_png)
    right = _load(chromium_png)
    if left.shape != right.shape:
        raise SystemExit(f"两端 PNG 尺寸不一致：{left.shape} vs {right.shape}")
    left_bbox, right_bbox = _bbox(_ink(left)), _bbox(_ink(right))
    left_centre, right_centre = _centroid(_ink(left)), _centroid(_ink(right))
    if left_bbox is None or right_bbox is None or left_centre is None or right_centre is None:
        raise SystemExit("有一端整页没有墨迹")
    bbox_delta = [abs(a - b) for a, b in zip(left_bbox, right_bbox, strict=True)]
    centre_delta = [abs(a - b) for a, b in zip(left_centre, right_centre, strict=True)]
    diff = float(np.abs(left.astype(np.float64) - right.astype(np.float64)).mean() / 255.0)
    ink = _symmetric_ink(_ink(left), _ink(right))
    body_left, body_right = left[TITLE_BAND:], right[TITLE_BAND:]
    body_ink = _symmetric_ink(_ink(body_left), _ink(body_right))
    body_diff = float(
        np.abs(body_left.astype(np.float64) - body_right.astype(np.float64)).mean() / 255.0
    )
    numbers = {
        "ir_bytes": len(scene_bytes),
        "resvg": resvg_version(),
        "chromium": chromium_version,
        "resvg_png": str(resvg_png),
        "chromium_png": str(chromium_png),
        "size_px": [int(left.shape[1]), int(left.shape[0])],
        "ink_bbox_resvg": left_bbox,
        "ink_bbox_chromium": right_bbox,
        "ink_bbox_max_delta_pt": max(bbox_delta),
        "ink_centroid_max_delta_pt": max(centre_delta),
        "ink_symmetric_difference": ink,
        "mean_abs_diff": diff,
        "ink_symmetric_difference_body": body_ink,
        "mean_abs_diff_body": body_diff,
    }
    side = options.out / "side-by-side.png"
    _compose(resvg_png, chromium_png, side, chromium_version=chromium_version)
    numbers["side_by_side_png"] = str(side)
    (options.out / "dual.json").write_text(
        json.dumps(numbers, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        f"全图：墨迹包围盒差 {max(bbox_delta):.0f} pt，重心差 {max(centre_delta):.2f} pt，"
        f"二值墨迹对称差 {ink:.3%}，全通道均值差 {diff:.3%}"
    )
    print(
        f"标题带以外（y ≥ {TITLE_BAND} px，tile 区）：二值墨迹对称差 {body_ink:.3%}，"
        f"全通道均值差 {body_diff:.3%}"
    )
    print(f"并排图：{side}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
