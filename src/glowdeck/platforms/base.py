"""Kontrakt między wspólnym kodem a systemem operacyjnym.

Błędy dostępu i braku urządzeń zgłaszaj jako OSError. Panel i praca w tle
pokazują je użytkownikowi i ponawiają próbę po wybudzeniu.
"""
from abc import ABC, abstractmethod
from typing import NamedTuple, Protocol

LIGHTING = "lighting"  # MSI Mystic Light, HID
DISPLAY = "display"    # Turing 3,5", port szeregowy USB


class Sample(NamedTuple):
    """Jeden odczyt czujników. None oznacza niedostępny pomiar."""
    cpu: int | None        # %
    cpu_temp: int | None   # °C
    gpu: int | None        # %
    gpu_temp: int | None   # °C
    ram_used: float        # GiB
    ram_total: float       # GiB
    cpu_watts: int | None = None
    gpu_watts: int | None = None


class HidDevice(Protocol):
    def get_feature(self, report_id: int, size: int) -> bytearray: ...
    def send_feature(self, report: bytes) -> None: ...
    def close(self) -> None: ...


class SerialPort(Protocol):
    def write(self, data: bytes) -> None:
        """Wyślij całość lub zgłoś OSError. Zapis musi mieć limit czasu."""
    def drain(self) -> None:
        """Poczekaj, aż system odda dane do urządzenia."""
    def close(self) -> None: ...


class SMBusDevice(Protocol):
    """Jeden kontroler ENE pod ustalonym adresem."""
    def read_byte(self, command: int) -> int: ...
    def write_byte(self, command: int, value: int) -> None: ...
    def write_word(self, command: int, value: int) -> None: ...
    def write_block(self, command: int, data: bytes) -> None: ...


class SensorMonitor(Protocol):
    def sample(self) -> Sample: ...


class AudioCapture(Protocol):
    """Dźwięk odtwarzany w systemie: mono, 16 bitów ze znakiem, 8 kHz. Nigdy mikrofon."""
    def read(self) -> bytes:
        """Oddaj bez czekania dane od poprzedniego odczytu. W ciszy mogą być puste."""
    def close(self) -> None: ...


class SleepEvents(Protocol):
    """Wywołuje callback(True) przed snem i callback(False) po wybudzeniu."""
    def hold(self) -> None:
        """Poproś system o czas na wygaszenie urządzeń przed kolejnym snem."""
    def take(self):
        """Oddaj funkcję, która po wygaszeniu pozwoli systemowi zasnąć."""
    def close(self) -> None: ...


class TrayIcon(Protocol):
    ready: bool
    def fallback(self) -> bool: ...
    def close(self) -> None: ...


class Platform(ABC):
    access_hint = "Brak dostępu do urządzenia"
    lighting_zones = "JRGB + JARGB + RAM"
    unique_app = True  # GTK itself keeps one copy of the panel running

    @abstractmethod
    def config_dir(self):
        """Katalog ustawień użytkownika (pathlib.Path)."""

    @abstractmethod
    def board_name(self) -> str:
        """Model płyty głównej z DMI/SMBIOS."""

    @abstractmethod
    def probe(self, kind: str) -> tuple[str, bool]:
        """Nazwa węzła urządzenia i informacja o dostępie, bez otwierania."""

    @abstractmethod
    def open_lighting(self) -> HidDevice:
        """Otwórz kontroler MSI na wyłączność."""

    @abstractmethod
    def open_display(self) -> SerialPort:
        """Otwórz port ekranu na wyłączność, w trybie surowym."""

    @abstractmethod
    def memory(self):
        """Menedżer kontekstu z ene.Modules albo obiektem o tych samych metodach.

        Nie skanuj magistrali. Używaj tylko modułów o rozpoznanym modelu
        i adresów dopuszczonych przez ene.check_address.
        """

    @abstractmethod
    def sensors(self) -> SensorMonitor: ...

    @abstractmethod
    def audio(self) -> AudioCapture: ...

    @abstractmethod
    def udp_ports(self) -> set[int]:
        """Lokalne porty UDP otwarte teraz przez dowolny program."""

    @abstractmethod
    def sleep_events(self, callback) -> SleepEvents: ...

    @abstractmethod
    def tray(self, window) -> TrayIcon: ...

    def work_area(self, display) -> tuple[int, int] | None:
        """Miejsce na okno bez paska zadań, w pikselach GTK. None, gdy pilnuje tego system."""
        return None

    def show_running(self) -> bool:
        """Pokaż okno działającej już kopii, jeśli unique_app jest wyłączone."""
        return False

    def add_commands(self, commands):  # noqa: B027
        """Dodaj polecenia systemowe do argparse, z handler=funkcja(args)."""

    def check_user(self):  # noqa: B027
        """Zgłoś RuntimeError, jeśli tego konta nie wolno użyć."""
