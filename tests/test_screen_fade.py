"""Testy screen_fade.py - bez Raspberry Pi i bez prawdziwego evdev."""

import os
import re
import threading
import time

import pytest

import screen_fade as sf

requires_linux = pytest.mark.skipif(sf.IS_WINDOWS, reason="evdev/pipe wymaga Linuksa")


def pack_event(etype, code, value):
    return sf.INPUT_EVENT.pack(0, 0, etype, code, value)


class FakeClock:
    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now


def make_fader(**overrides):
    """Fader bez sprzetu: sztuczny zegar i sen, ktory tylko przesuwa czas."""
    clock = FakeClock()

    def sleep(seconds):
        clock.now += seconds

    options = dict(clock=clock, sleep=sleep, fade_steps=2, fade_interval=0.01,
                   touch_debounce=0.3, wake_cooldown=1.0)
    options.update(overrides)
    return sf.ScreenFader(**options), clock


# ── parsowanie evdev ───────────────────────────────────────────────────────
def test_parse_events_roundtrip():
    data = pack_event(sf.EV_KEY, sf.BTN_TOUCH, 1) + pack_event(0, 0, 0)
    assert sf.parse_events(data) == [(sf.EV_KEY, sf.BTN_TOUCH, 1), (0, 0, 0)]


def test_parse_events_ignores_partial_trailing_event():
    data = pack_event(sf.EV_KEY, sf.BTN_TOUCH, 1) + b"\x00\x01"
    assert sf.parse_events(data) == [(sf.EV_KEY, sf.BTN_TOUCH, 1)]


@pytest.mark.parametrize(
    "event, expected",
    [
        ((sf.EV_KEY, sf.BTN_TOUCH, 1), True),
        ((sf.EV_KEY, sf.BTN_TOUCH, 0), False),   # puszczenie
        ((sf.EV_KEY, sf.BTN_TOUCH, 2), False),   # auto-repeat
        ((sf.EV_KEY, sf.BTN_LEFT, 1), True),
        ((sf.EV_ABS, sf.ABS_MT_TRACKING_ID, 7), True),
        ((sf.EV_ABS, sf.ABS_MT_TRACKING_ID, -1), False),
        ((sf.EV_ABS, 0, 500), False),            # pozycja X - nie dotkniecie
    ],
)
def test_is_touch_down(event, expected):
    assert sf.is_touch_down(event) is expected


# ── stan ekranu i ochrona przed odbiciem ───────────────────────────────────
def test_touch_toggles_screen_off_and_on():
    fader, clock = make_fader()
    fader.handle_touch()
    assert not fader.is_on()
    clock.now += 0.5
    fader.handle_touch()
    assert fader.is_on()


def test_second_touch_within_debounce_is_ignored():
    fader, clock = make_fader()
    fader.handle_touch()
    assert not fader.is_on()
    clock.now += 0.1
    fader.handle_touch()
    assert not fader.is_on()


def test_first_touch_after_off_only_wakes():
    fader, clock = make_fader()
    fader.handle_touch()             # wygaszenie
    clock.now += 0.5
    fader.handle_touch()             # pierwsze dotkniecie - tylko wybudza
    assert fader.is_on()
    clock.now += 0.5                 # jeszcze w cooldownie po wybudzeniu
    fader.handle_touch()
    assert fader.is_on()
    clock.now += 1.0                 # cooldown minal - teraz gasi
    fader.handle_touch()
    assert not fader.is_on()


def test_touch_during_fade_is_ignored():
    clock = FakeClock()
    box = {}

    def sleep(seconds):
        clock.now += seconds
        if not box.get("touched"):
            box["touched"] = True
            box["fader"].handle_touch()   # dotyk w trakcie animacji

    fader = sf.ScreenFader(clock=clock, sleep=sleep, fade_steps=4, fade_interval=0.01,
                          touch_debounce=0.0, wake_cooldown=0.0)
    box["fader"] = fader
    fader.handle_touch()             # gaszenie; dotyk z sleep nie moze go odwrocic
    assert not fader.is_on()


