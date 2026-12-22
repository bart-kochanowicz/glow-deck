"""Ekran Turing / Turzx 3,5" (USB35INCHIPSV2) z zapisem zmienionych bloków."""
import time

from PIL import Image, ImageChops

from glowdeck import platforms

SIZE = (320, 480)
DEFAULT_BRIGHTNESS = 80
OFF, ON, BRIGHTNESS, ORIENTATION, MIRROR, DRAW = 0x6C, 0x6D, 0x6E, 0x79, 0x7A, 0xC5
PORTRAIT = bytes([100]) + SIZE[0].to_bytes(2, "big") + SIZE[1].to_bytes(2, "big") + bytes(5)
FRAME = SIZE[0] * SIZE[1] * 2  # bytes


def command(op, x=0, y=0, right=0, bottom=0):
    return ((x << 30) | (y << 20) | (right << 10) | bottom).to_bytes(5, "big") + bytes([op])


def rgb565(image):
    red, green, blue = image.split()
    high = ImageChops.add(red.point(lambda x: x & 248), green.point(lambda x: x >> 5))
    low = ImageChops.add(green.point(lambda x: (x & 28) << 3), blue.point(lambda x: x >> 3))
    return Image.merge("LA", (low, high)).tobytes()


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


def brightness_command(percent):
    return command(BRIGHTNESS, round((100 - percent) * 255 / 100))


class Screen:
    def __init__(self):
        self.port = None
        self.previous = None
        self.brightness = None

    def send(self, data):
        self.port.write(data)
        time.sleep(.002)

    def open(self, brightness=DEFAULT_BRIGHTNESS):
        self.port = platforms.current().open_display()
        try:
            # The display keeps its power and settings when the computer restarts. If that
            # interrupted a frame, it still waits for the rest and would take new data for it.
            self.port.write(bytes(FRAME))
            self.port.drain()
            for data in (b"\xff" + bytes(4), brightness_command(brightness), command(ON),
                         command(ORIENTATION) + PORTRAIT, command(MIRROR) + bytes(10)):
                self.send(data)
            self.brightness = brightness
        except Exception:
            self.close()
            raise

    def display(self, image, brightness=DEFAULT_BRIGHTNESS):
        if image.mode != "RGB" or image.size != SIZE:
            raise ValueError("Turing wymaga obrazu RGB 320 × 480")
        if self.port is None:
            self.open(brightness)
        elif self.brightness != brightness:
            self.send(brightness_command(brightness))
            self.brightness = brightness
        for left, top, right, bottom in update_regions(self.previous, image):
            pixels = rgb565(image.crop((left, top, right, bottom)))
            self.send(command(DRAW, left, top, right - 1, bottom - 1))
            self.port.write(pixels)
            self.port.drain()
        self.previous = image

    def power_off(self):
        if self.port is not None:
            try:
                self.port.write(command(OFF))
                self.port.drain()
            finally:
                self.close()

    def close(self):
        self.previous = None
        if self.port is not None:
            port, self.port = self.port, None
            port.close()
