import os
import pty
import select
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from PIL import Image

import dashboard
import hardware


class HardwareTests(unittest.TestCase):
    def test_rgb_report(self):
        original = bytes([82, *range(1, 185)])
        packet = hardware.lighting_report(original, (255, 0, 130), 1)
        self.assertEqual(len(packet), 185)
        for offset in (1, 31, 42, 174):
            self.assertEqual(packet[offset:offset+4], bytes([1, 255, 0, 130]))
        self.assertEqual(packet[74:82], bytes([1, 255, 0, 130, 168, 255, 0, 130]))
        self.assertEqual(packet[82:84], original[82:84])
        self.assertEqual(packet[41], 41)
        self.assertEqual(packet[52], 52)
        self.assertEqual(packet[-1], 0)
        with self.assertRaises(ValueError):
            hardware.lighting_report(bytes(185), (0, 0, 0), 0)

    def test_spectrum_cycle(self):
        self.assertEqual(hardware.spectrum_color(0, 191), (191, 0, 0))
        self.assertEqual(hardware.spectrum_color(8, 191), (0, 191, 0))
        self.assertEqual(hardware.spectrum_color(16, 191), (0, 0, 191))
        self.assertEqual(hardware.spectrum_color(24, 191), (191, 0, 0))

    def test_spectrum_matches_both_dimms_and_stops_before_off(self):
        from unittest.mock import Mock
        chips = [Mock(), Mock()]
        with patch("hardware.devices.attribute", return_value="MAG B650 TOMAHAWK WIFI (MS-7D75)"), \
                patch("hardware.node"), patch("hardware.exclusive", return_value=42), \
                patch("hardware.os.close"), patch("hardware.read_msi"), \
                patch("hardware.write_msi") as msi, patch("hardware.memory_rgb.apply"), \
                patch("hardware.memory_rgb.direct_modules") as modules:
            modules.return_value.__enter__.return_value = chips
            try:
                self.assertEqual(hardware.apply_rgb((191, 191, 191), 4), 2)
                hardware.apply_rgb((0, 0, 0), 0)
                self.assertIsNone(hardware.spectrum.thread)
                frames = [c.args[2] for c in msi.call_args_list[:-1]]
                self.assertTrue(frames)
                for chip in chips:
                    self.assertEqual([c.args[0] for c in chip.direct_color.call_args_list], frames)
                self.assertEqual(msi.call_args.args[2:], ((0, 0, 0), 0))
            finally:
                hardware.spectrum.stop()

    def test_colors(self):
        im = Image.new("RGB", (3, 1))
        im.putdata([(255, 0, 0), (0, 255, 0), (0, 0, 255)])
        self.assertEqual(hardware.rgb565(im), bytes.fromhex("00f8 e007 1f00"))

    def test_frame_without_temperature(self):
        im = dashboard.frame((None, None, 0, None, 4, 8), "#ffaa44")
        self.assertEqual(im.size, (480, 320))
        im.putpixel((0, 0), (255, 0, 0))
        normal = dashboard.native_frame(im)
        self.assertEqual(normal.size, (320, 480))
        self.assertEqual(normal.getpixel((319, 0)), im.getpixel((0, 0)))
        self.assertEqual(dashboard.native_frame(im, True), normal.transpose(Image.Transpose.ROTATE_180))

    def test_usb_frame_via_pty(self):
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        screen = hardware.Screen()
        self.addCleanup(screen.close)
        image = Image.new("RGB", (320, 480), "red")
        with patch("hardware.node", return_value=os.ttyname(slave)), \
                patch("hardware.exclusive", side_effect=lambda path: os.dup(slave)), \
                ThreadPoolExecutor(1) as pool:
            result = pool.submit(screen.display, image)
            data = bytearray()
            while len(data) < 39 + 307200:
                self.assertTrue(select.select([master], [], [], 2)[0])
                data.extend(os.read(master, 8192))
            result.result()
        self.assertEqual(data[33:39], bytes.fromhex("00 00 04 fd df c5"))
        self.assertEqual(data[39:], b"\x00\xf8" * 153600)


class MemoryTests(unittest.TestCase):
    def test_ene_direct_frame(self):
        from unittest.mock import Mock
        import memory_rgb
        chip = Mock()
        memory_rgb.Ene.direct_color(chip, (12, 34, 56))
        self.assertEqual([c.args[0] for c in chip.select.call_args_list], [0x8100, 0x810F])
        self.assertEqual(b"".join(c.args[-1] for c in chip.call.call_args_list),
                         bytes([12, 56, 34]) * 8)
        chip.write.assert_called_once_with(0x802F, 1)

    def test_ene_model_guard_and_color(self):
        import memory_rgb
        from unittest.mock import Mock
        chip = Mock()
        chip.validate.side_effect = lambda: memory_rgb.Ene.validate(chip)
        chip.call.side_effect = lambda operation, index: index - 0x80
        chip.read.return_value = bytes(16)
        with self.assertRaises(OSError):
            memory_rgb.Ene.apply(chip, (0, 191, 153), 1)
        chip.write.assert_not_called()
        colors = bytes([0, 153, 191]) * 8
        chip.read.side_effect = [memory_rgb.CHIP, bytes([8, 8]), bytes([0, 1]), colors]
        memory_rgb.Ene.apply(chip, (0, 191, 153), 1)
        self.assertEqual([c.args for c in chip.write.call_args_list],
                         list(enumerate(colors, 0x8160)) +
                         [(0x8020, 0), (0x8021, 1), (0x80A0, 1)])
