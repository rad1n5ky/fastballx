#!/usr/bin/env bash
# Apply engine/anyps5-patches/NNNN-*.patch, in order, to engine/anyps5 at the pinned commit.
# A patch that is already applied is skipped, so the script can run again after a new patch is added.
# It never resets or cleans the checkout: a patch that neither applies nor is applied stops it.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$ROOT/engine/anyps5"
PIN="$(tr -d '[:space:]' < "$ROOT/engine/ANYPS5_COMMIT")"
HEAD="$(git -C "$SRC" rev-parse HEAD)"
[ "$HEAD" = "$PIN" ] || { echo "engine/anyps5 is at $HEAD, not the pinned $PIN" >&2; exit 1; }
shopt -s nullglob
applied=0 skipped=0
for p in "$ROOT"/engine/anyps5-patches/[0-9][0-9][0-9][0-9]-*.patch; do
    name="$(basename "$p")"
    if git -C "$SRC" apply --check "$p" 2>/dev/null; then
        git -C "$SRC" apply "$p"
        echo "applied  $name"
        applied=$((applied + 1))
    elif git -C "$SRC" apply -R --check "$p" 2>/dev/null; then
        echo "present  $name"
        skipped=$((skipped + 1))
    else
        echo "CONFLICT $name: it neither applies nor is already applied" >&2
        exit 1
    fi
done
echo "$applied applied, $skipped already present"
