"""Kontroler MSI przez HID i ekran Turing przez port COM."""
import ctypes
import time
from ctypes import wintypes

from glowdeck.platforms.windows.devices import require_free
from glowdeck.platforms.windows.win32 import Handle, check, kernel32, open_device

WRITE_TIMEOUT = 3
CHUNK = 4096

hid = ctypes.WinDLL("hid", use_last_error=True)
hid.HidD_GetPreparsedData.argtypes = (wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p))
hid.HidD_FreePreparsedData.argtypes = (ctypes.c_void_p,)
for function in (hid.HidD_GetFeature, hid.HidD_SetFeature):
    function.argtypes = (wintypes.HANDLE, ctypes.c_void_p, wintypes.ULONG)
    function.restype = wintypes.BOOLEAN


class HidCaps(ctypes.Structure):
    _fields_ = [("usage", wintypes.USHORT), ("usage_page", wintypes.USHORT), ("input", wintypes.USHORT),
                ("output", wintypes.USHORT), ("feature", wintypes.USHORT), ("other", wintypes.USHORT * 27)]


hid.HidP_GetCaps.argtypes = (ctypes.c_void_p, ctypes.POINTER(HidCaps))


class DCB(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("baud", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("reserved", wintypes.WORD), ("xon_limit", wintypes.WORD), ("xoff_limit", wintypes.WORD),
                ("byte_size", ctypes.c_ubyte), ("parity", ctypes.c_ubyte), ("stop_bits", ctypes.c_ubyte),
                ("characters", ctypes.c_ubyte * 5), ("reserved2", wintypes.WORD)]


class Timeouts(ctypes.Structure):
    _fields_ = [("read_interval", wintypes.DWORD), ("read_multiplier", wintypes.DWORD),
                ("read_constant", wintypes.DWORD), ("write_multiplier", wintypes.DWORD),
                ("write_constant", wintypes.DWORD)]


kernel32.SetCommState.argtypes = kernel32.GetCommState.argtypes = (wintypes.HANDLE, ctypes.POINTER(DCB))
kernel32.SetCommTimeouts.argtypes = (wintypes.HANDLE, ctypes.POINTER(Timeouts))
kernel32.WriteFile.argtypes = (wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                               ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p)
kernel32.FlushFileBuffers.argtypes = (wintypes.HANDLE,)
# Binary mode, DTR and RTS on, no flow control and no character substitution.
COMM_FLAGS = 0x1 | 0x10 | 0x1000


class HidDevice(Handle):
    def __init__(self, path):
        require_free()
        super().__init__(open_device(path))
        try:
            self.length = self.feature_length()
        except Exception:
            self.close()
            raise

    def feature_length(self):
        data = ctypes.c_void_p()
        check(hid.HidD_GetPreparsedData(self.handle, ctypes.byref(data)))
        try:
            caps = HidCaps()
            if hid.HidP_GetCaps(data, ctypes.byref(caps)) != 0x110000:
                raise OSError("Nieznany opis urządzenia HID")
            return caps.feature
        finally:
            hid.HidD_FreePreparsedData(data)

    def buffer(self, data, size):
        # Windows wants room for the longest report of the device, not only this one.
        return (ctypes.c_ubyte * max(self.length, size))(*data)

    def get_feature(self, report_id, size):
        report = self.buffer((report_id,), size)
        check(hid.HidD_GetFeature(self.handle, report, len(report)))
        return bytearray(report[:size])

    def send_feature(self, report):
        packet = self.buffer(report, len(report))
        check(hid.HidD_SetFeature(self.handle, packet, len(packet)))


class SerialPort(Handle):
    def __init__(self, name):
        require_free()
        super().__init__(open_device("\\\\.\\" + name))  # COM ports are always exclusive
        try:
            state = DCB(size=ctypes.sizeof(DCB))
            check(kernel32.GetCommState(self.handle, ctypes.byref(state)))
            state.baud, state.flags = 9600, COMM_FLAGS
            state.byte_size, state.parity, state.stop_bits = 8, 0, 0
            check(kernel32.SetCommState(self.handle, ctypes.byref(state)))
            limits = Timeouts(0xFFFFFFFF, 0, 0, 0, WRITE_TIMEOUT * 1000)
            check(kernel32.SetCommTimeouts(self.handle, ctypes.byref(limits)))
        except Exception:
            self.close()
            raise

    def write(self, data):
        deadline = time.monotonic() + WRITE_TIMEOUT
        data = bytes(data)
        while data:
            count = wintypes.DWORD()
            check(kernel32.WriteFile(self.handle, data[:CHUNK], min(CHUNK, len(data)),
                                     ctypes.byref(count), None))
            data = data[count.value:]
            if data and (not count.value or time.monotonic() > deadline):
                raise TimeoutError("Ekran USB nie odpowiada.")

    def drain(self):
        check(kernel32.FlushFileBuffers(self.handle))
