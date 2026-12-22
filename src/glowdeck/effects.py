"""Kolory animowanych efektów. Same obliczenia, bez sprzętu i wątków."""
import colorsys
import math
from array import array

from glowdeck.profiles import AURORA, CUSTOM, FIRE, MUSIC, OCEAN, SPECTRUM, THERMAL

PALETTES = {
    AURORA: ("#00FF6A", "#00B4FF", "#8C28FF", "#00DCB4"),
    OCEAN: ("#0028FF", "#0082FF", "#00DCFF", "#005AFF"),
}
EMBER, FLAME = "#FF1E00", "#FF7800"
HEAT = ((40, "#0050FF"), (55, "#00FF96"), (70, "#FFB400"), (85, "#FF0000"))
QUIET = 0.12  # glow of the Music effect in silence


def channels(color):
    return tuple(v / 255 for v in bytes.fromhex(color[1:]))


def to_hex(color):
    return "#%02X%02X%02X" % tuple(round(255 * c) for c in color)


def mix(first, second, amount):
    return tuple(a + (b - a) * amount for a, b in zip(first, second, strict=True))


def sequence(colors, phase, fade=100):
    """Color of a looped sequence. Each one holds the middle of its equal share.

    fade is the part of the share, in percent, spent blending with the neighbors.
    """
    position = phase * len(colors) - 0.5
    index = math.floor(position)
    offset = position - index
    hold = (1 - fade / 100) / 2
    amount = 0 if offset <= hold else 1 if offset >= 1 - hold else (offset - hold) / (1 - 2 * hold)
    return mix(channels(colors[index % len(colors)]), channels(colors[(index + 1) % len(colors)]), amount)


def heat_color(celsius):
    if celsius <= HEAT[0][0]:
        return channels(HEAT[0][1])
    for (low, cold), (high, warm) in zip(HEAT, HEAT[1:], strict=False):
        if celsius <= high:
            return mix(channels(cold), channels(warm), (celsius - low) / (high - low))
    return channels(HEAT[-1][1])


def wave(turns):
    return 0.5 + 0.5 * math.sin(math.tau * turns)


def noise(position):
    """Smooth random curve (0–1) with a new value at every integer."""
    index = math.floor(position)
    start, end = (math.sin(12.9898 * i) * 43758.5453 % 1 for i in (index, index + 1))
    offset = position - index
    return start + (end - start) * offset * offset * (3 - 2 * offset)


def frame(profile, phase, now, signal=None):
    """Kolor (0–1) i siła świecenia (0–1) w danej chwili.

    phase to miejsce w pełnym cyklu, now to czas w sekundach. signal to poziom
    basu 0–1 dla Muzyki albo temperatura w °C.
    """
    mode = profile.mode
    if mode == SPECTRUM:
        return colorsys.hsv_to_rgb(phase, 1, 1), 1
    if mode == CUSTOM:
        return sequence(profile.colors, phase, profile.fade), 1
    if mode == AURORA:
        return sequence(PALETTES[mode], phase), 0.6 + 0.4 * wave(3 * phase) * wave(5 * phase + 0.3)
    if mode == OCEAN:
        return sequence(PALETTES[mode], phase), 0.55 + 0.45 * wave(4 * phase)
    if mode == FIRE:
        # Slow swells of the embers, with only a slight quicker flutter on top.
        flicker = 0.55 * noise(0.6 * now) + 0.3 * noise(1.6 * now + 100) + 0.15 * noise(3.2 * now + 200)
        return mix(channels(EMBER), channels(FLAME), flicker), 0.45 + 0.55 * flicker
    if mode == MUSIC:
        return channels(profile.color), QUIET + (1 - QUIET) * signal
    if mode == THERMAL:
        return heat_color(signal), 1
    raise ValueError("Ten efekt nie jest animowany")


def stops(profile):
    """Przebieg efektu dla paska w panelu, jako pary (położenie 0–1, HEX)."""
    mode, color = profile.mode, profile.color
    if mode == 0:
        return [(0, "#2E2E2E"), (1, "#2E2E2E")]
    if mode == SPECTRUM:
        return [(i / 6, to_hex(colorsys.hsv_to_rgb(i / 6, 1, 1))) for i in range(7)]
    if mode == THERMAL:
        return [(i / (len(HEAT) - 1), item) for i, (_, item) in enumerate(HEAT)]
    if mode == FIRE:
        return [(i / 6, (EMBER, FLAME)[i % 2]) for i in range(7)]
    if mode in (2, MUSIC):
        dim = to_hex(mix((0, 0, 0), channels(color), QUIET))
        return [(0, dim), (0.5, color), (1, dim)]
    if mode == 1:
        return [(0, color), (1, color)]
    colors, fade = (profile.colors, profile.fade) if mode == CUSTOM else (PALETTES[mode], 100)
    edge = to_hex(sequence(colors, 0, fade))
    hold = (1 - fade / 100) / 2
    middle = [((i + 0.5 + side) / len(colors), item)
              for i, item in enumerate(colors) for side in (-hold, hold)]
    return [(0, edge), *middle, (1, edge)]


class Heat:
    """Wyższa z temperatur CPU i GPU, wygładzona między odczytami."""
    def __init__(self, sensors):
        self.sensors = sensors
        self.next_sample = 0
        self.value = self.target = None

    def read(self, now):
        if now >= self.next_sample:
            self.next_sample = now + 1
            sample = self.sensors.sample()
            known = [t for t in (sample.cpu_temp, sample.gpu_temp) if t is not None]
            if known:
                self.target = max(known)
            elif self.target is None:
                raise OSError("Brak odczytu temperatury CPU i GPU.")
        self.value = self.target if self.value is None else self.value + (self.target - self.value) * 0.05
        return self.value

    def close(self):
        pass


class Beat:
    """Poziom basu 0–1, niezależny od głośności odtwarzania."""
    RATE = 8000  # mono, signed 16-bit
    SMOOTH = 1 - math.exp(-math.tau * 150 / RATE)  # low-pass at 150 Hz
    FLOOR = 0.002  # do not amplify noise

    def __init__(self, audio):
        self.audio = audio
        self.first = self.second = 0.0
        self.peak = self.FLOOR
        self.level = 0.0

    def read(self, now):
        self.level *= 0.78
        # After a stall only the newest 200 ms matter.
        samples = array("h", self.audio.read())[-self.RATE // 5:]
        if samples:
            first, second, energy = self.first, self.second, 0.0
            for value in samples:
                first += self.SMOOTH * (value / 32768 - first)
                second += self.SMOOTH * (first - second)
                energy += second * second
            self.first, self.second = first, second
            loudness = math.sqrt(energy / len(samples))
            self.peak = max(loudness, self.peak * 0.997, self.FLOOR)
            self.level = max(self.level, (loudness / self.peak) ** 2)
        return self.level

    def close(self):
        self.audio.close()


class Clock:
    """Efekty bez zewnętrznego sygnału."""
    def read(self, now):
        return None

    def close(self):
        pass


def source(mode, platform):
    """Sygnał sterujący efektem."""
    if mode == MUSIC:
        return Beat(platform.audio())
    if mode == THERMAL:
        return Heat(platform.sensors())
    return Clock()
