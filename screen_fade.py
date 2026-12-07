#!/usr/bin/env python3
"""screen_fade.py - wygaszanie ekranu dotykiem (Cyberdeck RPi4).

Jedno dotkniecie panelu przygasza ekran (plynna rampa jasnosci, jesli sprzet
udostepnia /sys/class/backlight; w przeciwnym razie blank framebuffera),
kolejne dotkniecie go wybudza. Pierwsze dotkniecie wygaszonego ekranu TYLKO
wybudza - nie gasi go z powrotem (cooldown po wybudzeniu + ignorowanie
dotkniec w trakcie animacji).

Modul jest defensywny: na Windowsie (dev) nie ma evdev ani O_NOCTTY, wiec
fader po prostu nic nie robi zamiast wywalac dashboard.
"""

import glob
import os
import select
import struct
import threading
import time
from collections import deque, namedtuple

# --- evdev ----------------------------------------------------------------
EV_KEY = 1
EV_ABS = 3

ABS_X = 0x00
ABS_Y = 0x01
BTN_TOUCH = 0x14A
BTN_LEFT = 0x110
ABS_MT_TRACKING_ID = 0x39

# Dotkniecie z z normalizowanymi wspolrzednymi i strefa ekranu (left/center/right).
Tap = namedtuple("Tap", "zone x y")

# struct input_event: struct timeval (dwa long) + type, code (u16) + value (s32).
# Natywny rozmiar, bo na 32-bit ARM long ma 4 bajty, a na x86-64 - 8.
INPUT_EVENT = struct.Struct("@llHHi")

IS_WINDOWS = os.name == "nt"

# FBIOBLANK _IOW('F', 0x11, int) - blankowanie framebuffera bez zapisu do sysfs,
# ktory czesto jest root-only, podczas gdy /dev/fbN nalezy do grupy video.
FBIOBLANK = 0x40044611

EVIOCGNAME_LEN = 256
EVIOCGNAME = (2 << 30) | (EVIOCGNAME_LEN << 16) | (ord("E") << 8) | 0x06


def _open_touch_device(path):
    """Otwiera urzadzenie wejsciowe bez przejmowania terminala.

    O_NOCTTY nie istnieje na Windowsie - getattr(..., 0) sprawia, ze dev
    dziala tam, gdzie tej stalej nie ma.
    """
    flags = os.O_RDONLY | getattr(os, "O_NOCTTY", 0)
    return os.open(path, flags)


def _device_name(fd):
    """Nazwa urzadzenia evdev przez EVIOCGNAME (bez python-evdev)."""
    try:
        import fcntl
    except ImportError:
        return ""
    buf = bytearray(EVIOCGNAME_LEN)
    try:
        fcntl.ioctl(fd, EVIOCGNAME, buf, True)
    except OSError:
        return ""
    return buf.split(b"\0", 1)[0].decode("utf-8", "replace")


def find_touch_device():
    """Sciezka do panelu dotykowego albo None.

    SCREEN_FADE_TOUCH wymusza urzadzenie; inaczej bierzemy pierwszy
    /dev/input/event* z "touch" w nazwie - klawiatura czy mysz nie moga
    gasic ekranu.
    """
    if IS_WINDOWS:
        return None
    forced = os.environ.get("SCREEN_FADE_TOUCH")
    if forced:
        return forced
    for path in sorted(glob.glob("/dev/input/event*")):
        try:
            fd = _open_touch_device(path)
        except OSError:
            continue
        try:
            if "touch" in _device_name(fd).lower():
                return path
        finally:
            os.close(fd)
    return None


def parse_events(data):
    """Surowy bufor evdev -> lista (type, code, value); ogony sa pomijane."""
    return [INPUT_EVENT.unpack_from(data, off)[2:]
            for off in range(0, len(data) - INPUT_EVENT.size + 1, INPUT_EVENT.size)]


def is_touch_down(event):
    """Czy zdarzenie rozpoczyna dotkniecie (bez ruchu, auto-repeat i puszczenia)."""
    etype, code, value = event
    if etype == EV_KEY and code in (BTN_TOUCH, BTN_LEFT):
        return value == 1
    if etype == EV_ABS and code == ABS_MT_TRACKING_ID:
        return value >= 0
    return False


