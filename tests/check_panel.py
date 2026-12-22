"""Przeklikuje prawdziwy panel GTK z zastąpionym sprzętem. Wymaga ekranu.

    xvfb-run -a python3 tests/check_panel.py [katalog na zrzuty]
"""
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
config = tempfile.TemporaryDirectory()
os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = config.name

from glowdeck import panel  # noqa: E402, I001
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402
from PIL import ImageGrab  # noqa: E402

SHOTS = sys.argv[1] if len(sys.argv) > 1 else None


def wait():
    loop = GLib.MainLoop()
    GLib.timeout_add(250, loop.quit)
    loop.run()


def shot(name):
    wait()
    if SHOTS:
        path = f"{SHOTS}/{name}.png"
        if sys.platform == "win32":
            ImageGrab.grab().save(path)
        else:
            subprocess.run(["import", "-window", "root", "-trim", path], check=True)


def answer(response, text=None):
    wait()
    dialog = next(w for w in Gtk.Window.list_toplevels() if isinstance(w, Gtk.Dialog))
    if text is not None:
        dialog.get_content_area().get_first_child().set_text(text)
    dialog.response(response)
    wait()


def check_effects(win, rgb):
    for mode, *_ in panel.EFFECTS:
        win.mode_buttons[mode].set_active(True)
        height = win.get_height()
        shot(f"effect-{mode}")
        assert win.get_height() == height
        assert win.wheel.get_sensitive() == (mode in panel.PICKED)
    win.mode_buttons[1].set_active(True)
    win.choose("#123456")
    win.mode_buttons[panel.CUSTOM].set_active(True)
    assert win.entry.get_text() == win.colors[0] != "#123456"
    left, right, add, remove = win.step_buttons
    assert not left.get_sensitive() and right.get_sensitive()
    win.apply.emit("clicked")
    wait()
    assert rgb.call_args.args[0].colors == tuple(win.colors)

    # Edit the running sequence: recolor, add, move, remove.
    win.sequence.press(None, 1, win.sequence.get_width() - 1, 5)
    assert win.step == 2
    win.choose("#abcdef")
    assert win.colors[2] == "#ABCDEF" and win.power.light.colors == tuple(win.colors)
    add.emit("clicked")
    assert len(win.colors) == 4 and win.step == 3 and win.picker_note.get_text() == "Kolor 4 z 4"
    left.emit("clicked")
    assert win.step == 2 and win.colors[3] == "#ABCDEF"
    assert win.sequence.key(None, Gdk.KEY_Right, 0, 0) and win.entry.get_text() == "#ABCDEF"
    remove.emit("clicked")
    assert win.step == 2 and "#ABCDEF" not in win.colors
    win.fade.set_value(40)
    assert win.power.light.fade == 40
    shot("custom")
    while add.get_sensitive():
        add.emit("clicked")
    assert len(win.colors) == panel.MAX_COLORS
    shot("custom-full")
    while remove.get_sensitive():
        remove.emit("clicked")
    assert len(win.colors) == panel.MIN_COLORS

    colors = tuple(win.colors)
    win.save_as.emit("clicked")
    answer(Gtk.ResponseType.OK, "Sekwencja")
    win.mode_buttons[1].set_active(True)
    assert win.entry.get_text() == "#123456" and win.power.light.mode == panel.CUSTOM
    win.mode_buttons[panel.CUSTOM].set_active(True)
    assert not win.unsaved
    assert win.profiles.current.colors == colors


def check(rgb):
    app = Gtk.Application(application_id="pl.glowdeck.Test", flags=Gio.ApplicationFlags.NON_UNIQUE)
    app.register()
    panel.activate(app)
    win = app.get_windows()[0]
    shot("start")
    area = win.platform.work_area(win.get_display())
    if area:
        size = win.get_width(), win.get_height()
        assert size[0] < area[0] and size[1] < area[1], (size, area)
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
    assert win.snapshot().cycle_seconds == 12 and rgb.call_args.args == (win.light(),)

    win.header.emit("icon-release", Gtk.EntryIconPosition.SECONDARY)
    assert win.snapshot().header == ""
    win.cycle.set_value(42)
    assert win.power.light.cycle_seconds == 42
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
    check_effects(win, rgb)
    animation = panel.lighting.animation
    animation.thread = threading.Thread(target=animation.cancel.wait)
    animation.thread.start()
    win.pool.submit(animation.cancel.wait)  # a busy worker must not delay the end of the effect
    win.end_session()
    assert animation.thread is None
    win.quit_panel()


with config, patch("glowdeck.lighting.apply_rgb", return_value=2) as apply_rgb:
    check(apply_rgb)
print("Panel OK")
