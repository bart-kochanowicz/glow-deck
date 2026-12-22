"""Odczyt LibreHardwareMonitor przez jego lokalny serwer WWW.

Temperatura i moc procesora wymagają w Windows sterownika jądra. Zamiast
dołączać własny, Glow Deck korzysta z tego programu, jeśli działa.
"""
import json
import re
import urllib.request
from typing import NamedTuple

URL = "http://127.0.0.1:8085/data.json"
CPU_TEMPERATURE = ("Core (Tctl/Tdie)", "CPU Package", "Core (Tctl)", "Core (Tdie)", "Core Max")
CPU_POWER = ("Package", "CPU Package")
GPU_POWER = ("GPU Package", "GPU PPT", "GPU Core")


class Reading(NamedTuple):
    cpu_temp: int | None = None
    gpu: int | None = None
    gpu_temp: int | None = None
    cpu_watts: int | None = None
    gpu_watts: int | None = None


def number(node):
    raw = node.get("RawValue")
    if isinstance(raw, (int, float)):
        return float(raw)
    # Older versions send only text in the system language, such as "45,0 °C".
    match = re.match(r"\s*(-?\d+(?:[.,]\d+)?)", str(node.get("Value", "")))
    return float(match[1].replace(",", ".")) if match else None


def sensors(node, found=None):
    """Collect values as {hardware: {(type, name): value}}."""
    found = {} if found is None else found
    identifier = str(node.get("SensorId", ""))
    if identifier.count("/") >= 4:
        hardware = "/".join(identifier.split("/")[:3])
        value = number(node)
        if value is not None:
            found.setdefault(hardware, {}).setdefault((node.get("Type"), node.get("Text")), value)
    for child in node.get("Children", ()):
        sensors(child, found)
    return found


def first(values, kind, names):
    # Zero means that the chip is not read, usually because of missing rights.
    return next((round(values[kind, name]) for name in names if values.get((kind, name))), None)


def parse(tree):
    found = sensors(tree)
    cpu = next((values for name, values in found.items() if re.match(r"/(amd|intel)cpu/", name)), {})
    cards = [values for name, values in found.items() if name.startswith("/gpu-")]
    # Prefer the graphics card over the graphics built into the processor.
    card = max(cards, key=lambda values: max((value for (_, name), value in values.items()
                                              if name == "GPU Memory Total"), default=0), default={})
    load = card.get(("Load", "GPU Core"))
    return Reading(first(cpu, "Temperature", CPU_TEMPERATURE), None if load is None else round(load),
                   first(card, "Temperature", ("GPU Core",)), first(cpu, "Power", CPU_POWER),
                   first(card, "Power", GPU_POWER))


def read(url=URL):
    # Skip the system proxy, the server is on this computer.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(url, timeout=2) as response:
        return parse(json.load(response))
