"""Group-level repetition of draws from a KYTY_CP_REPEAT_TRACE folder (repeat-draws.csv).

Usage: py -3 -I tools/repeat_groups.py <cprepeat folder> [--min-draws N] [--back B]

For each burst frame that has the frame B before it (default 1) in the file, the draws are cut into
every window of k consecutive draws (k = 4, 8, 16, 32). A draw is "covered" at level k when some
window containing it has the same key sequence as a window anywhere in the earlier frame. Keys:
  struct  shaders, programs, state, targets, viewport, argument shape, V# shape, T#, S#
  bind    struct plus arguments, V# words (addresses), SRT, user data, user SGPRs
  full    bind plus the preparation's read set and the payload bytes behind the V#s
struct coverage is what an op-sequence comparison sees; bind and full are what an execution
plan could reuse without resolving the draw's bindings again. Frames with fewer than --min-draws
draws are skipped (default 100).
"""

import argparse
import collections
import csv
import pathlib
import statistics

STRUCT = ["argshape", "targets", "viewport", "state", "shader", "programs", "vshape", "tsharp", "ssharp"]
BIND = STRUCT + ["args", "vsharp", "srt", "userdata", "usgpr"]
FULL = BIND + ["reads", "payload"]
LEVELS = {"struct": STRUCT, "bind": BIND, "full": FULL}
SIZES = [1, 4, 8, 16, 32]


def load(folder):
    frames = collections.defaultdict(list)
    with open(pathlib.Path(folder) / "repeat-draws.csv", newline="") as handle:
        for row in csv.DictReader(handle):
            frames[int(row["frame"])].append(row)
    for draws in frames.values():
        draws.sort(key=lambda row: int(row["idx"]))
    return frames


def coverage(current, previous, size):
    if len(current) < size or len(previous) < size:
        return 0.0
    seen = {tuple(previous[i : i + size]) for i in range(len(previous) - size + 1)}
    covered = [False] * len(current)
    for i in range(len(current) - size + 1):
        if tuple(current[i : i + size]) in seen:
            for j in range(i, i + size):
                covered[j] = True
    return sum(covered) / len(current)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder")
    parser.add_argument("--min-draws", type=int, default=100)
    parser.add_argument("--back", type=int, default=1)
    args = parser.parse_args()
    frames = load(args.folder)
    results = collections.defaultdict(list)
    pairs = 0
    for index, draws in sorted(frames.items()):
        earlier = frames.get(index - args.back)
        if earlier is None or len(draws) < args.min_draws:
            continue
        pairs += 1
        for level, columns in LEVELS.items():
            current = [tuple(row[c] for c in columns) for row in draws]
            previous = [tuple(row[c] for c in columns) for row in earlier]
            for size in SIZES:
                results[(level, size)].append(coverage(current, previous, size))
    print(f"{pairs} frame pairs (frame vs frame-{args.back}), draws covered by a repeated window:")
    print("level   " + "".join(f"{'k=' + str(k):>9s}" for k in SIZES))
    for level in LEVELS:
        cells = "".join(f"{statistics.median(results[(level, k)]) * 100:8.1f}%" for k in SIZES)
        print(f"{level:7s} {cells}")


if __name__ == "__main__":
    main()
