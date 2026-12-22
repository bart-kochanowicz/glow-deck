"""Protokoły i efekty na symulowanej platformie. Działają w każdym systemie."""
import unittest
from contextlib import nullcontext
from unittest.mock import Mock, patch

from PIL import Image, ImageChops

from glowdeck import dashboard, lighting, platforms
from glowdeck.drivers import ene, msi, turing
from glowdeck.platforms.base import Sample
from glowdeck.profiles import ANIMATED, CUSTOM, LAYOUTS, MUSIC, OFF, Profile

REPORT = bytes([msi.REPORT_ID, *range(1, msi.REPORT_SIZE)])


class LightingTests(unittest.TestCase):
    def test_rgb_report(self):
        original = bytes([82, *range(1, 185)])
        packet = msi.lighting_report(original, (255, 0, 130), 1)
        self.assertEqual(len(packet), 185)
        for offset in (1, 31, 42, 174):
            self.assertEqual(packet[offset:offset+4], bytes([1, 255, 0, 130]))
        self.assertEqual(packet[74:82], bytes([1, 255, 0, 130, 168, 255, 0, 130]))
        self.assertEqual(packet[82:84], original[82:84])
        self.assertEqual(packet[41], 41)
        self.assertEqual(packet[52], 52)
        self.assertEqual(packet[-1], 0)
        with self.assertRaises(ValueError):
            msi.lighting_report(bytes(185), (0, 0, 0), 0)

    def test_change_keeps_phase(self):
        animation = lighting.Animation()
        animation.state = Profile(mode=4, cycle_seconds=24), 0
        self.assertAlmostEqual(animation.phase(32), 1 / 3)
        with patch("glowdeck.lighting.time.monotonic", return_value=32):
            animation.update(Profile(mode=4, cycle_seconds=12))
        self.assertAlmostEqual(animation.phase(32), 1 / 3)
        self.assertAlmostEqual(animation.phase(36), 2 / 3)

    def test_led_level_and_readable_accent(self):
        self.assertEqual(lighting.led_color((1, 0, .5), 1, 75), (191, 0, 96))
        self.assertEqual(lighting.led_color((1, 0, 0), .5, 100), (128, 0, 0))
        self.assertEqual(lighting.display_accent((1, 0, .5)), "#FF0080")
        self.assertEqual(lighting.display_accent((0, 0, 0)), "#666666")
        self.assertEqual(lighting.display_accent((.1, 0, 0)), "#660000")

    def simulate(self, *profiles):
        """Apply profiles in turn and return what each device received."""
        board, platform, chips = Mock(), Mock(), [Mock(), Mock()]
        board.get_feature.return_value = bytearray(REPORT)
        platform.board_name.return_value = msi.BOARD
        platform.open_lighting.return_value = board
        platform.memory.side_effect = lambda: nullcontext(ene.Modules([1, 2]))
        platform.sensors.return_value.sample.return_value = Sample(1, 40, 1, None, 4, 8)
        platform.audio.return_value.read.return_value = b""
        with patch.object(platforms, "current", return_value=platform), \
                patch.object(ene, "Ene", side_effect=chips * len(profiles)):
            try:
                for profile in profiles:
                    self.assertEqual(lighting.apply_rgb(profile), 2)
            finally:
                lighting.animation.stop()
        self.assertEqual(board.close.call_count, len(profiles))
        return platform, [call.args[0] for call in board.send_feature.call_args_list], chips

    def test_animation_matches_both_dimms_and_stops_before_off(self):
        for mode in ANIMATED:
            with self.subTest(mode=mode):
                platform, sent, chips = self.simulate(Profile(mode=mode), OFF)
                frames = [tuple(packet[75:78]) for packet in sent[:-1]]
                self.assertTrue(frames)
                for chip in chips:
                    chip.start_direct.assert_called_once_with()
                    self.assertEqual([c.args[0] for c in chip.direct_color.call_args_list], frames)
                    chip.apply.assert_called_once_with((0, 0, 0), 0)
                self.assertEqual(sent[-1][74:78], bytes(4))
                self.assertEqual(platform.audio.return_value.close.call_count, mode == MUSIC)

    def test_dark_effect_needs_no_animation(self):
        _, sent, chips = self.simulate(Profile(mode=CUSTOM, brightness=0))
        self.assertEqual([packet[74:78] for packet in sent], [bytes(4)])
        chips[0].start_direct.assert_not_called()

    def test_missing_audio_is_reported(self):
        platform = Mock()
        platform.board_name.return_value = msi.BOARD
        platform.audio.side_effect = OSError("Brak PipeWire")
        with patch.object(platforms, "current", return_value=platform), \
                self.assertRaisesRegex(OSError, "PipeWire"):
            lighting.apply_rgb(Profile(mode=MUSIC))
        platform.open_lighting.assert_not_called()

    def test_other_board_is_never_opened(self):
        platform = Mock()
        platform.board_name.return_value = "Inna płyta"
        with patch.object(platforms, "current", return_value=platform), self.assertRaises(OSError):
            lighting.apply_rgb(Profile())
        platform.open_lighting.assert_not_called()


