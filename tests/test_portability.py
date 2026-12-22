"""Pilnuje, żeby wspólny kod nie zaczął zależeć od Linuksa."""
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from glowdeck import platforms

SRC = Path(__file__).resolve().parents[1] / "src"
CHECK = """
# Load libraries before pretending to be Windows, they branch on sys.platform.
import argparse, concurrent.futures, subprocess, sys, tempfile
from PIL import Image, ImageChops, ImageDraw, ImageFont
for name in ("fcntl", "termios", "tty", "pwd", "grp", "gi"):
    sys.modules[name] = None
sys.platform = "win32"
from pathlib import Path
from glowdeck import cli, dashboard, effects, lighting, platforms, power, profiles
from glowdeck.drivers import ene, msi, turing
from glowdeck.platforms.base import Sample

platform = platforms.current()
assert type(platform).__name__ == "WindowsPlatform"
store = profiles.Profiles()
assert store.path == Path(sys.argv[1]) / "glow-deck/profiles.json", store.path
store.save("Zażółć", profiles.Profile(header="Gęślą"))
assert profiles.Profiles().current.header == "Gęślą"
dashboard.frame(Sample(1, None, None, None, 4, 8), "#00FFCC")
assert not [name for name in sys.modules if name.startswith("glowdeck.platforms.linux")]
"""


class PortabilityTests(unittest.TestCase):
    def test_open_udp_ports(self):
        for family, address in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
            with socket.socket(family, socket.SOCK_DGRAM) as opened:
                opened.bind((address, 0))
                port = opened.getsockname()[1]
                self.assertIn(port, platforms.current().udp_ports())
            self.assertNotIn(port, platforms.current().udp_ports())

    def test_core_runs_on_windows_backend(self):
        with tempfile.TemporaryDirectory() as temp:
            env = dict(os.environ, PYTHONPATH=str(SRC), APPDATA=temp, PYTHONUTF8="1")
            result = subprocess.run([sys.executable, "-c", CHECK, temp], env=env,
                                    capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stderr)
