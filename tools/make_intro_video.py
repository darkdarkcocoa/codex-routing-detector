#!/usr/bin/env python3
"""Make the intro video: docs/intro/intro-<voice>.mp4, the subtitles, the poster and the README's preview.

Usage: python tools/make_intro_video.py VOICES [--work DIR [--mux-only]]

VOICES is a folder with one 48 kHz WAV per line and language, `<en|ja|zh>_<line id>.wav`, read from
art/intro/script.json (see art/README.md; the voice files are not in the repository).
The picture is the window's own page in --fake mode, inside art/intro/stage.html, recorded in headless
Edge: sample data only, nothing is sent anywhere. All voices share one picture, so every line starts
at the same moment in each language. Needs Playwright, Pillow, numpy, soundfile and ffmpeg. Windows only.
"""
import argparse
import base64
import json
import os
import queue
import subprocess
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "docs" / "intro"
VOICES, SUBS = ("en", "ja", "zh"), ("ko", "en", "ja", "zh")
LINES = json.loads((ROOT / "art" / "intro" / "script.json").read_text(encoding="utf-8"))
RATE = 48000
FIRST = 0.7
# seconds of quiet after each line (the longest voice counts)
GAP = {"hi": .5, "ask": .5, "server": .5, "good": 1.0, "caught": 1.0, "map": 1.2, "meet": 2.7, "watch": 1.7, "private": .6, "bye": 2.6}


def timeline(voices: Path) -> tuple:
    """(start, longest voice) per line id, and the length of the film."""
    cues, t = {}, FIRST
    for line in LINES:
        longest = max(sf.info(str(voices / f"{v}_{line['id']}.wav")).duration for v in VOICES)
        cues[line["id"]] = (t, longest)
        t += longest + GAP[line["id"]]
    return cues, t