# ── dotyk jako nawigacja ───────────────────────────────────────────────────
@pytest.mark.parametrize(
    "fraction, zone",
    [(0.0, "left"), (0.33, "left"), (0.5, "center"), (0.67, "right"), (1.0, "right")],
)
def test_zone_for_thirds(fraction, zone):
    assert sf.ScreenFader.zone_for(fraction) == zone


@pytest.mark.parametrize(
    "x, zone", [(0, "left"), (30, "left"), (50, "center"), (70, "right"), (100, "right")]
)
def test_navigation_queues_tap_zones(x, zone):
    fader, _ = make_fader(navigation=True)
    fader._abs_ranges = {sf.ABS_X: (0, 100), sf.ABS_Y: (0, 100)}
    fader._last_x = x
    fader._handle_event((sf.EV_KEY, sf.BTN_TOUCH, 1))
    fader._handle_event((sf.EV_KEY, sf.BTN_TOUCH, 0))
    assert [tap.zone for tap in fader.poll_taps()] == [zone]
    assert fader.is_on()            # nawigacja nie gasi ekranu


def test_navigation_detects_swipe():
    fader, clock = make_fader(navigation=True)
    fader._abs_ranges = {sf.ABS_X: (0, 100), sf.ABS_Y: (0, 100)}
    fader._last_x = 20
    fader._handle_event((sf.EV_KEY, sf.BTN_TOUCH, 1))
    clock.now += 0.2
    fader._last_x = 80
    fader._handle_event((sf.EV_KEY, sf.BTN_TOUCH, 0))
    assert fader.poll_taps()[0].zone == "swipe_right"


def test_navigation_detects_hold():
    fader, clock = make_fader(navigation=True)
    fader._abs_ranges = {sf.ABS_X: (0, 100), sf.ABS_Y: (0, 100)}
    fader._last_x = 50
    fader._handle_event((sf.EV_KEY, sf.BTN_TOUCH, 1))
    clock.now += 1.0
    fader._handle_event((sf.EV_KEY, sf.BTN_TOUCH, 0))
    assert fader.poll_taps()[0].zone == "hold"


def test_navigation_first_touch_after_off_wakes_without_tap():
    fader, clock = make_fader(navigation=True)
    fader.handle_touch()            # wygaszenie
    assert not fader.is_on()
    clock.now += 0.5
    fader._last_x = 90
    fader._handle_event((sf.EV_KEY, sf.BTN_TOUCH, 1))
    fader._handle_event((sf.EV_KEY, sf.BTN_TOUCH, 0))
    assert fader.is_on()            # tylko wybudzil
    assert fader.poll_taps() == []


def test_release_after_screen_off_does_not_queue_tap():
    fader, _ = make_fader(navigation=True)
    fader._abs_ranges = {sf.ABS_X: (0, 100), sf.ABS_Y: (0, 100)}
    fader._last_x = 90
    fader._handle_event((sf.EV_KEY, sf.BTN_TOUCH, 1))   # press
    fader.handle_touch()                               # ekran gasnie w trakcie
    assert not fader.is_on()
    fader._handle_event((sf.EV_KEY, sf.BTN_TOUCH, 0))   # release
    assert fader.poll_taps() == []


def test_wake_drops_stale_taps():
    fader, clock = make_fader(navigation=True)
    fader._taps.append(sf.Tap("right", 0.9, 0.5))
    fader.handle_touch()            # wygaszenie
    clock.now += 0.5
    fader.handle_touch()            # wybudzenie
    assert fader.is_on()
    assert fader.poll_taps() == []


def test_navigation_debounces_double_events():
    fader, _ = make_fader(navigation=True)
    fader._abs_ranges = {sf.ABS_X: (0, 100), sf.ABS_Y: (0, 100)}
    fader._last_x = 90
    fader._handle_event((sf.EV_KEY, sf.BTN_TOUCH, 1))
    fader._handle_event((sf.EV_ABS, sf.ABS_MT_TRACKING_ID, 1))   # ten sam dotyk
    fader._handle_event((sf.EV_KEY, sf.BTN_TOUCH, 0))
    fader._handle_event((sf.EV_ABS, sf.ABS_MT_TRACKING_ID, -1))  # to samo puszczenie
    assert len(fader.poll_taps()) == 1


