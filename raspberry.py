"""raspberry.py - malinka na stronie SYSTEM: nastroj zalezny od okolicznosci i animacje.

Sprite 13x10 z RASPBERRY_PATTERN jest plotnem, na ktorym efekty zmieniaja tylko
to, co trzeba: kolory (liscie / owoc), puste komorki (krople, "zzz", pestki) albo
wybrane komorki owocu (pekniecia, nadgryzienie, migotanie). Wszystko jest czysta
funkcja (Mood, frame) -> wiersze, wiec daje sie testowac i podgladac bez Pi.

Stany (priorytet od gory, efekty sie nakladaja):
  poke        - dotkniecie malinki: podskok + mrugniecie
  temp        - >= warn: pot; >= hot: drzenie i migotanie koloru owocu
  undervolt   - pestki migocza jak zarowka na slabym zasilaczu
  RO-FS       - pekniecie na owocu (system plikow tylko do odczytu)
  mesh down   - malinka blednie i dostaje migajace '?'
  docker      - nadgryziony prawy bok (kontener w stanie SICK/EXIT)
  siec        - z prawej odpadaja pestki, im wiecej ruchu, tym wiecej
  noc         - zasypia: oczy '-', opadajace liscie i 'z Z' (nie, gdy cos jest nie tak)

Znaki: tylko CP437 (fbcon) - bloki i ASCII. Paleta: zielen + czerwien/zolty; krople
potu maja wyjatkowo cyjan, bo to jedyny sygnal "woda" i nie myli sie z alarmem.
"""

import random
from collections import namedtuple

from rich.text import Text

WIDTH, HEIGHT = 13, 10

# Malinka 13x10. Poprzednia wersja (gladka kula + szypulka) czytala sie jako
# WISNIA - malina to owoc zbiorowy, wiec o rozpoznawalnosci decyduja widoczne
# pestkowce i ksztalt naparstkowy (szeroka gora, zwezajacy sie dol), a nie sama
# czerwien. Stad wzor dwutonowy: '#' to jasny pestkowiec, '.' to ciemniejszy
# szew miedzy nimi, a kolejne rzedy sa przesuniete wzgledem siebie.
PATTERN = [
    ("  ▄█▄   ▄█▄  ", True),
    ("  ▀██▄ ▄██▀  ", True),
    ("     ▀█▀     ", True),
    (" ##.##.##.## ", False),
    ("##.##.##.##.#", False),
    ("  ##.##.##.##", False),
    (" ##.##.##.## ", False),
    ("  #.##.##.#  ", False),
    ("   ##.##.##  ", False),
    ("    ▀###▀    ", False),
]

# Stan, na podstawie ktorego rysujemy. Wszystkie pola maja bezpieczne domyslne.
Mood = namedtuple("Mood", "cpu temp temp_warn temp_hot undervolt rofs mesh_down "
                          "docker_bad net_kbs sleeping poke_age")
Mood.__new__.__defaults__ = (0.0, None, 65, 80, False, False, False, False, 0.0, False, None)

FRUIT_WARN = 75          # od tej temperatury owoc zolknie (jak dotad)
POKE_SECONDS = 0.8
POKE_LIFT = ((0.2, 1), (0.4, 2), (0.6, 1))   # (do kiedy [s], o ile wierszy w gore)

# Tory efektow w pustych komorkach: (wiersz, kolumna). Efekt pisze tylko tam,
# gdzie jest spacja, wiec nigdy nie zasloni owocu.
SWEAT_LEFT = [(5, 0), (6, 0), (7, 0), (8, 0), (9, 0)]
SWEAT_RIGHT = [(6, 12), (7, 12), (8, 12), (9, 12)]
SEED_FALL = [(6, 12), (7, 12), (8, 12), (9, 12)]
ZZZ = [(2, 10, "z"), (1, 11, "z"), (0, 12, "Z")]
CRACK = [(3, 6), (4, 6), (5, 7), (6, 6), (7, 5), (8, 6), (9, 6)]
BITE = [(4, 11), (4, 12), (5, 10), (5, 11), (5, 12), (6, 10), (6, 11), (7, 10)]
EYES = (4, 3), (4, 9)


