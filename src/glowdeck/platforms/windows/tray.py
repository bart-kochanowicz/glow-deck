"""Ikona w obszarze powiadomień, z ukrytym oknem we własnym wątku."""
import ctypes
import io
import threading
from ctypes import wintypes

import gi

gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib

from glowdeck import logo
from glowdeck.platforms.windows.win32 import WINDOW_CLASS, check, kernel32

ICON_MESSAGE, SHOW, QUIT = 0x8001, 0x8002, 0x8003  # WM_APP + n
WM_DESTROY, WM_CLOSE, WM_ENDSESSION, WM_LBUTTONUP, WM_RBUTTONUP = 0x2, 0x10, 0x16, 0x202, 0x205
ADD, DELETE = 0, 2
TOGGLE_ITEM, QUIT_ITEM = 1, 2
WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT,
                             ctypes.c_size_t, ctypes.c_ssize_t)

user32 = ctypes.WinDLL("user32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)


class WindowClass(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("procedure", WNDPROC), ("class_extra", ctypes.c_int),
                ("window_extra", ctypes.c_int), ("instance", wintypes.HINSTANCE), ("icon", wintypes.HICON),
                ("cursor", wintypes.HANDLE), ("background", wintypes.HBRUSH), ("menu", wintypes.LPCWSTR),
                ("name", wintypes.LPCWSTR)]


class IconData(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("window", wintypes.HWND), ("id", wintypes.UINT),
                ("flags", wintypes.UINT), ("message", wintypes.UINT), ("icon", wintypes.HICON),
                ("tip", wintypes.WCHAR * 128), ("state", wintypes.DWORD), ("state_mask", wintypes.DWORD),
                ("info", wintypes.WCHAR * 256), ("version", wintypes.UINT),
                ("info_title", wintypes.WCHAR * 64), ("info_flags", wintypes.DWORD),
                ("guid", ctypes.c_ubyte * 16), ("balloon", wintypes.HICON)]


user32.DefWindowProcW.restype = ctypes.c_ssize_t
user32.DefWindowProcW.argtypes = (wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t)
user32.CreateWindowExW.restype = wintypes.HWND
user32.CreateWindowExW.argtypes = (wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                   *[ctypes.c_int] * 4, wintypes.HWND, wintypes.HMENU,
                                   wintypes.HINSTANCE, ctypes.c_void_p)
user32.FindWindowW.restype = wintypes.HWND
user32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t)
user32.DestroyWindow.argtypes = user32.SetForegroundWindow.argtypes = (wintypes.HWND,)
user32.CreateIconFromResourceEx.restype = wintypes.HICON
user32.CreateIconFromResourceEx.argtypes = (ctypes.c_char_p, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD,
                                            ctypes.c_int, ctypes.c_int, wintypes.UINT)
user32.DestroyIcon.argtypes = (wintypes.HICON,)
user32.CreatePopupMenu.restype = wintypes.HMENU
user32.AppendMenuW.argtypes = (wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR)
user32.TrackPopupMenu.argtypes = (wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                  wintypes.HWND, ctypes.c_void_p)
user32.DestroyMenu.argtypes = (wintypes.HMENU,)
shell32.Shell_NotifyIconW.argtypes = (wintypes.DWORD, ctypes.POINTER(IconData))
user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
kernel32.GetModuleHandleW.restype = wintypes.HMODULE


def png(size):
    data = io.BytesIO()
    logo.icon(size).save(data, "PNG")
    return data.getvalue()


def show_running():
    """Show the window of a copy that is already running."""
    window = user32.FindWindowW(WINDOW_CLASS, None)
    if not window:
        return False
    user32.AllowSetForegroundWindow(-1)
    return bool(user32.PostMessageW(window, SHOW, 0, 0))


def quit_running(seconds=15):
    """Close a running copy and wait until its files are free."""
    window = user32.FindWindowW(WINDOW_CLASS, None)
    if not window:
        return
    owner = wintypes.DWORD()
    user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
    process = check(kernel32.OpenProcess(0x100000, False, owner.value))  # SYNCHRONIZE
    try:
        check(user32.PostMessageW(window, QUIT, 0, 0))
        if kernel32.WaitForSingleObject(process, int(seconds * 1000)):
            raise OSError("Program nie zakończył pracy. Zamknij go w Menedżerze zadań.")
    finally:
        kernel32.CloseHandle(process)


