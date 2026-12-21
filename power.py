"""Finish device writes before logind freezes the user session."""
import os

from gi.repository import Gio, GLib

import hardware

LOGIN = "org.freedesktop.login1"
PATH = "/org/freedesktop/login1"
MANAGER = LOGIN + ".Manager"


class SleepGuard:
    def __init__(self, pool, screen, resume):
        self.pool = pool
        self.screen = screen
        self.resume = resume
        self.sleeping = False
        self.rgb = None
        self.fd = None
        self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
        self.subscription = self.bus.signal_subscribe(
            LOGIN, MANAGER, "PrepareForSleep", PATH, None, Gio.DBusSignalFlags.NONE, self.signal)
        self.inhibit()

    def inhibit(self):
        try:
            reply, files = self.bus.call_with_unix_fd_list_sync(
                LOGIN, PATH, MANAGER, "Inhibit",
                GLib.Variant("(ssss)", ("sleep", "Glow Deck", "Wygaszanie LED i LCD", "delay")),
                GLib.VariantType.new("(h)"), Gio.DBusCallFlags.NONE, 2000, None)
            self.fd = files.get(reply.unpack()[0])
        except GLib.Error as error:
            print("Nie udało się uzyskać czasu na wygaszenie:", error, flush=True)

    def signal(self, bus, sender, path, interface, name, params):
        self.prepare(params.unpack()[0])

    def prepare(self, going_down):
        if self.sleeping == going_down:
            return
        self.sleeping = going_down
        if going_down:
            fd, self.fd = self.fd, None
            self.pool.submit(self.blackout, fd)
        else:
            self.inhibit()
            self.resume()

    def blackout(self, fd):
        try:
            try:
                self.screen.power_off()
            except OSError as error:
                print("LCD:", error, flush=True)
            if self.rgb is not None:
                try:
                    hardware.apply_rgb((0, 0, 0), 0)
                except OSError as error:
                    print("RGB:", error, flush=True)
        finally:
            if fd is not None:
                os.close(fd)

    def close(self):
        self.bus.signal_unsubscribe(self.subscription)
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
