# Glow Deck

Natywny panel GTK 4 dla Bazzite i Fedory. Obsługuje podświetlenie MSI oraz
ekran Turing bez uruchamiania SignalRGB. Instalator zachowuje też oryginalną
aplikację SignalRGB jako osobny program.

![Panel Glow Deck na Bazzite](docs/glow-deck.png)

## Uruchomienie z katalogu projektu

W trybie pulpitu zamknij SignalRGB i OpenRGB. W terminalu wykonaj

```bash
./glow_deck.py run
```

Podgląd działa bez instalacji i bez uprawnień do USB. Jeśli panel zgłasza
brak dostępu, uruchom w terminalu `./glow_deck.py devices`. Polecenie używa
`sudo` do zainstalowania reguł udev i odświeżenia urządzeń. Sam panel
uruchamiaj jako użytkownik sesji graficznej.

- **Oświetlenie RGB** — kliknij paletę, przeciągnij wskaźnik lub wpisz HEX.
  Ustaw jasność i wybierz kolor stały, oddech lub wyłączenie. **Zastosuj RGB**
  wysyła wspólne ustawienia dla dwóch złączy JRGB, dwóch JARGB, wspólnej strefy MSI i rozpoznanych modułów RAM. Panel nie
  zapisuje ich w pamięci trwałej kontrolera. Zamknięcie okna nie przywraca
  poprzedniego koloru.
- **Tęcza** — wybierz efekt i kliknij **Zastosuj RGB**. Glow Deck oblicza
  jeden kolor dla płyty MSI i obu modułów RAM co 50 ms. Suwak **Pełny cykl**
  reguluje czas przejścia przez wszystkie kolory od 4 do 120 sekund (domyślnie
  24 s). Mniejsza wartość oznacza szybsze przejścia. Zmiana działa od razu
  przy aktywnej Tęczy. Kliknij **Zapisz**, aby zachować prędkość w profilu.
  Efekt działa, gdy aplikacja pracuje w zasobniku lub w sesji Gamescope.
  Przed snem animacja zatrzymuje się i wznawia po wybudzeniu.
- **Ekran USB** — podgląd pokazuje czas, obciążenie i temperatury CPU i GPU
  oraz zajętość RAM. Opcja **Kolor z RGB** synchronizuje akcent z odcieniem
  aktywnej Tęczy. W innych trybach pobiera kolor z palety. Jasność LCD
  jest niezależna. Po otwarciu portu panel wysyła pełną klatkę RGB565,
  a potem tylko zmienione bloki 16 × 16 pikseli. Sąsiednie bloki łączy
  w jeden transfer. Dzięki temu zmiana koloru akcentu nie wymaga
  przerysowania całego tła. LCD odświeża się rzadziej niż LED-y.
  **Włącz wyświetlanie**
  wysyła poziomy obraz 480 × 320 z domyślną jasnością LCD 80%. Pomiary odświeżają się co sekundę. Szybkość przesyłania klatek zależy od portu USB. Opcja **Obróć ekran USB o 180°** odwraca kierunek poziomego obrazu. Zatrzymanie lub
  zakończenie aplikacji kończy transmisję i zostawia ostatnią klatkę.
- **Napis** — wpisz do 32 znaków w sekcji **Ekran USB**. Zmiany widać
  w podglądzie i na aktywnym LCD. Krzyżyk czyści pole i ukrywa napis, a strzałka
  przywraca **GLOW / DECK**. Długi tekst jest pomniejszany, a w razie potrzeby
  skracany wielokropkiem. Kliknij **Zapisz** lub **Zapisz jako…**, aby zachować
  pełny tekst w profilu dla KDE i Gamescope.
- Odczyty pochodzą z procfs, hwmon (k10temp, coretemp, amdgpu) i DRM
  (gpu_busy_percent). Kreska oznacza niedostępny pomiar.

## Profile RGB i LCD

