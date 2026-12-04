"""Summarize one hybrid run's evidence folder (smoke or profile-hybrid.cmd session).

Usage: py -3 -I tools/run_summary.py <run-dir> [--from S] [--to S | --last S] [--blocks N]

Reads <run-dir>/stdout.log (FaultMap, CpGaps, CpSlow lines), stderr.log (FalseSharingVerify/Merge
lines) and <run-dir>/pace.csv. --from/--to are seconds of the pace log's clock (present_us / 1e6) and
cut the pace rows only. --last S keeps the final S seconds: pace rows, and the FaultMap and CpGaps
windows (every KYTY_FAULT_COST_LOG / 10 seconds) that fit inside them.
"""
import argparse
import os
import re
import statistics


def pct(values, q):
    if not values:
        return float("nan")
    values = sorted(values)
    return values[min(len(values) - 1, int(q * len(values)))]


def pace(run, t0, t1):
    path = os.path.join(run, "pace.csv")
    if not os.path.exists(path):
        print("no pace.csv")
        return
    rows = []
    with open(path, encoding="utf-8", errors="replace") as f:
        header = f.readline().strip().split(",")
        col = {name: i for i, name in enumerate(header)}
        for line in f:
            parts = line.strip().split(",")
            if len(parts) < len(header):
                continue
            try:
                rows.append((int(parts[col["present_us"]]), int(parts[col["vblank"]]),
                             int(parts[col["framesub_us"]])))
            except ValueError:
                continue
    sel = [r for r in rows if t0 <= r[0] / 1e6 <= t1]
    if len(sel) < 2:
        print(f"pace: {len(sel)} rows in window")
        return
    present = [(b[0] - a[0]) / 1000 for a, b in zip(sel, sel[1:])]
    game = [(b[2] - a[2]) / 1000 for a, b in zip(sel, sel[1:]) if a[2] > 0 and b[2] > 0]
    vb = [b[1] - a[1] for a, b in zip(sel, sel[1:])]
    span = (sel[-1][0] - sel[0][0]) / 1e6
    print(f"pace {sel[0][0] / 1e6:.1f}-{sel[-1][0] / 1e6:.1f} s: {len(present)} frames, "
          f"{len(present) / span:.1f} fps")
    print(f"  present ms median/p95/p99 {statistics.median(present):.2f} / {pct(present, .95):.2f} / "
          f"{pct(present, .99):.2f}")
    if game:
        over = lambda ms: 100.0 * sum(1 for g in game if g > ms) / len(game)
        print(f"  game frame ms median/p95/p99 {statistics.median(game):.2f} / {pct(game, .95):.2f} / "
              f"{pct(game, .99):.2f}; over 33.4 ms {over(33.4):.1f}%, over 50 {over(50):.1f}%, "
              f"over 67 {over(67):.1f}%")
    hist = [sum(1 for v in vb if v == k) for k in (1, 2, 3)] + [sum(1 for v in vb if v >= 4)]
    print(f"  vblanks per frame 1/2/3/4+: {hist[0]} / {hist[1]} / {hist[2]} / {hist[3]}")


