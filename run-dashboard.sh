#!/usr/bin/env bash
# ~/.config/dashboard/run-dashboard.sh
# QTechCore Cyberdeck (RPi4) - nadzorca dashboardu: restartuje go po crashu.
# Czyste wyjscie (kod 0, np. Ctrl-C) zostawia zwykla powloke zamiast restartu.
# Stderr idzie do logu, nie na ekran - ślad wyjatku zepsulby rysowanie Live.

DASH="${CYBERDECK_DIR:-$HOME/.config/dashboard}"
LOG="${XDG_STATE_HOME:-$HOME/.local/state}/cyberdeck/crash.log"
mkdir -p "$(dirname "$LOG")"

fails=0
while true; do
    started=$SECONDS
    python3 "$DASH/dashboard.py" 2>>"$LOG"
    rc=$?
    [ "$rc" -eq 0 ] && break

    printf '%s dashboard exit %s\n' "$(date '+%F %T')" "$rc" >>"$LOG"
    # Log nie moze zjesc karty SD: powyzej ~200 KB zostaje ogon.
    if [ "$(stat -c %s "$LOG" 2>/dev/null || echo 0)" -gt 200000 ]; then
        tail -n 500 "$LOG" >"$LOG.tmp" && mv "$LOG.tmp" "$LOG"
    fi

    # Szybkie, powtarzajace sie crashe (np. blad skladni po deployu) nie moga
    # kreci w ciasnej petli - po kilku probach zwalniamy do co 30 s.
    if (( SECONDS - started < 10 )); then fails=$((fails + 1)); else fails=0; fi
    if (( fails > 5 )); then sleep 30; else sleep 2; fi
done

echo "dashboard zakonczony (kod 0) - powloka. Ponowne uruchomienie: bash $0"
exec "${SHELL:-bash}"
