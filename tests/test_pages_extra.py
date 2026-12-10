"""Strony DROP / TREND / STORE, historia, alerty i powiadomienia w dashboard.py."""

import re
import time

import pytest
from rich.console import Console

import config as config_mod
import dashboard as dash
import monitor
import stats


@pytest.fixture(autouse=True)
def stubs(isolate_environment, monkeypatch):
    dash._page_problems.clear()
    monkeypatch.setattr(dash, "check_host", lambda host, cache_seconds=8: ("online 9ms", "green"))
    monkeypatch.setattr(dash, "disk_counters", lambda: None)
    yield
    dash._page_problems.clear()


def lines_of(rows):
    con = Console(width=56, record=True, force_terminal=False, file=__import__("io").StringIO())
    for row in rows:
        con.print(row)
    return con.export_text().splitlines()


def info(n=8, used_mb=200, old_h=3, new_min=4, parts=1):
    now = time.time()
    return {"n": n, "b": used_mb * 1024 * 1024, "parts": parts,
            "old": now - old_h * 3600, "new": now - new_min * 60, "name": "IMG_2041.jpg"}


# ── konfiguracja i uklad stron ──────────────────────────────────────────────
def test_new_pages_are_registered_with_short_tab_labels():
    names = [n for n, _ in dash.PAGES]
    assert names[:3] == ["SYSTEM", "DOCKER", "NET"]
    assert {"DROP", "TREND", "STORE"} <= set(names)
    assert dash.PAGE_INDEX["STORE"] == names.index("STORE")
    tabs = dash.page_tabs(dash.PAGE_INDEX["DROP"]).plain
    assert "DRP" in tabs and "TRD" in tabs and "STO" in tabs


def test_defaults_for_new_sections():
    cfg = config_mod.load(paths=[])
    assert cfg["piterdrop"]["container"] == "copyparty" and cfg["piterdrop"]["capacity_mb"] == 640
    assert cfg["notify"]["enabled"] is False                  # powiadomienia tylko na zyczenie
    merged = config_mod.merge(config_mod.DEFAULTS, {"notify": {"enabled": True, "topic": "x"}})
    assert merged["notify"]["enabled"] is True and merged["notify"]["topic"] == "x"
    assert merged["notify"]["confirm_ticks"] == 3


# ── DROP ────────────────────────────────────────────────────────────────────
def test_drop_page_shows_counts_usage_age_and_node(isolate_environment):
    dash.DROP.value = info()
    text = "\n".join(lines_of(dash.page_drop()))
    assert "PITERDROP INBOX" in text and "uploading 1" in text
    assert "200M" in text and "640M" in text and "31%" in text
    assert "oldest 3h00m" in text and re.search(r"expires in (32h59m|33h00m)", text)   # +- sekunda testu
    assert "IMG_2041.jpg" in text and "node pa" in text and "online 9ms" in text
    assert dash._page_problems[dash.PAGE_INDEX["DROP"]] == []


def test_drop_page_without_data_says_container_missing():
    dash.DROP.value = None
    text = "\n".join(lines_of(dash.page_drop()))
    assert "no data" in text and "copyparty" in text


def test_drop_alert_when_volume_nearly_full():
    dash.DROP.value = info(used_mb=600)                       # 94 % z 640
    assert dash.drop_alerts() == ["DROP 94%"]
    dash.page_drop()
    assert dash._page_problems[dash.PAGE_INDEX["DROP"]] == ["DROP 94%"]
    dash.DROP.value = info(used_mb=100)
    assert dash.drop_alerts() == []


def test_empty_drop_page_renders():
    dash.DROP.value = {"n": 0, "b": 0, "parts": 0, "old": None, "new": None, "name": ""}
    text = "\n".join(lines_of(dash.page_drop()))
    assert "files 0" in text and "oldest -" in text


