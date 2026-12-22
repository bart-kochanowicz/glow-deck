# Architektura

Wspólny kod nie wywołuje systemu bezpośrednio. Pyta o urządzenia, czujniki
i zdarzenia obiekt `Platform`, wybierany w `platforms.current()`.

```
src/glowdeck/
  cli.py          polecenie run i polecenia dodane przez platformę
  panel.py        okno GTK 4
  background.py   praca bez okna (Gamescope)
  lighting.py     wspólne ustawienie płyty i RAM-u, wątek animacji
  effects.py      kolory efektów, własne sekwencje, wykrywanie basu
  power.py        wygaszanie przed snem i na czas streamu, przywracanie
  logo.py         logo okna, zasobnika i paska zadań
  dashboard.py    obraz 480 × 320 z pomiarami
  profiles.py     profile w JSON
  drivers/        protokoły urządzeń, bez wywołań systemowych
    msi.py        raport HID płyty MS-7D75
    ene.py        rejestry kontrolera RAM
    turing.py     polecenia i zmienione bloki ekranu Turing
  platforms/
    base.py       kontrakt Platform i transportów
    linux/        hidraw, ttyACM, SMBus, PipeWire, logind, zasobnik KDE, instalator
    windows/      HID, port COM, WASAPI, PawnIO, uśpienie, zasobnik, autostart
```

## Zasady

- `drivers/` zna bajty, a `platforms/` sposób ich wysłania. Nowe urządzenie
  dostaje moduł w `drivers/`, nowy system katalog w `platforms/`.
- Moduły systemowe importuj tylko w `platforms/linux` (`fcntl`, `termios`, D-Bus)
  i `platforms/windows` (`winreg`, `ctypes.WinDLL`).
  Pilnuje tego `tests/test_portability.py`. GTK i GLib są dozwolone w `panel.py`
  i `background.py`.
- Błędy urządzeń zgłaszaj jako `OSError`. Panel pokazuje ich treść.
- Zapis do urządzeń wykonuje jeden wątek aplikacji. Animowane efekty mają
  własny wątek, zatrzymywany przed zmianą efektu.
- Stream z Sunshine rozpoznaje `power.py` po otwartych portach UDP 47998–48000.
  Działa to dla domyślnego portu Sunshine (47989) i nie wymaga jego konfiguracji.
- Nowy efekt to stała w `profiles.py`, gałąź w `effects.frame` i `effects.stops`
  oraz wpis w `EFFECTS` panelu.
- Nie zapisuj ustawień w pamięci trwałej kontrolerów i nie skanuj SMBus.
