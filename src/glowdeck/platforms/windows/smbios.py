"""Moduły RAM opisane przez BIOS. Ten odczyt nie dotyka magistrali SMBus."""
import ctypes

from glowdeck.drivers import ene
from glowdeck.platforms.windows.win32 import check, kernel32

RSMB = 0x52534D42
MEMORY_DEVICE = 17
DDR5 = 0x22
# Slots confirmed on MSI B650 Tomahawk WiFi. Others stay untouched.
SLOTS = {"DIMMA2": 0x71, "DIMMB2": 0x73}


def table():
    size = check(kernel32.GetSystemFirmwareTable(RSMB, 0, None, 0))
    data = ctypes.create_string_buffer(size)
    check(kernel32.GetSystemFirmwareTable(RSMB, 0, data, size))
    return data.raw[8:]  # skip the header with the version and length


def structures(data):
    """Yield (type, formatted part, strings) of each structure."""
    while len(data) >= 4 and 4 <= data[1] <= len(data):
        end = data.find(b"\0\0", data[1])
        if end < 0:
            return
        yield data[0], data[:data[1]], [b"", *data[data[1]:end].split(b"\0")]
        data = data[end + 2:]


def controllers(data):
    """Addresses of the RGB controllers on supported modules."""
    found = []
    for kind, fields, strings in structures(data):
        if kind != MEMORY_DEVICE or len(fields) < 0x1B or fields[0x12] != DDR5:
            continue
        slot, part = (strings[i].strip() if i < len(strings) else b"" for i in (fields[0x10], fields[0x1A]))
        address = SLOTS.get(slot.decode("ascii", "replace"))
        if address and ene.supported_part(part):
            found.append(address)
    return found
