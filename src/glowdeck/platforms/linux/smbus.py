"""Moduły RAM na SMBus, przez systemową bibliotekę libi2c."""
import ctypes
import fcntl
import os
from contextlib import ExitStack, contextmanager
from pathlib import Path

from glowdeck.drivers import ene

I2C_SLAVE = 0x0703
# Only RGB controllers. SPD (0x50) and voltage control (0x48) live on the same bus.
CONTROLLERS = range(0x70, 0x78)


def modules(root=Path("/sys/bus/i2c/devices")):
    # Only use slots identified by the kernel's DDR5 SPD driver. Never scan
    # the bus or write to the SPD EEPROM at 0x50..0x57.
    for slot in sorted(root.glob("*-005[0-7]")):
        if (slot / "name").read_text().strip() != "spd5118":
            continue
        with (slot / "eeprom").open("rb") as spd:
            spd.seek(ene.SPD_PART_OFFSET)
            if not ene.supported_part(spd.read(ene.SPD_PART_SIZE)):
                continue
        bus, address = slot.name.split("-")
        yield Path("/dev") / f"i2c-{int(bus)}", ene.controller_address(int(address, 16))


class I2CDevice:
    def __init__(self, fd, address):
        if address not in CONTROLLERS:
            raise ValueError(f"Adres {address:#x} nie należy do kontrolera RGB pamięci")
        self.fd = fd
        self.lib = ctypes.CDLL("libi2c.so.0")
        fcntl.ioctl(fd, I2C_SLAVE, address)

    def call(self, operation, *args):
        result = getattr(self.lib, "i2c_smbus_" + operation)(self.fd, *args)
        if result < 0:
            raise OSError(-result, os.strerror(-result))
        return result

    def read_byte(self, command):
        return self.call("read_byte_data", command)

    def write_byte(self, command, value):
        self.call("write_byte_data", command, value)

    def write_word(self, command, value):
        self.call("write_word_data", command, value)

    def write_block(self, command, data):
        self.call("write_block_data", command, len(data), data)


@contextmanager
def memory_devices():
    """Keep one selected descriptor per DIMM and one lock per bus."""
    with ExitStack() as stack:
        locked = set()
        devices = []
        for bus, address in modules():
            fd = os.open(bus, os.O_RDWR)
            stack.callback(os.close, fd)
            if bus not in locked:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked.add(bus)
            devices.append(I2CDevice(fd, address))
        yield devices