# ── TREND ───────────────────────────────────────────────────────────────────
def test_trend_page_collecting_then_charts():
    assert "collecting" in "\n".join(lines_of(dash.page_trend()))
    for i in range(6):
        dash.HISTORY.observe(1000 + 60 * i, cpu=10 + i * 10, temp=40 + i, mem=50.0, sd=i * 1000)
    text = "\n".join(lines_of(dash.page_trend()))
    assert "TEMP" in text and "CPU" in text and "MEM" in text
    assert "now" in text and "last " in text and "1 col = 1m" in text


# ── STORE / SD ──────────────────────────────────────────────────────────────
def feed_sd(mb_per_min, minutes=30):
    for minute in range(minutes + 1):
        dash.HISTORY.observe(minute * 60, sd=int(minute * mb_per_min * 1024 * 1024))


def test_store_page_without_history_says_collecting():
    text = "\n".join(lines_of(dash.page_store()))
    assert "collecting" in text and "n/a" in text


def test_store_alert_when_sd_writes_exceed_limit():
    feed_sd(mb_per_min=10)                                    # 600 MB/h > 300
    alerts = dash.store_alerts()
    assert len(alerts) == 1 and alerts[0].startswith("SDW ") and alerts[0].endswith("M/h")
    text = "\n".join(lines_of(dash.page_store()))
    assert "HIGH" in text


def test_store_ok_when_writes_are_low():
    feed_sd(mb_per_min=0.1)                                   # 6 MB/h
    assert dash.store_alerts() == []
    assert "LOW" in "\n".join(lines_of(dash.page_store()))


def test_store_page_shows_drop_usage():
    dash.DROP.value = info(used_mb=320)
    text = "\n".join(lines_of(dash.page_store()))
    assert "DROP" in text and "50%" in text and "ROOT" in text and "RAM" in text


# ── historia i powiadomienia w petli ────────────────────────────────────────
def test_record_history_collects_metrics(monkeypatch):
    monkeypatch.setattr(dash, "get_cpu_temp", lambda: 55.0)
    dash.record_history(now=0)
    dash.record_history(now=61)
    assert dash.HISTORY.series("temp") == [55.0]
    assert dash.HISTORY.series("mem")


def test_notify_tick_feeds_all_page_alerts_to_notifier(monkeypatch):
    sent = []
    notifier = monitor.AlertNotifier(lambda k, t: sent.append((k, t)), confirm=2, cooldown=0)
    monkeypatch.setattr(dash, "NOTIFIER", notifier)
    dash.DROP.value = info(used_mb=620)
    dash._page_problems[0] = ["TEMP 82C"]                     # alert z innej strony, juz policzony
    dash.notify_tick()
    assert sent == []                                         # potwierdzenie dopiero po 2. ticku
    dash.notify_tick()
    assert {t for _, t in sent} == {"TEMP 82C", "DROP 97%"}


def test_notify_tick_is_harmless_without_notifier():
    dash.notify_tick()                                        # NOTIFIER=None: tylko odswieza alerty


def test_every_new_page_fits_the_screen_budget():
    dash.DROP.value = info()
    feed_sd(1)
    for name in ("DROP", "TREND", "STORE"):
        rows = dash.PAGES[dash.PAGE_INDEX[name]][1]()
        assert len(rows) == dash.CONTENT_ROWS
        for line in lines_of(rows):
            assert len(re.sub(r"\s+$", "", line)) <= dash.CONTENT_WIDTH


def test_deploy_and_install_ship_every_local_module():
    """Brakujacy plik w deploy.sh/install.sh = ImportError i petla restartow na Pi."""
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    src = (root / "dashboard.py").read_text(encoding="utf-8")
    local = {m for m in re.findall(r"^(?:import|from) (\w+)", src, re.M) if (root / f"{m}.py").is_file()}
    assert {"stats", "monitor", "health", "mesh", "config", "raspberry"} <= local
    for script in ("deploy.sh", "install.sh"):
        text = (root / script).read_text(encoding="utf-8")
        for module in local | {"dashboard"}:
            assert f"{module}.py" in text, f"{script} nie kopiuje {module}.py"
