#!/usr/bin/env bash
# refs/fastball-server: Diamond Dynasty's server for this build. While engine/SERVER_BASE names no commit, it is the newest
# one of the branch $SERVER_BRANCH in $SERVER_REPO.
set -euo pipefail
cd "$(dirname "$0")/../.."
if grep -q '^server_commit=pending' engine/SERVER_BASE; then
    newest=$(git ls-remote "$SERVER_REPO" "refs/heads/$SERVER_BRANCH" | cut -f 1)
    if [ -z "$newest" ]; then
        echo "error: $SERVER_REPO has no branch $SERVER_BRANCH yet. Push the server there, then press Re-run failed jobs." >&2
        exit 1
    fi
    sed -i "s|^server_repo=.*|server_repo=$SERVER_REPO|; s|^server_commit=.*|server_commit=$newest|" engine/SERVER_BASE
    git update-index --assume-unchanged engine/SERVER_BASE   # not a change of this checkout: SOURCE.txt names the commit
fi
bash tools/setup_server.sh
