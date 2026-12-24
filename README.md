<div align="center">

# Cyberdeck RPi 4

**Turns a Raspberry Pi 4 with a 3.5″ touchscreen into an always-on terminal that shows the health of your Pi and your network.**

🇬🇧 English · [🇵🇱 Polski](README.pl.md)

[![CI](https://github.com/pi0trdotsys/Cyberdeck-RPi-4/actions/workflows/ci.yml/badge.svg)](https://github.com/pi0trdotsys/Cyberdeck-RPi-4/actions/workflows/ci.yml)
![Raspberry Pi OS Lite](https://img.shields.io/badge/Raspberry_Pi_OS-Lite_64--bit-A22846?logo=raspberrypi&logoColor=white)
![Python 3](https://img.shields.io/badge/Python-3-3776AB?logo=python&logoColor=white)
[![License](https://img.shields.io/github/license/pi0trdotsys/Cyberdeck-RPi-4)](LICENSE)

[Install](#getting-started) · [Screen and touch setup](docs/screen.md) · [Report a problem](https://github.com/pi0trdotsys/Cyberdeck-RPi-4/issues)

</div>

Plug in the Pi and it starts straight into a full-screen dashboard on its small display. There is no login prompt and no graphical desktop, just `tty1`, `tmux` and Python. A pixel raspberry shows at a glance how the machine feels.

It is a sibling of [Cyberdeck-Yoga-11e](https://github.com/pi0trdotsys/Cyberdeck-Yoga-11e), redesigned for a screen of only 60×20 characters.

> [!NOTE]
> Work in progress. The screen and the dashboard were checked separately, but the finished dashboard has not been verified on the real device yet. See [Project status](#project-status).

## Screenshots

| SYSTEM | DOCKER | NET |
|:---:|:---:|:---:|
| <img src="docs/screenshots/dashboard-system.png" alt="SYSTEM page: CPU load in large digits, a pixel raspberry, and memory, swap and disk bars" width="280"> | <img src="docs/screenshots/dashboard-docker.png" alt="DOCKER page: number of running containers and their list" width="280"> | <img src="docs/screenshots/dashboard-net.png" alt="NET page: download speed in large digits, traffic history and Tailscale machines" width="280"> |
| Load, temperature, memory, disk | Containers and top processes | Traffic and other machines |

Rendered by the real code with sample data ([`make_screenshots.py`](docs/screenshots/make_screenshots.py)).

## Features

- **Three pages that change by themselves** every 6 seconds. A page with a problem stays twice as long and gets a red tab.
- **Readable from across the desk.** The main number on each page is five lines tall.
- **A raspberry with moods.** It breathes with the CPU load, sweats when hot and falls asleep at night.
- **Hardware alerts** for a weak power supply, throttling and an SD card that turned read-only.
- **Your other machines at a glance.** Tailscale nodes are found automatically, with ping, connection type and when they were last seen.
- **Touch control.** Tap the sides or swipe to change the page, tap the middle to turn the screen off.
- **Screen off when idle and at night,** with an old TV animation.
- **Recovers by itself.** After a crash the dashboard restarts, and the error goes to a log instead of the screen.
- **One command to install and one to deploy** from your computer. A syntax error never replaces a working screen.
- **Preview without a Pi,** in the same 60×20 size.

## Getting started

### What you need

- Raspberry Pi 4 with Raspberry Pi OS Lite (64-bit) and a working 3.5″ 480×320 screen. [Screen and touch setup](docs/screen.md) describes how mine was set up; `install.sh` does not do it.
- Python 3.11 or newer if you want to use the settings file. Older versions run with the defaults.
- Optional: Tailscale for the NET page and Docker for the DOCKER page. Install them yourself.

### Install

```bash
git clone https://github.com/pi0trdotsys/Cyberdeck-RPi-4.git
cd Cyberdeck-RPi-4
./install.sh                 # tmux mode: automatic login on tty1 and tmux (default)
./install.sh --mode kiosk    # or: dashboard as a systemd service, without tmux
./install.sh --no-apt        # skip installing packages
```

Run it as your normal user, not as root; it calls `sudo` where needed. It adds you to the `input` and `video` groups, so log in again afterwards.

| Mode | Best for |
|---|---|
| tmux | You also want to work on the Pi: open a second window with `Ctrl-b c`. The session survives a dropped SSH connection |
| kiosk | The Pi only shows the dashboard. systemd restarts it, and there is no automatic login |

The modes exclude each other, and `install.sh` switches between them. Other consoles (`Alt`+`F2` to `F6`) stay normal in both.

### Update

`install.sh` is safe to run again. It never overwrites your `config.toml`.

```bash
git pull && ./install.sh
```

Or send the files from your computer, for example over Tailscale:

```bash
./deploy.sh --dry-run user@pi-host   # show what would be sent
./deploy.sh user@pi-host             # or set CYBERDECK_HOST=user@pi-host
```

It copies the files, checks their syntax on the Pi and only then restarts the dashboard.

### Preview without a Pi

```bash
pip install rich psutil
python preview.py               # all pages in the terminal
python preview.py --page net    # one page
python preview.py --svg shot    # save as SVG files
```

The preview uses real data from the computer you run it on.

## Configuration

Everything is optional. The installer copies [`config.example.toml`](config.example.toml) to `~/.config/dashboard/config.toml`; change only what you need. A missing or broken file means default values, and a value of the wrong type is ignored.

| Section | What it controls |
|---|---|
| `[display]` | how often pages change and data refreshes, and the pause after you change a page by hand |
| `[thresholds]` | `[yellow, red]` limits for CPU, memory, swap, disk and temperature |
| `[mesh]` | finding Tailscale nodes, which ones to show and a fallback list |
| `[raspberry]` | animation, frames per second, sleeping hours and the reaction to touch |
| `[power]` | turning the screen off when idle and at night |

## Usage

### Touch

| Gesture | What it does |
|---|---|
| tap the left or right third, or swipe | previous or next page; automatic changes pause for a minute |
| tap the middle | screen off |
| touch a dark screen | only wakes it |
| long press | locks or unlocks the current page |
| tap the raspberry | it jumps and winks, the page stays |

[Screen and touch setup](docs/screen.md) covers calibration, swapped axes, and turning the screen off when idle and at night.

### The raspberry

| Situation | What it does |
|---|---|
| CPU load | the leaves “breathe”, faster from 40% and yellow from 80% |
| warm | sweat runs down its side; when hot there are two drops, it shakes and blinks red and yellow |
| weak power supply | the seeds flicker like a bad bulb |
| read-only file system | a crack runs down the fruit |
| all other machines offline | it fades and a blinking `?` appears |
| sick or stopped container | the right side is bitten off |
| network traffic | seeds fall off, more of them on a busy link |
| night | the leaves droop, the eyes close and `z z Z` floats up, unless something is wrong |

Set `animate = false` to keep only the leaf colours.

### Alerts

The SYSTEM page shows a red banner for problems that look like software faults but are not:

- `UNDERVOLT`, `THROTTLED`, `FREQCAP`, `TEMPLIMIT`: live flags from the Pi firmware, usually a weak power supply
- `RO-FS`: the root file system became read-only, usually because of SD card errors

Events from earlier since the start appear as a yellow note, for example `since boot: UV THR`. High CPU load, memory, swap, disk use and temperature raise alerts too, and so do unhealthy containers.

In tmux mode the dashboard restarts 2 seconds after a crash (30 seconds if it keeps failing) and writes errors to `~/.local/state/cyberdeck/crash.log`. In kiosk mode use `journalctl -u cyberdeck@<user>`. `Ctrl-C` leaves the dashboard and opens a shell.

### Other machines

The NET page reads `tailscale status --json`. It skips the Pi itself, shows online machines first and hides those gone for more than `hide_offline_days`. Online ones show the ping and `direct` or `relay <region>`; offline ones show how long ago they were seen.

- `names = ["server", "laptop"]` limits the list to these machines, in this order.
- If Tailscale does not answer, the page uses the `[[mesh.static]]` entries and marks the title `static`. The example file lists my machines, so replace them with yours.

### Containers for travel

[`contrib/docker-compose.travel.yml`](contrib/docker-compose.travel.yml) runs AdGuard Home, Uptime Kuma and ntfy on the Pi. They listen only on its Tailscale address, so nothing is exposed to a hotel network. File sharing between your devices lives in a separate project, [PiterDrop](https://github.com/pi0trdotsys/PiterDrop).

## Hardware

| Part | Model |
|---|---|
| Computer | Raspberry Pi 4 Model B |
| Screen | 3.5″ 480×320 SPI touchscreen (MPI3501) |
| Storage | microSD card |
| Network | Wi-Fi and Tailscale |

## Architecture

```
   Raspberry Pi (tty1, SPI screen)
             |
   tmux session or systemd service
             |
        dashboard.py ── config.py, health.py, mesh.py, raspberry.py, screen_fade.py
             |
     Tailscale network
     /       |       \
 server   another Pi   laptop
```

## Privacy

The dashboard reads data from the Pi and pings your own Tailscale machines. It sends nothing anywhere else.

## Tech stack

- Raspberry Pi OS Lite, without any graphical server
- Python 3 with [`rich`](https://github.com/Textualize/rich) and `psutil`
- tmux and systemd
- Tailscale and Docker as optional data sources

## Development

```bash
pip install rich psutil pytest
python -m pytest -q
```

[CI](.github/workflows/ci.yml) compiles all Python files, runs the tests and checks the syntax of the shell scripts. CodeQL scans the code, and every workflow change is linted.

## Project status

Work in progress with low activity.

- Done: the screen works on Raspberry Pi OS based on Debian 13, and the dashboard is rewritten for 60×20 characters.
- To do: check the finished dashboard on the real device and take photos of it.
- The setup of the screen driver is not part of `install.sh`.

## License

[MIT](LICENSE)
