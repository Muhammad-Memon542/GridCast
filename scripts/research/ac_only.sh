#!/bin/bash
# Run a resumable command only on AC power: stop it on battery, start it again on AC.
#   scripts/research/ac_only.sh <log file> <command...>
# POWER_CMD can replace `pmset -g batt` in tests.
set -m # each job gets its own process group, so stopping it stops its children too
log=$1
shift
on_ac() { ${POWER_CMD:-pmset -g batt} | head -1 | grep -q "AC Power"; }
say() { echo "$(date '+%F %T') $*"; }
trap '[ -n "$pid" ] && kill -- -"$pid" 2>/dev/null; exit 130' INT TERM
while true; do
    until on_ac; do sleep "${POLL:-30}"; done
    say "start: $*"
    caffeinate -s nice -n 5 "$@" >>"$log" 2>&1 &
    pid=$!
    while kill -0 "$pid" 2>/dev/null; do
        if ! on_ac; then
            say "on battery: stopping (resumes on AC)"
            kill -- -"$pid" 2>/dev/null
            wait "$pid" 2>/dev/null
            continue 2
        fi
        sleep "${POLL:-30}"
    done
    wait "$pid"
    rc=$?
    say "finished, exit $rc"
    exit "$rc"
done
