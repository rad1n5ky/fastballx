#!/bin/bash
# Stacks of every thread of a running (frozen) mlb26.exe, without stopping it: cdb attaches
# non-invasively (-pv), prints all stacks and detaches (qd), so the game can keep running or be
# closed afterwards. Kyty frames are named from work/kyty-gpu/kyty_gpu.pdb.
# usage: tools/hang_dump.sh <out.txt>
set -e
out=${1:?usage: hang_dump.sh <out.txt>}
cdb="/c/Program Files (x86)/Windows Kits/10/Debuggers/x64/cdb.exe"
"$cdb" -pv -pn mlb26.exe -y "C:\\fbx\\run-hybrid;C:\\fbx\\work\\kyty-gpu" \
  -c ".reload /f kyty_gpu.dll; ~*kn 60; qd" > "$out" 2>&1 || true
echo "$(grep -c '^ *[0-9]* *Id:' "$out") threads, $(grep -c 'kyty_gpu!' "$out") kyty_gpu frames -> $out"
