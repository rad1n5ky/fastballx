"""Same-process A/B of Kyty live switches (common/liveSwitch.h, KYTY_LIVE_FILE).

The game must run with KYTY_LIVE_FILE=<file>. `run` rewrites that file every --period seconds, cycling
through the states given with --state (each a comma-separated list of KEY=VALUE; a KEY= with no value
means unset, the switch's default); Kyty applies each change at the next guest flip and logs a
"Live: seq N applied at CP flip F (t_ms .., t_us T, cp_busy_us B) gpu [busy_us G, ...]: ..." line.
`report` reads those lines from the game's stdout log and gives, per slot between two applications,
the frames, the wall time per frame, the command processor's busy time per frame and the GPU's busy
time per frame, then the median of the slots of each state.

  py -3 -I tools/live_ab.py run --file C:/fbx/run-hybrid/live.txt \
      --state KYTY_DISPATCH_GROUP_PAUSE=1,KYTY_DISPATCH_GROUP_ACROSS_FLUSH=1 \
      --state KYTY_DISPATCH_GROUP_PAUSE=0,KYTY_DISPATCH_GROUP_ACROSS_FLUSH=0 \
      --state KYTY_DISPATCH_GROUP_PAUSE=0,KYTY_DISPATCH_GROUP_ACROSS_FLUSH=1 \
      --period 10 --duration 180 [--wait-log C:/fbx/run-hybrid/logs/stdout.log --wait-text Gameplay_ready]
  py -3 -I tools/live_ab.py report C:/fbx/run-hybrid/logs/stdout.log \
      --keys KYTY_DISPATCH_GROUP_PAUSE,KYTY_DISPATCH_GROUP_ACROSS_FLUSH

Each slot's numbers are its means; the frame or two the command processor began under the old state
are a small share of a 10 s slot. Slots under --min-frames (default 30) frames are left out. Every
state lists the same keys, so each application line names exactly the keys that changed.
"""

import argparse
import csv
import os
import re
import statistics
import sys
import time

LIVE = re.compile(
    r"Live: seq (\S+) applied at CP flip (\d+) \(t_ms \d+, t_us (\d+), cp_busy_us (\d+)\)"
    r"(?: gpu \[busy_us (\d+), idle_us (\d+), starved_us (\d+), cmdbufs (\d+)\])?: (.*)$"
)
CHANGE = re.compile(r"([A-Z0-9_]+)=(\S*) \((-?\d+) -> (-?\d+)\)")


def parse_state(text):
    pairs = []
    for item in text.split(","):
        key, _, value = item.partition("=")
        pairs.append((key.strip(), value.strip()))
    return pairs


def write_state(path, seq, pairs):
    text = f"KYTY_LIVE_SEQ={seq}\n" + "".join(f"{k}={v}\n" for k, v in pairs)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="ascii") as f:
        f.write(text)
    os.replace(tmp, path)


def cmd_run(args):
    states = [parse_state(s) for s in args.state]
    if args.wait_log:
        print(f"waiting for '{args.wait_text}' in {args.wait_log}", flush=True)
        while True:
            try:
                with open(args.wait_log, "r", encoding="utf-8", errors="replace") as f:
                    if args.wait_text in f.read():
                        break
            except OSError:
                pass
            time.sleep(1.0)
    end = time.monotonic() + args.duration
    seq = int(time.time())
    index = 0
    while time.monotonic() < end:
        pairs = states[index % len(states)]
        write_state(args.file, seq, pairs)
        print(f"seq {seq}: " + ", ".join(f"{k}={v}" for k, v in pairs), flush=True)
        seq += 1
        index += 1
        time.sleep(args.period)
    # Leave the last state given (the one under test), as after a normal start.
    write_state(args.file, seq, states[-1])
    print(f"seq {seq}: back to the last state (end)", flush=True)


def report_pace(path, rows, min_frames):
    # The process-wide pace log starts at launch. Its rows are presents in flip order.
    # F12 captures start mid-run and cannot be indexed by the absolute CP flip.
    with open(path, newline="", encoding="utf-8") as f:
        presents = [int(r["present_us"]) for r in csv.DictReader(f) if None not in r.values()]
    samples = {}
    for start, end in zip(rows[1:-2], rows[2:-1]):
        first, last, state = start[0], end[0], start[-1]
        if "?" in state or last - first < max(min_frames, 9) or last > len(presents):
            continue
        samples.setdefault(state, []).extend((presents[i] - presents[i - 1]) / 1000
                                             for i in range(first + 4, last - 4))
    print("\nPresent intervals excluding first and last slots and four flips at each edge")
    for state, values in samples.items():
        p95 = sorted(values)[int(0.95 * len(values))]
        print(f"{state}: {len(values)} frames, median {statistics.median(values):.3f} ms, p95 {p95:.3f} ms")
    if len(samples) < 2:
        print("Insufficient complete pace data for a comparison.", file=sys.stderr)
        return 1
    return 0


