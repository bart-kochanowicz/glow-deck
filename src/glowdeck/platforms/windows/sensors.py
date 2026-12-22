"""Pomiary z Windows, uzupełnione przez LibreHardwareMonitor."""
import ctypes
import threading
import time
from ctypes import wintypes
from functools import lru_cache

from glowdeck.platforms.base import Sample
from glowdeck.platforms.windows import gpu, lhm
from glowdeck.platforms.windows.win32 import check, kernel32

INSUFFICIENT_BUFFER = 122
# Address family, size of a table row and offset of the port in it.
UDP_ROWS = ((2, 8, 4), (23, 24, 20))
iphlpapi = ctypes.WinDLL("iphlpapi")
iphlpapi.GetExtendedUdpTable.argtypes = (ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), wintypes.BOOL,
                                         wintypes.ULONG, ctypes.c_int, wintypes.ULONG)
RETRY = 10  # seconds between searches for LibreHardwareMonitor


class MemoryStatus(ctypes.Structure):
    _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD),
                *[(name, ctypes.c_uint64) for name in ("total", "available", "total_page", "available_page",
                                                       "total_virtual", "available_virtual", "extended")]]


def cpu_times():
    idle, system, user = (wintypes.FILETIME() for _ in range(3))
    check(kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(system), ctypes.byref(user)))
    idle, system, user = (t.dwHighDateTime << 32 | t.dwLowDateTime for t in (idle, system, user))
    return system + user, idle  # system time already includes idle time


def memory():
    status = MemoryStatus(length=ctypes.sizeof(MemoryStatus))
    check(kernel32.GlobalMemoryStatusEx(ctypes.byref(status)))
    return (status.total - status.available) / 2**30, status.total / 2**30


def udp_ports():
    ports = set()
    for family, row, offset in UDP_ROWS:
        size, table = wintypes.DWORD(), None
        while (error := iphlpapi.GetExtendedUdpTable(table, ctypes.byref(size), False, family, 0, 0)) \
                == INSUFFICIENT_BUFFER:
            table = ctypes.create_string_buffer(size.value)
        if error or table is None:
            continue
        data = table.raw
        for start in range(4 + offset, 4 + row * int.from_bytes(data[:4], "little"), row):
            ports.add(int.from_bytes(data[start:start + 2], "big"))
    return ports


class Watcher:
    """Reads slow sources on its own thread, so they never freeze the window."""
    def __init__(self, read=lhm.read, card=gpu.Card):
        self.reading = lhm.Reading()
        self.source = read
        self.card = card
        self.available = False
        threading.Thread(target=self.run, daemon=True, name="GlowSensors").start()

    def run(self):
        card = self.card()
        retry = 0
        while True:
            reading = lhm.Reading()
            if time.monotonic() >= retry:
                try:
                    reading = self.source()
                    self.available = True
                except (OSError, ValueError):
                    self.available = False
                    retry = time.monotonic() + RETRY
            if reading.gpu is None:
                reading = reading._replace(gpu=card.load())
            if reading.gpu_temp is None:
                reading = reading._replace(gpu_temp=card.temperature())
            self.reading = reading
            time.sleep(1)


watcher = lru_cache(maxsize=1)(Watcher)


class Monitor:
    def __init__(self):
        self.previous = cpu_times()
        self.watcher = watcher()

    def sample(self):
        total, idle = cpu_times()
        elapsed = total - self.previous[0]
        cpu = round(100 * (1 - (idle - self.previous[1]) / elapsed)) if elapsed else None
        self.previous = total, idle
        used, installed = memory()
        reading = self.watcher.reading
        return Sample(cpu, reading.cpu_temp, reading.gpu, reading.gpu_temp, used, installed,
                      reading.cpu_watts, reading.gpu_watts)
