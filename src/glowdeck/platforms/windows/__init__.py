"""Szkielet portu na Windows. Lista prac jest w docs/port-windows.md."""
import os
from contextlib import contextmanager
from pathlib import Path

from glowdeck.platforms.base import NotSupported, Platform


def missing(feature):
    return NotSupported(f"{feature} — brak obsługi w Windows. Zobacz docs/port-windows.md")


class WindowsPlatform(Platform):
    def config_dir(self):
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming")

    def board_name(self):
        raise missing("Rozpoznanie płyty głównej")

    def probe(self, kind):
        raise missing("Wykrywanie urządzeń")

    def open_lighting(self):
        raise missing("Podświetlenie MSI")

    def open_display(self):
        raise missing("Ekran USB")

    @contextmanager
    def memory_devices(self):
        raise missing("Podświetlenie RAM")
        yield  # pragma: no cover

    def sensors(self):
        raise missing("Czujniki")

    def audio(self):
        raise missing("Efekt Muzyka")

    def sleep_events(self, callback):
        raise missing("Obsługa uśpienia")

    def tray(self, window):
        raise missing("Zasobnik systemowy")
