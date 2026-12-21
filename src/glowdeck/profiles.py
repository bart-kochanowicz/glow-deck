"""Profile wspólne dla panelu i pracy w tle. Nazwy nigdy nie trafiają do ścieżek."""
import json
import os
import re
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from glowdeck import platforms

DEFAULT = "Turkus"
DEFAULT_HEADER = "GLOW  /  DECK"
HEADER_LIMIT = 32
SPECTRUM = 4
DEFAULT_CYCLE = 24
MIN_CYCLE, MAX_CYCLE = 4, 120
MODES = (0, 1, 2, SPECTRUM)


def led_setting(color, brightness, mode):
    # Automatic color cycling needs a level independent of the LCD accent hue.
    if mode == SPECTRUM:
        if brightness == 0:
            return (0, 0, 0), 0
        return (round(255 * brightness / 100),) * 3, mode
    return tuple(round(v * brightness / 100) for v in bytes.fromhex(color[1:])), mode


LAYOUTS = {"gauges": "Wskaźniki", "bars": "Paski", "clock": "Zegar"}


@dataclass(frozen=True)
class Profile:
    color: str = "#00FFCC"
    brightness: int = 75
    mode: int = 1
    layout: str = "gauges"
    accent: str | None = None
    lcd: int = 80
    reverse: bool = False
    cycle_seconds: int = DEFAULT_CYCLE
    header: str = DEFAULT_HEADER

    def __post_init__(self):
        if not (type(self.mode) is int and self.mode in MODES
                and isinstance(self.header, str) and len(self.header) <= HEADER_LIMIT
                and self.header.isprintable()
                and type(self.cycle_seconds) is int and MIN_CYCLE <= self.cycle_seconds <= MAX_CYCLE
                and type(self.brightness) is int and 0 <= self.brightness <= 100
                and type(self.lcd) is int and 1 <= self.lcd <= 100
                and type(self.reverse) is bool and self.layout in LAYOUTS
                and re.fullmatch(r"#[\da-fA-F]{6}", self.color, re.ASCII)
                and (self.accent is None or re.fullmatch(r"#[\da-fA-F]{6}", self.accent, re.ASCII))):
            raise ValueError("Nieprawidłowe ustawienia profilu")

    @property
    def rgb(self):
        return led_setting(self.color, self.brightness, self.mode)

    @property
    def synced(self):
        return self.mode == SPECTRUM and self.accent is None and self.brightness > 0

    def display_color(self, current):
        if self.synced and current:
            return current
        return self.accent or self.color


def default_path():
    return platforms.current().config_dir() / "glow-deck/profiles.json"


def valid_name(name):
    return isinstance(name, str) and 1 <= len(name) <= 32 and name.isprintable() and name == name.strip()


class Profiles:
    def __init__(self, path=None):
        self.path = path = path or default_path()
        self.items = {DEFAULT: Profile()}
        self.active = DEFAULT
        self.error = None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            custom = {k: Profile(**v) for k, v in data["profiles"].items()}
            if any(not valid_name(k) or k.casefold() == DEFAULT.casefold() for k in custom):
                raise ValueError("Nieprawidłowa nazwa")
            if data["active"] not in (DEFAULT, *custom):
                raise ValueError("Brak aktywnego profilu")
            self.items.update(custom)
            self.active = data["active"]
        except FileNotFoundError:
            pass
        except (ValueError, KeyError, TypeError, AttributeError, OSError):
            self.error = f"Nie można odczytać {path}. Zapis zablokowany."

    @property
    def current(self):
        return self.items[self.active]

    def _commit(self, items, active):
        if self.error:
            raise ValueError(self.error)
        payload = {"active": active, "profiles": {k: asdict(v) for k, v in items.items() if k != DEFAULT}}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Windows cannot replace an open file, so close it before the swap.
        tmp = tempfile.NamedTemporaryFile(dir=self.path.parent, mode="w", encoding="utf-8", delete=False)
        try:
            with tmp:
                json.dump(payload, tmp, ensure_ascii=False, indent=2)
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(tmp.name, self.path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
        self.items, self.active = items, active

    def save(self, name, profile, *, replace=False):
        if not valid_name(name):
            raise ValueError("Wpisz nazwę profilu (1–32 znaki).")
        if replace:
            if name == DEFAULT or name not in self.items:
                raise ValueError("Wybierz własny profil.")
        elif any(k.casefold() == name.casefold() for k in self.items):
            raise ValueError("Profil o tej nazwie już istnieje.")
        self._commit({**self.items, name: profile}, name)

    def select(self, name):
        if name not in self.items:
            raise ValueError("Nieznany profil.")
        self._commit(self.items, name)

    def delete_active(self):
        if self.active == DEFAULT:
            raise ValueError("Nie można usunąć domyślnego profilu.")
        self._commit({k: v for k, v in self.items.items() if k != self.active}, DEFAULT)
