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
- No screenshots yet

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

## Features

- Live system info panel (OS, kernel, uptime, packages, CPU, memory, disk)
- Debian-style ASCII logo, colored to match hardware/software state
- Per-core CPU load, memory/swap/disk bars - all threshold-colored (green → yellow → red)
- Network throughput (up/down)
- Live reachability check for other machines on the Tailscale mesh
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
# edit the username inside getty-override.conf first
sudo systemctl daemon-reload
sudo systemctl restart getty@tty1
```

Edit `dashboard.py` to point the Tailscale host variables at whatever hostnames show up in
`tailscale status` for your own mesh (a MagicDNS name or the `100.x.y.z` address works).

Touching the screen turns it off (a CRT power-off animation; the backlight is dimmed when the
hardware exposes `/sys/class/backlight`), the next touch wakes it - the first touch of a blank
screen only wakes it. `screen_fade.py` finds the touch panel by a name containing `touch`;
override it with `SCREEN_FADE_TOUCH` (and the framebuffer with `SCREEN_FADE_FB`). Tapping the
left/right third of the screen flips pages, the centre blanks/wakes; swiping left/right also
flips pages and a long press locks/unlocks the page. After a manual pick auto-rotation pauses
for a minute. If the touch axes are swapped use `SCREEN_FADE_TAP_AXIS=y`, and for an inverted
axis `SCREEN_FADE_TAP_INVERT=1`. Calibration: `python3 screen_fade.py --tap-test` prints the
zone and coordinates of each touch.

SPI screen setup and the compact-layout redesign are tracked as open work - not covered by the
install steps above yet.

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
 pc   orangepipc2  yoga11e
(ThinkCentre)
```

## Project status

Stable / low activity (the build is still marked work in progress, see above).

## License

MIT - see [LICENSE](LICENSE).
