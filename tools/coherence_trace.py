"""Analyse a KYTY_COHERENCE_TRACE file (proof A, docs/cp-coherence.md).

The trace holds, for a window of frames, every 4 KiB page of CPU-written data the command processor handed
to the GPU (stream copies, uploads into cached buffers) with a hash of the whole page at that moment, plus
the guest submissions (admitted) and the CP's submission slices. This script models a GPU copy of guest
memory (a mirror) that receives the CPU's writes once per CP submission slice, as a write detector would
deliver them, and reports what that costs in pages and takes:

- per frame: pages handed to the GPU, page changes the mirror must receive (hash differs from the
  mirror's last copy), slices that need a take, changes inside one slice (the CPU rewrote a page while
  the CP translated the submission that reads it);
- the address layout of the pages (regions a detector would have to watch);
- pages by how often they change (every frame, sometimes, never).

Usage: py -3 -I tools/coherence_trace.py <trace.bin> [--replay <out.txt>]
The replay file feeds tools/writewatch_bench.cpp (replay mode): "R <base hex> <bytes hex>" per region,
then "T <frame> <page hex> ..." per take, in CP order. Hash changes are a lower bound of the pages a
detector reports: a write of the same bytes is a write too.
"""

import argparse
import collections
import statistics
import struct
import sys

RECORD = struct.Struct("<QQQIIII")
ADMIT, SLICE, STREAM, UPLOAD, TABLE = 1, 2, 3, 4, 5
DATA_KINDS = (STREAM, UPLOAD, TABLE)
PAGE = 0x1000
REGION_GAP = 1 << 20  # pages closer than this share a watched region


def load(path):
    with open(path, "rb") as f:
        data = f.read()
    if len(data) % RECORD.size:
        sys.exit(f"{path}: size {len(data)} is not a multiple of {RECORD.size}")
    return [RECORD.unpack_from(data, i) for i in range(0, len(data), RECORD.size)]


