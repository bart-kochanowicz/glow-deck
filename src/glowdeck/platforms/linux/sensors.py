"""Odczyt procfs, hwmon i DRM."""
import time
from pathlib import Path

from glowdeck.platforms.base import Sample

HWMON = Path("/sys/class/hwmon")
POWERCAP = Path("/sys/class/powercap")


def cpu_times():
    with open("/proc/stat") as f:
        fields = list(map(int, f.readline().split()[1:9]))
    return sum(fields), fields[3] + fields[4]


def read(path):
    try:
        return path.read_text().strip()
    except OSError:
        return ""


def number(path):
    try:
        return int(read(path))
    except ValueError:
        return None


def udp_ports():
    ports = set()
    for name in ("udp", "udp6"):
        for line in read(Path("/proc/net", name)).splitlines()[1:]:
            ports.add(int(line.split()[1].rpartition(":")[2], 16))
    return ports


def package_energy(zenergy):
    """Return the source and µJ for the whole socket, excluding per-core counters."""
    if zenergy:
        for label in zenergy.glob("energy*_label"):
            if read(label) == "Esocket0":
                path = label.with_name(label.name.removesuffix("label") + "input")
                energy = number(path)
                if energy is not None:
                    return path, energy
    for zone in POWERCAP.glob("intel-rapl:*"):
        if read(zone / "name") == "package-0":
            path = zone / "energy_uj"
            return path, number(path)
    return None, None


def gpu_power(path):
    for field in ("power1_average", "power1_input"):
        value = number(path / field)
        if value is not None and value >= 0:
            return round(value / 1_000_000)
    return None


class Monitor:
    def __init__(self):
        self.previous = cpu_times()
        self.previous_energy = None

    def cpu_power(self, zenergy):
        path, energy = package_energy(zenergy)
        previous = self.previous_energy
        # CLOCK_BOOTTIME includes suspend. Discard gaps, counter resets and wraps.
        now = time.clock_gettime(time.CLOCK_BOOTTIME)
        if energy is None or energy < 0:
            self.previous_energy = None
            return None
        self.previous_energy = path, energy, now
        if previous is None:
            return None
        source, start, timestamp = previous
        seconds = now - timestamp
        if path == source and 0 < seconds <= 5 and energy >= start:
            return round((energy - start) / 1_000_000 / seconds)
        return None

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
        devices = {read(path / "name"): path for path in HWMON.glob("hwmon*")}

        def temperature(name):
            if name in devices:
                value = number(devices[name] / "temp1_input")
                if value is not None:
                    return round(value / 1000)
            return None

        cpu_temp = temperature("k10temp")
        if cpu_temp is None:
            cpu_temp = temperature("coretemp")
        gpu_watts = None
        if "amdgpu" in devices:
            card = devices["amdgpu"]
            gpu = number(card / "device/gpu_busy_percent")
            gpu_watts = gpu_power(card)
        else:
            busy = Path("/sys/class/drm").glob("card*/device/gpu_busy_percent")
            gpu = next((number(path) for path in busy), None)
        return Sample(cpu, cpu_temp, gpu, temperature("amdgpu"), used / 1048576, ram["MemTotal"] / 1048576,
                      self.cpu_power(devices.get("zenergy")), gpu_watts)
