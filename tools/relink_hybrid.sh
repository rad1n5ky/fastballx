#!/usr/bin/env bash
# Relink the unwrapped eboot into run-hybrid/mlb26.exe with --frame-red-zone, then lay out run-hybrid/
# (tools/make_run.py for app0 and libs, make_run_hybrid.py for the Kyty shims and DLLs). run/ is not touched.
# --frame-red-zone: Kyty write-protects guest GPU memory, so guest stores fault on Windows, and Windows
# writes the exception frame below RSP, over the System V red zone leaf functions keep values in.
set -euo pipefail

ROOT=/c/fbx
APP=C:/fbx/PPSA30630/PPSA30630-app
ELF=C:/fbx/work/elf
OUT=C:/fbx/run-hybrid
RELINKER=$ROOT/build/core/relinker/relinker.exe
PY="py -3 -I"

export PATH="$ROOT/toolchain/mingw64/bin:$PATH"

if tasklist //FI "IMAGENAME eq mlb26.exe" 2>/dev/null | grep -qi mlb26.exe; then
    echo "mlb26.exe is running; close it first" >&2
    exit 1
fi
# Earlier layouts hard-linked these to run/: drop those names so the relinker writes new files.
for f in "$OUT"/mlb26.*; do
    [ -f "$f" ] && [ "$(stat -c %h "$f")" -gt 1 ] && rm -f "$f"
done

$PY "$ROOT/tools/expected.py" --app "$APP" --elf "$ELF" --check "$ROOT/tools/data/expected-01.018.000.json"
$PY "$ROOT/tools/make_run.py" --app "$APP" --run "$OUT" --libs "$ROOT/build/core/libs/libs"

patches=(--no-patches)
[ -f "$ROOT/patches/01.018.000.toml" ] && patches=(--patches "C:/fbx/patches/01.018.000.toml")
"$RELINKER" --windows --registry --windows-diagnostics --frame-red-zone "${patches[@]}" "$@" \
    --sce-module-path "$ELF" "$ELF/eboot.elf" "$OUT/mlb26.exe"

$PY "$ROOT/tools/make_run_hybrid.py"
