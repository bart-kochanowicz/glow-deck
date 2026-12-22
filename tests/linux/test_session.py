import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch

from gi.repository import GLib

from glowdeck.platforms.linux import sleep, tray
from glowdeck.power import SleepGuard
from glowdeck.profiles import OFF, Profile


class SessionTests(unittest.TestCase):
    def test_suspend_resume_once_per_transition(self):
        bus = Mock()
        reader, writer = os.pipe()
        self.addCleanup(os.close, reader)
        files = Mock()
        files.get.side_effect = [writer, os.dup(writer)]
        bus.call_with_unix_fd_list_sync.return_value = (GLib.Variant("(h)", (0,)), files)
        screen, resume = Mock(), Mock()
        with patch.object(sleep.Gio, "bus_get_sync", return_value=bus), \
                patch("glowdeck.lighting.apply_rgb") as apply, ThreadPoolExecutor(1) as pool:
            guard = SleepGuard(pool, screen, resume)
            guard.light = Profile()

            def login(going_down):
                guard.events.signal(None, None, None, None, None, GLib.Variant("(b)", (going_down,)))

            for _ in range(2):
                login(True)
            pool.submit(lambda: None).result()
            screen.power_off.assert_called_once()
            apply.assert_called_once_with(OFF)
            with self.assertRaises(OSError):
                os.fstat(writer)
            login(False)
            login(False)
            resume.assert_called_once()
            self.assertEqual(guard.light, Profile())
            self.assertEqual(files.get.call_count, 2)
            guard.close()

    def test_tray_icon_is_argb(self):
        icons = tray.pixmaps().unpack()
        self.assertEqual([icon[0] for icon in icons], list(tray.SIZES))
        width, height, data = icons[-1]
        self.assertEqual(len(data), 4 * width * height)
        self.assertEqual(bytes(data[:4])[0], 0)  # transparent corner
        edge = 4 * (width * (height // 2) + 3)
        self.assertEqual(bytes(data[edge:edge + 4]), bytes.fromhex("ff2a2a2a"))

    def test_tray_click_toggles_window(self):
        item = tray.Tray.__new__(tray.Tray)
        item.window = Mock()
        item.window.get_visible.side_effect = [False, True]
        for _ in range(2):
            item.action(None, None, None, None, "Activate", None, Mock())
        item.window.present.assert_called_once()
        item.window.hide.assert_called_once()
