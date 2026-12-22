import ctypes
import math
import time
import unittest
import winreg
from array import array
from unittest.mock import Mock, patch

from glowdeck import platforms
from glowdeck.platforms.base import DISPLAY, LIGHTING
from glowdeck.platforms.windows import audio, commands, devices, gpu, io, lhm, sensors


class DeviceTests(unittest.TestCase):
    def test_lists_interfaces_and_processes(self):
        self.assertIsInstance(devices.interfaces(devices.HID_INTERFACE), list)
        self.assertEqual(devices.interfaces("00000000-0000-0000-0000-000000000001"), [])
        self.assertTrue(any("python" in name.lower() for name in devices.processes()))
        self.assertIsInstance(platforms.current().board_name(), str)

    def test_finds_only_supported_devices(self):
        hid = [r"\\?\hid#vid_1462&pid_7d75#7&2a&0&0000#{4d1e55b2}",
               r"\\?\hid#vid_1462&pid_0001#7&1#{4d1e55b2}"]
        port = [r"\\?\USB#VID_1A86&PID_5722#USB35INCHIPSV2#{86e0d1e0}"]
        platform = platforms.current()
        with patch.object(devices, "interfaces", return_value=hid[::-1]):
            self.assertEqual(platform.probe(LIGHTING), (hid[0], True))
        with patch.object(devices, "interfaces", return_value=port), \
                patch.object(devices, "value", return_value="COM7"):
            self.assertEqual(platform.probe(DISPLAY), ("COM7", True))
        with patch.object(devices, "interfaces", return_value=[port[0].replace("INCH", "")]):
            for kind in (LIGHTING, DISPLAY):
                with self.assertRaisesRegex(OSError, "Nie wykryto"):
                    platform.probe(kind)

    def test_refuses_to_share_devices_with_other_programs(self):
        running = ["Explorer.EXE", "LEDKeeper2.exe", "OpenRGB.exe"]
        with patch.object(devices, "processes", return_value=running), \
                self.assertRaisesRegex(OSError, "MSI Mystic Light, OpenRGB"):
            io.SerialPort("COM250")

    def test_msi_center_without_its_services(self):
        with patch.object(devices, "processes", return_value=["DCv2.exe"]), \
                patch.object(devices, "lighting_path", return_value="HID"), \
                patch.object(devices, "display_port", return_value="COM7"), \
                patch.object(lhm, "read", side_effect=OSError), \
                patch.object(commands.ram, "report", return_value=True), \
                patch("builtins.print") as output:
            with self.assertRaisesRegex(OSError, "MSI Center"):
                devices.require_free(devices.BUS_RIVALS)
            self.assertEqual(commands.doctor(), 1)
            self.assertTrue(any("MSI Center" in call.args[0] for call in output.call_args_list))
            devices.processes.return_value = ["explorer.exe"]
            self.assertEqual(commands.doctor(), 0)

    def test_missing_port(self):
        with self.assertRaises(FileNotFoundError):
            io.SerialPort("COM250")

    def test_structures_match_windows_headers(self):
        self.assertEqual(ctypes.sizeof(io.HidCaps), 64)
        self.assertEqual(ctypes.sizeof(io.DCB), 28)
        self.assertEqual(ctypes.sizeof(gpu.Performance), 64)
        self.assertEqual(ctypes.sizeof(gpu.Query), 24)
        self.assertEqual(ctypes.sizeof(devices.ProcessEntry), 568)
        self.assertEqual(audio.WaveFormat.subformat.offset, 24)

    def test_feature_reports_use_the_longest_length(self):
        device = io.HidDevice.__new__(io.HidDevice)
        device.handle, device.length = 1, 761

        def fill(handle, buffer, size):
            self.assertEqual((buffer[0], size), (0x52, 761))
            buffer[1] = 7
            return True

        with patch.object(io, "hid") as hid:
            hid.HidD_GetFeature.side_effect = fill
            report = device.get_feature(0x52, 185)
            self.assertEqual((len(report), report[:2]), (185, b"\x52\x07"))
            device.send_feature(report)
            sent = hid.HidD_SetFeature.call_args.args
            self.assertEqual((sent[2], bytes(sent[1][:185])), (761, bytes(report)))

    def test_board_works_without_memory_modules(self):
        # Never the real helper, which works on a computer with RAM lighting turned on.
        with patch.object(commands.ram, "enabled", return_value=False), \
                patch.object(commands.ram, "Client", side_effect=AssertionError), \
                platforms.current().memory() as modules:
            self.assertEqual(len(modules), 0)


