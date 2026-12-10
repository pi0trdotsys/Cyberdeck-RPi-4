"""stats.py - pomiary, ktorych nie daje psutil: skrzynka PiterDrop, historia i zapisy na SD.

Wszystko trzyma dane tylko w pamieci (zadnych zapisow na karte SD - cel projektu), a wolne
operacje (docker exec) biegna w watku w tle, zeby ekran nie zamarzal.
"""

import json
import re
import subprocess
import threading
import time
from collections import deque

# ── skrzynka PiterDrop (copyparty w Dockerze) ───────────────────────────────
# Skrypt uruchamiany W kontenerze: nie potrzebuje hasla do copyparty ani sieci.
# Pomija dotfile'e i pliki czesciowe (.pdpart = wysylka w toku).
_DROP_SCRIPT = (
    "import os,json,sys\n"
    "p=sys.argv[1]\n"
    "n=b=parts=0;old=new=None;name=''\n"
    "try:\n"
    " for e in os.scandir(p):\n"
    "  if not e.is_file(follow_symlinks=False):continue\n"
    "  s=e.stat()\n"
    "  if e.name.endswith('.pdpart'):parts+=1;continue\n"
    "  if e.name.startswith('.'):continue\n"
    "  n+=1;b+=s.st_size\n"
    "  if old is None or s.st_mtime<old:old=s.st_mtime\n"
    "  if new is None or s.st_mtime>new:new=s.st_mtime;name=e.name\n"
    "except OSError:\n"
    " print('null');raise SystemExit\n"
    "print(json.dumps({'n':n,'b':b,'parts':parts,'old':old,'new':new,'name':name}))\n"
)


def _run(cmd, timeout):
    try:
        return subprocess.check_output(cmd, text=True, stderr=subprocess.DEVNULL, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None


def parse_drop(text):
    """JSON ze skryptu -> slownik, albo None przy bledzie / pustym wyniku."""
    try:
        data = json.loads((text or "").strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("n"), int):
        return None
    return data


def read_drop(container, path, runner=None, timeout=5):
    """Stan skrzynki: {'n','b','parts','old','new','name'} albo None (brak kontenera / Dockera)."""
    out = (runner or _run)(["docker", "exec", container, "python3", "-c", _DROP_SCRIPT, path], timeout)
    return parse_drop(out)


class Poller:
    """Odswieza wolna funkcje w watku w tle; get() nigdy nie blokuje i zwraca ostatni wynik."""

    def __init__(self, fn, interval=10, clock=time.monotonic, threaded=True):
        self.fn, self.interval, self.clock, self.threaded = fn, interval, clock, threaded
        self.value, self.at, self._busy = None, None, False

    def _work(self):
        try:
            self.value = self.fn()
        except Exception:
            self.value = None
        finally:
            self.at = self.clock()
            self._busy = False

    def get(self):
        stale = self.at is None or self.clock() - self.at >= self.interval
        if stale and not self._busy:
            self._busy = True
            if self.threaded:
                threading.Thread(target=self._work, daemon=True).start()
            else:
                self._work()
        return self.value


# ── historia (srednie z przedzialow, tylko w RAM) ───────────────────────────
class History:
    """Pierscien probek: co `interval` s zapisuje srednia z obserwacji (a dla kluczy
    skumulowanych, np. liczniki bajtow, ostatnia wartosc). Pierwsza probka po `first_after` s."""

    def __init__(self, interval=180, length=52, first_after=20, last_keys=("sd",)):
        self.interval, self.first_after = max(int(interval), 1), first_after
        self.samples = deque(maxlen=length)
        self.last_keys = set(last_keys)
        self._acc, self._start = {}, None

    def observe(self, now, **values):
        if self._start is None:
            self._start = now
        for key, value in values.items():
            if value is None:
                continue
            if key in self.last_keys:
                self._acc[key] = (value, 1)
            else:
                total, count = self._acc.get(key, (0.0, 0))
                self._acc[key] = (total + value, count + 1)
        limit = self.first_after if not self.samples else self.interval
        if now - self._start >= limit and self._acc:
            sample = {"t": now}
            for key, (total, count) in self._acc.items():
                sample[key] = total if key in self.last_keys else total / count
            self.samples.append(sample)
            self._acc, self._start = {}, now
            return True
        return False

    def series(self, key):
        return [s[key] for s in self.samples if key in s]

    def span(self):
        """Ile sekund obejmuja zapisane probki (0, gdy mniej niz dwie)."""
        return self.samples[-1]["t"] - self.samples[0]["t"] if len(self.samples) > 1 else 0.0

    def deltas(self, key):
        """Przyrosty miedzy kolejnymi probkami klucza skumulowanego (>= 0)."""
        values = self.series(key)
        return [max(b - a, 0) for a, b in zip(values, values[1:])]

    def per_hour(self, key, window=3600, min_span=300):
        """Przyrost klucza skumulowanego w przeliczeniu na godzine, z ostatnich `window` s.
        None, gdy historia jest krotsza niz `min_span` s."""
        pts = [(s["t"], s[key]) for s in self.samples if key in s]
        if len(pts) < 2:
            return None
        end_t, end_v = pts[-1]
        start_t, start_v = next(((t, v) for t, v in pts if end_t - t <= window), pts[0])
        span = end_t - start_t
        if span < min_span:
            return None
        return max(end_v - start_v, 0) / span * 3600


# ── zapisy na karte SD ──────────────────────────────────────────────────────
_SD_RE = re.compile(r"^(mmcblk\d+|sd[a-z]+|nvme\d+n\d+)$")


def sd_written(counters):
    """Bajty zapisane na dysk systemowy od startu: counters = psutil.disk_io_counters(perdisk=True).
    None, gdy nie ma takiego urzadzenia (np. podglad na PC bez karty mmcblk)."""
    for name, io in (counters or {}).items():
        if _SD_RE.match(name):
            return io.write_bytes
    return None


# ── sparkline liniowy (znaki CP437: ░▒▓█) ───────────────────────────────────
def lin_bar(values, lo, hi, width, chars="░▒▓█"):
    """Probki -> tekst o stalej szerokosci (najnowsza po prawej); skala liniowa lo..hi."""
    values = list(values)[-width:]
    span = (hi - lo) or 1
    top = len(chars) - 1
    cells = "".join(chars[min(max(int((v - lo) / span * top + 0.5), 0), top)] for v in values)
    return cells.rjust(width, " ")


def fmt_age(seconds):
    """Krotki wiek: '45s', '12m', '3h12m', '2d'."""
    seconds = max(int(seconds), 0)
    if seconds < 90:
        return f"{seconds}s"
    if seconds < 5400:
        return f"{round(seconds / 60)}m"
    if seconds < 172800:
        return f"{seconds // 3600}h{seconds % 3600 // 60:02d}m"
    return f"{seconds // 86400}d"


def fmt_bytes(n):
    n = float(n)
    for unit in ("B", "K", "M", "G"):
        if n < 1024 or unit == "G":
            return f"{n:.0f}{unit}" if n >= 100 or unit == "B" else f"{n:.1f}{unit}"
        n /= 1024
