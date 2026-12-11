"""GPU time per submission tick in an F12 capture's gpuops file (KYTY_CAPTURE_GPU_OPS).

Usage: py -3 -I tools/gpuops_ticks.py <gpuops-N.csv> [--from TICK] [--to TICK] [--top K]

For each tick: GPU time of its stamped segments (delta_ns of every row but cb_begin), the gap before
its command buffers (cb_begin delta_ns), and how many draws and dispatches it holds. With --top, the
K shaders (or sites) of each tick with the most GPU time: in pass-stamp files a segment's time goes to
the draws and dispatches it closes, split evenly, so shader times there are estimates.
"""
import argparse
import collections
import csv
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--from", dest="lo", type=int, default=0)
    ap.add_argument("--to", dest="hi", type=int, default=1 << 62)
    ap.add_argument("--top", type=int, default=0)
    args = ap.parse_args()

    busy = collections.Counter()
    gap = collections.Counter()
    draws = collections.Counter()
    dispatches = collections.Counter()
    shader_ns = collections.defaultdict(collections.Counter)
    pending = []  # ops since the last stamped row, per tick
    with open(args.file, newline="") as f:
        for row in csv.DictReader(f):
            tick = int(row["tick"])
            if tick < args.lo or tick > args.hi:
                pending = []
                continue
            kind = row["kind"]
            if kind in ("draw", "dispatch"):
                (draws if kind == "draw" else dispatches)[tick] += 1
                name = row["shaders"] or row["site"]
                pending.append(name.split(";")[0] if name else kind)
            delta = row["delta_ns"]
            if not delta:
                continue
            ns = int(delta)
            if kind == "cb_begin":
                gap[tick] += ns
                continue
            busy[tick] += ns
            if args.top:
                names = pending or [row["site"] or kind]
                for name in names:
                    shader_ns[tick][name] += ns / len(names)
            pending = []

    ticks = sorted(set(busy) | set(gap) | set(draws) | set(dispatches))
    total = 0
    for tick in ticks:
        total += busy[tick]
        print(f"tick {tick}: gpu {busy[tick] / 1e6:7.3f} ms  gap-before {gap[tick] / 1e6:6.3f} ms  "
              f"draws {draws[tick]:5d}  dispatches {dispatches[tick]:5d}")
        if args.top:
            for name, ns in shader_ns[tick].most_common(args.top):
                print(f"    {ns / 1e6:7.3f} ms  {name}")
    print(f"total gpu {total / 1e6:.3f} ms over {len(ticks)} ticks", file=sys.stderr)


if __name__ == "__main__":
    main()