def test_navigation_can_use_y_axis_and_invert(monkeypatch):
    monkeypatch.setenv("SCREEN_FADE_TAP_AXIS", "y")
    monkeypatch.setenv("SCREEN_FADE_TAP_INVERT", "1")
    fader, _ = make_fader(navigation=True)
    fader._abs_ranges = {sf.ABS_X: (0, 100), sf.ABS_Y: (0, 100)}
    fader._last_y = 10             # 0.1 -> invert -> 0.9 -> prawa strefa
    fader._handle_event((sf.EV_KEY, sf.BTN_TOUCH, 1))
    fader._handle_event((sf.EV_KEY, sf.BTN_TOUCH, 0))
    assert fader.poll_taps()[0].zone == "right"


# ── sprzet: podswietlenie i blank framebuffera ─────────────────────────────
def make_backlight(tmp_path, max_brightness=100, brightness=100):
    directory = tmp_path / "backlight"
    directory.mkdir()
    (directory / "max_brightness").write_text(f"{max_brightness}\n")
    path = directory / "brightness"
    path.write_text(f"{brightness}\n")
    blank = tmp_path / "blank"
    blank.write_text("0\n")
    return path, blank


def test_fade_dims_brightness_blanks_and_restores(tmp_path):
    brightness, blank = make_backlight(tmp_path)
    fader, clock = make_fader(backlight_path=str(brightness), fb_blank_path=str(blank))
    fader._resolve_hardware()

    fader.handle_touch()
    assert brightness.read_text().strip() == "0"
    assert blank.read_text().strip() == "1"

    clock.now += 0.5
    fader.handle_touch()
    assert brightness.read_text().strip() == "100"
    assert blank.read_text().strip() == "0"

    fader.stop()                    # stop zawsze przywraca stan wyjsciowy
    assert brightness.read_text().strip() == "100"


def test_stop_restores_screen_when_it_was_off(tmp_path):
    brightness, blank = make_backlight(tmp_path)
    fader, _ = make_fader(backlight_path=str(brightness), fb_blank_path=str(blank))
    fader._resolve_hardware()
    fader.handle_touch()
    assert not fader.is_on()

    fader.stop()
    assert fader.is_on()
    assert brightness.read_text().strip() == "100"
    assert blank.read_text().strip() == "0"


@requires_linux
def test_blank_falls_back_to_ioctl_for_fb_device(tmp_path, monkeypatch):
    import fcntl

    fb = tmp_path / "fb0"
    fb.write_text("")
    calls = []
    monkeypatch.setattr(fcntl, "ioctl",
                        lambda fd, request, arg: calls.append((request, arg)))
    fader, _ = make_fader(fb_device=str(fb))
    fader._set_blanked(True)
    fader._set_blanked(False)
    assert calls == [(sf.FBIOBLANK, 1), (sf.FBIOBLANK, 0)]


# ── przenosnosc: Windows bez O_NOCTTY i bez evdev ─────────────────────────
def test_open_touch_device_without_o_noctty(tmp_path, monkeypatch):
    monkeypatch.delattr(os, "O_NOCTTY", raising=False)   # jak na Windowsie
    path = tmp_path / "event0"
    path.write_text("")
    fd = sf._open_touch_device(str(path))
    try:
        assert fd >= 0
    finally:
        os.close(fd)


def test_find_touch_device_returns_none_on_windows(monkeypatch):
    monkeypatch.setattr(sf, "IS_WINDOWS", True)
    assert sf.find_touch_device() is None


def test_start_is_noop_on_windows(monkeypatch):
    fader, _ = make_fader()
    monkeypatch.setattr(sf, "IS_WINDOWS", True)
    assert fader.start() is False


