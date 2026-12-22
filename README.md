# Glow Deck

Panel do sterowania podświetleniem RGB i ekranem USB na Bazzite i Fedorze.
Działa samodzielnie, w zasobniku KDE i w trybie gry Gamescope.

*Native RGB lighting and USB LCD control panel for Bazzite and Fedora Linux.
The interface and documentation are in Polish.*

![Panel Glow Deck na Bazzite](docs/glow-deck.png)

- **RGB płyty i RAM-u** — kolor stały, oddech i siedem zsynchronizowanych efektów,
  w tym Muzyka, Temperatura i własna sekwencja kolorów.
- **Ekran USB** — temperatury, moc CPU i GPU, obciążenie, RAM i zegar w trzech układach,
  z własnym napisem i kolorem zgodnym z LED-ami.
- **Profile** — zapamiętują wygląd RGB i ekranu, wczytują się po zalogowaniu.
- **Uśpienie** — LED-y i ekran gasną przed snem i wracają po wybudzeniu.
- **Stream z Sunshine** — LED-y i ekran gasną, gdy ktoś ogląda ten komputer przez Moonlight,
  i wracają po rozłączeniu.

## Obsługiwany sprzęt

| Urządzenie | Identyfikator |
| --- | --- |
| MSI MAG B650 Tomahawk WiFi, Mystic Light | USB `1462:7d75` |
| Turing / Turzx 3,5″, 320 × 480 | USB `1a86:5722`, numer `USB35INCHIPSV2` |
| RAM LD5BU016G-6000LA, 8 diod na moduł | ENE `AUDA0-E6K5-0101` na SMBus |

Glow Deck rozpoznaje tylko te modele i nie wysyła poleceń do innych urządzeń.
Nie zapisuje ustawień w pamięci trwałej kontrolerów. Sterowanie jest nieoficjalne
i działa na własną odpowiedzialność. Projekt nie jest powiązany z MSI, Turing
ani SignalRGB.

Wersja dla Windows 10 i 11 jest w przygotowaniu. Sprawdziliśmy ją częściowo,
na jednym komputerze z Windows 11. Podświetlenie RAM-u jest tam domyślnie wyłączone.
[Stan prac i uruchomienie](docs/port-windows.md).

## Uruchomienie

Potrzebujesz Pythona 3.11+, GTK 4.8+, PyGObject i Pillow. Na Fedorze to pakiety
`gtk4`, `python3-gobject` i `python3-pillow`.

```bash
git clone https://github.com/bart-kochanowicz/glow-deck.git
cd glow-deck
./glow_deck.py devices   # jednorazowo, dostęp do urządzeń (sudo)
./glow_deck.py run
```

Zamknij wcześniej SignalRGB i OpenRGB. Podgląd działa też bez podłączonych
urządzeń. RAM korzysta z biblioteki `libi2c.so.0` i istniejących uprawnień
do SMBus, których `devices` nie zmienia.
[Jak program chroni moduły](docs/bezpieczenstwo-ram.md).

| Polecenie | Działanie |
| --- | --- |
| `./glow_deck.py run` | Otwórz panel |
| `./glow_deck.py autostart` | Dodaj do menu oraz autostartu KDE i Gamescope lub odśwież kopię |
| `./glow_deck.py autostart --disable` | Wyłącz autostart |
| `./glow_deck.py devices` | Zainstaluj reguły udev |
| `./glow_deck.py doctor` | Sprawdź urządzenia i instalację |
| `./install.sh` | Zainstaluj w menu razem z SignalRGB |
| `./glow_deck.py uninstall` | Usuń aplikację i autostart |

## Panel

**Oświetlenie RGB.** Wybierz kolor na kole barw lub wpisz HEX, ustaw jasność
i efekt, a potem kliknij **Zastosuj RGB**. Pasek pod kołem pokazuje przebieg
efektu, a suwak **Pełny cykl** ustala jego czas, od 4 do 120 sekund.

