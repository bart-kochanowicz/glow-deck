import contextlib
import hashlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import glowdeck
from glowdeck.platforms.linux import commands, devices
from glowdeck.platforms.linux import signalrgb_repo as repository

REAL_RUN = subprocess.run


class MetadataTests(unittest.TestCase):
    def test_only_stable_sha256_for_amd64(self):
        release = f"""Origin: SignalRGB
Suite: stable
SHA256:
 abc 10 main/binary-arm64/Packages
 def 20 {repository.INDEX}
"""
        self.assertEqual(repository.index_checksum(release), ("20", "def"))
        for bad in ("stable", "SHA256", "binary-amd64", "SignalRGB"):
            with self.subTest(field=bad), self.assertRaises(ValueError):
                repository.index_checksum(release.replace(bad, "wrong"))

    def test_select_signalrgb_amd64(self):
        package = """Package: signalrgb
Architecture: amd64
Version: 1.2-3
Filename: pool/stable/main/s/signalrgb/signalrgb_1.2-3_amd64.deb
Size: 123
SHA256: abc
"""
        other = package.replace("Architecture: amd64", "Architecture: arm64")
        selected = repository.package_info(other + "\n" + package)
        self.assertEqual(selected["Architecture"], "amd64")
        for bad in (other, package.replace("pool/stable/", "../"), package.replace("SHA256:", "MD5sum:")):
            with self.assertRaises(ValueError):
                repository.package_info(bad)

    def test_reject_modified_download(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "download"
            path.write_bytes(b"abc")
            digest = hashlib.sha256(b"abc").hexdigest()
            repository.check_file(path, 3, digest)
            for bad in (b"ab", b"abd"):
                path.write_bytes(bad)
                with self.assertRaises(ValueError):
                    repository.check_file(path, 3, digest)

    def test_wrong_key_stops_before_fetching_release(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(repository, "download") as download:
            with patch("subprocess.check_output", return_value="pub:\nfpr:::::::::bad:"), \
                    self.assertRaises(ValueError):
                repository.verify_release(Path(temp))
            download.assert_called_once()


class LocalTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_device_numbers_change_and_unrelated_serial_is_ignored(self):
        def add(kind, name, vendor, product, serial):
            usb = self.root / "devices" / name
            endpoint = usb / "interface" / kind / name
            endpoint.mkdir(parents=True)
            for key, value in (("idVendor", vendor), ("idProduct", product),
                               ("serial", serial), ("busnum", "1"), ("devnum", "9")):
                (usb / key).write_text(value + "\n")
            link = self.root / "class" / kind / name
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(endpoint)

        add("tty", "ttyACM0", "043e", "9a8a", "LG")
        add("tty", "ttyACM1", "1a86", "5722", "other")
        add("tty", "ttyACM6", "1a86", "5722", "USB35INCHIPSV2")
        add("hidraw", "hidraw4", "1462", "7d75", "")
        add("hidraw", "hidraw5", "046d", "c548", "")
        self.assertCountEqual(
            [str(node) for _, node in devices.find_devices(self.root)],
            ["/dev/ttyACM6", "/dev/hidraw4", "/dev/bus/usb/001/009"],
        )

    def test_compat_links_only_for_missing_library_names(self):
        for name in ("libbz2.so.1", "libtesseract.so.5", "libtesseract.so.5.5"):
            (self.root / name).touch()
        commands.link_libraries(self.root, self.root)
        self.assertTrue((self.root / "compat/libbz2.so.1.0").samefile(self.root / "libbz2.so.1"))
        self.assertFalse((self.root / "compat/libtesseract.so.5").exists())

    def test_device_setup_never_triggers_all_devices(self):
        with patch("subprocess.run") as run, patch.object(devices, "diagnose", return_value=True):
            with patch.object(devices, "find_devices", return_value=[]):
                devices.setup()
            self.assertFalse(any("trigger" in call.args[0] for call in run.call_args_list))
            node = Path("/dev/ttyACM6")
            with patch.object(devices, "find_devices", return_value=[("LCD", node)]):
                devices.setup()
            self.assertEqual(run.call_args.args[0],
                             ["sudo", "udevadm", "trigger", "--action=change", "--settle", node])

    def test_failed_upgrade_keeps_previous_installation(self):
        current = self.root / "current"
        current.mkdir()
        (current / "version").write_text("old")
        stage = self.root / "new"
        stage.mkdir()
        (stage / "version").write_text("new")
        desktop = self.root / "app.desktop"
        desktop.write_text("old")
        with patch.multiple(commands, CURRENT=current, DESKTOP=desktop):
            with self.assertRaises(FileNotFoundError):
                commands.activate(stage, self.root / "missing.desktop")
        self.assertEqual((current / "version").read_text(), "old")
        self.assertEqual(desktop.read_text(), "old")

    def test_autostart_replaces_flat_copy_and_runs_standalone(self):
        root = self.root / "glow-deck"
        old = root / "autostart/hardware.py"
        old.parent.mkdir(parents=True)
        old.write_text("old")
        entry = self.root / "config/autostart/glow-deck.desktop"
        menu = self.root / "applications/pl.glowdeck.Panel.desktop"
        with contextlib.redirect_stdout(io.StringIO()), \
                patch.multiple(commands, ROOT=root, CURRENT=root / "current", DESKTOP=menu,
                               AUTOSTART=entry, CONFIG=self.root / "config"), \
                patch("subprocess.run"):
            commands.autostart(True)
            commands.autostart(True)
            self.assertFalse(old.exists())
            self.assertIn(f'"{root}/autostart/run.py" run --autostart', entry.read_text())
            self.assertIn(f"Icon={root}/autostart/icon.svg", menu.read_text())
            self.assertIn("<svg", (old.parent / "icon.svg").read_text())
            for name in ("72-glow-deck.rules", "launch.sh"):
                self.assertTrue((old.parent / "glowdeck/platforms/linux/data" / name).is_file())
            result = REAL_RUN([sys.executable, old.parent / "run.py", "--version"], cwd="/",
                              capture_output=True, text=True, env={"PATH": os.environ["PATH"]})
            self.assertEqual(result.stdout.strip(), glowdeck.__version__, result.stderr)
            commands.autostart(False)
        self.assertFalse(entry.exists())
        self.assertFalse(menu.exists())
        self.assertFalse(old.parent.exists())
