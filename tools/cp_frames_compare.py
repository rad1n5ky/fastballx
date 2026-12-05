"""Median per-frame command-thread categories of F12 captures, side by side.

usage: py -3 -I tools/cp_frames_compare.py <capture dir> [<capture dir> ...]

Reads each capture's cp-frames.csv (one row per CP frame, ms per category; counts and *_us columns as
written) and prints the median of every column with a nonzero median in any capture, largest first by
the first capture.
"""
import csv
import statistics
import sys
from pathlib import Path


def medians(folder):
    rows = list(csv.DictReader(open(Path(folder) / "cp-frames.csv", newline="")))
    out = {}
    for key in rows[0].keys():
        if key == "t_us":
            continue
        values = []
        for row in rows:
            try:
                values.append(float(row[key]))
            except (TypeError, ValueError):
                pass
        if values:
            out[key] = statistics.median(values)
    return out, len(rows)


def main():
    folders = sys.argv[1:]
    if not folders:
        sys.exit(__doc__)
    data = [medians(f) for f in folders]
    keys = [k for k in data[0][0] if any(abs(d[0].get(k, 0.0)) >= 0.005 for d in data)]
    keys.sort(key=lambda k: -abs(data[0][0].get(k, 0.0)))
    print("%-20s" % "median per frame" + "".join("%14s" % Path(f).name[-13:] for f in folders))
    print("%-20s" % "frames" + "".join("%14d" % d[1] for d in data))
    for k in keys:
        print("%-20s" % k + "".join("%14.2f" % d[0].get(k, 0.0) for d in data))


if __name__ == "__main__":
    main()