def work_area(width):
    """Size of the main screen without the taskbar. Its width in GTK pixels gives the scale."""
    area = wintypes.RECT()
    check(user32.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0))  # SPI_GETWORKAREA
    scale = user32.GetSystemMetrics(0) / width  # SM_CXSCREEN
    return int((area.right - area.left) / scale), int((area.bottom - area.top) / scale)


def set_taskbar_icon(window):
    textures = [Gdk.Texture.new_from_bytes(GLib.Bytes.new(png(size))) for size in (16, 24, 32, 48, 256)]
    window.connect("realize", lambda win: win.get_surface().set_icon_list(textures))


class Tray:
    def __init__(self, window):
        self.window = window
        self.ready = False
        self.handle = None
        self.started = threading.Event()
        shell32.SetCurrentProcessExplicitAppUserModelID("pl.glowdeck.Panel")
        set_taskbar_icon(window)
        self.thread = threading.Thread(target=self.run, daemon=True, name="GlowTray")
        self.thread.start()
        self.started.wait(5)

    def run(self):
        try:
            self.create()
        except OSError as error:
            print("Zasobnik:", error, flush=True)
        finally:
            self.started.set()
        message = wintypes.MSG()
        while self.handle and user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(message))
            user32.DispatchMessageW(ctypes.byref(message))

    def create(self):
        self.procedure = WNDPROC(self.receive)  # must outlive the window
        instance = kernel32.GetModuleHandleW(None)
        user32.UnregisterClassW(WINDOW_CLASS, wintypes.HINSTANCE(instance))
        definition = WindowClass(procedure=self.procedure, instance=instance, name=WINDOW_CLASS)
        check(user32.RegisterClassW(ctypes.byref(definition)))
        # Explorer sends this after a restart, when all icons are gone.
        self.restarted = user32.RegisterWindowMessageW("TaskbarCreated")
        self.handle = check(user32.CreateWindowExW(0, WINDOW_CLASS, "Glow Deck", 0, 0, 0, 0, 0,
                                                   None, None, instance, None))
        size = max(16, user32.GetSystemMetrics(49))  # SM_CXSMICON
        data = png(size)
        self.icon = check(user32.CreateIconFromResourceEx(data, len(data), True, 0x30000, size, size, 0))
        self.data = IconData(size=ctypes.sizeof(IconData), window=self.handle, id=1, flags=0x7,
                             message=ICON_MESSAGE, icon=self.icon, tip="Glow Deck")
        self.add()

    def add(self):
        self.ready = bool(shell32.Shell_NotifyIconW(ADD, ctypes.byref(self.data)))

    def receive(self, window, message, wparam, lparam):
        if message == ICON_MESSAGE and lparam == WM_LBUTTONUP:
            GLib.idle_add(self.toggle)
        elif message == ICON_MESSAGE and lparam == WM_RBUTTONUP:
            self.menu()
        elif message == SHOW:
            GLib.idle_add(self.window.present)
        elif message == QUIT:
            GLib.idle_add(self.window.quit_panel)
        elif message == WM_ENDSESSION:
            if wparam:  # zero means that the shutdown was cancelled
                self.window.end_session()
        elif message == WM_DESTROY:
            shell32.Shell_NotifyIconW(DELETE, ctypes.byref(self.data))
            user32.DestroyIcon(self.icon)
            user32.PostQuitMessage(0)
        elif message == getattr(self, "restarted", None):
            self.add()
        else:
            return user32.DefWindowProcW(window, message, wparam, lparam)
        return 0

    def menu(self):
        menu = user32.CreatePopupMenu()
        user32.AppendMenuW(menu, 0, TOGGLE_ITEM, "Pokaż lub ukryj")
        user32.AppendMenuW(menu, 0, QUIT_ITEM, "Zakończ")
        position = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(position))
        user32.SetForegroundWindow(self.handle)  # otherwise the menu does not close
        choice = user32.TrackPopupMenu(menu, 0x100, position.x, position.y, 0, self.handle, None)
        user32.DestroyMenu(menu)
        action = {TOGGLE_ITEM: self.toggle, QUIT_ITEM: self.window.quit_panel}.get(choice)
        if action:
            GLib.idle_add(action)

    def toggle(self):
        if self.window.get_visible():
            self.window.hide()
        else:
            self.window.present()

    def fallback(self):
        if not self.ready:
            self.window.present()
        return False

    def close(self):
        if self.handle:
            handle, self.handle = self.handle, None
            user32.PostMessageW(handle, WM_CLOSE, 0, 0)
            self.thread.join(2)
        self.ready = False
