"""Natywny panel Glow Deck (GTK 4)."""
import colorsys
import math
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gsk", "4.0")
gi.require_version("Graphene", "1.0")
from gi.repository import Gdk, GLib, Graphene, Gsk, Gtk
from PIL import Image

from glowdeck import dashboard, lighting, logo, platforms
from glowdeck.drivers.turing import Screen
from glowdeck.platforms.base import DISPLAY, LIGHTING
from glowdeck.power import SleepGuard
from glowdeck.profiles import (
    DEFAULT,
    DEFAULT_HEADER,
    HEADER_LIMIT,
    LAYOUTS,
    MAX_CYCLE,
    MIN_CYCLE,
    SPECTRUM,
    Profile,
    Profiles,
    led_setting,
)

# Neutral greys, so the only colors on screen are the ones being chosen.
CSS = b"""
window {background: #161616; color: #f2f2f2; font: 15px Lato, sans-serif;}
popover contents, listview, row {background: #2e2e2e; color: #f2f2f2;}
row:selected, row:hover {background: #484848;}
.error {color: #ff9580;}
.card {background: #1f1f1f; border: 1px solid #323232; border-radius: 22px; padding: 20px;}
.title {font-size: 27px; font-weight: 900; letter-spacing: -0.8px;}
.heading {font-size: 21px; font-weight: 800;}
.muted {color: #b0b0b0; font-size: 14px;}
.live {color: #d6d6d6; font-weight: bold; font-size: 13px;}
button, entry {background: #2e2e2e; color: #f2f2f2; border: none; box-shadow: none;
    text-shadow: none; border-radius: 11px; padding: 10px 15px; font-weight: bold;}
button:hover {background: #3d3d3d;}
button:checked {background: #4a4a4a; color: #ffffff; box-shadow: inset 0 0 0 1px #a0a0a0;}
button.primary {background: #e6e6e6; color: #1a1a1a; padding: 13px; font-size: 16px;}
button.primary:hover {background: #ffffff;}
button:disabled {opacity: 0.6;}
entry {font-family: monospace; padding: 5px 12px;}
entry:focus-within, button:focus-visible {outline: 2px solid #c8c8c8; outline-offset: -2px;}
entry selection {background: #6a6a6a; color: #ffffff;}
check {background: #2e2e2e; color: #1a1a1a; border: 1px solid #8a8a8a; box-shadow: none;}
check:checked {background: #e6e6e6; border-color: #e6e6e6;}
scale {padding: 8px 4px;}
scale trough {background: #444444; min-height: 7px; border: none;}
scale highlight {background: #c8c8c8;}
scale:disabled, label:disabled {opacity: 0.6;}
scale slider {background: white; border: none; min-height: 20px; min-width: 20px;}
.preview {border: 5px solid #0c0c0c; border-radius: 17px;}
"""


def box(vertical=False, spacing=12):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL,
                   spacing=spacing)


def label(text, style=""):
    widget = Gtk.Label(label=text, xalign=0)
    if style:
        widget.add_css_class(style)
    return widget


def point(x, y):
    return Graphene.Point().init(x, y)


def rect(x, y, width, height):
    return Graphene.Rect().init(x, y, width, height)


def rounded(area, radius):
    shape = Gsk.RoundedRect()
    shape.init_from_rect(area, radius)
    return shape


def rgba(text, alpha=1.0):
    color = Gdk.RGBA()
    color.parse(text)
    color.alpha = alpha
    return color


def stop(offset, color):
    item = Gsk.ColorStop()
    item.offset = offset
    item.color = color
    return item


def disc(snapshot, center, radius, color):
    area = rect(center[0] - radius, center[1] - radius, 2 * radius, 2 * radius)
    snapshot.push_rounded_clip(rounded(area, radius))
    snapshot.append_color(rgba(color), area)
    snapshot.pop()


