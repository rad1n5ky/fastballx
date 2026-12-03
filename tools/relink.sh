#!/usr/bin/env bash
# Relink the unwrapped eboot into run/mlb26.exe and lay out run/ (tools/make_run.py).
# Usage: tools/relink.sh [extra relinker options, e.g. --trace-imports]
set -euo pipefail

ROOT=/c/fbx
APP=C:/fbx/PPSA30630/PPSA30630-app
ELF=C:/fbx/work/elf
RUN=C:/fbx/run
RELINKER=$ROOT/build/core/relinker/relinker.exe
PY="py -3 -I"

export PATH="$ROOT/toolchain/mingw64/bin:$PATH"

if tasklist //FI "IMAGENAME eq mlb26.exe" 2>/dev/null | grep -qi mlb26.exe; then
    echo "mlb26.exe is running; close it first" >&2
    exit 1
fi

$PY "$ROOT/tools/expected.py" --app "$APP" --elf "$ELF" --check "$ROOT/tools/data/expected-01.018.000.json"

$PY "$ROOT/tools/make_run.py" --app "$APP" --run "$RUN" --libs "$ROOT/build/core/libs/libs"

patches=()
if [ -f "$ROOT/patches/01.018.000.toml" ]; then
    patches=(--patches "C:/fbx/patches/01.018.000.toml")
else
    patches=(--no-patches)
fi

"$RELINKER" --windows --registry --windows-diagnostics "${patches[@]}" "$@" \
    --sce-module-path "$ELF" "$ELF/eboot.elf" "$RUN/mlb26.exe"
