"""Gate 1 of docs/command-processor-rework.md: schedule a KYTY_RUN_TRACE on N recorders.

Usage: py -3 -I tools/run_trace_schedule.py <capture folder> [--min-run 64] [--overhead-us 10]
                                            [--recorders 6] [--skip-s 0]

Reads <capture>/run-trace.bin (16-byte records, Kyty drawPrep/runStats.h TraceRecord) and
run-trace-names.txt. Frames end at the hard op "Flip". For each frame, the GPU thread's ops are
replayed in order:
- Runs: the ops between two ordering points. "hard" cuts only at hard points (the CP itself writes
  memory, waits or decides control flow: what the rework's recorders cannot cross); "soft" also cuts
  at GPU-timeline events (partial flushes, RELEASE_MEM, ...), as Regaliant's par.rs does.
- A run of at least --min-run ops is split by op count into one chunk per recorder. The main CP
  records chunk 0; each worker records its chunk from the run's start (plus --overhead-us) until its
  first op with a stop event, and the main CP, once it reaches that chunk, records the rest itself
  (plus --overhead-us to collect each chunk). Shorter runs and the ordering points stay on the main CP.
- Stop sets: "strict" = image find / create / upload, layout change, pipeline create, buffer create;
  "images" = image create / upload and pipeline create only (image lookups and transitions made
  worker-safe). Buffer events (memo misses, stream copies, syncs, written bindings) never stop a
  chunk: the mirror makes them private.
Per frame: wall = flip to flip on the GPU thread; ops = the ops' time; other = wall - ops (kept
serial: sequencer hand-offs, submissions, waits). Predicted wall = wall - (ops' time saved). Factor
0.7: work ops at 70 % of today's cost (the mirror's cheaper bindings), a guess to bracket.
Median and p95 over frames, in ms.

--weave replays the weave of DevList1454's KytyPS5 fork instead (weave_frame): workers make parcels ahead of the
CP, a stop is a hole the CP fills without losing the rest, and the CP pays a splice per op. See
docs/parallel-commit.md, "The weave model".
"""

import argparse
import pathlib
import statistics
import struct
import sys

EVENTS = ["memo miss", "stream copy", "buffer sync", "written", "buffer create", "image find",
          "image create", "image upload", "layout change", "pipeline create", "direct window", "submit",
          "gpu wait", "defer", "written epoch"]
BIT = {name: 1 << i for i, name in enumerate(EVENTS)}
STOPS = {
    "strict": BIT["image find"] | BIT["image create"] | BIT["image upload"] | BIT["layout change"]
              | BIT["pipeline create"] | BIT["buffer create"],
    "images": BIT["image create"] | BIT["image upload"] | BIT["pipeline create"],
}
# Without the mirror: today's buffer cache, with memo lookups and stream copies made per recorder (the
# relaxed tracker queries are lock-free, each recorder gets its own stream ring); buffer syncs (uploads that
# change shared tracker state) and written bindings stop the chunk too.
STOPS["nomirror"] = STOPS["strict"] | BIT["buffer sync"] | BIT["written"]
STOPS["nomirror-images"] = STOPS["images"] | BIT["buffer sync"] | BIT["written"] | BIT["buffer create"]
# Stage 5 census (traces from 2026-12-11 on): a commit worker with its own fragment also stops at a recorder
# drain for a native handle, a submission and a CPU wait inside the op. "worker-strict" adds deferred
# operations and written-epoch hits (GPU-write marks), which a chunk could otherwise log for the splice.
STOPS["worker"] = STOPS["nomirror"] | BIT["direct window"] | BIT["submit"] | BIT["gpu wait"]
STOPS["worker-strict"] = STOPS["worker"] | BIT["defer"] | BIT["written epoch"]
# The ceiling: no op stops a chunk (only the run structure and the chunk overhead limit the gain).
STOPS["none"] = 0


def stop_mask(spec):
    """A stop set by name, optionally minus events: "worker~buffer sync~image find"."""
    base, *removed = spec.split("~")
    mask = STOPS[base]
    for name in removed:
        mask &= ~BIT[name]
    return mask
DRAW, DISPATCH, SOFT, HARD, IGNORE = range(5)
# --draws-only: every dispatch stops a chunk (commit workers for draws only).
DRAWS_ONLY = False


def read_trace(folder):
    names = {}
    for line in (folder / "run-trace-names.txt").read_text(encoding="utf-8").splitlines():
        if line.strip():
            i, _, n = line.partition(" ")
            names[int(i)] = n
    data = (folder / "run-trace.bin").read_bytes()
    count = len(data) // 16
    records = list(struct.iter_unpack("<QIHBB", data[:count * 16]))
    return records, names


