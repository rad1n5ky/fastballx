#!/usr/bin/env bash
# replay.sh <evidence-dir> <recording folder> [VAR=value ...]: plays a frame recording (docs/frame-replay.md)
# through kyty_gpu.dll with the game closed, with the player's switches (hybrid-env.cmd, kyty-preset.cmd).
# DLL=<path> picks another build (default run-hybrid/kyty_gpu.dll). SECONDS_=<s> how long (default 30).
# Evidence: replay.csv (one row a frame), stdout.log, capture/ (cp-frames.csv, ... of the last seconds; CAPTURE=0: none).
D="$1"; REC="$2"; shift 2
mkdir -p "$D" && D="$(cd "$D" && pwd -W)"; REC="$(cd "$REC" && pwd -W)" || exit 1
tasklist | grep -qiE "mlb26|kyty_replay" && { echo "the game or a replay is already running"; exit 1; }
DLL="$(cd "$(dirname "${DLL:-/c/fbx/run-hybrid/kyty_gpu.dll}")" && pwd -W)/$(basename "${DLL:-kyty_gpu.dll}")"
LENGTH="${SECONDS_:-30}"
cd /c/fbx/run-hybrid || exit 1
export KYTY_LABEL_MODE=split KYTY_HANG_WATCHDOG=0 KYTY_SETTINGS_FILE=off
while IFS= read -r line; do
  if [[ "$line" =~ ^if\ not\ defined\ ([A-Z0-9_]+)\ set\ \"([A-Z0-9_]+)=([^\"]*)\"$ ]] && [ -z "${!BASH_REMATCH[1]+x}" ]; then
    export "${BASH_REMATCH[2]}=${BASH_REMATCH[3]}"
  fi
done < <(cat hybrid-env.cmd kyty-preset.cmd | tr -d '\r')
export KYTY_CAPTURE_GPU_OPS="${GPU_OPS:-0}" KYTY_CAPTURE_DIR="$D/capture" KYTY_REPLAY_CSV="$D/replay.csv" KYTY_REPLAY_SECONDS="$LENGTH"
# The capture covers the second half: the first passes fill the caches.
if [ "${CAPTURE:-1}" != 0 ]; then
  export KYTY_CAPTURE_AT="${CAPTURE_AT:-$((LENGTH / 2 + 15))}" KYTY_CAPTURE_SECONDS="${CAPTURE_SECONDS:-$((LENGTH / 2 - 5))}"
fi
# RENDERDOC_PASS=<n>: a RenderDoc capture at pass n into run-hybrid/_RenderDoc (settings of renderdoc-hybrid.cmd;
# RivaTuner's Vulkan layer stays out of this process, it hung under RenderDoc). No timings from such a run.
if [ -n "${RENDERDOC_PASS:-}" ]; then
  RD="$(find "$USERPROFILE"/tools/renderdoc-*/ -name renderdoc.dll -not -path '*x86*' 2>/dev/null | head -1)"
  [ -n "$RD" ] || { echo "renderdoc.dll not found"; exit 1; }
  export KYTY_REPLAY_RENDERDOC_DLL="$(cygpath -m "$RD")" KYTY_REPLAY_RENDERDOC_PASS="$RENDERDOC_PASS"
  export KYTY_RENDERDOC=1 ENABLE_VULKAN_RENDERDOC_CAPTURE=1 DISABLE_RTSS_LAYER=1 KYTY_TEXTURE_SPARSE_RESIDENCY=0
  mkdir -p _RenderDoc
fi
# PRESSURE=<MiB>:<threads> (128:2): cache_pressure.exe beside it, so the shared cache is as busy as in a match.
if [ -n "${PRESSURE:-}" ]; then
  [ -x /c/fbx/work/tools/cache_pressure.exe ] || { echo "work/tools/cache_pressure.exe is missing (tools/cache_pressure.cpp)"; exit 1; }
  /c/fbx/work/tools/cache_pressure.exe "${PRESSURE%%:*}" "${PRESSURE##*:}" $((LENGTH + 120)) > /dev/null 2>&1 &
  pressure=$!
fi
env "$@" /c/fbx/work/tools/kyty_replay.exe "$DLL" "$REC" > "$D/stdout.log" 2> "$D/stderr.log"
code=$?
[ -n "${pressure:-}" ] && kill "$pressure" 2> /dev/null
grep -aE "FrameReplay|kyty_replay|FATAL|EXIT|Error" "$D/stdout.log" "$D/stderr.log" | cut -c1-240 | tail -20
echo "exit code $code"
exit $code