def test_start_returns_false_without_touch_device(monkeypatch):
    fader, _ = make_fader()
    monkeypatch.setattr(sf, "find_touch_device", lambda: None)
    assert fader.start() is False


# ── watek nasluchu ────────────────────────────────────────────────────────
@requires_linux
def test_run_loop_handles_events_from_pipe(monkeypatch):
    fader, _ = make_fader()
    read_fd, write_fd = os.pipe()
    monkeypatch.setattr(sf, "_open_touch_device", lambda path: os.dup(read_fd))
    fader.touch_device = "/dev/null"

    thread = threading.Thread(target=fader._run, daemon=True)
    fader._thread = thread
    thread.start()
    try:
        os.write(write_fd, pack_event(sf.EV_KEY, sf.BTN_TOUCH, 1))
        deadline = time.time() + 2
        while fader.is_on() and time.time() < deadline:
            time.sleep(0.01)
        assert not fader.is_on()
    finally:
        fader.stop()
        os.close(write_fd)
        thread.join(1)
        os.close(read_fd)


# ── plynne wybudzenie paleta (ekran bez backlightu) ─────────────────────────
def green_levels(path):
    """Wartosc zielonego dla koloru nr 2 w kazdym zapisie palety, po kolei."""
    data = path.read_bytes().decode()
    return [int(m, 16) for m in re.findall(r"\x1b\]P2[0-9a-f]{2}([0-9a-f]{2})[0-9a-f]{2}", data)]


def test_palette_helpers():
    full = sf.scale_palette(sf.DEFAULT_PALETTE, 1.0)
    assert full == [tuple(c) for c in sf.DEFAULT_PALETTE]
    assert all(rgb == (0, 0, 0) for rgb in sf.scale_palette(sf.DEFAULT_PALETTE, 0.0))
    assert sf.scale_palette([(0, 255, 0)], 9.0) == [(0, 255, 0)]      # clamp
    seq = sf.palette_sequence([(0, 0, 0)] * 15 + [(255, 170, 1)])
    assert seq.count("\033]P") == 16 and seq.endswith("\033]PFffaa01")


def test_wake_without_backlight_fades_palette_in(tmp_path):
    tty = tmp_path / "tty1"
    tty.write_bytes(b"")
    fader, clock = make_fader(tty_path=str(tty), palette_steps=4)

    fader.handle_touch()                      # gaszenie: pelna paleta (CRT widoczny)
    assert green_levels(tty) == [0xAA]

    clock.now += 2.0
    fader.handle_touch()                      # wybudzenie: czern, potem rampa w gore
    fader._palette_thread.join(2)
    levels = green_levels(tty)
    assert levels[1] == 0                     # najpierw czern
    ramp = levels[2:]
    assert len(ramp) == 4 and ramp == sorted(ramp) and ramp[-1] == 0xAA
    assert len(set(ramp)) == 4                # naprawde stopniowo, nie skok

    fader.stop()
    assert green_levels(tty)[-1] == 0xAA      # stop zawsze oddaje pelna paleta


def test_palette_not_used_when_backlight_present(tmp_path):
    brightness, blank = make_backlight(tmp_path)
    tty = tmp_path / "tty1"
    tty.write_bytes(b"")
    fader, clock = make_fader(backlight_path=str(brightness), fb_blank_path=str(blank),
                              tty_path=str(tty))
    fader._resolve_hardware()
    fader.handle_touch()
    clock.now += 2.0
    fader.handle_touch()
    assert fader._palette_thread is None
    assert tty.read_bytes() == b""            # backlight robi rampe, paleta nietknieta


