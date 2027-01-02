#!/usr/bin/env bash
# setup_server.sh: fetches Diamond Dynasty's local server, Fastball at the commit of engine/SERVER_BASE, into
# refs/fastball-server. Only the two folders it is made of are checked out. It can run again after the commit changed;
# it stops when somebody's work is in the checkout.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SERVER="$ROOT/refs/fastball-server"
. <(grep -E '^[a-z_]+=' "$ROOT/engine/SERVER_BASE")
[[ "$server_commit" =~ ^[0-9a-f]{40}$ ]] || { echo "engine/SERVER_BASE names no commit yet: $server_commit" >&2; exit 1; }

if [ ! -d "$SERVER/.git" ]; then
    git init -q "$SERVER"
    git -C "$SERVER" remote add origin "$server_repo"
    git -C "$SERVER" sparse-checkout set tools/packages tools/equipment
fi
[ -z "$(git -C "$SERVER" status --porcelain)" ] || { echo "refs/fastball-server holds changes: take them to Fastball first" >&2; exit 1; }
git -C "$SERVER" fetch -q --depth 1 --filter=blob:none origin "$server_commit"
git -C "$SERVER" checkout -q --detach "$server_commit"
echo "refs/fastball-server is at $server_commit"
