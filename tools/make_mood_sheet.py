#!/usr/bin/env python3
"""Draw docs/mascot-moods.png and docs/lookout-moods.png: each character's moods side by side,
for release notes.

Usage: python tools/make_mood_sheet.py

Reads art/source/mood_*.png and lookout_*.png and lays them out on the window's navy night, each above a chip in the
colour the window gives that verdict. Uses Segoe UI from the Windows fonts folder. Needs Pillow at
build time only.
"""
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FONTS = Path("C:/Windows/Fonts")

# (picture, chip text, chip colour, caption) in the order the sheet shows them
MOODS = (
    ("mood_ok", "All good", (52, 211, 153), "The model you picked answered"),
    ("mood_rerouted", "Rerouted", (251, 91, 113), "Another model answered instead"),
    ("mood_error", "Needs a look", (251, 191, 36), "Something needs a look"),
    ("mood_idle", "Nothing yet", (167, 139, 250), "No responses to show yet"),
)
LOOKOUT = (
    ("lookout_idle", "Off duty", (167, 139, 250), "Waiting for you to press start"),
    ("lookout_run", "On watch", (56, 189, 248), "Watching every answer come in"),
    ("lookout_ok", "All clear", (52, 211, 153), "Every model is the one you asked for"),
    ("lookout_bad", "Rerouted!", (251, 91, 113), "Another model answered instead"),
    ("lookout_warn", "Hmm?", (251, 191, 36), "Something needs a look"),
)
# moods, file name, how many pixels to fade in at the top (some of the lookout's pictures end there)
SHEETS = ((MOODS, "mascot-moods.png", 0), (LOOKOUT, "lookout-moods.png", 22))
CELL_W, PIC, TOP, PAD = 330, 300, 34, 28
H = 470


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / name), size)


def draw(moods: tuple, out: Path, fade: int) -> None:
    W = PAD * 2 + CELL_W * len(moods)
    # navy night with two soft glows, as in the window
    img = Image.new("RGBA", (W, H), (14, 16, 36, 255))
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    g = ImageDraw.Draw(glow)
    g.ellipse((-200, -260, 600, 300), fill=(91, 63, 180, 90))
    g.ellipse((W - 520, H - 220, W + 200, H + 300), fill=(150, 40, 80, 60))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(120)))

    chip_font, cap_font = font("seguisb.ttf", 21), font("segoeui.ttf", 17)
    for i, (name, chip, colour, caption) in enumerate(moods):
        x0 = PAD + i * CELL_W
        cx = x0 + CELL_W // 2
        # a faint ring in the verdict's colour behind her
        ring = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        r = ImageDraw.Draw(ring)
        r.ellipse((cx - 130, TOP + 20, cx + 130, TOP + 280), fill=colour + (38,))
        img.alpha_composite(ring.filter(ImageFilter.GaussianBlur(28)))
        line = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(line).ellipse((cx - 130, TOP + 20, cx + 130, TOP + 280), outline=colour + (90,), width=2)
        img.alpha_composite(line)

        pic = Image.open(ROOT / "art" / "source" / f"{name}.png").convert("RGBA")
        pic.thumbnail((PIC, PIC), Image.LANCZOS)
        if fade:
            ramp = Image.new("L", pic.size, 255)
            for y in range(fade):
                ramp.paste(255 * y // fade, (0, y, pic.width, y + 1))
            pic.putalpha(ImageChops.multiply(pic.getchannel("A"), ramp))
        img.alpha_composite(pic, (cx - pic.width // 2, TOP + PIC - pic.height))  # all stand on one line

        # the chip, as in the window: tinted fill, coloured text (drawn on its own layer, so the
        # see-through fill blends instead of replacing the pixels under it)
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        tw = d.textlength(chip, font=chip_font)
        cy = TOP + PIC + 26
        d.rounded_rectangle((cx - tw / 2 - 18, cy, cx + tw / 2 + 18, cy + 38), radius=19,
                            fill=colour + (40,), outline=colour + (120,), width=1)
        d.text((cx, cy + 19), chip, font=chip_font, fill=colour + (255,), anchor="mm")
        d.text((cx, cy + 66), caption, font=cap_font, fill=(185, 190, 215, 255), anchor="mm")
        img.alpha_composite(layer)

    img.convert("RGB").save(out, optimize=True)
    print(f"wrote {out} {img.size}")


def main() -> int:
    for moods, name, fade in SHEETS:
        draw(moods, ROOT / "docs" / name, fade)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
