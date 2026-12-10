"""Testy stats.py (PiterDrop, historia, zapisy SD) i monitor.py (alerty ntfy z histereza)."""

import json
from types import SimpleNamespace

import pytest

import monitor
import stats


# ── stats: skrzynka PiterDrop ───────────────────────────────────────────────
def test_parse_drop_accepts_valid_json_and_rejects_garbage():
    good = json.dumps({"n": 3, "b": 10, "parts": 0, "old": 1.0, "new": 2.0, "name": "a.jpg"})
    assert stats.parse_drop("noise\n" + good)["n"] == 3
    for bad in ("", "null", "[]", "{", '{"n": "x"}', None):
        assert stats.parse_drop(bad) is None


def test_read_drop_runs_docker_exec_in_the_container():
    calls = []

    def runner(cmd, timeout):
        calls.append(cmd)
        return '{"n": 1, "b": 5, "parts": 0, "old": null, "new": null, "name": ""}'

    info = stats.read_drop("copyparty", "/w/drop", runner=runner)
    assert info["n"] == 1
    assert calls[0][:4] == ["docker", "exec", "copyparty", "python3"] and calls[0][-1] == "/w/drop"
    assert stats.read_drop("x", "/p", runner=lambda c, t: None) is None


def test_drop_script_counts_files_and_skips_partials_and_dotfiles(tmp_path):
    import subprocess
    import sys
    (tmp_path / "a.jpg").write_bytes(b"x" * 100)
    (tmp_path / "b.txt").write_bytes(b"y" * 50)
    (tmp_path / "pd-abc.pdpart").write_bytes(b"z" * 999)
    (tmp_path / ".hidden").write_bytes(b"h")
    out = subprocess.check_output([sys.executable, "-c", stats._DROP_SCRIPT, str(tmp_path)], text=True)
    info = stats.parse_drop(out)
    assert (info["n"], info["b"], info["parts"]) == (2, 150, 1)
    gone = subprocess.check_output([sys.executable, "-c", stats._DROP_SCRIPT, str(tmp_path / "nope")], text=True)
    assert stats.parse_drop(gone) is None


def test_poller_does_not_block_and_refreshes_after_interval():
    clock = {"t": 0.0}
    calls = []
    poller = stats.Poller(lambda: calls.append(1) or len(calls), interval=10,
                          clock=lambda: clock["t"], threaded=False)
    assert poller.get() == 1 and poller.get() == 1          # drugi odczyt z cache
    clock["t"] = 11
    assert poller.get() == 2                                  # po interwale odswieza (tu: synchronicznie)
    assert poller.get() == 2
    boom = stats.Poller(lambda: 1 / 0, threaded=False)
    assert boom.get() is None and boom.get() is None          # wyjatek nie wywraca dashboardu


# ── stats: historia ─────────────────────────────────────────────────────────
def test_history_averages_observations_per_interval():
    h = stats.History(interval=60, length=5, first_after=60)
    for t, v in ((0, 10), (20, 20), (40, 30)):
        assert not h.observe(t, cpu=v)
    assert h.observe(60, cpu=40, sd=1000)
    assert h.series("cpu") == [25.0]                          # srednia 10,20,30,40
    assert h.series("sd") == [1000]                           # klucz skumulowany: ostatnia wartosc


def test_history_first_sample_comes_early_and_ring_is_bounded():
    h = stats.History(interval=180, length=3, first_after=20)
    h.observe(0, cpu=1)
    assert h.observe(20, cpu=1) and not h.samples[0]["t"] - 20
    for i in range(1, 10):
        h.observe(20 + 180 * i, cpu=i)
    assert len(h.samples) == 3


def test_history_per_hour_and_deltas():
    h = stats.History(interval=60, length=60, first_after=60, last_keys=("sd",))
    for minute in range(0, 31):                               # 100 kB na minute
        h.observe(minute * 60, sd=minute * 100_000)
    assert h.per_hour("sd") == pytest.approx(6_000_000)       # 100 kB/min = 6 MB/h
    assert all(d == 100_000 for d in h.deltas("sd"))
    short = stats.History(interval=60, first_after=60)
    short.observe(0, sd=0)
    short.observe(60, sd=5)
    assert short.per_hour("sd") is None                       # za malo historii na wiarygodna liczbe


def test_sd_written_picks_the_system_disk_only():
    io = {"mmcblk0p1": SimpleNamespace(write_bytes=1), "mmcblk0": SimpleNamespace(write_bytes=42),
          "PhysicalDrive0": SimpleNamespace(write_bytes=7)}
    assert stats.sd_written(io) == 42
    assert stats.sd_written({"PhysicalDrive0": SimpleNamespace(write_bytes=7)}) is None
    assert stats.sd_written(None) is None


