"""Whether a setting that was switched during one match really changed the frames, or chance did.

  py -3 -I tools/switch_check.py <profile folder> <log.csv> --ref 1000 --value 6 [--from 110] [--skip 0.1] [--window 3]

The profile folder is a run with KYTY_RUN_PROFILE=1 and KYTY_PACE_LOG inside it (cp-frames.csv, pace.csv). The log has a line
`t_us,value` at each switch (profile clock); switch in random order, every 0.4-1 s. Frames are compared inside windows of a few
seconds, so a change of scene does not count. Then the values of the periods are shuffled many times: "chance" is how far apart
the two sides come without any effect, p how often shuffling gives as much as was measured.

Heavy scenes come in a few moments a match, so an error computed from the frames is far too small there: on 2026-12-25 a gain
of 2.8 +-0.6 ms was gone in the next match (chance: +-1.9). Believe p < 0.02, and repeat what surprises.
"""

import argparse
import bisect
import csv
import pathlib
import sys

import numpy as np

METRICS = ("command thread", "compute jobs", "GPU")


def load(folder):
    with open(folder / "cp-frames.csv", newline="") as file:
        rows = csv.reader(file)
        head = next(rows)
        table = np.array([[float(x or 0) for x in row] for row in rows if len(row) == len(head)])
    at = {name: i for i, name in enumerate(head)}
    time = table[:, at["t_us"]] / 1e6
    busy = (table[:, at["wall_us"]] - table[:, at["idle"]] - table[:, at["blocked"]]) / 1000
    jobs = table[:, [at[name] for name in head if name.startswith("disp.")]].sum(1) / 1000
    with open(folder / "pace.csv", newline="") as file:
        shown = [(int(r["present_us"]) / 1e6, int(r["gpu_busy_us"]) / 1000) for r in csv.DictReader(file)
                 if None not in r.values() and r["present_us"] and r["gpu_busy_us"]]
    present = np.array([a for a, _ in shown])
    gpu = np.array([b for _, b in shown])[np.clip(np.searchsorted(present, time + 0.02), 0, len(shown) - 1)]
    return time, np.column_stack([busy, jobs, gpu])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("profile", type=pathlib.Path)
    parser.add_argument("log", type=pathlib.Path)
    parser.add_argument("--ref", type=float, required=True)
    parser.add_argument("--value", type=float, required=True)
    parser.add_argument("--from", dest="start", type=float, default=110.0, help="seconds, where play begins")
    parser.add_argument("--skip", type=float, default=0.1, help="seconds left out after each switch")
    parser.add_argument("--window", type=float, default=3.0)
    parser.add_argument("--rounds", type=int, default=2000)
    args = parser.parse_args()
    time, values = load(args.profile)
    with open(args.log, newline="") as file:
        periods = [(int(r["t_us"]) / 1e6, float(r["value"])) for r in csv.DictReader(file)]
    starts = [t for t, _ in periods]
    side = np.array([1.0 if v == args.value else 0.0 if v == args.ref else np.nan for _, v in periods])
    used = np.flatnonzero(~np.isnan(side))
    side = np.nan_to_num(side)
    known = set(used.tolist())
    # Which scenes are heavy is decided by the frames around, not by the frame itself (that would favour a side),
    # and by enough of them for several periods of both sides: with the ~50 frames of one period the setting's own
    # effect moved its frames to a lighter class and hid itself.
    span = args.window / 2
    around = np.array([np.median(values[np.searchsorted(time, t - span):np.searchsorted(time, t + span) + 1, 0])
                       for t in time])
    random = np.random.default_rng(1)
    for low, high in ((0, 99), (0, 10), (10, 13), (13, 99)):
        frames, period = [], []
        for i in np.flatnonzero((time >= args.start) & (around >= low) & (around < high) & (values[:, 0] < 45)):
            k = bisect.bisect(starts, time[i]) - 1
            if k in known and time[i] - starts[k] >= args.skip:
                frames.append(i)
                period.append(k)
        if len(set(period)) < 10:
            print(f"command thread {low}-{high} ms: too few periods ({len(set(period))})")
            continue
        period = np.array(period)
        _, window = np.unique((time[frames] / args.window).astype(int), return_inverse=True)
        size = np.bincount(window)

        def inside(column):
            return column - (np.bincount(window, column) / size)[window]

        targets = [inside(values[frames, m]) for m in range(len(METRICS))]

        def effect(sides):
            x = inside(sides[period])
            norm = x @ x
            return [x @ y / norm for y in targets] if norm > 0 else [0.0] * len(targets)

        measured = np.array(effect(side))
        shuffled = []
        for _ in range(args.rounds):
            other = side.copy()
            other[used] = random.permutation(side[used])
            shuffled.append(effect(other))
        shuffled = np.array(shuffled)
        print(f"command thread {low}-{high} ms: {len(frames)} frames in {len(set(period.tolist()))} periods")
        for m, name in enumerate(METRICS):
            p = (np.abs(shuffled[:, m]) >= abs(measured[m])).mean()
            print(f"  {name:<15} {measured[m]:+.2f} ms   chance +-{shuffled[:, m].std():.2f}   p {p:.3f}")


if __name__ == "__main__":
    sys.exit(main())
