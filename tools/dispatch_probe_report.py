"""Chain report for a KYTY_DISPATCH_PROBE capture (Kyty patches 0019-0020, dispatch-probe.csv).

Usage: py -3 -I tools/dispatch_probe_report.py <capture dir or dispatch-probe.csv> [--chain-shader HASH]
       [--max-dispatches N] [--stretches N]

The probe writes, while an F12 capture runs, every direct dispatch of the probed compute programs
("dispatch" row: workgroups, user data; "buffer" rows: V# words, written flag, the first dwords of
small bindings) and the command processor's other operations from a probed dispatch up to the next
draw ("op" rows: name, whether dispatch grouping had a run pending, whether a morph batch was pending,
whether the run went on across that partial flush).

A V#'s range is [base, base + records * stride) (records bytes when the stride is 0). MLB's cloth
(cs 0x17052baf) binds each character's buffers with exact sizes, so whole ranges are already precise.

Output:
  1. per shader: dispatches, bindings, distinct written bindings;
  2. stretches (probed dispatches between two draws): dispatches, the dependency depth (a dispatch
     runs after every earlier probed dispatch of the stretch whose writes its ranges meet, or whose
     ranges its writes meet), the chains of the chain shader by written binding (one per character),
     and what the most common stretch looks like. Dispatches of programs not probed are not seen:
     their meetings are missing from the depth;
  3. ops inside stretches: per op name, how often it came with a grouping run pending and did not
     carry it on (it ended the run), and how often a run was carried across it.
"""

import argparse
import collections
import csv
import os
import sys


def load(path):
    if os.path.isdir(path):
        path = os.path.join(path, "dispatch-probe.csv")
    events = []  # ("dispatch", dict) or ("op", dict)
    current = None
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            if row.get("data") is None:
                continue  # the last row of a file cut off when the game ended mid-capture
            kind = row["kind"]
            if kind == "dispatch":
                current = {
                    "seq": int(row["seq"]),
                    "t_us": int(row["t_us"]),
                    "shader": row["shader"],
                    "groups": (int(row["gx"]), int(row["gy"]), int(row["gz"])),
                    "buffers": [],
                }
                events.append(("dispatch", current))
            elif kind == "buffer" and current is not None and int(row["seq"]) == current["seq"]:
                base = int(row["base"], 16)
                stride = int(row["stride"])
                records = int(row["records"])
                size = records * stride if stride else records
                current["buffers"].append({
                    "index": int(row["index"]),
                    "written": row["written"] == "1",
                    "base": base,
                    "size": size,
                })
            elif kind == "op":
                events.append(("op", {
                    "name": row["shader"],
                    "t_us": int(row["t_us"]),
                    "run_pending": row["gx"] == "1",
                    "morph_pending": row["gy"] == "1",
                    "absorbed": row["gz"] == "1",
                }))
    return events


def ranges(dispatch):
    return [(b["base"], b["base"] + b["size"], b["written"]) for b in dispatch["buffers"]
            if b["base"] != 0 and b["size"] != 0]


def meets(a, b):
    """Either side's writes meet the other's ranges."""
    for begin, end, aw in a:
        for wbegin, wend, bw in b:
            if (aw or bw) and begin < wend and wbegin < end:
                return True
    return False


def stretches(events, gap_us):
    """Lists of events between draws (a stretch ends at its Draw op row). A probe without op rows
    (patch 0019 alone) splits where probed dispatches are more than gap_us apart."""
    with_ops = any(kind == "op" for kind, _ in events)
    out = []
    current = []
    last_t = None
    for kind, e in events:
        if not with_ops and current and last_t is not None and e["t_us"] - last_t > gap_us:
            out.append(current)
            current = []
        current.append((kind, e))
        last_t = e["t_us"]
        if kind == "op" and e["name"].startswith("Draw"):
            out.append(current)
            current = []
    if current:
        out.append(current)
    return [s for s in out if any(kind == "dispatch" for kind, _ in s)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("path")
    parser.add_argument("--chain-shader", default="17052baf522a6f1b")
    parser.add_argument("--max-dispatches", type=int, default=0)
    parser.add_argument("--stretches", type=int, default=3, help="example stretches to print")
    parser.add_argument("--gap-us", type=int, default=1000, help="without op rows: stretch split")
    args = parser.parse_args()
    chain_shader = args.chain_shader.lower().zfill(16)
    events = load(args.path)
    if args.max_dispatches:
        kept, n = [], 0
        for kind, e in events:
            n += kind == "dispatch"
            if n > args.max_dispatches:
                break
            kept.append((kind, e))
        events = kept
    dispatches = [e for kind, e in events if kind == "dispatch"]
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
        sizes = sorted(set(size for (_, _, size) in written))
        print(f"  cs:{shader}: {len(items)} dispatches, {len(items[0]['buffers'])} bindings, "
              f"{len(written)} distinct written bindings, written sizes {sizes[:6]}"
              f"{' ...' if len(sizes) > 6 else ''}")

    print("2. stretches between draws (probed dispatches only)")
    shapes = collections.Counter()
    examples = {}
    for stretch in stretches(events, args.gap_us):
        ds = [e for kind, e in stretch if kind == "dispatch"]
        level = []
        for i, d in enumerate(ds):
            mine = ranges(d)
            lv = 0
            for j in range(i):
                if level[j] >= lv and meets(mine, ranges(ds[j])):
                    lv = level[j] + 1
            level.append(lv)
        chains = collections.Counter()
        for d in ds:
            if d["shader"] == chain_shader:
                for b in d["buffers"]:
                    if b["written"]:
                        chains[b["base"]] += 1
        chain_shape = tuple(sorted(chains.values(), reverse=True))
        shape = (len(ds), max(level) + 1, chain_shape)
        shapes[shape] += 1
        examples.setdefault(shape, stretch)
    print("  count  dispatches  depth  cloth steps per character (written binding)")
    for (n, depth, chain_shape), count in shapes.most_common(12):
        print(f"  {count:5d}  {n:10d}  {depth:5d}  {list(chain_shape)}")

    print("3. ops inside stretches")
    ops = collections.defaultdict(collections.Counter)
    for kind, e in events:
        if kind != "op":
            continue
        c = ops[e["name"]]
        c["seen"] += 1
        if e["run_pending"]:
            c["absorbed" if e["absorbed"] else "ended a run"] += 1
            if e["morph_pending"] and not e["absorbed"]:
                c["ended (morph batch pending)"] += 1
    for name, c in sorted(ops.items(), key=lambda kv: -kv[1]["seen"]):
        print(f"  {name:28s} {c['seen']:7d} seen, {c['ended a run']:7d} ended a run "
              f"({c['ended (morph batch pending)']} with a morph batch pending), {c['absorbed']:7d} carried across")

    for shape, stretch in list(examples.items())[: args.stretches]:
        if shape[2] == ():
            continue
        print(f"4. example stretch {shape[0]} dispatches, depth {shape[1]}, cloth {list(shape[2])}:")
        line = []
        for kind, e in stretch:
            if kind == "dispatch":
                w = [b for b in e["buffers"] if b["written"]]
                line.append(f"{e['shader'][:4]}->{w[0]['base']:x}" if w else e["shader"][:4])
            else:
                flag = "" if not e["run_pending"] else ("~" if e["absorbed"] else "!")
                line.append(f"[{e['name'].replace('EventWrite ', '')}{flag}]")
        text = " ".join(line)
        print("   ", text[:1500] + (" ..." if len(text) > 1500 else ""))
        print("    ([op!] ended a pending grouping run, [op~] carried it across)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
