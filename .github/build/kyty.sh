#!/usr/bin/env bash
# refs/kyty-int21: Kyty, the AstroHybrid series and engine/kyty-patches, with its submodules.
# kyty.sh --recursive for building it; without, what the licences are read from; kyty.sh <folder>... only these of them.
set -euo pipefail
cd "$(dirname "$0")/../.."
bash tools/setup_kyty.sh
for try in 1 2 3; do
    git -C refs/kyty-int21 submodule update --init --force --jobs 8 "$@" && break
    [ "$try" -lt 3 ] || exit 1
    echo "the submodules didn't all come, again in 20 seconds"
    sleep 20
done
