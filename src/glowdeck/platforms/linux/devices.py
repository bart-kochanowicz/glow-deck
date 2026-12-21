"""Diagnostyka bez otwierania portów ani zapisu do urządzeń."""

import os
import subprocess
from pathlib import Path

RULES = Path(__file__).parent / "data/72-glow-deck.rules"
SYSTEM_RULES = Path("/etc/udev/rules.d") / RULES.name


def attribute(directory, name):
    try:
        return (directory / name).read_text().strip()
    except FileNotFoundError:
        return ""


def find_devices(sysfs=Path("/sys"), dev=Path("/dev")):
    for pattern in ("class/hidraw/hidraw*", "class/tty/ttyACM*"):
        for entry in sysfs.glob(pattern):
            for parent in entry.resolve().parents:
                if not (parent / "idVendor").exists():
                    continue
                ids = attribute(parent, "idVendor"), attribute(parent, "idProduct")
                if entry.name.startswith("hidraw") and ids == ("1462", "7d75"):
                    yield "MSI Mystic Light", dev / entry.name
                    bus = attribute(parent, "busnum")
                    number = attribute(parent, "devnum")
                    if bus and number:
                        yield "MSI USB", dev / "bus/usb" / bus.zfill(3) / number.zfill(3)
                if (entry.name.startswith("ttyACM") and ids == ("1a86", "5722")
                        and attribute(parent, "serial") == "USB35INCHIPSV2"):
                    yield 'Turing LCD 3,5″', dev / entry.name
                break


def diagnose():
    devices = list(find_devices())
    if not devices:
        print("Nie wykryto MSI 7D75 ani Turing USB35INCHIPSV2.")
    blocked = False
    for name, node in devices:
        access = os.access(node, os.R_OK | os.W_OK)
        print(f"{name} ({node}) — {'dostęp OK' if access else 'brak dostępu'}")
        blocked |= not access
    if blocked:
        print("Aby nadać dostęp aktywnej sesji, użyj ./glow_deck.py devices")
    return bool(devices) and not blocked


def setup():
    subprocess.run(["udevadm", "verify", RULES], check=True)
    subprocess.run(["sudo", "install", "-m", "0644", RULES, SYSTEM_RULES], check=True)
    subprocess.run(["sudo", "udevadm", "control", "--reload-rules"], check=True)
    nodes = [node for _, node in find_devices()]
    if nodes:
        subprocess.run(["sudo", "udevadm", "trigger", "--action=change",
                        "--settle", *nodes], check=True)
    if not diagnose():
        print("Podłącz urządzenie ponownie i sprawdź wynik ./glow_deck.py doctor")
        return 1
    return 0
