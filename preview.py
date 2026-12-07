#!/usr/bin/env python3
"""preview.py - podglad stron dashboardu na komputerze, bez Raspberry Pi.

    python preview.py                  # wszystkie strony w terminalu (kolory ANSI)
    python preview.py --page net       # jedna strona (nazwa lub numer od 0)
    python preview.py --svg out        # zapis out-system.svg, out-docker.svg, ...
    python preview.py --svg out --page 2

Strony rysuja sie na tym samym budzecie 60x20 co na ekranie SPI, wiec to dobry
sposob na sprawdzenie layoutu (nic nie zawija sie, nic nie jest obciete) przed
deployem. Dane sa prawdziwe dla tej maszyny: brak Dockera, `tailscale` czy
czujnikow Pi pokazuje te same stany "brak danych" co na urzadzeniu.
"""

import argparse
import io
import sys

from rich.console import Console

import dashboard

WIDTH, HEIGHT = 60, 20


def page_names():
    return [name.lower() for name, _ in dashboard.PAGES]


def resolve_page(value):
    """Nazwa ('net') lub numer ('2') -> indeks strony; ValueError przy bledzie."""
    names = page_names()
    text = str(value).strip().lower()
    if text in names:
        return names.index(text)
    if text.isdigit() and int(text) < len(names):
        return int(text)
    raise ValueError(f"nieznana strona '{value}' (dostepne: {', '.join(names)}, albo 0-{len(names) - 1})")


def render(page_idx, record=True):
    """Renderuje jedna strone do konsoli 60x20; zwraca konsole (do export_*)."""
    # legacy_windows=False: na Windowsie Rich inaczej odejmuje 1 od szerokosci i wiersze
    # zawijalyby sie na podgladzie, choc na Pi (Linux) mieszcza sie co do znaku.
    console = Console(width=WIDTH, height=HEIGHT, record=record, force_terminal=True,
                      color_system="standard", legacy_windows=False, file=io.StringIO())
    console.print(dashboard.build_frame(page_idx))
    return console


def export_svg(page_idx):
    return render(page_idx).export_svg(title=f"cyberdeck // {page_names()[page_idx]}")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Podglad stron dashboardu bez Raspberry Pi.")
    parser.add_argument("--page", help="nazwa lub numer strony (domyslnie wszystkie)")
    parser.add_argument("--svg", metavar="PREFIKS", help="zapisz SVG jako PREFIKS-<strona>.svg")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):      # Windows: konsola nie zna blokow CP437/Unicode
        sys.stdout.reconfigure(encoding="utf-8")

    try:
        pages = [resolve_page(args.page)] if args.page is not None else range(len(dashboard.PAGES))
    except ValueError as err:
        parser.error(str(err))

    for idx in pages:
        if args.svg:
            path = f"{args.svg}-{page_names()[idx]}.svg"
            with open(path, "w", encoding="utf-8") as f:
                f.write(export_svg(idx))
            print(f"zapisano {path}")
        else:
            console = render(idx, record=False)
            sys.stdout.write(console.file.getvalue())
    return 0


if __name__ == "__main__":
    sys.exit(main())
