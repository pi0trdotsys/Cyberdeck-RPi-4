#!/usr/bin/env python3
"""
~/.config/dashboard/dashboard.py
QTechCore Cyberdeck (RPi4) - dashboard pod ekran SPI 3.5" (60x20, zielona faza fosforowa)

Trzy strony przelaczane automatycznie co PAGE_SECONDS: SYSTEM / DOCKER / NET.
Kluczowa metryka kazdej strony rysowana duzymi cyframi blokowymi (5 wierszy
wysokosci) - to daje "duze litery" bez zmiany fontu konsoli, ktora przy tym
ekranie kosztowalaby polowe dostepnych wierszy (patrz README).

Wymaga: python3-rich, python3-psutil
"""

import math
import os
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

try:
    import screen_fade
except ImportError:  # sam dashboard.py bez modulu - zachowanie jak dotad
    screen_fade = None

# Wezly mesh: (nazwa z `tailscale status`, adres 100.x). IP jest stabilny i nie
# wymaga MagicDNS, a nazwa zostaje na ekranie, zeby wiadomo bylo co to za host.
MESH_NODES = (
    ("pc", "100.99.31.61"),           # ThinkCentre M715q (dawniej "server")
    ("orangepipc2", "100.105.75.9"),
    ("yoga11e", "100.115.56.43"),
)

PAGE_SECONDS = 6     # co ile sekund zmienia sie strona
AUTO_ROTATE_PAUSE = 60  # po recznym tapnieciu auto-rotate pauzuje tyle sekund
TICK_SECONDS = 2     # co ile sekund odswiezaja sie dane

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
THRESHOLDS = {
    "cpu": (70, 90),
    "mem": (70, 90),
    "swap": (30, 70),
    "disk": (80, 95),
    "temp": (65, 80),
}

WEEKDAYS = ("Mo", "Tu", "We", "Th", "Fr", "Sa", "Su")  # CP437-safe skroty

# Malinka 13x10. Poprzednia wersja (gladka kula + szypulka) czytala sie jako
# WISNIA - malina to owoc zbiorowy, wiec o rozpoznawalnosci decyduja widoczne
# pestkowce i ksztalt naparstkowy (szeroka gora, zwezajacy sie dol), a nie sama
# czerwien. Stad wzor dwutonowy: '#' to jasny pestkowiec, '.' to ciemniejszy
# szew miedzy nimi, a kolejne rzedy sa przesuniete wzgledem siebie.
RASPBERRY_PATTERN = [
    ("  \u2584\u2588\u2584   \u2584\u2588\u2584  ", True),
    ("  \u2580\u2588\u2588\u2584 \u2584\u2588\u2588\u2580  ", True),
    ("     \u2580\u2588\u2580     ", True),
    (" ##.##.##.## ", False),
    ("##.##.##.##.#", False),
    ("  ##.##.##.##", False),
    (" ##.##.##.## ", False),
    ("  #.##.##.#  ", False),
    ("   ##.##.##  ", False),
    ("    \u2580###\u2580    ", False),
]


def raspberry_row(idx, cpu=0, temp=None, phase=0):
    """Jeden wiersz malinki; liscie oddychaja z CPU, owoc ostrzega temperatura.

    phase (0/1) zmienia sie co tick, wiec jasnosc lisci pulsuje bez dodatkowych
    renderow; przy wysokim CPU/temp kolor przelacza sie na ostrzegawczy.
    """
    pattern, leaf = RASPBERRY_PATTERN[idx]
    if leaf:
        if cpu >= 80 or (temp or 0) >= 80:
            style = "bold yellow"
        elif cpu >= 40:
            style = "bold green" if phase else "green"
        else:
            style = "green" if phase else "dim green"
    else:
        style = "bold red" if (temp is None or temp < 75) else "bold yellow"
    row = Text()
    for ch in pattern:
        if ch == " ":
            row.append(" ")
        elif ch == "#":
            row.append("\u2588", style=style)
        elif ch == ".":
            row.append("\u2591", style="red")  # szew miedzy pestkowcami
        else:
            row.append(ch, style=style)
    return row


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

    result = run(f"ping -c 1 -W 1 {host} 2>/dev/null")
    match = re.search(r"time=([\d.]+)", result) if result else None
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
    """Lista (nazwa, status). Pusta jesli docker niedostepny bez sudo."""
    out = run("docker ps -a --format '{{.Names}}\t{{.Status}}' 2>/dev/null")
    if not out:
        return []
    rows = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) == 2:
            rows.append((parts[0], parts[1]))
    return rows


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


