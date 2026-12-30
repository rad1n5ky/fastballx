#!/usr/bin/env bash
# auto_match.sh <evidence-dir> <seconds of play> [VAR=value ...]: a match without a player. The game starts as in
# hybrid_smoke.sh, tools/auto_match.py takes it through the menu into an exhibition match and plays it by pressing
# cross, and the game is stopped <seconds> after the match is on. Same evidence as hybrid_smoke.sh, plus auto.txt.
# AUTO_PERIOD=<s> (2.5): the time between presses; 9 lets walk-ups and close-ups play instead of skipping them.
D="$1"; PLAY="$2"; shift 2
PAD=C:/fbx/work/scratch/auto-pad.txt
rm -f /c/fbx/work/scratch/auto-pad.txt
LIMIT=$((PLAY + 700))
GAMEPLAY_FOR="$PLAY" bash /c/fbx/tools/hybrid_smoke.sh "$D" "$LIMIT" APS5_PAD_INPUT_FILE="$PAD" "$@" &
smoke=$!
sleep 6
py -3 -I /c/fbx/tools/auto_match.py C:/fbx/run-hybrid/logs/anyps5.log "$PAD" --limit "$LIMIT" --period "${AUTO_PERIOD:-2.5}" > "$D/auto.txt" 2>&1 &
wait $smoke
code=$?
wait
cat "$D/auto.txt"
exit $code
