"""Compares replays of one frame recording (docs/frame-replay.md, tools/replay.sh).

Usage: py -3 -I tools/replay_compare.py A=<evidence-dir>[,<dir>...] [B=<dir>[,<dir>...]] [--skip <passes>]

Each evidence dir holds replay.csv: one row per replayed frame. For every side: the command processor's
time per recorded frame (from the first submission of a burst until nothing is left to process), the
median over the passes; then its mean over the recorded frames. The same frames are compared between
sides, so a difference is not a difference of scenes. The noise line is the same comparison between the
halves of one side (even against odd passes, or run against run when a side has two or more runs).
"""

import csv
import pathlib
import statistics
import sys


def read(folder, skip):
    """frame -> list of rows, passes below `skip` left out (they fill the caches)."""
    frames = {}
    with open(pathlib.Path(folder) / "replay.csv", newline="", encoding="utf-8") as file:
        for row in csv.DictReader(file):
            if None in row.values() or int(row["loop"]) < skip:
                continue
            frames.setdefault(int(row["frame"]), []).append(row)
    return frames


def per_frame(frames, column, keep=lambda row: True):
    result = {}
    for frame, rows in frames.items():
        values = [float(row[column]) for row in rows if keep(row)]
        if values:
            result[frame] = statistics.median(values)
    return result


def mean(values):
    return sum(values) / len(values) if values else float("nan")


def difference(a, b):
    """Mean over the common frames of b - a, and of a."""
    common = sorted(set(a) & set(b))
    return mean([b[f] - a[f] for f in common]), mean([a[f] for f in common])


def main():
    skip, sides = 3, {}
    arguments = iter(sys.argv[1:])
    for argument in arguments:
        if argument == "--skip":
            skip = int(next(arguments))
        elif "=" in argument:
            name, folders = argument.split("=", 1)
            sides[name] = folders.split(",")
        else:
            sys.exit(__doc__)
    if not sides:
        sys.exit(__doc__)

    merged = {}
    for name, folders in sides.items():
        runs = [read(folder, skip) for folder in folders]
        merged[name] = {}
        for run in runs:
            for frame, rows in run.items():
                merged[name].setdefault(frame, []).extend(rows)
        rows = [row for group in merged[name].values() for row in group]
        if not rows:
            sys.exit(f"{name}: no passes after the first {skip}")
        cp, tail, write = (per_frame(merged[name], c) for c in ("cp_us", "gpu_tail_us", "write_us"))
        print(f"{name}: {len(merged[name])} frames, {len(rows) // len(merged[name])} passes, {len(runs)} run(s), "
              f"{sum(int(row['timeouts']) for row in rows)} timeouts")
        print(f"   command processor {mean(list(cp.values())) / 1000:7.3f} ms a frame   "
              f"GPU after it {mean(list(tail.values())) / 1000:7.3f}   guest writes {mean(list(write.values())) / 1000:6.3f}")
        if len(runs) > 1:
            means = [mean(list(per_frame(run, "cp_us").values())) / 1000 for run in runs]
            print("   runs: " + "  ".join(f"{value:.3f}" for value in means) + f"   (spread {max(means) - min(means):.3f} ms)")
        else:
            even = per_frame(merged[name], "cp_us", lambda row: int(row["loop"]) % 2 == 0)
            odd = per_frame(merged[name], "cp_us", lambda row: int(row["loop"]) % 2 == 1)
            print(f"   noise, even against odd passes: {difference(even, odd)[0] / 1000:+.3f} ms")

    names = list(sides)
    for name in names[1:]:
        delta, base = difference(per_frame(merged[names[0]], "cp_us"), per_frame(merged[name], "cp_us"))
        print(f"{name} - {names[0]}: {delta / 1000:+.3f} ms of command processor a frame ({100 * delta / base:+.1f} %)")


if __name__ == "__main__":
    main()
