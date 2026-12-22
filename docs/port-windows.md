# Glow Deck w Windows

Port korzysta z tego samego panelu GTK 4 co Linux. Sterownika wymaga tylko
opcjonalne podświetlenie RAM.
Kod systemowy jest w `src/glowdeck/platforms/windows/`.

## Stan prac

| Funkcja | Źródło w Windows | Sprawdzone |
| --- | --- | --- |
| Panel, profile, edytor sekwencji | GTK 4 z MSYS2 | Wine |
| Płyta MSI | `HidD_GetFeature`, `HidD_SetFeature` | Wine, prawdziwa płyta |
| Ekran USB, przesyłanie obrazu | port COM | Wine, prawdziwy ekran |
| Ekran USB, wykrywanie portu | numer `USB35INCHIPSV2` | prawdziwy ekran |
| CPU i RAM | `GetSystemTimes`, `GlobalMemoryStatusEx` | Wine, Windows 11 |
| Obciążenie i temperatura GPU | PDH, `D3DKMTQueryAdapterInfo` | Windows 11, RX 7900 XTX |
| Temperatura i moc CPU, moc GPU | LibreHardwareMonitor | Windows 11, wersja 0.9.6 |
| Efekt Muzyka | WASAPI loopback | Wine |
| Uśpienie | `PowerRegisterSuspendResumeNotification` | Windows 11, powrót po 20 s uśpienia S3 |
| Wygaszanie na czas streamu z Sunshine | `GetExtendedUdpTable` | tylko odczyt portów w CI |
| Zasobnik i jedna kopia aplikacji | `Shell_NotifyIcon` | Wine, bez widoku ikony |
| Autostart | klucz `Run` użytkownika | Wine |
| Instalator, aktualizacja i odinstalowanie | Inno Setup | Windows Server; Windows 11 bez odinstalowania |
| Podświetlenie RAM, [domyślnie wyłączone](bezpieczenstwo-ram.md) | PawnIO | Windows 11, [prawdziwe moduły](bezpieczenstwo-ram.md#co-sprawdziliśmy) |

Wine to nie Windows. Zanim wydamy tę wersję, trzeba przejść listę poniżej
na prawdziwym systemie.

## Uruchomienie

Zadanie `windows-app` w CI buduje do pobrania ze strony przebiegu:

- **GlowDeck-Setup** — instalator. Dodaje skrót w menu Start, opcjonalny
  autostart i opcjonalne podświetlenie RAM. Uruchomiony ponownie aktualizuje program.
- **GlowDeck-windows** — folder bez instalacji i bez obsługi RAM. Uruchom w nim
  `GlowDeck.exe`.

Pliki nie mają podpisu cyfrowego, więc SmartScreen może ostrzec przy pierwszym
uruchomieniu. Odinstalowanie zostawia profile.

Komunikaty trafiają do `%LOCALAPPDATA%\glow-deck\log.txt`, a profile
do `%APPDATA%\glow-deck`.

| Polecenie | Działanie |
| --- | --- |
| `glow-deck-cli doctor` | Sprawdź urządzenia i czujniki |
| `glow-deck-cli autostart` | Uruchamiaj po zalogowaniu |
| `glow-deck-cli autostart --disable` | Wyłącz autostart |
| `glow-deck-cli ram` | Rozpoznaj moduły RAM bez zmiany kolorów |
| `glow-deck-cli quit` | Zamknij uruchomiony panel |

Zamknij wcześniej SignalRGB, OpenRGB i MSI Center.

Temperatura CPU i pobór mocy wymagają
[LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor)
uruchomionego jako administrator. Bez niego w tych miejscach są kreski,
a efekt Temperatura korzysta z samej karty graficznej.

1. LibreHardwareMonitor nasłuchuje na wszystkich kartach sieciowych, bez hasła,
   także po wpisaniu adresu `127.0.0.1`. Najpierw zablokuj dostęp z sieci
   w PowerShellu uruchomionym jako administrator:

   ```powershell
   New-NetFirewallRule -DisplayName "LibreHardwareMonitor 8085" -Direction Inbound -Protocol TCP -LocalPort 8085 -Action Block
   ```

2. Uruchom program i na pytanie o instalację PawnIO wybierz **Anuluj**.
3. Odznacz **File → Hardware → RAM**. Ten odczyt przeszukuje SMBus pod adresami SPD
   ([dlaczego to ważne](bezpieczenstwo-ram.md)). Glow Deck potrzebuje tylko CPU i GPU.
4. Zamknij program przez **File → Exit**, uruchom go ponownie i zgódź się na PawnIO.
5. Włącz **Options → Remote Web Server → Run** z portem 8085, a jeśli chcesz,
   także **Options → Run On Windows Startup**.

## Budowanie

W terminalu MSYS2 UCRT64:

```bash
P=mingw-w64-ucrt-x86_64
pacman -S $P-gtk4 $P-adwaita-icon-theme $P-python-gobject $P-python-pillow $P-pyinstaller
python glow_deck.py run
python packaging/windows/fetch_pawnio.py
pyinstaller packaging/windows/glow-deck.spec
```

Instalator `dist/GlowDeck-Setup.exe` tworzy potem
[Inno Setup](https://jrsoftware.org/isinfo.php) 6.7:

```powershell
& "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" packaging\windows\installer.iss
```

## Do sprawdzenia na prawdziwym Windows

1. `glow-deck-cli doctor` wykrywa płytę i ekran. Zapisz wynik.
2. **Zastosuj RGB** zmienia kolor płyty, a animacje są płynne.
3. **Włącz wyświetlanie** pokazuje obraz bez artefaktów, także po odłączeniu
   i podłączeniu ekranu.
4. GPU ma obciążenie i temperaturę zgodne z Menedżerem zadań.
5. Z LibreHardwareMonitor pojawia się temperatura CPU i moc.
6. **Muzyka** reaguje na dźwięk, także po zmianie domyślnego wyjścia.
   Sprawdź, czy komputer nadal sam zasypia, gdy nic nie gra.
7. LED-y i ekran gasną przed snem i wracają po wybudzeniu.
8. Ikona w zasobniku: kliknięcie, menu i powrót po restarcie Eksploratora.
9. Ikona na pasku zadań, ostrość okna przy skalowaniu 125% i 150%.
10. Autostart po ponownym zalogowaniu.
11. Instalacja, aktualizacja przy działającym programie i odinstalowanie.
12. LED-y i ekran gasną po połączeniu z Moonlight i wracają po rozłączeniu.
13. Podświetlenie RAM w sytuacjach, których
    [jeszcze nie sprawdziliśmy](bezpieczenstwo-ram.md#co-sprawdziliśmy).

## Dalsze prace

- **Podpis cyfrowy.** Bez niego SmartScreen ostrzega przy pierwszym uruchomieniu.
