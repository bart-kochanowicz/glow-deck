"""Implementacja dla Fedory i Bazzite."""
import os
from pathlib import Path

from glowdeck.platforms.base import DISPLAY, LIGHTING, Platform
from glowdeck.platforms.linux import devices

PREFIXES = {LIGHTING: "MSI Mystic", DISPLAY: "Turing"}


class LinuxPlatform(Platform):
    access_hint = "Brak dostępu · ./glow_deck.py devices"

    def config_dir(self):
        return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")

    def board_name(self):
        return devices.attribute(Path("/sys/class/dmi/id"), "board_name")

    def node(self, kind):
        prefix = PREFIXES[kind]
        for name, path in devices.find_devices():
            if name.startswith(prefix):
                return path
        raise OSError(f"Nie wykryto urządzenia {prefix}")

    def probe(self, kind):
        path = self.node(kind)
        return str(path), os.access(path, os.R_OK | os.W_OK)

    def open_lighting(self):
        from glowdeck.platforms.linux.io import HidRaw
        return HidRaw(self.node(LIGHTING))

    def open_display(self):
        from glowdeck.platforms.linux.io import SerialTTY
        return SerialTTY(self.node(DISPLAY))

    def memory(self):
        from glowdeck.platforms.linux import smbus
        return smbus.memory()

    def sensors(self):
        from glowdeck.platforms.linux.sensors import Monitor
        return Monitor()

    def audio(self):
        from glowdeck.platforms.linux.audio import SystemAudio
        return SystemAudio()

    def udp_ports(self):
        from glowdeck.platforms.linux import sensors
        return sensors.udp_ports()

    def sleep_events(self, callback):
        from glowdeck.platforms.linux.sleep import LogindEvents
        return LogindEvents(callback)

    def tray(self, window):
        from glowdeck.platforms.linux.tray import Tray
        return Tray(window)

    def add_commands(self, commands):
        from glowdeck.platforms.linux.commands import register
        register(commands)

    def check_user(self):
        if os.geteuid() == 0:
            raise RuntimeError("Uruchom jako użytkownik sesji graficznej, bez sudo")
