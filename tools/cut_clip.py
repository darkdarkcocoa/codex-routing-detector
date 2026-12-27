#!/usr/bin/env python3
"""Cut anime characters out of a clip filmed in front of a plain light-gray wall, into a see-through WebM.

Usage: python tools/cut_clip.py CLIP.mp4 OUT.webm [--width 1340] [--crf 40] [--jobs 4]
It made art/source/guard_change.webm. Needs ffmpeg, Pillow, numpy, scipy and rembg (isnet-anime); about five
minutes for six seconds. White cloth is nearly as light as the wall, so colour alone cannot tell them apart: the
wall is what is flat, has the wall's colour and either reaches the picture's edge or is no character to the network.
"""
import argparse
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage as nd

GLASS = .45  # how solid the magnifier's glass is, and
RING = .45  # how clearly its ring has to stand out: with one in the picture it is above .6, without below .4
FLAT, SOLID = 9, 34  # difference from the wall's colour: below the first it is wall, above the second character
_session = None


def network_mask(img: Image.Image) -> np.ndarray:
    """Where the network sees a character (0..1). A wide picture is looked at in two overlapping halves."""
    global _session
    if _session is None:
        from rembg import new_session
        _session = new_session("isnet-anime", providers=["CPUExecutionProvider"])
    w, h = img.size
    part = min(w, h * 2)
    mask = np.zeros((h, w), np.uint8)
    for x in sorted({0, w - part}):
        seen = np.asarray(_session.predict(img.crop((x, 0, x + part, h)))[0].convert("L"))
        mask[:, x:x + part] = np.maximum(mask[:, x:x + part], seen)
    return mask.astype(np.float32) / 255


def wall_colour(img: np.ndarray, net: np.ndarray) -> np.ndarray:
    """The wall's colour at every pixel, smoothed from where there is surely nothing but wall."""
    usual = np.median(img[net < .05], 0) if (net < .05).any() else np.array([206, 206, 210.])
    sure = (net < .1) & (np.abs(img - usual).max(2) < 16)
    weight = nd.gaussian_filter(sure.astype(np.float32), 18)
    near = np.stack([nd.gaussian_filter(np.where(sure, img[..., c], 0), 18) / np.maximum(weight, 1e-4)
                     for c in range(3)], 2)
    return np.where(weight[..., None] > .02, near, usual)