def faults(run, top, last=None):
    path = os.path.join(run, "stdout.log")
    if not os.path.exists(path):
        return
    window = re.compile(r"^FaultMap ([0-9.]+) s, (\d+) frames")
    handler = re.compile(r"^FaultMap   host faults: ([0-9.]+) ms/frame in handler, ([0-9.]+) us/fault")
    block = re.compile(r"^FaultMap   block (0x[0-9a-f]+) .*?: ([0-9.]+) faults/frame.* ([0-9.]+) us/fault, "
                       r"last rip (\S+)")
    gaps = re.compile(r"^CpGaps ([0-9.]+)s: frames (\d+) wall ([0-9.]+) ms/frame")
    part = re.compile(r" (protect|idle|gpuwait\.drain) ([0-9.]+) \(")
    windows = []  # FaultMap windows: seconds, frames, handler ms/frame, {block: [faults, ms, rip]}
    cp = []       # CpGaps windows: seconds, frames, wall ms/frame, {part: ms/frame}
    cpslow = 0
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = window.match(line)
            if m:
                windows.append([float(m.group(1)), int(m.group(2)), 0.0, {}])
                continue
            m = handler.match(line)
            if m and windows:
                windows[-1][2] = float(m.group(1))
                continue
            m = block.match(line)
            if m and windows:
                count = float(m.group(2)) * windows[-1][1]
                windows[-1][3][m.group(1)] = [count, count * float(m.group(3)) / 1000, m.group(4)]
                continue
            m = gaps.match(line)
            if m:
                cp.append([float(m.group(1)), int(m.group(2)), float(m.group(3)),
                           {k: float(v) for k, v in part.findall(line)}])
                continue
            if line.startswith("CpSlow frame"):
                cpslow += 1

    def tail(items):
        # The windows inside the last `last` seconds (all of them without --last).
        if last is None:
            return items
        kept, total = [], 0.0
        for item in reversed(items):
            total += item[0]
            if total > last:
                break
            kept.append(item)
        return kept[::-1]

    sel = tail(windows)
    frames = sum(w[1] for w in sel)
    if frames:
        blocks = {}
        for w in sel:
            for addr, (count, ms, rip) in w[3].items():
                entry = blocks.setdefault(addr, [0.0, 0.0, rip])
                entry[0] += count
                entry[1] += ms
                entry[2] = rip
        handler_ms = sum(w[2] * w[1] for w in sel)
        print(f"faults: {frames} frames in {len(sel)} FaultMap windows ({sum(w[0] for w in sel):.0f} s), "
              f"handler {handler_ms / frames:.2f} ms/frame across game threads")
        ranked = sorted(blocks.items(), key=lambda kv: -kv[1][1])[:top]
        for addr, (count, ms, rip) in ranked:
            print(f"  {addr}: {count:7.0f} faults {ms:8.0f} ms total {ms / max(count, 1):6.2f} ms/fault "
                  f"{rip}")
    sel = tail(cp)
    frames = sum(w[1] for w in sel)
    if frames:
        avg = lambda key: sum(w[3].get(key, 0.0) * w[1] for w in sel) / frames
        wall = sum(w[2] * w[1] for w in sel) / frames
        print(f"command thread: {len(sel)} CpGaps windows, wall {wall:.2f} ms/frame, protect "
              f"{avg('protect'):.2f}, idle {avg('idle'):.2f}, gpuwait.drain {avg('gpuwait.drain'):.2f}")
    print(f"CpSlow lines (whole run): {cpslow}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("run")
    parser.add_argument("--from", dest="t0", type=float, default=0.0)
    parser.add_argument("--to", dest="t1", type=float, default=1e12)
    parser.add_argument("--blocks", type=int, default=8)
    # --last S: only the final S seconds (pace rows; FaultMap and CpGaps windows inside them), e.g.
    # the gameplay a GAMEPLAY_FOR=S smoke run (tools/hybrid_smoke.sh) ends with.
    parser.add_argument("--last", type=float, default=None)
    args = parser.parse_args()
    t0, t1 = args.t0, args.t1
    if args.last is not None:
        path = os.path.join(args.run, "pace.csv")
        end = 0.0
        if os.path.exists(path):
            with open(path, encoding="utf-8", errors="replace") as f:
                f.readline()
                for line in f:
                    try:
                        end = max(end, int(line.split(",", 1)[0]) / 1e6)
                    except ValueError:
                        pass
        t0, t1 = end - args.last, end
    pace(args.run, t0, t1)
    faults(args.run, args.blocks, args.last)
    err = os.path.join(args.run, "stderr.log")
    if os.path.exists(err):
        with open(err, encoding="utf-8", errors="replace") as f:
            lines = [l.rstrip() for l in f if "FalseSharingVerify" in l or "FalseSharingMerge" in l]
        conflicts = [l for l in lines if "FalseSharingVerify" in l]
        merged = [l for l in lines if "FalseSharingMerge" in l]
        # Verify conflicts: a CPU write the publication overwrote. Merge lines (=exact): kept instead.
        print(f"FalseSharingVerify conflicts logged: {len(conflicts)}; FalseSharingMerge kept runs "
              f"logged: {len(merged)} (first 32 only)")
        for line in (conflicts + merged)[:5]:
            print("  " + line)


if __name__ == "__main__":
    main()
