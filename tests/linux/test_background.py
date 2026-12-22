import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from glowdeck import background, lighting
from glowdeck.profiles import Profile, Profiles


class BackgroundTests(unittest.TestCase):
    def test_gamescope_uses_active_profile(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "profiles.json"
        profile = Profile("#FF536D", 30, 2, "bars", "#FFAC40", 45, True)
        Profiles(path).save("Wieczór", profile)
        with patch("glowdeck.background.Profiles", return_value=Profiles(path)), \
                patch("glowdeck.background.SleepGuard", return_value=Mock()), \
                patch("glowdeck.lighting.apply_rgb") as rgb, \
                patch("glowdeck.background.Screen") as screen, \
                patch("glowdeck.background.dashboard.frame") as draw:
            worker = background.Background()
            self.addCleanup(worker.close)
            self.assertFalse(worker.update(True))
            rgb.assert_called_once_with(profile)
            self.assertEqual(draw.call_args.args[1:], ("#FFAC40", "bars"))
            self.assertEqual(screen.return_value.display.call_args.args[1], 45)

    def test_gamescope_syncs_selected_speed_and_color(self):
        with patch("glowdeck.background.Profiles") as store, patch("glowdeck.background.SleepGuard"), \
                patch("glowdeck.lighting.apply_rgb") as apply, patch("glowdeck.background.Screen"), \
                patch.object(lighting.animation, "accent", "#23ABFF"), \
                patch("glowdeck.background.dashboard.frame") as draw:
            profile = store.return_value.current = Profile(mode=4, cycle_seconds=15)
            store.return_value.error = None
            worker = background.Background()
            self.addCleanup(worker.close)
            worker.update(True)
            apply.assert_called_once_with(profile)
            self.assertEqual(draw.call_args.args[1], "#23ABFF")