def magnifier(img: np.ndarray, wall: np.ndarray):
    """(x, y, radius) of the magnifier's glass: a thin dark ring, light just inside and just outside of it."""
    pad = 60
    dark = np.clip((wall.mean(2) - img.mean(2) - 20) / 60, 0, 1)
    seen = np.fft.rfft2(np.pad(np.ones_like(dark), pad))
    dark = np.pad(dark, pad)
    small = np.fft.rfft2(dark)
    y, x = np.indices(dark.shape)
    far = np.hypot(y - dark.shape[0] // 2, x - dark.shape[1] // 2)
    best = (0.0, 0, 0, 0)
    for radius in range(34, 47):
        ring = (np.abs(far - radius) < 1.6).astype(np.float32)
        near = ((np.abs(far - radius + 7) < 2) | (np.abs(far - radius - 7) < 2)).astype(np.float32)
        score = 0
        for mask, sign in ((ring, 1), (near, -1)):  # averages over the part that is inside the picture
            along = np.conj(np.fft.rfft2(np.fft.ifftshift(mask / mask.sum())))
            part = np.fft.irfft2(seen * along, dark.shape)
            score = score + np.where(part > .45, sign * np.fft.irfft2(small * along, dark.shape)
                                     / np.maximum(part, .45), -1)
        at = np.unravel_index(score.argmax(), score.shape)
        best = max(best, (float(score[at]), int(at[1]) - pad, int(at[0]) - pad, radius))
    return best


def cut(img: np.ndarray, net: np.ndarray) -> np.ndarray:
    """RGBA of one frame, without the wall and without its colour in the outlines."""
    img = img.astype(np.float32)
    wall = wall_colour(img, net)
    diff = np.minimum(np.abs(img - wall).max(2), 99)
    # an arm leaving the picture on its own can escape the network: a big solid shape is a character all the same
    lab, n = nd.label(nd.binary_opening(nd.binary_closing(diff > 14, iterations=2), iterations=5))
    if n:
        ids = np.arange(n + 1)
        missed = (np.bincount(lab.ravel(), minlength=n + 1) > 2500) & (np.nan_to_num(nd.mean(net, lab, ids)) < .4)
        missed[0] = False
        net = np.maximum(net, nd.binary_dilation(missed[lab], iterations=6).astype(np.float32))
    lab, n = nd.label(nd.gaussian_filter(diff, .6) < FLAT)
    ids = np.arange(n + 1)
    size = np.bincount(lab.ravel(), minlength=n + 1)
    seen = np.nan_to_num(nd.mean(net, lab, ids))
    at_edge = np.isin(ids, np.r_[lab[0], lab[-1], lab[:, 0], lab[:, -1]])
    is_wall = (at_edge & (seen < .6) & (size > 400)) | ((size > 60) & (seen < .35))
    is_wall[0] = False
    back = is_wall[lab]
    # gaps closed in by hair and arms: perfectly flat and exactly the wall's colour, unlike white cloth or glass
    lab, n = nd.label((nd.uniform_filter(diff, 3) < 5) & ~back)
    if n:
        ids = np.arange(n + 1)
        gap = ((np.bincount(lab.ravel(), minlength=n + 1) > 95) & (nd.mean(diff, lab, ids) < 3.6)
               & (nd.standard_deviation(img.mean(2), lab, ids) < 2.2))
        gap[0] = False
        white = (img.mean(2) > wall.mean(2) + 12) & (np.ptp(img - wall, axis=2) < 12)
        for k in np.flatnonzero(gap):  # with much white around it is a shaded spot on white cloth
            spot = lab == k
            around = nd.binary_dilation(spot, iterations=6) & ~nd.binary_dilation(spot, iterations=2)
            gap[k] = white[around].mean() < .25
        back |= nd.binary_dilation(gap[lab], iterations=2) & (diff < 16)
    # the glass shows the wall too: in parts it would be taken for wall, in others not, and flicker
    found, cx, cy, radius = magnifier(img, wall)
    y, x = np.indices(diff.shape)
    glass = (np.hypot(y - cy, x - cx) < radius - 1) if found > RING else np.zeros(diff.shape, bool)
    back &= ~glass
    inside = nd.distance_transform_edt(~back)
    soft = np.clip((diff - FLAT * .6) / (SOLID - FLAT * .6), 0, 1)
    alpha = np.where(back, 0, np.where(inside <= 3.2, np.maximum(soft, np.clip((inside - 1.6) / 1.6, 0, 1)), 1.0))
    # the outline mixes the wall with the colour just inside it: how far along the way from one to the other is it?
    idx = nd.distance_transform_edt(inside <= 3.5, return_indices=True)[1]
    core = img[idx[0], idx[1]]
    way = core - wall
    length = (way ** 2).sum(2)
    share = np.clip(((img - wall) * way).sum(2) / np.maximum(length, 1), 0, 1)
    close = np.hypot(*(idx - np.indices(diff.shape))) < 5
    ink = img.mean(2) < core.mean(2) - 12  # drawn lines stay as they are
    alpha = np.where(~back & (inside <= 3) & (length > 45 ** 2) & close & ~ink, share, alpha)
    alpha = np.where((net < .25) & ~back, np.minimum(alpha, soft), alpha)  # smears and wisps
    lab, _ = nd.label(alpha > .08)
    alpha = np.where(np.bincount(lab.ravel())[lab] < 90, 0, alpha)  # specks
    # hair, bow or face seen through the glass: much darker or lighter than the wall, or with a colour of its own
    tint = np.ptp(img - wall, axis=2)
    behind = np.clip(np.maximum((nd.gaussian_filter(diff, 1.5) - 20) / 16, (nd.gaussian_filter(tint, 1.5) - 8) / 8),
                     0, 1)
    alpha = np.where(glass, GLASS + (1 - GLASS) * behind, alpha)
    a = alpha[..., None]
    colour = np.clip(np.where(a > .02, (img - (1 - a) * wall) / np.maximum(a, .02), img), 0, 255)
    colour = np.where(glass[..., None], img, colour)
    out = np.dstack([colour, alpha * 255]).round().astype(np.uint8)
    out[-4:] = out[-5]  # the last rows are the picture's own edge
    return out


def one_frame(path: Path) -> None:
    img = Image.open(path).convert("RGB")
    Image.fromarray(cut(np.asarray(img), network_mask(img)), "RGBA").save(path)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("clip")
    ap.add_argument("out")
    ap.add_argument("--width", type=int, default=1340)
    ap.add_argument("--crf", type=int, default=40)
    ap.add_argument("--fps", type=int, default=24)
    ap.add_argument("--jobs", type=int, default=4)
    args = ap.parse_args()
    ffmpeg = ["ffmpeg", "-y", "-loglevel", "error"]
    with tempfile.TemporaryDirectory(prefix="cut-clip-") as tmp:
        subprocess.run([*ffmpeg, "-i", args.clip, f"{tmp}/%04d.png"], check=True)
        frames = sorted(Path(tmp).glob("*.png"))
        with ProcessPoolExecutor(args.jobs) as pool:
            list(pool.map(one_frame, frames))
        subprocess.run([*ffmpeg, "-framerate", str(args.fps), "-i", f"{tmp}/%04d.png",
                        "-vf", f"scale={args.width}:-2:flags=lanczos", "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p",
                        "-b:v", "0", "-crf", str(args.crf), "-row-mt", "1", "-cpu-used", "2", "-auto-alt-ref", "0",
                        "-an", args.out], check=True)
    print(f"{args.out}: {len(frames)} frames, {Path(args.out).stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
