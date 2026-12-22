"""Uśpienie i zasobnik. Wymagają PyGObject, np. z MSYS2."""
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch

try:
    from gi.repository import GLib
except ImportError as error:
    raise unittest.SkipTest("Brak PyGObject") from error

from glowdeck import platforms
from glowdeck.platforms.windows import sleep, tray
from glowdeck.power import SleepGuard


def spin(condition, seconds=5):
    context = GLib.MainContext.default()
    deadline = time.monotonic() + seconds
    while not condition() and time.monotonic() < deadline:
        context.iteration(False)
        time.sleep(.01)
    return condition()


class SleepTests(unittest.TestCase):
    def test_sleep_waits_for_dark_devices(self):
        screen, resume = Mock(), Mock()
        screen.power_off.side_effect = lambda: time.sleep(.3)
        with patch("glowdeck.lighting.apply_rgb"), ThreadPoolExecutor(1) as pool:
            guard = SleepGuard(pool, screen, resume)
            self.assertIsInstance(guard.events, sleep.PowerEvents)
            started = time.monotonic()
            system = threading.Thread(target=guard.events.notify, args=(None, sleep.SUSPEND, None))
            system.start()
            self.assertTrue(spin(lambda: not system.is_alive()))
            screen.power_off.assert_called_once_with()
            self.assertGreaterEqual(time.monotonic() - started, .3)
            for event in (sleep.RESUME_AUTOMATIC, sleep.RESUME):
                guard.events.notify(None, event, None)
            self.assertTrue(spin(lambda: resume.called))
            spin(lambda: False, .1)
            resume.assert_called_once_with()
            guard.close()

    def test_frozen_application_does_not_block_sleep(self):
        with patch.object(sleep, "LIMIT", .1):
            events = sleep.PowerEvents(Mock())
            started = time.monotonic()
            events.notify(None, sleep.SUSPEND, None)
            self.assertLess(time.monotonic() - started, 1)
            events.close()
        spin(lambda: False, .05)


class TrayTests(unittest.TestCase):
    def test_messages_control_the_window(self):
        window = Mock()
        window.get_visible.side_effect = [False, True]
        self.assertFalse(platforms.current().show_running())
        icon = platforms.current().tray(window)
        try:
            for _ in range(2):
                tray.user32.PostMessageW(icon.handle, tray.ICON_MESSAGE, 1, tray.WM_LBUTTONUP)
            self.assertTrue(spin(lambda: window.hide.called))
            window.present.assert_called_once_with()
            self.assertTrue(platforms.current().show_running())
            self.assertTrue(spin(lambda: window.present.call_count == 2))
            for ending in (0, 1):  # a cancelled and a real shutdown
                window.end_session.assert_not_called()
                tray.user32.SendMessageW(tray.wintypes.HWND(icon.handle), tray.WM_ENDSESSION, ending, 0)
            window.end_session.assert_called_once_with()
            with self.assertRaises(OSError):  # this process does not end
                tray.quit_running(.1)
            self.assertTrue(spin(lambda: window.quit_panel.called))
        finally:
            icon.close()
        self.assertFalse(icon.thread.is_alive())
        tray.quit_running()
        self.assertFalse(platforms.current().show_running())
