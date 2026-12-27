#!/usr/bin/env bash
# Apply engine/anyps5-patches/NNNN-*.patch, in order, to engine/anyps5 at the pinned commit.
# It can run again after a new patch was added: it finds how many of the patches the checkout already has (its files equal
# the pinned commit plus the first N patches) and applies the rest. It never resets or cleans the checkout: when the files
# equal none of those states, somebody's work is in them, and it stops.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$ROOT/engine/anyps5"
PIN="$(tr -d '[:space:]' < "$ROOT/engine/ANYPS5_COMMIT")"
HEAD="$(git -C "$SRC" rev-parse HEAD)"
[ "$HEAD" = "$PIN" ] || { echo "engine/anyps5 is at $HEAD, not the pinned $PIN" >&2; exit 1; }
shopt -s nullglob
patches=("$ROOT"/engine/anyps5-patches/[0-9][0-9][0-9][0-9]-*.patch)

# The states are built in an index of their own, so neither the checkout nor its index changes
index="$(mktemp)"; rm -f "$index"
trap 'rm -f "$index"' EXIT
state() { GIT_INDEX_FILE="$index" git -C "$SRC" "$@"; }
state read-tree HEAD
have=-1
for ((n = 0; ; n++)); do
    if state diff --quiet --ignore-submodules 2>/dev/null; then have=$n; fi
    [ "$n" -lt "${#patches[@]}" ] || break
    state apply --cached --whitespace=nowarn "${patches[n]}" || { echo "$(basename "${patches[n]}") does not apply" >&2; exit 1; }
done
if [ "$have" -lt 0 ]; then
    echo "engine/anyps5 holds changes that are not in engine/anyps5-patches: put them into a patch or take them out first" >&2
    exit 1
fi
for ((n = have; n < ${#patches[@]}; n++)); do
    git -C "$SRC" apply --whitespace=nowarn "${patches[n]}"
    echo "applied  $(basename "${patches[n]}")"
done
echo "$((${#patches[@]} - have)) applied, $have already present"
