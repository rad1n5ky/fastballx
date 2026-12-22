#!/usr/bin/env python3
"""hold_sim.py <capture folder or op-memory.txt> [--rule now|meets] [--show N]

Replays the op trace of a capture (KYTY_OP_MEM_TRACE=1) through the rules of Kyty's dispatch hold
(KYTY_DISPATCH_HOLD, renderer/dispatchHold.h, dispatchGroup.cpp) and prints, per frame, the holds, their jobs and
dependent layers, and what ended them. An estimate: ranges are whole bindings (the runtime proves smaller written
spans), and a store that fills its binding is assumed for buffers a program only writes with one written buffer.

  --rule now    a program joins a hold once it ran twice in one run or belongs to a chain (the first version)
  --rule meets  while a hold is open a job joins when its memory meets the held jobs', whatever its count; a program
                whose freely joined jobs once ended a hold is recorded at once from then on, unless it meets
  --show N      print the first N clashes: the later work, the held program it met, the buffer
"""
import argparse
import collections
import importlib.util
import os
import sys

spec = importlib.util.spec_from_file_location("sim", os.path.join(os.path.dirname(os.path.abspath(__file__)), "op_reorder_sim.py"))
ops_of = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ops_of)

CHAIN = 8
ENDS = {"Flip", "DispatchIndirect"}


class Program:
    def __init__(self):
        self.last, self.chain, self.chained, self.ready = None, 0, False, False
        self.segment, self.seen = -1, 0
        self.snapshot, self.fresh, self.early = set(), set(), False