def record(cues: dict, length: float, work: Path) -> list:
    """Play the scenes and write work/picture.mp4. Returns the sound effects as (time, name)."""
    from playwright.sync_api import sync_playwright
    os.environ["CODEX_ROUTING_DETECTOR_SETTINGS"] = str(work / "settings.json")  # never the user's own
    import codex_routing_detector as cmc
    import codex_routing_detector_gui as gui
    import codex_routing_webui as webui
    assert gui.install_fake_runner()
    served = {"by": b"gpt-6.3-astra"}
    capture = cmc.run_capture

    def fake_capture(*a, **k):  # the bundled run, told with today's model name
        time.sleep(0.15)
        code, out, log, late = capture(*a, **k)
        return code, out, log.replace(b"gpt-6-astra", b"gpt-6.3-astra").replace(b"gpt-5.6-luna", served["by"]), late

    cmc.run_capture = fake_capture
    app = webui.WebApp(lang="en", fake=True, update_check=False, confirm=False)
    for key in ("skip_live_guide", "skip_confirm_live", "skip_confirm_agents", "skip_confirm"):
        app.settings[key] = True
    app.fake_step = 0.3
    app.set_option("model", "gpt-6.3-astra")
    todo = queue.Queue()

    class Window:
        def evaluate_js(self, code, *_):
            todo.put(code)

        def __getattr__(self, _name):
            return lambda *a, **k: None

    def feed_live():  # the window's own sample session, with the model name the film talks about
        def put(event):
            name, data = event
            if name == "message":
                data = replace(data, text=data.text.replace('"gpt-6-astra"', '"gpt-6.3-astra"'))
            app.monitor.events.put((name, data))
        gui.feed_fake_live(SimpleNamespace(monitor=SimpleNamespace(events=SimpleNamespace(put=put))))

    stub = ("<script>window.pywebview={api:new Proxy({},{get:(t,k)=>(...a)=>window.pyapi(String(k),a)})};"
            "addEventListener('DOMContentLoaded',()=>setTimeout(()=>dispatchEvent(new Event('pywebviewready')),50));</script>"
            "<style>::-webkit-scrollbar{display:none}</style>")
    html = work / "page.html"
    html.write_text(webui.build_page().replace("</head>", stub + "</head>", 1), encoding="utf-8")
    frames, sounds, pos = [], [], [900.0, 640.0]
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        ctx = browser.new_context(viewport={"width": 1280, "height": 720}, device_scale_factor=1.5,
                                  reduced_motion="no-preference")
        page = ctx.new_page()
        page.on("pageerror", lambda e: print("PAGE ERROR", e))
        page.expose_function("pyapi", lambda name, args: getattr(app, name)(*args))
        app.window = Window()
        page.goto((ROOT / "art" / "intro" / "stage.html").as_uri())
        page.evaluate("u => { $('app').src = u; }", html.as_uri())
        page.wait_for_timeout(2000)
        inner = next(f for f in page.frames if f.url == html.as_uri())
        cdp = ctx.new_cdp_session(page)

        def on_frame(f):
            frames.append((f["metadata"]["timestamp"], f["data"]))
            cdp.send("Page.screencastFrameAck", {"sessionId": f["sessionId"]})

        cdp.on("Page.screencastFrame", on_frame)
        cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 93, "maxWidth": 1920, "maxHeight": 1080})
        page.evaluate("card('k-hi')")
        began = time.time()

        def until(t):
            while time.time() - began < t:
                while not todo.empty():
                    inner.evaluate(todo.get())
                page.wait_for_timeout(15)

        def now():
            return time.time() - began

        def click(selector):
            box = inner.locator(selector).bounding_box()
            x, y = box["x"] + min(box["width"] / 2, 130), box["y"] + box["height"] / 2
            x0, y0 = pos
            start = now()
            while now() - start < 0.5:
                k = (now() - start) / 0.5
                k = k * k * (3 - 2 * k)
                page.evaluate("p => cur(...p)", [x0 + (x - x0) * k, y0 + (y - y0) * k])
                until(now() + 0.02)
            pos[:] = [x, y]
            page.evaluate("p => { cur(...p); ping(...p); }", pos)
            sounds.append((now(), "click"))
            page.mouse.click(x, y)

        def wait(ready):
            limit = now() + 10
            while not ready():
                if now() > limit:
                    sys.exit(f"the sample data did not arrive in time ({now():.1f} s)")
                until(now() + 0.05)

        def scroll(y):
            inner.evaluate("y => window.scrollTo({top: y, behavior: 'smooth'})", y)

        at = {name: start for name, (start, _) in cues.items()}
        page.evaluate("p => cur(...p)", pos)
        sounds.append((0.35, "hello"))
        until(at["ask"] - 0.3); page.evaluate("card('k-ask')")
        until(at["server"] - 0.3); page.evaluate("card('k-server')")
        until(at["good"] - 0.7); page.evaluate("card(''); cam(1.06)")
        until(at["good"] - 0.1); click("#c-cta")
        wait(lambda: app.result is not None)
        sounds.append((now(), "good"))
        until(at["caught"] - 0.4); served["by"] = b"gpt-5.6-luna"; app.result = None; click("#c-cta")
        wait(lambda: app.result is not None)
        sounds.append((now(), "bad")); page.evaluate("cam(1.08)")
        until(at["map"] - 0.8); page.evaluate("cam(1)"); until(at["map"] - 0.5); click("#mode-agents")
        until(at["map"] + 0.4); click("#c-cta"); until(now() + 0.5); scroll(330)
        until(at["meet"] - 0.9); scroll(0)
        until(at["meet"] - 0.6); click("#tab-live"); sounds.append((now() + 3.96, "clap"))
        until(at["watch"] - 0.6); click("#l-cta")
        until(at["watch"] + 1.4); feed_live()
        wait(lambda: app.build_vm()["live"]["buddy"] == "bad")
        sounds.append((now(), "bad")); until(now() + 2.0); scroll(300)
        until(at["private"] - 0.5); page.evaluate("card('k-private')")
        until(at["bye"] - 0.3); page.evaluate("card('k-bye')"); sounds.append((at["bye"] - 0.1, "good"))
        until(length + 0.2)
        cdp.remove_listener("Page.screencastFrame", on_frame)
        cdp.send("Page.stopScreencast")
        browser.close()
    app.stop_live()
    app.shutdown()
    listing = work / "list.txt"
    with open(listing, "w") as f:
        for i, (t, data) in enumerate(frames):
            (work / f"f{i:05d}.jpg").write_bytes(base64.b64decode(data))
            begin = began if i == 0 else t
            end = frames[i + 1][0] if i + 1 < len(frames) else t + 0.1
            f.write(f"file 'f{i:05d}.jpg'\nduration {max(end - begin, 0.001):.4f}\n")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing), "-vf",
                    "fps=30,scale=1920:1080:flags=lanczos", "-t", f"{length:.2f}", "-c:v", "libx264", "-crf", "28",
                    "-preset", "slow", "-tune", "animation", "-pix_fmt", "yuv420p", str(work / "picture.mp4")], check=True)
    print(f"{len(frames)} frames in {length:.1f} s")
    return sounds


def effect(name: str) -> np.ndarray:
    """Small synthetic sounds, quiet enough to stay under the voice."""
    def tone(freq, sec, fall):
        t = np.arange(int(sec * RATE)) / RATE
        return (np.sin(2 * np.pi * freq * t) + .25 * np.sin(4 * np.pi * freq * t)) * np.exp(-t * fall) * np.minimum(1, t / .004)

    def chain(notes, step, fall, gain):
        out = np.zeros(int((step * len(notes) + .7) * RATE))
        for i, freq in enumerate(notes):
            n, a = tone(freq, .7, fall), int(i * step * RATE)
            out[a:a + len(n)] += n
        return out * gain

    if name == "good":
        return chain((784, 988, 1319), .085, 7, .05)
    if name == "hello":
        return chain((659, 784, 1047, 1319), .11, 7, .045)
    if name == "bad":
        return chain((523, 392), .13, 8, .06)
    noise = np.random.default_rng(3).standard_normal(int(.12 * RATE))
    t = np.arange(len(noise)) / RATE
    if name == "clap":
        return np.diff(noise, prepend=0) * np.exp(-t * 55) * .11
    return np.diff(noise, prepend=0) * np.exp(-t * 420) * .05


