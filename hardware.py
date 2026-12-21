"""Linux hidraw (MSI 7D75) i CDC ACM (Turing USB35INCHIPSV2)."""
import colorsys
import threading
import fcntl
import os
import select
import termios
import time
import tty
from pathlib import Path

from PIL import Image, ImageChops

import devices
import memory_rgb
from profiles import DEFAULT_CYCLE, SPECTRUM


def node(prefix):
    for name, path in devices.find_devices():
        if name.startswith(prefix):
            return path
    raise OSError(f"Nie wykryto urządzenia {prefix}")


def exclusive(path):
    for comm in Path("/proc").glob("[0-9]*/comm"):
        try:
            name = comm.read_bytes().strip().lower()
        except OSError:
            continue
        if name in (b"signalrgb", b"openrgb"):
            raise OSError("Najpierw zamknij SignalRGB i OpenRGB.")
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fd
    except OSError:
        os.close(fd)
        raise


def lighting_report(original, rgb, mode):
    if len(original) != 185 or original[0] != 0x52 or mode not in (0, 1, 2):
        raise ValueError("Nieobsługiwany raport MSI")
    packet = bytearray(original)
    if original[74] == 0x16:
        packet[82] |= 0x80  # Restore custom color after MSI Color Shift.
    # JRGB1, JARGB1, JARGB2, JRGB2. Preserve LED counts and unrelated zones.
    for offset in (1, 31, 42, 174):
        packet[offset:offset+10] = bytes([mode, *rgb, 0x28, *rgb, 0, 0])
    # The synced headers follow the master zone on this board (MS-7D75).
    # Retain its synchronization mask and brightness flag.
    packet[74:82] = bytes([mode, *rgb, 0xA8, *rgb])
    packet[-1] = 0  # no flash write
    return packet


def read_msi(fd):
    report = bytearray(185)
    report[0] = 0x52
    if fcntl.ioctl(fd, 0xC0B94807, report) != 185:
        raise OSError("Niepełny odczyt MSI")
    return report


def write_msi(fd, report, rgb, mode):
    packet = lighting_report(report, rgb, mode)
    if fcntl.ioctl(fd, 0xC0B94806, packet) != 185:
        raise OSError("Niepełny zapis MSI")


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
        from concurrent.futures import Future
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
                fd = exclusive(node("MSI Mystic"))
                try:
                    report = read_msi(fd)
                    with memory_rgb.direct_modules() as chips:
                        while not self.cancel.is_set():
                            now = time.monotonic()
                            origin, seconds = self.clock
                            color = spectrum_color(now - origin, level, seconds)
                            write_msi(fd, report, color, 1)
                            for chip in chips:
                                chip.direct_color(color)
                            # LCD brightness is independent of the LED intensity.
                            self.accent = "#%02X%02X%02X" % spectrum_color(now - origin, 255, seconds)
                            if not ready.done():
                                ready.set_result(len(chips))
                            self.cancel.wait(max(0, now + 0.05 - time.monotonic()))
                finally:
                    os.close(fd)
            except Exception as error:
                if not ready.done():
                    ready.set_exception(error)
                    return
                print("Tęcza:", error, flush=True)
                self.cancel.wait(3)


# All changes (including suspend) are serialized by the application's worker.
spectrum = Spectrum()


def apply_rgb(rgb, mode, seconds=DEFAULT_CYCLE):
    spectrum.stop()
    if devices.attribute(Path("/sys/class/dmi/id"), "board_name") != "MAG B650 TOMAHAWK WIFI (MS-7D75)":
        raise OSError("Wymagana płyta MSI MAG B650 Tomahawk WiFi.")
    if mode == SPECTRUM:
        return spectrum.start(rgb[0], seconds)
    fd = exclusive(node("MSI Mystic"))
    try:
        write_msi(fd, read_msi(fd), rgb, mode)
    finally:
        os.close(fd)
    try:
        return memory_rgb.apply(rgb, mode)
    except OSError as error:
        raise OSError(f"MSI ustawione. Błąd RAM — {error}") from error


def command(op, x=0, y=0, right=0, bottom=0):
    return ((x << 30) | (y << 20) | (right << 10) | bottom).to_bytes(5, "big") + bytes([op])


def rgb565(image):
    red, green, blue = image.split()
    high = ImageChops.add(red.point(lambda x: x & 248), green.point(lambda x: x >> 5))
    low = ImageChops.add(green.point(lambda x: (x & 28) << 3), blue.point(lambda x: x >> 3))
    return Image.merge("LA", (low, high)).tobytes()


def send(fd, data):
    remaining = memoryview(data)
    deadline = time.monotonic() + 3
    while remaining:
        wait = deadline - time.monotonic()
        if wait <= 0 or not select.select([], [fd], [], wait)[1]:
            raise TimeoutError("Ekran USB nie odpowiada.")
        try:
            count = os.write(fd, remaining[:2560])
        except BlockingIOError:
            continue
        if not count:
            raise OSError("Przerwano zapis USB.")
        remaining = remaining[count:]


def update_regions(previous, image):
    """Emit 16-pixel aligned runs across native rows, in vertical strips on the LCD."""
    if previous is None:
        yield (0, 0, *image.size)
        return
    diff = ImageChops.difference(previous, image)
    tile = 16  # 512 bytes, a whole number of 64-byte USB transfers
    for x in range(0, image.width, tile):
        start = None
        for y in range(0, image.height + tile, tile):
            changed = y < image.height and diff.crop((x, y, x + tile, y + tile)).getbbox()
            if changed and start is None:
                start = y
            elif not changed and start is not None:
                yield (x, start, x + tile, y)
                start = None


class Screen:
    fd = None
    previous = None

    def open(self, brightness=80):
        self.fd = exclusive(node("Turing"))
        try:
            tty.setraw(self.fd, termios.TCSANOW)
            attrs = termios.tcgetattr(self.fd)
            attrs[4] = attrs[5] = termios.B9600
            termios.tcsetattr(self.fd, termios.TCSANOW, attrs)
            for data in (b"\xff" + bytes(4), command(0x6E, round((100-brightness)*255/100)), command(0x6D),
                         command(0x7A) + bytes(10)):
                send(self.fd, data)
                time.sleep(.002)
            self.brightness = brightness
        except Exception:
            self.close()
            raise

    def display(self, image, brightness=80):
        if image.mode != "RGB" or image.size != (320, 480):
            raise ValueError("Turing wymaga obrazu RGB 320 × 480")
        if self.fd is None:
            self.open(brightness)
        elif self.brightness != brightness:
            send(self.fd, command(0x6E, round((100-brightness)*255/100)))
            time.sleep(.002)
            self.brightness = brightness
        for left, top, right, bottom in update_regions(self.previous, image):
            pixels = rgb565(image.crop((left, top, right, bottom)))
            send(self.fd, command(0xC5, left, top, right - 1, bottom - 1))
            time.sleep(.002)
            send(self.fd, pixels)
            termios.tcdrain(self.fd)
        self.previous = image

    def power_off(self):
        if self.fd is not None:
            try:
                send(self.fd, command(0x6C))
                termios.tcdrain(self.fd)
            finally:
                self.close()

    def close(self):
        self.previous = None
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