def test_lin_bar_has_fixed_width_and_scales_linearly():
    assert len(stats.lin_bar([1, 2], 0, 100, 10)) == 10
    assert stats.lin_bar([0, 100], 0, 100, 2) == "░█"
    assert stats.lin_bar(range(100), 0, 99, 5).strip() != ""
    assert stats.lin_bar([], 0, 1, 4) == "    "


def test_formatters():
    assert stats.fmt_age(45) == "45s" and stats.fmt_age(600) == "10m"
    assert stats.fmt_age(3 * 3600 + 720) == "3h12m" and stats.fmt_age(3 * 86400) == "3d"
    assert stats.fmt_bytes(512) == "512B" and stats.fmt_bytes(2 * 1024 ** 2) == "2.0M"
    assert stats.fmt_bytes(150 * 1024 ** 2) == "150M"


# ── monitor: alerty z histereza ─────────────────────────────────────────────
def make_notifier(**kw):
    sent, clock = [], {"t": 1000.0}
    n = monitor.AlertNotifier(lambda kind, text: sent.append((kind, text)),
                              clock=lambda: clock["t"], **kw)
    return n, sent, clock


def test_alert_key_ignores_changing_values():
    assert monitor.alert_key("CPU 93%") == "CPU" and monitor.alert_key("") == ""


def test_alert_needs_confirm_ticks_before_notifying():
    n, sent, _ = make_notifier(confirm=3, clear=2, cooldown=0)
    n.update(["CPU 95%"]); n.update(["CPU 96%"])
    assert sent == []                                         # chwilowy skok nie dzwoni
    n.update(["CPU 97%"])
    assert sent == [("alert", "CPU 97%")]
    n.update(["CPU 98%"])
    assert len(sent) == 1                                     # trwajacy alert nie spamuje


def test_short_spike_resets_the_streak():
    n, sent, _ = make_notifier(confirm=3, cooldown=0)
    n.update(["CPU 95%"]); n.update(["CPU 95%"]); n.update([]); n.update(["CPU 95%"]); n.update(["CPU 95%"])
    assert sent == []


def test_resolved_only_after_clear_ticks():
    n, sent, _ = make_notifier(confirm=1, clear=3, cooldown=0)
    n.update(["TEMP 82C"])
    n.update([]); n.update(["TEMP 81C"]); n.update([]); n.update([])
    assert [k for k, _ in sent] == ["alert"]                  # migniecie nie konczy alertu
    n.update([])
    assert [k for k, _ in sent] == ["alert", "resolved"]


def test_cooldown_blocks_flapping_notifications():
    n, sent, clock = make_notifier(confirm=1, clear=1, cooldown=900)
    n.update(["MESH"]); n.update([])                          # alert + rozwiazanie
    n.update(["MESH"])                                        # wraca od razu: w cooldownie
    assert [k for k, _ in sent] == ["alert", "resolved"]
    clock["t"] += 901
    n.update(["MESH"])
    assert [k for k, _ in sent] == ["alert", "resolved", "alert"]


def test_independent_alerts_are_tracked_separately():
    n, sent, _ = make_notifier(confirm=1, cooldown=0)
    n.update(["CPU 95%", "DROP 91%"])
    assert {t for _, t in sent} == {"CPU 95%", "DROP 91%"}


def test_ntfy_sender_posts_title_priority_and_bearer_token():
    seen = {}

    def opener(req, timeout):
        seen.update(url=req.full_url, body=req.data, headers=dict(req.header_items()), timeout=timeout)

    send = monitor.make_ntfy_sender("http://ntfy:8081/", "/deck", host="rpi", token="tk", opener=opener)
    assert send.target == "http://ntfy:8081/deck"
    send.deliver("alert", "TEMP 82C")
    assert seen["url"] == "http://ntfy:8081/deck" and seen["body"] == b"TEMP 82C"
    assert seen["headers"]["Title"] == "rpi: ALERT" and seen["headers"]["Priority"] == "high"
    assert seen["headers"]["Authorization"] == "Bearer tk"
    send.deliver("resolved", "TEMP 82C")
    assert seen["headers"]["Priority"] == "default" and b"wrocilo" in seen["body"]


def test_ntfy_sender_swallows_network_errors():
    def opener(req, timeout):
        raise OSError("down")

    monitor.make_ntfy_sender("http://x", "t", opener=opener).deliver("alert", "A")   # bez wyjatku
