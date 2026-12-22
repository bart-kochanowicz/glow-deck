"""Obraz ekranu 480 × 320 z pomiarami."""
from datetime import datetime
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

from glowdeck.platforms.base import Sample
from glowdeck.profiles import DEFAULT_HEADER

WIDTH, HEIGHT = 480, 320
# Multiples of 8 stay neutral after conversion to RGB565.
BACKGROUND, CARD, TRACK = "#101010", "#202020", "#383838"


@lru_cache
def font(size):
    for family in ("Lato-Bold.ttf", "DejaVuSans-Bold.ttf", "segoeuib.ttf"):
        try:
            return ImageFont.truetype(family, size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


@lru_cache(maxsize=64)
def fit_header(text, width):
    for size in range(19, 12, -1):
        if font(size).getlength(text) <= width:
            return text, size
    while text and font(13).getlength(text + "…") > width:
        text = text[:-1]
    return text + "…", 13


class Canvas:
    """Draw in LCD coordinates, optionally on a denser image for the panel preview."""
    def __init__(self, scale):
        self.scale = scale
        self.image = Image.new("RGB", (WIDTH * scale, HEIGHT * scale), BACKGROUND)
        self.draw = ImageDraw.Draw(self.image)

    def box(self, box):
        # Pillow includes the last pixel, so scale the edge behind it.
        left, top, right, bottom = box
        s = self.scale
        return left * s, top * s, (right + 1) * s - 1, (bottom + 1) * s - 1

    def rounded_rectangle(self, box, radius, fill):
        self.draw.rounded_rectangle(self.box(box), radius * self.scale, fill)

    def arc(self, box, start, end, fill, width):
        self.draw.arc(self.box(box), start, end, fill, width * self.scale)

    def text(self, position, text, size, fill, anchor):
        x, y = position
        self.draw.text((x * self.scale, y * self.scale), text, font=font(size * self.scale),
                       fill=fill, anchor=anchor)


def frame(sample, accent, layout="gauges", header=DEFAULT_HEADER, scale=1):
    cpu, tc, gpu, tg, used, total, cpu_watts, gpu_watts = Sample(*sample)
    draw = Canvas(scale)
    white, muted = "#f8f8f8", "#a8a8a8"

    def label(x, y, text, size, color=white, anchor="lm"):
        draw.text((x, y), text, size, color, anchor)

    def temperature(value):
        return f"{value}°C" if value is not None else "—"

    def power(value):
        return f"{value} W" if value is not None else "— W"

    chips = (("CPU", cpu, temperature(tc), power(cpu_watts)),
             ("GPU", gpu, temperature(tg), power(gpu_watts)))
    ram = round(100 * used / total)
    now = datetime.now()
    if header.strip():
        text, size = fit_header(header.strip(), 285 if layout == "clock" else 330)
        label(22, 31, text, size, accent)
    if layout == "clock":
        label(458, 31, now.strftime("%d.%m.%Y"), 22, muted, "rm")
        label(240, 125, now.strftime("%H:%M"), 110, accent, "mm")
        cards = (*chips, ("RAM", ram, f"{ram}%", f"{used:.1f} GB"))
        for x, (name, _, value, detail) in zip((85, 240, 395), cards, strict=True):
            draw.rounded_rectangle((x-70, 207, x+70, 304), 17, CARD)
            label(x, 225, name, 17, muted, "mm")
            label(x, 255, value, 29, anchor="mm")
            label(x, 285, detail, 20, anchor="mm")
        return draw.image

    label(458, 31, now.strftime("%H:%M"), 25, anchor="rm")
    if layout == "bars":
        rows = (*chips, ("RAM", ram, f"{used:.1f} / {total:.1f} GB", None))
        for y, (name, value, detail, watts) in zip((72, 154, 236), rows, strict=True):
            label(22, y+10, name, 22)
            if watts is None:
                label(240, y+10, detail, 21, muted, "mm")
            else:
                label(178, y+10, detail, 21, muted, "mm")
                label(300, y+10, watts, 21, muted, "mm")
            label(458, y+10, f"{value}%" if value is not None else "—", 23, anchor="rm")
            draw.rounded_rectangle((22, y+35, 458, y+55), 9, TRACK)
            if value and value > 0:
                draw.rounded_rectangle((22, y+35, 22+round(4.36*value), y+55), 9, accent)
        return draw.image

    for x, (name, value, temp, watts) in zip((14, 246), chips, strict=True):
        draw.rounded_rectangle((x, 62, x+220, 218), 20, CARD)
        box = (x+10, 95, x+100, 185)
        draw.arc(box, 135, 405, TRACK, 10)
        if value:
            draw.arc(box, 135, 135 + 2.7 * value, accent, 10)
        label(x+55, 142, f"{value}%" if value is not None else "—", 22, anchor="mm")
        label(x+114, 99, name, 19, muted)
        label(x+112, 139, temp, 27)
        label(x+113, 179, watts, 22)
    label(22, 247, "RAM", 18, muted)
    label(458, 247, f"{used:.1f} / {total:.1f} GB", 22, anchor="rm")
    for i in range(44):
        x = 22 + i * 10
        draw.rounded_rectangle((x, 271, x+6, 300), 2,
                               accent if i < round(44 * used / total) else TRACK)
    return draw.image


def native_frame(image, reverse=False):
    """Keep the Turing controller in its native portrait addressing mode."""
    return image.transpose(Image.Transpose.ROTATE_90 if reverse else Image.Transpose.ROTATE_270)