| Efekt | Działanie |
| --- | --- |
| Tęcza, Aurora, Ocean | Płynne przejścia między kolorami |
| Ogień | Nieregularne migotanie |
| Muzyka | Wybrany kolor pulsuje w rytm basu odtwarzanego dźwięku |
| Temperatura | Wyższa z temperatur CPU i GPU, od niebieskiego (40°C) do czerwonego (85°C) |
| Własny | Twoja sekwencja 2–8 kolorów |

W efekcie **Własny** kliknij kolor na pasku i zmień go kołem lub kodem HEX.
Przyciski obok paska przesuwają, dodają i usuwają kolory. **Przejścia** ustalają,
czy kolory płynnie się przenikają (100%), czy przeskakują (0%). Gdy efekt już działa,
zmiany sekwencji, przejść i cyklu widać na LED-ach od razu.

**Muzyka** odczytuje przez PipeWire (`pw-record`) domyślne wyjście dźwięku,
nigdy mikrofon. Dźwięk nie jest zapisywany.

**Ekran USB.** Wybierz układ **Wskaźniki**, **Paski** lub **Zegar**.
**Napis** ma do 32 znaków. Puste pole go ukrywa, a strzałka przywraca
„GLOW / DECK”. **Kolor z RGB** łączy akcent ekranu z kolorem LED-ów. Kreska
zamiast liczby oznacza niedostępny pomiar.

W każdym układzie moc CPU i GPU jest podana w watach. Pierwszy odczyt CPU
pojawia się po około sekundzie. Glow Deck oblicza średnią moc procesora
z dwóch odczytów energii gniazda (`zenergy` lub dostępny licznik RAPL).
Dla karty AMD odczytuje moc ze sterownika `amdgpu`. Te dwa pomiary nie obejmują
całego komputera.

**Profile.** **Zapisz jako…** tworzy profil, a **Zapisz** aktualizuje wybrany.
Ostatnio wybrany profil wczytuje się w KDE i Gamescope. Profil **Turkus** jest
stały. Profile są w `~/.config/glow-deck/profiles.json`. Uszkodzonego pliku
Glow Deck nie nadpisuje.

## Praca w tle

Po włączeniu autostartu panel startuje w zasobniku KDE. Kliknięcie ikony pokazuje
lub ukrywa okno, krzyżyk je chowa, a **Zakończ** wyłącza aplikację.

Autostart korzysta z kopii w `~/.local/share/glow-deck/autostart`. Po zmianie
kodu powtórz `./glow_deck.py autostart` i zaloguj się ponownie.

Na Bazzite z Gamescope Session Plus autostart dodaje usługę bez okna. Jej stan
sprawdzisz przez `systemctl --user status glow-deck-gamescope@steam.service`.
Zachowanie LED-ów w głębokim śnie może zależeć od ustawień UEFI.

## SignalRGB

`./install.sh` dodaje Glow Deck do menu i instaluje obok oryginalny pakiet
SignalRGB z repozytorium wydawcy dla Debiana. Sprawdza podpis repozytorium i sumy
SHA-256, a skryptów instalacyjnych pakietu nie uruchamia. Potrzebuje około
1,2 GiB miejsca oraz narzędzi curl, gpg, gpgv, ar, tar, zstd i ldd. Opcja
`--devices` konfiguruje też dostęp do urządzeń.

SignalRGB uruchomisz przez `./glow_deck.py signalrgb`. Używaj jednego programu
naraz. To repozytorium nie zawiera plików SignalRGB. Testowano wersję 2.5.86-7617
na Bazzite 45 KDE.

## Usuwanie

`./glow_deck.py uninstall` zachowuje profile, ustawienia SignalRGB i reguły udev.
Reguły usuniesz osobno.

```bash
sudo rm -f /etc/udev/rules.d/72-glow-deck.rules
sudo udevadm control --reload-rules
```

## Rozwój

Budowę kodu opisuje [architektura](docs/architektura.md). Testy nie wymagają
sprzętu ani sieci.

```bash
PYTHONPATH=src python3 -m unittest discover -t . -s tests
xvfb-run -a python3 tests/check_panel.py
ruff check .
```

## Licencja

[MIT](LICENSE). SignalRGB ma własną licencję wydawcy.
