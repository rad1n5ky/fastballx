#!/usr/bin/env bash
# menu_live_ab.sh <evidence-dir> <period-s> <duration-s> <state> <state> [...]: one menu run of the quick match
# (play-hybrid.cmd's settings, through hybrid_smoke.sh) while live switches alternate, then the per-state report.
# A state is live_ab.py's --state: KEY=VALUE[,KEY=VALUE...]. The switching starts SETTLE seconds (default 10)
# after the main menu. Extra VAR=value environment for the game: GAME_ENV="A=1 B=2".
# It saves the previous run's logs to <evidence-dir>/previous-logs first (hybrid_smoke.sh deletes them).
set -u
[ $# -ge 5 ] || { sed -n 2,6p "$0"; exit 2; }
root="$(cd "$(dirname "$0")/.." && pwd -W)"
D="$1"; period="$2"; duration="$3"; shift 3
tasklist | grep -qi mlb26 && { echo "mlb26 is already running"; exit 1; }
cd "$root" || exit 1
mkdir -p "$D/previous-logs" || exit 1
D="$(cd "$D" && pwd -W)"
cp -p run-hybrid/logs/*.log "$D/previous-logs/" 2>/dev/null
rm -f run-hybrid/logs/anyps5.log run-hybrid/logs/stdout.log run-hybrid/logs/stderr.log
live="$D/live.txt"
states=(); keys=""
for s in "$@"; do states+=(--state "$s"); done
keys="$(echo "$1" | tr ',' '\n' | cut -d= -f1 | paste -sd,)"

# shellcheck disable=SC2086
AFTER_MENU=$((duration + ${SETTLE:-10} + 8)) bash tools/hybrid_smoke.sh "$D" $((duration + 240)) \
  KYTY_LIVE_FILE="$live" KYTY_GPU_TIMING=1 KYTY_PACE_LOG="$D/pace.csv" ${GAME_ENV:-} > "$D/smoke.txt" 2>&1 &
smoke=$!
until grep -aqs "PM_Main_Alternate" run-hybrid/logs/anyps5.log run-hybrid/logs/stderr.log; do
  kill -0 $smoke 2>/dev/null || { echo "the game stopped before the menu:"; tail -20 "$D/smoke.txt"; exit 1; }
  sleep 1
done
sleep "${SETTLE:-10}"
py -3 -I tools/live_ab.py run --file "$live" "${states[@]}" --period "$period" --duration "$duration" > "$D/live-run.txt" 2>&1
wait $smoke
grep -aE "menu at|exited|timeout|Device loss|fatal" "$D/smoke.txt" "$D/stdout.log" | head
py -3 -I tools/live_ab.py report "$D/stdout.log" --keys "$keys"