class Logo(Gtk.Widget):
    def do_snapshot(self, snapshot):
        for x, height in logo.BARS:
            bar = rect(x, 19 - height / 2, logo.BAR_WIDTH, height)
            snapshot.push_rounded_clip(rounded(bar, logo.BAR_WIDTH / 2))
            snapshot.append_color(rgba(logo.COLOR), bar)
            snapshot.pop()


class LcdPreview(Gtk.Widget):
    """LCD image rendered for the pixel density of the monitor."""
    WIDTH, HEIGHT = 330, 220
    texture = None

    def density(self):
        surface = self.get_native().get_surface()
        # Fractional scale needs GTK 4.12. Older versions round it up.
        return surface.get_scale() if hasattr(surface, "get_scale") else self.get_scale_factor()

    def render(self, *args, **kwargs):
        density = self.density()
        size = round(self.WIDTH * density), round(self.HEIGHT * density)
        image = dashboard.frame(*args, **kwargs, scale=math.ceil(size[0] / dashboard.WIDTH))
        image = image.resize(size, Image.Resampling.LANCZOS)
        self.texture = Gdk.MemoryTexture.new(*size, Gdk.MemoryFormat.R8G8B8,
                                             GLib.Bytes.new(image.tobytes()), size[0] * 3)
        self.queue_draw()

    def do_snapshot(self, snapshot):
        if self.texture:
            snapshot.append_texture(self.texture, rect(0, 0, self.get_width(), self.get_height()))


class ColorSample(Gtk.Widget):
    color = "#FFFFFF"

    def set_color(self, color):
        self.color = color
        self.queue_draw()

    def do_snapshot(self, snapshot):
        area = rect(0, 0, self.get_width(), self.get_height())
        snapshot.push_rounded_clip(rounded(area, 14))
        snapshot.append_color(rgba(self.color), area)
        snapshot.pop()


class ColorWheel(Gtk.Widget):
    """Hue around, saturation from the center. Sharp at any size and scale."""
    MARGIN = 12  # room for the marker on the rim
    HUES = ("#FF0000", "#FFFF00", "#00FF00", "#00FFFF", "#0000FF", "#FF00FF", "#FF0000")
    KEYS = {Gdk.KEY_Left: (-1, 0), Gdk.KEY_Right: (1, 0), Gdk.KEY_Up: (0, 1), Gdk.KEY_Down: (0, -1)}

    def __init__(self, picked):
        super().__init__(hexpand=True, vexpand=True, focusable=True,
                         tooltip_text="Kliknij lub przeciągnij. Strzałki zmieniają odcień i nasycenie.")
        self.set_size_request(300, 300)
        self.set_cursor(Gdk.Cursor.new_from_name("crosshair"))
        self.picked = picked
        self.hue = self.saturation = 0
        self.color = "#FFFFFF"
        self.hues = [stop(i / 6, rgba(color)) for i, color in enumerate(self.HUES)]
        self.whites = [stop(0, rgba("#FFFFFF")), stop(1, rgba("#FFFFFF", 0))]
        gesture = Gtk.GestureDrag()
        gesture.connect("drag-begin", self.press)
        gesture.connect("drag-update", self.drag)
        self.add_controller(gesture)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self.key)
        self.add_controller(keys)
        for signal in ("enter", "leave"):
            focus = Gtk.EventControllerFocus()
            focus.connect(signal, lambda *_: self.queue_draw())
            self.add_controller(focus)

    def geometry(self):
        width, height = self.get_width(), self.get_height()
        return width / 2, height / 2, max(1, min(width, height) / 2 - self.MARGIN)

    def selected(self):
        return "#%02X%02X%02X" % tuple(
            round(c * 255) for c in colorsys.hsv_to_rgb(self.hue, self.saturation, 1))

    def set_color(self, color):
        # Keep the exact position when the color came from this wheel. Rounding
        # to HEX would move the marker, and white would lose its hue.
        if color.upper() != self.selected():
            self.hue, self.saturation, _ = colorsys.rgb_to_hsv(
                *[v / 255 for v in bytes.fromhex(color[1:])])
        self.color = color
        self.queue_draw()

    def choose(self, hue, saturation):
        self.hue, self.saturation = hue % 1, max(0, min(1, saturation))
        self.picked(self.selected())

    def pick(self, x, y):
        cx, cy, radius = self.geometry()
        dx, dy = x - cx, y - cy
        self.choose(math.atan2(dx, -dy) / math.tau, math.hypot(dx, dy) / radius)

    def press(self, gesture, x, y):
        cx, cy, radius = self.geometry()
        if math.hypot(x - cx, y - cy) > radius + self.MARGIN:
            gesture.set_state(Gtk.EventSequenceState.DENIED)
            return
        self.grab_focus()
        self.pick(x, y)

    def drag(self, gesture, dx, dy):
        _, x, y = gesture.get_start_point()
        self.pick(x + dx, y + dy)

    def key(self, controller, value, code, state):
        if value not in self.KEYS:
            return False
        turn, step = self.KEYS[value]
        self.choose(self.hue + turn / 120, self.saturation + step / 40)
        return True

    def do_snapshot(self, snapshot):
        cx, cy, radius = self.geometry()
        area = rect(cx - radius, cy - radius, 2 * radius, 2 * radius)
        center = point(cx, cy)
        if self.has_visible_focus():
            disc(snapshot, (cx, cy), radius + 5, "#C8C8C8")
            disc(snapshot, (cx, cy), radius + 3, "#1F1F1F")
        snapshot.push_rounded_clip(rounded(area, radius))
        snapshot.append_conic_gradient(area, center, 0, self.hues)
        snapshot.append_radial_gradient(area, center, radius, radius, 0, 1, self.whites)
        snapshot.pop()
        angle, distance = self.hue * math.tau, self.saturation * radius
        marker = cx + distance * math.sin(angle), cy - distance * math.cos(angle)
        for size, color in ((12, "#202020"), (10.5, "#FFFFFF"), (7.5, self.color)):
            disc(snapshot, marker, size, color)


