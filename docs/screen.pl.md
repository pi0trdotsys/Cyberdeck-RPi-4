# Ekran i dotyk

[English](screen.md) · Polski

Ta strona opisuje konfigurację ekranu dotykowego SPI 3,5″ 480×320 (MPI3501) na Raspberry Pi 4 z Raspberry Pi OS opartym na Debianie 13 (trixie). `install.sh` nic z tego nie robi.

## Sterownik ekranu

Panel używa overlaya `tft35a`. Te linie zostały dopisane na końcu `/boot/firmware/config.txt`, a reszta pliku pozostała bez zmian:

```
dtparam=spi=on
dtoverlay=tft35a:rotate=90
```

Dwa parametry w `cmdline.txt` przenoszą konsolę na panel i ustawiają czytelny font, co daje siatkę 60×20 znaków:

```
fbcon=map:10 fbcon=font:VGA8x16
```

Pasek statusu tmux jest wyłączony w [`tmux.conf`](../tmux.conf), bo zabrałby jeden z 20 wierszy i uciął dół dashboardu.

> [!WARNING]
> Jeśli masz inny panel SPI 3,5″ z `goodtft/LCD-show`, na Bookwormie i Trixie nie uruchamiaj jego skryptu
> instalacyjnego wprost. Podmienia on cały `config.txt` własnym, starym szablonem. Na tym sprzęcie usunąłby
> `arm_64bit=1`, `dtoverlay=vc4-kms-v3d` i inne ustawienia. Weź sam plik overlaya
> (`usr/<nazwa>-overlay.dtb`) i dopisz ręcznie dwie lub trzy potrzebne linie.

## Dotyk

`screen_fade.py` używa pierwszego urządzenia wejściowego, które ma `touch` w nazwie. Użytkownik musi być w grupach `input` i `video`, o co dba `install.sh`.

Do kalibracji uruchom to polecenie i dotykaj ekranu. Wypisuje strefę i współrzędne każdego dotknięcia:

```bash
python3 screen_fade.py --tap-test
```

| Zmienna | Co zmienia |
|---|---|
| `SCREEN_FADE_TOUCH` | urządzenie dotykowe, gdy automatyczny wybór jest zły |
| `SCREEN_FADE_FB` | framebuffer ekranu |
| `SCREEN_FADE_TAP_AXIS=y` | zamienia osie |
| `SCREEN_FADE_TAP_INVERT=1` | odwraca oś |
| `SCREEN_FADE_TTY` | konsola, na której zmieniają się kolory, domyślnie `/dev/tty1` |

## Gaszenie ekranu

Dotknięcie środka gasi ekran z animacją starego telewizora. Podświetlenie przygasa, jeśli sprzęt udostępnia `/sys/class/backlight`. Pierwsze dotknięcie ciemnego ekranu tylko go budzi.

Ekran może też gasnąć sam. Obie opcje są domyślnie wyłączone i znajdują się w sekcji `[power]` pliku `config.toml`:

| Ustawienie | Znaczenie |
|---|---|
| `idle_off_seconds = 300` | gaśnie po pięciu minutach bez dotyku |
| `night_start = "23:00"`, `night_end = "07:00"` | godziny nocne; mogą przechodzić przez północ |
| `night_idle_seconds = 30` | w nocy ekran gaśnie po tylu sekundach |

Każde dotknięcie budzi ekran i od niego czas liczy się od nowa.

## Płynne wybudzanie bez podświetlenia

Większość paneli SPI nie ma sterowanego podświetlenia. Paleta konsoli (16 kolorów) jest najpierw ustawiana na czerń, dashboard rysuje pierwszą klatkę, a potem kolory wracają w około 0,6 sekundy. Zapis idzie prosto do konsoli, więc tmux nie przeszkadza. Przy zamykaniu programu paleta jest zawsze przywracana.
