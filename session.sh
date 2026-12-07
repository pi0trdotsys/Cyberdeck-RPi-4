#!/usr/bin/env bash
# ~/.config/tmux/session.sh
# Uruchamia sesje tmux z dashboardem jako okno startowe.
# Ctrl-b c otwiera nowe okno do faktycznej pracy (nvim, ssh, itp),
# Ctrl-b n / Ctrl-b p przelacza miedzy oknami.
#
# Dashboard dziala pod nadzorca (run-dashboard.sh): po crashu wstaje sam.
# Komenda jest komenda okna, a nie send-keys - dzieki temu
# `tmux respawn-window -k -t main:dashboard` (deploy.sh) restartuje go czysto.

SESSION="main"

if tmux has-session -t "$SESSION" 2>/dev/null; then
    tmux attach -t "$SESSION"
    exit 0
fi

tmux new-session -d -s "$SESSION" -n dashboard "bash \$HOME/.config/dashboard/run-dashboard.sh"

tmux attach -t "$SESSION"
