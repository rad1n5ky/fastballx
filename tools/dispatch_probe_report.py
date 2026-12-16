"""Overlap report for a KYTY_DISPATCH_PROBE capture (Kyty patch 0019, dispatch-probe.csv).

Usage: py -3 -I tools/dispatch_probe_report.py <capture dir or dispatch-probe.csv> [--item-shader HASH]...
       [--max-dispatches N]

For every probed dispatch the probe wrote its buffer bindings (V# words, written flag) and the first
dwords of small bindings (constant buffers). Kyty's dispatch grouping treats a binding as touched
whole unless the address is bounded at record time; this report compares those whole ranges with the
ranges a per-item shader really touches.

An "item shader" (--item-shader, default the cloth step cs 0x17052baf) indexes every strided binding
with item = CB[0] + global thread id for global thread id < CB[1], where CB is its constant buffer
(the 16-byte binding whose words 0 and 1 give base and count); guest code at 0x0..0x84 of
cs_17052baf522a6f1b. Its precise range in a strided binding is [V# base + CB[0] * stride,
V# base + (CB[0] + CB[1]) * stride). Other shaders keep their whole bindings.

Output:
  1. per shader: dispatches, bindings, how many distinct written bindings, whether dispatches share them;
  2. for consecutive item-shader dispatches in the probe's order: does dispatch k's precise read or
     write range meet the writes of any dispatch between dispatch k-1 and k (other shaders: whole
     bindings) or of dispatch k-1 itself (precise)? "disjoint" chains could overlap on the GPU.
"""

import argparse
import collections
import csv
import os
import sys


def load(path):
    if os.path.isdir(path):
        path = os.path.join(path, "dispatch-probe.csv")
    dispatches = []
    current = None
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            if row.get("data") is None:
                continue  # the last row of a file cut off when the game ended mid-capture
            if row["kind"] == "dispatch":
                current = {
                    "seq": int(row["seq"]),
                    "t_us": int(row["t_us"]),
                    "shader": row["shader"],
                    "groups": (int(row["gx"]), int(row["gy"]), int(row["gz"])),
                    "buffers": [],
                }
                dispatches.append(current)
            elif row["kind"] == "buffer" and current is not None and int(row["seq"]) == current["seq"]:
                data = [int(w, 16) for w in row["data"].split()]
                base = int(row["base"], 16)
                stride = int(row["stride"])
                records = int(row["records"])
                size = records * stride if stride else records
                current["buffers"].append({
                    "index": int(row["index"]),
                    "written": row["written"] == "1",
                    "base": base,
                    "stride": stride,
                    "records": records,
                    "size": size,
                    "data": data,
                })
    return dispatches


def item_window(dispatch):
    """(first item, count) from the item shader's constant buffer, or None."""
    groups = dispatch["groups"][0] * dispatch["groups"][1] * dispatch["groups"][2]
    for b in dispatch["buffers"]:
        if b["written"] or len(b["data"]) < 2 or b["size"] > 64:
            continue
        first, count = b["data"][0], b["data"][1]
        if 0 < count <= groups * 64 and count > (groups - 1) * 64:
            return first, count
    return None


def ranges(dispatch, item_shaders):
    """[(begin, end, written)] guest byte ranges the dispatch may touch."""
    window = item_window(dispatch) if dispatch["shader"] in item_shaders else None
    out = []
    for b in dispatch["buffers"]:
        if b["base"] == 0 or b["size"] == 0:
            continue
        if window is not None and b["stride"] != 0 and b["size"] > 64:
            first, count = window
            begin = b["base"] + first * b["stride"]
            end = b["base"] + (first + count) * b["stride"]
            out.append((begin, min(end, b["base"] + b["size"]), b["written"]))
        else:
            out.append((b["base"], b["base"] + b["size"], b["written"]))
    return out, window


def meets(a, b):
    """a's ranges against b's written ranges (a read or write meets a write)."""
    for begin, end, _ in a:
        for wbegin, wend, written in b:
            if written and begin < wend and wbegin < end:
                return True
    return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("path")
    parser.add_argument("--item-shader", action="append", default=None)
    parser.add_argument("--max-dispatches", type=int, default=0)
    args = parser.parse_args()
    item_shaders = set(s.lower().zfill(16) for s in (args.item_shader or ["17052baf522a6f1b"]))
    dispatches = load(args.path)
    if args.max_dispatches:
        dispatches = dispatches[: args.max_dispatches]
    if not dispatches:
        print("no probed dispatches")
        return 1

    print("1. probed dispatches by shader")
    by_shader = collections.defaultdict(list)
    for d in dispatches:
        by_shader[d["shader"]].append(d)
    for shader, items in sorted(by_shader.items(), key=lambda kv: -len(kv[1])):
        written = collections.Counter()
        for d in items:
            for b in d["buffers"]:
                if b["written"]:
                    written[(b["index"], b["base"], b["size"])] += 1
        shared = sum(1 for n in written.values() if n > 1)
        sizes = sorted(set(size for (_, _, size) in written))
        print(f"  cs:{shader}: {len(items)} dispatches, {len(items[0]['buffers'])} bindings, "
              f"{len(written)} distinct written bindings ({shared} written by more than one dispatch), "
              f"written sizes {sizes[:6]}{' ...' if len(sizes) > 6 else ''}")
        if shader in item_shaders:
            windows = [item_window(d) for d in items]
            found = [w for w in windows if w is not None]
            print(f"    item windows found in {len(found)} of {len(items)} dispatches; "
                  f"first ones: {found[:6]}")

    print("2. item-shader chain: what each dispatch meets since the previous one")
    previous = None
    between = []
    counts = collections.Counter()
    examples = []
    for d in dispatches:
        if d["shader"] not in item_shaders:
            between.append(d)
            continue
        mine, window = ranges(d, item_shaders)
        if previous is not None:
            prev_ranges, _ = ranges(previous, item_shaders)
            whole_prev = [(b["base"], b["base"] + b["size"], b["written"]) for b in previous["buffers"]
                          if b["base"] and b["size"]]
            whole_mine = [(b["base"], b["base"] + b["size"], b["written"]) for b in d["buffers"]
                          if b["base"] and b["size"]]
            others = [r for o in between for r in ranges(o, item_shaders)[0]]
            key = (
                "whole:" + ("meets" if meets(whole_mine, whole_prev) or meets(whole_prev, whole_mine) else "apart"),
                "precise-prev:" + ("meets" if meets(mine, prev_ranges) or meets(prev_ranges, mine) else "apart"),
                "between:" + ("meets" if meets(mine, others) or meets(others, mine) else "apart"),
            )
            counts[key] += 1
            if len(examples) < 5 and key[1].endswith("meets"):
                examples.append((previous["seq"], d["seq"], window))
        previous = d
        between = []
    for key, n in counts.most_common():
        print(f"  {n:6d}  {'  '.join(key)}")
    if examples:
        print("  precise meetings with the previous item dispatch (seq, seq, window):", examples)
    return 0


if __name__ == "__main__":
    sys.exit(main())
