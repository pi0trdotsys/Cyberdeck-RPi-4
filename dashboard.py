#!/usr/bin/env python3
"""
~/.config/dashboard/dashboard.py
QTechCore Cyberdeck (RPi4) - dashboard pod ekran SPI 3.5" (60x20, zielona faza fosforowa)

Strony przelaczane automatycznie co PAGE_SECONDS: SYSTEM / DOCKER / NET / DROP (PiterDrop) /
TREND (historia) / STORE (zapisy na SD, RAM).
Kluczowa metryka kazdej strony rysowana duzymi cyframi blokowymi (5 wierszy
wysokosci) - to daje "duze litery" bez zmiany fontu konsoli, ktora przy tym
ekranie kosztowalaby polowe dostepnych wierszy (patrz README).

Wymaga: python3-rich, python3-psutil
"""

import math
import os
import platform
import random
import re
import subprocess
import time
from collections import deque
from datetime import datetime

from rich.console import Console, Group
from rich.text import Text
from rich.rule import Rule
from rich.panel import Panel
from rich.live import Live
from rich import box

import psutil

import config as config_mod
import health
import mesh as meshlib
import monitor
import raspberry
import stats

try:
    import screen_fade
except ImportError:  # sam dashboard.py bez modulu - zachowanie jak dotad
    screen_fade = None

# Konfiguracja z config.toml (patrz config.py); bez pliku - domyslne wartosci.
CFG = config_mod.load()

# Fallback mesh, gdy `tailscale status` nie odpowiada: (nazwa, adres 100.x). IP jest
# stabilny i nie wymaga MagicDNS, a nazwa zostaje na ekranie. Normalnie wezly
# odkrywa mesh.py z `tailscale status --json` (patrz [mesh] w config.toml).
MESH_NODES = tuple((e["name"], e["address"]) for e in CFG["mesh"]["static"])

PAGE_SECONDS = CFG["display"]["page_seconds"]            # co ile sekund zmienia sie strona
AUTO_ROTATE_PAUSE = CFG["display"]["auto_rotate_pause"]  # pauza auto-rotate po tapnieciu
TICK_SECONDS = CFG["display"]["tick_seconds"]            # co ile sekund odswiezaja sie dane
ANIM_FPS = max(int(CFG["raspberry"]["fps"]), 1)          # klatek/s animacji malinki

# Budzet ekranu 60x20: 2 wiersze na ramke + 1 header + 1 linia = 16 na tresc.
# Szerokosc: 60 - 2 (ramka) - 2 (padding) = 56.
# KAZDY element strony musi renderowac sie do DOKLADNIE jednego wiersza -
# zagniezdzona tabela/grid liczy sie jako 1 element, ale zajmuje N wierszy i
# rozwala budzet (tak sie wlasnie wysypala pierwsza wersja tej strony).
CONTENT_ROWS = 16
CONTENT_WIDTH = 56

# Paleta: monochromatyczna zielen (faza fosforowa CRT). Zolty/czerwony
# zarezerwowane pod ostrzezenia progowe i offline. Wyjatek: sama malinka jest
# czerwono-zielona, bo to ikona tozsamosciowa, nie metryka - w stalym rogu
# ekranu, wiec nie myli sie z alertem.
GREEN = "bold green"
DIM_GREEN = "green"
DIM = "dim green"

# Uwaga na znaki: fbcon renderuje klasyczny font VGA/codepage-437, nie pelny
# Unicode. Trzymamy sie wylacznie glifow z CP437: bloki " ░▒▓█", polbloki "▀▄",
# ramki "─│┌┐└┘═║╔╗╚╝", punktor "•". Nie-CP437 znaki (np. ▁▂▃▄▅▆▇ sparkline'ow
# albo cwiartki ▖▗▘▝) wyjda jako puste pola.
# Bez spacji na poziomie zerowym - inaczej przy braku ruchu sieciowego caly
# wykres znika i wyglada jak zepsuty zamiast jak plaska linia bazowa.
HIST_CHARS = "░▒▓█"
HIST_LEN = 52        # probki historii sieci (2 s * 52 = 104 s okna, pelna szerokosc)
GLITCH_CHARS = "█▓▒░▄▀"  # CP437 - jednoklatkowy glitch naglowka przy zmianie strony

# Progi per metryka (low, high). RPi throttluje przy ~80C, a microSD zapycha
# sie szybciej niz RAM - jeden wspolny prog 40/75 mylil ostrzezenia.
THRESHOLDS = {key: tuple(value) for key, value in CFG["thresholds"].items()}

# Skrzynka PiterDrop, historia i powiadomienia (patrz stats.py, monitor.py).
PD = CFG["piterdrop"]
HISTORY = stats.History(interval=CFG["history"]["interval_seconds"], length=52)
DROP = stats.Poller(lambda: stats.read_drop(PD["container"], PD["path"]), interval=10)
NOTIFIER = None
if CFG["notify"]["enabled"]:
    _n = CFG["notify"]
    NOTIFIER = monitor.AlertNotifier(
        monitor.make_ntfy_sender(_n["url"], _n["topic"], host=platform.node(), token=_n["token"]),
        confirm=_n["confirm_ticks"], clear=_n["clear_ticks"], cooldown=_n["cooldown_minutes"] * 60)

WEEKDAYS = ("Mo", "Tu", "We", "Th", "Fr", "Sa", "Su")  # CP437-safe skroty

# Malinka (wzor, nastroje i animacje) zyje w raspberry.py.
RASPBERRY_PATTERN = raspberry.PATTERN


def raspberry_row(idx, cpu=0, temp=None, phase=0):
    """Jeden wiersz malinki w stanie bazowym (bez efektow); phase 0/1 = oddech lisci."""
    mood = raspberry.Mood(cpu=cpu, temp=temp)
    return raspberry.rows(mood, frame=phase * ANIM_FPS)[idx]


