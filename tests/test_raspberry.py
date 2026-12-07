"""Testy raspberry.py i integracji malinki z dashboardem - bez Pi i ekranu."""

import itertools

import pytest

import dashboard as dash
import raspberry as r

Mood = r.Mood


def plain(mood, frame=0):
    return [t.plain for t in r.rows(mood, frame)]


def styles(mood, frame=0):
    return {span.style for t in r.rows(mood, frame) for span in t.spans if span.style}


def test_base_sprite_matches_pattern_with_blocks():
    rows = plain(Mood(cpu=5, temp=50))
    assert len(rows) == r.HEIGHT
    for row, (pattern, _) in zip(rows, r.PATTERN):
        assert len(row) == r.WIDTH
        assert row.replace("█", "#").replace("░", ".") == pattern or "▀" in pattern \
            or "▄" in pattern


def test_every_state_and_frame_keeps_the_grid():
    flags = dict(undervolt=True, rofs=True, mesh_down=True, docker_bad=True, sleeping=True)
    moods = [Mood(), Mood(temp=70), Mood(temp=95, cpu=99), Mood(net_kbs=9000, temp=50),
             Mood(poke_age=0.3), Mood(temp=90, poke_age=0.1, net_kbs=5000, **flags)]
    for mood, frame in itertools.product(moods, range(48)):
        rows = plain(mood, frame)
        assert len(rows) == r.HEIGHT and all(len(row) == r.WIDTH for row in rows), (mood, frame)


def test_rendering_is_deterministic_per_frame():
    mood = Mood(undervolt=True, temp=70)
    assert plain(mood, 7) == plain(mood, 7)
    assert plain(mood, 7) != plain(mood, 8)           # a animacja sie rusza


def test_only_cp437_safe_characters():
    allowed = set(" █░▄▀'.,?-ozZo")
    flags = dict(undervolt=True, rofs=True, mesh_down=True, docker_bad=True, sleeping=True)
    for frame in range(24):
        for mood in (Mood(temp=95, net_kbs=9000, **flags), Mood(temp=70, poke_age=0.1)):
            assert set("".join(plain(mood, frame))) <= allowed


def test_sweat_appears_with_temperature_only():
    assert "'" not in "".join(plain(Mood(temp=50), 0))
    assert any("cyan" in s for s in styles(Mood(temp=70), 0))
    assert not any("cyan" in s for s in styles(Mood(temp=50), 0))
    drops_warm = sum(row.count(c) for row in plain(Mood(temp=70), 0) for c in "',.")
    drops_hot = sum(sum(row.count(c) for c in "',.") for f in range(8) for row in plain(Mood(temp=90), f))
    assert drops_warm <= 1 and drops_hot >= 2


def test_hot_malinka_shakes_sideways():
    a, b = plain(Mood(temp=90), 0), plain(Mood(temp=90), 1)
    assert a != b
    assert [row.strip() for row in a] != [row.strip() for row in plain(Mood(temp=50), 0)] or a != b
    # ten sam ksztalt, przesuniety o kolumne (krople moga dojsc w pustych komorkach)
    assert a[4].lstrip(" ") != a[4] or b[4].lstrip(" ") != b[4]


def test_hot_fruit_blinks_between_red_and_yellow():
    seen = {s for f in range(4) for s in styles(Mood(temp=90), f)}
    assert {"bold red", "bold yellow"} <= seen
    assert "bold yellow" not in {s for f in range(4) for s in styles(Mood(temp=50), f)}


def test_undervolt_flickers_and_full_blackout_every_sixth_frame():
    base = plain(Mood(temp=50), 0)
    dim = [sum(row.count("░") for row in plain(Mood(undervolt=True, temp=50), f)) for f in range(6)]
    base_dim = sum(row.count("░") for row in base)
    assert all(d > base_dim for d in dim[:5])
    blackout = plain(Mood(undervolt=True, temp=50), 5)
    assert not any("█" in row[3:] or "█" in row for row in blackout[3:])


def test_rofs_cracks_and_docker_bites_the_fruit():
    base = "".join(plain(Mood(temp=50)))
    cracked = "".join(plain(Mood(temp=50, rofs=True)))
    bitten = "".join(plain(Mood(temp=50, docker_bad=True)))
    assert cracked != base and bitten != base
    assert cracked.count("█") < base.count("█")
    assert bitten.count("█") < base.count("█")
    assert plain(Mood(temp=50, rofs=True), 0) == plain(Mood(temp=50, rofs=True), 3)   # statyczne


def test_mesh_down_greys_out_and_blinks_question_mark():
    assert not any("bold" in s for s in styles(Mood(temp=50, mesh_down=True), 0) if "red" in s)
    marks = ["".join(plain(Mood(temp=50, mesh_down=True), f)).count("?") for f in range(4)]
    assert sorted(set(marks)) == [0, 1]


def test_network_traffic_drops_seeds_scaled_by_rate():
    def seeds(kbs):
        return sum("".join(plain(Mood(temp=50, net_kbs=kbs), f)).count(".") for f in range(16))
    quiet, busy, flood = seeds(0), seeds(500), seeds(5000)
    assert quiet < busy < flood