def _leaf_style(m, frame, fps):
    busy = m.cpu >= 40
    # Oddech: toggle co sekunde w spoczynku, co pol sekundy pod obciazeniem.
    period = max(fps // 2, 1) if busy else max(fps, 1)
    phase = (frame // period) % 2
    if m.cpu >= 80 or (m.temp or 0) >= m.temp_hot:
        return "bold yellow"
    if busy:
        return "bold green" if phase else "green"
    return "green" if phase else "dim green"


def _fruit_style(m, frame):
    temp = m.temp
    if temp is not None and temp >= m.temp_hot:
        return "bold yellow" if frame % 2 else "bold red"     # miga, ale nie jest alarmem tekstowym
    if temp is not None and temp >= FRUIT_WARN:
        return "bold yellow"
    return "bold red"


def _base(m, frame, fps):
    leaf, fruit = _leaf_style(m, frame, fps), _fruit_style(m, frame)
    canvas = []
    for pattern, is_leaf in PATTERN:
        style = leaf if is_leaf else fruit
        row = []
        for ch in pattern:
            if ch == " ":
                row.append([" ", ""])
            elif ch == "#":
                row.append(["█", style])
            elif ch == ".":
                row.append(["░", "red"])        # szew miedzy pestkowcami
            else:
                row.append([ch, style])
        canvas.append(row)
    return canvas


def _put(canvas, r, c, ch, style, only_blank=True):
    if 0 <= r < HEIGHT and 0 <= c < WIDTH and (not only_blank or canvas[r][c][0] == " "):
        canvas[r][c] = [ch, style]


def _is_awake_reason(m):
    """Czy cos jest nie tak na tyle, ze malinka nie zasypia."""
    return (m.undervolt or m.rofs or (m.temp or 0) >= m.temp_hot
            or (m.poke_age is not None and m.poke_age < POKE_SECONDS))


def _sweat(canvas, m, frame, fps):
    hot = (m.temp or 0) >= m.temp_hot
    step = frame // max(fps // 4, 1)             # krople spadaja ok. 4 pola/s
    drops = [(SWEAT_LEFT, 0)] + ([(SWEAT_RIGHT, 2)] if hot else [])
    for path, offset in drops:
        pos = (step + offset) % (len(path) + 1)  # +1: chwila bez kropli
        if pos < len(path):
            r, c = path[pos]
            _put(canvas, r, c, "'" if pos < 2 else ("," if pos < 3 else "."), "bold cyan")


def _seeds(canvas, m, frame, fps):
    step = frame // max(fps // 4, 1)
    count = 2 if m.net_kbs >= 2000 else 1
    for i in range(count):
        pos = (step + i * 2) % (len(SEED_FALL) + 1)
        if pos < len(SEED_FALL):
            r, c = SEED_FALL[pos]
            _put(canvas, r, c, ".", "red")


def _flicker(canvas, frame):
    rng = random.Random(frame)
    if frame % 6 == 5:                            # co jakis czas cale "zgasniecie"
        for row in canvas[3:]:
            for cell in row:
                if cell[0] == "█":
                    cell[:] = ["░", "red"]
        return
    for row in canvas[3:]:
        for cell in row:
            if cell[0] == "█" and rng.random() < 0.3:
                cell[:] = ["░", "red"]


def _grey(canvas, frame):
    for row in canvas:
        for cell in row:
            if cell[1] in ("bold red", "red", "bold yellow"):
                cell[1] = "dim red"
            elif cell[1] in ("bold green", "green"):
                cell[1] = "dim green"
    if frame % 4 < 2:
        _put(canvas, 0, 12, "?", "bold yellow")


def _sleep(canvas, frame, fps):
    canvas[0] = [[" ", ""] for _ in range(WIDTH)]           # liscie opadaja
    for row in canvas[1:3]:
        for cell in row:
            if cell[1]:
                cell[1] = "dim green"
    for r, c in EYES:
        _put(canvas, r, c, "-", "black on red", only_blank=False)
    stage = (frame // max(fps, 1)) % 4                        # 0..3 liter, kazda sekunde wiecej
    for r, c, ch in ZZZ[:stage]:
        _put(canvas, r, c, ch, "green")


def _shift(canvas, dx):
    blank = [" ", ""]
    for row in canvas:
        if dx > 0:
            row[:] = [list(blank)] * dx + row[:-dx]
        elif dx < 0:
            row[:] = row[-dx:] + [list(blank)] * (-dx)


def _lift(canvas, dy):
    for _ in range(dy):
        canvas.pop(0)
        canvas.append([[" ", ""] for _ in range(WIDTH)])


def poke_lift(age):
    """O ile wierszy malinka jest uniesiona w danej chwili po dotknieciu (0 poza animacja)."""
    if age is None or age >= POKE_SECONDS:
        return 0
    for until, lift in POKE_LIFT:
        if age < until:
            return lift
    return 0


def sprite(m, frame=0, fps=4):
    """Plotno 10 x 13 komorek [znak, styl] dla danego stanu i klatki animacji."""
    canvas = _base(m, frame, fps)
    poked = m.poke_age is not None and m.poke_age < POKE_SECONDS

    if m.sleeping and not _is_awake_reason(m):
        _sleep(canvas, frame, fps)
    if m.undervolt:
        _flicker(canvas, frame)
    if m.rofs:
        for r, c in CRACK:
            _put(canvas, r, c, " ", "", only_blank=False)
    if m.docker_bad:
        for r, c in BITE:
            _put(canvas, r, c, " ", "", only_blank=False)
    if m.temp is not None and m.temp >= m.temp_warn:
        _sweat(canvas, m, frame, fps)
    if m.net_kbs >= 200:
        _seeds(canvas, m, frame, fps)
    if m.mesh_down:
        _grey(canvas, frame)
    if poked:
        # Mrugniecie: lewe oko '-', prawe 'o'.
        (r1, c1), (r2, c2) = EYES
        _put(canvas, r1, c1, "-", "black on red", only_blank=False)
        _put(canvas, r2, c2, "o", "black on red", only_blank=False)
    if m.temp is not None and m.temp >= m.temp_hot:
        _shift(canvas, 1 if frame % 2 else -1)                # drzenie
    _lift(canvas, poke_lift(m.poke_age))
    return canvas


def rows(m, frame=0, fps=4):
    """Sprite jako 10 wierszy rich.Text, kazdy dokladnie WIDTH komorek."""
    result = []
    for row in sprite(m, frame, fps):
        text = Text()
        for ch, style in row:
            text.append(ch, style=style or None)
        result.append(text)
    return result
