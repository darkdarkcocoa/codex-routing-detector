#!/usr/bin/env python3
"""Build the mascot's idle loop (an animated WebP) from two stills, without a video model.

Usage: python tools/make_idle_loop.py MAIN.png BLINK.png OUT.webp [--size 240] [--fps 12] [--seconds 6]

MAIN is the main picture, BLINK the same picture with her eyes closed (an inpainting edit of MAIN). Each
is either already cut out (a transparent background) or drawn on flat #00FF00, which is keyed here with
tools/key_green.py. Only the eyes are taken from BLINK (where the two differ around the face), so the
rest of the picture never drifts between frames. On top come effects drawn here: slow breathing, one
blink, a glint sliding across her magnifying glass and a few motes of light rising beside it. Every
effect repeats with the loop, so the last frame leads straight back into the first. Needs numpy and
Pillow at build time only.
"""
import argparse
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
from key_green import key_rgba  # noqa: E402

# Where the magnifying glass sits, as fractions of the square main picture (2026-12-21 render).
LENS = (0.398, 0.304, 0.076)       # centre x, centre y, radius
EYES_BOX = (0.35, 0.24, 0.66, 0.37)  # where the blink may differ: both eyes, the one in the lens too
WORK = 480                          # frames are drawn at twice the output size, then shrunk


def cut_out(img: Image.Image) -> Image.Image:
    """The picture with a transparent background: as it is when it already has one, else keyed green."""
    if img.mode in ("RGBA", "LA") and img.getchannel("A").getextrema()[0] < 255:
        return img.convert("RGBA")
    return key_rgba(img.convert("RGB"))


def eye_mask(main: Image.Image, blink: Image.Image) -> Image.Image:
    """Where the closed eyes differ from the open ones, inside the eye box, feathered."""
    diff = ImageChops.difference(main.convert("RGB"), blink.convert("RGB")).convert("L")
    d = np.asarray(diff.filter(ImageFilter.GaussianBlur(2)), dtype=np.float32)
    w, h = main.size
    x0, y0, x1, y1 = (int(EYES_BOX[0] * w), int(EYES_BOX[1] * h), int(EYES_BOX[2] * w), int(EYES_BOX[3] * h))
    keep = np.zeros_like(d)
    keep[y0:y1, x0:x1] = (d[y0:y1, x0:x1] > 18).astype(np.float32) * 255
    mask = Image.fromarray(keep.astype(np.uint8)).filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(4))
    return mask


def lens_glint(size: int, t: float) -> Image.Image:
    """A diagonal band of light at position t (0..1) across the lens, clipped to the glass."""
    cx, cy, r = LENS[0] * size, LENS[1] * size, LENS[2] * size * 0.9
    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    band = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(band)
    x = cx - 1.6 * r + t * 3.2 * r
    w = r * 0.34
    d.polygon([(x - w, cy - r * 1.2), (x + w, cy - r * 1.2), (x + w - r * 0.9, cy + r * 1.2), (x - w - r * 0.9, cy + r * 1.2)], fill=200)
    band = band.filter(ImageFilter.GaussianBlur(r * 0.12))
    clip = Image.new("L", (size, size), 0)
    ImageDraw.Draw(clip).ellipse((cx - r, cy - r, cx + r, cy + r), fill=255)
    layer.putalpha(ImageChops.multiply(band, clip))
    white = Image.new("RGBA", (size, size), (255, 250, 235, 0))
    white.putalpha(layer.getchannel("A"))
    return white


def frame(base: Image.Image, closed: Image.Image, mask: Image.Image, i: int, n: int) -> Image.Image:
    size = base.width
    phase = i / n
    # one blink, a third of the way in: half, closed, closed, half
    blink = {int(n * .38): .55, int(n * .38) + 1: 1.0, int(n * .38) + 2: 1.0, int(n * .38) + 3: .5}.get(i, 0.0)
    pic = base
    if blink:
        m = mask.point(lambda v: int(v * blink))
        pic = Image.composite(closed, base, m)
    # breathing: a slow rise of the chest, anchored at the bottom edge
    s = 1 + 0.007 * (0.5 - 0.5 * math.cos(2 * math.pi * phase))
    h = round(size * s)
    breathed = pic.resize((size, h), Image.LANCZOS).crop((0, h - size, size, h))
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.alpha_composite(breathed)
    # a glint sweeps the magnifying glass once per loop
    if 0.08 <= phase <= 0.30:
        out.alpha_composite(lens_glint(size, (phase - 0.08) / 0.22))
    # motes of light drifting up beside the glass, on the side away from her face, each on its own loop
    motes = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(motes)
    for k in range(6):
        p = (phase + k / 6) % 1
        x = (LENS[0] - LENS[2] * 1.5) * size + math.sin(2 * math.pi * (p * 1.3 + k * .37)) * size * 0.04 + (k - 2.5) * size * 0.012
        y = (LENS[1] + LENS[2] * 1.1) * size - p * size * 0.30
        a = int(220 * math.sin(math.pi * p))
        rr = size * (0.006 + 0.003 * (k % 3))
        d.ellipse((x - rr * 2.2, y - rr * 2.2, x + rr * 2.2, y + rr * 2.2), fill=(255, 214, 140, a // 5))
        d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=(255, 240, 200, a))
    out.alpha_composite(motes.filter(ImageFilter.GaussianBlur(0.6)))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("main"); ap.add_argument("blink"); ap.add_argument("out")
    ap.add_argument("--size", type=int, default=240)
    ap.add_argument("--fps", type=int, default=12)
    ap.add_argument("--seconds", type=float, default=6)
    a = ap.parse_args(argv)
    main_img, blink_img = Image.open(a.main), Image.open(a.blink)
    if blink_img.size != main_img.size:
        blink_img = blink_img.resize(main_img.size, Image.LANCZOS)
    mask = eye_mask(main_img, blink_img)
    base = cut_out(main_img).resize((WORK, WORK), Image.LANCZOS)
    closed = cut_out(blink_img).resize((WORK, WORK), Image.LANCZOS)
    mask = mask.resize((WORK, WORK), Image.LANCZOS)
    n = round(a.fps * a.seconds)
    # cut to her outline made square, as tools/make_assets.py does with the stills, so the loop and the
    # mood pictures stand at the same size in the card
    x0, y0, x1, y1 = base.getchannel("A").point(lambda v: 255 if v > 20 else 0).getbbox()
    side = max(x1 - x0, y1 - y0)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    box = (round(cx - side / 2), round(cy - side / 2), round(cx + side / 2), round(cy + side / 2))
    frames = [frame(base, closed, mask, i, n).crop(box).resize((a.size, a.size), Image.LANCZOS) for i in range(n)]
    frames[0].save(a.out, save_all=True, append_images=frames[1:], duration=round(1000 / a.fps), loop=0,
                   format="WEBP", quality=72, method=6, lossless=False)
    print(f"wrote {a.out}: {n} frames, {a.size}px, {Path(a.out).stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