def test_touch_off_cancels_running_fade_in(tmp_path):
    tty = tmp_path / "tty1"
    tty.write_bytes(b"")
    gate = threading.Event()
    fader, clock = make_fader(tty_path=str(tty), palette_steps=4)

    def sleep(seconds):                       # blokuje tylko watek fade-in
        if threading.current_thread().name == "palette-fade-in":
            gate.wait(2)
        else:
            clock.now += seconds
    fader.sleep = sleep

    fader.handle_touch()                      # off
    clock.now += 2.0
    fader.handle_touch()                      # on -> watek fade-in utknal na sleep
    clock.now += 2.0
    fader.handle_touch()                      # off w trakcie fade-in
    before = green_levels(tty)                # stan po anulowaniu, przed zwolnieniem watku
    gate.set()
    fader._palette_thread.join(2)
    levels = green_levels(tty)
    assert levels == before                   # zanulowany watek nie zapisal juz niczego
    assert levels[-1] == 0xAA                 # anulowany fade-in nie zostawil przyciemnienia
    assert levels.count(0) == 1               # czern tylko raz (wybudzenie), zadnej rampy po anulowaniu
    fader.stop()


def test_unwritable_tty_disables_palette_fade(tmp_path):
    fader, clock = make_fader(tty_path=str(tmp_path / "missing" / "tty1"))
    fader.handle_touch()
    clock.now += 2.0
    fader.handle_touch()                      # nie wywala sie, ekran dziala dalej
    assert fader.is_on() and fader.tty_path is None
    fader.stop()


# ── auto-wygaszanie po bezczynnosci i noca ───────────────────────────────────
def test_parse_hhmm_and_window():
    assert sf.parse_hhmm("23:30") == 23 * 60 + 30
    assert sf.parse_hhmm("") is None and sf.parse_hhmm("25:00") is None
    assert sf.parse_hhmm("ab") is None
    night = (sf.parse_hhmm("23:00"), sf.parse_hhmm("07:00"))
    assert sf.in_window(23 * 60 + 30, *night) and sf.in_window(60, *night)
    assert not sf.in_window(12 * 60, *night)
    assert sf.in_window(12 * 60, 9 * 60, 17 * 60) and not sf.in_window(18 * 60, 9 * 60, 17 * 60)
    assert not sf.in_window(5, None, None) and not sf.in_window(5, 60, 60)


def _at(h, m=0):
    from datetime import datetime
    return datetime(2026, 12, 7, h, m)


def test_auto_off_disabled_by_default():
    fader, clock = make_fader()
    clock.now += 10_000
    assert fader.auto_off(_at(12)) is False and fader.is_on()


def test_auto_off_after_idle_and_touch_resets_timer():
    fader, clock = make_fader(idle_off_seconds=60, navigation=True)
    clock.now += 59
    assert fader.auto_off(_at(12)) is False
    fader._handle_event((sf.EV_KEY, sf.BTN_TOUCH, 1))             # dotyk = aktywnosc
    clock.now += 59
    assert fader.auto_off(_at(12)) is False
    clock.now += 2
    assert fader.auto_off(_at(12)) is True and not fader.is_on()
    assert fader.auto_off(_at(12)) is False                      # juz zgaszony


def test_auto_off_faster_at_night_only_inside_window():
    fader, clock = make_fader(night_start="23:00", night_end="07:00", night_idle_seconds=30)
    clock.now += 31
    assert fader.auto_off(_at(12)) is False                      # w dzien nic (idle_off = 0)
    assert fader.auto_off(_at(2)) is True and not fader.is_on()


def test_night_limit_wins_over_longer_idle_limit():
    fader, _ = make_fader(idle_off_seconds=600, night_start="22:00", night_end="06:00",
                          night_idle_seconds=30)
    assert fader.idle_limit(12 * 60) == 600
    assert fader.idle_limit(23 * 60) == 30


def test_auto_off_ignored_while_fading_and_wakes_by_touch():
    fader, clock = make_fader(idle_off_seconds=10)
    clock.now += 20
    fader._fading = True
    assert fader.auto_off(_at(12)) is False
    fader._fading = False
    assert fader.auto_off(_at(12)) is True
    clock.now += 5
    fader.handle_touch()                                          # dotyk budzi ekran zgaszony automatem
    assert fader.is_on()
    clock.now += 5
    assert fader.auto_off(_at(12)) is False                       # timer liczy sie od dotyku