class Hold:
    def __init__(self, args):
        self.args, self.programs = args, collections.defaultdict(Program)
        self.clock = self.segment = 0
        self.shown = 0
        self.reset()

    def reset(self):
        self.jobs, self.open, self.crossed = [], False, False  # job: (layer, program, free, [(b, r, w, lo, hi, at)])
        self.names = {}  # (lo, hi) -> (private id, dirty)
        self.segment += 1

    def last(self, lo, hi, writes):
        """The last layer that writes guest [lo, hi) (or touches it, for a write), and that job's buffer."""
        best = (-1, None)
        for layer, name, free, ranges in self.jobs:
            for b, r, w, a, z, at in ranges:
                if at is None and (w or writes) and lo < z and a < hi and layer > best[0]:
                    best = (layer, (name, free, b, r, w))
        return best

    def last_private(self, at, writes):
        return max((layer for layer, _, _, ranges in self.jobs for x in ranges if x[5] == at and (x[2] or writes)), default=-1)

    def dirty(self, lo, hi):
        return any(d and lo < z and a < hi for (a, z), (_, d) in self.names.items())

    def meets(self, ranges):
        return any(self.dirty(lo, hi) or self.last(lo, hi, w)[0] >= 0 for _, r, w, lo, hi in ranges)

    def clash(self, ranges, what):
        for b, r, w, lo, hi in ranges:
            layer, who = self.last(lo, hi, w)
            if not self.dirty(lo, hi) and layer < 0:
                if w:
                    self.names = {k: v for k, v in self.names.items() if not (lo < k[1] and k[0] < hi)}
                continue
            for _, name, free, held in self.jobs:
                for hb, hr, hw, a, z, at in held:
                    if lo < z and a < hi and (hw or w):
                        if free:
                            self.programs[name].early = True
                        if w and not hw and self.last(lo, hi, False)[0] < 0 and not self.dirty(lo, hi):
                            self.programs[name].snapshot.add(hb)
            if self.shown < self.args.show:
                self.shown += 1
                print(f"  clash: {what} buffer {b} {'w' if w else 'r'} {lo:x}+{hi - lo} meets {who or 'private contents'}")
            self.end(what + (f" x {who[0][:6]}" if who else ""))
            return True
        return False

    def end(self, why):
        if self.open:
            layers = max((j[0] for j in self.jobs), default=-1) + 1
            self.holds.append((len(self.jobs), layers, self.crossed, why))
        self.reset()

    def job(self, name, ranges, free):
        program = self.programs[name]
        placed = []
        for b, r, w, lo, hi in ranges:
            at = self.names.get((lo, hi), (None, False))[0]
            if at is None and self.open and b in program.snapshot and not w and self.last(lo, hi, False)[0] < 0:
                at = object()
                self.names[(lo, hi)] = (at, False)
            placed.append([b, r, w, lo, hi, at])

        def met(p):
            return self.last(p[3], p[4], p[2])[0] if p[5] is None else self.last_private(p[5], p[2])
        written = [p for p in placed if p[2]]
        if self.open and len(written) == 1 and not written[0][1]:
            p = written[0]
            others = max((met(o) for o in placed if o is not p), default=-1)
            if (p[0] in program.fresh and p[5] is None) or met(p) > others:
                p[5] = object()
                self.names[(p[3], p[4])] = (p[5], True)
                program.fresh.add(p[0])
        for p in written:
            if p[5] is not None:
                self.names[(p[3], p[4])] = (p[5], True)
        self.jobs.append((max(map(met, placed), default=-1) + 1, name, free, [tuple(p) for p in placed]))

    def frame(self, ops):
        self.holds, self.serial = [], 0
        for name, payload, work in ops:
            ranges = [(i, True, r[1], r[2], r[3]) for i, r in enumerate(work[2]) if r[3] > r[2]] if work else []
            if name == "DispatchDirect" and work:
                self.dispatch(work[1][0], work[2])
                continue
            flush = name == "EventWrite" and payload[0] == 7 or name == "EventWrite" and payload[0] == 0
            self.clock += 1 if flush else 3
            if not self.open:
                if flush and self.jobs and any(self.programs[j[1]].chained for j in self.jobs):
                    self.open = True
                else:
                    self.reset()
                continue
            if flush:
                continue
            self.crossed = True
            if name in ENDS:
                self.end(name)
            elif work and work[0] != "C" and len(work[1]) > 1 and int(work[1][1], 16):
                self.end("draw")
            elif ranges:
                self.clash(ranges, name + (":" + work[1][0][:6] if work[1] else ""))
        self.end("frame")
        return self.holds

    def dispatch(self, name, raw):
        program = self.programs[name]
        images = any(r[0] == "i" for r in raw)
        # The trace does not say whether a written buffer is read too: assume a program with one written buffer
        # that no read binding repeats only writes it.
        ranges = [(i, not r[1], r[1], r[2], r[3]) for i, r in enumerate(raw) if r[3] > r[2]]
        what = "dispatch:" + name[:6]
        if images:
            if self.open:
                self.crossed = True
                self.clash(ranges, what)
            return
        if not program.chained and program.last != self.clock:
            program.chain = program.chain + 1 if program.last is not None and self.clock - program.last <= 2 else 1
            program.last, program.chained = self.clock, program.chain >= CHAIN
        meets = self.open and self.meets(ranges)
        if not program.ready:
            if program.segment != self.segment:
                program.segment, program.seen = self.segment, 0
            program.seen += 1
            if program.seen < 2 and not program.chained and not (self.args.rule == "meets" and meets):
                if self.open:
                    self.clash(ranges, what)
                return
            program.ready = True
        if self.args.rule == "meets" and self.open and program.early and not meets:
            return
        self.job(name, ranges, not meets)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("trace")
    parser.add_argument("--rule", choices=("now", "meets"), default="meets")
    parser.add_argument("--show", type=int, default=0)
    args = parser.parse_args()
    path = os.path.join(args.trace, "op-memory.txt") if os.path.isdir(args.trace) else args.trace
    hold = Hold(args)
    for i, ops in enumerate(ops_of.parse(path)):
        holds = hold.frame(ops)
        ends = collections.Counter(h[3] for h in holds)
        print(f"frame {i}: {len(ops)} ops, {len(holds)} holds, {sum(h[0] for h in holds)} jobs in {sum(h[1] for h in holds)}"
              f" layers, longest {max(holds, default=(0, 0))[:2]}; ends: " + ", ".join(f"{k} {v}" for k, v in ends.most_common(8)))
    print("early:", ", ".join(k[:6] for k, p in hold.programs.items() if p.early) or "-", " chained:",
          ", ".join(k[:6] for k, p in hold.programs.items() if p.chained) or "-")


if __name__ == "__main__":
    sys.exit(main())
