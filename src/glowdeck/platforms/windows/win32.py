"""Wspólne pomocniki ctypes. Moduł działa tylko w Windows."""
import ctypes
import uuid
from ctypes import wintypes

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
INVALID_HANDLE = ctypes.c_void_p(-1).value

kernel32.CreateFileW.restype = wintypes.HANDLE
kernel32.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                 wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)

GENERIC_READ_WRITE = 0xC0000000
WINDOW_CLASS = "GlowDeckTray"  # hidden window of a running panel
OPEN_EXISTING = 3


class GUID(ctypes.Structure):
    _fields_ = [("bytes", ctypes.c_ubyte * 16)]

    def __init__(self, text):
        super().__init__((ctypes.c_ubyte * 16)(*uuid.UUID(text).bytes_le))


def check(result):
    """Turn a zero result into OSError with the system message."""
    if not result:
        raise ctypes.WinError(ctypes.get_last_error())
    return result


def open_device(path, share=0):
    handle = kernel32.CreateFileW(path, GENERIC_READ_WRITE, share, None, OPEN_EXISTING, 0, None)
    if handle == INVALID_HANDLE:
        raise ctypes.WinError(ctypes.get_last_error())
    return handle


class SecurityAttributes(ctypes.Structure):
    """Access rights of a new object, from their text form. The few in use are never freed."""
    _fields_ = [("size", wintypes.DWORD), ("descriptor", ctypes.c_void_p), ("inherit", wintypes.BOOL)]

    def __init__(self, text):
        super().__init__(ctypes.sizeof(SecurityAttributes))
        check(advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(
            wintypes.LPCWSTR(text), 1, ctypes.byref(self, SecurityAttributes.descriptor.offset), None))


class Handle:
    def __init__(self, handle):
        self.handle = handle

    def close(self):
        if self.handle is not None:
            handle, self.handle = self.handle, None
            kernel32.CloseHandle(handle)
