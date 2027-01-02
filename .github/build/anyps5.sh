#!/usr/bin/env bash
# engine/anyps5: AnyPS5 at the pinned commit with engine/anyps5-patches, without its history.
# anyps5.sh --recursive for building it; without, only what the licences are read from.
set -euo pipefail
cd "$(dirname "$0")/../.."
pin=$(tr -d '[:space:]' < engine/ANYPS5_COMMIT)
git init -q engine/anyps5
git -C engine/anyps5 remote add origin https://github.com/boykopovar/AnyPS5.git
git -C engine/anyps5 fetch -q --depth 1 origin "$pin"
git -C engine/anyps5 checkout -q --detach "$pin"
for try in 1 2 3; do
    git -C engine/anyps5 submodule update --init --force --depth 1 --jobs 8 "$@" && break
    [ "$try" -lt 3 ] || exit 1
    echo "the submodules didn't all come, again in 20 seconds"
    sleep 20
done
bash tools/apply_patches.sh
