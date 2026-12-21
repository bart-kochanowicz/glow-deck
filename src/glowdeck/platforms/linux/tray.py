"""KDE StatusNotifierItem exported directly on the session bus."""
from gi.repository import Gio, GLib
from PIL import Image

from glowdeck import logo

WATCHER = "org.kde.StatusNotifierWatcher"
PATH = "/StatusNotifierItem"
XML = """
<node><interface name="org.kde.StatusNotifierItem">
  <property name="Category" type="s" access="read"/>
  <property name="Id" type="s" access="read"/>
  <property name="Title" type="s" access="read"/>
  <property name="Status" type="s" access="read"/>
  <property name="IconName" type="s" access="read"/>
  <property name="IconPixmap" type="a(iiay)" access="read"/>
  <property name="ItemIsMenu" type="b" access="read"/>
  <property name="Menu" type="o" access="read"/>
  <method name="Activate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
  <method name="ContextMenu"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
  <signal name="NewStatus"><arg type="s"/></signal>
</interface></node>
"""

SIZES = (16, 22, 24, 32, 44, 48, 64)


def pixmaps():
    """ARGB32 in network byte order, for every common panel size."""
    icons = []
    for size in SIZES:
        red, green, blue, alpha = logo.icon(size).split()
        data = Image.merge("RGBA", (alpha, red, green, blue)).tobytes()
        icons.append((size, size, data))
    return GLib.Variant("a(iiay)", icons)


class Tray:
    def __init__(self, window):
        self.window = window
        self.ready = False
        self.icon = pixmaps()
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.obj = self.bus.register_object(PATH, Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0],
                                            self.action, self.property, None)
        self.watch = Gio.bus_watch_name_on_connection(self.bus, WATCHER, Gio.BusNameWatcherFlags.NONE,
                                                       self.register, self.lost)

    def property(self, bus, sender, path, interface, name):
        if name == "IconPixmap":
            return self.icon
        # An empty name makes the panel use the pixmap, without any icon theme.
        values = {"Category": "Hardware", "Id": "glow-deck", "Title": "Glow Deck",
                  "Status": "Active", "IconName": "",
                  "ItemIsMenu": False, "Menu": "/NO_DBUSMENU"}
        return GLib.Variant({"ItemIsMenu": "b", "Menu": "o"}.get(name, "s"), values[name])

    def action(self, bus, sender, path, interface, method, params, invocation):
        if method == "Activate" and self.window.get_visible():
            self.window.hide()
        else:
            self.window.present()
        invocation.return_value(None)

    def register(self, bus, name, owner):
        try:
            bus.call_sync(owner, "/StatusNotifierWatcher", WATCHER, "RegisterStatusNotifierItem",
                          GLib.Variant("(s)", (PATH,)), None, Gio.DBusCallFlags.NONE, 2000, None)
            self.ready = True
        except GLib.Error as error:
            print("Zasobnik:", error, flush=True)
            self.window.present()

    def lost(self, bus, name):
        self.ready = False

    def fallback(self):
        if not self.ready:
            self.window.present()
        return False

    def close(self):
        Gio.bus_unwatch_name(self.watch)
        self.bus.unregister_object(self.obj)