1. Ustaw kolor, jasność i efekt LED. W sekcji ekranu wybierz **Wskaźniki**,
   **Paski** lub **Zegar**. Wyłącz **Kolor z RGB**, aby wpisać osobny kolor HEX
   dla ekranu. Ustaw jasność LCD i obrót.
2. Kliknij **Zapisz jako…**, wpisz nazwę i wybierz **Zapisz i zastosuj**.
   Zapis oraz wybór z listy stosują RGB i zmieniają wygląd aktywnego LCD.
   Przy zatrzymanej transmisji zmienia się tylko podgląd ekranu.
3. **Zapisz** aktualizuje wybrany profil. **Usuń** po potwierdzeniu przywraca
   wbudowany profil **Turkus**. Profilu wbudowanego nie można nadpisać.

Ostatnio wybrany profil jest wspólny dla KDE i Gamescope. Ustawienia są
zapisywane lokalnie w `~/.config/glow-deck/profiles.json` lub odpowiednim
katalogu `XDG_CONFIG_HOME`. Stan przycisku włączania transmisji nie jest
częścią profilu. Autostart zawsze uruchamia ekran.

## Autostart po zalogowaniu

Wykonaj `./glow_deck.py autostart`, aby dodać panel do autostartu pulpitu.
Ta komenda kopiuje sam panel do katalogu danych użytkownika i tworzy wpis
`~/.config/autostart/glow-deck.desktop`. Działa bez instalacji SignalRGB.
Po zalogowaniu panel stosuje ostatnio wybrany profil. Domyślnie ustawia stały turkus `#00FFCC` przy jasności 75% i poziomy ekran USB. Ręczne uruchomienie
pozostawia sterowanie użytkownikowi.

Po zmianie źródeł powtórz komendę, aby odświeżyć kopię. Wyłącz autostart
poleceniem `./glow_deck.py autostart --disable`. Dostęp do urządzeń po restarcie
konfiguruje się jednorazowo przez `./glow_deck.py devices`.

### Zasobnik KDE i tryb gry

W KDE panel startuje w zasobniku. Kliknięcie ikony pokazuje lub ukrywa
okno. Krzyżyk ukrywa panel, a **Zakończ** wyłącza aplikację. Jeżeli zasobnik
nie pojawi się w ciągu kilku sekund, panel pokaże okno.

Na Bazzite z Gamescope Session Plus autostart dodaje też usługę użytkownika
`glow-deck-gamescope@.service` dla sesji Steam i Steam z OpenGamepadUI.
W trybie gry działa sam sterownik RGB i ekranu, bez okna GTK. Przy starcie sesji gry usługa wczytuje ostatni wybrany profil.
Stan usługi w sesji Steam sprawdzisz przez
`systemctl --user status glow-deck-gamescope@steam.service`.

### Uśpienie

