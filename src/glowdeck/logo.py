"""Jedno źródło logo dla okna, zasobnika i paska zadań."""
from PIL import Image, ImageDraw

BARS = ((4, 14), (13, 30), (22, 22), (31, 10))  # left edge and height
BAR_WIDTH = 6
COLOR, TILE = "#E6E6E6", "#2A2A2A"
ICON = 42  # icon canvas, with a dark tile that also works on light panels
TILE_RADIUS = 10


def icon_bars():
    left = (ICON - (BARS[-1][0] + BAR_WIDTH - BARS[0][0])) / 2 - BARS[0][0]
    for x, height in BARS:
        yield left + x, (ICON - height) / 2, BAR_WIDTH, height


def svg():
    bars = "".join(f'<rect x="{x:g}" y="{y:g}" width="{w}" height="{h}" rx="{w / 2:g}" fill="{COLOR}"/>'
                   for x, y, w, h in icon_bars())
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{ICON}" height="{ICON}"'
            f' viewBox="0 0 {ICON} {ICON}">'
            f'<rect width="{ICON}" height="{ICON}" rx="{TILE_RADIUS}" fill="{TILE}"/>{bars}</svg>\n')


def icon(size):
    """RGBA icon. Drawn larger first, because Pillow does not smooth edges."""
    scale = 8 * size / ICON
    image = Image.new("RGBA", (8 * size, 8 * size), TILE + "00")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, 8 * size - 1, 8 * size - 1), TILE_RADIUS * scale, TILE)
    for x, y, w, h in icon_bars():
        draw.rounded_rectangle((x * scale, y * scale, (x + w) * scale - 1, (y + h) * scale - 1),
                               w * scale / 2, COLOR)
    return image.resize((size, size), Image.Resampling.BOX)
