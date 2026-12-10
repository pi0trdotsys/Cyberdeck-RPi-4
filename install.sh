#!/usr/bin/env bash
# install.sh - idempotentna instalacja Cyberdeck-RPi-4 na Raspberry Pi.
# Uruchom jako zwykly uzytkownik (sudo jest wolane tylko tam, gdzie trzeba),
# z katalogu repozytorium:
#
#   ./install.sh                    # tryb tmux (domyslny): autologin na tty1 + tmux
#   ./install.sh --mode kiosk       # dashboard jako usluga systemd, bez tmux
#   ./install.sh --no-apt           # pomin instalacje pakietow
#
# Mozna odpalac wielokrotnie: pliki sa nadpisywane, wpisy w profilu i tmux.conf
# dopisywane tylko raz, a config.toml uzytkownika nigdy nie jest ruszany.

set -euo pipefail

MODE="tmux"
USE_APT=1
TARGET_USER="${USER:-$(id -un)}"

usage() {
    sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'
    exit "${1:-0}"
}

while [ $# -gt 0 ]; do
    case "$1" in
        --mode)   MODE="${2:-}"; shift 2 ;;
        --no-apt) USE_APT=0; shift ;;
        -h|--help) usage 0 ;;
        *) echo "nieznana opcja: $1" >&2; usage 1 ;;
    esac
done

case "$MODE" in
    tmux|kiosk) ;;
    *) echo "--mode musi byc 'tmux' albo 'kiosk' (jest: '$MODE')" >&2; exit 1 ;;
esac

if [ "$(id -u)" -eq 0 ]; then
    echo "Uruchom jako zwykly uzytkownik, nie root (sudo zostanie wywolane w razie potrzeby)." >&2
    exit 1
fi

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DASH_DIR="$HOME/.config/dashboard"
TMUX_DIR="$HOME/.config/tmux"
MARKER="# cyberdeck: tty1 autostart"

say() { printf '\n==> %s\n' "$*"; }

if [ "$USE_APT" -eq 1 ]; then
    say "Pakiety (apt)"
    sudo apt-get update -qq
    sudo apt-get install -y python3-rich python3-psutil tmux figlet cmatrix curl rsync
fi

say "Pliki dashboardu -> $DASH_DIR"
mkdir -p "$DASH_DIR" "$TMUX_DIR"
for f in dashboard.py screen_fade.py config.py mesh.py health.py raspberry.py stats.py monitor.py run-dashboard.sh; do
    install -m 0755 "$SRC/$f" "$DASH_DIR/$f"
done
# config.toml tylko, gdy go nie ma - nie nadpisujemy zmian uzytkownika.
if [ ! -f "$DASH_DIR/config.toml" ]; then
    install -m 0644 "$SRC/config.example.toml" "$DASH_DIR/config.toml"
    echo "utworzono $DASH_DIR/config.toml"
else
    echo "zostawiono istniejacy $DASH_DIR/config.toml"
fi

say "Grupy: input (dotyk), video (framebuffer)"
sudo usermod -aG input,video "$TARGET_USER"

if [ "$MODE" = "tmux" ]; then
    say "Tryb tmux"
    install -m 0644 "$SRC/tmux.conf" "$TMUX_DIR/tmux.conf"
    install -m 0755 "$SRC/boot.sh" "$TMUX_DIR/boot.sh"
    install -m 0755 "$SRC/session.sh" "$TMUX_DIR/session.sh"

    touch "$HOME/.tmux.conf"
    grep -qxF "source-file ~/.config/tmux/tmux.conf" "$HOME/.tmux.conf" \
        || echo "source-file ~/.config/tmux/tmux.conf" >>"$HOME/.tmux.conf"

    touch "$HOME/.bash_profile"
    if ! grep -qF "$MARKER" "$HOME/.bash_profile"; then
        { echo; echo "$MARKER"; cat "$SRC/profile-snippet.sh"; } >>"$HOME/.bash_profile"
        echo "dopisano autostart do ~/.bash_profile"
    fi

    # Tryb kiosk i tryb tmux wykluczaja sie - gasimy usluge, jesli byla wlaczona.
    if systemctl list-unit-files "cyberdeck@.service" >/dev/null 2>&1; then
        sudo systemctl disable --now "cyberdeck@$TARGET_USER" 2>/dev/null || true
    fi

    sudo mkdir -p /etc/systemd/system/getty@tty1.service.d
    sed "s/--autologin [^ ]*/--autologin $TARGET_USER/" "$SRC/getty-override.conf" \
        | sudo tee /etc/systemd/system/getty@tty1.service.d/override.conf >/dev/null
    sudo systemctl daemon-reload
    sudo systemctl restart getty@tty1
else
    say "Tryb kiosk"
    sudo rm -f /etc/systemd/system/getty@tty1.service.d/override.conf
    sudo install -m 0644 "$SRC/cyberdeck@.service" /etc/systemd/system/cyberdeck@.service
    sudo systemctl daemon-reload
    sudo systemctl enable "cyberdeck@$TARGET_USER"
    sudo systemctl restart "cyberdeck@$TARGET_USER"
fi

say "Gotowe (tryb: $MODE). Grupy input/video dzialaja po ponownym zalogowaniu."
echo "Konfiguracja: $DASH_DIR/config.toml   Log crashy: ~/.local/state/cyberdeck/crash.log"