def page_system():
    per_cpu = psutil.cpu_percent(percpu=True)
    cpu_avg = sum(per_cpu) / len(per_cpu) if per_cpu else 0
    mem = psutil.virtual_memory()
    swap = psutil.swap_memory()
    disk = psutil.disk_usage("/")
    load1, _, _ = psutil.getloadavg()
    temp = get_cpu_temp()

    uptime_s = time.time() - psutil.boot_time()
    h, m = int(uptime_s // 3600), int((uptime_s % 3600) // 60)

    temp_str = f"{temp:.0f}C" if temp is not None else "n/a"
    phase = int(time.time() / TICK_SECONDS) % 2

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

    rows = []
    for i in range(len(RASPBERRY_PATTERN)):
        cell = left[i] if i < len(left) else Text("")
        rows.append(compose(cell, raspberry_row(i, cpu_avg, temp, phase)))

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
        Text.assemble((" ", DIM), (get_os_release(), DIM_GREEN)),
    ]
    return pad_rows(rows)


def page_docker():
    containers = get_docker_containers()
    running = [c for c in containers if c[1].lower().startswith("up")]

    rows = [
        Text(" CONTAINERS RUNNING", style=DIM_GREEN),
        *big_lines(f"{len(running)}", GREEN if running else DIM),
        Text.assemble(("  ", DIM), (f"{len(running)}", GREEN), (" up / ", DIM_GREEN),
                      (f"{len(containers) - len(running)}", DIM_GREEN), (" stopped", DIM_GREEN)),
        Rule(style=DIM),
    ]

    if not containers:
        rows.append(Text(" (no containers - docker ps -a)", style=DIM))
    else:
        # 9 wierszy na liste; jesli kontenerow wiecej, ostatni wiersz mowi ile
        # zostalo ukrytych - obciecie ma byc widoczne, nie ciche.
        limit = 8 if len(containers) <= 8 else 7
        for name, status in containers[:limit]:
            code, style = docker_status(status)
            marker = "█ " if style == "green" else ("▒ " if style == "yellow" else "░ ")
            row = Text(" ", style=style)
            row.append(marker, style=style)
            row.append(f"{name[:20]:<20} ", style=DIM_GREEN)
            row.append(f"{code:<8}", style=style)
            rows.append(row)
        hidden = len(containers) - limit
        if hidden > 0:
            rows.append(Text(f"   +{hidden} more", style=DIM))

    return pad_rows(rows)


def page_net():
    down_k = _net_rates["down"] / 1024
    up_k = _net_rates["up"] / 1024
    hist_max = max(max(_net_down_hist), max(_net_up_hist), 1)

    rows = [
        Text(" DOWNLINK  KB/S", style=DIM_GREEN),
        *big_lines(f"{down_k:.0f}K", GREEN),
        Text.assemble(("   tx ", DIM_GREEN), (f"{up_k:>7.1f} KB/s", GREEN),
                      ("   peak ", DIM_GREEN), (f"{hist_max/1024:.0f}K", DIM_GREEN)),
        Text.assemble((" dn ", DIM_GREEN), (hist_bar(_net_down_hist, hist_max), GREEN)),
        Text.assemble((" up ", DIM_GREEN), (hist_bar(_net_up_hist, hist_max), GREEN)),
        Rule(style=DIM),
        Text(" » MESH", style=GREEN),
    ]

    for name, address in MESH_NODES:
        text, style = check_host(address)
        online = "online" in text
        row = Text(" ")
        row.append("█ " if online else "░ ", style=style if online else "bold red")
        row.append(f"{name:<12} ", style=DIM_GREEN if online else DIM)
        row.append(f"{address:<13} ", style=DIM_GREEN if online else DIM)
        row.append(text, style=style if online else DIM)
        rows.append(row)

    rows += [
        Rule(style=DIM),
        Text.assemble((" lan ", DIM_GREEN), (get_local_ip(), GREEN),
                      ("   ts ", DIM_GREEN), (get_tailscale_ip(), GREEN)),
    ]

    return pad_rows(rows)


PAGES = [("SYSTEM", page_system), ("DOCKER", page_docker), ("NET", page_net)]


def alert_row(alerts):
    """Wiersz separatora: banner alertu, gdy sa krytyczne metryki, inaczej Rule."""
    if not alerts:
        return Rule(style=DIM)
    return Text(" !! " + "  ".join(alerts) + " !!", style="black on red")