def test_night_malinka_sleeps_unless_something_is_wrong():
    asleep = plain(Mood(temp=40, sleeping=True), 12)
    assert "-" in "".join(asleep)                            # zamkniete oczy
    assert "▄" not in asleep[0]                         # liscie opadly
    assert "Z" in "".join(asleep)
    for awake in (Mood(temp=40, sleeping=True, undervolt=True),
                  Mood(temp=90, sleeping=True),
                  Mood(temp=40, sleeping=True, rofs=True)):
        rows = plain(awake, 12)
        assert "▄" in rows[0] or "▄" in plain(awake, 13)[0]   # liscie stoja (drzenie przesuwa)
        assert "Z" not in "".join(rows) and "z" not in "".join(rows)
    poked = plain(Mood(temp=40, sleeping=True, poke_age=0.1), 12)
    assert "Z" not in "".join(poked)                         # dotkniecie budzi
    # zzz dochodzi stopniowo: 0 -> 3 liter w kolejnych sekundach
    letters = [sum(ch in "zZ" for ch in "".join(plain(Mood(temp=40, sleeping=True), f * 4))) for f in range(4)]
    assert letters == [0, 1, 2, 3]


def test_poke_lifts_then_settles():
    assert [r.poke_lift(a) for a in (None, 0.1, 0.3, 0.5, 0.79, 0.8, 5)] == [0, 1, 2, 1, 0, 0, 0]
    base = plain(Mood(temp=50, poke_age=None))
    lifted = plain(Mood(temp=50, poke_age=0.3))
    assert lifted != base and lifted[-1].strip() == "" and lifted[-2].strip() == ""
    assert plain(Mood(temp=50, poke_age=2.0)) == base
    assert "o" in "".join(plain(Mood(temp=50, poke_age=0.1)))        # mrugniecie


def test_leaf_breathing_is_slower_when_idle_and_faster_under_load():
    def toggles(cpu):
        seq = [next(s for s in styles(Mood(cpu=cpu, temp=40), f) if "green" in s) for f in range(8)]
        return sum(a != b for a, b in zip(seq, seq[1:]))
    assert toggles(10) < toggles(60)
    assert "bold yellow" in styles(Mood(cpu=95, temp=40), 0)


# ── integracja z dashboardem ────────────────────────────────────────────────
@pytest.fixture
def reset_poke():
    dash._poke["at"] = None
    yield
    dash._poke["at"] = None


def test_in_raspberry_hit_test_only_on_system_page_and_art_area():
    assert dash.in_raspberry(0, 0.85, 0.4)          # prawy gorny obszar malinki
    assert not dash.in_raspberry(1, 0.85, 0.4)      # inna strona
    assert not dash.in_raspberry(0, 0.2, 0.4)       # lewa kolumna
    assert not dash.in_raspberry(0, 0.85, 0.05)     # naglowek
    assert not dash.in_raspberry(0, 0.85, 0.95)     # pasek na dole


def test_poke_age_and_mood_reflect_state(reset_poke, monkeypatch):
    assert dash.poke_age() is None
    dash.poke()
    assert 0 <= dash.poke_age() < 1
    monkeypatch.setattr(dash, "_page_problems", {1: ["web"], 2: ["MESH"]})
    snap = dict(cpu_avg=12, temp=71, hw_alerts=["UNDERVOLT", "RO-FS"], hw_notes=[])
    mood = dash.raspberry_mood(snap)
    assert (mood.undervolt, mood.rofs, mood.mesh_down, mood.docker_bad) == (True, True, True, True)
    assert mood.temp_warn == dash.THRESHOLDS["temp"][0] and mood.temp_hot == dash.THRESHOLDS["temp"][1]
    assert mood.poke_age is not None


def test_animate_disabled_gives_base_mood(monkeypatch):
    monkeypatch.setitem(dash.CFG["raspberry"], "animate", False)
    mood = dash.raspberry_mood(dict(cpu_avg=5, temp=90, hw_alerts=["UNDERVOLT"], hw_notes=[]))
    assert mood.undervolt is False and mood.poke_age is None


def test_sleeping_follows_configured_window(monkeypatch):
    from datetime import datetime as real

    class Fixed(real):
        @classmethod
        def now(cls, tz=None):
            return real(2026, 12, 7, 2, 30)

    monkeypatch.setattr(dash, "datetime", Fixed)
    snap = dict(cpu_avg=1, temp=40, hw_alerts=[], hw_notes=[])
    assert dash.raspberry_mood(snap).sleeping is True            # 02:30 w oknie 23:00-06:00
    monkeypatch.setitem(dash.CFG["raspberry"], "sleep_from", "")
    assert dash.raspberry_mood(snap).sleeping is False


def test_animation_frames_use_cached_data_not_psutil(monkeypatch):
    dash.page_system()                                            # wypelnia cache
    calls = []
    monkeypatch.setattr(dash.psutil, "cpu_percent", lambda **k: calls.append(1) or [0.0])
    monkeypatch.setattr(dash.health, "collect", lambda: calls.append(1) or ([], []))
    frames = [dash.build_frame(0, animate=True) for _ in range(3)]
    assert calls == [] and len(frames) == 3
    assert len(dash.page_system(refresh=False)) == dash.CONTENT_ROWS


def test_system_page_rows_still_fit_with_every_malinka_state(monkeypatch):
    monkeypatch.setattr(dash.health, "collect", lambda: (["UNDERVOLT", "RO-FS"], ["UV"]))
    dash.system_snapshot(refresh=True)
    for frame in range(12):
        rows = dash.page_system(refresh=False, frame=frame)
        assert len(rows) == dash.CONTENT_ROWS
        assert all(len(row.plain) <= dash.CONTENT_WIDTH for row in rows if hasattr(row, "plain"))


def test_config_has_raspberry_section_with_sane_defaults():
    cfg = dash.CFG["raspberry"]
    assert cfg["animate"] is True and cfg["fps"] >= 1 and cfg["poke"] is True
