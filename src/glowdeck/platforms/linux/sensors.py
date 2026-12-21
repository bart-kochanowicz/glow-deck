"""Odczyt procfs, hwmon i DRM."""
from pathlib import Path

from glowdeck.platforms.base import Sample


def cpu_times():
    with open("/proc/stat") as f:
        fields = list(map(int, f.readline().split()[1:9]))
    return sum(fields), fields[3] + fields[4]


def number(path):
    try:
        return int(path.read_text())
    except (OSError, ValueError):
        return None


class Monitor:
    def __init__(self):
        self.previous = cpu_times()

    def sample(self):
        total, idle = cpu_times()
        elapsed = total - self.previous[0]
        cpu = round(100 * (1 - (idle - self.previous[1]) / elapsed)) if elapsed else None
        self.previous = total, idle
        ram = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, value = line.split(":", 1)
            ram[key] = int(value.split()[0])
        used = ram["MemTotal"] - ram["MemAvailable"]
        temps = {}
        for path in Path("/sys/class/hwmon").glob("hwmon*"):
            try:
                name = (path / "name").read_text().strip()
            except OSError:
                continue
            value = number(path / "temp1_input")
            if value is not None:
                temps[name] = round(value / 1000)
        gpu = next((number(p) for p in Path("/sys/class/drm").glob("card*/device/gpu_busy_percent")), None)
        return Sample(cpu, temps.get("k10temp", temps.get("coretemp")), gpu, temps.get("amdgpu"),
                      used / 1048576, ram["MemTotal"] / 1048576)
