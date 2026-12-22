import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch

from gi.repository import GLib

from glowdeck import platforms
from glowdeck.platforms.linux import sleep, tray
from glowdeck.power import STREAM_PORTS, Blackout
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
            guard = Blackout(pool, screen, resume)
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

    def test_dark_while_streaming(self):
        platform, screen, resume = Mock(), Mock(), Mock()
        platform.udp_ports.return_value = {53, 47998}  # one port may belong to anything
        with patch.object(platforms, "current", return_value=platform), \
                patch("glowdeck.lighting.apply_rgb") as apply, ThreadPoolExecutor(1) as pool:
            guard = Blackout(pool, screen, resume)
            guard.light = Profile()

            def calls():
                pool.submit(lambda: None).result()
                return screen.power_off.call_count, apply.call_count, resume.call_count

            self.assertFalse(guard.check_stream())
            platform.udp_ports.return_value = {53, *STREAM_PORTS}
            self.assertTrue(guard.check_stream())
            self.assertFalse(guard.check_stream())
            self.assertTrue(guard.dark)
            self.assertEqual(calls(), (1, 1, 0))
            apply.assert_called_with(OFF)
            guard.prepare(True)
            guard.prepare(False)  # still streaming after sleep
            self.assertEqual(calls(), (3, 3, 0))
            platform.udp_ports.return_value = {53}
            self.assertTrue(guard.check_stream())
            self.assertFalse(guard.dark)
            self.assertEqual(calls(), (3, 3, 1))

    def test_stream_ending_during_sleep_waits_for_wake_up(self):
        platform, resume = Mock(), Mock()
        with patch.object(platforms, "current", return_value=platform), \
                patch("glowdeck.lighting.apply_rgb"), ThreadPoolExecutor(1) as pool:
            guard = Blackout(pool, Mock(), resume)
            platform.udp_ports.return_value = STREAM_PORTS
            guard.check_stream()
            guard.prepare(True)
            platform.udp_ports.return_value = set()
            guard.check_stream()
            resume.assert_not_called()
            guard.prepare(False)
            resume.assert_called_once_with()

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
