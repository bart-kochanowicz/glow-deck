"""Implementacja dla Windows 10 i 11. Stan prac jest w docs/port-windows.md."""
import os
from pathlib import Path

from glowdeck.platforms.base import DISPLAY, Platform


class WindowsPlatform(Platform):
    access_hint = "Urządzenie jest zajęte przez inny program"
    unique_app = False  # GTK would need a D-Bus server, show_running does the same

    @property
    def lighting_zones(self):
        from glowdeck.platforms.windows import ram
        return "JRGB + JARGB + RAM" if ram.enabled() else "JRGB + JARGB"

    def config_dir(self):
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming")

    def board_name(self):
        from glowdeck.platforms.windows import devices
        return devices.board_name()

    def probe(self, kind):
        from glowdeck.platforms.windows import devices
        if kind == DISPLAY:
            return devices.display_port(), True
        return devices.lighting_path(), True

    def open_lighting(self):
        from glowdeck.platforms.windows import devices, io
        return io.HidDevice(devices.lighting_path())

    def open_display(self):
        from glowdeck.platforms.windows import devices, io
        return io.SerialPort(devices.display_port())

    def memory(self):
        from glowdeck.platforms.windows import ram
        return ram.connection()

    def sensors(self):
        from glowdeck.platforms.windows.sensors import Monitor
        return Monitor()

    def audio(self):
        from glowdeck.platforms.windows.audio import SystemAudio
        return SystemAudio()

    def udp_ports(self):
        from glowdeck.platforms.windows import sensors
        return sensors.udp_ports()

    def sleep_events(self, callback):
        from glowdeck.platforms.windows.sleep import PowerEvents
        return PowerEvents(callback)

    def tray(self, window):
        from glowdeck.platforms.windows.tray import Tray
        return Tray(window)

    def work_area(self, display):
        from glowdeck.platforms.windows.tray import work_area
        return work_area(display.get_monitors().get_item(0).get_geometry().width)

    def show_running(self):
        from glowdeck.platforms.windows.tray import show_running
        return show_running()

    def add_commands(self, commands):
        from glowdeck.platforms.windows.commands import register
        register(commands)
