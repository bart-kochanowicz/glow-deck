# Bezpieczeństwo RAM-u

Zasada projektu: podświetlenie nie jest warte ryzyka dla pamięci. Gdy nie ma
pewności, z czym rozmawia program, moduł zostaje bez zmian.

## Skąd bierze się ryzyko

Diody modułu są podłączone do tej samej magistrali SMBus co inne jego układy.

| Adres | Układ | Skutek błędnego zapisu |
| --- | --- | --- |
| `0x48`–`0x4F` | zasilanie modułu (PMIC) | złe napięcie, w najgorszym razie trwałe uszkodzenie |
| `0x50`–`0x57` | SPD, opis modułu i jego taktowań | komputer może nie rozpoznać pamięci i nie wystartować |
| `0x70`–`0x77` | kontroler diod | zły kolor lub brak reakcji diod |

Uszkodzony SPD nie oznacza spalonych kości, ale naprawa wymaga ponownego
wgrania danych albo gwarancji. Takie przypadki z DDR5 opisano
[w zgłoszeniu OpenRGB](https://gitlab.com/CalcProgrammer1/OpenRGB/-/issues/4934).

## Linux

- Program nie przeszukuje magistrali. Korzysta z modułów, które rozpoznał
  sterownik jądra `spd5118`, i tylko z modelu LD5BU016G-6000LA.
- SPD czyta wyłącznie przez jądro, w trybie do odczytu.
- `I2CDevice` odrzuca każdy adres spoza `0x70`–`0x77`. Pilnuje tego test.
- Przed pierwszym zapisem kontroler musi podać właściwy podpis, nazwę układu
  i liczbę diod.
- Kolory nie są zapisywane w pamięci trwałej kontrolera.
- Pojedyncze operacje kolejkuje sterownik jądra, wspólny dla wszystkich programów.

Nie uruchamiaj jednocześnie OpenRGB. Zabezpieczenia zmniejszają ryzyko, ale nie
dają pełnej gwarancji. Nie wyłączaj w BIOS-ie opcji **SPD Write Disable**.
BIOS 1.L0 płyty MSI B650 Tomahawk WiFi jej nie ma. Nie wiemy, czy chroni SPD
w inny sposób, więc przyjmij, że nie. Tym bardziej pilnuj wtedy, żeby nie działał
żaden inny program używający SMBus.

## Windows

Podświetlenie RAM jest domyślnie wyłączone. Włącza je pole w instalatorze.
Działa na prawdziwych modułach, w zakresie [opisanym niżej](#co-sprawdziliśmy).

Windows nie udostępnia programom SMBus, więc potrzebny jest sterownik jądra.
Glow Deck używa [PawnIO](https://pawnio.eu), z którego korzystają też
LibreHardwareMonitor i OpenRGB. Pliki mają podpis autora i stałą sumę kontrolną.

Panel nie ma dostępu do magistrali. Zadanie Harmonogramu uruchamia pomocnika
z uprawnieniami administratora, a panel wysyła mu przez potok same kolory.

- Model modułu i gniazdo pochodzą z opisu BIOS-u. Program nie czyta SPD.
- Działa tylko płyta MSI B650 Tomahawk WiFi oraz gniazda A2 i B2, czyli adresy
  `0x71` i `0x73`. Zgodność gniazd z adresami potwierdza Linux na tej płycie.
- Obowiązuje ta sama lista adresów i to samo sprawdzenie kontrolera co w Linuksie.
- Każda operacja czeka na blokadę `Access_SMBUS.HTP.Method`. Używa jej też
  LibreHardwareMonitor, więc oba programy nie mieszają swoich operacji. Mimo to
  [wyłącz w nim odczyt RAM](port-windows.md#uruchomienie), bo przeszukuje adresy SPD.
- Pomocnik odmawia pracy, gdy działa SignalRGB, OpenRGB lub MSI Center.
- Pierwszy błąd kończy połączenie. Po trzech błędach program zostawia RAM
  w spokoju do ponownego uruchomienia.

**Co zostaje ryzykiem.** Program, który używa SMBus bez wspólnej blokady, może
wejść w środek operacji. W Linuksie pilnuje tego jądro, w Windows nikt. Gdy
podświetlenie RAM jest włączone, nie używaj MSI Center ani innych programów do
RGB, podkręcania i aktualizacji sprzętu.

### Pierwsze uruchomienie

1. Zapisz kopię SPD obu modułów w Linuksie:
   `cp /sys/bus/i2c/devices/9-0051/eeprom ram-a2.spd` i tak samo `9-0053`.
   Numer magistrali może być inny. Kopie zawierają numery seryjne.
2. Jeśli BIOS ma opcję **SPD Write Disable**, sprawdź, czy jest włączona. BIOS 1.L0
   tej płyty jej nie ma, więc tym dokładniej wykonaj następny krok.
3. Odinstaluj MSI Center i uruchom komputer ponownie. Samo wyłączenie usług
   nie wystarczy, bo aplikacja ma własny autostart.
4. Uruchom instalator z zaznaczonym polem RAM.
5. `glow-deck-cli ram` rozpoznaje moduły bez zmiany kolorów. Ma pokazać dwa.
6. Dopiero wtedy ustaw stały kolor, a na końcu animację.

Wyłączenie: `glow-deck-cli ram --disable` jako administrator albo ponowne
uruchomienie instalatora z odznaczonym polem. PawnIO odinstalujesz w Ustawieniach.

### Co sprawdziliśmy

22 grudnia 2026 w Windows 11, na płycie MSI MAG B650 Tomahawk WiFi z BIOS-em 1.L0
i dwoma modułami LD5BU016G-6000LA w gniazdach A2 i B2:

- `glow-deck-cli ram` i `doctor` rozpoznają dokładnie dwa moduły.
- Stały czerwony, zielony i niebieski są poprawne na obu modułach.
- Tęcza działała płynnie przez 5 minut, bez zacięć systemu i bez błędów w logu.
  Pomocnik używał średnio 1% procesora.
- `glow-deck-cli quit` w trakcie animacji kończy panel i pomocnika bez błędu.
- Po ponownym uruchomieniu panelu i po restarcie komputera tęcza działa po ponownym
  włączeniu. Po około 20 sekundach uśpienia S3 wróciła sama.

Podczas tych prób nie działały MSI Center, LibreHardwareMonitor ani AMD Adrenalin.
Potem tęcza działała płynnie i bez błędów przez 5 minut razem z Adrenalin oraz
LibreHardwareMonitor 0.9.6 z wyłączonym odczytem RAM. Adrenalin nie korzystał wtedy
z bibliotek Ryzen Master, a zadanie `AMDRyzenMasterSDKTask` było wyłączone.

Nie sprawdziliśmy jeszcze: podkręcania w Adrenalin, gier, dłuższej animacji
i dłuższego uśpienia, autostartu z podświetleniem RAM oraz zamknięcia Windows
przy włączonej animacji.
