"""Magistrala SMBus przez podpisany sterownik PawnIO i jego moduł SmbusPIIX4.

PawnIO wpuszcza tylko administratora, więc korzysta z tego wyłącznie
pomocnik z ram.py. Zasady są w docs/bezpieczenstwo-ram.md.
"""
import ctypes
import struct
import sys
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path

from glowdeck.drivers import ene
from glowdeck.platforms.windows.win32 import Handle, SecurityAttributes, check, kernel32, open_device

DEVICE = r"\\?\GLOBALROOT\Device\PawnIO"
LOAD, EXECUTE = 0xA1B22084, 0xA1B22104
# LibreHardwareMonitor, HWiNFO, OpenRGB and others take the same mutex for each operation.
MUTEX = r"Global\Access_SMBUS.HTP.Method"
WAIT = 1000  # ms
BYTE, WORD, BLOCK = 2, 3, 5  # SMBus protocols, numbered as in Linux
MAIN_PORT = 0  # the bus with memory modules

kernel32.DeviceIoControl.argtypes = (wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                     ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                                     ctypes.c_void_p)
kernel32.CreateMutexW.restype = wintypes.HANDLE
kernel32.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
kernel32.OpenMutexW.restype = wintypes.HANDLE
kernel32.ReleaseMutex.argtypes = (wintypes.HANDLE,)


def module_file(name="SmbusPIIX4.bin"):
    return Path(getattr(sys, "_MEIPASS", "")) / "pawnio" / name


class Module(Handle):
    """One module loaded into the driver. It lives as long as this handle."""
    def __init__(self, code):
        try:
            super().__init__(open_device(DEVICE, share=3))
        except FileNotFoundError as error:
            raise OSError("Brak sterownika PawnIO. Uruchom ponownie instalator Glow Deck.") from error
        try:
            self.control(LOAD, code, 0)
        except Exception:
            self.close()
            raise

    def control(self, code, data, size):
        result = ctypes.create_string_buffer(size) if size else None
        count = wintypes.DWORD()
        check(kernel32.DeviceIoControl(self.handle, code, data, len(data), result, size,
                                       ctypes.byref(count), None))
        return result.raw[:count.value] if size else b""

    def execute(self, name, values, count):
        data = struct.pack(f"<32s{len(values)}q", name.encode(), *values)
        return struct.unpack(f"<{count}q", self.control(EXECUTE, data, count * 8))


def shared_mutex():
    handle = (kernel32.CreateMutexW(ctypes.byref(SecurityAttributes("D:(A;;GA;;;WD)")), False, MUTEX)
              or kernel32.OpenMutexW(0x100001, False, MUTEX))  # SYNCHRONIZE | MUTEX_MODIFY_STATE
    return Handle(check(handle))


class Bus(Module):
    def __init__(self):
        super().__init__(module_file().read_bytes())
        self.mutex = shared_mutex()
        self.held = False

    @contextmanager
    def lock(self):
        """Keep other programs off the bus and make sure it is the right one."""
        # An abandoned mutex (0x80) is ours too, its last owner has ended.
        if kernel32.WaitForSingleObject(self.mutex.handle, WAIT) not in (0, 0x80):
            raise OSError("Inny program zajmuje magistralę SMBus")
        self.held = True
        try:
            self.execute("ioctl_piix4_port_sel", (MAIN_PORT,), 1)
            yield
        finally:
            self.held = False
            kernel32.ReleaseMutex(self.mutex.handle)

    def close(self):
        super().close()
        if hasattr(self, "mutex"):
            self.mutex.close()


class SMBusDevice:
    def __init__(self, bus, address):
        self.bus = bus
        self.address = ene.check_address(address)

    def transfer(self, protocol, command, data=None):
        if not self.bus.held:
            raise RuntimeError("Operacja SMBus bez blokady")
        cells = struct.unpack("<5q", (data or b"").ljust(40, b"\0"))
        return self.bus.execute("ioctl_smbus_xfer",
                                (self.address, int(data is None), command, protocol, *cells), 5)[0]

    def read_byte(self, command):
        return self.transfer(BYTE, command) & 0xFF

    def write_byte(self, command, value):
        self.transfer(BYTE, command, bytes((value,)))

    def write_word(self, command, value):
        self.transfer(WORD, command, value.to_bytes(2, "little"))

    def write_block(self, command, data):
        if not 0 < len(data) <= 32:
            raise ValueError("Nieprawidłowa długość bloku SMBus")
        self.transfer(BLOCK, command, bytes((len(data), *data)))