class ScreenTests(unittest.TestCase):
    def setUp(self):
        self.screen = turing.Screen()
        self.port = self.screen.port = Mock()
        self.screen.brightness = 80

    def packets(self):
        return [call.args[0] for call in self.port.write.call_args_list]

    def test_colors(self):
        im = Image.new("RGB", (3, 1))
        im.putdata([(255, 0, 0), (0, 255, 0), (0, 0, 255)])
        self.assertEqual(turing.rgb565(im), bytes.fromhex("00f8 e007 1f00"))

    def test_frame_without_temperature(self):
        im = dashboard.frame((None, None, 0, None, 4, 8), "#ffaa44")
        self.assertEqual(im.size, (480, 320))
        im.putpixel((0, 0), (255, 0, 0))
        normal = dashboard.native_frame(im)
        self.assertEqual(normal.size, (320, 480))
        self.assertEqual(normal.getpixel((319, 0)), im.getpixel((0, 0)))
        self.assertEqual(dashboard.native_frame(im, True), normal.transpose(Image.Transpose.ROTATE_180))

    def test_brightness_updates_only_on_change(self):
        for _ in range(2):
            self.screen.display(Image.new("RGB", (320, 480)), 40)
        self.assertEqual(self.packets().count(turing.command(0x6E, 153)), 1)

    def test_single_pixel_change_sends_aligned_block(self):
        image = Image.new("RGB", (320, 480))
        self.screen.display(image)
        image = image.copy()
        image.putpixel((319, 479), (255, 0, 0))
        self.screen.display(image)
        packets = self.packets()
        self.assertEqual(packets[::2], [bytes.fromhex("00 00 04 fd df c5"),
                                       turing.command(0xC5, 304, 464, 319, 479)])
        self.assertEqual(packets[1], bytes(307200))
        self.assertEqual(packets[3], bytes(510) + b"\x00\xf8")
        self.assertEqual(self.port.drain.call_count, 2)

    def test_aligned_updates_reconstruct_each_layout(self):
        for layout in LAYOUTS:
            old = dashboard.native_frame(dashboard.frame((10, 52, 4, 39, 7, 32), "#0088FF", layout))
            new = dashboard.native_frame(dashboard.frame((14, 53, 10, 39, 8, 32), "#FF0000", layout))
            self.assertEqual(list(turing.update_regions(old, old)), [])
            regions = list(turing.update_regions(old, new))
            self.assertLess(sum((r-x)*(b-y) for x,y,r,b in regions), 320*480)
            for box in regions:
                self.assertTrue(all(v % 16 == 0 for v in box))
                old.paste(new.crop(box), box)
            self.assertIsNone(ImageChops.difference(old, new).getbbox())

    def test_invalid_frame_sends_no_command(self):
        with self.assertRaises(ValueError):
            self.screen.display(Image.new("RGB", (480, 320)))
        self.port.write.assert_not_called()

    def test_screen_off_closes_port_even_on_error(self):
        self.port.write.side_effect = OSError
        with self.assertRaises(OSError):
            self.screen.power_off()
        self.assertEqual(self.packets(), [bytes(5) + b"\x6c"])
        self.port.close.assert_called_once_with()
        self.assertIsNone(self.screen.port)


class FakeEne:
    """Register file behind the SMBus commands used by the controller."""
    def __init__(self, chip=ene.CHIP):
        self.registers = {0x1C02: 8, 0x1C03: 8, **dict(enumerate(chip, 0x1000))}
        self.writes = []
        self.selected = 0

    def write_word(self, command, value):
        self.selected = int.from_bytes(value.to_bytes(2, "little"), "big")

    def read_byte(self, command):
        if 0x90 <= command < 0xA0:
            return command - 0x80
        return self.registers.get(self.selected, 0)

    def write_byte(self, command, value):
        self.writes.append((self.selected, value))
        self.registers[self.selected] = value

    def write_block(self, command, data):
        self.writes.append((self.selected, bytes(data)))


class MemoryTests(unittest.TestCase):
    def test_direct_frame(self):
        device = FakeEne()
        ene.Ene(device).direct_color((12, 34, 56))
        colors = bytes([12, 56, 34]) * 8
        self.assertEqual(device.writes, [(0x8100, colors[:15]), (0x810F, colors[15:]), (0x802F, 1)])

    def test_repeated_color_is_not_sent_again(self):
        device = FakeEne()
        chip = ene.Ene(device)
        for _ in range(2):
            device.writes.clear()
            chip.start_direct()
            for color in ((1, 2, 3), (1, 2, 3)):
                chip.direct_color(color)
            self.assertEqual(len(device.writes), 1 + 3)

    def test_model_guard(self):
        device = FakeEne(bytes(16))
        for action in (lambda chip: chip.apply((0, 191, 153), 1), lambda chip: chip.start_direct()):
            with self.assertRaises(OSError):
                action(ene.Ene(device))
        self.assertEqual(device.writes, [])

    def test_static_color(self):
        device = FakeEne()
        ene.Ene(device).apply((0, 191, 153), 1)
        self.assertEqual(device.writes, list(enumerate(bytes([0, 153, 191]) * 8, 0x8160)) +
                         [(0x8020, 0), (0x8021, 1), (0x80A0, 1)])

    def test_supported_part(self):
        self.assertTrue(ene.supported_part(ene.MODEL.ljust(30)))
        self.assertFalse(ene.supported_part(b"OTHER".ljust(30)))
