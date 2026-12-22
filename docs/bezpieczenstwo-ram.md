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

## Windows

Podświetlenie RAM jest celowo wyłączone. Windows nie udostępnia programom SMBus,
więc potrzebny byłby dodatkowy sterownik jądra z dostępem do całej magistrali.
Tej samej magistrali używają też MSI Center i programy pomiarowe. Glow Deck
nie instaluje takiego sterownika i nie wysyła niczego do modułów.
