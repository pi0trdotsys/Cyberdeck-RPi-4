# Screen and touch setup

English · [Polski](screen.pl.md)

This page describes how the 3.5″ 480×320 SPI touchscreen (MPI3501) was set up on a Raspberry Pi 4 with Raspberry Pi OS based on Debian 13 (trixie). `install.sh` does not do any of this.

## Screen driver

The panel uses the `tft35a` overlay. These lines were added at the end of `/boot/firmware/config.txt`; the rest of the file stayed as it was:

```
dtparam=spi=on
dtoverlay=tft35a:rotate=90
```

Two parameters in `cmdline.txt` move the console to the panel and set a readable font, which gives a grid of 60×20 characters:

```
fbcon=map:10 fbcon=font:VGA8x16
```

The tmux status bar is off in [`tmux.conf`](../tmux.conf), because it would take one of the 20 lines and cut off the bottom of the dashboard.

> [!WARNING]
> If you use another 3.5″ SPI panel with `goodtft/LCD-show`, do not run its install script as it is on Bookworm or
> Trixie. It replaces the whole `config.txt` with its own old template. On this hardware that would have removed
> `arm_64bit=1`, `dtoverlay=vc4-kms-v3d` and other settings. Take only the overlay file
> (`usr/<name>-overlay.dtb`) and add the two or three needed lines by hand.

## Touch

`screen_fade.py` uses the first input device with `touch` in its name. The user must be in the `input` and `video` groups, which `install.sh` takes care of.

To calibrate, run this and touch the screen. It prints the zone and the coordinates of each touch:

```bash
python3 screen_fade.py --tap-test
```

| Variable | What it changes |
|---|---|
| `SCREEN_FADE_TOUCH` | touch device, when the automatic choice is wrong |
| `SCREEN_FADE_FB` | framebuffer of the screen |
| `SCREEN_FADE_TAP_AXIS=y` | swaps the axes |
| `SCREEN_FADE_TAP_INVERT=1` | reverses the axis |
| `SCREEN_FADE_TTY` | console used for the colour fade, `/dev/tty1` by default |

## Turning the screen off

Tapping the middle of the screen turns it off with an old TV animation. The backlight dims if the hardware has `/sys/class/backlight`. The first touch of a dark screen only wakes it.

It can also happen by itself. Both options are off by default and live in the `[power]` section of `config.toml`:

| Setting | Meaning |
|---|---|
| `idle_off_seconds = 300` | off after five minutes without a touch |
| `night_start = "23:00"`, `night_end = "07:00"` | night hours; they may cross midnight |
| `night_idle_seconds = 30` | at night the screen goes off after this many seconds |

Every touch wakes the screen and starts the time again.

## Smooth wake-up without a backlight

Most SPI panels have no controllable backlight. The console palette (16 colours) is set to black first, the dashboard draws its first frame, and then the colours come back in about 0.6 seconds. This is written straight to the console, so tmux does not get in the way. The palette is always restored when the program ends.
