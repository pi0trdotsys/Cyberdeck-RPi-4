"""config.py - konfiguracja dashboardu z pliku TOML (bez edycji kodu).

Kolejnosc szukania pliku: $CYBERDECK_CONFIG, ~/.config/dashboard/config.toml,
config.toml obok dashboard.py. Brak pliku (albo Pythona < 3.11 bez tomllib)
oznacza same domyslne wartosci - dashboard dziala dokladnie jak bez configu.
Zle wartosci pojedynczych kluczy sa ignorowane, nie wywracaja dashboardu.
"""

import copy
import os

try:
    import tomllib
except ImportError:  # Python < 3.11
    tomllib = None

DEFAULTS = {
    "display": {
        "page_seconds": 6,          # co ile sekund zmienia sie strona
        "tick_seconds": 2,          # co ile sekund odswiezaja sie dane
        "auto_rotate_pause": 60,    # pauza auto-rotate po recznym wyborze strony
    },
    "thresholds": {                 # [low, high] - zolty od low, czerwony od high
        "cpu": [70, 90],
        "mem": [70, 90],
        "swap": [30, 70],
        "disk": [80, 95],
        "temp": [65, 80],
    },
    "mesh": {
        "discover": True,           # wezly z `tailscale status --json`
        "names": [],                # pusto = automatycznie; inaczej tylko te nazwy, w tej kolejnosci
        "max_nodes": 3,             # tyle wierszy miesci sie na ekranie 60x20
        "hide_offline_days": 14,    # dawno nieobecne wezly (np. stary rpi) znikaja z listy
        "static": [                 # fallback, gdy `tailscale` nie odpowiada
            {"name": "server", "address": "100.99.31.61"},
            {"name": "orangepipc2", "address": "100.105.75.9"},
            {"name": "yoga11e", "address": "100.115.56.43"},
        ],
    },
    "raspberry": {
        "animate": True,            # animacje i nastroje malinki na stronie SYSTEM
        "fps": 4,                   # klatek/s animacji (tylko przerysowanie malinki)
        "sleep_from": "23:00",      # od tej pory malinka zasypia ("" = nigdy)
        "sleep_to": "06:00",
        "poke": True,               # dotkniecie malinki = podskok
    },
    "piterdrop": {                  # strona DROP: skrzynka PiterDrop (copyparty w Dockerze)
        "enabled": True,            # False = bez strony DROP i bez alarmu zapelnienia
        "container": "copyparty",   # nazwa kontenera (docker exec, bez hasla)
        "path": "/w/drop",          # katalog wymiany W kontenerze
        "capacity_mb": 640,         # limit wolumenu (vmaxb w copyparty.conf)
        "lifetime_hours": 36,       # czas zycia plikow (lifetime w copyparty.conf)
        "node": "pa",               # wezel Tailscale PiterDropa (ping)
        "warn_pct": 90,             # alarm DROP od tego zapelnienia
    },
    "history": {
        "interval_seconds": 180,    # jedna kolumna wykresu TREND = srednia z tylu sekund (52 kol. ~ 2,6 h)
    },
    "store": {
        "sd_warn_mb_per_hour": 300, # alarm SDW, gdy zapisy na karte SD przekrocza tyle MB/h
    },
    "notify": {                     # powiadomienia o alertach poza ekranem (ntfy)
        "enabled": False,
        "url": "http://localhost:8081",  # ntfy z docker-compose.travel.yml
        "topic": "cyberdeck",
        "token": "",                # opcjonalny token Bearer
        "confirm_ticks": 3,         # alert musi trwac tyle ticków, zanim zadzwoni
        "clear_ticks": 3,           # i tyle ticków nieobecnosci, zanim ogłosimy "wrocilo do normy"
        "cooldown_minutes": 15,     # minimalny odstep miedzy powiadomieniami o tym samym alercie
    },
    "power": {
        "idle_off_seconds": 0,      # 0 = nie gas po bezczynnosci
        "night_start": "",          # np. "23:00" - w tym oknie gasimy szybciej
        "night_end": "",            # np. "07:00"
        "night_idle_seconds": 30,   # bezczynnosc, po ktorej gasimy w nocy
    },
}


def parse_hhmm(text):
    """'23:30' -> minuty od polnocy; None dla pustego/blednego napisu."""
    try:
        hours, minutes = str(text).strip().split(":")
        hours, minutes = int(hours), int(minutes)
    except ValueError:
        return None
    if not (0 <= hours < 24 and 0 <= minutes < 60):
        return None
    return hours * 60 + minutes


def in_window(minute, start, end):
    """Czy minuta doby lezy w oknie [start, end); okno moze przechodzic przez polnoc."""
    if start is None or end is None or start == end:
        return False
    if start < end:
        return start <= minute < end
    return minute >= start or minute < end


def candidate_paths(env=None, home=None, here=None):
    env = os.environ if env is None else env
    home = os.path.expanduser("~") if home is None else home
    here = os.path.dirname(os.path.abspath(__file__)) if here is None else here
    paths = []
    if env.get("CYBERDECK_CONFIG"):
        paths.append(env["CYBERDECK_CONFIG"])
    paths.append(os.path.join(home, ".config", "dashboard", "config.toml"))
    paths.append(os.path.join(here, "config.toml"))
    return paths


def _same_shape(default, value):
    """Czy wartosc ma ten sam typ co domyslna (liczby: int/float wymienne, bez bool)."""
    if isinstance(default, bool):
        return isinstance(value, bool)
    if isinstance(default, (int, float)):
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if isinstance(default, list) and default and all(isinstance(x, (int, float)) for x in default):
        return (isinstance(value, list) and len(value) == len(default)
                and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in value))
    return isinstance(value, type(default))


def merge(defaults, user):
    """Nakladka `user` na `defaults`, klucz po kluczu; nieznane i zle typowane pomija."""
    result = copy.deepcopy(defaults)
    if not isinstance(user, dict):
        return result
    for section, values in user.items():
        if section not in result or not isinstance(values, dict):
            continue
        for key, value in values.items():
            if key in result[section] and _same_shape(result[section][key], value):
                result[section][key] = value
    return result


def load(paths=None):
    """Wczytuje pierwszy istniejacy plik; zawsze zwraca pelna konfiguracje."""
    if tomllib is None:
        return copy.deepcopy(DEFAULTS)
    for path in (candidate_paths() if paths is None else paths):
        try:
            with open(path, "rb") as f:
                return merge(DEFAULTS, tomllib.load(f))
        except (OSError, tomllib.TOMLDecodeError):
            continue
    return copy.deepcopy(DEFAULTS)
