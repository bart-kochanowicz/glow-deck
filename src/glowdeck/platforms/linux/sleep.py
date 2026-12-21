"""Delay suspend through logind until the devices are dark."""
import os

from gi.repository import Gio, GLib

LOGIN = "org.freedesktop.login1"
PATH = "/org/freedesktop/login1"
MANAGER = LOGIN + ".Manager"


def release(fd):
    if fd is not None:
        os.close(fd)


class LogindEvents:
    def __init__(self, callback):
        self.callback = callback
        self.fd = None
        self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
        self.subscription = self.bus.signal_subscribe(
            LOGIN, MANAGER, "PrepareForSleep", PATH, None, Gio.DBusSignalFlags.NONE, self.signal)
        self.hold()

    def hold(self):
        try:
            reply, files = self.bus.call_with_unix_fd_list_sync(
                LOGIN, PATH, MANAGER, "Inhibit",
                GLib.Variant("(ssss)", ("sleep", "Glow Deck", "Wygaszanie LED i LCD", "delay")),
                GLib.VariantType.new("(h)"), Gio.DBusCallFlags.NONE, 2000, None)
            self.fd = files.get(reply.unpack()[0])
        except GLib.Error as error:
            print("Nie udało się uzyskać czasu na wygaszenie:", error, flush=True)

    def take(self):
        fd, self.fd = self.fd, None
        return lambda: release(fd)

    def signal(self, bus, sender, path, interface, name, params):
        self.callback(params.unpack()[0])

    def close(self):
        self.bus.signal_unsubscribe(self.subscription)
        self.take()()
