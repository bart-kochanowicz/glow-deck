"""Zatrzymuje usypianie na chwilę potrzebną do wygaszenia urządzeń."""
import ctypes
import threading
from ctypes import wintypes

from gi.repository import GLib

SUSPEND, RESUME, RESUME_AUTOMATIC = 0x4, 0x7, 0x12
LIMIT = 2  # seconds Windows leaves for an application
CALLBACK = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p, wintypes.ULONG, ctypes.c_void_p)
DEVICE_NOTIFY_CALLBACK = 2


class Subscription(ctypes.Structure):
    _fields_ = [("callback", CALLBACK), ("context", ctypes.c_void_p)]


powrprof = ctypes.WinDLL("powrprof")
powrprof.PowerRegisterSuspendResumeNotification.argtypes = (
    wintypes.DWORD, ctypes.POINTER(Subscription), ctypes.POINTER(ctypes.c_void_p))
powrprof.PowerUnregisterSuspendResumeNotification.argtypes = (ctypes.c_void_p,)


class PowerEvents:
    def __init__(self, callback):
        self.callback = callback
        self.dark = threading.Event()
        self.subscription = Subscription(CALLBACK(self.notify), None)  # must outlive the registration
        self.registration = ctypes.c_void_p()
        error = powrprof.PowerRegisterSuspendResumeNotification(
            DEVICE_NOTIFY_CALLBACK, ctypes.byref(self.subscription), ctypes.byref(self.registration))
        if error:
            print("Brak powiadomień o uśpieniu:", ctypes.FormatError(error), flush=True)

    def notify(self, context, event, setting):
        """Called on a system thread. Windows sleeps after it returns."""
        if event == SUSPEND:
            self.dark.clear()
            self.dispatch(True)
            self.dark.wait(LIMIT)
        elif event in (RESUME, RESUME_AUTOMATIC):
            self.dispatch(False)
        return 0

    def dispatch(self, going_down):
        def run():
            self.callback(going_down)
            return False
        GLib.idle_add(run, priority=GLib.PRIORITY_HIGH)

    def hold(self):
        """Windows gives the time by itself, before every sleep."""

    def take(self):
        return self.dark.set

    def close(self):
        if self.registration:
            powrprof.PowerUnregisterSuspendResumeNotification(self.registration)
            self.registration = None
        self.dark.set()
