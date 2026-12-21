"""ENE V2 lighting on LD5BU016G-6000LA DDR5 modules, Linux SMBus."""
from contextlib import contextmanager, ExitStack
import ctypes
import fcntl
import os
from pathlib import Path


I2C_SLAVE = 0x0703
MODEL = b"LD5BU016G-6000LA"
CHIP = b"AUDA0-E6K5-0101\0"


def modules(root=Path("/sys/bus/i2c/devices")):
    # Only use slots identified by the kernel's DDR5 SPD driver. Never scan
    # the bus or write to the SPD EEPROM at 0x50..0x57.
    for slot in sorted(root.glob("*-005[0-7]")):
        if (slot / "name").read_text().strip() != "spd5118":
            continue
        with (slot / "eeprom").open("rb") as spd:
            spd.seek(521)
            if spd.read(30).rstrip(b"\0 ") != MODEL:
                continue
        bus, address = slot.name.split("-")
        yield Path("/dev") / f"i2c-{int(bus)}", int(address, 16) + 0x20


class Ene:
    def __init__(self, fd, address):
        self.fd = fd
        self.lib = ctypes.CDLL("libi2c.so.0")
        fcntl.ioctl(fd, I2C_SLAVE, address)

    def call(self, operation, *args):
        result = getattr(self.lib, "i2c_smbus_" + operation)(self.fd, *args)
        if result < 0:
            raise OSError(-result, os.strerror(-result))
        return result

    def select(self, register):
        self.call("write_word_data", 0, int.from_bytes(register.to_bytes(2, "big"), "little"))

    def read(self, register, count):
        data = bytearray()
        for i in range(count):
            self.select(register + i)
            data.append(self.call("read_byte_data", 0x81))
        return bytes(data)

    def write(self, register, value):
        self.select(register)
        self.call("write_byte_data", 1, value)

    def validate(self):
        signature = bytes(self.call("read_byte_data", i) for i in range(0x90, 0xA0))
        if (signature != bytes(range(16, 32)) or self.read(0x1000, 16) != CHIP
                or self.read(0x1C02, 2) != b"\x08\x08"):
            raise OSError("Nieznany kontroler RGB RAM")

    def direct_color(self, rgb):
        red, green, blue = rgb
        colors = bytes((red, blue, green)) * 8
        for offset in (0, 15):
            block = colors[offset:offset+15]
            self.select(0x8100 + offset)
            self.call("write_block_data", 3, len(block), block)
        self.write(0x802F, 1)

    def apply(self, rgb, mode):
        self.validate()
        red, green, blue = rgb
        colors = bytes((red, blue, green)) * 8
        for offset, value in enumerate(colors):
            self.write(0x8160 + offset, value)
        self.write(0x8020, 0)  # Internal hardware effect
        self.write(0x8021, mode)
        self.write(0x80A0, 1)  # Apply without saving to flash
        if self.read(0x8020, 2) != bytes([0, mode]) or self.read(0x8160, 24) != colors:
            raise OSError("RAM nie potwierdził koloru")


def apply(rgb, mode):
    if mode not in (0, 1, 2):
        raise ValueError("Nieznany tryb RGB")
    count = 0
    for bus, address in modules():
        fd = os.open(bus, os.O_RDWR)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            Ene(fd, address).apply(rgb, mode)
            count += 1
        finally:
            os.close(fd)
    return count

@contextmanager
def direct_modules():
    """Validate once per animation. Keep one selected descriptor per DIMM."""
    with ExitStack() as stack:
        locked = set()
        chips = []
        for bus, address in modules():
            fd = os.open(bus, os.O_RDWR)
            stack.callback(os.close, fd)
            if bus not in locked:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked.add(bus)
            chip = Ene(fd, address)
            chip.validate()
            chips.append(chip)
        for chip in chips:
            chip.write(0x8020, 1)
        yield chips
