<div align="center">

# Cyberdeck RPi 4

**Zamienia Raspberry Pi 4 z ekranem dotykowym 3,5″ w stale włączony terminal, który pokazuje stan Pi i Twojej sieci.**

[🇬🇧 English](README.md) · 🇵🇱 Polski

[![CI](https://github.com/pi0trdotsys/Cyberdeck-RPi-4/actions/workflows/ci.yml/badge.svg)](https://github.com/pi0trdotsys/Cyberdeck-RPi-4/actions/workflows/ci.yml)
![Raspberry Pi OS Lite](https://img.shields.io/badge/Raspberry_Pi_OS-Lite_64--bit-A22846?logo=raspberrypi&logoColor=white)
![Python 3](https://img.shields.io/badge/Python-3-3776AB?logo=python&logoColor=white)
[![Licencja](https://img.shields.io/github/license/pi0trdotsys/Cyberdeck-RPi-4)](LICENSE)

[Instalacja](#jak-zacząć) · [Ekran i dotyk](docs/screen.pl.md) · [Zgłoś problem](https://github.com/pi0trdotsys/Cyberdeck-RPi-4/issues)

</div>

Podłączasz Pi, a ono od razu uruchamia pełnoekranowy dashboard na małym wyświetlaczu. Bez ekranu logowania i bez środowiska graficznego: tylko `tty1`, `tmux` i Python. Pikselowa malinka pokazuje od razu, jak czuje się maszyna.

To rodzeństwo projektu [Cyberdeck-Yoga-11e](https://github.com/pi0trdotsys/Cyberdeck-Yoga-11e), zaprojektowane od nowa na ekran, który mieści tylko 60×20 znaków.

> [!NOTE]
> Praca w toku. Ekran i dashboard były sprawdzane osobno, ale gotowy dashboard nie był jeszcze sprawdzony na prawdziwym urządzeniu. Zobacz [Status projektu](#status-projektu).

## Zrzuty ekranu

| SYSTEM | DOCKER | NET |
|:---:|:---:|:---:|
| <img src="docs/screenshots/dashboard-system.png" alt="Strona SYSTEM: obciążenie procesora dużymi cyframi, pikselowa malinka oraz paski pamięci, swapu i dysku" width="280"> | <img src="docs/screenshots/dashboard-docker.png" alt="Strona DOCKER: liczba działających kontenerów i ich lista" width="280"> | <img src="docs/screenshots/dashboard-net.png" alt="Strona NET: prędkość pobierania dużymi cyframi, historia ruchu i maszyny z Tailscale" width="280"> |
| Obciążenie, temperatura, pamięć, dysk | Kontenery i najcięższe procesy | Ruch i inne maszyny |

Narysowane przez prawdziwy kod na przykładowych danych ([`make_screenshots.py`](docs/screenshots/make_screenshots.py)).

## Funkcje

- **Trzy strony, które zmieniają się same** co 6 sekund. Strona z problemem zostaje dwa razy dłużej i ma czerwoną zakładkę.
- **Czytelny z drugiego końca biurka.** Najważniejsza liczba na każdej stronie ma pięć wierszy wysokości.
- **Malinka z nastrojami.** Oddycha w rytmie obciążenia, poci się w upale, a w nocy zasypia.
- **Alarmy sprzętowe** o słabym zasilaczu, zwalnianiu procesora i karcie SD w trybie tylko do odczytu.
- **Inne maszyny na oku.** Węzły Tailscale znajdują się same, z pingiem, rodzajem połączenia i czasem ostatniego kontaktu.
- **Sterowanie dotykiem.** Boki ekranu lub przesunięcie palcem zmieniają stronę, środek gasi ekran.
- **Gaśnie po bezczynności i w nocy,** z animacją starego telewizora.
- **Sam wstaje po awarii.** Dashboard uruchamia się ponownie, a błąd trafia do logu, nie na ekran.
- **Jedno polecenie do instalacji i jedno do wdrożenia** z komputera. Błąd składni nigdy nie zastąpi działającego ekranu.
- **Podgląd bez Pi,** w tym samym rozmiarze 60×20.

## Jak zacząć

### Czego potrzebujesz

- Raspberry Pi 4 z Raspberry Pi OS Lite (64-bit) i działającym ekranem 3,5″ 480×320. [Ekran i dotyk](docs/screen.pl.md) opisuje, jak skonfigurowałem swój; `install.sh` tego nie robi.
- Python 3.11 lub nowszy, jeśli chcesz używać pliku ustawień. Starsze wersje działają na wartościach domyślnych.
- Opcjonalnie Tailscale do strony NET i Docker do strony DOCKER. Zainstaluj je samodzielnie.

### Instalacja

```bash
git clone https://github.com/pi0trdotsys/Cyberdeck-RPi-4.git
cd Cyberdeck-RPi-4
./install.sh                 # tryb tmux: automatyczne logowanie na tty1 i tmux (domyślny)
./install.sh --mode kiosk    # albo: dashboard jako usługa systemd, bez tmux
./install.sh --no-apt        # bez instalowania pakietów
```

Uruchom go jako zwykły użytkownik, nie root; `sudo` wywoła sam tam, gdzie trzeba. Doda Cię do grup `input` i `video`, więc potem zaloguj się ponownie.

| Tryb | Kiedy wybrać |
|---|---|
| tmux | Chcesz też pracować na Pi: drugie okno otwiera `Ctrl-b c`. Sesja przetrwa zerwane połączenie SSH |
| kiosk | Pi ma tylko pokazywać dashboard. Restartuje go systemd, a automatycznego logowania nie ma |

Tryby się wykluczają, a `install.sh` przełącza między nimi. Pozostałe konsole (`Alt`+`F2` do `F6`) w obu działają normalnie.

### Aktualizacja

`install.sh` można bezpiecznie uruchomić ponownie. Nigdy nie nadpisuje Twojego `config.toml`.

```bash
git pull && ./install.sh
```

Możesz też wysłać pliki z komputera, na przykład przez Tailscale:

```bash
./deploy.sh --dry-run user@pi-host   # pokaż, co zostanie wysłane
./deploy.sh user@pi-host             # albo ustaw CYBERDECK_HOST=user@pi-host
```

Skrypt kopiuje pliki, sprawdza ich składnię na Pi i dopiero wtedy restartuje dashboard.

### Podgląd bez Pi

```bash
pip install rich psutil
python preview.py               # wszystkie strony w terminalu
python preview.py --page net    # jedna strona
python preview.py --svg shot    # zapis do plików SVG
```

Podgląd używa prawdziwych danych komputera, na którym go uruchomisz.

## Konfiguracja

Wszystko jest opcjonalne. Instalator kopiuje [`config.example.toml`](config.example.toml) do `~/.config/dashboard/config.toml`; zmień tylko to, co potrzebne. Brak pliku albo błąd w nim oznacza wartości domyślne, a wartość złego typu jest pomijana.

| Sekcja | Co ustawia |
|---|---|
| `[display]` | jak często zmieniają się strony i dane oraz pauza po ręcznej zmianie strony |
| `[thresholds]` | progi `[żółty, czerwony]` dla procesora, pamięci, swapu, dysku i temperatury |
| `[mesh]` | szukanie węzłów Tailscale, które pokazywać i lista awaryjna |
| `[raspberry]` | animacja, klatki na sekundę, godziny snu i reakcja na dotyk |
| `[power]` | gaszenie ekranu po bezczynności i w nocy |

## Obsługa

### Dotyk

| Gest | Co robi |
|---|---|
| dotknięcie lewej lub prawej trzeciej części albo przesunięcie palcem | poprzednia lub następna strona; automatyczna zmiana czeka minutę |
| dotknięcie środka | gasi ekran |
| dotknięcie ciemnego ekranu | tylko go budzi |
| długie przytrzymanie | blokuje lub odblokowuje bieżącą stronę |
| dotknięcie malinki | podskakuje i mruga, strona zostaje |

[Ekran i dotyk](docs/screen.pl.md) opisuje kalibrację, zamienione osie oraz gaszenie ekranu po bezczynności i w nocy.

### Malinka

| Sytuacja | Co robi |
|---|---|
| obciążenie procesora | liście „oddychają”, od 40% szybciej, od 80% żółkną |
| ciepło | po boku spływa pot; gdy jest gorąco, są dwie krople, malinka drży i miga na czerwono i żółto |
| słaby zasilacz | pestki migoczą jak zepsuta żarówka |
| system plików tylko do odczytu | przez owoc biegnie pęknięcie |
| wszystkie inne maszyny niedostępne | blednie i pojawia się migające `?` |
| chory lub zatrzymany kontener | prawy bok jest nadgryziony |
| ruch w sieci | odpadają pestki, im większy ruch, tym więcej |
| noc | liście opadają, oczy się zamykają i unosi się `z z Z`, chyba że coś jest nie tak |

`animate = false` zostawia tylko kolory liści.

### Alarmy

Strona SYSTEM pokazuje czerwony baner przy problemach, które wyglądają jak awaria programu, a nią nie są:

- `UNDERVOLT`, `THROTTLED`, `FREQCAP`, `TEMPLIMIT`: bieżące flagi z firmware'u Pi, zwykle słaby zasilacz
- `RO-FS`: główny system plików przeszedł w tryb tylko do odczytu, zwykle przez błędy karty SD

Zdarzenia z okresu od startu, które już minęły, są żółtą notką, na przykład `since boot: UV THR`. Alarm włącza też wysokie obciążenie procesora, pamięci, swapu i dysku, temperatura oraz niezdrowe kontenery.

W trybie tmux dashboard wstaje 2 sekundy po awarii (30 sekund, jeśli pada raz za razem), a błędy zapisuje w `~/.local/state/cyberdeck/crash.log`. W trybie kiosk użyj `journalctl -u cyberdeck@<user>`. `Ctrl-C` zamyka dashboard i otwiera powłokę.

### Inne maszyny

Strona NET czyta `tailscale status --json`. Pomija samo Pi, najpierw pokazuje maszyny online i ukrywa te nieobecne dłużej niż `hide_offline_days`. Przy maszynach online widać ping oraz `direct` albo `relay <region>`, przy pozostałych czas od ostatniego kontaktu.

- `names = ["server", "laptop"]` ogranicza listę do tych maszyn, w tej kolejności.
- Gdy Tailscale nie odpowiada, strona używa wpisów `[[mesh.static]]` i oznacza tytuł słowem `static`. W przykładowym pliku są moje maszyny, więc wpisz tam swoje.

### Kontenery w podróż

[`contrib/docker-compose.travel.yml`](contrib/docker-compose.travel.yml) uruchamia na Pi AdGuard Home, Uptime Kuma i ntfy. Słuchają tylko na jego adresie Tailscale, więc w hotelowej sieci nic nie jest wystawione. Wymiana plików między urządzeniami to osobny projekt, [PiterDrop](https://github.com/pi0trdotsys/PiterDrop).

## Sprzęt

| Część | Model |
|---|---|
| Komputer | Raspberry Pi 4 Model B |
| Ekran | dotykowy SPI 3,5″ 480×320 (MPI3501) |
| Dysk | karta microSD |
| Sieć | Wi-Fi i Tailscale |

## Architektura

```
   Raspberry Pi (tty1, ekran SPI)
             |
   sesja tmux albo usługa systemd
             |
        dashboard.py ── config.py, health.py, mesh.py, raspberry.py, screen_fade.py
             |
       sieć Tailscale
     /       |       \
 serwer   inne Pi   laptop
```

## Prywatność

Dashboard czyta dane z Pi i wysyła ping do Twoich własnych maszyn w Tailscale. Niczego nie wysyła nigdzie indziej.

## Technologie

- Raspberry Pi OS Lite, bez żadnego serwera graficznego
- Python 3 z [`rich`](https://github.com/Textualize/rich) i `psutil`
- tmux i systemd
- Tailscale i Docker jako opcjonalne źródła danych

## Dla deweloperów

```bash
pip install rich psutil pytest
python -m pytest -q
```

[CI](.github/workflows/ci.yml) kompiluje wszystkie pliki Pythona, uruchamia testy i sprawdza składnię skryptów powłoki. CodeQL skanuje kod, a każda zmiana w workflowach jest sprawdzana linterem.

## Status projektu

Praca w toku, niska aktywność.

- Gotowe: ekran działa na Raspberry Pi OS opartym na Debianie 13, a dashboard jest przepisany na 60×20 znaków.
- Do zrobienia: sprawdzić gotowy dashboard na prawdziwym urządzeniu i zrobić zdjęcia.
- Konfiguracji sterownika ekranu nie ma w `install.sh`.

## Licencja

[MIT](LICENSE)
