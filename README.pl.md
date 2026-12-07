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
- Brak zrzutów ekranu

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

## Funkcje

- Panel informacji systemowych na żywo (OS, kernel, uptime, pakiety, CPU, pamięć, dysk)
- ASCII logo w stylu Debiana, kolorowane zgodnie ze stanem sprzętu/oprogramowania
- Obciążenie per-rdzeń CPU, paski pamięci/swapu/dysku - kolorowane progowo (zielony → żółty → czerwony)
- Przepustowość sieci (up/down)
- Sprawdzanie dostępności innych maszyn w sieci Tailscale na żywo
- Tabela najbardziej obciążających procesów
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
sudo apt install -y python3-rich python3-psutil tmux figlet cmatrix curl

mkdir -p ~/.config/dashboard ~/.config/tmux
cp dashboard.py       ~/.config/dashboard/dashboard.py
cp screen_fade.py     ~/.config/dashboard/screen_fade.py
cp tmux.conf          ~/.config/tmux/tmux.conf
cp boot.sh            ~/.config/tmux/boot.sh
cp session.sh         ~/.config/tmux/session.sh
chmod +x ~/.config/dashboard/dashboard.py ~/.config/tmux/*.sh
echo "source-file ~/.config/tmux/tmux.conf" >> ~/.tmux.conf

cat profile-snippet.sh >> ~/.bash_profile

sudo mkdir -p /etc/systemd/system/getty@tty1.service.d
sudo cp getty-override.conf /etc/systemd/system/getty@tty1.service.d/override.conf
# najpierw popraw nazwę użytkownika wewnątrz getty-override.conf
sudo systemctl daemon-reload
sudo systemctl restart getty@tty1
```

Zmień w `dashboard.py` zmienne z nazwami hostów Tailscale na te, jakie pokazuje `tailscale status`
w Twojej własnej sieci (można wpisać nazwę z MagicDNS albo adres `100.x.y.z`).

Dotknięcie ekranu gasi go (animacja gasnącej lampy CRT; podświetlenie jest przygaszane, jeśli
sprzęt udostępnia `/sys/class/backlight`), kolejne dotknięcie wybudza - pierwsze dotknięcie
wygaszonego ekranu tylko wybudza. `screen_fade.py` sam znajduje panel dotykowy po nazwie
zawierającej `touch`; inne urządzenie wymuszasz przez `SCREEN_FADE_TOUCH` (a framebuffer przez
`SCREEN_FADE_FB`). Tapnięcie lewej/prawej części ekranu przełącza strony, środek gasi/wybudza;
swipe w lewo/prawo też zmienia stronę, a długie przytrzymanie blokuje/odblokowuje stronę.
Po ręcznym wyborze auto-rotate pauzuje na minutę. Gdy osie dotyku są zamienione:
`SCREEN_FADE_TAP_AXIS=y`, a przy odwróconej osi `SCREEN_FADE_TAP_INVERT=1`. Kalibracja:
`python3 screen_fade.py --tap-test` pokazuje strefę i współrzędne dotknięcia.

Konfiguracja ekranu SPI i przeprojektowanie na kompaktowy layout są otwartymi zadaniami - nie są
jeszcze objęte powyższymi krokami instalacji.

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
 pc   orangepipc2  yoga11e
(ThinkCentre)
```

## Status projektu

Stabilny / niska aktywność (projekt nadal oznaczony jako praca w toku, patrz wyżej).

## Licencja

MIT - zobacz [LICENSE](LICENSE).
