"""mesh.py - wezly Tailscale z `tailscale status --json` (zamiast recznej listy).

Odkrywanie: bierzemy peery z tailnetu, pomijamy siebie, wezly nieobecne dluzej
niz `hide_offline_days` (np. dawno wylaczony stary rpi) i tagowane urzadzenia
bez nazwy. Online przed offline, w obrebie grupy alfabetycznie. Gdy `tailscale`
nie odpowiada, wracamy do listy `mesh.static` z configu - dashboard dalej cos
pokazuje i pinguje po adresie.
"""

import json
import subprocess
import time
from collections import namedtuple
from datetime import datetime, timezone

# relay: kod regionu DERP ("waw") gdy ruch idzie przez relay, "" gdy direct lub nieznane.
# age_days: dni od ostatniego kontaktu (None = nieznane / online).
Node = namedtuple("Node", "name address online direct relay age_days")

CACHE_SECONDS = 10
_cache = {"at": 0.0, "nodes": None, "key": None}


def _label(dns_name, host_name):
    """Nazwa jak w `tailscale status`: pierwszy label MagicDNS, inaczej HostName."""
    label = (dns_name or "").split(".", 1)[0] or (host_name or "")
    return label.strip().lower()


def _age_days(last_seen, now):
    if not last_seen or last_seen.startswith("0001-"):
        return None
    try:
        stamp = datetime.fromisoformat(last_seen.replace("Z", "+00:00"))
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return max((now - stamp).total_seconds() / 86400.0, 0.0)


def parse_status(text, now=None):
    """JSON z `tailscale status --json` -> lista Node (bez wezla lokalnego).

    Zwraca None, gdy to nie jest uzyteczny status (zly JSON, tailnet zatrzymany).
    """
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("BackendState") not in (None, "Running"):
        return None
    now = now or datetime.now(timezone.utc)
    nodes = []
    for peer in (data.get("Peer") or {}).values():
        if not isinstance(peer, dict):
            continue
        ips = [ip for ip in (peer.get("TailscaleIPs") or []) if "." in ip]  # IPv4
        name = _label(peer.get("DNSName"), peer.get("HostName"))
        if not ips or not name:
            continue
        online = bool(peer.get("Online"))
        nodes.append(Node(
            name=name,
            address=ips[0],
            online=online,
            direct=bool(peer.get("CurAddr")),
            relay=(peer.get("Relay") or "") if not peer.get("CurAddr") else "",
            age_days=None if online else _age_days(peer.get("LastSeen"), now),
        ))
    return nodes


def select_nodes(nodes, names=(), max_nodes=3, hide_offline_days=14):
    """Wybiera wezly do pokazania.

    `names` niepuste: tylko te nazwy, w podanej kolejnosci (offline tez - to
    jawny wybor uzytkownika, wiec nie chowamy). Puste: automat - online
    najpierw, nieobecne dluzej niz `hide_offline_days` pomijane.
    """
    if names:
        by_name = {n.name: n for n in nodes}
        picked = [by_name[w.strip().lower()] for w in names if w.strip().lower() in by_name]
        return picked[:max_nodes]

    def stale(n):
        return (not n.online and hide_offline_days
                and n.age_days is not None and n.age_days > hide_offline_days)

    kept = [n for n in nodes if not stale(n)]
    kept.sort(key=lambda n: (not n.online, n.age_days if n.age_days is not None else 1e9, n.name))
    return kept[:max_nodes]


def static_nodes(entries):
    """Wpisy `mesh.static` z configu -> Node; zle wpisy sa pomijane."""
    nodes = []
    for entry in entries or []:
        if isinstance(entry, dict) and entry.get("name") and entry.get("address"):
            nodes.append(Node(str(entry["name"]), str(entry["address"]), None, False, "", None))
    return nodes


def read_status(runner=None, timeout=3):
    """Surowy JSON z `tailscale status --json` albo None."""
    if runner is not None:
        return runner()
    try:
        return subprocess.check_output(["tailscale", "status", "--json"], text=True,
                                       stderr=subprocess.DEVNULL, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None


def get_nodes(cfg, runner=None, clock=time.time, now=None):
    """Wezly do wyswietlenia: (lista Node, zrodlo 'tailscale'|'static').

    Wynik jest cache'owany CACHE_SECONDS - `tailscale status` to wywolanie
    procesu, a ekran odswieza sie co 2 s. Zmiana configu uniewaznia cache.
    """
    mesh = cfg["mesh"]
    key = (mesh["discover"], tuple(mesh["names"]), mesh["max_nodes"], mesh["hide_offline_days"])
    t = clock()
    if _cache["nodes"] is not None and _cache["key"] == key and t - _cache["at"] < CACHE_SECONDS:
        return _cache["nodes"]

    result = None
    if mesh["discover"]:
        parsed = parse_status(read_status(runner), now=now)
        if parsed:
            picked = select_nodes(parsed, mesh["names"], mesh["max_nodes"], mesh["hide_offline_days"])
            if picked:
                result = (picked, "tailscale")
    if result is None:
        result = (static_nodes(mesh["static"])[:mesh["max_nodes"]], "static")

    _cache.update(at=t, nodes=result, key=key)
    return result


def format_age(age_days):
    """0.04 -> '1h', 2.3 -> '2d' - krotko, zeby zmiescic sie w wierszu."""
    if age_days is None:
        return ""
    if age_days < 1 / 24:
        return "<1h"
    if age_days < 1:
        return f"{int(age_days * 24)}h"
    return f"{int(age_days)}d"