class Panel(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Glow Deck")
        self.platform = platforms.current()
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.screen = Screen()
        self.power = SleepGuard(self.pool, self.screen, self.resume)
        self.retries = 0
        self.tray = None
        self.streaming = self.busy = self.applying = False
        self.monitor = self.platform.sensors()
        self.sample = self.monitor.sample()
        self.profiles = Profiles()
        self.loading = True
        self.mode_buttons = {}
        self.mode = 1
        self.color = "#54EAC9"
        root = box(True, 14)
        for side in ("top", "bottom", "start", "end"):
            getattr(root, "set_margin_" + side)(18)
        scroll = Gtk.ScrolledWindow(propagate_natural_height=True, propagate_natural_width=True)
        scroll.set_child(root)
        self.set_child(scroll)
        header = box()
        root.append(header)
        mark = Logo(valign=Gtk.Align.CENTER)
        mark.set_size_request(38, 38)
        header.append(mark)
        title = label("Glow Deck", "title")
        title.set_hexpand(True)
        header.append(title)
        header.append(label("●   Pomiary na żywo", "live"))
        quit_button = Gtk.Button(label="Zakończ", tooltip_text="Zamknij Glow Deck i zatrzymaj pomiary")
        quit_button.connect("clicked", self.quit_panel)
        header.append(quit_button)
        root.append(self.profile_bar())
        cards = box(False, 16)
        root.append(cards)
        left, right = box(True, 14), box(True, 9)
        for card, text, subtitle in (
            (left, "Oświetlenie RGB", "MSI Mystic Light   /   JRGB + JARGB + RAM"),
            (right, "Ekran USB", "Turing 3,5″   /   480 × 320 px"),
        ):
            cards.append(card)
            card.add_css_class("card")
            card.append(label(text, "heading"))
            card.append(label(subtitle, "muted"))
        left.set_hexpand(True)
        picker = box(False, 20)
        left.append(picker)
        self.wheel = ColorWheel(self.choose)
        picker.append(self.wheel)
        side = box(True, 10)
        side.set_valign(Gtk.Align.CENTER)
        picker.append(side)
        side.append(label("Wybrany kolor", "muted"))
        self.swatch = ColorSample()
        self.swatch.set_size_request(-1, 64)
        side.append(self.swatch)
        self.entry = Gtk.Entry(max_length=7, width_chars=8, tooltip_text="Kod HEX, np. #00FFCC")
        self.entry.connect("changed", self.hex_changed)
        side.append(self.entry)
        ready = label("Gotowe kolory", "muted")
        ready.set_margin_top(10)
        side.append(ready)
        swatches = Gtk.Grid(row_spacing=10, column_spacing=10)
        side.append(swatches)
        for index, color in enumerate(("#FF536D", "#FF9A48", "#FFDE64", "#6BE675",
                                       "#54EAC9", "#508FFF", "#B079FF", "#FFFFFF")):
            btn = Gtk.Button(tooltip_text=color, valign=Gtk.Align.CENTER)
            css = Gtk.CssProvider()
            btn.add_css_class("sw" + color[1:])
            name = ".sw" + color[1:]
            css.load_from_data(
                f"{name} {{background: {color}; min-width: 31px; min-height: 31px;"
                " padding: 0; border-radius: 50%;}"
                f" {name}:hover {{outline: 2px solid white;}}".encode())
            Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, 800)
            btn.connect("clicked", lambda _, c=color: self.choose(c))
            swatches.attach(btn, index % 4, index // 4, 1, 1)
        row = box()
        row.append(label("Jasność"))
        self.level = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.level.set_hexpand(True)
        self.level.set_value(75)
        self.percent = label("75 %", "live")
        self.percent.set_width_chars(5)
        self.level.connect("value-changed", lambda s: self.percent.set_text(f"{s.get_value():.0f} %"))
        row.append(self.level)
        row.append(self.percent)
        left.append(row)
        modes = box(False, 8)
        modes.set_homogeneous(True)
        left.append(modes)
        group = None
        for mode, name in ((1, "Stały"), (2, "Oddech"), (SPECTRUM, "Tęcza"), (0, "Wyłącz")):
            button = Gtk.ToggleButton(label=name)
            if group:
                button.set_group(group)
            else:
                group = button
                button.set_active(True)
            button.connect("toggled", self.select_mode, mode)
            self.mode_buttons[mode] = button
            modes.append(button)
        self.cycle_row = box()
        self.cycle_row.append(label("Pełny cykl"))
        self.cycle = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, MIN_CYCLE, MAX_CYCLE, 1)
        self.cycle.set_hexpand(True)
        self.cycle.set_tooltip_text("Prędkość Tęczy. Krótszy czas oznacza szybsze przejścia")
        self.cycle.connect("value-changed", self.speed_changed)
        self.cycle_row.append(self.cycle)
        self.duration = label("", "live")
        self.duration.set_width_chars(6)
        self.cycle_row.append(self.duration)
        self.cycle_row.set_sensitive(False)
        left.append(self.cycle_row)
        self.rgb_note = label("", "error")
        self.rgb_note.connect("notify::label", lambda note, _: note.set_visible(bool(note.get_text())))
        self.rgb_note.set_visible(False)
        left.append(self.rgb_note)
        self.apply = Gtk.Button(label="Zastosuj RGB")
        self.apply.add_css_class("primary")
        self.apply.connect("clicked", self.submit_rgb)
        left.append(self.apply)

        self.preview = LcdPreview()
        # The CSS border takes 5 px on each side of the requested size.
        self.preview.set_size_request(LcdPreview.WIDTH + 10, LcdPreview.HEIGHT + 10)
        self.preview.set_halign(Gtk.Align.CENTER)
        self.preview.add_css_class("preview")
        self.preview.set_overflow(Gtk.Overflow.HIDDEN)
        right.append(self.preview)
        options = box()
        options.append(label("Napis"))
        self.header = Gtk.Entry(max_length=HEADER_LIMIT, hexpand=True, width_chars=14,
                                placeholder_text="Bez napisu", truncate_multiline=True,
                                tooltip_text="Do 32 znaków. Wyczyść, aby ukryć napis.")
        self.header.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY, "edit-clear-symbolic")
        self.header.connect("icon-release", lambda entry, pos: entry.set_text(""))
        self.header.connect("changed", self.screen_changed)
        options.append(self.header)
        reset = Gtk.Button(icon_name="edit-undo-symbolic", tooltip_text="Przywróć GLOW / DECK")
        reset.connect("clicked", lambda *_: self.header.set_text(DEFAULT_HEADER))
        options.append(reset)
        right.append(options)
        options = box()
        self.layout = Gtk.DropDown.new_from_strings(list(LAYOUTS.values()))
        self.layout.set_hexpand(True)
        self.layout.connect("notify::selected", self.screen_changed)
        options.append(label("Układ"))
        options.append(self.layout)
        right.append(options)
        options = box()
        self.link_color = Gtk.CheckButton(label="Kolor z RGB")
        self.accent = Gtk.Entry(max_length=7, width_chars=9, hexpand=True, placeholder_text="#RRGGBB")
        self.link_color.connect("toggled", self.screen_changed)
        self.accent.connect("changed", self.screen_changed)
        options.append(self.link_color)
        options.append(self.accent)
        self.sync_note = label("●   Synchronizacja", "live")
        options.append(self.sync_note)
        right.append(options)
        options = box()
        self.lcd = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1, 100, 1)
        self.lcd.set_hexpand(True)
        self.lcd_percent = label("", "live")
        self.lcd_percent.set_width_chars(5)
        self.lcd.connect("value-changed", self.screen_changed)
        options.append(label("Jasność LCD"))
        options.append(self.lcd)
        options.append(self.lcd_percent)
        right.append(options)
        self.reverse = Gtk.CheckButton(label="Obróć ekran USB o 180°")
        right.append(self.reverse)
        self.usb_note = label("", "muted")
        right.set_size_request(318, -1)
        right.append(self.usb_note)
        self.toggle = Gtk.Button(label="Włącz wyświetlanie")
        self.toggle.add_css_class("primary")
        self.toggle.connect("clicked", self.toggle_screen)
        right.append(self.toggle)
        for note in (self.usb_note, self.rgb_note):
            note.set_wrap(True)
            note.set_max_width_chars(29 if note == self.usb_note else 50)
        self.level.connect("value-changed", self.mark_changes)
        self.reverse.connect("toggled", self.mark_changes)
        self.load_profile(apply=False)
        self.status()
        self.next_sample = time.monotonic() + 1
        self.timer = GLib.timeout_add(200, self.tick)
        self.connect("close-request", self.on_close)
        self.preview.connect("map", lambda *_: self.refresh())

    def profile_bar(self):
        bar = box(False, 9)
        bar.append(label("Profil", "live"))
        self.selector = Gtk.DropDown(hexpand=True)
        self.selector.set_tooltip_text("Wybierz profil i używaj go także po zalogowaniu")
        self.selector.connect("notify::selected", self.profile_selected)
        bar.append(self.selector)
        self.dirty = label("", "muted")
        bar.append(self.dirty)
        self.save_as = Gtk.Button(label="Zapisz jako…")
        self.save_as.connect("clicked", self.profile_dialog, False)
        self.save = Gtk.Button(label="Zapisz")
        self.save.connect("clicked", lambda *_: self.store(self.profiles.active, True))
        self.remove = Gtk.Button(label="Usuń")
        self.remove.connect("clicked", self.profile_dialog, True)
        for button in (self.save_as, self.save, self.remove):
            bar.append(button)
        return bar

    def snapshot(self):
        if not re.fullmatch(r"#?[0-9a-fA-F]{6}", self.entry.get_text()):
            raise ValueError("Sprawdź HEX RGB")
        accent = None
        if not self.link_color.get_active():
            accent = "#" + self.accent.get_text().removeprefix("#").upper()
        return Profile(self.color.upper(), round(self.level.get_value()), self.mode,
                       list(LAYOUTS)[self.layout.get_selected()], accent,
                       round(self.lcd.get_value()), self.reverse.get_active(), round(self.cycle.get_value()),
                       header=self.header.get_text())

    def mark_changes(self, *_):
        if self.loading:
            return
        custom = self.profiles.active != DEFAULT
        try:
            changed = self.snapshot() != self.profiles.current
            valid = True
            self.dirty.set_text("Niezapisane zmiany" if changed else "")
        except ValueError:
            valid = changed = False
            self.dirty.set_text("Sprawdź kod HEX")
        self.unsaved = changed or not valid
        self.save.set_sensitive(custom and valid and changed and not self.applying)
        self.save_as.set_sensitive(valid and not self.applying)
        self.remove.set_sensitive(custom and not self.applying)
        self.selector.set_sensitive(not self.applying)
        if self.profiles.error:
            self.dirty.set_text("Błąd profili")
            self.dirty.set_tooltip_text(self.profiles.error)
            self.save_as.set_sensitive(False)

    def screen_changed(self, *_):
        if self.loading:
            return
        linked = self.link_color.get_active()
        self.accent.set_visible(not linked)
        self.sync_note.set_visible(linked)
        self.lcd_percent.set_text(f"{self.lcd.get_value():.0f} %")
        self.mark_changes()
        self.refresh()

    def load_profile(self, apply=True):
        self.loading = True
        profile = self.profiles.current
        names = list(self.profiles.items)
        if self.selector.get_model() is None or names != self.profile_names:
            self.profile_names = names
            self.selector.set_model(Gtk.StringList.new(names))
        self.selector.set_selected(names.index(self.profiles.active))
        self.choose(profile.color)
        self.level.set_value(profile.brightness)
        self.cycle.set_value(profile.cycle_seconds)
        self.mode_buttons[profile.mode].set_active(True)
        self.header.set_text(profile.header)
        self.layout.set_selected(list(LAYOUTS).index(profile.layout))
        self.accent.set_text(profile.accent or profile.color)
        self.link_color.set_active(profile.accent is None)
        self.lcd.set_value(profile.lcd)
        self.reverse.set_active(profile.reverse)
        self.loading = False
        self.screen_changed()
        if apply:
            self.submit_rgb(self.apply)

    def profile_selected(self, dropdown, *_):
        if self.loading or dropdown.get_selected_item() is None:
            return
        name = dropdown.get_selected_item().get_string()
        if name == self.profiles.active:
            return
        if self.unsaved:
            dropdown.set_selected(self.profile_names.index(self.profiles.active))
            dialog = Gtk.Dialog(title="Niezapisane zmiany", transient_for=self, modal=True)
            dialog.add_button("Anuluj", Gtk.ResponseType.CANCEL)
            dialog.add_button("Odrzuć zmiany", Gtk.ResponseType.OK)
            dialog.set_default_response(Gtk.ResponseType.CANCEL)
            message = label(f"Porzucić zmiany i wczytać profil „{name}”?")
            for side in ("top", "bottom", "start", "end"):
                getattr(message, "set_margin_" + side)(18)
            dialog.get_content_area().append(message)

            def confirm(win, response):
                win.destroy()
                if response == Gtk.ResponseType.OK:
                    self.switch_profile(name)

            dialog.connect("response", confirm)
            dialog.present()
            return
        self.switch_profile(name)

    def switch_profile(self, name):
        try:
            self.profiles.select(name)
        except (OSError, ValueError) as error:
            self.rgb_note.set_text(str(error))
            self.selector.set_selected(self.profile_names.index(self.profiles.active))
            return
        self.load_profile()

    def store(self, name, replace=False):
        try:
            self.profiles.save(name.strip(), self.snapshot(), replace=replace)
        except (OSError, ValueError) as error:
            self.rgb_note.set_text(str(error))
            return str(error)
        self.load_profile()
        return None

    def profile_dialog(self, button, delete):
        title = f"Usunąć profil „{self.profiles.active}”?" if delete else "Zapisz nowy profil"
        dialog = Gtk.Dialog(title=title, transient_for=self, modal=True)
        dialog.add_button("Anuluj", Gtk.ResponseType.CANCEL)
        dialog.add_button("Usuń" if delete else "Zapisz i zastosuj", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        body = dialog.get_content_area()
        body.set_spacing(12)
        for side in ("top", "bottom", "start", "end"):
            getattr(body, "set_margin_" + side)(18)
        entry = Gtk.Entry(max_length=32, width_chars=32, placeholder_text="Nazwa profilu",
                          activates_default=True)
        body.append(label("Po usunięciu wrócisz do profilu Turkus.") if delete else entry)
        error = label("", "error")
        body.append(error)

        def respond(win, response):
            if response == Gtk.ResponseType.OK:
                if delete:
                    try:
                        self.profiles.delete_active()
                    except (OSError, ValueError) as exc:
                        error.set_text(str(exc))
                        return
                    self.load_profile()
                else:
                    message = self.store(entry.get_text())
                    if message:
                        error.set_text(message)
                        return
            win.destroy()

        dialog.connect("response", respond)
        dialog.present()

    def quit_panel(self, *_):
        self.shutdown()
        self.get_application().quit()

    def on_close(self, *_):
        if self.tray and self.tray.ready:
            self.hide()
            return True
        self.shutdown()
        return False

    def resume(self):
        self.retries = 8
        if self.power.rgb is not None:
            self.restore_rgb(self.power.rgb, 8)

    def restore_rgb(self, setting, attempts):
        if not self.power.sleeping and self.power.rgb == setting and not self.applying:
            future = self.pool.submit(lighting.apply_rgb, *setting)
            future.add_done_callback(lambda f: GLib.idle_add(self.restored, f, setting, attempts))
        return False

    def restored(self, future, setting, attempts):
        if future.exception() and attempts:
            GLib.timeout_add_seconds(1, self.restore_rgb, setting, attempts - 1)
        elif future.exception():
            self.rgb_note.set_text(str(future.exception()))

    def status(self):
        for kind, note in ((DISPLAY, self.usb_note), (LIGHTING, self.rgb_note)):
            try:
                path, accessible = self.platform.probe(kind)
                if not accessible:
                    note.set_text(self.platform.access_hint)
                elif kind == DISPLAY:
                    note.set_text(f"Gotowe  ·  {path}")
            except OSError as error:
                note.set_text(str(error))

    def speed_changed(self, scale):
        seconds = round(scale.get_value())
        self.duration.set_text(f"{seconds} s")
        if self.loading:
            return
        if self.power.rgb and self.power.rgb[1] == SPECTRUM:
            self.power.rgb = (*self.power.rgb[:2], seconds)
            lighting.spectrum.set_duration(seconds)
        self.mark_changes()

    def select_mode(self, btn, mode):
        if btn.get_active():
            self.mode = mode
            self.cycle_row.set_sensitive(mode == SPECTRUM)
            self.mark_changes()

    def choose(self, color):
        self.entry.set_text(color)

    def hex_changed(self, entry):
        value = entry.get_text()
        valid = bool(re.fullmatch("#?[0-9a-fA-F]{6}", value))
        self.apply.set_sensitive(valid and not self.applying)
        if not valid:
            self.mark_changes()
            return
        self.color = "#" + value.lstrip("#")
        self.wheel.set_color(self.color)
        self.swatch.set_color(self.color)
        self.screen_changed()

    def submit_rgb(self, button):
        rgb, mode = led_setting(self.color, round(self.level.get_value()), self.mode)
        button.set_label("Wysyłanie…")
        self.applying = True
        self.mark_changes()
        button.set_sensitive(False)
        self.power.rgb = (rgb, mode, round(self.cycle.get_value()))
        future = self.pool.submit(lighting.apply_rgb, *self.power.rgb)
        future.add_done_callback(lambda f: GLib.idle_add(self.rgb_result, f))

    def rgb_result(self, future):
        self.applying = False
        self.hex_changed(self.entry)
        self.apply.set_label("Zastosuj RGB")
        self.rgb_note.set_text(str(future.exception() or ""))

    def toggle_screen(self, button):
        if self.streaming:
            self.stop("Wyświetlanie zatrzymane.")
        else:
            self.streaming = True
            button.set_label("Zatrzymaj wyświetlanie")
            self.usb_note.set_text("Łączenie…")
            self.transmit()

    def stop(self, message):
        self.streaming = False
        self.toggle.set_label("Włącz wyświetlanie")
        self.usb_note.set_text(message)
        self.pool.submit(self.screen.close)

    def transmit(self):
        if self.streaming and not self.busy and not self.power.sleeping:
            self.busy = True
            native = dashboard.native_frame(self.image, self.reverse.get_active())
            future = self.pool.submit(self.screen.display, native, round(self.lcd.get_value()))
            future.add_done_callback(lambda f: GLib.idle_add(self.sent, f))

    def sent(self, future):
        self.busy = False
        if not self.streaming or self.power.sleeping:
            return
        error = future.exception()
        if error and self.retries:
            self.retries -= 1
            self.pool.submit(self.screen.close)
            self.usb_note.set_text("Ponowne łączenie…")
        elif error:
            self.stop(self.platform.access_hint if isinstance(error, PermissionError) else str(error))
        else:
            self.retries = 0
            self.usb_note.set_text("Przesyłanie aktywne")

    def refresh(self):
        if self.loading:
            return
        try:
            profile = self.snapshot()
        except ValueError:
            if hasattr(self, "image"):
                return
            profile = self.profiles.current
        accent = profile.display_color(lighting.spectrum.accent)
        self.sync_note.set_markup(f'<span foreground="{accent}">●</span>  {accent}')
        content = self.sample, accent, profile.layout, profile.header
        self.image = dashboard.frame(*content)
        if self.preview.get_mapped():
            self.preview.render(*content)

    def tick(self):
        now = time.monotonic()
        if now >= self.next_sample:
            self.sample = self.monitor.sample()
            self.next_sample = now + 1
        elif not (self.mode == SPECTRUM and self.link_color.get_active()):
            return True
        self.refresh()
        self.transmit()
        return True

    def shutdown(self, *_):
        self.power.close()
        if self.tray:
            self.tray.close()
        GLib.source_remove(self.timer)
        self.streaming = False
        self.pool.submit(self.screen.close)
        self.pool.submit(lighting.spectrum.stop)
        self.pool.shutdown(wait=False)


def activate(app, autostart=False):
    if not app.get_windows():
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider, 700)
        window = Panel(app)
        window.tray = window.platform.tray(window)
        if autostart:
            GLib.timeout_add_seconds(5, window.tray.fallback)
            window.apply.emit("clicked")
            window.toggle.emit("clicked")
        else:
            window.present()
    else:
        app.get_windows()[0].present()


def main(autostart=False):
    if autostart and "gamescope" in os.environ.get("XDG_CURRENT_DESKTOP", "").lower().split(":"):
        return 0
    app = Gtk.Application(application_id="pl.glowdeck.Panel")
    app.connect("activate", activate, autostart)
    return app.run([])