# Cyfry blokowe 3x5 - naglowkowa metryka kazdej strony.
BIG_GLYPHS = {
    "0": ["███", "█ █", "█ █", "█ █", "███"],
    "1": ["  █", "  █", "  █", "  █", "  █"],
    "2": ["███", "  █", "███", "█  ", "███"],
    "3": ["███", "  █", "███", "  █", "███"],
    "4": ["█ █", "█ █", "███", "  █", "  █"],
    "5": ["███", "█  ", "███", "  █", "███"],
    "6": ["███", "█  ", "███", "█ █", "███"],
    "7": ["███", "  █", "  █", "  █", "  █"],
    "8": ["███", "█ █", "███", "█ █", "███"],
    "9": ["███", "█ █", "███", "  █", "███"],
    "%": ["█ █", "  █", " █ ", "█  ", "█ █"],
    "K": ["█ █", "█ █", "██ ", "█ █", "█ █"],
    "-": ["   ", "   ", "███", "   ", "   "],
    " ": ["   ", "   ", "   ", "   ", "   "],
}

_host_check_cache = {}
# Problemy z ostatniego renderu kazdej strony - dla zakladek i routingu uwagi.
_page_problems = {}


def run(cmd):
    try:
        return subprocess.check_output(cmd, shell=True, text=True,
                                        stderr=subprocess.DEVNULL).strip()
    except Exception:
        return ""


def check_host(host, cache_seconds=8):
    """Ping do dowolnego hosta Tailscale, wynik cache'owany per-host (domyslnie 8s)."""
    now = time.time()
    cached = _host_check_cache.get(host)
    if cached and now - cached["last"] < cache_seconds:
        return cached["text"], cached["style"]

    # Windows (podglad preview.py na PC) ma inne flagi pinga niz Linux na Pi.
    cmd = f"ping -n 1 -w 1000 {host}" if os.name == "nt" else f"ping -c 1 -W 1 {host} 2>/dev/null"
    result = run(cmd)
    match = re.search(r"time[=<]([\d.]+)", result) if result else None
    if match:
        entry = {"text": f"online {float(match.group(1)):.0f}ms", "style": "green", "last": now}
    else:
        entry = {"text": "offline", "style": "bold red", "last": now}

    _host_check_cache[host] = entry
    return entry["text"], entry["style"]


def big_lines(s, style, indent=" "):
    """Zamienia napis na 5 wierszy Text z duzych cyfr blokowych."""
    rows = [indent] * 5
    for ch in s:
        glyph = BIG_GLYPHS.get(ch.upper(), BIG_GLYPHS[" "])
        for i in range(5):
            rows[i] += glyph[i] + " "
    return [Text(r, style=style) for r in rows]


def compose(left, art, left_width=43):
    """Skleja wiersz tresci z kolumna art-u po prawej - jeden Text, jeden wiersz.
    Dzieki temu budzet wierszy da sie liczyc wprost (patrz CONTENT_ROWS)."""
    row = left.copy()
    row.truncate(left_width, pad=True)
    row.append_text(art)
    return row


def hist_bar(values, vmax=None):
    """Probka -> poziom 0-3 z HIST_CHARS.

    Skala logarytmiczna: pojedynczy spike nie splaszcza reszty wykresu.
    vmax pozwala wspolnie skalowac dn/up, zeby oba kierunki byly porownywalne.
    """
    values = list(values)
    if vmax is None:
        vmax = max(values) or 1
    idx_max = len(HIST_CHARS) - 1
    if vmax <= 0:
        return HIST_CHARS[0] * len(values)
    scale = math.log1p(vmax)
    return "".join(
        HIST_CHARS[min(int((math.log1p(v) / scale) * idx_max), idx_max)]
        for v in values
    )


def threshold_color(pct, low=40, high=75):
    """Zielony ponizej low, zolty do high, czerwony powyzej."""
    if pct < low:
        return "green"
    if pct < high:
        return "yellow"
    return "bold red"


def bar(pct, width=10, filled_char="█", empty_char="░"):
    """Pasek z czesciowym wypełnieniem: komorka graniczna to ▒ albo ▓.

    Dzieki temu 43% przy szerokosci 10 daje "████▒░░░░░" zamiast "████░░░░░░"
    - trzy stany zamiast dwoch bez zmiany szerokosci.
    """
    pct = min(max(pct, 0.0), 100.0)
    exact = pct / 100 * width
    filled = int(exact)
    remainder = exact - filled
    cells = filled_char * filled
    if filled < width and remainder > 0:
        cells += "▒" if remainder < 0.5 else "▓"
        filled += 1
    return cells + empty_char * (width - filled)


def get_os_release():
    info = {}
    try:
        with open("/etc/os-release") as f:
            for line in f:
                if "=" in line:
                    k, v = line.strip().split("=", 1)
                    info[k] = v.strip('"')
    except FileNotFoundError:
        pass
    return info.get("PRETTY_NAME", "Unknown").replace("GNU/Linux ", "")


def get_cpu_temp():
    """Temperatura SoC w stopniach C. /sys zamiast vcgencmd - dziala bez
    dodatkowych uprawnien i bez pakietu raspi-utils."""
    try:
        with open("/sys/class/thermal/thermal_zone0/temp") as f:
            return int(f.read().strip()) / 1000.0
    except (OSError, ValueError):
        return None


def get_local_ip():
    out = run("hostname -I")
    return out.split()[0] if out else "?"


def get_tailscale_ip():
    out = run("tailscale ip -4 2>/dev/null")
    return out.splitlines()[0] if out else "-"


def get_docker_containers():
    """Lista (nazwa, status) albo None, gdy Docker jest niedostepny.

    None (a nie []) rozroznia "daemon nie odpowiada" od "zero kontenerow".
    """
    try:
        out = subprocess.check_output(
            ["docker", "ps", "-a", "--format", "{{.Names}}\t{{.Status}}"],
            text=True, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.CalledProcessError):
        return None
    rows = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) == 2:
            rows.append((parts[0], parts[1]))
    return rows


