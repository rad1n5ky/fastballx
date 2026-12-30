#!/usr/bin/env bash
# kyty_quick.sh: kyty_gpu.dll without link-time optimization, in work/kyty-gpu-quick, for trying a change (a minute less
# a build than build_kyty.cmd). Never for timings: DLL=work/kyty-gpu-quick/kyty_gpu.dll bash tools/replay.sh ...
# The log is work/quick-build.log; errors are printed.
cd /c/fbx || exit 1
export KYTY_VARIANT_OPTIONS="-DKYTY_MARCH=x86-64-v3 -DKYTY_EMULATOR_IPO=OFF"
STEP=build
[ -f work/kyty-build-quick/build.ninja ] || STEP=all
cmd //c "tools\\build_kyty_variant.cmd quick $STEP" > work/quick-build.log 2>&1 && \
  { [ $STEP = all ] || cmd //c "tools\\build_kyty_variant.cmd quick dll" >> work/quick-build.log 2>&1; }
code=$?
grep -E "error:|error LNK|FAILED" work/quick-build.log | cut -c1-300 | head -20
# DLSS and FSR are looked for beside kyty_gpu.dll
for f in run-hybrid/{nvngx_dlss*,amd_fidelityfx_*_vk,sl.*,NvLowLatencyVk}.dll; do
  [ -f "$f" ] && [ ! -f "work/kyty-gpu-quick/${f##*/}" ] && ln "$f" "work/kyty-gpu-quick/${f##*/}"
done
echo "exit code $code"
exit $code
