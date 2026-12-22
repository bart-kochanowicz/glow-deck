"""Wykrywanie urządzeń bez ich otwierania."""
import ctypes
import winreg
from ctypes import wintypes

from glowdeck.platforms.windows.win32 import GUID, INVALID_HANDLE, check, kernel32

HID_INTERFACE = "4d1e55b2-f16f-11cf-88cb-001111000030"
PORT_INTERFACE = "86e0d1e0-8089-11d0-9ce4-08003e301f73"
LIGHTING_ID = "hid#vid_1462&pid_7d75"
# The last part is the USB serial number, unique to this display model.
DISPLAY_ID = "usb#vid_1a86&pid_5722#usb35inchipsv2"
DISPLAY_KEY = r"SYSTEM\CurrentControlSet\Enum\USB\VID_1A86&PID_5722\USB35INCHIPSV2\Device Parameters"
BOARD_KEY = r"HARDWARE\DESCRIPTION\System\BIOS"
RIVALS = {"signalrgb.exe": "SignalRGB", "openrgb.exe": "OpenRGB", "ledkeeper2.exe": "MSI Mystic Light"}
# These may also use the memory bus, without the shared lock.
BUS_RIVALS = {**RIVALS, "msi_central_service.exe": "MSI Center", "msi.centralserver.exe": "MSI Center",
              "mystic_light_service.exe": "MSI Center", "dcv2.exe": "MSI Center"}

cfgmgr = ctypes.WinDLL("cfgmgr32")


def interfaces(guid):
    """Paths of the present devices that offer the given interface."""
    guid = GUID(guid)
    size = wintypes.ULONG()
    while True:
        if cfgmgr.CM_Get_Device_Interface_List_SizeW(ctypes.byref(size), ctypes.byref(guid), None, 0):
            return []
        names = ctypes.create_unicode_buffer(max(1, size.value))
        result = cfgmgr.CM_Get_Device_Interface_ListW(ctypes.byref(guid), None, names, len(names), 0)
        if result != 0x1A:  # CR_BUFFER_SMALL, a device has just been connected
            break
    return [] if result else [path for path in names[:].split("\0") if path]


def value(key, name):
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as handle:
            return winreg.QueryValueEx(handle, name)[0].strip()
    except FileNotFoundError:
        return ""


def board_name():
    return value(BOARD_KEY, "BaseBoardProduct")


def lighting_path():
    for path in interfaces(HID_INTERFACE):
        if LIGHTING_ID in path.lower():
            return path
    raise OSError("Nie wykryto urządzenia MSI Mystic")


def display_port():
    if any(DISPLAY_ID in path.lower() for path in interfaces(PORT_INTERFACE)):
        port = value(DISPLAY_KEY, "PortName")
        if port:
            return port
    raise OSError("Nie wykryto urządzenia Turing")


class ProcessEntry(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD),
                ("heap", ctypes.c_size_t), ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
                ("parent", wintypes.DWORD), ("priority", wintypes.LONG), ("flags", wintypes.DWORD),
                ("name", wintypes.WCHAR * 260)]


kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel32.Process32FirstW.argtypes = kernel32.Process32NextW.argtypes = (
    wintypes.HANDLE, ctypes.POINTER(ProcessEntry))


def processes():
    snapshot = kernel32.CreateToolhelp32Snapshot(2, 0)
    check(snapshot != INVALID_HANDLE)
    try:
        entry = ProcessEntry(size=ctypes.sizeof(ProcessEntry))
        found = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while found:
            yield entry.name
            found = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)


def rivals(known=RIVALS):
    """Running programs that control the same devices."""
    return sorted({known[name.lower()] for name in processes() if name.lower() in known})


def require_free(known=RIVALS):
    names = rivals(known)
    if names:
        raise OSError(f"Najpierw zamknij {', '.join(names)}.")