class SensorTests(unittest.TestCase):
    def test_processor_and_memory(self):
        monitor = platforms.current().sensors()
        time.sleep(0.3)
        sample = monitor.sample()
        self.assertTrue(0 <= sample.cpu <= 100, sample)
        self.assertTrue(0 < sample.ram_used < sample.ram_total, sample)

    def test_graphics_card(self):
        card = gpu.Card()
        time.sleep(0.2)
        for value in (card.load(), card.temperature()):
            self.assertTrue(value is None or 0 <= value <= 150, value)

    def test_skips_a_virtual_display(self):
        # A virtual display comes first and reports the memory of the real card.
        cards = {0x111DA8: (0x342, 24), 0xE3D7: (0x230B, 24), 0x128A9: (0x105, 0)}

        def enumerate_cards(reference):
            adapters = reference._obj
            adapters.count = len(cards)
            if adapters.items:
                for number, low in enumerate(cards):
                    adapters.items[number].handle = number + 1
                    adapters.items[number].luid.low = low
            return 0

        def query(adapter, kind, result):
            flags, memory = cards[adapter.luid.low]
            if kind == gpu.ADAPTER_TYPE:
                result.value = flags
            else:
                result.dedicated = memory
            return True

        with patch.object(gpu, "gdi32") as gdi32, patch.object(gpu, "query", side_effect=query):
            gdi32.D3DKMTEnumAdapters2.side_effect = enumerate_cards
            self.assertEqual(gpu.main_card().luid.low, 0xE3D7)
            self.assertEqual(gdi32.D3DKMTCloseAdapter.call_count, 2)

    def test_busiest_engine_of_the_right_card(self):
        def name(pid, card, engine):
            return f"pid_{pid}_luid_0x00000000_0x0000{card}_phys_0_eng_{engine}_engtype_3D"
        values = [(name(1, "C1A0", 0), 30.0), (name(2, "C1A0", 0), 25.4), (name(1, "C1A0", 3), 40.0),
                  (name(9, "BEEF", 0), 99.0), ("other", 99.0)]
        self.assertEqual(gpu.busiest_engine(values, (0, 0xC1A0)), 55)
        self.assertIsNone(gpu.busiest_engine(values, (0, 1)))

    def test_windows_fills_gaps_without_hardware_monitor(self):
        for source, expected in ((Mock(side_effect=ConnectionRefusedError), (None, 12, 50, None, None)),
                                 (Mock(return_value=lhm.Reading(60, 3, 45, 30, 40)), (60, 3, 45, 30, 40))):
            card = Mock()
            card.return_value.load.return_value = 12
            card.return_value.temperature.return_value = 50
            watcher = sensors.Watcher(source, card)
            deadline = time.monotonic() + 5
            while watcher.reading == lhm.Reading() and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertEqual(tuple(watcher.reading), expected)


class AudioTests(unittest.TestCase):
    def test_converts_mix_formats(self):
        for kind, bits, code, scale in ((audio.FLOAT, 32, "f", 1), (audio.PCM, 16, "h", 32767),
                                        (audio.PCM, 32, "i", 2**31 - 1)):
            for rate in (44100, 48000, 96000):
                converter = audio.Resampler(kind, 2, rate, bits)
                wave = [0.5 * math.sin(math.tau * 60 * i / rate) * scale for i in range(rate // 5)]
                sound = array(code, (v if code == "f" else int(v) for v in wave for _ in range(2))).tobytes()
                frame = 2 * bits // 8
                middle = len(sound) // 3 // frame * frame
                result = array("h", converter.convert(sound[:middle]) + converter.convert(sound[middle:]))
                self.assertAlmostEqual(len(result), 1600, delta=2)
                self.assertAlmostEqual(max(result), 16384, delta=300)
                self.assertAlmostEqual(result[33], 16384, delta=700)  # the top of a 60 Hz wave

    def test_rejects_unknown_format(self):
        with self.assertRaises(OSError):
            audio.Resampler(audio.PCM, 2, 48000, 24)

    def test_opens_default_output_or_reports_none(self):
        try:
            sound = platforms.current().audio()
        except OSError:
            self.skipTest("Brak karty dźwiękowej")
        try:
            self.assertEqual(len(sound.read()) % 2, 0)
        finally:
            sound.close()


class AutostartTests(unittest.TestCase):
    def test_registry_entry(self):
        key = r"Software\GlowDeckTest"
        self.addCleanup(winreg.DeleteKey, winreg.HKEY_CURRENT_USER, key)
        with patch.object(commands, "RUN_KEY", key), patch("builtins.print"):
            commands.autostart(True)
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
                command = winreg.QueryValueEx(handle, "Glow Deck")[0]
            self.assertTrue(command.endswith("run --autostart"), command)
            self.assertIn("pythonw.exe", command)
            self.assertNotIn("/", command)
            commands.autostart(False)
            commands.autostart(False)
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
                self.assertEqual(winreg.QueryInfoKey(handle)[1], 0)
