"""Wspólne sterowanie płytą i RAM-em oraz synchronizowane, animowane efekty."""
import threading
import time
from concurrent.futures import Future
from contextlib import closing

from glowdeck import effects, platforms
from glowdeck.drivers import msi
from glowdeck.drivers.ene import Ene
from glowdeck.profiles import Profile

FRAME = 0.05
DIM = 0.4  # the LCD accent must stay readable when the LEDs go dark


def led_color(color, glow, brightness):
    level = round(255 * brightness / 100)
    return tuple(round(c * glow * level) for c in color)


def display_accent(color):
    peak = max(color)
    if peak < DIM:
        color = tuple(c * DIM / peak for c in color) if peak else (DIM,) * 3
    return effects.to_hex(color)


class Animation:
    """One clock for the motherboard and both DIMMs, separate from slow LCD I/O."""
    def __init__(self):
        self.cancel = threading.Event()
        self.thread = None
        self.accent = None
        self.state = Profile(), 0  # replaced as a whole, read by the thread

    def phase(self, now):
        profile, origin = self.state
        return ((now - origin) / profile.cycle_seconds) % 1

    def update(self, profile):
        """Change the running effect without a jump, also when the speed differs."""
        now = time.monotonic()
        self.state = profile, now - self.phase(now) * profile.cycle_seconds

    def stop(self):
        if self.thread is not None:
            self.cancel.set()
            self.thread.join()
            self.thread = None
        self.accent = None

    def start(self, profile):
        self.state = profile, time.monotonic()
        self.cancel.clear()
        ready = Future()
        self.thread = threading.Thread(target=self.run, args=(profile.mode, ready),
                                       daemon=True, name="GlowAnimation")
        self.thread.start()
        return ready.result()

    def run(self, mode, ready):
        while not self.cancel.is_set():
            try:
                platform = platforms.current()
                with closing(effects.source(mode, platform)) as source, \
                        closing(platform.open_lighting()) as board, platform.memory_devices() as devices:
                    report = msi.read(board)
                    chips = [Ene(device) for device in devices]
                    for chip in chips:
                        chip.start_direct()
                    self.animate(board, report, chips, source, ready)
            except Exception as error:
                if not ready.done():
                    ready.set_exception(error)
                    return
                print("Efekt RGB:", error, flush=True)
                self.cancel.wait(3)

    def animate(self, board, report, chips, source, ready):
        while not self.cancel.is_set():
            now = time.monotonic()
            profile, phase = self.state[0], self.phase(now)
            color, glow = effects.frame(profile, phase, now, source.read(now))
            leds = led_color(color, glow, profile.brightness)
            msi.write(board, report, leds, 1)
            for chip in chips:
                chip.direct_color(leds)
            # LCD brightness is independent of the LED intensity.
            self.accent = display_accent(color)
            if not ready.done():
                ready.set_result(len(chips))
            self.cancel.wait(max(0, now + FRAME - time.monotonic()))


# All changes (including suspend) are serialized by the application's worker.
animation = Animation()


def apply_memory(platform, rgb, mode):
    with platform.memory_devices() as devices:
        for device in devices:
            Ene(device).apply(rgb, mode)
        return len(devices)


def apply_rgb(profile):
    """Ustaw płytę i RAM. Zwraca liczbę obsłużonych modułów RAM."""
    animation.stop()
    platform = platforms.current()
    if platform.board_name() != msi.BOARD:
        raise OSError("Wymagana płyta MSI MAG B650 Tomahawk WiFi.")
    if profile.animated:
        return animation.start(profile)
    rgb, mode = profile.rgb
    with closing(platform.open_lighting()) as board:
        msi.write(board, msi.read(board), rgb, mode)
    try:
        return apply_memory(platform, rgb, mode)
    except OSError as error:
        raise OSError(f"MSI ustawione. Błąd RAM — {error}") from error