def split_frames(records, names, skip_ns):
    flip = next((i for i, n in names.items() if n == "Flip"), None)
    frames, current = [], []
    for r in records:
        current.append(r)
        if r[3] == HARD and r[4] == flip:
            frames.append(current)
            current = []
    # (wall, records): wall from the previous frame's flip to this one's end. The first frame
    # starts mid-frame; drop it and frames before --skip-s.
    out = []
    for prev, f in zip(frames, frames[1:]):
        if f[0][0] >= skip_ns:
            out.append((f[-1][0] + f[-1][1] - (prev[-1][0] + prev[-1][1]), f))
    return out


def schedule_run(durs, stops, recorders, min_run, overhead):
    """Wall time of one run on `recorders` recorders (ns)."""
    total = sum(durs)
    n = len(durs)
    if recorders <= 1 or n < min_run:
        return total, 0, 0
    k = min(recorders, n)
    bounds = [n * j // k for j in range(k + 1)]
    t = sum(durs[bounds[0]:bounds[1]])
    stopped = 0
    for j in range(1, k):
        lo, hi = bounds[j], bounds[j + 1]
        par = 0
        rest = 0
        for i in range(lo, hi):
            if stops[i]:
                rest = sum(durs[i:hi])
                stopped += 1
                break
            par += durs[i]
        t = max(t, overhead + par) + overhead + rest
    return t, k - 1, stopped


def schedule_run_ro(durs, stops, recorders, min_run, overhead):
    """--ro: read-only parallel phases. Every chunk, the CP's included, commits in worker mode up to its first
    stop, so no thread changes shared state while others read it. Then the CP commits the first remaining op
    (a stop) alone, and the remaining ops (the chunks' tails, in order) are scheduled the same way again."""
    t = 0
    chunks = stopped = 0
    while durs:
        n = len(durs)
        if recorders <= 1 or n < min_run:
            return t + sum(durs), chunks, stopped
        k = min(recorders, n)
        bounds = [n * j // k for j in range(k + 1)]
        longest = 0
        rest_d, rest_s = [], []
        for j in range(k):
            lo, hi = bounds[j], bounds[j + 1]
            par = 0
            for i in range(lo, hi):
                if stops[i]:
                    rest_d += durs[i:hi]
                    rest_s += stops[i:hi]
                    if j > 0:
                        stopped += 1
                    break
                par += durs[i]
            longest = max(longest, par)
        chunks += k - 1
        t += longest + overhead * 2
        if not rest_d:
            break
        # The first remaining op is a stop: the CP commits it alone.
        t += rest_d[0]
        durs, stops = rest_d[1:], rest_s[1:]
    return t, chunks, stopped


def schedule_run_cut(durs, stops, recorders, min_run, overhead):
    """--ro cut: as schedule_run_ro, but the first stop of a phase ends it for every chunk: the chunks after the
    stopped one are dropped (their commits saw the state before the stop op changed it), the CP commits the stop
    op alone, and the rest of the run, from the op after it, is scheduled again. Needs no splice validation."""
    t = 0
    chunks = stopped = 0
    while durs:
        n = len(durs)
        if recorders <= 1 or n < min_run:
            return t + sum(durs), chunks, stopped
        k = min(recorders, n)
        bounds = [n * j // k for j in range(k + 1)]
        first = next((i for i in range(n) if stops[i]), n)
        longest = 0
        for j in range(k):
            lo, hi = bounds[j], bounds[j + 1]
            if lo > first:
                break
            longest = max(longest, sum(durs[lo:min(hi, first)]))
        chunks += k - 1
        t += longest + overhead * 2
        if first == n:
            break
        stopped += 1
        t += durs[first]
        durs, stops = durs[first + 1:], stops[first + 1:]
    return t, chunks, stopped


def analyse(frames, split, stop_mask, recorders, min_run, overhead, factor, ro=False):
    out = []
    chunks = stops_hit = 0
    long_ops_ns = all_ops_ns = 0
    for wall, frame in frames:
        ops_ns = 0
        new_ops_ns = 0
        run_d, run_s = [], []

        def close():
            nonlocal new_ops_ns, chunks, stops_hit, long_ops_ns
            if run_d:
                scheduler = {False: schedule_run, "ro": schedule_run_ro, "cut": schedule_run_cut}[ro]
                t, c, s = scheduler(run_d, run_s, recorders, min_run, overhead)
                new_ops_ns += t
                chunks += c
                stops_hit += s
                if len(run_d) >= min_run:
                    long_ops_ns += sum(run_d)
                run_d.clear()
                run_s.clear()

        for start, dur, events, kind, name in frame:
            d = dur * factor if kind in (DRAW, DISPATCH) else dur
            ops_ns += dur
            cut = kind == HARD or (split == "soft" and kind == SOFT)
            if cut:
                close()
                new_ops_ns += d
            elif DRAWS_ONLY and kind == DISPATCH:
                # Known in advance (the op's kind): ends the run like an ordering point.
                close()
                new_ops_ns += d
            else:
                run_d.append(d)
                run_s.append(events & stop_mask != 0)
        close()
        all_ops_ns += ops_ns
        out.append((wall, ops_ns, wall - ops_ns + new_ops_ns))
    return out, chunks, stops_hit, long_ops_ns / max(all_ops_ns, 1)


def weave_frame(wall, frame, split, mask, p):
    """--weave: the weave of DevList1454's KytyPS5 fork (docs/WEAVE.md there), replayed on one frame.

    The frame's runs (ops between two cut points) are split into parcels of up to p.calls ops. Parcels of at
    least p.min_parcel ops go to p.workers workers in order (each to the first free worker), all of them
    available at the frame's start (avail "flip": the frame's submissions are queued while the CP is the
    limit) or at the first op's offset in today's frame (avail "trace": no earlier than today's CP reached it;
    a pessimistic bound). A worker makes each op at worker_factor x its CP cost today and skips a stop op
    (a hole). The CP walks the frame in order: an op outside a parcel at its cost; at a parcel, if the
    worker is not done within p.late_us it makes the whole parcel itself (refused late, the worker's work
    lost), else it waits for it, pays p.open_us, then per op p.splice_us, or for a hole hole_cost x the op's
    cost plus p.strand_us at the next spliced op (the register compare after a hole). p.dispatch: "worker"
    dispatches are made and spliced like draws; "hole" the CP makes them at today's cost inside the parcel;
    "cut" the CP makes them and each ends the parcel. The rest of today's frame (wall - ops: sequencer
    hand-offs, submissions, waits) stays serial, added at the end. Workers start each frame free.
    Returns (new wall, CP ops time, worker CPU time, parcels, late parcels, holes), ns."""
    frame_end = frame[-1][0] + frame[-1][1]
    frame_start = frame_end - wall
    ops_ns = 0
    items = []  # ("op", dur) or ("parcel", [(dur, stop)], first op's offset in today's frame)
    run = []

    def close():
        for lo in range(0, len(run), p.calls):
            part = run[lo:lo + p.calls]
            if len(part) >= p.min_parcel:
                items.append(("parcel", part, part[0][2]))
            else:
                items.extend(("op", d, 0, False) for d, _, _ in part)
        run.clear()

    # avail "seq" / "seqsoft": the sequencer parses no further than the next hard op (a lockstep wait or
    # a CP write) until the CP has executed it; "seqsoft" also at soft points (the sync epoch moves there,
    # so a parcel made before one is refused today). A segment's parcels become available when the CP
    # has executed the op that starts it. "seqwait": only the sequencer's lockstep ops (WaitRegMem,
    # LockstepRead, Flip) start a segment; the parse goes on past a CP write.
    seq_kinds = {"seq": (HARD,), "seqsoft": (HARD, SOFT), "seqwait": (HARD,)}.get(p.avail, ())

    def segment_start(kind, name):
        if kind not in seq_kinds:
            return False
        return p.avail != "seqwait" or p.names.get(name, "") in ("WaitRegMem", "LockstepRead", "Flip")

    for start, dur, events, kind, name in frame:
        ops_ns += dur
        cut = kind == HARD or (split == "soft" and kind == SOFT) or kind in seq_kinds
        if cut or (kind == DISPATCH and p.dispatch == "cut"):
            close()
            items.append(("op", dur, 0, segment_start(kind, name)))
        elif kind == DISPATCH and p.dispatch == "hole":
            # Made by the CP at today's cost inside the parcel (a hole that cuts nothing: dispatches already
            # cost ~1 us each on the CP with dispatch grouping, about a splice).
            run.append((dur, None, start - frame_start))
        else:
            run.append((dur, events & mask != 0, start - frame_start))
    close()

    free = [0.0] * p.workers
    finish = {}
    worker_ns = 0.0

    def assign(i, avail):
        nonlocal worker_ns
        w = min(range(p.workers), key=free.__getitem__)
        cost = p.overhead_ns + sum(d * p.worker_factor for d, stop, _ in items[i][1] if stop is False)
        free[w] = max(free[w], avail) + cost
        worker_ns += cost
        finish[i] = free[w]

    def assign_segment(first, avail):
        for i in range(first, len(items)):
            if items[i][0] == "op" and items[i][3]:
                break
            if items[i][0] == "parcel":
                assign(i, avail)

    if seq_kinds:
        assign_segment(0, 0.0)
    else:
        for i, item in enumerate(items):
            if item[0] == "parcel":
                assign(i, 0.0 if p.avail == "flip" else item[2])

    t = 0.0
    parcels = late = holes = 0
    for i, item in enumerate(items):
        if item[0] == "op":
            t += item[1]
            if item[3]:
                assign_segment(i + 1, t)
            continue
        fin = finish[i]
        parcels += 1
        if fin > t + p.late_ns:
            late += 1
            t += sum(d for d, _, _ in item[1])
            continue
        t = max(t, fin) + p.open_ns
        after_hole = False
        for d, stop, _ in item[1]:
            if stop is None:
                t += d
            elif stop:
                holes += 1
                t += d * p.hole_cost
                after_hole = True
            else:
                t += p.splice_ns + (p.strand_ns if after_hole else 0.0)
                after_hole = False
    return t + (wall - ops_ns), t, worker_ns, parcels, late, holes


def weave_report(frames, args):
    class P:
        pass
    for split in args.splits.split(","):
        for stop in args.stops.split(","):
            mask = stop_mask(stop)
            print(f"\n== weave: runs cut at {split} points, holes at stops: {stop}, {args.weave_calls} calls a parcel, "
                  f"min {args.weave_min} ops, avail {args.weave_avail}, dispatches {args.weave_dispatch}, "
                  f"open {args.overhead_us:.0f} us, "
                  f"late {args.weave_late_us:.0f} us, strand {args.weave_strand_us:.1f} us")
            print("workers  wfactor  splice us  hole  wall med   p95  CP ops med  worker CPU ms/f  parcels/f  late %  holes/f")
            for workers in range(1, args.recorders + 1):
                for wf in (float(x) for x in args.weave_worker_factor.split(",")):
                    for splice in (float(x) for x in args.weave_splice_us.split(",")):
                        for hole in (float(x) for x in args.weave_hole_cost.split(",")):
                            p = P()
                            p.workers, p.worker_factor, p.hole_cost = workers, wf, hole
                            p.calls, p.min_parcel, p.avail = args.weave_calls, args.weave_min, args.weave_avail
                            p.names = args.names
                            p.dispatch = args.weave_dispatch
                            p.overhead_ns = p.open_ns = args.overhead_us * 1000
                            p.late_ns = args.weave_late_us * 1000
                            p.splice_ns = splice * 1000
                            p.strand_ns = args.weave_strand_us * 1000
                            res = [weave_frame(wall, f, split, mask, p) for wall, f in frames]
                            n = len(res)
                            print(f"{workers:7d}  {wf:7.1f}  {splice:9.1f}  {hole:4.1f}  "
                                  f"{ms([r[0] for r in res], 50):8.2f} {ms([r[0] for r in res], 95):5.2f}  "
                                  f"{ms([r[1] for r in res], 50):10.2f}  {ms([r[2] for r in res], 50):15.2f}  "
                                  f"{sum(r[3] for r in res) / n:9.1f}  "
                                  f"{100.0 * sum(r[4] for r in res) / max(sum(r[3] for r in res), 1):6.1f}  "
                                  f"{sum(r[5] for r in res) / n:7.1f}")


def ms(values, q):
    values = sorted(values)
    if q == 50:
        return statistics.median(values) / 1e6
    return values[min(len(values) - 1, int(len(values) * q / 100))] / 1e6


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("capture")
    parser.add_argument("--min-run", type=int, default=64)
    parser.add_argument("--overhead-us", type=float, default=10.0)
    parser.add_argument("--recorders", type=int, default=6)
    parser.add_argument("--skip-s", type=float, default=0.0)
    # Frames analysed: every k-th, at most this many (the replay is pure Python).
    parser.add_argument("--max-frames", type=int, default=400)
    parser.add_argument("--stops", default="strict,images",
                        help="comma-separated stop sets; \"set~event~event\" removes events from a set")
    parser.add_argument("--splits", default="hard,soft", help="comma-separated: hard, soft")
    parser.add_argument("--ro", nargs="?", const="ro", default=False, choices=["ro", "cut"],
                        help="read-only parallel phases (schedule_run_ro; \"cut\": schedule_run_cut) instead of "
                             "the CP committing chunk 0 with its stops while the workers run")
    parser.add_argument("--draws-only", action="store_true", help="every dispatch stops a chunk")
    parser.add_argument("--weave", action="store_true",
                        help="replay the weave model instead (weave_frame); --recorders is the most workers, "
                             "--overhead-us a parcel's open (CP) and setup (worker) cost")
    parser.add_argument("--weave-dispatch", default="worker", choices=["worker", "hole", "cut"],
                        help="dispatches made by the workers, by the CP inside the parcel, or by the CP "
                             "ending the parcel")
    parser.add_argument("--weave-calls", type=int, default=128, help="ops a parcel at most (KYTY_WEAVE_CALLS)")
    parser.add_argument("--weave-min", type=int, default=8, help="smaller parcels are made by the CP")
    parser.add_argument("--weave-avail", default="flip", choices=["flip", "trace", "seq", "seqsoft", "seqwait"])
    parser.add_argument("--weave-late-us", type=float, default=20.0,
                        help="a parcel whose worker is not done within this is made by the CP")
    parser.add_argument("--weave-strand-us", type=float, default=2.0)
    parser.add_argument("--weave-worker-factor", default="1.0,2.0",
                        help="a worker's op cost over today's CP cost (2.0: commit phases' ShadowTiming)")
    parser.add_argument("--weave-splice-us", default="0.5,1.5", help="the CP's cost a spliced op")
    parser.add_argument("--weave-hole-cost", default="1.0",
                        help="the CP's cost of a hole over the op's cost today (below 1: a need, not a hole)")
    args = parser.parse_args()
    global DRAWS_ONLY
    DRAWS_ONLY = args.draws_only
    folder = pathlib.Path(args.capture)
    records, names = read_trace(folder)
    frames = split_frames(records, names, int(args.skip_s * 1e9))
    if len(frames) > args.max_frames:
        step = len(frames) // args.max_frames + 1
        frames = frames[::step]
    if len(frames) < 10:
        sys.exit(f"only {len(frames)} frames in the trace")
    print(f"{len(records)} records, {len(frames)} frames")

    # What the trace holds, per frame.
    kinds = [0] * 5
    kind_ns = [0] * 5
    ev_ops = [0] * len(EVENTS)
    work_ops = 0
    for _, f in frames:
        for _, dur, events, kind, _ in f:
            kinds[kind] += 1
            kind_ns[kind] += dur
            if kind in (DRAW, DISPATCH):
                work_ops += 1
                for i in range(len(EVENTS)):
                    if events >> i & 1:
                        ev_ops[i] += 1
    n = len(frames)
    walls = [wall for wall, _ in frames]
    print(f"per frame: {kinds[0] / n:.0f} draws {kind_ns[0] / n / 1e6:.2f} ms, {kinds[1] / n:.0f} dispatches "
          f"{kind_ns[1] / n / 1e6:.2f} ms, {kinds[2] / n:.0f} soft points {kind_ns[2] / n / 1e6:.2f} ms, "
          f"{kinds[3] / n:.0f} hard points {kind_ns[3] / n / 1e6:.2f} ms, {kinds[4] / n:.0f} other "
          f"{kind_ns[4] / n / 1e6:.2f} ms; GPU-thread wall median {ms(walls, 50):.2f} ms")
    print("work ops with the event: " + ", ".join(f"{EVENTS[i]} {100.0 * ev_ops[i] / max(work_ops, 1):.1f}%"
                                                for i in range(len(EVENTS)) if ev_ops[i]))

    if args.weave:
        args.names = names
        weave_report(frames, args)
        return 0

    for split in args.splits.split(","):
        for stop in args.stops.split(","):
            print(f"\n== runs cut at {split} points, stops: {stop}, min run {args.min_run}, "
                  f"overhead {args.overhead_us:.0f} us")
            print("recorders  factor  ops ms (med)  wall ms med   p95   chunks/f  stopped")
            for factor in (1.0, 0.7):
                for r in range(1, args.recorders + 1):
                    res, chunks, stopped, long_share = analyse(frames, split, stop_mask(stop), r, args.min_run,
                                                               args.overhead_us * 1000, factor, args.ro)
                    new_ops = [w - (wall - ops) for wall, ops, w in res]
                    print(f"{r:9d}  {factor:6.1f}  {ms(new_ops, 50):12.2f}  {ms([x[2] for x in res], 50):11.2f} "
                          f"{ms([x[2] for x in res], 95):5.2f}  {chunks / len(res):8.1f}  "
                          f"{100.0 * stopped / max(chunks, 1):6.1f}%")
            print(f"op time in runs of {args.min_run}+ ops: {100.0 * long_share:.1f}%")


if __name__ == "__main__":
    sys.exit(main())
