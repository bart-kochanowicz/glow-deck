import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from glowdeck.platforms.linux import sensors


class PowerTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(sensors, "HWMON", root))
        self.enterContext(patch.object(sensors, "POWERCAP", root))
        self.clock = self.enterContext(patch.object(sensors.time, "clock_gettime"))
        self.cpu = root / "hwmon7"
        self.cpu.mkdir()
        (self.cpu / "name").write_text("zenergy\n")
        (self.cpu / "energy1_label").write_text("Ecore000")
        (self.cpu / "energy1_input").write_text("100")
        (self.cpu / "energy9_label").write_text("Esocket0\n")
        self.counter = self.cpu / "energy9_input"
        self.gpu = root / "hwmon3"
        (self.gpu / "device").mkdir(parents=True)
        (self.gpu / "name").write_text("amdgpu")
        self.monitor = sensors.Monitor()

    def watts(self, seconds, energy):
        self.clock.return_value = seconds
        self.counter.write_text(str(energy))
        return self.monitor.sample().cpu_watts

    def test_socket_energy_uses_actual_interval(self):
        self.assertIsNone(self.watts(1, 100_000_000))
        self.assertEqual(self.watts(2.5, 151_000_000), 34)
        self.assertEqual(self.watts(3.5, 151_000_000), 0)

    def test_reset_sleep_and_missing_counter(self):
        self.assertIsNone(self.watts(0, 100_000_000))
        self.assertIsNone(self.watts(1, 1_000_000))
        self.assertIsNone(self.watts(301, 500_000_000))
        self.assertEqual(self.watts(302, 542_000_000), 42)
        self.assertIsNone(self.watts(303, "unavailable"))
        self.assertIsNone(self.watts(304, 640_000_000))

    def test_rapl_fallback_never_combines_two_counters(self):
        zone = self.cpu.parent / "intel-rapl:0"
        zone.mkdir()
        (zone / "name").write_text("package-0")
        self.assertIsNone(self.watts(1, 1_000_000))
        (zone / "energy_uj").write_text("90000000")
        self.assertIsNone(self.watts(2, ""))
        (zone / "energy_uj").write_text("145000000")
        self.assertEqual(self.watts(3, ""), 55)

    def test_gpu_microwatts_and_missing_readings(self):
        (self.gpu / "power1_cap").write_text("350000000")
        (self.gpu / "device/gpu_busy_percent").write_text("76")
        (self.gpu / "temp1_input").write_text("65000")
        sample = self.monitor.sample()
        self.assertEqual((sample.gpu, sample.gpu_temp, sample.gpu_watts), (76, 65, None))
        (self.gpu / "power1_input").write_text("122800000")
        self.assertEqual(self.monitor.sample().gpu_watts, 123)
        (self.gpu / "power1_average").write_text("0")
        self.assertEqual(self.monitor.sample().gpu_watts, 0)