W obu trybach Glow Deck korzysta z [powiadomień logind](https://systemd.io/INHIBITOR_LOCKS/).
Przed snem wysyła polecenie wyłączenia do aktywnego LCD oraz podświetlenia
MSI i RAM, którym steruje. Po wybudzeniu ponownie otwiera LCD i przywraca
ustawienia RGB bieżącej sesji. Zatrzymany wcześniej LCD zostaje bez zmian.
Zasilanie portów USB i zachowanie LED w głębokim śnie mogą zależeć od UEFI.

## Instalacja w menu pulpitu

```bash
./install.sh --devices
./glow_deck.py doctor
```

Jeżeli dostęp jest już skonfigurowany, wystarczy `./install.sh`. W menu
wybierz **Glow Deck**. Aby użyć interfejsu wydawcy, zamknij panel
i wykonaj `./glow_deck.py signalrgb`. Używaj jednego programu naraz.

## Sprzęt i diagnostyka

| Urządzenie | Identyfikator USB | Dostęp w aktywnej sesji |
| --- | --- | --- |
| MSI MAG B650 Tomahawk WiFi, Mystic Light | `1462:7d75` | HID i USB |
| Turing / Turzx 3,5″, 320 × 480 | `1a86:5722`, numer `USB35INCHIPSV2` | Port `ttyACM` |

Panel obsługuje też RAM LD5BU016G-6000LA z kontrolerem ENE AUDA0-E6K5-0101
i ośmioma diodami na moduł. Korzysta z systemowej biblioteki `libi2c.so.0`
oraz istniejących uprawnień do SMBus. Sterownik spd5118 identyfikuje moduły
przez odczyt SPD. Polecenia sterowania trafiają wyłącznie do kontrolerów RGB.
Na tym komputerze potwierdzono stały turkus na obu modułach.

Reguły i diagnostyka USB obejmują powyższe modele. Pozostałe urządzenia zależą
od wtyczek SignalRGB i istniejących uprawnień systemu. Glow Deck nie nadaje
zbiorczego dostępu do HID, I²C ani wszystkich portów szeregowych.

`./glow_deck.py doctor` odczytuje identyfikatory z sysfs, sprawdza uprawnienia
bez wysyłania danych i weryfikuje biblioteki programu. Kod wyjścia 0 oznacza
obecną instalację, poprawne biblioteki i dostęp do przynajmniej jednego
rozpoznanego urządzenia bez błędów dostępu do pozostałych wykrytych urządzeń.
Jeśli po konfiguracji wciąż brakuje dostępu do LCD, podłącz ekran ponownie
i uruchom diagnostykę w aktywnej lokalnej sesji pulpitu.

## Instalacja i aktualizacje

Panel wymaga Pythona 3.11+, PyGObject, GTK 4.8+ i Pillow. Na Fedorze odpowiadają im pakiety `python3-gobject`, `gtk4` i `python3-pillow`. Instalator wymaga też Bash, curl, gpg, gpgv, ar, tar, zstd i ldd.
Na czas instalacji zarezerwuj około 1,2 GiB wolnego miejsca oprócz poprzedniej
wersji. Przed aktualizacją zamknij SignalRGB i ponownie uruchom `./install.sh`.

Glow Deck korzysta z kanału stable wskazanego przez
[instalator SignalRGB](https://pkgs.signalrgb.com/install.sh).
Sprawdza odcisk klucza wydawcy, podpis InRelease oraz sumy SHA-256 indeksu
i pakietu amd64. Rozpakowuje aplikację i ikonę bez wykonywania skryptów
administracyjnych Debiana. Pliki trafiają do `~/.local/share/glow-deck/current`
lub odpowiedniego katalogu w `XDG_DATA_HOME`. Dowiązania dla bibliotek bzip2
i Tesseract działają tylko w środowisku aplikacji. Jeśli po aktualizacji
systemu brakuje bibliotek, ponownie uruchom instalator i sprawdź diagnostykę.

Testowano instalację pakietu 2.5.86-7617 na Bazzite 45 KDE oraz start do
ekranu regulaminu w wirtualnych sesjach Wayland i X11. Fedora może zgłosić
ostrzeżenie `libcurl.so.4: no version information available`. W testach program
uruchomił się mimo tego komunikatu. Sprawdzono odczyt raportu MSI, panel GTK i przesyłanie obrazu przez wirtualny port szeregowy. Na fizycznym sprzęcie potwierdzono stały turkus na MSI po ustawieniu wspólnej strefy i odbiór obrazu przez Turing 3,5″.

## Usuwanie

Zamknij program i wykonaj `./glow_deck.py uninstall`. Ustawienia SignalRGB
i reguły urządzeń zostaną zachowane. Jeśli chcesz też wycofać reguły Glow Deck,
wykonaj poniższe polecenia i podłącz urządzenia ponownie lub uruchom komputer ponownie.

```bash
sudo rm -f /etc/udev/rules.d/72-glow-deck.rules
sudo udevadm control --reload-rules
```

## Testy bez sprzętu i sieci

```bash
python3 -m unittest -v
udevadm verify 72-glow-deck.rules
```
