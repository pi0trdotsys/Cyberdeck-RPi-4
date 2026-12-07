"""Testy config.py, mesh.py i health.py - bez Tailscale, Raspberry Pi i plikow uzytkownika."""

import json
from datetime import datetime, timedelta, timezone

import pytest

import config
import health
import mesh

requires_toml = pytest.mark.skipif(config.tomllib is None, reason="Python < 3.11")

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)


# ── config ──────────────────────────────────────────────────────────────────
def test_load_without_file_returns_defaults(tmp_path):
    assert config.load([str(tmp_path / "missing.toml")]) == config.DEFAULTS


@requires_toml
def test_load_overrides_only_given_keys(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('[display]\npage_seconds = 10\n[thresholds]\ntemp = [50, 70]\n')
    cfg = config.load([str(path)])
    assert cfg["display"]["page_seconds"] == 10
    assert cfg["display"]["tick_seconds"] == config.DEFAULTS["display"]["tick_seconds"]
    assert cfg["thresholds"]["temp"] == [50, 70]
    assert cfg["thresholds"]["cpu"] == config.DEFAULTS["thresholds"]["cpu"]


@requires_toml
def test_load_ignores_wrong_types_unknown_keys_and_broken_files(tmp_path):
    bad = tmp_path / "bad.toml"
    bad.write_text('[display]\npage_seconds = "fast"\nbogus = 1\n[nope]\nx = 1\n'
                   '[thresholds]\ncpu = [1]\n')
    assert config.load([str(bad)]) == config.DEFAULTS
    broken = tmp_path / "broken.toml"
    broken.write_text("[display\n")
    assert config.load([str(broken)]) == config.DEFAULTS


def test_booleans_are_not_numbers():
    merged = config.merge(config.DEFAULTS, {"display": {"page_seconds": True}})
    assert merged["display"]["page_seconds"] == config.DEFAULTS["display"]["page_seconds"]


@requires_toml
def test_example_config_parses_to_defaults():
    with open("config.example.toml", "rb") as f:
        parsed = config.tomllib.load(f)
    assert config.merge(config.DEFAULTS, parsed) == config.DEFAULTS


def test_candidate_paths_order():
    paths = config.candidate_paths(env={"CYBERDECK_CONFIG": "/x/c.toml"}, home="/h", here="/d")
    assert paths[0] == "/x/c.toml"
    assert paths[1].replace("\\", "/") == "/h/.config/dashboard/config.toml"
    assert paths[2].replace("\\", "/") == "/d/config.toml"


# ── mesh ────────────────────────────────────────────────────────────────────
def peer(name, ip, online=True, cur_addr="", relay="", last_seen=None, dns=True):
    return {
        "HostName": name.upper(),
        "DNSName": f"{name}.tail1.ts.net." if dns else "",
        "TailscaleIPs": [ip, "fd7a::1"],
        "Online": online,
        "CurAddr": cur_addr,
        "Relay": relay,
        "LastSeen": (last_seen or NOW).isoformat().replace("+00:00", "Z"),
    }


def status(*peers, state="Running"):
    return json.dumps({"BackendState": state,
                       "Self": peer("me", "100.1.1.1"),
                       "Peer": {f"k{i}": p for i, p in enumerate(peers)}})


def test_parse_status_extracts_ipv4_label_and_connection():
    text = status(peer("server", "100.99.31.61", cur_addr="1.2.3.4:41641"),
                  peer("yoga11e", "100.115.56.43", online=False,
                       last_seen=NOW - timedelta(days=3)),
                  peer("orangepipc2", "100.105.75.9", relay="waw"))
    nodes = {n.name: n for n in mesh.parse_status(text, now=NOW)}
    assert set(nodes) == {"server", "yoga11e", "orangepipc2"}       # bez wezla Self
    assert nodes["server"].address == "100.99.31.61" and nodes["server"].direct
    assert nodes["orangepipc2"].relay == "waw" and not nodes["orangepipc2"].direct
    assert nodes["yoga11e"].online is False and round(nodes["yoga11e"].age_days) == 3


def test_parse_status_uses_hostname_when_no_dns_name_and_rejects_garbage():
    nodes = mesh.parse_status(status(peer("box", "100.2.2.2", dns=False)), now=NOW)
    assert nodes[0].name == "box"
    assert mesh.parse_status("not json") is None
    assert mesh.parse_status(None) is None
    assert mesh.parse_status(status(peer("a", "100.3.3.3"), state="Stopped")) is None


def _nodes():
    return mesh.parse_status(status(
        peer("zeta", "100.0.0.4", online=False, last_seen=NOW - timedelta(days=2)),
        peer("alpha", "100.0.0.1"),
        peer("beta", "100.0.0.2"),
        peer("old-rpi", "100.0.0.3", online=False, last_seen=NOW - timedelta(days=109)),
    ), now=NOW)


def test_select_nodes_online_first_and_hides_long_gone():
    names = [n.name for n in mesh.select_nodes(_nodes(), max_nodes=5, hide_offline_days=14)]
    assert names == ["alpha", "beta", "zeta"]                   # old-rpi (109 dni) znika
    assert len(mesh.select_nodes(_nodes(), max_nodes=2)) == 2
    shown = [n.name for n in mesh.select_nodes(_nodes(), max_nodes=5, hide_offline_days=0)]
    assert "old-rpi" in shown                                    # 0 = nie chowaj


def test_select_nodes_explicit_names_keep_order_and_offline():
    picked = mesh.select_nodes(_nodes(), names=["Zeta", "alpha", "ghost"], max_nodes=3)
    assert [n.name for n in picked] == ["zeta", "alpha"]


def test_format_age():
    assert mesh.format_age(None) == ""
    assert mesh.format_age(0.01) == "<1h"
    assert mesh.format_age(0.25) == "6h"
    assert mesh.format_age(2.9) == "2d"


@pytest.fixture
def fresh_cache(monkeypatch):
    monkeypatch.setattr(mesh, "_cache", {"at": 0.0, "nodes": None, "key": None})


def test_get_nodes_discovers_and_caches(fresh_cache):
    calls = []

    def runner():
        calls.append(1)
        return status(peer("alpha", "100.0.0.1"))

    cfg = config.DEFAULTS
    t = [1000.0]
    nodes, source = mesh.get_nodes(cfg, runner=runner, clock=lambda: t[0], now=NOW)
    assert source == "tailscale" and nodes[0].name == "alpha"
    mesh.get_nodes(cfg, runner=runner, clock=lambda: t[0] + 5, now=NOW)
    assert len(calls) == 1                                       # z cache
    mesh.get_nodes(cfg, runner=runner, clock=lambda: t[0] + 11, now=NOW)
    assert len(calls) == 2                                       # cache wygasl


def test_get_nodes_falls_back_to_static(fresh_cache):
    nodes, source = mesh.get_nodes(config.DEFAULTS, runner=lambda: None, clock=lambda: 1.0)
    assert source == "static"
    assert [n.address for n in nodes] == [e["address"] for e in config.DEFAULTS["mesh"]["static"]]
    assert all(n.online is None for n in nodes)                  # nieznany stan -> ping


def test_get_nodes_discover_off_never_calls_tailscale(fresh_cache):
    cfg = config.merge(config.DEFAULTS, {"mesh": {"discover": False}})

    def boom():
        raise AssertionError("tailscale nie powinien byc wolany")

    assert mesh.get_nodes(cfg, runner=boom, clock=lambda: 1.0)[1] == "static"


def test_static_nodes_skip_bad_entries():
    nodes = mesh.static_nodes([{"name": "a", "address": "100.1.1.1"}, {"name": "b"}, "x", None])
    assert [n.name for n in nodes] == ["a"]


# ── health ──────────────────────────────────────────────────────────────────
def test_parse_throttled_now_and_past():
    assert health.parse_throttled(0) == ([], [])
    now, past = health.parse_throttled(0x50005)                 # undervolt + throttled, teraz i bylo
    assert now == ["UNDERVOLT", "THROTTLED"]
    assert past == ["UV", "THR"]
    assert health.parse_throttled(0x50000) == ([], ["UV", "THR"])


def test_parse_vcgencmd():
    assert health.parse_vcgencmd("throttled=0x50005\n") == 0x50005
    assert health.parse_vcgencmd("garbage") is None
    assert health.parse_vcgencmd(None) is None


def test_read_throttled_prefers_sysfs_then_vcgencmd(tmp_path):
    sysfs = tmp_path / "get_throttled"
    sysfs.write_text("50000\n")
    assert health.read_throttled(str(sysfs)) == 0x50000
    assert health.read_throttled(str(tmp_path / "none"), runner=lambda: "throttled=0x4") == 0x4
    assert health.read_throttled(str(tmp_path / "none"), runner=lambda: "") is None


def test_readonly_root_detection():
    rw = "/dev/root / ext4 rw,noatime 0 0\ntmpfs /run tmpfs rw 0 0\n"
    ro = "/dev/root / ext4 ro,noatime 0 0\ntmpfs /run tmpfs rw 0 0\n"
    assert health.readonly_root(rw) is False
    assert health.readonly_root(ro) is True
    assert health.readonly_root("tmpfs /run tmpfs rw 0 0\n") is None


def test_collect_alerts_and_notes_without_duplicates():
    alerts, notes = health.collect(throttled=0x50005, mounts_text="/dev/root / ext4 ro 0 0\n")
    assert alerts == ["UNDERVOLT", "THROTTLED", "RO-FS"]
    assert notes == []                                           # to samo juz jest w alertach
    alerts, notes = health.collect(throttled=0x50000, mounts_text="/dev/root / ext4 rw 0 0\n")
    assert alerts == [] and notes == ["UV", "THR"]               # wystapilo, ale juz nie trwa
    assert health.collect(throttled=0, mounts_text="") == ([], [])
