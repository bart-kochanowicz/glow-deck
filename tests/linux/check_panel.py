"""Przeklikuje prawdziwy panel GTK z zastąpionym sprzętem. Wymaga ekranu.

    xvfb-run -a python3 tests/linux/check_panel.py [katalog na zrzuty]
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
config = tempfile.TemporaryDirectory()
os.environ["XDG_CONFIG_HOME"] = config.name

from glowdeck import panel  # noqa: E402, I001
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

SHOTS = sys.argv[1] if len(sys.argv) > 1 else None


def wait():
    loop = GLib.MainLoop()
    GLib.timeout_add(250, loop.quit)
    loop.run()


def shot(name):
    wait()
    if SHOTS:
        subprocess.run(["import", "-window", "root", "-trim", f"{SHOTS}/{name}.png"], check=True)


def answer(response, text=None):
    wait()
    dialog = next(w for w in Gtk.Window.list_toplevels() if isinstance(w, Gtk.Dialog))
    if text is not None:
        dialog.get_content_area().get_first_child().set_text(text)
    dialog.response(response)
    wait()


def check(rgb):
    app = Gtk.Application(application_id="pl.glowdeck.Test", flags=Gio.ApplicationFlags.NON_UNIQUE)
    app.register()
    panel.activate(app)
    win = app.get_windows()[0]
    shot("start")
    preview = win.preview
    assert (preview.get_width(), preview.get_height()) == (preview.WIDTH, preview.HEIGHT)
    assert preview.texture.get_width() == round(preview.WIDTH * preview.density())
    cx, cy, radius = win.wheel.geometry()
    for x, y, color in ((0, -radius, "#FF0000"), (0, radius, "#00FFFF"), (0, 0, "#FFFFFF"),
                        (0, -5 * radius, "#FF0000"), (0, -radius / 2, "#FF8080")):
        win.wheel.pick(cx + x, cy + y)
        assert win.entry.get_text() == color, (x, y, win.entry.get_text())
    for key, color in ((Gdk.KEY_Up, "#FF7979"), (Gdk.KEY_Right, "#FF8079")):
        assert win.wheel.key(None, key, 0, 0)
        assert win.entry.get_text() == color, win.entry.get_text()
    win.choose("#FF536D")
    win.header.set_text("Zażółć gęślą jaźń")
    win.layout.set_selected(1)
    win.link_color.set_active(False)
    win.accent.set_text("#FFAC40")
    win.lcd.set_value(45)
    win.level.set_value(30)
    win.mode_buttons[4].set_active(True)
    win.cycle.set_value(12)
    win.save_as.emit("clicked")
    answer(Gtk.ResponseType.OK, "Wieczór")
    shot("bars")

    win.selector.set_selected(0)
    wait()
    assert win.profiles.active == "Turkus"
    win.selector.set_selected(1)
    wait()
    assert win.profiles.active == "Wieczór"
    assert win.rgb_note.get_text() == ""
    assert win.header.get_text() == "Zażółć gęślą jaźń"
    assert win.snapshot().cycle_seconds == 12 and rgb.call_args.args == ((76, 76, 76), 4, 12)

    win.header.emit("icon-release", Gtk.EntryIconPosition.SECONDARY)
    assert win.snapshot().header == ""
    win.cycle.set_value(42)
    assert win.power.rgb[-1] == 42
    win.layout.set_selected(2)
    shot("clock")
    win.selector.set_selected(0)
    answer(Gtk.ResponseType.CANCEL)
    assert win.profiles.active == "Wieczór" and win.snapshot().layout == "clock"
    win.save.emit("clicked")
    wait()
    assert win.profiles.current.layout == "clock"
    win.remove.emit("clicked")
    answer(Gtk.ResponseType.OK)
    assert win.profiles.active == "Turkus"
    win.quit_panel()


with config, patch("glowdeck.lighting.apply_rgb", return_value=2) as apply_rgb:
    check(apply_rgb)
print("Panel OK")