def stamp(t: float) -> str:
    return f"{int(t // 60):02d}:{t % 60:06.3f}"


def mux(voices: Path, cues: dict, length: float, work: Path, sounds: list) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for voice in VOICES:
        mix = np.zeros((int(length * RATE), 2))
        for name, (start, _) in cues.items():
            x, rate = sf.read(str(voices / f"{voice}_{name}.wav"), always_2d=True)
            assert rate == RATE
            a = int(start * RATE)
            mix[a:a + len(x)] += x[:, :1] if x.shape[1] == 1 else x
        for t, name in sounds:
            x, a = effect(name), int(t * RATE)
            x = x[:max(0, len(mix) - a)]
            mix[a:a + len(x)] += x[:, None]
        wav = work / f"{voice}.wav"
        sf.write(str(wav), np.clip(mix, -.97, .97), RATE, subtype="PCM_24")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(work / "picture.mp4"), "-i", str(wav), "-map", "0:v",
                        "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
                        str(OUT / f"intro-{voice}.mp4")], check=True)
    for lang in SUBS:
        rows = ["WEBVTT", ""]
        for line in LINES:
            start, longest = cues[line["id"]]
            rows += [f"{stamp(start)} --> {stamp(start + longest + .3)}", line[lang], ""]
        (OUT / f"subtitles-{lang}.vtt").write_text("\n".join(rows), encoding="utf-8", newline="\n")
    for f in sorted(OUT.glob("intro-*.mp4")):
        print(f.name, f"{f.stat().st_size:,}")


def stills(cues: dict, length: float, work: Path) -> None:
    """The player's poster (the last card) and the moving preview the READMEs link from."""
    from PIL import Image, ImageDraw, ImageFont
    film = str(work / "picture.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{length - .8:.2f}", "-i", film, "-frames:v", "1", "-vf",
                    "scale=1280:-1", "-q:v", "3", str(OUT / "poster.jpg")], check=True)
    at = {name: start for name, (start, _) in cues.items()}
    size, fps, pictures = (800, 450), 12, []
    label = f"Watch with sound  {int(length // 60)}:{int(length % 60):02d}"
    font = ImageFont.truetype("C:/Windows/Fonts/seguisb.ttf", 19)
    for start, seconds in ((at["hi"] + .9, 2.0), (at["ask"] + 2.2, 1.6), (at["caught"] + 1.2, 2.2), (at["map"] + 2.4, 2.4),
                           (at["meet"] + 1.0, 4.6), (at["watch"] + 1.2, 2.0), (at["bye"] + 3.0, 2.0)):
        raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{start:.2f}", "-t", f"{seconds}", "-i", film, "-vf",
                              f"fps={fps},scale={size[0]}:{size[1]}:flags=lanczos", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             capture_output=True, check=True).stdout
        step = size[0] * size[1] * 3
        for i in range(len(raw) // step):
            pic = Image.frombytes("RGB", size, raw[i * step:(i + 1) * step]).convert("RGBA")
            over = Image.new("RGBA", size, (0, 0, 0, 0))
            d = ImageDraw.Draw(over)
            wide = d.textlength(label, font=font) + 66
            x, y = (size[0] - wide) / 2, size[1] - 58
            d.rounded_rectangle((x, y, x + wide, y + 42), radius=21, fill=(139, 92, 255, 238), outline=(230, 220, 255, 255))
            d.polygon([(x + 22, y + 12), (x + 22, y + 30), (x + 38, y + 21)], fill="white")
            d.text((x + 48, y + 21), label, font=font, fill="white", anchor="lm")
            pictures.append(Image.alpha_composite(pic, over).convert("RGB"))
    pictures[0].save(OUT / "preview.webp", save_all=True, append_images=pictures[1:], duration=1000 // fps, loop=0,
                     quality=66, method=4)
    print(f"preview.webp {len(pictures)} pictures, {(OUT / 'preview.webp').stat().st_size:,} bytes")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("voices", type=Path)
    ap.add_argument("--work", type=Path, default=None, help="keep the recording here")
    ap.add_argument("--mux-only", action="store_true", help="reuse the recording in --work")
    args = ap.parse_args()
    work = args.work or Path(tempfile.mkdtemp(prefix="intro-"))
    work.mkdir(parents=True, exist_ok=True)
    cues, length = timeline(args.voices)
    keep = work / "sounds.json"
    if args.mux_only:
        sounds = json.loads(keep.read_text())
    else:
        sounds = record(cues, length, work)
        keep.write_text(json.dumps(sounds))
    mux(args.voices, cues, length, work, sounds)
    stills(cues, length, work)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
