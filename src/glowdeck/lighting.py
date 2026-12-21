"""Wspólne sterowanie płytą i RAM-em oraz synchronizowany efekt Tęcza."""
import colorsys
import threading
import time
from concurrent.futures import Future
from contextlib import closing

from glowdeck import platforms
from glowdeck.drivers import msi
from glowdeck.drivers.ene import Ene
from glowdeck.profiles import DEFAULT_CYCLE, SPECTRUM

FRAME = 0.05


def spectrum_color(elapsed, level, seconds=DEFAULT_CYCLE):
    hue = (elapsed / seconds) % 1
    return tuple(round(c * level) for c in colorsys.hsv_to_rgb(hue, 1, 1))


class Spectrum:
    """One clock for the motherboard and both DIMMs, separate from slow LCD I/O."""
    def __init__(self):
        self.cancel = threading.Event()
        self.thread = None
        self.accent = None
        self.clock = (0, DEFAULT_CYCLE)

    def set_duration(self, seconds):
        # Rebase the clock so a speed change does not cause a jump in hue.
        origin, old = self.clock
        now = time.monotonic()
        phase = ((now - origin) / old) % 1
        self.clock = now - phase * seconds, seconds

    def stop(self):
        if self.thread is not None:
            self.cancel.set()
            self.thread.join()
            self.thread = None
        self.accent = None

    def start(self, level, seconds):
        self.clock = time.monotonic(), seconds
        self.cancel.clear()
        ready = Future()
        self.thread = threading.Thread(target=self.run, args=(level, ready),
                                       daemon=True, name="GlowSpectrum")
        self.thread.start()
        return ready.result()

    def run(self, level, ready):
        while not self.cancel.is_set():
            try:
                platform = platforms.current()
                with closing(platform.open_lighting()) as board, platform.memory_devices() as devices:
                    report = msi.read(board)
                    chips = [Ene(device) for device in devices]
                    for chip in chips:
                        chip.start_direct()
                    self.animate(board, report, chips, level, ready)
            except Exception as error:
                if not ready.done():
                    ready.set_exception(error)
                    return
                print("Tęcza:", error, flush=True)
                self.cancel.wait(3)

    def animate(self, board, report, chips, level, ready):
        while not self.cancel.is_set():
            now = time.monotonic()
            origin, seconds = self.clock
            color = spectrum_color(now - origin, level, seconds)
            msi.write(board, report, color, 1)
            for chip in chips:
                chip.direct_color(color)
            # LCD brightness is independent of the LED intensity.
            self.accent = "#%02X%02X%02X" % spectrum_color(now - origin, 255, seconds)
            if not ready.done():
                ready.set_result(len(chips))
            self.cancel.wait(max(0, now + FRAME - time.monotonic()))


# All changes (including suspend) are serialized by the application's worker.
spectrum = Spectrum()


def apply_memory(platform, rgb, mode):
    with platform.memory_devices() as devices:
        for device in devices:
            Ene(device).apply(rgb, mode)
        return len(devices)


def apply_rgb(rgb, mode, seconds=DEFAULT_CYCLE):
    """Ustaw płytę i RAM. Zwraca liczbę obsłużonych modułów RAM."""
    spectrum.stop()
    platform = platforms.current()
    if platform.board_name() != msi.BOARD:
        raise OSError("Wymagana płyta MSI MAG B650 Tomahawk WiFi.")
    if mode == SPECTRUM:
        return spectrum.start(rgb[0], seconds)
    with closing(platform.open_lighting()) as board:
        msi.write(board, msi.read(board), rgb, mode)
    try:
        return apply_memory(platform, rgb, mode)
    except OSError as error:
        raise OSError(f"MSI ustawione. Błąd RAM — {error}") from error
