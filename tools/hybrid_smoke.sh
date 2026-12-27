#!/usr/bin/env bash
# hybrid_smoke.sh <evidence-dir> <timeout-s> [VAR=value ...]: launch run-hybrid/mlb26.exe with Kyty's GPU stack
# (plus any extra environment given), watch the log for the screens MLB reaches (ATT_SCREEN lines), stop at
# the main menu, at exit or at the timeout, kill the game and copy the logs to <evidence-dir>.
# Evidence: timeline.txt (every 5 s: elapsed, log line counts, game CPU seconds) and, STACKS_AT="a b"
# (seconds after the Lineup intro), a cdb non-invasive dump of every thread's stack at each of those times.
D="$1"; LIMIT="$2"; shift 2
# A folder with an older run in it would lose that run's logs, and its other files would pass for this run's.
[ -e "$D/anyps5.log" ] && { echo "$D already holds a run: pick another folder"; exit 1; }
mkdir -p "$D" && D="$(cd "$D" && pwd)"
tasklist | grep -qi mlb26 && { echo "mlb26 is already running"; exit 1; }
CDB="/c/Program Files (x86)/Windows Kits/10/Debuggers/x64/cdb.exe"
cd /c/fbx/run-hybrid && mkdir -p logs && rm -f logs/anyps5.log logs/stdout.log logs/stderr.log
# The player's switches: the "if not defined X set "X=V"" lines of hybrid-env.cmd, then kyty-preset.cmd
# (the launchers' order), each exported unless already set; FASTBALLX_KYTY_TUNING=0 skips them. Extra
# VAR=value arguments still win (env below). Process priority is not raised here.
export KYTY_LABEL_MODE=split KYTY_HANG_WATCHDOG=0
# Runs do not follow the player's settings.ini (a frame-rate limit would change every measurement).
export KYTY_SETTINGS_FILE="${KYTY_SETTINGS_FILE-off}"
if [ "${FASTBALLX_KYTY_TUNING:-1}" != 0 ]; then
  # FASTBALLX_TABLE_MODE=0: hybrid-env.cmd's goto past the table-mode lines, which this parser does not follow.
  if [ "${FASTBALLX_TABLE_MODE:-1}" = 0 ]; then
    : "${KYTY_TABLE_BUFFERS:=0}" "${KYTY_TABLE_IMAGES:=0}" "${KYTY_DRAW_RUN:=1}"
    export KYTY_TABLE_BUFFERS KYTY_TABLE_IMAGES KYTY_DRAW_RUN
  fi
  [ -f kyty-preset.cmd ] || { echo "kyty-preset.cmd missing: run py -3 -I tools/make_run_hybrid.py"; exit 1; }
  while IFS= read -r line; do
    if [[ "$line" =~ ^if\ not\ defined\ ([A-Z0-9_]+)\ set\ \"([A-Z0-9_]+)=([^\"]*)\"$ ]] && [ -z "${!BASH_REMATCH[1]+x}" ]; then
      export "${BASH_REMATCH[2]}=${BASH_REMATCH[3]}"
    fi
  done < <(cat hybrid-env.cmd kyty-preset.cmd | tr -d '\r')
fi
(env APS5_GPU_ENGINE=kyty APS5_GPU_ENGINE_TRACE=1 ANYPS5_LOG_FILE='C:/fbx/run-hybrid/logs/anyps5.log' "$@" \
    ./mlb26.exe > logs/stdout.log 2> logs/stderr.log &)
start=$(date +%s); lineup=""; menu=""; gameplay=""; : > "$D/timeline.txt"
while :; do
  sleep 1
  now=$(( $(date +%s) - start ))
  if [ -z "$lineup" ] && grep -aq "ATT_SCREEN: Lineup intro" logs/anyps5.log logs/stderr.log 2>/dev/null; then lineup=$now; echo "lineup at ${now}s"; fi
  if [ -z "$menu" ] && grep -aq "PM_Main_Alternate" logs/anyps5.log logs/stderr.log 2>/dev/null; then menu=$now; echo "menu at ${now}s"; fi
  # GAMEPLAY_FOR=<s>: instead of AFTER_MENU, wait at the menu until the player starts the tutorial
  # pitch from the menu (ATT_SCREEN: Gameplay_ready; the game does not enter gameplay by itself) and
  # stop that long after it, so before/after runs measure the same scene (tools/run_summary.py --last <s>).
  if [ -n "$GAMEPLAY_FOR" ]; then
    if [ -z "$gameplay" ] && grep -aq "ATT_SCREEN: Gameplay_ready" logs/anyps5.log logs/stdout.log 2>/dev/null; then gameplay=$now; echo "gameplay at ${now}s"; fi
    [ -n "$gameplay" ] && [ "$now" -ge $((gameplay + GAMEPLAY_FOR)) ] && break
  else
    # AFTER_MENU=<s>: keep running that long past the main menu (default 0).
    [ -n "$menu" ] && [ "$now" -ge $((menu + ${AFTER_MENU:-0})) ] && break
  fi
  pid=$(tasklist //FI "IMAGENAME eq mlb26.exe" //FO CSV //NH 2>/dev/null | grep -i mlb26 | cut -d'"' -f4)
  [ -z "$pid" ] && { echo "game exited at ${now}s"; break; }
  # While the measured part runs, a look every 5 s and no more: each program started here takes time from the game's core.
  if [ -n "$gameplay" ] && [ -z "$STACKS_AT" ]; then sleep 4; continue; fi
  if [ $((now % 5)) -eq 0 ]; then
    cpu=$(powershell -NoProfile -Command "(Get-Process -Id $pid).CPU" 2>/dev/null | tr -d '\r')
    echo "t=${now}s anyps5=$(wc -l < logs/anyps5.log) stderr=$(wc -l < logs/stderr.log) stdout=$(wc -l < logs/stdout.log) cpu_s=${cpu}" >> "$D/timeline.txt"
  fi
  if [ -n "$lineup" ]; then
    for at in $STACKS_AT; do
      if [ "$now" -eq $((lineup + at)) ] && [ ! -f "$D/stacks-$at.txt" ]; then
        echo "stack dump at lineup+${at}s"
        "$CDB" -pv -p "$pid" -y "C:\\fbx\\run-hybrid" -c ".symopt+0x100; ~*k 40; qd" > "$D/stacks-$at.txt" 2>&1
      fi
    done
  fi
  [ "$now" -ge "$LIMIT" ] && { echo "timeout at ${now}s"; break; }
done
taskkill //F //IM mlb26.exe > /dev/null 2>&1
sleep 1
cp logs/anyps5.log logs/stdout.log logs/stderr.log "$D/" 2>/dev/null
# KEEP_HANG_TRACE=1: also copy the hang trace (~750 MB a run; it filled the disk at ~800 runs).
[ "${KEEP_HANG_TRACE:-0}" = 1 ] && cp -r _HangTrace "$D/" 2>/dev/null
[ -n "$lineup" ] && [ -n "$menu" ] && echo "bake: $((menu - lineup)) s (lineup ${lineup}s, menu ${menu}s)"
echo "--- kyty / engine lines"
grep -ah "\[kyty-gpu\|start_graphics\|end-of-pipe\|AgcSuspendPoint" "$D/stderr.log" "$D/stdout.log" "$D/anyps5.log" 2>/dev/null | sort -u | head -20
echo "--- not implemented / exceptions"
grep -ahi "NotImplemented\|not implemented\|exception\|fatal\|abort" "$D/stderr.log" "$D/anyps5.log" 2>/dev/null | head -20
echo "--- screens"
grep -aho "ATT_SCREEN: [^\"]*\|Entering screen: [^ ]*" "$D/anyps5.log" 2>/dev/null | tail -15
echo "--- tails"
tail -8 "$D/stderr.log"
