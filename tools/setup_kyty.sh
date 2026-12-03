#!/usr/bin/env bash
# setup_kyty.sh: rebuild refs/kyty-int21 (the hybrid's GPU stack) from engine/KYTY_BASE:
# Kyty int21's public tag + the AstroHybrid series of pcportastrobot + engine/kyty-patches/*.patch.
# Refuses when refs/kyty-int21 exists (it may hold unsaved work: turn it into a patch first with
#   git -C refs/kyty-int21 add -N <new files> && git -C refs/kyty-int21 diff --binary HEAD > engine/kyty-patches/NNNN-name.patch).
set -euo pipefail

ROOT=/c/fbx
KYTY=$ROOT/refs/kyty-int21
ASTRO=$ROOT/refs/pcportastrobot
. <(grep -E '^[a-z_]+=' "$ROOT/engine/KYTY_BASE")

[ -e "$KYTY" ] && { echo "refusing: $KYTY exists" >&2; exit 1; }
if [ ! -d "$ASTRO/.git" ]; then
    git clone --filter=blob:limit=20m https://github.com/imnotsharingmyname/pcportastrobot.git "$ASTRO"
fi
git -C "$ASTRO" fetch -q origin "$astrohybrid_repo_commit" || true
git -C "$ASTRO" checkout -q "$astrohybrid_repo_commit"

git clone -q https://github.com/Jetsku/KytyPS5.git "$KYTY"
git -C "$KYTY" checkout -q -b hybrid-mlb "$kyty_tag"
[ "$(git -C "$KYTY" rev-parse HEAD)" = "$kyty_commit" ] || { echo "tag $kyty_tag moved" >&2; exit 1; }
git -C "$KYTY" -c user.name=AstroHybrid -c user.email=astrohybrid@invalid am -q --3way "$ASTRO"/Source/kyty-hybrid/*.patch
[ "$(git -C "$KYTY" rev-parse 'HEAD^{tree}')" = "$astrohybrid_tree" ] || { echo "AstroHybrid tree differs" >&2; exit 1; }

for p in "$ROOT"/engine/kyty-patches/*.patch; do
    [ -e "$p" ] || continue
    echo "applying $(basename "$p")"
    git -C "$KYTY" apply --whitespace=nowarn "$p"
done
echo "refs/kyty-int21 ready (branch hybrid-mlb, our queue uncommitted on top)"