def get_top_processes(limit=3):
    """Top procesy po CPU: lista (nazwa, cpu%, mem%)."""
    procs = []
    for proc in psutil.process_iter(["name", "cpu_percent", "memory_percent"]):
        try:
            info = proc.info
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        procs.append((info["name"] or "?", info["cpu_percent"] or 0.0,
                      info["memory_percent"] or 0.0))
    procs.sort(key=lambda item: item[1], reverse=True)
    return procs[:limit]


def get_wifi_signal():
    """Sygnał WiFi z /proc/net/wireless: (interfejs, dBm) albo None."""
    try:
        with open("/proc/net/wireless") as f:
            lines = f.readlines()[2:]
    except OSError:
        return None
    for line in lines:
        if ":" not in line:
            continue
        name, rest = line.split(":", 1)
        fields = rest.split()
        try:
            return name.strip(), float(fields[2])  # link quality, level, noise
        except (IndexError, ValueError):
            continue
    return None


def docker_status(status):
    """Krotki kod statusu Dockera -> (tekst, styl)."""
    s = status.lower()
    if s.startswith("up"):
        if "unhealthy" in s:
            return "SICK", "bold red"
        if "healthy" in s:
            return "UP +", "green"
        return "UP", "green"
    if s.startswith("exited"):
        match = re.search(r"\((\d+)\)", status)
        return (f"EXIT {match.group(1)}" if match else "EXIT"), "bold red"
    for prefix, code, style in (
        ("restarting", "RST", "yellow"),
        ("paused", "PAUSE", "yellow"),
        ("created", "NEW", "yellow"),
        ("dead", "DEAD", "bold red"),
    ):
        if s.startswith(prefix):
            return code, style
    return status[:8].upper(), DIM_GREEN


_last_net = psutil.net_io_counters()
_last_net_time = time.monotonic()
_net_down_hist = deque([0] * HIST_LEN, maxlen=HIST_LEN)
_net_up_hist = deque([0] * HIST_LEN, maxlen=HIST_LEN)
_net_rates = {"down": 0.0, "up": 0.0}


def sample_net():
    global _last_net, _last_net_time
    net_now = psutil.net_io_counters()
    now = time.monotonic()
    elapsed = max(now - _last_net_time, 0.001)  # realny interwal, nie TICK_SECONDS
    down = max(net_now.bytes_recv - _last_net.bytes_recv, 0) / elapsed
    up = max(net_now.bytes_sent - _last_net.bytes_sent, 0) / elapsed
    _last_net = net_now
    _last_net_time = now
    _net_down_hist.append(down)
    _net_up_hist.append(up)
    _net_rates["down"], _net_rates["up"] = down, up


def pad_rows(rows, target=CONTENT_ROWS):
    """Kazda strona ma ta sama wysokosc - inaczej ramka 'skacze' przy zmianie.
    Przycina tez kazdy Text do CONTENT_WIDTH, zeby zaden wiersz nie zawinal sie
    na nastepny i nie zjadl budzetu (Rule zostawiamy - sam sie dopasowuje)."""
    out = []
    for row in rows[:target]:
        if isinstance(row, Text):
            row = row.copy()
            row.truncate(CONTENT_WIDTH)
        out.append(row)
    return out + [Text("")] * (target - len(out))


_system_cache = {}
_poke = {"at": None}

# Obszar malinki na ekranie 60x20 (kolumna, wiersz): dotkniecie tu = podskok, nie zmiana strony.
POKE_COLS = (44, 58)
POKE_ROWS = (3, 12)


def poke():
    """Dotkniecie malinki - startuje animacje podskoku."""
    _poke["at"] = time.monotonic()


def poke_age():
    at = _poke["at"]
    return None if at is None else time.monotonic() - at


def in_raspberry(page_idx, x, y):
    """Czy dotkniecie (ulamki ekranu 0..1) trafilo w malinke na stronie SYSTEM."""
    if page_idx != 0 or not CFG["raspberry"]["poke"]:
        return False
    col, row = int(x * 60), int(y * 20)
    return POKE_COLS[0] <= col <= POKE_COLS[1] and POKE_ROWS[0] <= row <= POKE_ROWS[1]


def system_snapshot(refresh=True):
    """Dane strony SYSTEM. Odswiezane co tick; animacja malinki (kilka klatek na
    sekunde) rysuje z cache, bo psutil.cpu_percent ma sens tylko w odstepach."""
    if refresh or not _system_cache:
        per_cpu = psutil.cpu_percent(percpu=True)
        hw_alerts, hw_notes = health.collect()   # undervoltage, throttling, RO-FS
        _system_cache.update(
            per_cpu=per_cpu,
            cpu_avg=sum(per_cpu) / len(per_cpu) if per_cpu else 0,
            mem=psutil.virtual_memory(),
            swap=psutil.swap_memory(),
            disk=psutil.disk_usage("/"),
            load1=psutil.getloadavg()[0],
            temp=get_cpu_temp(),
            hw_alerts=hw_alerts,
            hw_notes=hw_notes,
            os_release=get_os_release(),
        )
    return _system_cache


def raspberry_mood(snap):
    """Stan malinki z biezacych danych: temperatura, alarmy, mesh, docker, siec, pora."""
    cfg = CFG["raspberry"]
    if not cfg["animate"]:
        return raspberry.Mood(cpu=snap["cpu_avg"], temp=snap["temp"])
    now = datetime.now()
    sleeping = config_mod.in_window(now.hour * 60 + now.minute,
                                    config_mod.parse_hhmm(cfg["sleep_from"]),
                                    config_mod.parse_hhmm(cfg["sleep_to"]))
    return raspberry.Mood(
        cpu=snap["cpu_avg"],
        temp=snap["temp"],
        temp_warn=THRESHOLDS["temp"][0],
        temp_hot=THRESHOLDS["temp"][1],
        undervolt="UNDERVOLT" in snap["hw_alerts"],
        rofs="RO-FS" in snap["hw_alerts"],
        mesh_down="MESH" in _page_problems.get(2, []),
        docker_bad=bool(_page_problems.get(1)),
        net_kbs=(_net_rates["down"] + _net_rates["up"]) / 1024,
        sleeping=sleeping,
        poke_age=poke_age() if cfg["poke"] else None,
    )