def cmd_report(args):
    keys = [k.strip() for k in args.keys.split(",")]
    values = {}  # key -> current numeric value (the "(a -> b)" of the application lines)
    rows = []
    with open(args.log, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            m = LIVE.search(line)
            if m is None:
                continue
            _seq, flip, t_us, cp_us, gpu_busy, _idle, _starved, _cmdbufs, changes = m.groups()
            for key, _text, _old, new in CHANGE.findall(changes):
                values[key] = new
            state = ",".join(f"{k}={values.get(k, '?')}" for k in keys)
            rows.append((int(flip), int(t_us), int(cp_us), int(gpu_busy) if gpu_busy else None, state))
    if len(rows) < 2:
        print("fewer than two live applications in the log", file=sys.stderr)
        return 1
    slots = {}
    ordered = []  # (index, state, wall, cp) in log order, for the paired comparison
    print(f"{'slot':>4} {'frames':>6} {'ms/frame':>9} {'cp ms/frame':>11} {'gpu ms/frame':>12}  state")
    for i in range(len(rows) - 1):
        flip, t_us, cp_us, gpu_us, state = rows[i]
        nflip, nt_us, ncp_us, ngpu_us, _ = rows[i + 1]
        frames = nflip - flip
        if "?" in state or frames < args.min_frames:
            continue
        wall = (nt_us - t_us) / frames / 1000.0
        cp = (ncp_us - cp_us) / frames / 1000.0
        gpu = (ngpu_us - gpu_us) / frames / 1000.0 if gpu_us is not None and ngpu_us is not None else None
        slots.setdefault(state, []).append((wall, cp, gpu, frames))
        ordered.append((i, state, wall, cp))
        gpu_text = f"{gpu:12.2f}" if gpu is not None else f"{'-':>12}"
        print(f"{i:4d} {frames:6d} {wall:9.2f} {cp:11.2f} {gpu_text}  {state}")
    print()
    for state, items in slots.items():
        walls = [x[0] for x in items]
        cps = [x[1] for x in items]
        gpus = [x[2] for x in items if x[2] is not None]
        frames = sum(x[3] for x in items)
        gpu_text = f", gpu ms/frame median {statistics.median(gpus):.2f}" if gpus else ""
        print(f"{state}: {len(items)} slots, {frames} frames; ms/frame median {statistics.median(walls):.2f} "
              f"(min {min(walls):.2f}, max {max(walls):.2f}), cp ms/frame median {statistics.median(cps):.2f}"
              f"{gpu_text}")
    # Paired: each slot against the nearest slot of the reference state (the first state in the log,
    # or --ref), so scene changes over the run cancel out. --min-ms keeps pairs whose reference slot
    # took at least that long a frame (heavy scenes only).
    ref = args.ref or (ordered[0][1] if ordered else None)
    refs = [x for x in ordered if x[1] == ref]
    if refs:
        limit = f" (reference slots of {args.min_ms} ms/frame or more)" if args.min_ms else ""
        print(f"\npaired against {ref}{limit}:")
        diffs = {}
        for index, state, wall, cp in ordered:
            if state == ref:
                continue
            near = min(refs, key=lambda x: abs(x[0] - index))
            if near[2] < args.min_ms:
                continue
            diffs.setdefault(state, []).append((wall - near[2], cp - near[3]))
        for state, items in diffs.items():
            print(f"{state}: {len(items)} pairs; ms/frame median {statistics.median(x[0] for x in items):+.2f}, "
                  f"cp ms/frame median {statistics.median(x[1] for x in items):+.2f}")
    if args.pace:
        return report_pace(args.pace, rows, args.min_frames)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run")
    run.add_argument("--file", required=True)
    run.add_argument("--state", action="append", required=True)
    run.add_argument("--period", type=float, default=10.0)
    run.add_argument("--duration", type=float, default=120.0)
    run.add_argument("--wait-log")
    run.add_argument("--wait-text", default="Gameplay_ready")
    report = sub.add_parser("report")
    report.add_argument("log")
    report.add_argument("--pace", help="full KYTY_PACE_LOG CSV from the same launch, starting at flip zero")
    report.add_argument("--keys", required=True)
    report.add_argument("--min-frames", type=int, default=30)
    report.add_argument("--ref", help="reference state, as printed (default: the first in the log)")
    report.add_argument("--min-ms", type=float, default=0.0)
    args = parser.parse_args()
    return cmd_run(args) if args.command == "run" else cmd_report(args)


if __name__ == "__main__":
    sys.exit(main())
