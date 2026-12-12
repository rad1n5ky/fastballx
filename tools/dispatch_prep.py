"""Summarize KYTY_DISPATCH_PREP_LOG CSV files by CP flip and shader.

py -3 -I tools/dispatch_prep.py prep.csv [more.csv ...] --last 450
Choose one camera with --first-flip and --last-flip. The CP writes a completed flip
on the next window dispatch. Only flips containing window dispatches are included.
"""
import argparse
import csv
from collections import defaultdict
from statistics import median


MORPH = {"e2dac2006a9b042f", "fc2b8b59a055c172"}
FIELDS = ("jobs", "failed", "prep_ns", "head_ns", "execute_ns", "self_prep_ns")


def summarize(path, args):
    frames = defaultdict(dict)
    with open(path, newline="", encoding="utf-8") as f:
        rows = csv.DictReader(f)
        if rows.fieldnames != ["flip", "shader", *FIELDS]:
            raise SystemExit(f"{path} has an unexpected dispatch prep header")
        for row in rows:
            if None in row.values():
                continue  # interrupted write
            flip = int(row["flip"])
            if flip >= args.first_flip and (args.last_flip is None or flip <= args.last_flip):
                frames[flip][row["shader"]] = tuple(int(row[k]) for k in FIELDS)
    flips = sorted(frames)[-args.last:]
    if not flips:
        raise SystemExit(f"{path} has no dispatches in this range")
    print(f"{path}   flips {flips[0]}-{flips[-1]}   {len(flips)} sampled")
    print("Median/p95 ms per flip, median jobs, total failures. Prep overlaps CP. Self prep is inside head.")
    print("shader             jobs  failed      prep          head        execute      head+execute   self prep")
    zero = (0,) * len(FIELDS)

    def report(label, keys):
        values = [tuple(map(sum, zip(*(frames[i].get(k, zero) for k in keys)))) for i in flips]
        jobs, failed, prep, head, execute, self_prep = zip(*values)
        critical = [a + b for a, b in zip(head, execute)]

        def times(series):
            q95 = sorted(series)[int(.95 * len(series))]
            return f"{median(series)/1e6:6.3f}/{q95/1e6:5.3f}"

        print(f"{label:16} {median(jobs):6g} {sum(failed):6d}",
              *(times(s) for s in (prep, head, execute, critical, self_prep)))

    shaders = set().union(*(frames[i] for i in flips))
    report("all", shaders)
    report("morph", MORPH)
    for shader in sorted(shaders, key=lambda k: (-sum(frames[i].get(k, zero)[2] for i in flips), k))[:args.top]:
        report(shader, {shader})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+")
    parser.add_argument("--last", type=int, default=0, help="last N sampled flips, default all")
    parser.add_argument("--first-flip", type=int, default=0)
    parser.add_argument("--last-flip", type=int)
    parser.add_argument("--top", type=int, default=12)
    options = parser.parse_args()
    if options.last < 0 or options.top < 0:
        parser.error("--last and --top must be nonnegative")
    for filename in options.files:
        summarize(filename, options)
