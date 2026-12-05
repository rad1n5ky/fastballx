#!/usr/bin/env bash
# train_kyty_pgo.sh [step]: makes work/pgo/kyty.profdata, the profile tools/build_kyty.cmd optimizes kyty_gpu.dll with.
# Steps (default all):
#   build  the instrumented DLL (tools/build_kyty_variant.cmd pgogen: x86-64-v3 + LTO + -fprofile-instr-generate)
#   train  one smoke run with it: main menu, then the gameplay scene the game plays by itself (AFTER_MENU=90 s);
#          the DLL writes its counters every 20 s (KYTY_PGO_FILE, kytyGpuBridge.cpp). It runs slower than normal.
#   merge  llvm-profdata merge into work/pgo/kyty.profdata
# Then: cmd //c "tools\\build_kyty.cmd configure", "tools\\kyty_ninja.cmd -k 0", "tools\\build_kyty.cmd dll",
# py -3 -I tools/make_run_hybrid.py. Retrain after larger Kyty changes (a stale profile only costs speed).
# The profile counts Kyty's own code paths (no game data) and stays untracked under work/.
set -u
cd /c/fbx
step=${1:-all}
raw=C:/fbx/work/pgo/train.profraw
if [ "$step" = all ] || [ "$step" = build ]; then
	KYTY_VARIANT_OPTIONS="-DKYTY_MARCH=x86-64-v3 -DKYTY_EMULATOR_IPO=ON -DKYTY_PGO_GENERATE=ON" \
		cmd //c "tools\\build_kyty_variant.cmd pgogen all" > work/pgo-build.log 2>&1 || { echo "build failed: work/pgo-build.log"; exit 1; }
	echo "instrumented DLL: work/kyty-gpu-pgogen"
fi
if [ "$step" = all ] || [ "$step" = train ]; then
	tasklist | grep -qi mlb26 && { echo "mlb26 is running"; exit 1; }
	mkdir -p work/pgo work/scratch
	rm -f work/pgo/train.profraw work/pgo/train.profraw.tmp
	cp run-hybrid/kyty_gpu.dll work/pgo/kyty_gpu.dll.keep || exit 1
	cp work/kyty-gpu-pgogen/kyty_gpu.dll run-hybrid/kyty_gpu.dll || exit 1
	AFTER_MENU=${AFTER_MENU:-90} bash tools/hybrid_smoke.sh work/scratch/pgo-train 480 \
		KYTY_PGO_FILE=$raw KYTY_PGO_DUMP_SECONDS=20 > work/scratch/pgo-train.out 2>&1
	cp work/pgo/kyty_gpu.dll.keep run-hybrid/kyty_gpu.dll && rm -f work/pgo/kyty_gpu.dll.keep
	grep -a "PGO:" work/scratch/pgo-train/stderr.log | tail -2
	[ -s work/pgo/train.profraw ] || { echo "no profile written"; exit 1; }
fi
if [ "$step" = all ] || [ "$step" = merge ]; then
	"C:/Program Files/LLVM/bin/llvm-profdata.exe" merge -o work/pgo/kyty.profdata work/pgo/train.profraw || exit 1
	echo "profile: work/pgo/kyty.profdata"
fi
