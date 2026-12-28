#!/usr/bin/env python3
"""Record docs/guard-change.webp: the lookout taking over the watch, for release notes.

Usage: python tools/make_guard_preview.py

Opens the window's own page (webui.preview_page, English, nothing sent anywhere) in headless Edge,
switches to the live tab and records the card while the scene plays, speech bubbles included.
Needs Playwright and Pillow at build time only. Windows only (Edge).
"""
import base64
import io
import os
import sys
import tempfile
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import codex_routing_detector_gui as gui
import codex_routing_webui as webui

OUT = ROOT / "docs" / "guard-change.webp"
FPS, SECONDS, WIDTH = 20, 8.4, 900  # the scene takes 5.9 s, then she stands on duty before it loops


def main() -> int:
    frames = []
    with tempfile.TemporaryDirectory(prefix="guard-") as tmp, sync_playwright() as p:
        os.environ[gui.SETTINGS_ENV] = str(Path(tmp) / "settings.json")  # never the user's own settings
        app = webui.WebApp(lang="en", fake=True, update_check=False, confirm=False)
        html = Path(tmp) / "page.html"
        html.write_text(webui.preview_page(dict(app.init(), showGuide=False)), encoding="utf-8")
        app.shutdown()
        browser = p.chromium.launch(channel="msedge", headless=True)
        page = browser.new_context(viewport={"width": 1240, "height": 640}, reduced_motion="no-preference").new_page()
        page.goto(html.as_uri())
        page.wait_for_timeout(1500)
        cdp = page.context.new_cdp_session(page)

        def on_frame(f: dict) -> None:
            frames.append((f["metadata"]["timestamp"], f["data"]))
            cdp.send("Page.screencastFrameAck", {"sessionId": f["sessionId"]})

        cdp.on("Page.screencastFrame", on_frame)
        cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 97, "maxWidth": 1240, "maxHeight": 640})
        page.evaluate("selectTab('live')")
        page.wait_for_function("!document.getElementById('guard').classList.contains('hidden')", timeout=5000)
        start = page.evaluate("Date.now() / 1000")
        page.wait_for_timeout(int(SECONDS * 1000) + 300)
        cdp.send("Page.stopScreencast")
        box = page.locator("#l-hero").bounding_box()
        browser.close()

    crop = (round(box["x"]), round(box["y"]), round(box["x"] + box["width"]), round(box["y"] + box["height"]))
    size = (WIDTH, round(WIDTH * (crop[3] - crop[1]) / (crop[2] - crop[0])))
    pictures, last = [], 0
    for n in range(int(SECONDS * FPS)):
        while last + 1 < len(frames) and frames[last + 1][0] <= start + 0.1 + n / FPS:
            last += 1
        shot = Image.open(io.BytesIO(base64.b64decode(frames[last][1]))).convert("RGB")
        pictures.append(shot.crop(crop).resize(size, Image.LANCZOS))
    pictures[0].save(OUT, save_all=True, append_images=pictures[1:], duration=1000 // FPS, loop=0, quality=74, method=4)
    print(f"wrote {OUT} {size}, {len(pictures)} pictures from {len(frames)} frames, {OUT.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
