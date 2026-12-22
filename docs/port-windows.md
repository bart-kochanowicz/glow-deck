# Port na Windows

Glow Deck nie działa jeszcze na Windows. Gotowy jest podział kodu: sterowniki
urządzeń, profile, efekty i obraz LCD nie zależą od Linuksa, a CI uruchamia ich
testy na Windows. `WindowsPlatform` podaje katalog ustawień w `%APPDATA%`.
Pozostałe metody zgłaszają `NotSupported`, więc `run` kończy się komunikatem.

## Do zrobienia

Uzupełnij metody w `src/glowdeck/platforms/windows/`. Kontrakt opisuje
[base.py](../src/glowdeck/platforms/base.py). Propozycje w tabeli nie były
jeszcze sprawdzone na sprzęcie.

| Metoda | Linux | Propozycja dla Windows |
| --- | --- | --- |
| `sensors` | procfs, hwmon, DRM | `GetSystemTimes` i `GlobalMemoryStatusEx`; temperatury i GPU np. z LibreHardwareMonitor |
| `audio` | PipeWire, `pw-record` | WASAPI loopback |
| `sleep_events` | logind | `WM_POWERBROADCAST` |
| `tray` | StatusNotifierItem | `Shell_NotifyIcon` |
| `board_name` | DMI z sysfs | WMI `Win32_BaseBoard.Product` |
| `open_display`, `probe` | ttyACM | port COM wykryty po `1a86:5722` i numerze `USB35INCHIPSV2`, np. pyserial |
| `open_lighting` | hidraw | `HidD_GetFeature` i `HidD_SetFeature` dla `1462:7d75` |
| `memory_devices` | libi2c | wymaga sterownika jądra z dostępem do SMBus |
| `add_commands` | install, autostart, doctor | autostart i instalator |

Zacznij od `sensors`, `sleep_events` i `tray`. Bez nich nie otworzy się okno.
Potem dodaj ekran USB i płytę MSI. RAM zostaw na koniec, bo dostęp do SMBus
jest w Windows najtrudniejszy. Do tego czasu `memory_devices` może zwracać
pustą listę, a płyta będzie działać bez modułów.

## Decyzje do podjęcia

- **Okno.** Panel używa GTK 4 przez PyGObject. Na Windows wymaga to MSYS2 albo
  dołączenia bibliotek GTK do instalatora. Alternatywą jest osobny interfejs
  korzystający z tego samego rdzenia.
- **Wyłączność urządzeń.** W Linuksie Glow Deck odmawia pracy, gdy działa
  SignalRGB lub OpenRGB. Port powinien robić to samo.