def page_tabs(page_idx, manual=False):
    """Zakladki w subtitle panelu: nazwa strony + znacznik aktywnej.

    █ = auto-rotate, ♦ = tryb manualny (auto wstrzymane po tapnieciu).
    """
    tabs = Text()
    for i, (name, _) in enumerate(PAGES):
        active = i == page_idx
        style = GREEN if active else DIM
        marker = "♦" if active and manual else "█" if active else "░"
        tabs.append(f"{name[:3]} ", style=style)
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


def header_text(hostname, name, now, width=CONTENT_WIDTH, glitch=False):
    """Pasek naglowka w reverse-video - zawsze dokladnie `width` znakow."""
    right = f"{now} "
    left = f" {hostname}  » {name}"
    left = left[:max(width - len(right), 0)]
    line = left + " " * max(width - len(left) - len(right), 0) + right
    line = line[:width]
    if glitch:
        line = glitch_text(line)
    style = "reverse bold green" if glitch else "reverse green"
    return Text(line, style=style)


def crt_off_frames(width=CONTENT_WIDTH, height=20, delay=0.08):
    """Krotka animacja gasnacej lampy CRT przed wygaszeniem ekranu.

    Ten panel SPI nie ma sterowanego podswietlenia (brak backlightu w sysfs),
    wiec to jedyny plynny efekt: linia -> kreska -> punkt -> czarno.
    """
    def centered(content):
        rows = [Text("")] * height
        rows[height // 2] = Text(content, style=DIM_GREEN)
        return Group(*rows)

    return [
        (centered("─" * width), delay),
        (centered("─" * (width // 2)), delay),
        (centered("─" * (width // 6)), delay),
        (centered("█"), delay * 2),
        (Group(*[Text("")] * height), 0),
    ]


def build_frame(page_idx, glitch=False, manual=False):
    name, builder = PAGES[page_idx]
    hostname = os.uname().nodename
    now_dt = datetime.now()
    now = f"{WEEKDAYS[now_dt.weekday()]} {now_dt.strftime('%d.%m %H:%M')}"

    body = [header_text(hostname, name, now, glitch=glitch),
            Rule(style=DIM_GREEN)] + builder()

    return Panel(
        Group(*body),
        box=box.DOUBLE,
        border_style=GREEN,
        title="QTECHCORE // RPI4",
        title_align="center",
        subtitle=page_tabs(page_idx, manual=manual),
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
    fader = screen_fade.ScreenFader(navigation=True) if screen_fade else None
    if fader and not fader.start():
        fader = None

    page_idx = 0
    screen_was_on = True
    manual_until = 0.0
    next_page_at = time.time() + PAGE_SECONDS

    def switch(live, idx, manual):
        """Zmiana strony z jednoklatkowym glitchem naglowka."""
        live.update(build_frame(idx, glitch=True, manual=manual))
        time.sleep(0.12)
        live.update(build_frame(idx, manual=manual))

    def handle_taps(live, taps):
        nonlocal page_idx, manual_until, next_page_at
        for tap in taps:
            if tap.zone == "left":
                page_idx = (page_idx - 1) % len(PAGES)
                switch(live, page_idx, manual=True)
            elif tap.zone == "right":
                page_idx = (page_idx + 1) % len(PAGES)
                switch(live, page_idx, manual=True)
            else:
                fader.handle_touch()      # srodek: wygaszenie/wybudzenie
                continue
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
                        for frame, delay in crt_off_frames():
                            live.update(frame)
                            if delay:
                                time.sleep(delay)
                    time.sleep(0.2)
                    continue
                if fader and not screen_was_on:
                    # Pierwszy render po wybudzeniu - bez czekania na tick.
                    screen_was_on = True
                    next_page_at = time.time() + PAGE_SECONDS
                    live.update(build_frame(page_idx, manual=time.time() < manual_until))

                # Sen w krotkich plastrach: dotyk ma reagowac od razu, a nie
                # dopiero po pelnym TICK_SECONDS.
                deadline = time.time() + TICK_SECONDS
                while time.time() < deadline:
                    time.sleep(min(0.1, max(deadline - time.time(), 0.0)))
                    taps = fader.poll_taps() if fader else []
                    if taps:
                        handle_taps(live, taps)
                    if time.time() >= next_page_at and time.time() >= manual_until:
                        break           # obrot strony bez zwloki

                now = time.time()
                if now >= next_page_at and now >= manual_until:
                    page_idx = (page_idx + 1) % len(PAGES)
                    next_page_at = now + PAGE_SECONDS
                    switch(live, page_idx, manual=False)

                sample_net()
                live.update(build_frame(page_idx, manual=now < manual_until))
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
