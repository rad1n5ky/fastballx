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

For three states, --balanced on run and report uses six blocks, one for every order.
Start with a state that changes all keys from their initial values. The last state
is restored at the end. Pass it as --ref to compare each setting to that baseline.
"""

import argparse
import csv
import itertools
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
    # Windows refuses the replace while anyone has the file open: the game and game_value_ab.py read it all the time.
    # Without another try the switching ended there and the rest of a match ran in one state (2026-12-25).
    for _ in range(2000):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.001)
    print(f"seq {seq}: {path} stayed in use, state not changed", flush=True)


def balanced_schedule(states):
    if len(states) != 3 or len({tuple(sorted(s)) for s in states}) != 3:
        raise SystemExit("--balanced needs three distinct states")
    # One warm-up, every possible order exactly once, then one cool-down.
    # A repeat still gets a fresh live sequence number.
    return [states[0], *itertools.chain.from_iterable(itertools.permutations(states)), states[-1]]


def cmd_run(args):
    states = [parse_state(s) for s in args.state]
    schedule = balanced_schedule(states) if args.balanced else None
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
    while (index < len(schedule) if schedule else time.monotonic() < end):
        if args.stop_file and os.path.exists(args.stop_file):
            return 0
        pairs = schedule[index] if schedule else states[index % len(states)]
        write_state(args.file, seq, pairs)
        print(f"seq {seq}: " + ", ".join(f"{k}={v}" for k, v in pairs), flush=True)
        seq += 1
        index += 1
        time.sleep(args.period)
    # Leave the last state given (the one under test), as after a normal start.
    write_state(args.file, seq, states[-1])
    print(f"seq {seq}: back to the last state (end)", flush=True)


def report_blocks(rows, ref, min_frames):
    """One distinct reference per adjacent three-slot block. Never reuse a distant slot."""
    if len(rows) != 21:
        print(f"Expected 21 live boundaries, got {len(rows)}. No balanced comparison.", file=sys.stderr)
        return 1
    totals = {}
    blocks = []
    orders = set()
    for first in range(1, 19, 3):
        block = {}
        for i in range(first, first + 3):
            flip, wall, cp, _, state = rows[i]
            next_flip, next_wall, next_cp, _, _ = rows[i + 1]
            count = next_flip - flip
            if count < max(1, min_frames) or next_wall <= wall or next_cp < cp or "?" in state or state in block:
                print(f"Incomplete block at slot {i}. No balanced comparison.", file=sys.stderr)
                return 1
            block[state] = ((next_wall - wall) / count / 1000, (next_cp - cp) / count / 1000)
            totals.setdefault(state, []).append((count, next_wall - wall))
        if ref not in block:
            print("Reference missing from block.", file=sys.stderr)
            return 1
        orders.add(tuple(block))
        blocks.append(block)
    if len(totals) != 3 or len(orders) != 6:
        print("Missing comparison orders.", file=sys.stderr)
        return 1
    print(f"\nSix balanced blocks against {ref}, excluding warm-up and cool-down")
    def compare(state, baseline):
        wall = [b[state][0] - b[baseline][0] for b in blocks]
        cp = [b[state][1] - b[baseline][1] for b in blocks]
        print(f", median change {statistics.median(wall):+.3f} ms, CP {statistics.median(cp):+.3f} ms, "
              f"faster in {sum(x < 0 for x in wall)}/6")

    for state, values in totals.items():
        frames, micros = zip(*values)
        print(f"{state}: {sum(frames)*1e6/sum(micros):.2f} FPS", end="")
        if state != ref:
            compare(state, ref)
        else:
            print()
    first, second = (state for state in totals if state != ref)
    print(f"{first} vs {second}", end="")
    compare(first, second)
    return 0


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
        ordered.append((i, state, wall, cp, gpu))
        gpu_text = f"{gpu:12.2f}" if gpu is not None else f"{'-':>12}"
        print(f"{i:4d} {frames:6d} {wall:9.2f} {cp:11.2f} {gpu_text}  {state}")
    print()
    if args.balanced:
        # Exclude the warm-up and cool-down from every summary.
        if report_blocks(rows, args.ref or rows[1][-1], args.min_frames):
            return 1
        return report_pace(args.pace, rows, args.min_frames) if args.pace else 0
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
    # or --ref), so scene changes over the run cancel out. --min-ms keeps pairs that took at least that
    # long a frame on average (heavy scenes only). Not the reference slot alone: choosing pairs because
    # one half was slow makes the other half look faster by chance.
    ref = args.ref or (ordered[0][1] if ordered else None)
    refs = [x for x in ordered if x[1] == ref]
    if refs:
        limit = f" (pairs of {args.min_ms} ms/frame or more on average)" if args.min_ms else ""
        print(f"\npaired against {ref}{limit}:")
        diffs = {}
        for index, state, wall, cp, gpu in ordered:
            if state == ref:
                continue
            near = min(refs, key=lambda x: abs(x[0] - index))
            if (wall + near[2]) / 2 < args.min_ms:
                continue
            diffs.setdefault(state, []).append((wall - near[2], cp - near[3],
                                                gpu - near[4] if gpu is not None and near[4] is not None else None))
        for state, items in diffs.items():
            gpus = [x[2] for x in items if x[2] is not None]
            gpu_text = (f", gpu ms/frame median {statistics.median(gpus):+.2f} (lower in "
                        f"{sum(x < 0 for x in gpus)}/{len(gpus)})") if gpus else ""
            print(f"{state}: {len(items)} pairs; ms/frame median {statistics.median(x[0] for x in items):+.2f}, "
                  f"cp ms/frame median {statistics.median(x[1] for x in items):+.2f}{gpu_text}")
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
    run.add_argument("--balanced", action="store_true", help="three states in all six orders, 20 periods total, ignoring duration")
    run.add_argument("--stop-file", help="end when this file exists (a launcher writes it when the game exits)")
    run.add_argument("--wait-log")
    run.add_argument("--wait-text", default="Gameplay_ready")
    report = sub.add_parser("report")
    report.add_argument("log")
    report.add_argument("--pace", help="full KYTY_PACE_LOG CSV from the same launch, starting at flip zero")
    report.add_argument("--balanced", action="store_true", help="pair each three-state block with its own reference")
    report.add_argument("--keys", required=True)
    report.add_argument("--min-frames", type=int, default=30)
    report.add_argument("--ref", help="reference state, as printed (default: the first in the log)")
    report.add_argument("--min-ms", type=float, default=0.0)
    args = parser.parse_args()
    return cmd_run(args) if args.command == "run" else cmd_report(args)


if __name__ == "__main__":
    sys.exit(main())
