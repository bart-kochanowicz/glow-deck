"""Dostęp do hidraw i ttyACM z blokadą na wyłączność."""
import fcntl
import os
import select
import termios
import time
import tty
from pathlib import Path

WRITE_TIMEOUT = 3
CHUNK = 2560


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


class Descriptor:
    def __init__(self, path):
        self.fd = exclusive(path)

    def close(self):
        if self.fd is not None:
            fd, self.fd = self.fd, None
            os.close(fd)


def feature_request(number, size):
    """_IOC(_IOC_READ | _IOC_WRITE, 'H', number, size) z linux/hidraw.h."""
    return 3 << 30 | size << 16 | ord("H") << 8 | number


class HidRaw(Descriptor):
    def get_feature(self, report_id, size):
        report = bytearray(size)
        report[0] = report_id
        if fcntl.ioctl(self.fd, feature_request(7, size), report) != size:
            raise OSError("Niepełny odczyt HID")
        return report

    def send_feature(self, report):
        packet = bytearray(report)
        if fcntl.ioctl(self.fd, feature_request(6, len(packet)), packet) != len(packet):
            raise OSError("Niepełny zapis HID")


class SerialTTY(Descriptor):
    def __init__(self, path):
        super().__init__(path)
        try:
            tty.setraw(self.fd, termios.TCSANOW)
            attrs = termios.tcgetattr(self.fd)
            attrs[4] = attrs[5] = termios.B9600
            termios.tcsetattr(self.fd, termios.TCSANOW, attrs)
        except Exception:
            self.close()
            raise

    def write(self, data):
        remaining = memoryview(data)
        deadline = time.monotonic() + WRITE_TIMEOUT
        while remaining:
            wait = deadline - time.monotonic()
            if wait <= 0 or not select.select([], [self.fd], [], wait)[1]:
                raise TimeoutError("Ekran USB nie odpowiada.")
            try:
                count = os.write(self.fd, remaining[:CHUNK])
            except BlockingIOError:
                continue
            if not count:
                raise OSError("Przerwano zapis USB.")
            remaining = remaining[count:]

    def drain(self):
        termios.tcdrain(self.fd)
