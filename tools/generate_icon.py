"""Draws the application icon from code and writes ikona.png and ikona.ico.

The artwork consists only of geometric primitives defined below, so it has no
third-party source.  Run from the repository root:  python tools/generate_icon.py
"""
import os

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIZE = 1024
TOP = (99, 102, 241)      # indigo, the application accent colour
BOTTOM = (168, 85, 247)   # purple
ICO_SIZES = [(s, s) for s in (16, 20, 24, 32, 40, 48, 64, 128, 256)]


def stroke(draw, points, width, colour):
    """Polyline with round joints and round caps."""
    draw.line(points, fill=colour, width=width, joint="curve")
    r = width / 2
    for x, y in (points[0], points[-1]):
        draw.ellipse((x - r, y - r, x + r, y + r), fill=colour)


def render():
    gradient = Image.new("RGB", (1, 2))
    gradient.putpixel((0, 0), TOP)
    gradient.putpixel((0, 1), BOTTOM)
    background = gradient.resize((SIZE, SIZE), Image.BILINEAR).convert("RGBA")

    mask = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(mask).rounded_rectangle((24, 24, SIZE - 24, SIZE - 24), radius=232, fill=255)
    icon = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    icon.paste(background, (0, 0), mask)

    draw = ImageDraw.Draw(icon)
    white = (255, 255, 255, 255)
    draw.rounded_rectangle((232, 216, 792, 872), radius=72, outline=white, width=48)
    draw.rounded_rectangle((376, 152, 648, 300), radius=36, fill=white)
    draw.ellipse((482, 180, 542, 240), fill=TOP + (255,))
    for y in (420, 564, 708):
        stroke(draw, [(330, y), (372, y + 40), (446, y - 38)], 40, white)
        stroke(draw, [(518, y), (688, y)], 40, white)
    return icon


def main():
    icon = render().resize((256, 256), Image.LANCZOS)
    icon.save(os.path.join(ROOT, "ikona.png"), optimize=True)
    icon.save(os.path.join(ROOT, "ikona.ico"), format="ICO", sizes=ICO_SIZES)


if __name__ == "__main__":
    main()
