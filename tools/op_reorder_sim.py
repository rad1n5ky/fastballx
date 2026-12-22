#!/usr/bin/env python3
"""op_reorder_sim.py <capture folder or op-memory.txt> --defer HASH[,HASH...] [options]

Replays the op trace of a capture (KYTY_OP_MEM_TRACE=1; format: Kyty src/graphics/host_gpu/renderer/opMemTrace.h)
and asks: if the dispatches of these programs were held back and recorded later, together, how far could each
be held, what forces it out, and in how many dependent layers would they run?

A held dispatch must be recorded before any later work that reads or writes what it writes, or writes what it
reads. Holding is offline bookkeeping only: the guest ranges are whole bindings, so a clash here can be a false
one (two disjoint parts of one buffer), and a missing clash is real only for the memory the trace lists.

  --defer      programs to hold (hash prefixes)
  --rename A   guest addresses (hex, start of a buffer) whose readers are given a private copy: a later write
               of such a buffer no longer forces out a held reader (what the copy would have to do at run time)
  --rename-inputs  the same for every buffer that a held dispatch only reads
  --through    op names that end a hold whatever they touch (default: none; e.g. ReleaseMem,WaitRegMem)
  --show N     print the ops between held chains for the first N forced flushes
  --list       only list the programs of the trace with their dispatches a frame and ranges
"""
import argparse
import collections
import os
import sys


def parse(path):
    """frames -> [ops]; op = [name, payload words, work or None]; work = [kind, ids, [(cls, w, begin, end)]]"""
    frames, ops = [], None
    for line in open(path, encoding="ascii", errors="replace"):
        parts = line.split()
        if not parts:
            continue
        tag = parts[0]
        if tag == "F":
            ops = []
            frames.append(ops)
        elif ops is None:
            continue
        elif tag == "O":
            ops.append([parts[1], [int(x, 16) for x in parts[2:]], None])
        elif tag in "CIG" and ops:
            ops[-1][2] = [tag, parts[1:], []]
        elif tag == "R" and ops and ops[-1][2] is not None and len(parts) == 4:
            begin, size = int(parts[2], 16), int(parts[3])
            ops[-1][2][2].append((parts[1][0], parts[1][1] == "w", begin, begin + size))
    return frames


def clash(a, b):
    """The first pair of ranges of works a (held, earlier) and b (later) that orders them."""
    for x in a:
        for y in b:
            if (x[1] or y[1]) and x[2] < y[3] and y[2] < x[3]:
                return x, y
    return None


def kind_of(held, later):
    return {(True, False): "reads its output", (True, True): "overwrites its output",
            (False, True): "overwrites its input"}[(held[1], later[1])]


def name_of(op):
    name, words, work = op
    if work is None:
        return f"{name} event {words[2]:#x}" if name == "EventWrite" and len(words) > 2 else name
    if work[0] == "G":
        return f"draw vs:{work[1][0][:8]} ps:{work[1][1][:8]}"
    return f"cs:{work[1][0][:8]}"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("trace")
    parser.add_argument("--defer", default="")
    parser.add_argument("--rename", default="")
    parser.add_argument("--rename-inputs", action="store_true")
    parser.add_argument("--through", default="")
    parser.add_argument("--show", type=int, default=0)
    parser.add_argument("--list", action="store_true")
    args = parser.parse_args()
    path = os.path.join(args.trace, "op-memory.txt") if os.path.isdir(args.trace) else args.trace
    frames = parse(path)
    # The last frame of each traced run is cut when the capture ends inside it.
    frames = [f for f in frames if f and any(op[0] == "Flip" for op in f)]
    if not frames:
        sys.exit("no whole frame in the trace")
    print(f"{len(frames)} frames, {sum(map(len, frames)) / len(frames):.0f} ops a frame")

    if args.list:
        count, sample = collections.Counter(), {}
        for frame in frames:
            for op in frame:
                if op[2] is not None and op[2][0] in "CI":
                    count[op[2][1][0]] += 1
                    sample[op[2][1][0]] = op[2]
        for shader, n in count.most_common():
            work = sample[shader]
            ranges = " ".join(f"{c}{'w' if w else 'r'}:{b:x}+{e - b}" for c, w, b, e in work[2])
            print(f"{n / len(frames):7.1f} a frame  {shader}  {' '.join(work[1][1:])}  {ranges[:220]}")
        return

    prefixes = tuple(p for p in args.defer.lower().split(",") if p)
    renamed = {int(a, 16) for a in args.rename.split(",") if a}
    stops = {s for s in args.through.split(",") if s}
    if not prefixes:
        sys.exit("--defer names no program")

    causes, layers_all, held_all, flushes = collections.Counter(), 0, 0, 0
    sizes = collections.Counter()
    shown = 0
    for frame in frames:
        held = []  # [ranges, layer, position]
        for at, op in enumerate(frame):
            work = op[2]
            if work is not None and work[0] == "C" and work[1][0].startswith(prefixes):
                ranges = work[2]
                layer = 1 + max((h[1] for h in held if clash(h[0], ranges)), default=0)
                if args.rename_inputs or renamed:
                    layer = 1 + max((h[1] for h in held
                                     if clash([r for r in h[0] if r[1] or not (args.rename_inputs or r[2] in renamed)],
                                              ranges)), default=0)
                held.append([ranges, layer, at])
                held_all += 1
                continue
            if not held:
                continue
            why = None
            if op[0] in stops:
                why = f"{op[0]} (set to end holds)"
            elif work is not None:
                for h in held:
                    kept = [r for r in h[0] if r[1] or not (args.rename_inputs or r[2] in renamed)]
                    met = clash(kept, work[2])
                    if met:
                        why = f"{name_of(op)} {met[1][0]}{'w' if met[1][1] else 'r'} {kind_of(*met)}"
                        break
            if why is None:
                continue
            causes[why] += 1
            top = max(h[1] for h in held)
            layers_all += top
            sizes[(len(held), top)] += 1
            flushes += 1
            if shown < args.show:
                shown += 1
                print(f"-- {len(held)} held in {top} layers, out at op {at}: {why}; ops since the first:")
                run = collections.Counter(name_of(o) for o in frame[held[0][2]:at + 1])
                print("   " + ", ".join(f"{n} x{c}" for n, c in run.most_common(24)))
            held = []
        if held:
            top = max(h[1] for h in held)
            layers_all += top
            sizes[(len(held), top)] += 1
            flushes += 1
            causes["end of the frame"] += 1
    n = len(frames)
    print(f"held dispatches {held_all / n:.1f} a frame -> {layers_all / n:.1f} dependent layers a frame, "
          f"{flushes / n:.1f} flushes")
    print("why a hold ended (a frame):")
    for why, c in causes.most_common(20):
        print(f"  {c / n:6.2f}  {why}")
    print("holds by (dispatches, layers):", ", ".join(f"{k[0]}/{k[1]} x{c}" for k, c in sizes.most_common(12)))


if __name__ == "__main__":
    main()
