<div align="center">

# Cyberdeck RPi 4

**Minimalist TTY dashboard turning a Raspberry Pi 4 into a cyberdeck · Minimalistyczny dashboard TTY zmieniający Raspberry Pi 4 w cyberdeck**

Headless Raspberry Pi 4, okrojony do czystego terminalowego dashboardu.

Bez X11. Bez Waylanda. Bez środowiska graficznego. Tylko `tty1`, `tmux` i Python.

[🇬🇧 English](README.md) · 🇵🇱 Polski

[![Raspberry Pi OS](https://img.shields.io/badge/Raspberry_Pi_OS-Lite_64--bit-A22846?style=flat-square&logo=raspberrypi&logoColor=white)](https://www.raspberrypi.com/software/)
[![Python](https://img.shields.io/badge/Python-3-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![tmux](https://img.shields.io/badge/tmux-persistent_session-1BB91F?style=flat-square&logo=tmux&logoColor=white)](https://github.com/tmux/tmux)
[![Tailscale](https://img.shields.io/badge/Tailscale-mesh_networking-4B5BFF?style=flat-square&logo=tailscale&logoColor=white)](https://tailscale.com/)
[![License](https://img.shields.io/github/license/pi0trdotsys/Cyberdeck-RPi-4?style=flat-square)](LICENSE)

</div>

---

## ⚠️ Praca w toku

To repo to fork-w-trakcie [`Cyberdeck-Yoga-11e`](https://github.com/pi0trdotsys/Cyberdeck-Yoga-11e),
adaptowany pod Raspberry Pi 4 z **ekranem dotykowym SPI 3.5" 480×320** zamiast panelu laptopa.

Co jest zrobione:
- Podstawowy system wgrany przez Raspberry Pi Imager (SSH + WiFi + hostname skonfigurowane),
  działa Raspberry Pi OS / Debian 13 (trixie)
- Ekran dotykowy SPI (MPI3501 / overlay `tft35a`) potwierdzony jako działający: dopisane
  `dtparam=spi=on` + `dtoverlay=tft35a:rotate=90` do `/boot/firmware/config.txt` (istniejący
  config zachowany, nie nadpisany - patrz notka niżej jeśli sam używasz `goodtft/LCD-show`),
  konsola zmapowana na framebuffer panelu przez `fbcon=map:10`, font wymuszony na VGA 8x16 przez
  `fbcon=font:VGA8x16` w `cmdline.txt` dla czytelnej siatki **60×20** znaków
- `dashboard.py` przepisany pod siatkę 60×20 jako **trzy automatycznie przełączane strony**
  (co 6s): **SYSTEM** (duży odczyt CPU% + pixel-artowa malinka, rdzenie, temperatura,
  mem/swap/dysk), **DOCKER** (licznik działających kontenerów + lista), **NET** (downlink,
  historia ruchu, dostępność hostów Tailscale, adresy LAN/TS). Kluczowa metryka każdej strony
  rysowana cyframi blokowymi wysokimi na 5 wierszy - większe znaki bez zmniejszania siatki
- pasek statusu tmux **wyłączony** w `tmux.conf`: zabierał wiersz, zostawiając tylko 60×19,
  przez co ostatnia linia dashboardu była po cichu ucinana

Co **nie** jest jeszcze zrobione:
- Przepisany `dashboard.py` nie został jeszcze zweryfikowany wizualnie end-to-end na faktycznym
  urządzeniu (ekran/font/overlay zweryfikowane niezależnie od finalnego renderu dashboardu)
- Zdjęcia z prawdziwego urządzenia (zrzuty poniżej są renderowane z kodu na danych demo)

> **Jeśli adaptujesz inny generyczny panel 3.5" SPI przez `goodtft/LCD-show`:** nie uruchamiaj
> skryptu instalacyjnego wprost na Bookwormie/Trixie. Podmienia on cały `config.txt` swoim
> bundlowanym, starym szablonem zamiast dopisywać do Twojego - na tym sprzęcie skasowałoby to
> `arm_64bit=1`, `dtoverlay=vc4-kms-v3d` i inne ustawienia już obecne. Zamiast tego wyciągnij sam
> plik overlay (`usr/<nazwa>-overlay.dtb`) i dopisz ręcznie dwie-trzy istotne linijki.

Traktuj poniższą treść jako plan, nie gotową konfigurację, dopóki powyższe nie zostanie odhaczone.

## Czym to jest (stan docelowy)

`Cyberdeck-RPi-4` zamienia Raspberry Pi 4 w dedykowaną, stale włączoną konsolę terminalową -
żywy dashboard systemowy, który bootuje prosto w pełnoekranowy `tty1` na małym ekranie SPI, bez
ekranu logowania, bez żadnej warstwy graficznej.

## Zrzuty ekranu

Sześć stron dashboardu w budżecie 60x20 ekranu SPI (renderowane z kodu na danych demo; `docs/screenshots/make_screenshots.py`).

| SYSTEM | DOCKER | NET |
|---|---|---|
| ![SYSTEM](docs/screenshots/dashboard-system.png) | ![DOCKER](docs/screenshots/dashboard-docker.png) | ![NET](docs/screenshots/dashboard-net.png) |

| DROP | TREND | STORE |
|---|---|---|
| ![DROP](docs/screenshots/dashboard-drop.png) | ![TREND](docs/screenshots/dashboard-trend.png) | ![STORE](docs/screenshots/dashboard-store.png) |

## Funkcje

- Panel informacji systemowych na żywo (OS, kernel, uptime, pakiety, CPU, pamięć, dysk)
- ASCII logo w stylu Debiana, kolorowane zgodnie ze stanem sprzętu/oprogramowania
- Obciążenie per-rdzeń CPU, paski pamięci/swapu/dysku - kolorowane progowo (zielony → żółty → czerwony)
- Przepustowość sieci (up/down)
- Sprawdzanie dostępności innych maszyn w sieci Tailscale na żywo
- Tabela najbardziej obciążających procesów
- Węzły mesh wykrywane automatycznie z Tailscale (ping, direct / relay, ostatnio widziany)
- Alarmy sprzętowe: niedobór napięcia, throttling, system plików tylko do odczytu
- Strona **DROP**: skrzynka PiterDrop (pliki, zajęte / limit, najstarszy plik i kiedy wygaśnie, ping węzła `pa`)
- Strona **TREND**: temperatura / CPU / pamięć z ostatnich ~2,6 h (tylko w RAM, bez zapisów na SD)
- Strona **STORE**: ilość zapisów na kartę SD (od startu i MB/h), dysk, RAM, tmpfs wymiany; alarm `SDW` przy intensywnych zapisach, `DROP` gdy skrzynka jest prawie pełna
- Alerty na telefon przez [ntfy](https://ntfy.sh) (opcjonalnie, z filtrem szumu, zobacz [Powiadomienia](#powiadomienia-ntfy))
- Auto-wygaszanie po bezczynności i w nocy, restart po awarii, instalacja jedną komendą, zdalny deploy, podgląd na PC
- Panele ze skrótami / szybkimi komendami / historią ostatnich komend
- Autologin ograniczony do `tty1` - pozostałe wirtualne terminale (`Alt`+`F2`..`F6`) zostają nietknięte do normalnej pracy

## Stos technologiczny

- **Raspberry Pi OS Lite (64-bit)** - czysta konsola, bez żadnego serwera graficznego
- **Python 3 + [`rich`](https://github.com/Textualize/rich)** - sam dashboard
- **tmux** - sesja przetrwa rozłączenie SSH
- **systemd** - autologin ograniczony wyłącznie do `tty1` (`tty2`–`tty6` zostają czystym loginem)
- **Tailscale** - dostęp do reszty floty urządzeń, status widoczny na żywo na dashboardzie

## Sprzęt (docelowy)

| | |
|---|---|
| Model | Raspberry Pi 4 Model B |
| Ekran | Dotykowy SPI 3.5" 480×320 |
| Dysk | microSD |
| Sieć | WiFi + sieć Tailscale |

> **Uwaga:** Pi nie ma baterii, więc panel/pole baterii z oryginalnego dashboardu Yogi jest tu
> martwym balastem - `psutil.sensors_battery()` po prostu zwraca `n/a`. Nie zostało jeszcze
> wycięte, skoro layout i tak czeka na przeprojektowanie.

## Instalacja

```bash
./install.sh                 # tryb tmux: autologin na tty1 + tmux (domyślny)
./install.sh --mode kiosk    # dashboard jako usługa systemd, bez tmux
./install.sh --no-apt        # pomiń instalację pakietów
```

`install.sh` jest idempotentny - uruchamiaj go ponownie po każdym `git pull`. Instaluje pakiety,
kopiuje pliki, dopisuje wpisy do profilu i `tmux.conf` tylko raz, dodaje Cię do grup `input` i
`video` (potem zaloguj się ponownie) i nigdy nie nadpisuje Twojego `~/.config/dashboard/config.toml`.
Uruchamiaj jako zwykły użytkownik, nie root; `sudo` jest wołane tam, gdzie trzeba.

Tryb kiosk (`cyberdeck@.service`) uruchamia `dashboard.py` bezpośrednio na `tty1` pod systemd z
`Restart=always` - bez sesji tmux i bez autologinu. Tryb tmux daje trwałą sesję, więc można otworzyć
drugie okno (`Ctrl-b c`) do prawdziwej pracy. Tryby się wykluczają; `install.sh` przełącza je czysto.

## Konfiguracja

Wszystko jest opcjonalne; skopiuj [`config.example.toml`](config.example.toml) do
`~/.config/dashboard/config.toml` (instalator robi to przy pierwszym uruchomieniu) i zmień tylko to,
co potrzebne. Uszkodzony lub brakujący plik oznacza wartości domyślne, a klucz z błędnym typem jest
ignorowany zamiast wywracać dashboard.

| Sekcja | Co ustawia |
|---|---|
| `[display]` | odstępy zmiany strony i odświeżania, pauza auto-rotate po ręcznej zmianie strony |
| `[thresholds]` | progi `[żółty, czerwony]` dla CPU, pamięci, swapu, dysku i temperatury |
| `[mesh]` | odkrywanie węzłów, które pokazywać, statyczna lista awaryjna |
| `[power]` | auto-wygaszanie po bezczynności i tryb nocny (niżej) |
| `[piterdrop]` | strona DROP: kontener, katalog wymiany, limit / czas życia, węzeł, próg ostrzeżenia (`enabled = false` ukrywa stronę) |
| `[history]` | rozdzielczość wykresu TREND (`interval_seconds` na kolumnę) |
| `[store]` | próg alarmu zapisów na SD (`sd_warn_mb_per_hour`) |
| `[notify]` | powiadomienia push ntfy (domyślnie wyłączone) |

## Powiadomienia (ntfy)

Ekran przydaje się tylko wtedy, gdy stoisz obok, więc dashboard potrafi wysyłać alerty na telefon
przez [ntfy](https://ntfy.sh) (compose podróżny uruchamia serwer na porcie 8081):

```toml
[notify]
enabled = true
url = "http://localhost:8081"
topic = "cyberdeck"
```

Zasubskrybuj temat w aplikacji ntfy. Treść to te same napisy, co w czerwonym banerze (`TEMP 82C`,
`DROP 94%`, `SDW 410M/h`, `MESH`, nazwa padniętego kontenera...). Żeby nie było szumu, alert musi
trwać `confirm_ticks` ticków, „wróciło do normy" przychodzi po `clear_ticks` spokojnych tickach,
a ten sam alert nie zadzwoni częściej niż raz na `cooldown_minutes`. Błędy sieci są połykane -
niedziałający ntfy nigdy nie wpływa na ekran.

## Odkrywanie mesh

Strona NET czyta węzły z `tailscale status --json` zamiast z ręcznej listy: pomija samą Pi, pokazuje
najpierw węzły online, ukrywa te nieobecne dłużej niż `hide_offline_days` (dawno wyłączony stary
`rpi` nie zajmuje wiersza), a przy każdym węźle online pokazuje ping i rodzaj połączenia - `direct`
albo `relay <region>`, gdy ruch idzie przez DERP. Węzłów offline nie pingujemy (Tailscale już wie),
a pokazujemy, jak dawno były widziane.

- `names = ["server", "yoga11e"]` zawęża listę do tych węzłów, w tej kolejności.
- Gdy `tailscale` nie odpowiada, strona wraca do wpisów `[[mesh.static]]` i oznacza tytuł `static`;
  hosty są wtedy pingowane po adresie `100.x.y.z`, więc MagicDNS nie jest potrzebny.
- Domyślne wpisy statyczne: `server` `100.99.31.61` (ThinkCentre M715q),
  `orangepipc2` `100.105.75.9` i `yoga11e` `100.115.56.43`.

## Alarmy sprzętowe

Strona SYSTEM pokazuje baner alarmu (i czerwoną zakładkę) dla stanów, które wyglądają jak awaria
softu, a nią nie są:

- `UNDERVOLT`, `THROTTLED`, `FREQCAP`, `TEMPLIMIT` - bieżące flagi firmware'u Pi (`get_throttled`
  z sysfs, `vcgencmd` jako zapas). Typowa przyczyna: słaby zasilacz.
- `RO-FS` - system plików root przeszedł w tryb tylko do odczytu, zwykle przez błędy karty SD.
- Zdarzenia z okresu od startu, które już nie trwają, są żółtą notką `since boot: UV THR`, a nie alarmem.

Razem z alarmami temperatury, dysku i Dockera każdy problem daje czerwoną zakładkę.

## Malinka

Malinka na stronie SYSTEM jest wskaźnikiem stanu, a nie tylko ozdobą. Przerysowuje się ok. czterech
razy na sekundę (tylko sprite - dane nadal są próbkowane co tick) i reaguje na:

| Sytuacja | Co robi |
|---|---|
| Obciążenie CPU | liście "oddychają" - wolno w spoczynku, szybciej od 40%, żółkną od 80% |
| Temperatura od progu ostrzegawczego | po boku spływają krople potu; od progu krytycznego dwie krople, drży, a owoc miga czerwono-żółto |
| Niedobór napięcia | pestki migoczą jak żarówka na słabym zasilaczu, co szósta klatka pełne zgaszenie |
| System plików tylko do odczytu | przez owoc biegnie pęknięcie |
| Wszystkie węzły mesh offline | blednie i pojawia się migające `?` |
| Kontener `SICK` / `EXIT` | prawy bok jest nadgryziony |
| Ruch sieciowy | z prawej odpadają pestki, im większy ruch, tym więcej |
| Noc (`sleep_from`..`sleep_to`) | zasypia: liście opadają, oczy się zamykają, unoszą się `z z Z` - chyba że coś z powyższych jest nie tak |
| Dotyk | dotknięcie malinki daje podskok i mrugnięcie |

Dotknięcie malinki **nie** zmienia strony (leży w prawej trzeciej części ekranu); żeby zmienić
stronę, dotknij gdziekolwiek indziej w tej części albo przesuń palcem. Sekcja `[raspberry]` w
`config.toml` wyłącza animacje (`animate = false` zostawia tylko kolory liści), zmienia `fps`, okno
snu i podskok. Wszystko używa znaków bezpiecznych dla CP437; krople potu to jedyny cyjan na ekranie.

## Dotyk: strony i wygaszanie

Dotknięcie ekranu gasi go (animacja gasnącej lampy CRT; podświetlenie jest przygaszane, jeśli
sprzęt udostępnia `/sys/class/backlight`), kolejne dotknięcie wybudza - pierwsze dotknięcie
wygaszonego ekranu tylko wybudza. `screen_fade.py` sam znajduje panel dotykowy po nazwie
zawierającej `touch`; inne urządzenie wymuszasz przez `SCREEN_FADE_TOUCH` (a framebuffer przez
`SCREEN_FADE_FB`). Tapnięcie lewej/prawej części ekranu przełącza strony, środek gasi/wybudza;
swipe w lewo/prawo też zmienia stronę, a długie przytrzymanie blokuje/odblokowuje stronę.
Po ręcznym wyborze auto-rotate pauzuje na minutę. Gdy osie dotyku są zamienione:
`SCREEN_FADE_TAP_AXIS=y`, a przy odwróconej osi `SCREEN_FADE_TAP_INVERT=1`. Kalibracja:
`python3 screen_fade.py --tap-test` pokazuje strefę i współrzędne dotknięcia.

Na ekranach bez sterowanego podświetlenia (typowe SPI) wybudzenie jest mimo to płynne: paleta 16
kolorów konsoli jest ustawiana na czerń, dashboard rysuje pierwszą klatkę, a kolory narastają
z powrotem (~0,6 s). Zapis idzie prosto do `/dev/tty1`, więc tmux nie przeszkadza; konsolę można
zmienić przez `SCREEN_FADE_TTY`. Paleta jest zawsze przywracana przy wyjściu.

Auto-wygaszanie: przy `[power] idle_off_seconds = 300` ekran gaśnie (tak samo jak po dotyku) po pięciu minutach bez
dotyku. `night_start = "23:00"`, `night_end = "07:00"` wyznaczają okno nocne, w którym gaśnie już po
`night_idle_seconds` (okno może przechodzić przez północ). Każde dotknięcie budzi ekran i od niego
liczy się czas od nowa.

## Niezawodność

- **Restart po awarii.** W trybie tmux dashboard działa pod `run-dashboard.sh`: po crashu wstaje po
  2 s (po 30 s, jeśli ginie co chwilę), a ślady wyjątków trafiają do
  `~/.local/state/cyberdeck/crash.log` (log sam się przycina), nie na ekran, gdzie zepsułyby
  rysowanie. Czyste wyjście (Ctrl-C) zostawia powłokę. W trybie kiosk robi to systemd; logi:
  `journalctl -u cyberdeck@<user>`.
- **Zdalny deploy** z komputera, np. przez Tailscale:

  ```bash
  ./deploy.sh user@pi-host         # albo: CYBERDECK_HOST=user@pi-host ./deploy.sh
  ./deploy.sh --dry-run user@pi-host
  ```

  Kopiuje pliki, uruchamia `py_compile` **na Pi** i dopiero potem restartuje dashboard, więc błąd
  składni nigdy nie zamieni działającego ekranu w pętlę crashy. `config.toml` nie jest wysyłany -
  należy do urządzenia.
- **Podgląd bez Pi.** `python preview.py` renderuje strony w tym samym budżecie 60x20 co ekran SPI
  (`--page net`, `--svg shot` dla plików SVG), na prawdziwych danych maszyny, na której go uruchamiasz.
  Przydatne do sprawdzenia layoutu przed deployem.

Konfiguracja ekranu SPI (sterownik wyświetlacza, kalibracja dotyku) jest otwartym zadaniem - nie
jest jeszcze objęta przez `install.sh`.

## PiterDrop - wymiana plików

Wymiana plików w stylu AirDrop po tailnecie (copyparty, PWA, wznawiane wysyłanie) mieszka teraz
w osobnym repozytorium: **PiterDrop** (`pi0trdotsys/PiterDrop`).

## Architektura

```
    raspberrypi4 (tty1, ekran SPI)
             |
        sesja tmux
             |
        dashboard.py
             |
       sieć Tailscale
     /       |        \
 server   orangepipc2  yoga11e
(ThinkCentre)
```

## Status projektu

Stabilny / niska aktywność (projekt nadal oznaczony jako praca w toku, patrz wyżej).

## Licencja

MIT - zobacz [LICENSE](LICENSE).