def med(values):
    return statistics.median(values) if values else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("trace")
    ap.add_argument("--replay", help="write the take list for writewatch_bench replay")
    ap.add_argument("--kinds", default="3,4,5",
                    help="data kinds to model: 3 stream copies, 4 uploads, 5 resource-table reads")
    ap.add_argument("--batch", action="store_true",
                    help="replay one take per batch: a take serves every submission admitted before it")
    ap.add_argument("--gap-mib", type=float, default=REGION_GAP / (1 << 20),
                    help="pages closer than this share one watched region (default 1)")
    args = ap.parse_args()

    kinds = {int(k) for k in args.kinds.split(",")}
    recs = load(args.trace)
    data = [r for r in recs if r[6] in DATA_KINDS and r[6] in kinds]
    admits = [r for r in recs if r[6] == ADMIT]
    slices = [r for r in recs if r[6] == SLICE]
    if not data:
        sys.exit("no data records")
    data.sort(key=lambda r: r[0])
    frames = sorted({r[4] for r in data})
    # Drop the first and last frame (partial).
    keep = set(frames[1:-1]) if len(frames) > 2 else set(frames)
    print(f"{len(recs)} records: {len(data)} data pages ({sum(r[6] == STREAM for r in data)} stream, "
          f"{sum(r[6] == UPLOAD for r in data)} upload, {sum(r[6] == TABLE for r in data)} table), "
          f"{len(admits)} admits, {len(slices)} slices; "
          f"frames {frames[0]}-{frames[-1]} ({len(keep)} kept)")

    unreadable = sum(1 for r in data if r[2] == 0)
    mirror = {}  # page -> hash of the mirror's copy
    per_frame = collections.defaultdict(lambda: {"handed": 0, "pages": set(), "changes": 0, "first": 0,
                                                 "takes": set(), "intra": 0, "bytes": 0, "slices": set()})
    change_frames = collections.defaultdict(set)  # page -> frames it changed in
    seen_frames = collections.defaultdict(set)  # page -> frames it was handed in
    takes = []  # (frame, seq, [pages]) in CP order
    slice_hash = {}  # (seq, page) -> hash first seen in this slice
    current = None
    for ns, page, h, seq, frame, nbytes, kind in data:
        st = per_frame[frame]
        st["handed"] += 1
        st["pages"].add(page)
        st["bytes"] += nbytes
        st["slices"].add(seq)
        seen_frames[page].add(frame)
        key = (seq, page)
        if key in slice_hash:
            if slice_hash[key] != h:
                st["intra"] += 1  # changed again inside the slice: a per-slice take misses it
                slice_hash[key] = h
            continue
        slice_hash[key] = h
        old = mirror.get(page)
        if old == h:
            continue
        mirror[page] = h
        if old is None:
            st["first"] += 1
        else:
            st["changes"] += 1
            change_frames[page].add(frame)
        st["takes"].add(seq)
        if current is None or current[1] != seq:
            current = (frame, seq, [])
            takes.append(current)
        current[2].append(page)

    rows = [per_frame[f] for f in sorted(keep)]
    print(f"pages unreadable at trace time (hash 0): {unreadable}")
    print("\nper frame (median / p95 / max over kept frames)")

    def line(name, values):
        v = sorted(values)
        p95 = v[min(len(v) - 1, int(len(v) * 0.95))] if v else 0
        print(f"  {name:44} {med(v):8.0f} {p95:8.0f} {max(v) if v else 0:8.0f}")

    line("page hand-overs (CP copies/uploads, by page)", [r["handed"] for r in rows])
    line("distinct pages handed", [len(r["pages"]) for r in rows])
    line("KiB handed (range bytes)", [r["bytes"] / 1024 for r in rows])
    line("CP slices with hand-overs", [len(r["slices"]) for r in rows])
    line("page changes the mirror must receive", [r["changes"] + r["first"] for r in rows])
    line("  of them first sightings", [r["first"] for r in rows])
    line("slices needing a take (>= 1 change)", [len(r["takes"]) for r in rows])
    line("rewrites inside one slice (per-slice take misses)", [r["intra"] for r in rows])
    # A take at a slice's start delivers every write made before it, so it also serves every
    # submission admitted before it: a later slice of such a submission needs no take of its own.
    admit_at = {r[3]: r[0] for r in admits}
    take_seqs = {seq for _, seq, _ in takes}
    last_take = -1
    covered_frames = collections.defaultdict(int)
    first_slice = {}
    for r in slices:
        first_slice.setdefault(r[3], r[0])
    take_frame = {q: f for f, q, _ in takes}
    batched = []  # (frame, [pages]) with each covered take's pages merged into the take serving it
    for frame, seq, plist in sorted(takes, key=lambda t: first_slice.get(t[1], 0)):
        start = first_slice.get(seq)
        if start is None or frame not in keep:
            continue
        if admit_at.get(seq, start) > last_take or not batched:
            covered_frames[frame] += 1
            last_take = start
            batched.append((frame, list(plist)))
        else:
            batched[-1][1].extend(plist)
    line("takes if a take serves all earlier admissions", [covered_frames.get(f, 0) for f in sorted(keep)])
    # A CP that starts every submission at once (no queue): takes are bounded by the game's own
    # admission bursts; admissions closer than the gap share a take.
    data_ns = [r[0] for r in data]
    data_frame = [r[4] for r in data]
    import bisect
    for gap_us in (50, 200, 1000):
        bursts = collections.defaultdict(int)
        prev = None
        for ns in sorted(r[0] for r in admits):
            if prev is None or ns - prev > gap_us * 1000:
                i = bisect.bisect_left(data_ns, ns)
                if i < len(data_ns):
                    bursts[data_frame[i]] += 1
            prev = ns
        line(f"admission bursts (gap > {gap_us} us): takes, no queue", [bursts.get(f, 0) for f in sorted(keep)])
    admit_ns = sorted(r[0] for r in admits)
    if len(admit_ns) > 1 and data:
        span_s = (data[-1][0] - data[0][0]) / 1e9
        print(f"  admitted submissions a frame (all queues): "
              f"{len(admits) / max(1, len(frames)):.1f} ({len(admits) / span_s:.0f}/s)")

    # Layout: regions of pages ever handed, merged when closer than REGION_GAP.
    pages = sorted(seen_frames)
    regions = []
    for p in pages:
        if regions and p - regions[-1][1] <= args.gap_mib * (1 << 20):
            regions[-1][1] = p + PAGE
        else:
            regions.append([p, p + PAGE])
    span = sum(e - b for b, e in regions)
    print(f"\nlayout: {len(pages)} distinct pages in {len(regions)} regions (gap <= 1 MiB), "
          f"span {span / (1 << 20):.1f} MiB")
    by_gib = collections.Counter(p >> 30 for p in pages)
    print("  by 1 GiB block: " + ", ".join(f"0x{b << 30:x}: {n}" for b, n in sorted(by_gib.items())))

    block_changes = collections.defaultdict(lambda: collections.Counter())
    for p, fs in change_frames.items():
        for f in fs & keep:
            block_changes[p >> 30][f] += 1
    print("  page changes a frame by 1 GiB block (median / max): " + ", ".join(
        f"0x{b << 30:x}: {med([c.get(f, 0) for f in keep]):.0f} / {max(c.values())}"
        for b, c in sorted(block_changes.items())))

    nk = len(keep)
    classes = collections.Counter()
    for p in pages:
        c = len(change_frames[p] & keep)
        s = len(seen_frames[p] & keep)
        if s == 0:
            continue
        if c >= 0.9 * nk:
            classes["changes every frame"] += 1
        elif c > 0:
            classes["changes sometimes"] += 1
        else:
            classes["never changes in the window"] += 1
    print("pages by change rate: " + ", ".join(f"{k} {v}" for k, v in classes.most_common()))

    if args.replay:
        with open(args.replay, "w", encoding="ascii") as f:
            for b, e in regions:
                f.write(f"R {b:x} {e - b:x}\n")
            if args.batch:
                for frame, plist in batched:
                    f.write(f"T {frame} " + " ".join(f"{p:x}" for p in sorted(set(plist))) + "\n")
                count = len(batched)
            else:
                for frame, seq, plist in takes:
                    if frame in keep:
                        f.write(f"T {frame} " + " ".join(f"{p:x}" for p in plist) + "\n")
                count = sum(1 for t in takes if t[0] in keep)
        print(f"\nreplay: {len(regions)} regions, {count} takes -> {args.replay}")


if __name__ == "__main__":
    main()
