"""GPU time per compute shader in an F12 capture's op-stamped gpuops files (KYTY_CAPTURE_GPU_OPS with
KYTY_GPU_OP_PROFILE_STAMPS=ops, or the op-stamped runs of the default alternation).

Usage: py -3 -I tools/gpuops_shaders.py <capture dir> [--shader PREFIX ...] [--top N]

For each shader: dispatches, total GPU ms, mean us per dispatch, workgroups and ns per workgroup,
split into narrow and wide dispatches (--wide, default 1024 workgroups, as KYTY_WAVE64_WARPS_WIDE_GROUPS).
Pass-stamped files carry no per-dispatch times and are skipped.
"""
import argparse
import collections
import csv
import glob
import os


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("capture")
    ap.add_argument("--shader", action="append", default=[])
    ap.add_argument("--top", type=int, default=15)
    ap.add_argument("--wide", type=int, default=1024)
    args = ap.parse_args()

    stats = collections.defaultdict(lambda: [0, 0, 0])  # (shader, wide) -> dispatches, ns, groups
    files = 0
    for path in sorted(glob.glob(os.path.join(args.capture, "gpuops", "gpuops-*.csv"))):
        if path.endswith("summary.csv"):
            continue
        timed = False
        with open(path, newline="") as f:
            for row in csv.DictReader(f):
                if row["kind"] != "dispatch" or not row["delta_ns"]:
                    continue
                shader = (row["shaders"] or row["site"] or "?").split(";")[0]
                if args.shader and not any(shader.startswith("cs:0x" + p) or shader.startswith(p)
                                           for p in args.shader):
                    continue
                groups = 1
                for axis in ("groups_x", "groups_y", "groups_z"):
                    groups *= int(row[axis] or 1)
                entry = stats[(shader, groups >= args.wide)]
                entry[0] += 1
                entry[1] += int(row["delta_ns"])
                entry[2] += groups
                timed = True
        files += timed
    print(f"{files} op-stamped files")
    rows = sorted(stats.items(), key=lambda item: -item[1][1])[: args.top if not args.shader else None]
    for (shader, wide), (count, ns, groups) in rows:
        print(f"{shader:24s} {'wide  ' if wide else 'narrow'} dispatches {count:6d}  total {ns / 1e6:9.3f} ms  "
              f"{ns / 1e3 / count:9.2f} us each  groups {groups:9d}  {ns / max(groups, 1):8.2f} ns/group")


if __name__ == "__main__":
    main()
