#!/usr/bin/env bash
# Configure and build AnyPS5 (the pinned checkout in engine/anyps5) into build/, through the short path C:\fbx.
# Usage: tools/build_engine.sh [configure|build|libs|all]   (default: all)
set -euo pipefail

ROOT=/c/fbx
SRC=C:/fbx/engine/anyps5
OUT=C:/fbx/build
PY="C:/Users/Ariel Osvaldo/AppData/Local/Programs/Python/Python313/python.exe"

export PATH="$ROOT/toolchain/mingw64/bin:$ROOT/toolchain/ninja:/c/Program Files/Git/cmd:/usr/bin:$PATH"
export SSL_CERT_FILE="C:/Program Files/Git/mingw64/etc/ssl/certs/ca-bundle.crt"

want=$(cat "$ROOT/engine/ANYPS5_COMMIT")
have=$(git -C "$ROOT/engine/anyps5" rev-parse HEAD)
if [ "$want" != "$have" ]; then
    echo "engine/anyps5 is at $have, ANYPS5_COMMIT says $want" >&2
    exit 1
fi

step=${1:-all}
jobs=${JOBS:-$(nproc)}

if [ "$step" = configure ] || [ "$step" = all ]; then
    cmake -S "$SRC" -B "$OUT" -G Ninja -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_C_COMPILER=gcc -DCMAKE_CXX_COMPILER=g++ \
        -DBUILD_TESTING=OFF -DPython3_EXECUTABLE="$PY"
fi
if [ "$step" = build ] || [ "$step" = all ]; then
    cmake --build "$OUT" --parallel "$jobs"
fi
if [ "$step" = libs ] || [ "$step" = all ]; then
    cmake --build "$OUT" --target libs --parallel "$jobs"
    for dll in libgcc_s_seh-1.dll libstdc++-6.dll libwinpthread-1.dll; do
        cp -f "$ROOT/toolchain/mingw64/bin/$dll" "$OUT/core/libs/libs/"
    done
fi
