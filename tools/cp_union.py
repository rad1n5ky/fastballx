"""Share of CP samples spent in groups of functions, each sample counted once per group.

Usage: py -3 -I tools/cp_union.py <dll> <cp-sample files...> --group NAME=PAT[,PAT...] [--group ...]
       [--within PAT] [--callers N]

A sample belongs to a group when any frame of its stack contains one of the group's patterns (substring of the
function name). Prints each group's samples and share of all samples, the union of all groups, and with
--callers N the N most common outermost callers of the group (the frame just above the group's outermost frame).
--within PAT: shares are also given of the samples whose stack contains PAT (e.g. ExecDispatchDirect).
Reuses tools/cp_profile.py's reader and symbolizer.
"""

import argparse
import collections
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import cp_profile  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("dll")
    parser.add_argument("files", nargs="+")
    parser.add_argument("--group", action="append", default=[], required=True)
    parser.add_argument("--within", action="append", default=[])
    parser.add_argument("--callers", type=int, default=0)
    args = parser.parse_args()

    groups = []
    for spec in args.group:
        name, _, patterns = spec.partition("=")
        groups.append((name, [p for p in patterns.split(",") if p]))

    stacks, total = cp_profile.read_samples(args.files)
    offsets = set()
    for frames in stacks:
        for frame in frames:
            module, _, offset = frame.partition("+")
            if module.lower() == "kyty_gpu.dll" and offset:
                offsets.add(int(offset, 16))
    names = cp_profile.symbolize(args.dll, offsets)

    def chain_of(frames):
        out = []
        for frame in frames:
            module, _, offset = frame.partition("+")
            if module.lower() == "kyty_gpu.dll" and offset:
                out.extend(function for function, _ in names[int(offset, 16)])
            else:
                out.append(module)
        return out

    hits = collections.Counter()
    within_total = collections.Counter()
    within_hits = collections.Counter()
    callers = {name: collections.Counter() for name, _ in groups}
    union = 0
    for frames, count in stacks.items():
        chain = chain_of(frames)
        inside = [w for w in args.within if any(w in f for f in chain)]
        for w in inside:
            within_total[w] += count
        any_hit = False
        for name, patterns in groups:
            # Outermost frame of the group (stacks are leaf first).
            index = None
            for i, function in enumerate(chain):
                if any(p in function for p in patterns):
                    index = i
            if index is None:
                continue
            any_hit = True
            hits[name] += count
            for w in inside:
                within_hits[(name, w)] += count
            caller = chain[index + 1] if index + 1 < len(chain) else "(root)"
            callers[name][f"{caller} -> {chain[index]}"] += count
        if any_hit:
            union += count

    print(f"{total} samples in {len(args.files)} files")
    for name, patterns in groups:
        line = f"{name:24s} {hits[name]:9d} {100.0 * hits[name] / max(total, 1):6.2f}%"
        for w in args.within:
            line += f"   of {w}: {100.0 * within_hits[(name, w)] / max(within_total[w], 1):6.2f}%"
        print(line)
    print(f"{'union':24s} {union:9d} {100.0 * union / max(total, 1):6.2f}%")
    for w in args.within:
        print(f"within {w}: {within_total[w]} samples ({100.0 * within_total[w] / max(total, 1):.2f}%)")
    if args.callers:
        for name, _ in groups:
            print(f"\n== {name}: outermost callers")
            for key, count in callers[name].most_common(args.callers):
                print(f"{count:9d} {100.0 * count / max(hits[name], 1):6.2f}%  {key}")


if __name__ == "__main__":
    sys.exit(main())
