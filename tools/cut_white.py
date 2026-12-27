#!/usr/bin/env python3
"""Cut the mascot art, drawn on a plain white background, out into a transparent picture.

Usage:
  python tools/cut_white.py RAW.png OUT.png [--clear X0,Y0,X1,Y1 ...] [--keep X,Y,X,Y,X,Y... ...]
                            [--max 384] [--crop X0,Y0,X1,Y1]

The mint inspector's hair is mint green, so the green key (tools/key_green.py) would eat it; her art is
drawn on white instead. rembg (the isnet-anime model) finds her outline. White background that it kept
is taken out where it is pure white and joined to the background, and so is white inside her outline
that touches the background. Her ribbons are white too, walled off only by thin outlines, so nothing
looser is safe: a pocket of background that a stray strand of hair walls off is named with --clear
(a box in RAW's pixels). The other way round, something white whose outline is open, like the top of the
lookout's sailor cap, is kept with --keep (the corners of a polygon around it). Loose specks are dropped, the edge is pulled in one pixel and softened, and the
edge pixels lose the white they were blended with. --crop cuts the result (before --max), --max shrinks
it so its longer side is at most that many pixels. Needs rembg, scipy, numpy and Pillow at build time
only; rembg loads the isnet-anime model from its own cache (it downloads the model the first time).
"""
import argparse
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

WHITE = 246  # a pixel whose every channel is at least this is background white


def box(text: str):
    x0, y0, x1, y1 = (int(v) for v in text.split(","))
    return x0, y0, x1, y1


def polygon(text: str):
    v = [int(n) for n in text.split(",")]
    if len(v) < 6 or len(v) % 2:
        raise argparse.ArgumentTypeError("a polygon needs at least three X,Y corners")
    return list(zip(v[::2], v[1::2]))


def cut(src: Image.Image, session, clear=(), keep=()) -> Image.Image:
    from rembg import remove
    from scipy import ndimage

    rgb = np.asarray(src.convert("RGB")).astype(np.float32)
    soft = np.asarray(remove(src.convert("RGB"), session=session, only_mask=True), dtype=np.float32) / 255.0

    # pure white joined to the border (through other pure white) is background, whatever rembg said
    white = (rgb >= WHITE).all(-1)
    lab, _ = ndimage.label(white)
    border = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
    bg_white = np.isin(lab, border[border > 0])
    for x0, y0, x1, y1 in clear:
        bg_white[y0:y1, x0:x1] |= white[y0:y1, x0:x1]
    # white that rembg kept inside her outline but that touches the background is background too
    outside = (soft < 0.5) | bg_white
    lab2, _ = ndimage.label(white & ~bg_white)
    touching = np.unique(lab2[ndimage.binary_dilation(outside, iterations=1) & (lab2 > 0)])
    alpha = np.where(bg_white | np.isin(lab2, touching[touching > 0]), 0.0, soft)

    kept = Image.new("L", src.size, 0)
    for corners in keep:
        ImageDraw.Draw(kept).polygon(corners, fill=255)
    alpha = np.maximum(alpha, np.asarray(kept, dtype=np.float32) / 255.0)

    # keep only large pieces: drops the loose specks rembg leaves around the hair
    solid = alpha > 0.5
    lab3, n = ndimage.label(solid)
    if n > 1:
        sizes = ndimage.sum(solid, lab3, range(1, n + 1))
        large = np.isin(lab3, 1 + np.flatnonzero(sizes >= 0.002 * solid.size))
        alpha = np.where(ndimage.binary_dilation(large, iterations=3), alpha, 0.0)

    # pull the edge in one pixel and soften it
    a_img = Image.fromarray((alpha * 255).astype(np.uint8)).filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(0.7))
    a = np.asarray(a_img, dtype=np.float32) / 255.0

    # take the white out of the edge pixels: observed = a * colour + (1 - a) * white
    safe = np.maximum(a, 0.05)[..., None]
    edge = (a > 0) & (a < 0.98)
    rgb = np.where(edge[..., None], np.clip((rgb - (1 - safe) * 255.0) / safe, 0, 255), rgb)
    return Image.fromarray(np.dstack([rgb, a * 255.0]).round().clip(0, 255).astype(np.uint8), "RGBA")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("raw"); ap.add_argument("out")
    ap.add_argument("--clear", type=box, action="append", default=[], metavar="X0,Y0,X1,Y1")
    ap.add_argument("--keep", type=polygon, action="append", default=[], metavar="X,Y,X,Y,X,Y...")
    ap.add_argument("--crop", type=box, default=None, metavar="X0,Y0,X1,Y1")
    ap.add_argument("--max", type=int, default=0)
    a = ap.parse_args(argv)
    from rembg import new_session
    out = cut(Image.open(a.raw), new_session("isnet-anime"), a.clear, a.keep)
    if a.crop:
        out = out.crop(a.crop)
    if a.max:
        out.thumbnail((a.max, a.max), Image.LANCZOS)
    out.save(a.out, optimize=True)
    print(f"wrote {a.out} {out.size}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
