#!/usr/bin/env bash
# train_kyty_pgo.sh [step]: makes work/pgo/kyty.profdata, the profile tools/build_kyty.cmd optimizes kyty_gpu.dll with.
# Steps (default all):
#   build   the instrumented DLL (tools/build_kyty_variant.cmd pgogen: x86-64-v3 + LTO + -fprofile-generate)
#   replay  plays every frame recording in work/recordings with it (docs/frame-replay.md; RECORDINGS="<dir> <dir>" picks
#           some, REPLAY_FOR=<s> each, default 60). Needs no player. A recording that needs settings of its own has them
#           in replay.env (VAR=value, one a line)
#   game    one exhibition match without a player (tools/auto_match.sh, MATCH_FOR=<s> of play, default 240): loading, menu,
#           plays, cuts and close-ups, which a replay never takes
#   merge   llvm-profdata merge of what the two runs above wrote (work/pgo/r-*.profraw) into work/pgo/kyty.profdata; the
#           previous profile is kept as work/pgo/kyty-previous.profdata
# The counts are taken in the compiler's intermediate code (CMake KYTY_PGO_IR, both here and in build_kyty.cmd): 5 % less
# command-thread time than counts in the source's own blocks (docs/port-notes.md, 2026-12-25).
# The DLL writes its counters every 15-20 s (KYTY_PGO_FILE, kytyGpuBridge.cpp) and runs slower than normal.
# Then: cmd //c "tools\\build_kyty.cmd configure", "tools\\kyty_ninja.cmd -k 0", "tools\\build_kyty.cmd dll",
# py -3 -I tools/make_run_hybrid.py. Retrain after larger Kyty changes (a stale profile only costs speed).
# The profile counts Kyty's own code paths (no game data) and stays untracked under work/.
set -u
cd /c/fbx
step=${1:-all}
pgo=work/pgo; variant=pgogen
dll=/c/fbx/work/kyty-gpu-$variant/kyty_gpu.dll
want() { [ "$step" = all ] || [ "$step" = "$1" ]; }
case "$step" in all | build | replay | game | merge) ;; *) echo "unknown step: $step"; exit 1 ;; esac
mkdir -p "$pgo" work/scratch
if want build; then
	KYTY_VARIANT_OPTIONS="-DKYTY_MARCH=x86-64-v3 -DKYTY_EMULATOR_IPO=ON -DKYTY_PGO_GENERATE=ON -DKYTY_PGO_IR=ON" \
		cmd //c "tools\\build_kyty_variant.cmd $variant all" > work/$variant-build.log 2>&1 || { echo "build failed: work/$variant-build.log"; exit 1; }
	echo "instrumented DLL: work/kyty-gpu-$variant"
fi
if want replay || want game; then
	tasklist | grep -qiE "mlb26|kyty_replay" && { echo "the game or a replay is running"; exit 1; }
fi
if want replay; then
	rm -f "$pgo"/r-rec-*.profraw "$pgo"/r-rec-*.profraw.tmp
	for rec in ${RECORDINGS:-work/recordings/*/}; do
		[ -d "$rec" ] || continue
		name=$(basename "$rec")
		own=(); [ -f "$rec/replay.env" ] && mapfile -t own < <(tr -d '\r' < "$rec/replay.env")
		DLL=$dll CAPTURE=0 SECONDS_=${REPLAY_FOR:-60} bash tools/replay.sh "work/scratch/$variant-$name" "$rec" "${own[@]}" \
			KYTY_PGO_FILE="C:/fbx/$pgo/r-$name.profraw" KYTY_PGO_DUMP_SECONDS=15 > "work/scratch/$variant-$name.out" 2>&1
		[ -s "$pgo/r-$name.profraw" ] || { echo "no profile from $rec (work/scratch/$variant-$name.out)"; exit 1; }
		echo "trained on $name"
	done
fi
if want game; then
	rm -f "$pgo/r-game.profraw" "$pgo/r-game.profraw.tmp"
	cp run-hybrid/kyty_gpu.dll "$pgo/kyty_gpu.dll.keep" || exit 1
	cp "$dll" run-hybrid/kyty_gpu.dll || exit 1
	# A new folder each time: hybrid_smoke.sh refuses one that already holds a run.
	train=work/scratch/$variant-train-$(date +%Y%m%d-%H%M%S)
	bash tools/auto_match.sh "$train" "${MATCH_FOR:-240}" APS5_PLAYGO_UNLISTED_CHUNKS=0,1 \
		KYTY_PGO_FILE="C:/fbx/$pgo/r-game.profraw" KYTY_PGO_DUMP_SECONDS=20 > "$train.out" 2>&1
	cp "$pgo/kyty_gpu.dll.keep" run-hybrid/kyty_gpu.dll && rm -f "$pgo/kyty_gpu.dll.keep"
	grep -a "PGO:" "$train/stderr.log" | tail -1
	grep -ac "Pitch thrown" "$train/stdout.log" | sed 's/$/ pitches in the training match/'
	[ -s "$pgo/r-game.profraw" ] || { echo "no profile from the game run ($train.out)"; exit 1; }
fi
if want merge; then
	ls "$pgo"/r-*.profraw > /dev/null 2>&1 || { echo "nothing to merge in $pgo"; exit 1; }
	"${FBX_LLVM:-C:/Program Files/LLVM}/bin/llvm-profdata.exe" merge -o "$pgo/kyty-new.profdata" "$pgo"/r-*.profraw || exit 1
	[ -f "$pgo/kyty.profdata" ] && cp "$pgo/kyty.profdata" "$pgo/kyty-previous.profdata"
	mv "$pgo/kyty-new.profdata" "$pgo/kyty.profdata"
	echo "profile: $pgo/kyty.profdata ($(ls "$pgo"/r-*.profraw | wc -l) runs)"
fi
