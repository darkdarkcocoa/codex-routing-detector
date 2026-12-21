#!/usr/bin/env python3
"""Draw docs/mascot-moods.png: the mascot's four moods side by side, for release notes.

Usage: python tools/make_mood_sheet.py

Reads art/source/mood_*.png and lays them out on the window's navy night, each above a chip in the
colour the window gives that verdict. Uses Segoe UI from the Windows fonts folder. Needs Pillow at
build time only.
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "mascot-moods.png"
FONTS = Path("C:/Windows/Fonts")

# (picture, chip text, chip colour, caption) in the order the sheet shows them
MOODS = (
    ("mood_ok", "All good", (52, 211, 153), "The model you picked answered"),
    ("mood_rerouted", "Rerouted", (251, 91, 113), "Another model answered instead"),
    ("mood_error", "Needs a look", (251, 191, 36), "Something needs a look"),
    ("mood_idle", "Nothing yet", (167, 139, 250), "No responses to show yet"),
)
CELL_W, PIC, TOP, PAD = 330, 300, 34, 28
W, H = PAD * 2 + CELL_W * len(MOODS), 470


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / name), size)


def main() -> int:
    # navy night with two soft glows, as in the window
    img = Image.new("RGBA", (W, H), (14, 16, 36, 255))
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    g = ImageDraw.Draw(glow)
    g.ellipse((-200, -260, 600, 300), fill=(91, 63, 180, 90))
    g.ellipse((W - 520, H - 220, W + 200, H + 300), fill=(150, 40, 80, 60))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(120)))

    chip_font, cap_font = font("seguisb.ttf", 21), font("segoeui.ttf", 17)
    for i, (name, chip, colour, caption) in enumerate(MOODS):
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
        img.alpha_composite(pic, (cx - pic.width // 2, TOP))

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

    img.convert("RGB").save(OUT, optimize=True)
    print(f"wrote {OUT} {img.size}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
