<div align="center">

# Cyberdeck RPi 4

**Minimalist TTY dashboard turning a Raspberry Pi 4 into a cyberdeck · Minimalistyczny dashboard TTY zmieniający Raspberry Pi 4 w cyberdeck**

A headless Raspberry Pi 4, stripped down to a pure-terminal dashboard.

No X11. No Wayland. No desktop environment. Just `tty1`, `tmux`, and Python.

🇬🇧 English · [🇵🇱 Polski](README.pl.md)

[![Raspberry Pi OS](https://img.shields.io/badge/Raspberry_Pi_OS-Lite_64--bit-A22846?style=flat-square&logo=raspberrypi&logoColor=white)](https://www.raspberrypi.com/software/)
[![Python](https://img.shields.io/badge/Python-3-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![tmux](https://img.shields.io/badge/tmux-persistent_session-1BB91F?style=flat-square&logo=tmux&logoColor=white)](https://github.com/tmux/tmux)
[![Tailscale](https://img.shields.io/badge/Tailscale-mesh_networking-4B5BFF?style=flat-square&logo=tailscale&logoColor=white)](https://tailscale.com/)
[![License](https://img.shields.io/github/license/pi0trdotsys/Cyberdeck-RPi-4?style=flat-square)](LICENSE)

</div>

---

## ⚠️ Work in progress

This repo is a fork-in-progress of [`Cyberdeck-Yoga-11e`](https://github.com/pi0trdotsys/Cyberdeck-Yoga-11e),
adapted for a Raspberry Pi 4 driving a **3.5" 480×320 SPI touchscreen** instead of a laptop panel.

What's done:
- Base OS flashed via Raspberry Pi Imager (SSH + WiFi + hostname preconfigured), running
  Raspberry Pi OS / Debian 13 (trixie)
- SPI touchscreen (MPI3501 / `tft35a` overlay) confirmed working: `dtparam=spi=on` +
  `dtoverlay=tft35a:rotate=90` appended to `/boot/firmware/config.txt` (existing config preserved,
  not overwritten - see note below if you're using `goodtft/LCD-show` yourself), console mapped
  onto the panel's framebuffer via `fbcon=map:10`, font forced to VGA 8x16 via
  `fbcon=font:VGA8x16` in `cmdline.txt` for a readable **60×20** character grid
- `dashboard.py` rewritten for the 60×20 grid as **three auto-rotating pages** (6s each):
  **SYSTEM** (big CPU% readout + pixel-art raspberry, cores, temp, mem/swap/disk),
  **DOCKER** (running-container count + container list), **NET** (downlink rate, throughput
  history, Tailscale mesh reachability, LAN/TS addresses). Headline metric on each page is drawn
  with 5-row block digits - bigger glyphs without shrinking the usable grid
- tmux status bar turned **off** in `tmux.conf`: it reserved a row, leaving only 60×19, which
  silently cut the dashboard's last line

What's **not** done yet:
- The rewritten `dashboard.py` hasn't been visually verified end-to-end on the actual device yet
  (screen/font/overlay were verified independently of the final dashboard render)
- Real-device photos (the screenshots below are rendered from the live code with demo data)

> **If you're adapting a different generic 3.5" SPI panel via `goodtft/LCD-show`:** don't run the
> install script as-is on Bookworm/Trixie. It replaces the entire `config.txt` with its own
> bundled legacy template rather than appending to yours - on this hardware that would have
> dropped `arm_64bit=1`, `dtoverlay=vc4-kms-v3d`, and other settings already in place. Pull just
> the overlay blob (`usr/<name>-overlay.dtb`) and append the two or three relevant lines by hand
> instead.

Track progress before relying on anything below as a finished setup.

## What this is (target state)

`Cyberdeck-RPi-4` turns a Raspberry Pi 4 into a dedicated, always-on terminal console - a live
system dashboard that boots directly into a full-screen `tty1` on a small SPI display, no login
prompt, no graphical stack.

## Screenshots

The six dashboard pages at the SPI screen's 60x20 budget (rendered from the live code on demo data; `docs/screenshots/make_screenshots.py`).

| SYSTEM | DOCKER | NET |
|---|---|---|
| ![SYSTEM](docs/screenshots/dashboard-system.png) | ![DOCKER](docs/screenshots/dashboard-docker.png) | ![NET](docs/screenshots/dashboard-net.png) |

| DROP | TREND | STORE |
|---|---|---|
| ![DROP](docs/screenshots/dashboard-drop.png) | ![TREND](docs/screenshots/dashboard-trend.png) | ![STORE](docs/screenshots/dashboard-store.png) |

## Features

- Live system info panel (OS, kernel, uptime, packages, CPU, memory, disk)
- Debian-style ASCII logo, colored to match hardware/software state
- Per-core CPU load, memory/swap/disk bars - all threshold-colored (green → yellow → red)
- Network throughput (up/down)
- Live reachability check for other machines on the Tailscale mesh
- Mesh nodes discovered automatically from Tailscale (ping, direct / relay, last seen)
- Hardware alerts: undervoltage, throttling, read-only filesystem
- **DROP** page: PiterDrop inbox (files, used / limit, oldest file and when it expires, node `pa` ping)
- **TREND** page: temperature / CPU / memory over the last ~2.6 h (RAM only, no SD writes)
- **STORE** page: SD-card write volume (since boot and MB/h), root disk, RAM, drop tmpfs; alarm `SDW` on heavy writes, `DROP` when the inbox is nearly full
- Alerts pushed to your phone via [ntfy](https://ntfy.sh) (opt-in, debounced, see [Notifications](#notifications-ntfy))
- Idle / night auto-off, crash recovery, one-command install and remote deploy, PC preview
- Top processes table
- Shortcuts / quick-commands / recent-commands reference panels
- Autologin scoped to `tty1` - other virtual terminals (`Alt`+`F2`..`F6`) stay untouched for normal work

## Tech stack

- **Raspberry Pi OS Lite (64-bit)** - pure console, no display server at all
- **Python 3 + [`rich`](https://github.com/Textualize/rich)** - the dashboard itself
- **tmux** - persistent session, survives SSH disconnects
- **systemd** - autologin scoped to `tty1` only (`tty2`–`tty6` stay clean logins)
- **Tailscale** - mesh access to the rest of the fleet, status shown live on the dashboard

## Hardware (target)

| | |
|---|---|
| Model | Raspberry Pi 4 Model B |
| Display | 3.5" 480×320 SPI touchscreen |
| Storage | microSD |
| Network | WiFi + Tailscale mesh |

> **Note:** a Pi has no battery, so the battery panel/field from the original Yoga dashboard is
> effectively dead weight here - `psutil.sensors_battery()` just returns `n/a`. It hasn't been
> ripped out yet since the layout is getting redesigned anyway.

## Getting started

```bash
./install.sh                 # tmux mode: autologin on tty1 + tmux (default)
./install.sh --mode kiosk    # dashboard as a systemd service, no tmux
./install.sh --no-apt        # skip package installation
```

`install.sh` is idempotent - run it again after every `git pull`. It installs the packages, copies
the files, adds the profile / `tmux.conf` entries only once, adds you to the `input` and `video`
groups (log in again afterwards) and never overwrites your `~/.config/dashboard/config.toml`.
Run it as your normal user, not root; it calls `sudo` where needed.

Kiosk mode (`cyberdeck@.service`) runs `dashboard.py` directly on `tty1` under systemd with
`Restart=always` - no tmux session and no autologin. Tmux mode keeps a persistent session, so you
can open a second window (`Ctrl-b c`) for real work. The two modes exclude each other;
`install.sh` switches cleanly between them.

## Configuration

Everything is optional; copy [`config.example.toml`](config.example.toml) to
`~/.config/dashboard/config.toml` (the installer does it on first run) and change only what you
need. A broken or missing file falls back to defaults, and a wrongly typed key is ignored rather
than crashing the dashboard.

| Section | What it controls |
|---|---|
| `[display]` | page / refresh intervals, auto-rotate pause after a manual page change |
| `[thresholds]` | `[yellow, red]` limits for CPU, memory, swap, disk and temperature |
| `[mesh]` | node discovery, which nodes to show, static fallback list |
| `[power]` | idle auto-off and night mode (see below) |
| `[piterdrop]` | DROP page: container, drop path, capacity / lifetime, node, warning level (`enabled = false` hides the page) |
| `[history]` | TREND chart resolution (`interval_seconds` per column) |
| `[store]` | SD write alarm threshold (`sd_warn_mb_per_hour`) |
| `[notify]` | ntfy push alerts (off by default) |

## Notifications (ntfy)

The screen is only useful when you're standing next to it, so the dashboard can push alerts to your
phone through [ntfy](https://ntfy.sh) (the travel compose file runs a server on port 8081):

```toml
[notify]
enabled = true
url = "http://localhost:8081"
topic = "cyberdeck"
```

Subscribe to the topic in the ntfy app. The messages are the same strings as the red banner
(`TEMP 82C`, `DROP 94%`, `SDW 410M/h`, `MESH`, a dead container name...). To avoid noise an alert must
persist for `confirm_ticks` ticks, it is announced as resolved after `clear_ticks` quiet ticks,
and the same alert is never sent more than once per `cooldown_minutes`. Network errors are
swallowed - a down ntfy server never affects the screen.

## Mesh discovery

The NET page reads the nodes from `tailscale status --json` instead of a hand-written list: it
skips the Pi itself, shows online nodes first, hides nodes that have been gone for more than
`hide_offline_days` (a long-dead old `rpi` doesn't take a row), and for each online node shows the
ping plus the connection type - `direct`, or `relay <region>` when traffic goes through DERP.
Offline nodes aren't pinged (Tailscale already knows) and show how long ago they were last seen.

- `names = ["server", "yoga11e"]` pins the list to those nodes, in that order.
- If `tailscale` doesn't answer, the page falls back to the `[[mesh.static]]` entries and marks the
  title `static`; hosts are then pinged by their `100.x.y.z` address, so MagicDNS isn't needed.
- The default static entries are `server` `100.99.31.61` (ThinkCentre M715q),
  `orangepipc2` `100.105.75.9` and `yoga11e` `100.115.56.43`.

## Hardware alerts

The SYSTEM page raises an alert banner (and marks the tab red) for conditions that look like a
software fault but aren't:

- `UNDERVOLT`, `THROTTLED`, `FREQCAP`, `TEMPLIMIT` - live flags from the Pi firmware
  (`get_throttled`, read from sysfs, `vcgencmd` as a fallback). Typical cause: a weak power supply.
- `RO-FS` - the root filesystem has been remounted read-only, the usual result of SD card errors.
- Events that happened since boot but aren't active any more show as a yellow
  `since boot: UV THR` note instead of an alarm.

Together with the existing temperature, disk and Docker alerts, anything wrong gets a red tab.

## The raspberry

The raspberry on the SYSTEM page is a status indicator, not just decoration. It redraws about four
times a second (only the sprite - the data is still sampled every tick) and reacts to:

| Situation | What it does |
|---|---|
| CPU load | leaves "breathe" - slowly when idle, faster from 40%, yellow from 80% |
| Temperature from the warn threshold | sweat drops run down its side; from the hot threshold two drops, it shakes and the fruit blinks red/yellow |
| Undervoltage | the seeds flicker like a bad bulb, with a full blackout every sixth frame |
| Read-only filesystem | a crack runs down the fruit |
| All mesh nodes offline | it fades and a blinking `?` appears |
| Container `SICK` / `EXIT` | the right side is bitten off |
| Network traffic | seeds fall off the right side, more of them the busier the link |
| Night (`sleep_from`..`sleep_to`) | it falls asleep: leaves droop, eyes close, `z z Z` float up - unless something above is wrong |
| Touch | tapping the raspberry makes it jump and wink |

Tapping the raspberry does **not** flip the page (it sits in the right-hand third of the screen);
tap anywhere else in that third, or swipe, to change page. `[raspberry]` in `config.toml` switches
the animations off (`animate = false` keeps only the leaf colours), changes `fps`, the sleep window
and the poke. Everything uses CP437-safe glyphs; the sweat is the only cyan on screen.

## Touch: pages and screen off

Touching the screen turns it off (a CRT power-off animation; the backlight is dimmed when the
hardware exposes `/sys/class/backlight`), the next touch wakes it - the first touch of a blank
screen only wakes it. `screen_fade.py` finds the touch panel by a name containing `touch`;
override it with `SCREEN_FADE_TOUCH` (and the framebuffer with `SCREEN_FADE_FB`). Tapping the
left/right third of the screen flips pages, the centre blanks/wakes; swiping left/right also
flips pages and a long press locks/unlocks the page. After a manual pick auto-rotation pauses
for a minute. If the touch axes are swapped use `SCREEN_FADE_TAP_AXIS=y`, and for an inverted
axis `SCREEN_FADE_TAP_INVERT=1`. Calibration: `python3 screen_fade.py --tap-test` prints the
zone and coordinates of each touch.

On panels without a controllable backlight (typical SPI screens) the wake-up is smooth anyway: the
console's 16-colour palette is set to black, the dashboard draws its first frame, and the colours
then ramp back up (~0.6 s). It is written straight to `/dev/tty1`, so tmux doesn't interfere; the
console can be overridden with `SCREEN_FADE_TTY`. The palette is always restored on exit.

Auto-off: with `[power] idle_off_seconds = 300` the screen turns off (same animation as a tap) after five minutes without a
touch. `night_start = "23:00"`, `night_end = "07:00"` define a night window where it turns off after
only `night_idle_seconds` (windows may cross midnight). Any touch wakes it, and the timer starts
again from that touch.

## Reliability

- **Crash recovery.** In tmux mode the dashboard runs under `run-dashboard.sh`: after a crash it
  restarts after 2 s (30 s if it keeps dying within seconds), and tracebacks go to
  `~/.local/state/cyberdeck/crash.log` (trimmed automatically) instead of the screen, where they
  would wreck the display. Quitting cleanly (Ctrl-C) drops you to a shell. In kiosk mode systemd does
  the same; use `journalctl -u cyberdeck@<user>`.
- **Remote deploy** from your PC, e.g. over Tailscale:

  ```bash
  ./deploy.sh user@pi-host         # or: CYBERDECK_HOST=user@pi-host ./deploy.sh
  ./deploy.sh --dry-run user@pi-host
  ```

  It copies the files, runs `py_compile` **on the Pi** and only then restarts the dashboard, so a
  syntax error never replaces a working screen with a crash loop. `config.toml` is not sent - it
  belongs to the device.
- **Preview without a Pi.** `python preview.py` renders the pages at the same 60x20 budget as the
  SPI screen (`--page net`, `--svg shot` for SVG files), using real data from the machine you run
  it on. Handy for checking layout changes before deploying.

SPI screen setup (display driver, touch calibration) is tracked as open work - not covered by
`install.sh` yet.

## PiterDrop - file drop

The AirDrop-style file drop for the tailnet (copyparty, PWA, resumable uploads) now lives in its own
repository: **PiterDrop** (`pi0trdotsys/PiterDrop`).

## Architecture

```
      raspberrypi4 (tty1, SPI screen)
             |
        tmux session
             |
        dashboard.py
             |
      Tailscale mesh
     /       |        \
 server   orangepipc2  yoga11e
(ThinkCentre)
```

## Project status

Stable / low activity (the build is still marked work in progress, see above).

## License

MIT - see [LICENSE](LICENSE).
