import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock

from PIL import Image, ImageChops

import dashboard
import gamescope
import hardware
from profiles import DEFAULT, LAYOUTS, Profile, Profiles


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
        self.assertEqual(Profiles(self.path).current.rgb, ((191, 191, 191), 4))
        self.assertEqual(Profile(brightness=0, mode=4).rgb, ((0, 0, 0), 0))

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
            def top(text):
                return dashboard.frame(sample, "#ff0000", layout, header=text).crop((0, 0, 330, 55))
            self.assertIsNone(ImageChops.difference(top(""), Image.new("RGB", (330, 55), "#080d13")).getbbox())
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
            self.path.write_text(content)
            store = Profiles(self.path)
            self.assertTrue(store.error)
            self.assertEqual(store.current, Profile())
            with self.assertRaises(ValueError):
                store.save("Nowy", self.example)
            self.assertEqual(self.path.read_text(), content)

    def test_failed_write_preserves_previous_profile(self):
        self.store.save("Noc", self.example)
        with patch("profiles.os.replace", side_effect=OSError), self.assertRaises(OSError):
            self.store.select(DEFAULT)
        self.assertEqual(self.store.current, self.example)
        self.assertEqual(Profiles(self.path).current, self.example)

    def test_layouts_render_different_images(self):
        images = [dashboard.frame((100, 100, None, None, 4, 8), "#dcbb55", k) for k in LAYOUTS]
        for image in images:
            self.assertEqual(image.size, (480, 320))
            self.assertEqual(dashboard.native_frame(image, True).size, (320, 480))
        for a, b in zip(images, images[1:]):
            self.assertIsNotNone(ImageChops.difference(a, b).getbbox())

    def test_gamescope_uses_active_profile(self):
        self.store.save("Wieczór", self.example)
        with patch("gamescope.Profiles", return_value=Profiles(self.path)), \
                patch("gamescope.SleepGuard", return_value=Mock()), \
                patch("gamescope.hardware.apply_rgb") as rgb, \
                patch("gamescope.hardware.Screen") as screen, \
                patch("gamescope.dashboard.frame") as draw:
            worker = gamescope.Background()
            self.addCleanup(worker.close)
            self.assertFalse(worker.update(True))
            rgb.assert_called_once_with((76, 25, 33), 2, 24)
            self.assertEqual(draw.call_args.args[1:], ("#FFAC40", "bars"))
            self.assertEqual(screen.return_value.display.call_args.args[1], 45)

    def test_lcd_brightness_updates_only_on_change(self):
        screen = hardware.Screen()
        screen.fd = 42
        screen.brightness = 80
        with patch("hardware.send") as send, patch("hardware.termios.tcdrain"):
            screen.display(Image.new("RGB", (320, 480)), 40)
            screen.display(Image.new("RGB", (320, 480)), 40)
        self.assertEqual(sum(call.args[1] == hardware.command(0x6E, 153)
                             for call in send.call_args_list), 1)


class SyncTests(unittest.TestCase):
    def test_existing_profile_and_linked_accent(self):
        old = Profile(mode=4)
        self.assertEqual(old.cycle_seconds, 24)
        self.assertEqual(old.display_color("#FF0000"), "#FF0000")
        self.assertEqual(Profile(mode=4, accent="#333333").display_color("#FF0000"), "#333333")
        self.assertEqual(Profile().display_color("#FF0000"), "#00FFCC")
        for value in (3, 121, 24.5, True):
            with self.assertRaises(ValueError):
                Profile(cycle_seconds=value)

    def test_gamescope_syncs_selected_speed_and_color(self):
        with patch("gamescope.Profiles") as store, patch("gamescope.SleepGuard"), \
                patch("gamescope.hardware.apply_rgb") as apply, patch("gamescope.hardware.Screen"), \
                patch.object(hardware.spectrum, "accent", "#23ABFF"), \
                patch("gamescope.dashboard.frame") as draw:
            store.return_value.current = Profile(mode=4, cycle_seconds=15)
            store.return_value.error = None
            worker = gamescope.Background()
            self.addCleanup(worker.close)
            worker.update(True)
            apply.assert_called_once_with((191, 191, 191), 4, 15)
            self.assertEqual(draw.call_args.args[1], "#23ABFF")

    def test_change_speed_keeps_phase(self):
        effect = hardware.Spectrum()
        effect.clock = (0, 24)
        with patch("hardware.time.monotonic", return_value=32):
            effect.set_duration(12)
        origin, seconds = effect.clock
        self.assertEqual(hardware.spectrum_color(32-origin, 255, seconds), (0, 255, 0))
        self.assertEqual(hardware.spectrum_color(36-origin, 255, seconds), (0, 0, 255))

    def test_single_pixel_change_sends_aligned_block(self):
        screen = hardware.Screen()
        screen.fd, screen.brightness = 42, 80
        image = Image.new("RGB", (320, 480))
        with patch("hardware.send") as send, patch("hardware.termios.tcdrain") as drain:
            screen.display(image)
            image = image.copy()
            image.putpixel((319, 479), (255, 0, 0))
            screen.display(image)
        packets = [call.args[1] for call in send.call_args_list]
        self.assertEqual(packets[::2], [bytes.fromhex("00 00 04 fd df c5"),
                                       hardware.command(0xC5, 304, 464, 319, 479)])
        self.assertEqual(packets[1], bytes(307200))
        self.assertEqual(packets[3], bytes(510) + b"\x00\xf8")
        self.assertEqual(drain.call_count, 2)

    def test_aligned_updates_reconstruct_each_layout(self):
        for layout in LAYOUTS:
            old = dashboard.native_frame(dashboard.frame((10, 52, 4, 39, 7, 32), "#0088FF", layout))
            new = dashboard.native_frame(dashboard.frame((14, 53, 10, 39, 8, 32), "#FF0000", layout))
            self.assertEqual(list(hardware.update_regions(old, old)), [])
            regions = list(hardware.update_regions(old, new))
            self.assertLess(sum((r-x)*(b-y) for x,y,r,b in regions), 320*480)
            for box in regions:
                self.assertTrue(all(v % 16 == 0 for v in box))
                old.paste(new.crop(box), box)
            self.assertIsNone(ImageChops.difference(old, new).getbbox())

    def test_invalid_frame_sends_no_command(self):
        with patch("hardware.send") as send, self.assertRaises(ValueError):
            hardware.Screen().display(Image.new("RGB", (480, 320)))
        send.assert_not_called()

    def test_saved_period(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "settings.json"
            Profiles(path).save("Szybki", Profile(mode=4, cycle_seconds=9))
            self.assertEqual(Profiles(path).current.cycle_seconds, 9)