def is_touch_up(event):
    """Czy zdarzenie konczy dotkniecie (puszczenie palca)."""
    etype, code, value = event
    if etype == EV_KEY and code in (BTN_TOUCH, BTN_LEFT):
        return value == 0
    if etype == EV_ABS and code == ABS_MT_TRACKING_ID:
        return value == -1
    return False


class ScreenFader:
    """Wygasza/wybudza ekran dotknieciem; bezpieczny no-op poza Linuxem.

    Stan czytany przez dashboard: is_on(). Metody sa thread-safe; animacja
    jasnosci dzieje sie w watku nasluchu, poza lockiem, zeby UI nie czekalo.
    """

    def __init__(self, touch_device=None, backlight_path=None, fb_blank_path=None,
                 fb_device=None, navigation=False, fade_steps=8, fade_interval=0.05,
                 touch_debounce=0.3, wake_cooldown=0.6, swipe_threshold=0.15,
                 hold_seconds=0.6, clock=time.monotonic, sleep=time.sleep):
        self.touch_device = touch_device
        self.backlight_path = backlight_path
        self.fb_blank_path = fb_blank_path
        self.fb_device = fb_device
        # navigation=True: dotkniecia trafiaja do poll_taps() (dashboard sam
        # decyduje o zmianie strony), zamiast od razu gasic ekran.
        self.navigation = navigation
        self.tap_axis = os.environ.get("SCREEN_FADE_TAP_AXIS", "x").lower()
        self.tap_invert = os.environ.get("SCREEN_FADE_TAP_INVERT", "") not in ("", "0")
        self.fade_steps = max(int(fade_steps), 1)
        self.fade_interval = fade_interval
        self.touch_debounce = touch_debounce
        self.wake_cooldown = wake_cooldown
        self.swipe_threshold = swipe_threshold
        self.hold_seconds = hold_seconds
        self.clock = clock
        self.sleep = sleep

        self._lock = threading.Lock()
        self._screen_on = True
        self._fading = False
        self._last_touch = float("-inf")
        self._wake_block_until = 0.0
        self._stop = threading.Event()
        self._thread = None

        self._taps = deque(maxlen=8)
        self._last_x = 0
        self._last_y = 0
        self._abs_ranges = {}
        self._pressed = False
        self._press_started = 0.0
        self._press_horizontal = 0.0
        self._press_x = 0.0
        self._press_y = 0.0

        self._max_brightness = 1
        self._saved_brightness = None

    # --- sprzet -----------------------------------------------------------
    @staticmethod
    def _read_int(path, default):
        try:
            with open(path) as f:
                return int(f.read().strip())
        except (OSError, ValueError):
            return default

    @staticmethod
    def _write(path, value):
        try:
            with open(path, "w") as f:
                f.write(str(value))
            return True
        except OSError:
            return False

    def _resolve_hardware(self):
        if self.backlight_path is None:
            candidates = sorted(glob.glob("/sys/class/backlight/*/brightness"))
            self.backlight_path = candidates[0] if candidates else None
        if self.backlight_path:
            directory = os.path.dirname(self.backlight_path)
            self._max_brightness = max(
                self._read_int(os.path.join(directory, "max_brightness"), 1), 1)
            self._saved_brightness = self._read_int(
                self.backlight_path, self._max_brightness)
        if self.fb_blank_path is None and self.fb_device is None:
            forced = os.environ.get("SCREEN_FADE_FB")
            if forced:
                if forced.startswith("/dev/"):
                    self.fb_device = forced
                else:
                    self.fb_blank_path = forced
        if self.fb_blank_path is None and self.fb_device is None:
            # Preferuj sysfs, ale tylko gdy user naprawde moze tam pisac;
            # inaczej zostaje ioctl na /dev/fbN (grupa video).
            for path in sorted(glob.glob("/sys/class/graphics/fb*/blank")):
                if os.access(path, os.W_OK):
                    self.fb_blank_path = path
                    break
            else:
                for path in sorted(glob.glob("/dev/fb*")):
                    if os.access(path, os.W_OK):
                        self.fb_device = path
                        break

    def _apply_brightness(self, fraction):
        if not self.backlight_path:
            return
        level = int(round(self._max_brightness * fraction))
        self._write(self.backlight_path, min(max(level, 0), self._max_brightness))

    def _set_blanked(self, blanked):
        if self.fb_blank_path and self._write(self.fb_blank_path, 1 if blanked else 0):
            return
        if self.fb_device:
            self._blank_device(blanked)

    def _blank_device(self, blanked):
        """Blank przez ioctl FBIOBLANK - dziala bez sudo, gdy /sys/.../blank
        jest root-only, a user ma dostep do /dev/fbN (grupa video)."""
        try:
            import fcntl
            fd = os.open(self.fb_device, os.O_RDWR)
        except OSError:
            return
        try:
            fcntl.ioctl(fd, FBIOBLANK, 1 if blanked else 0)
        except OSError:
            pass
        finally:
            os.close(fd)

    def _fade(self, turn_on):
        if turn_on:
            self._set_blanked(False)
        # Rampa jasnosci ma sens tylko z backlightem; bez niego od razu
        # przelaczamy stan i zostawiamy animacje CRT dashboardowi.
        steps = self.fade_steps if self.backlight_path else 1
        for step in range(steps + 1):
            if self._stop.is_set():
                break
            fraction = step / steps
            self._apply_brightness(fraction if turn_on else 1 - fraction)
            if step < steps:
                self.sleep(self.fade_interval)
        if turn_on:
            self._apply_brightness(1.0)
        else:
            self._set_blanked(True)

    # --- stan -------------------------------------------------------------
    def is_on(self):
        with self._lock:
            return self._screen_on

    def is_fading(self):
        with self._lock:
            return self._fading

    def handle_touch(self):
        """Reakcja na dotkniecie: przelacza ekran, z ochrona przed odbiciem."""
        with self._lock:
            now = self.clock()
            if self._fading:
                return
            if now - self._last_touch < self.touch_debounce:
                return
            if now < self._wake_block_until:
                return
            self._last_touch = now
            self._fading = True
            turn_on = not self._screen_on

        self._fade(turn_on)

        with self._lock:
            self._screen_on = turn_on
            self._fading = False
            if turn_on:
                # Pierwsze dotkniecie po wybudzeniu ma tylko wybudzac.
                self._wake_block_until = self.clock() + self.wake_cooldown
                # Stare tapy sprzed wygaszenia nie maja znaczenia po powrocie.
                self._taps.clear()

    # --- dotyk jako nawigacja ---------------------------------------------
    @staticmethod
    def zone_for(fraction):
        """Trzecia czesc szerokosci ekranu: left / center / right."""
        if fraction < 1 / 3:
            return "left"
        if fraction > 2 / 3:
            return "right"
        return "center"

    @staticmethod
    def _abs_range(fd, axis):
        """Zakres osi z EVIOCGABS; (0, 4095) gdy urzadzenie nie odpowie."""
        try:
            import fcntl

            buf = bytearray(24)  # struct input_absinfo: 6 x s32
            request = (2 << 30) | (len(buf) << 16) | (ord("E") << 8) | (0x40 + axis)
            fcntl.ioctl(fd, request, buf, True)
            _, low, high, _, _, _ = struct.unpack("iiiiii", buf)
            return (low, high)
        except (ImportError, OSError, struct.error):
            return (0, 4095)

    def _fraction(self, axis, value):
        low, high = self._abs_ranges.get(axis, (0, 4095))
        if high <= low:
            return 0.5
        fraction = min(max((value - low) / (high - low), 0.0), 1.0)
        return 1.0 - fraction if self.tap_invert else fraction

    def _screen_x(self):
        """Pozioma wspolrzedna ekranu 0..1 (z uwzglednieniem SCREEN_FADE_TAP_AXIS)."""
        if self.tap_axis == "y":
            return self._fraction(ABS_Y, self._last_y)
        return self._fraction(ABS_X, self._last_x)

    def _press_down(self):
        if self._pressed:      # drugie zdarzenie 'down' z tego samego dotkniecia
            return
        self._pressed = True
        self._press_started = self.clock()
        self._press_horizontal = self._screen_x()
        self._press_x = self._fraction(ABS_X, self._last_x)
        self._press_y = self._fraction(ABS_Y, self._last_y)

    def _press_up(self):
        if not self._pressed:
            return
        self._pressed = False
        if not self.is_on():
            return                 # ekran zgasił się w trakcie przytrzymania
        duration = self.clock() - self._press_started
        dx = self._screen_x() - self._press_horizontal

        if abs(dx) >= self.swipe_threshold:
            zone = "swipe_right" if dx > 0 else "swipe_left"
        elif duration >= self.hold_seconds:
            zone = "hold"
        else:
            zone = self.zone_for(self._press_horizontal)

        with self._lock:
            self._taps.append(Tap(zone, self._press_x, self._press_y))

    def poll_taps(self):
        """Oddaje i czysci zakolejkowane dotkniecia (Tap: strefa + wspolrzedne)."""
        with self._lock:
            taps = list(self._taps)
            self._taps.clear()
        return taps

    def _handle_event(self, event):
        """Jedno zdarzenie evdev: zapamietuje pozycje, obsluguje dotkniecie."""
        etype, code, value = event
        if etype == EV_ABS and code == ABS_X:
            self._last_x = value
        elif etype == EV_ABS and code == ABS_Y:
            self._last_y = value
        elif is_touch_down(event):
            if not self.is_on():
                self.handle_touch()      # pierwsze dotkniecie tylko budzi
            elif self.navigation:
                self._press_down()
            else:
                self.handle_touch()
        elif self.navigation and is_touch_up(event):
            self._press_up()

    # --- watek ------------------------------------------------------------
    def start(self):
        """Startuje nasluch dotyku; False gdy sprzet niedostepny (np. Windows)."""
        if IS_WINDOWS:
            return False
        if self._thread is not None:
            return True
        self._resolve_hardware()
        if self.touch_device is None:
            self.touch_device = find_touch_device()
        if self.touch_device is None:
            return False
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="screen-fade", daemon=True)
        self._thread.start()
        return True

    def stop(self, timeout=1.0):
        """Zatrzymuje watek i przywraca ekran do normalnego stanu."""
        self._stop.set()
        thread, self._thread = self._thread, None
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout)
        self._set_blanked(False)
        if self.backlight_path and self._saved_brightness is not None:
            self._write(self.backlight_path, self._saved_brightness)
        with self._lock:
            self._screen_on = True
            self._fading = False

    def _run(self):
        try:
            fd = _open_touch_device(self.touch_device)
        except OSError:
            return
        if not self._abs_ranges:
            self._abs_ranges = {ABS_X: self._abs_range(fd, ABS_X),
                                ABS_Y: self._abs_range(fd, ABS_Y)}
        try:
            while not self._stop.is_set():
                try:
                    ready, _, _ = select.select([fd], [], [], 0.2)
                except (OSError, ValueError):
                    break
                if not ready:
                    continue
                try:
                    data = os.read(fd, INPUT_EVENT.size * 64)
                except OSError:
                    break
                if not data:
                    break
                for event in parse_events(data):
                    self._handle_event(event)
        finally:
            os.close(fd)


if __name__ == "__main__":
    import sys

    if "--tap-test" in sys.argv:
        # Kalibracja: dotknij ekranu i sprawdz, czy strefa/wspolrzedne sie
        # zgadzaja (ew. ustaw SCREEN_FADE_TAP_AXIS / SCREEN_FADE_TAP_INVERT).
        fader = ScreenFader(navigation=True)
        if not fader.start():
            raise SystemExit("brak panelu dotykowego (ustaw SCREEN_FADE_TOUCH)")
        print("dotknij ekranu - Ctrl-C konczy")
        try:
            while True:
                for tap in fader.poll_taps():
                    print(f"zone={tap.zone:<11} x={tap.x:.3f} y={tap.y:.3f}")
                time.sleep(0.05)
        except KeyboardInterrupt:
            pass
        finally:
            fader.stop()
        raise SystemExit(0)

    # Reczne uruchomienie do testow na urzadzeniu: dotyk gasi/wybudza ekran.
    fader = ScreenFader()
    if not fader.start():
        raise SystemExit("brak panelu dotykowego (ustaw SCREEN_FADE_TOUCH)")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        fader.stop()
