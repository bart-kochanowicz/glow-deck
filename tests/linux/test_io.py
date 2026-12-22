import os
import pty
import select
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from PIL import Image

from glowdeck.drivers.turing import Screen
from glowdeck.platforms.linux import LinuxPlatform, io


class IoTests(unittest.TestCase):
    def test_hidraw_requests_match_kernel_header(self):
        self.assertEqual(io.feature_request(7, 185), 0xC0B94807)
        self.assertEqual(io.feature_request(6, 185), 0xC0B94806)

    def test_hid_feature_reports(self):
        with patch.object(io, "exclusive", return_value=42), patch.object(io.os, "close") as close, \
                patch.object(io.fcntl, "ioctl", return_value=185) as ioctl:
            device = io.HidRaw("/dev/hidraw4")
            self.assertEqual(device.get_feature(0x52, 185), bytes([0x52, *bytes(184)]))
            device.send_feature(bytes(185))
            ioctl.return_value = 10
            with self.assertRaises(OSError):
                device.send_feature(bytes(185))
            device.close()
            device.close()
        close.assert_called_once_with(42)

    def test_usb_frame_via_pty(self):
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        screen = Screen()
        self.addCleanup(screen.close)
        image = Image.new("RGB", (320, 480), "red")
        with patch.object(LinuxPlatform, "node", return_value=os.ttyname(slave)), \
                patch.object(io, "exclusive", side_effect=lambda path: os.dup(slave)), \
                ThreadPoolExecutor(1) as pool:
            result = pool.submit(screen.display, image)
            data = bytearray()
            while len(data) < 307200 + 55 + 307200:
                self.assertTrue(select.select([master], [], [], 2)[0])
                data.extend(os.read(master, 8192))
            result.result()
        self.assertEqual(data[:307200], bytes(307200))  # ends an interrupted frame
        setup, frame = data[307200:307249], data[307249:]
        self.assertIn(bytes.fromhex("00 00 00 00 00 79 64 01 40 01 e0"), setup)
        self.assertEqual(frame[:6], bytes.fromhex("00 00 04 fd df c5"))
        self.assertEqual(frame[6:], b"\x00\xf8" * 153600)
