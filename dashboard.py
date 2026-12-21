"""Odczyt statystyk Linuksa i obraz ekranu 480 × 320."""
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from profiles import DEFAULT_HEADER


def cpu_times():
    with open("/proc/stat") as f:
        fields = list(map(int, f.readline().split()[1:9]))
    return sum(fields), fields[3] + fields[4]


def number(path):
    try:
        return int(path.read_text())
    except (OSError, ValueError):
        return None


class Monitor:
    def __init__(self):
        self.previous = cpu_times()

    def sample(self):
        total, idle = cpu_times()
        elapsed = total - self.previous[0]
        cpu = round(100 * (1 - (idle - self.previous[1]) / elapsed)) if elapsed else None
        self.previous = total, idle
        ram = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, value = line.split(":", 1)
            ram[key] = int(value.split()[0])
        used = ram["MemTotal"] - ram["MemAvailable"]
        temps = {}
        for path in Path("/sys/class/hwmon").glob("hwmon*"):
            try:
                name = (path / "name").read_text().strip()
            except OSError:
                continue
            value = number(path / "temp1_input")
            if value is not None:
                temps[name] = round(value / 1000)
        gpu = next((number(p) for p in Path("/sys/class/drm").glob("card*/device/gpu_busy_percent")), None)
        return (cpu, temps.get("k10temp", temps.get("coretemp")), gpu, temps.get("amdgpu"),
                used / 1048576, ram["MemTotal"] / 1048576)


@lru_cache
def font(size):
    for family in ("Lato-Bold.ttf", "DejaVuSans-Bold.ttf"):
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


def frame(sample, accent, layout="gauges", header=DEFAULT_HEADER):
    cpu, tc, gpu, tg, used, total = sample
    image = Image.new("RGB", (480, 320), "#080d13")
    draw = ImageDraw.Draw(image)
    white, muted = "#f4f7ff", "#9aaabb"

    def label(x, y, text, size, color=white, anchor="lm"):
        draw.text((x, y), text, font=font(size), fill=color, anchor=anchor)

    now = datetime.now()
    if header.strip():
        text, size = fit_header(header.strip(), 285 if layout == "clock" else 330)
        label(22, 31, text, size, accent)
    if layout == "clock":
        label(458, 31, now.strftime("%d.%m.%Y"), 22, muted, "rm")
        label(240, 125, now.strftime("%H:%M"), 110, accent, "mm")
        for x, name, value in ((85, "CPU", tc), (240, "GPU", tg), (395, "RAM", round(100*used/total))):
            draw.rounded_rectangle((x-70, 207, x+70, 304), 17, "#131d28")
            label(x, 232, name, 17, muted, "mm")
            suffix = "%" if name == "RAM" else "°C"
            label(x, 271, f"{value}{suffix}" if value is not None else "—", 32, anchor="mm")
        return image

    label(458, 31, now.strftime("%H:%M"), 25, anchor="rm")
    if layout == "bars":
        for y, name, value, temp in ((72, "CPU", cpu, tc), (154, "GPU", gpu, tg),
                                     (236, "RAM", round(100*used/total), None)):
            label(22, y+10, name, 22)
            detail = f"{temp}°C" if temp is not None else "—"
            if name == "RAM":
                detail = f"{used:.1f} / {total:.1f} GB"
            label(240, y+10, detail, 21, muted, "mm")
            label(458, y+10, f"{value}%" if value is not None else "—", 23, anchor="rm")
            draw.rounded_rectangle((22, y+35, 458, y+55), 9, "#253444")
            if value and value > 0:
                draw.rounded_rectangle((22, y+35, 22+round(4.36*value), y+55), 9, accent)
        return image

    for name, value, temp, x in (("CPU", cpu, tc, 14), ("GPU", gpu, tg, 246)):
        draw.rounded_rectangle((x, 62, x+220, 218), 20, "#131d28")
        box = (x+10, 95, x+100, 185)
        draw.arc(box, 135, 405, "#2a3848", 10)
        if value:
            draw.arc(box, 135, 135 + 2.7 * value, accent, 10)
        label(x+55, 142, f"{value}%" if value is not None else "—", 22, anchor="mm")
        label(x+114, 118, name, 19, muted)
        label(x+112, 155, f"{temp}°C" if temp is not None else "—", 32)
    label(22, 247, "RAM", 18, muted)
    label(458, 247, f"{used:.1f} / {total:.1f} GB", 22, anchor="rm")
    for i in range(44):
        x = 22 + i * 10
        draw.rounded_rectangle((x, 271, x+6, 300), 2,
                               accent if i < round(44 * used / total) else "#253444")
    return image


def native_frame(image, reverse=False):
    """Keep the Turing controller in its native portrait addressing mode."""
    return image.transpose(Image.Transpose.ROTATE_90 if reverse else Image.Transpose.ROTATE_270)
