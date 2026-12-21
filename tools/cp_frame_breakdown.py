"""Per-frame command-processor breakdown from a capture's cp-frames.csv.

Usage: py -3 -I tools/cp_frame_breakdown.py <cp-frames.csv> [more.csv ...]

Prints, per file, the median and mean (ms per CP frame) of the categories that matter for draw and
dispatch translation, and each one's share of the CP frame's wall time. The categories of
cp-frames.csv are exclusive: with loop_us they add up to wall_us (KYTY_CP_GAP_STATS, cpGaps.h).
  commit        draw commits (DrawCommitScope), apart from the nested categories below
  drawop        draw ops outside their commit (packet handling, hand-off to draw-prep)
  disp.*        dispatch ops by phase (renderCompute.cpp); disp.other is a dispatch op's time
                outside the named phases: with dispatch grouping or batching on, the whole op of a
                grouped or batched dispatch, and the flush that records a group
  prog.*        program-lookup parts, from any caller on the CP thread
Rows with no commits are skipped. Values are microseconds in the file, printed in milliseconds.
"""

import csv
import statistics
import sys

ROWS = [
    "commit",
    "drawop",
    "disp.program",
    "disp.pipeline",
    "disp.bind",
    "disp.bda",
    "disp.rebind",
    "disp.emit",
    "disp.other",
    "prog.prepare",
    "prog.key",
    "prog.materialize",
    "prog.permutation",
    "headself",
    "headwait.deep",
    "resolver",
    "flush",
    "fault",
    "texupload",
    "protect",
    "idle",
]
DISPATCH = [name for name in ROWS if name.startswith("disp.")]
PROGRAM = [name for name in ROWS if name.startswith("prog.")]


def load(path):
    with open(path, newline="") as handle:
        rows = []
        for row in csv.DictReader(handle):
            try:
                if float(row.get("commits") or 0) <= 0:
                    continue
            except ValueError:
                continue
            rows.append(row)
    return rows


def series(rows, names):
    values = []
    for row in rows:
        total = 0.0
        for name in names:
            try:
                total += float(row.get(name) or 0) / 1000.0
            except ValueError:
                pass
        values.append(total)
    return values


def line(label, values, wall_mean):
    median = statistics.median(values)
    mean = statistics.fmean(values)
    share = mean / wall_mean * 100.0 if wall_mean > 0 else 0.0
    print(f"{label:18s} {median:10.3f} {mean:10.3f} {share:12.1f}%")


def main(paths):
    for path in paths:
        rows = load(path)
        print(f"== {path}: {len(rows)} CP frames with commits")
        if not rows:
            continue
        wall = series(rows, ["wall_us"])
        wall_mean = statistics.fmean(wall)
        print(f"{'category':18s} {'median ms':>10s} {'mean ms':>10s} {'of wall':>13s}")
        line("wall", wall, wall_mean)
        for name in ROWS:
            line(name, series(rows, [name]), wall_mean)
        line("= all disp.*", series(rows, DISPATCH), wall_mean)
        line("= all prog.*", series(rows, PROGRAM), wall_mean)
        print()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    main(sys.argv[1:])
