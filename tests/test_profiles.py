import itertools
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageChops

from glowdeck import dashboard
from glowdeck.platforms.base import Sample
from glowdeck.profiles import CUSTOM, DEFAULT, LAYOUTS, MUSIC, Profile, Profiles


class ProfileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "config/profiles.json"
        self.store = Profiles(self.path)
        self.example = Profile("#FF536D", 30, 2, "bars", "#FFAC40", 45, True)

    def test_round_trip_and_default(self):
        self.assertEqual(self.store.current.rgb, ((0, 191, 153), 1))
        self.store.save("Wieczór", self.example)
        loaded = Profiles(self.path)
        self.assertEqual(loaded.active, "Wieczór")
        self.assertEqual(loaded.current, self.example)
        loaded.select(DEFAULT)
        self.assertEqual(Profiles(self.path).current, Profile())
        loaded.select("Wieczór")
        loaded.save("Wieczór", Profile(layout="clock"), replace=True)
        self.assertEqual(Profiles(self.path).current.layout, "clock")
        loaded.delete_active()
        self.assertEqual(Profiles(self.path).items, {DEFAULT: Profile()})

    def test_cycle_profile(self):
        self.store.save("Tęcza", Profile(color="#000000", mode=4))
        self.assertTrue(Profiles(self.path).current.animated)
        dark = Profile(brightness=0, mode=4)
        self.assertFalse(dark.animated)
        self.assertEqual(dark.rgb, ((0, 0, 0), 0))

    def test_custom_sequence(self):
        profile = Profile(mode=CUSTOM, colors=("#FF0000", "#000000", "#0000FF"), fade=35)
        self.store.save("Własny", profile)
        self.assertEqual(Profiles(self.path).current, profile)
        self.assertEqual(profile.display_color(None), "#FF0000")
        for fields in (dict(colors=("#FF0000",)), dict(colors=("#FF0000",) * 9), dict(colors="#FF0000"),
                       dict(colors=("#FF0000", None)), dict(colors=("#FF0000", "red")), dict(colors=None),
                       dict(fade=101), dict(fade=-1), dict(fade=50.0), dict(mode=11), dict(mode=3)):
            with self.assertRaises(ValueError):
                Profile(**fields)

    def test_header(self):
        for text in ("", "Zażółć gęślą jaźń", "W" * 32):
            self.store.save(f"n{len(text)}", Profile(header=text))
            self.assertEqual(Profiles(self.path).current.header, text)
        for text in ("x" * 33, "a\nb", None):
            with self.assertRaises(ValueError):
                Profile(header=text)
        # Profiles written before this field existed keep the original caption.
        self.path.write_text('{"active": "A", "profiles": {"A": {"color": "#508FFF"}}}')
        old = Profiles(self.path)
        self.assertIsNone(old.error)
        self.assertEqual(old.current.header, "GLOW  /  DECK")

    def test_header_fits(self):
        for width in (285, 330):
            for text in ("Bazzite", "W" * 32):
                shown, size = dashboard.fit_header(text, width)
                self.assertLessEqual(dashboard.font(size).getlength(shown), width)
        self.assertEqual(dashboard.fit_header("Bazzite", 285), ("Bazzite", 19))
        self.assertTrue(dashboard.fit_header("W" * 32, 285)[0].endswith("…"))

    def test_header_drawn_and_hidden(self):
        sample = (10, 40, 20, 50, 8, 32)
        for layout in LAYOUTS:
            def top(text, layout=layout):
                return dashboard.frame(sample, "#ff0000", layout, header=text).crop((0, 0, 330, 55))
            empty = Image.new("RGB", (330, 55), dashboard.BACKGROUND)
            self.assertIsNone(ImageChops.difference(top(""), empty).getbbox())
            self.assertIsNotNone(ImageChops.difference(top("PC"), top("")).getbbox())

    def test_names_and_invalid_fields(self):
        self.store.save("Noc", self.example)
        for name in ("", "NOc", "turkus", "x"*33, "a\nb"):
            with self.assertRaises(ValueError):
                self.store.save(name, Profile())
        for fields in (dict(color="xyz"), dict(lcd=0), dict(brightness=101), dict(mode=True),
                       dict(layout="bad"), dict(reverse=1), dict(accent="#abc")):
            with self.assertRaises(ValueError):
                Profile(**fields)
        self.assertEqual(Profiles(self.path).current, self.example)

    def test_damaged_file_is_preserved(self):
        self.path.parent.mkdir()
        for content in ("{", json.dumps({"profiles": {"a": {"mode": 99}}, "active": "a"})):
            self.path.write_text(content, encoding="utf-8")
            store = Profiles(self.path)
            self.assertTrue(store.error)
            self.assertEqual(store.current, Profile())
            with self.assertRaises(ValueError):
                store.save("Nowy", self.example)
            self.assertEqual(self.path.read_text(), content)

    def test_failed_write_preserves_previous_profile(self):
        self.store.save("Noc", self.example)
        with patch("glowdeck.profiles.os.replace", side_effect=OSError), self.assertRaises(OSError):
            self.store.select(DEFAULT)
        self.assertEqual(self.store.current, self.example)
        self.assertEqual(Profiles(self.path).current, self.example)

    def test_power_readings_in_every_layout(self):
        sample = Sample(34, 46, 62, 49, 8, 32, 33, 217)
        for layout in LAYOUTS:
            for scale in (1, 2):
                with patch.object(dashboard.Canvas, "text") as draw:
                    dashboard.frame(sample, "#dcbb55", layout, scale=scale)
                    labels = [call.args[1] for call in draw.call_args_list]
                    self.assertIn("33 W", labels)
                    self.assertIn("217 W", labels)
                    self.assertNotIn("250 W", labels)

    def test_dense_preview_matches_lcd_layout(self):
        sample = (34, 46, 62, 49, 8, 32)
        for layout in LAYOUTS:
            self.assertEqual(dashboard.frame(sample, "#dcbb55", layout, scale=2).size, (960, 640))
            # Glyph shapes depend on the system font, so compare the graphics only.
            with patch.object(dashboard.Canvas, "text"):
                lcd = dashboard.frame(sample, "#dcbb55", layout)
                dense = dashboard.frame(sample, "#dcbb55", layout, scale=2)
            small = [image.resize((48, 32), Image.Resampling.BOX) for image in (lcd, dense)]
            worst = max(high for _, high in ImageChops.difference(*small).getextrema())
            self.assertLess(worst, 20, layout)

    def test_layouts_render_different_images(self):
        images = [dashboard.frame((100, 100, None, None, 4, 8), "#dcbb55", k) for k in LAYOUTS]
        for image in images:
            self.assertEqual(image.size, (480, 320))
            self.assertEqual(dashboard.native_frame(image, True).size, (320, 480))
        for a, b in itertools.pairwise(images):
            self.assertIsNotNone(ImageChops.difference(a, b).getbbox())


class SyncTests(unittest.TestCase):
    def test_existing_profile_and_linked_accent(self):
        old = Profile(mode=4)
        self.assertEqual(old.cycle_seconds, 24)
        self.assertEqual(old.display_color("#FF0000"), "#FF0000")
        self.assertEqual(Profile(mode=4, accent="#333333").display_color("#FF0000"), "#333333")
        self.assertEqual(Profile().display_color("#FF0000"), "#00FFCC")
        self.assertEqual(Profile(mode=MUSIC).display_color("#FF0000"), "#00FFCC")
        for value in (3, 121, 24.5, True):
            with self.assertRaises(ValueError):
                Profile(cycle_seconds=value)

    def test_saved_period(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "settings.json"
            Profiles(path).save("Szybki", Profile(mode=4, cycle_seconds=9))
            self.assertEqual(Profiles(path).current.cycle_seconds, 9)
