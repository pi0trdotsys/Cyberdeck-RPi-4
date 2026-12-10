#!/usr/bin/env bash
# deploy.sh - wgrywa dashboard na Pi z komputera deweloperskiego (np. przez Tailscale)
# i restartuje go, jesli skladnia jest poprawna.
#
#   ./deploy.sh user@pi-host          # host: nazwa z `tailscale status` albo adres 100.x
#   CYBERDECK_HOST=user@pi ./deploy.sh
#   ./deploy.sh --dry-run user@pi     # pokaz, co zostanie wyslane, nic nie zmieniaj
#
# Kolejnosc jest celowa: najpierw kopia, potem `py_compile` NA Pi, i dopiero
# restart. Blad skladni nie wylacza dzialajacego dashboardu (supervisor
# restartowalby go w kolko, a ekran swiecilby pusty).
# config.toml nie jest wysylany - to ustawienia urzadzenia.

set -euo pipefail

DRY=0
HOST="${CYBERDECK_HOST:-}"
while [ $# -gt 0 ]; do
    case "$1" in
        --dry-run) DRY=1; shift ;;
        -h|--help) sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        -*) echo "nieznana opcja: $1" >&2; exit 1 ;;
        *) HOST="$1"; shift ;;
    esac
done

if [ -z "$HOST" ]; then
    echo "Podaj host: ./deploy.sh user@host (albo ustaw CYBERDECK_HOST)." >&2
    exit 1
fi

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FILES=(dashboard.py screen_fade.py config.py mesh.py health.py raspberry.py stats.py monitor.py run-dashboard.sh)
REMOTE_DIR=".config/dashboard"

for f in "${FILES[@]}"; do
    [ -f "$SRC/$f" ] || { echo "brak pliku: $f" >&2; exit 1; }
done

if [ "$DRY" -eq 1 ]; then
    echo "[dry-run] $HOST:$REMOTE_DIR <- ${FILES[*]}"
    exit 0
fi

echo "==> Kopiuje na $HOST:$REMOTE_DIR"
ssh "$HOST" "mkdir -p ~/$REMOTE_DIR ~/.config/tmux"
if command -v rsync >/dev/null 2>&1 && ssh "$HOST" "command -v rsync" >/dev/null 2>&1; then
    (cd "$SRC" && rsync -a "${FILES[@]}" "$HOST:$REMOTE_DIR/")
else
    (cd "$SRC" && scp -q "${FILES[@]}" "$HOST:$REMOTE_DIR/")
fi

# session.sh trzyma komende okna dashboardu (run-dashboard.sh) - bez niego stara sesja
# tmux, zalozona starsza wersja, restartowalaby zwykla powloke zamiast dashboardu.
scp -q "$SRC/session.sh" "$HOST:.config/tmux/session.sh"

echo "==> Sprawdzam skladnie na Pi i restartuje"
# Heredoc w cudzyslowie: zmienne rozwija zdalna powloka, nie ta lokalna.
ssh "$HOST" bash -s <<'REMOTE'
set -u
cd ~/.config/dashboard
if ! python3 -m py_compile dashboard.py screen_fade.py config.py mesh.py health.py raspberry.py stats.py monitor.py; then
    echo "BLAD SKLADNI - dashboard NIE zostal zrestartowany (dziala stara wersja w pamieci)." >&2
    exit 1
fi
chmod +x run-dashboard.sh
if systemctl is-enabled "cyberdeck@$USER" >/dev/null 2>&1; then
    sudo -n systemctl restart "cyberdeck@$USER" \
        && echo "zrestartowano usluge cyberdeck@$USER" \
        || { echo "sudo wymaga hasla - uruchom: sudo systemctl restart cyberdeck@$USER" >&2; exit 1; }
elif tmux has-session -t main 2>/dev/null; then
    # Komenda podana jawnie: respawn-window bez niej wznawia ORYGINALNA komende okna,
    # a w sesjach zalozonych starym session.sh to zwykla powloka (ekran: "piotr@rpi:~$").
    tmux respawn-window -k -t main:dashboard "bash \$HOME/.config/dashboard/run-dashboard.sh" \
        && echo "zrestartowano okno tmux main:dashboard"
else
    echo "nie widze dzialajacego dashboardu (ani uslugi, ani sesji tmux) - pliki wgrane."
fi
REMOTE
echo "==> Gotowe"