def page_system(refresh=True, frame=None):
    """refresh=False: dane z cache (klatka animacji malinki miedzy tickami)."""
    snap = system_snapshot(refresh)
    per_cpu, cpu_avg = snap["per_cpu"], snap["cpu_avg"]
    mem, swap, disk = snap["mem"], snap["swap"], snap["disk"]
    load1, temp = snap["load1"], snap["temp"]
    hw_alerts, hw_notes = snap["hw_alerts"], snap["hw_notes"]

    uptime_s = time.time() - psutil.boot_time()
    h, m = int(uptime_s // 3600), int((uptime_s % 3600) // 60)

    temp_str = f"{temp:.0f}C" if temp is not None else "n/a"
    if frame is None:
        frame = int(time.monotonic() * ANIM_FPS)

    # Lewa kolumna: 8 wierszy zestawionych 1:1 z 8 wierszami malinki.
    left = [
        Text(""),
        Text("  CPU LOAD", style=DIM_GREEN),
        *big_lines(f"{cpu_avg:.0f}%", threshold_color(cpu_avg, *THRESHOLDS["cpu"]), indent="  "),
        Text(""),
        Text.assemble(("  Ld ", DIM_GREEN), (f"{load1:.2f}", GREEN),
                      ("   Temp ", DIM_GREEN),
                      (temp_str, threshold_color(temp or 0, *THRESHOLDS["temp"]))),
        Text(""),
    ]

    art = raspberry.rows(raspberry_mood(snap), frame, ANIM_FPS)
    rows = []
    for i in range(len(art)):
        cell = left[i] if i < len(left) else Text("")
        rows.append(compose(cell, art[i]))

    # Minibary zamiast liczb: 4 rdzenie po 3 komorki czytaja sie wzrokiem.
    # Ograniczamy jawnie - na maszynie z 8+ rdzeniami linia by sie zawinela.
    core_str = " ".join(bar(p, width=3) for p in per_cpu[:4])

    mem_color = threshold_color(mem.percent, *THRESHOLDS["mem"])
    swap_color = threshold_color(swap.percent, *THRESHOLDS["swap"])
    disk_color = threshold_color(disk.percent, *THRESHOLDS["disk"])

    alerts = []
    if cpu_avg >= THRESHOLDS["cpu"][1]:
        alerts.append(f"CPU {cpu_avg:.0f}%")
    if mem.percent >= THRESHOLDS["mem"][1]:
        alerts.append(f"MEM {mem.percent:.0f}%")
    if swap.percent >= THRESHOLDS["swap"][1]:
        alerts.append(f"SWAP {swap.percent:.0f}%")
    if disk.percent >= THRESHOLDS["disk"][1]:
        alerts.append(f"DISK {disk.percent:.0f}%")
    if temp is not None and temp >= THRESHOLDS["temp"][1]:
        alerts.append(f"TEMP {temp:.0f}C")
    alerts += hw_alerts
    _page_problems[0] = alerts

    os_row = Text.assemble((" ", DIM), (snap["os_release"], DIM_GREEN))
    if hw_notes:
        os_row.append("  since boot: ", style=DIM)
        os_row.append(" ".join(hw_notes), style="yellow")

    rows += [
        alert_row(alerts),
        Text.assemble((" CORES ", DIM_GREEN), (core_str, DIM_GREEN),
                      ("  UP ", DIM_GREEN), (f"{h}h{m:02d}m", GREEN)),
        Text.assemble((" MEM  ", DIM_GREEN), (bar(mem.percent, 20), mem_color),
                      (f" {mem.percent:>3.0f}%", mem_color),
                      (f" {mem.used/1e9:.1f}G", DIM_GREEN)),
        Text.assemble((" SWAP ", DIM_GREEN), (bar(swap.percent, 20), swap_color),
                      (f" {swap.percent:>3.0f}%", swap_color)),
        Text.assemble((" DISK ", DIM_GREEN), (bar(disk.percent, 20), disk_color),
                      (f" {disk.percent:>3.0f}%", disk_color),
                      (f" {disk.used/1e9:.0f}/{disk.total/1e9:.0f}G", DIM_GREEN)),
        os_row,
    ]
    return pad_rows(rows)


def no_signal_rows():
    """Klasyczny 'NO SIGNAL' z blokow CP437 - zamiast pustki, gdy brak danych."""
    bars = ("█▓▒░" * 14)[:CONTENT_WIDTH]
    return [
        Text("█" * CONTENT_WIDTH, style=DIM),
        Text(bars, style=DIM_GREEN),
        Rule(style=DIM),
        Text("N O   C A R R I E R".center(CONTENT_WIDTH), style="bold red"),
        Rule(style=DIM),
        Text(bars, style=DIM_GREEN),
        Text("█" * CONTENT_WIDTH, style=DIM),
    ]


def page_docker():
    containers = get_docker_containers()

    if containers is None:
        _page_problems[1] = ["DOCKER"]
        rows = [
            Text(" CONTAINERS RUNNING", style=DIM_GREEN),
            *big_lines("0", DIM),
            Text(" daemon unreachable", style="bold red"),
            Rule(style=DIM),
            *no_signal_rows(),
        ]
        return pad_rows(rows)

    running = [c for c in containers if c[1].lower().startswith("up")]
    _page_problems[1] = [name[:8] for name, status in containers
                        if docker_status(status)[1] in ("yellow", "bold red")]

    rows = [
        Text(" CONTAINERS RUNNING", style=DIM_GREEN),
        *big_lines(f"{len(running)}", GREEN if running else DIM),
        Text.assemble(("  ", DIM), (f"{len(running)}", GREEN), (" up / ", DIM_GREEN),
                      (f"{len(containers) - len(running)}", DIM_GREEN), (" stopped", DIM_GREEN)),
        Rule(style=DIM),
    ]

    if not containers:
        rows.append(Text(" (no containers)", style=DIM))
    else:
        # 8 wierszy na liste, 2 na TOP; jesli kontenerow wiecej, ostatni wiersz
        # mowi ile zostalo ukrytych - obciecie ma byc widoczne, nie ciche.
        limit = 8
        if len(containers) > limit:
            limit -= 1
        for name, status in containers[:limit]:
            code, style = docker_status(status)
            marker = "█ " if style == "green" else ("▒ " if style == "yellow" else "░ ")
            row = Text(" ", style=style)
            row.append(marker, style=style)
            row.append(f"{name[:20]:<20} ", style=DIM_GREEN)
            row.append(f"{code:>8}", style=style)
            rows.append(row)
        hidden = len(containers) - limit
        if hidden > 0:
            rows.append(Text(f"   +{hidden} more", style=DIM))

    top_row = Text(" TOP ", style=DIM_GREEN)
    for name, cpu, _ in get_top_processes(3):
        top_row.append(f"{name[:8]} {cpu:.0f}%  ", style=GREEN)
    rows += [Rule(style=DIM), top_row]

    return pad_rows(rows)


def mesh_row(node):
    """Node -> (nazwa, adres, tekst, styl). Tailscale wie, kto jest offline, wiec
    takich nie pingujemy (oszczedza ~1 s timeoutu na wezel); online dostaje
    opoznienie z pinga i rodzaj polaczenia (direct / relay <region>)."""
    if node.online is False:
        age = meshlib.format_age(node.age_days)
        return node.name, node.address, f"offline {age}".strip(), "bold red"
    text, style = check_host(node.address)
    if node.online and text.startswith("online"):
        if node.direct:
            text += " direct"
        elif node.relay:
            text += f" relay {node.relay}"
    return node.name, node.address, text, style


def page_net():
    down_k = _net_rates["down"] / 1024
    up_k = _net_rates["up"] / 1024
    hist_max = max(max(_net_down_hist), max(_net_up_hist), 1)

    nodes, source = meshlib.get_nodes(CFG)
    mesh_rows = [mesh_row(node) for node in nodes]
    _page_problems[2] = (["MESH"] if mesh_rows
                         and all("offline" in row[2] for row in mesh_rows) else [])

    mesh_title = Text(" » MESH", style=GREEN)
    wifi = get_wifi_signal()
    if wifi:
        iface, dbm = wifi
        quality = min(max((dbm + 90) / 60 * 100, 0), 100)
        mesh_title.append(f"   {iface} {dbm:.0f}dBm ", style=DIM_GREEN)
        mesh_title.append(bar(quality, width=4), style=GREEN)
    if source == "static":
        mesh_title.append("  static", style=DIM)   # brak `tailscale` - lista z configu

    rows = [
        Text(" DOWNLINK  KB/S", style=DIM_GREEN),
        *big_lines(f"{down_k:.0f}K", GREEN),
        Text.assemble(("   tx ", DIM_GREEN), (f"{up_k:>7.1f} KB/s", GREEN),
                      ("   peak ", DIM_GREEN), (f"{hist_max/1024:.0f}K", DIM_GREEN)),
        Text.assemble((" dn ", DIM_GREEN), (hist_bar(_net_down_hist, hist_max), GREEN)),
        Text.assemble((" up ", DIM_GREEN), (hist_bar(_net_up_hist, hist_max), GREEN)),
        Rule(style=DIM),
        mesh_title,
    ]

    for name, address, text, style in mesh_rows:
        online = "online" in text
        row = Text(" ")
        row.append("█ " if online else "░ ", style=style if online else "bold red")
        row.append(f"{name:<12} {address:<13} ", style=DIM_GREEN if online else DIM)
        row.append(f"{text:>26}", style=style if online else DIM)
        rows.append(row)

    rows += [
        Rule(style=DIM),
        Text.assemble((" lan ", DIM_GREEN), (get_local_ip(), GREEN),
                      ("   ts ", DIM_GREEN), (get_tailscale_ip(), GREEN)),
    ]

    return pad_rows(rows)


# ── DROP / TREND / STORE ────────────────────────────────────────────────────
def drop_pct(info):
    """Zapelnienie wolumenu wymiany w % (0, gdy brak danych)."""
    cap = PD["capacity_mb"] * 1024 * 1024
    return min(info["b"] / cap * 100, 100.0) if info and cap else 0.0


def drop_alerts():
    if not PD["enabled"]:
        return []
    pct = drop_pct(DROP.get())
    return [f"DROP {pct:.0f}%"] if pct >= PD["warn_pct"] else []


def sd_mb_per_hour():
    rate = HISTORY.per_hour("sd")
    return None if rate is None else rate / (1024 * 1024)


def store_alerts():
    mb = sd_mb_per_hour()
    warn = CFG["store"]["sd_warn_mb_per_hour"]
    return [f"SDW {mb:.0f}M/h"] if mb is not None and warn and mb >= warn else []


def disk_counters():
    try:
        return psutil.disk_io_counters(perdisk=True)
    except Exception:
        return None


def record_history(now=None):
    """Co tick: obserwacja do historii (srednia z przedzialu trafia do wykresu TREND)."""
    HISTORY.observe(time.monotonic() if now is None else now,
                    cpu=psutil.cpu_percent(interval=None), temp=get_cpu_temp(),
                    mem=psutil.virtual_memory().percent, sd=stats.sd_written(disk_counters()))


def notify_tick():
    """Co tick: odswiez alerty stron DROP/STORE niezaleznie od tego, co jest na ekranie,
    i przekaz wszystkie aktualne alerty do powiadomien ntfy (jesli wlaczone)."""
    _page_problems[PAGE_INDEX["STORE"]] = store_alerts()
    if PD["enabled"]:
        _page_problems[PAGE_INDEX["DROP"]] = drop_alerts()
    if NOTIFIER:
        NOTIFIER.update([a for items in _page_problems.values() for a in items])


def page_drop():
    info = DROP.get()
    _page_problems[PAGE_INDEX["DROP"]] = drop_alerts()
    title = Text(" PITERDROP INBOX", style=DIM_GREEN)
    if info is None:
        return pad_rows([
            title, *big_lines("-", DIM),
            Text(f" no data: container '{PD['container']}' not running?", style="bold red"),
            Rule(style=DIM), *no_signal_rows(),
        ])
    now, cap = time.time(), PD["capacity_mb"] * 1024 * 1024
    pct = drop_pct(info)
    color = threshold_color(pct, 70, PD["warn_pct"])
    life = PD["lifetime_hours"] * 3600
    oldest = expires = latest = "-"
    if info.get("old"):
        age = now - info["old"]
        oldest, expires = stats.fmt_age(age), stats.fmt_age(max(life - age, 0))
    if info.get("new"):
        latest = stats.fmt_age(now - info["new"]) + " ago"
    node_text, node_style = check_host(PD["node"])
    online = node_text.startswith("online")
    rows = [
        title,
        *big_lines(str(info["n"]), GREEN if info["n"] else DIM),
        Text.assemble((" files ", DIM_GREEN), (f"{info['n']}", GREEN),
                      ("   used ", DIM_GREEN), (stats.fmt_bytes(info["b"]), color),
                      (f" / {stats.fmt_bytes(cap)}", DIM_GREEN),
                      ("   uploading ", DIM_GREEN), (f"{info.get('parts', 0)}", GREEN)),
        Text.assemble((" ", DIM), (bar(pct, 44), color), (f" {pct:>3.0f}%", color)),
        Rule(style=DIM),
        Text.assemble((" oldest ", DIM_GREEN), (oldest, GREEN),
                      ("   expires in ", DIM_GREEN), (expires, GREEN)),
        Text.assemble((" latest ", DIM_GREEN), (latest, GREEN), ("  ", DIM),
                      ((info.get("name") or "")[:28], DIM_GREEN)),
        Text.assemble((" node ", DIM_GREEN), (PD["node"], GREEN), ("  ", DIM),
                      ("█ " if online else "░ ", node_style), (node_text, node_style)),
    ]
    return pad_rows(rows)


def _interval_text(seconds):
    return f"{seconds}s" if seconds < 60 else f"{seconds // 60}m"


def _chart_range(values, min_span):
    """(lo, hi) wykresu: zakres danych, rozszerzony symetrycznie do co najmniej min_span."""
    lo, hi = min(values), max(values)
    if hi - lo < min_span:
        mid = (lo + hi) / 2
        lo, hi = mid - min_span / 2, mid + min_span / 2
    return lo, hi


def page_trend():
    span = HISTORY.span()
    rows = [Text.assemble((" TREND  ", DIM_GREEN),
                          (f"last {stats.fmt_age(span)}" if span else "collecting...", GREEN),
                          (f"   1 col = {_interval_text(HISTORY.interval)}", DIM)),
            Rule(style=DIM)]
    # Skala wykresu dopasowana do danych, ale nie ciasniejsza niz `min_span` - inaczej szum
    # (np. 0,3 C) wygladalby jak dramatyczne skoki.
    for label, key, min_span, unit, thr in (("TEMP", "temp", 10, "C", "temp"),
                                            ("CPU ", "cpu", 30, "%", "cpu"),
                                            ("MEM ", "mem", 10, "%", "mem")):
        values = HISTORY.series(key)
        if not values:
            rows += [Text.assemble((f" {label} ", DIM_GREEN), ("n/a", DIM)), Text("")]
            continue
        now_color = threshold_color(values[-1], *THRESHOLDS[thr])
        rows += [
            Text.assemble((f" {label} ", DIM_GREEN), (f"{min(values):.0f}-{max(values):.0f}{unit}", GREEN),
                          ("   now ", DIM_GREEN), (f"{values[-1]:.0f}{unit}", now_color)),
            Text(" " + stats.lin_bar(values, *_chart_range(values, min_span), HIST_LEN), style=GREEN),
        ]
    return pad_rows(rows)


def page_store():
    alerts = store_alerts()
    _page_problems[PAGE_INDEX["STORE"]] = alerts
    sd = stats.sd_written(disk_counters())
    per_hour = sd_mb_per_hour()
    warn = CFG["store"]["sd_warn_mb_per_hour"] or 1
    sd_color = threshold_color((per_hour or 0) / warn * 100, 50, 100)
    deltas = HISTORY.deltas("sd")[-HIST_LEN:]
    mem, disk, info = psutil.virtual_memory(), psutil.disk_usage("/"), DROP.get() if PD["enabled"] else None

    if per_hour is None:
        verdict = Text(" SD wear: collecting data...", style=DIM_GREEN)
    else:
        level = "LOW" if per_hour < warn * 0.25 else "OK" if per_hour < warn else "HIGH"
        verdict = Text.assemble((" SD wear: ", DIM_GREEN), (level, sd_color))
    rows = [
        Text(" SD CARD WRITES", style=DIM_GREEN),
        Text.assemble(("  since boot ", DIM_GREEN), (stats.fmt_bytes(sd) if sd is not None else "n/a", GREEN)),
        Text.assemble(("  last hour  ", DIM_GREEN),
                      (f"{per_hour:.1f} MB/h" if per_hour is not None else "n/a", sd_color),
                      (f"   (alarm {warn} MB/h)", DIM)),
        Text.assemble(("  rate ", DIM_GREEN), (hist_bar(deltas).rjust(HIST_LEN - 6) if deltas else "", GREEN)),
        verdict,
        Rule(style=DIM),
        Text.assemble((" ROOT ", DIM_GREEN), (bar(disk.percent, 20), threshold_color(disk.percent, *THRESHOLDS["disk"])),
                      (f" {disk.percent:>3.0f}%", DIM_GREEN), (f" {disk.used/1e9:.0f}/{disk.total/1e9:.0f}G", DIM_GREEN)),
        Text.assemble((" RAM  ", DIM_GREEN), (bar(mem.percent, 20), threshold_color(mem.percent, *THRESHOLDS["mem"])),
                      (f" {mem.percent:>3.0f}%", DIM_GREEN), (f" free {mem.available/1e9:.1f}G", DIM_GREEN)),
    ]
    if PD["enabled"]:
        if info is None:
            rows.append(Text.assemble((" DROP ", DIM_GREEN), ("n/a", DIM)))
        else:
            pct = drop_pct(info)
            rows.append(Text.assemble(
                (" DROP ", DIM_GREEN), (bar(pct, 20), threshold_color(pct, 70, PD["warn_pct"])),
                (f" {pct:>3.0f}%", DIM_GREEN),
                (f" {stats.fmt_bytes(info['b'])}/{PD['capacity_mb']}M", DIM_GREEN)))
    return pad_rows(rows)


PAGES = [("SYSTEM", page_system), ("DOCKER", page_docker), ("NET", page_net)]
if PD["enabled"]:
    PAGES.append(("DROP", page_drop))
PAGES += [("TREND", page_trend), ("STORE", page_store)]
PAGE_INDEX = {name: i for i, (name, _) in enumerate(PAGES)}
TAB_LABELS = {"DROP": "DRP", "TREND": "TRD", "STORE": "STO"}


def alert_row(alerts):
    """Wiersz separatora: banner alertu, gdy sa krytyczne metryki, inaczej Rule."""
    if not alerts:
        return Rule(style=DIM)
    return Text(" !! " + "  ".join(alerts) + " !!", style="black on red")


def page_tabs(page_idx, manual=False, problems=None):
    """Zakladki w subtitle panelu: nazwa strony + znacznik aktywnej.

    █ = auto-rotate, ♦ = tryb manualny, ! = strona ma problem (czerwona).
    """
    problems = problems or {}
    tabs = Text()
    for i, (name, _) in enumerate(PAGES):
        active = i == page_idx
        problem = bool(problems.get(i))
        style = "bold red" if problem else GREEN if active else DIM
        marker = "!" if problem else "♦" if active and manual else "█" if active else "░"
        tabs.append(f"{TAB_LABELS.get(name, name[:3])} ", style=style)
        tabs.append(marker, style=style)
        if i < len(PAGES) - 1:
            tabs.append("  ", style=DIM)
    return tabs


def glitch_text(s):
    """Losowo podmienia czesc znakow na bloki - jedna klatka przejscia."""
    return "".join(
        random.choice(GLITCH_CHARS) if ch != " " and random.random() < 0.5 else ch
        for ch in s
    )


def header_text(hostname, name, now, width=CONTENT_WIDTH, glitch=False,
                alert="", beat=False):
    """Pasek naglowka w reverse-video - zawsze dokladnie `width` znakow."""
    badge = f"!!{alert} " if alert else ""
    clock = f"{'█' if beat else '░'} {now} "
    left = f" {hostname}  » {name}"
    left = left[:max(width - len(badge) - len(clock) - 1, 0)]
    line = left + " " * max(width - len(left) - len(badge) - len(clock), 0)
    if glitch:
        line = glitch_text(line)
    text = Text(line, style="reverse bold green" if glitch else "reverse green")
    if badge:
        text.append(badge, style="reverse bold red")
    text.append(clock, style="reverse green")
    return text


def apply_reticle(rows, col, row, width=CONTENT_WIDTH):
    """Naklada celownik na wiersz tresci pod wspolrzedne ekranu (60x20).

    Tresc strony to wiersze 3..18 ekranu (border, header, rule) i kolumny
    2..57 (border + padding).
    """
    rows = list(rows)
    idx = row - 3
    if not (0 <= idx < len(rows)) or not isinstance(rows[idx], Text):
        return rows
    target = rows[idx].copy()
    target.truncate(width, pad=True)
    c = min(max(col - 2, 0), width - 1)
    rows[idx] = target[:c] + Text("+", style="bold yellow") + target[c + 1:]
    return rows


def capture_lines(renderable, width=60, height=20):
    """Renderuje klatke do czystego tekstu (bez ANSI) na potrzeby animacji CRT."""
    console = Console(width=width, height=height, color_system=None,
                      force_terminal=False)
    with console.capture() as capture:
        console.print(renderable, end="")
    lines = capture.get().splitlines()[:height]
    return lines + [""] * (height - len(lines))


def crt_off_frames(frame, width=60, height=20, delay=0.05):
    """Animacja gasnacej lampy CRT: pionowe zgniecenie -> poziome -> punkt.

    Klatka jest renderowana raz do siatki 60x20, a kolejne kroki tylko
    probkuja jej wiersze i znaki - tanio nawet na RPi.
    """
    lines = capture_lines(frame, width, height)

    def frame_of(rows):
        padded = [""] * height
        top = (height - len(rows)) // 2
        padded[top:top + len(rows)] = rows[:height - top]
        return Group(*[Text(row[:width], style=GREEN) for row in padded])

    frames = []
    # 1) pion: zostaje coraz mniej wierszy, wszystkie wokol srodka
    for keep in (14, 9, 5, 3, 1):
        if keep > 1:
            indexes = [round(i * (height - 1) / (keep - 1)) for i in range(keep)]
        else:
            indexes = [height // 2]
        frames.append((frame_of([lines[i] for i in indexes]), delay))

    # 2) poziom: najbogatszy wiersz zweza sie do srodka, na koncu punkt
    middle = lines[height // 2]
    if not middle.strip():
        middle = max(lines, key=lambda line: len(line.strip()))
    for keep in (40, 24, 10, 2):
        start = max((len(middle) - keep) // 2, 0)
        segment = middle[start:start + keep]
        frames.append((frame_of([segment if segment.strip() else "─" * keep]), delay))
    frames.append((frame_of(["█"]), delay * 2))
    frames.append((Group(*[Text("")] * height), 0))
    return frames


def build_frame(page_idx, glitch=False, manual=False, reticle=None, animate=False):
    name, builder = PAGES[page_idx]
    # animate: klatka miedzy tickami - strona SYSTEM rysuje sie z cache danych,
    # zmienia sie tylko malinka (psutil nie jest pytany kilka razy na sekunde).
    rows = builder(refresh=False) if animate and builder is page_system else builder()
    if reticle is not None:
        rows = apply_reticle(rows, *reticle)

    hostname = platform.node()
    now_dt = datetime.now()
    now = f"{WEEKDAYS[now_dt.weekday()]} {now_dt.strftime('%d.%m %H:%M')}"
    alert = next((item for items in _page_problems.values() for item in items), "")
    beat = int(time.time() / TICK_SECONDS) % 2 == 0

    body = [header_text(hostname, name, now, glitch=glitch, alert=alert, beat=beat),
            Rule(style=DIM_GREEN)] + rows

    return Panel(
        Group(*body),
        box=box.DOUBLE,
        border_style=GREEN,
        title="QTECHCORE // RPI4",
        title_align="center",
        subtitle=page_tabs(page_idx, manual=manual, problems=_page_problems),
        subtitle_align="center",
        padding=(0, 1),
    )


def main():
    # color_system="standard" - konsola fbcon renderuje na realnym Linux VT,
    # ktory ma tylko 16 kolorow ANSI, nie 256/truecolor jak terminal pod SSH.
    console = Console(color_system="standard")

    # Dotyk: lewa/prawa strefa ekranu przelacza strony, srodek gasi/wybudza.
    # Bez panelu dotykowego (albo na Windowsie) fader.start() zwraca False
    # i dashboard dziala dokladnie jak dotad.
    power = CFG["power"]
    fader = screen_fade.ScreenFader(
        navigation=True,
        idle_off_seconds=power["idle_off_seconds"],
        night_start=power["night_start"],
        night_end=power["night_end"],
        night_idle_seconds=power["night_idle_seconds"],
    ) if screen_fade else None
    if fader and not fader.start():
        fader = None

    animate = CFG["raspberry"]["animate"]
    anim_interval = 1.0 / ANIM_FPS
    next_anim = 0.0
    page_idx = 0
    screen_was_on = True
    manual_until = 0.0
    next_page_at = time.time() + PAGE_SECONDS
    locked = False

    def manual_now():
        return locked or time.time() < manual_until

    def switch(live, idx, manual):
        """Zmiana strony z jednoklatkowym glitchem naglowka."""
        live.update(build_frame(idx, glitch=True, manual=manual))
        time.sleep(0.12)
        live.update(build_frame(idx, manual=manual))

    def handle_taps(live, taps):
        nonlocal page_idx, manual_until, next_page_at, locked
        for tap in taps:
            # Celownik na 80 ms: natychmiastowy feedback dotyku.
            live.update(build_frame(page_idx, manual=manual_now(),
                                    reticle=(int(tap.x * 60), int(tap.y * 20))))
            time.sleep(0.08)

            if (tap.zone in ("left", "center", "right")
                    and in_raspberry(page_idx, tap.x, tap.y)):
                poke()                # dotkniecie malinki: podskok zamiast zmiany strony
                continue

            if tap.zone == "hold":
                # Long-press: zablokuj/odblokuj strone na stale.
                locked = not locked
                if locked:
                    manual_until = next_page_at = float("inf")
                else:
                    manual_until = 0.0
                    next_page_at = time.time() + PAGE_SECONDS
                live.update(build_frame(page_idx, manual=manual_now()))
                continue
            if tap.zone in ("left", "swipe_right"):
                page_idx = (page_idx - 1) % len(PAGES)
                switch(live, page_idx, manual=True)
            elif tap.zone in ("right", "swipe_left"):
                page_idx = (page_idx + 1) % len(PAGES)
                switch(live, page_idx, manual=True)
            else:
                fader.handle_touch()      # srodek: wygaszenie/wybudzenie
                continue
            if not locked:
                # Reczny wybor strony wstrzymuje auto-rotate.
                manual_until = time.time() + AUTO_ROTATE_PAUSE
                next_page_at = manual_until

    try:
        with Live(build_frame(0), console=console, refresh_per_second=1, screen=True) as live:
            while True:
                if fader and not fader.is_on():
                    # Ekran wygaszony - nie marnujemy renderu; krotki sen,
                    # zeby po dotknieciu szybko wrocic do rysowania.
                    if screen_was_on:
                        screen_was_on = False
                        # Animacja gaszenia tylko raz na przejscie.
                        for frame, delay in crt_off_frames(
                                build_frame(page_idx, manual=manual_now())):
                            live.update(frame)
                            if delay:
                                time.sleep(delay)
                    time.sleep(0.2)
                    continue
                if fader and not screen_was_on:
                    # Pierwszy render po wybudzeniu - bez czekania na tick.
                    screen_was_on = True
                    next_page_at = time.time() + PAGE_SECONDS
                    live.update(build_frame(page_idx, manual=manual_now()))

                # Sen w krotkich plastrach: dotyk ma reagowac od razu, a nie
                # dopiero po pelnym TICK_SECONDS.
                deadline = time.time() + TICK_SECONDS
                while time.time() < deadline:
                    time.sleep(min(0.1, anim_interval / 2, max(deadline - time.time(), 0.0)))
                    taps = fader.poll_taps() if fader else []
                    if taps:
                        handle_taps(live, taps)
                    if animate and page_idx == 0 and time.monotonic() >= next_anim:
                        # Klatka animacji malinki; refresh=True, bo Live odswieza sie
                        # sam tylko raz na sekunde.
                        next_anim = time.monotonic() + anim_interval
                        live.update(build_frame(page_idx, manual=manual_now(), animate=True),
                                    refresh=True)
                    if fader and fader.auto_off():
                        break           # bezczynnosc / noc - gora petli odegra animacje
                    if time.time() >= next_page_at and time.time() >= manual_until:
                        break           # obrot strony bez zwloki

                now = time.time()
                if now >= next_page_at and now >= manual_until:
                    page_idx = (page_idx + 1) % len(PAGES)
                    # Strona z problemem zostaje dluzej na ekranie.
                    dwell = PAGE_SECONDS * 2 if _page_problems.get(page_idx) else PAGE_SECONDS
                    next_page_at = now + dwell
                    switch(live, page_idx, manual=False)

                sample_net()
                record_history()
                notify_tick()
                live.update(build_frame(page_idx, manual=manual_now()))
    finally:
        if fader:
            fader.stop()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    finally:
        print("\033[?25h", end="", flush=True)  # zawsze przywroc kursor
