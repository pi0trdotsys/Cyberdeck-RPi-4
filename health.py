"""health.py - alarmy sprzetowe specyficzne dla Raspberry Pi.

* get_throttled: flagi firmware'u (undervoltage, ogranicz. czestotliwosci,
  throttling, limit temperatury) - "teraz" i "od startu". Slaby zasilacz to
  klasyczny problem Pi 4, a objawy (zwiechy, lagi) wygladaja jak awaria softu.
* readonly_root: system plikow / przelaczony w read-only - typowy skutek bledow
  karty SD; dashboard dalej dziala z RAM-u, wiec bez alarmu nikt by nie zauwazyl.

Wszystko jest defensywne: poza Pi (PC, Windows) funkcje zwracaja "brak danych".
"""

import re
import subprocess

THROTTLED_SYSFS = "/sys/devices/platform/soc/soc:firmware/get_throttled"
MOUNTS = "/proc/mounts"

# bit -> (krotki kod, czy to alarm "teraz")
NOW_FLAGS = {0: "UNDERVOLT", 1: "FREQCAP", 2: "THROTTLED", 3: "TEMPLIMIT"}
PAST_FLAGS = {16: "UV", 17: "CAP", 18: "THR", 19: "TEMP"}


def parse_throttled(value):
    """Maska bitowa get_throttled -> (aktualne, od_startu) jako listy kodow."""
    now = [code for bit, code in NOW_FLAGS.items() if value & (1 << bit)]
    past = [code for bit, code in PAST_FLAGS.items() if value & (1 << bit)]
    return now, past


def parse_vcgencmd(text):
    """'throttled=0x50005' -> 0x50005; None, gdy format sie nie zgadza."""
    match = re.search(r"throttled=(0x[0-9a-fA-F]+)", text or "")
    return int(match.group(1), 16) if match else None


def read_throttled(sysfs=THROTTLED_SYSFS, runner=None):
    """Surowa maska get_throttled albo None. Najpierw sysfs (bez vcgencmd i bez
    uprawnien), potem vcgencmd."""
    try:
        with open(sysfs) as f:
            return int(f.read().strip(), 16)
    except (OSError, ValueError):
        pass
    try:
        out = runner() if runner else subprocess.check_output(
            ["vcgencmd", "get_throttled"], text=True,
            stderr=subprocess.DEVNULL, timeout=2)
    except (OSError, subprocess.SubprocessError):
        return None
    return parse_vcgencmd(out)


def readonly_root(mounts_text=None):
    """True, gdy / jest zamontowany tylko do odczytu; None, gdy nie da sie ustalic."""
    if mounts_text is None:
        try:
            with open(MOUNTS) as f:
                mounts_text = f.read()
        except OSError:
            return None
    root = None
    for line in mounts_text.splitlines():
        fields = line.split()
        if len(fields) >= 4 and fields[1] == "/":
            root = fields[3].split(",")        # ostatni wpis wygrywa (overlay na /)
    if root is None:
        return None
    return "ro" in root


def collect(throttled=None, mounts_text=None):
    """(alerty, notatki): alerty = krytyczne teraz, notatki = zdarzenia od startu.

    Parametry pozwalaja wstrzyknac dane w testach; domyslnie czyta sprzet.
    """
    alerts, notes = [], []
    mask = read_throttled() if throttled is None else throttled
    if mask is not None:
        now, past = parse_throttled(mask)
        alerts += now
        notes += [code for code in past if code not in {_past_of(n) for n in now}]
    if readonly_root(mounts_text):
        alerts.append("RO-FS")
    return alerts, notes


def _past_of(now_code):
    """Kod 'od startu' odpowiadajacy aktualnemu - nie dublujemy go w notatkach."""
    order = list(NOW_FLAGS.values())
    return list(PAST_FLAGS.values())[order.index(now_code)]
