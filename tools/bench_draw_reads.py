"""Check draw-read decisions in the scene, then compare eight ON/OFF pairs in both orders."""
import argparse
import csv
from pathlib import Path
import re
import shutil
import statistics
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from live_ab import CHANGE, LIVE, write_state

KEY = "KYTY_DRAW_READS"
CHECK = re.compile(r"DrawReads verify: (\d+) reads, (\d+) hits, (\d+) copies, (\d+) fallback, (\d+) races, (\d+) MISMATCH")
COPY_CHECK = re.compile(r"DrawCopies verify: (\d+) copies, (\d+) packets, (\d+) single, (\d+) compared, (\d+) bytes, (\d+) MISMATCH")
# The first and last slots are discarded. One extra boundary closes the last slot.
SCHEDULE = [0] + [1, 0, 0, 1] * 4 + [0, 0]


def read_log(path):
    return path.read_text(encoding="utf-8", errors="replace")


def verify(log, copies, start=0):
    pattern = COPY_CHECK if copies else CHECK
    marker = "DrawCopies MISMATCH" if copies else "DrawReads MISMATCH"
    checks = pattern.findall(log)
    if marker in log:
        detail = log[log.index(marker):].splitlines()[0]
        raise SystemExit(f"Verification failed. Discard this run.\n{detail}")
    if not checks:
        name = "DrawCopies" if copies else "DrawReads"
        raise SystemExit(f"No {name} verification summaries found. Check the installed DLL and launcher.")
    failures = max(int(c[-1]) for c in checks)
    if failures:
        raise SystemExit(f"Verification reported {failures} mismatches. Discard this run.")
    if start:
        recent = pattern.findall(log[start:])
        if len(recent) < 2:
            raise SystemExit("Missing scene checks. Skipping the comparison.")
        if copies:
            first, last = recent[0], recent[-1]
            if int(last[0]) - int(first[0]) <= int(last[1]) - int(first[1]) or int(last[3]) <= int(first[3]):
                raise SystemExit("No verified copy batching in the scene. Skipping the comparison.")
    return checks[-1]


def run(folder, copies=False):
    source = Path("run-hybrid/logs/stdout.log")
    before = read_log(source)
    if str(folder.resolve()).replace("\\", "/").lower() not in before.replace("\\", "/").lower():
        raise SystemExit("No live switch log for this launch. Check KYTY_LIVE_FILE.")
    seq = int(time.time())
    key = "KYTY_DRAW_COPIES" if copies else KEY
    try:
        time.sleep(4)
        log = read_log(source)
        verify(log, copies, len(before))
        print("Scene checked. Starting eight pairs.", flush=True)
        for i, state in enumerate(SCHEDULE[:-1]):
            write_state(str(folder / "live.txt"), seq + i, [(key, state)])
            time.sleep(2)
    finally:
        write_state(str(folder / "live.txt"), seq + len(SCHEDULE) - 1, [(key, 0)])
        time.sleep(2)
        shutil.copyfile(source, folder / "stdout.log")


def report(folder, copies=False):
    log = read_log(folder / "stdout.log")
    checked = verify(log, copies)
    if copies:
        print("Verification through the last full batch: {} copies, {} packets, {} single, "
              "{} compared, {} bytes, {} mismatches".format(*checked))
        moved = re.findall(r"DrawCopies verify: .*? MISMATCH, (\d+) source changes", log)
        if moved:
            print(f"Source changed around {moved[-1]} sampled copies with matching single and batched bytes.")
    else:
        print("Verification through the last full batch: {} reads, {} hits, {} copies, {} fallback, "
              "{} races, {} mismatches".format(*checked))
    switch = "KYTY_DRAW_COPIES" if copies else KEY
    rows = []
    state = None
    for line in log.splitlines():
        if match := LIVE.search(line):
            seq, flip, wall, cp, gpu, _, _, _, changes = match.groups()
            for key, _, _, value in CHANGE.findall(changes):
                if key == switch:
                    state = int(value)
            rows.append((state, int(seq), int(flip), int(wall), int(cp), int(gpu or 0)))
    if [r[0] for r in rows] != SCHEDULE or any(b[1] != a[1] + 1 for a, b in zip(rows, rows[1:])):
        raise SystemExit("Incomplete live switch sequence. Discard this run.")
    with (folder / "pace.csv").open(newline="", encoding="utf-8") as file:
        pace = [int(r["present_us"]) for r in csv.DictReader(file) if None not in r.values()]
    totals = [[], []]
    intervals = [[], []]
    changes = []
    for i in range(1, 17, 2):
        pair = {}
        for a, b in zip(rows[i:i+2], rows[i+1:i+3]):
            state, _, start, wall, cp, gpu = a
            end = b[2]
            count = end - start
            if count < 12 or end > len(pace) or b[3] <= wall or b[4] <= cp or b[5] <= gpu:
                raise SystemExit("Incomplete frame or GPU timing data. Discard this run.")
            slot = count, (b[3] - wall) / 1000, (b[4] - cp) / 1000, (b[5] - gpu) / 1000
            totals[state].append(slot)
            pair[state] = slot[1] / count, slot[2] / count
            intervals[state].extend((pace[j] - pace[j-1]) / 1000 for j in range(start + 4, end - 4))
        changes.append(tuple(on - off for on, off in zip(pair[1], pair[0])))
    for state, label in enumerate(("OFF", "ON")):
        frames, wall, cp, gpu = map(sum, zip(*totals[state]))
        p = sorted(intervals[state])
        print(f"{label:3}  {frames} frames  {frames*1000/wall:.2f} FPS  mean CP {cp/frames:.3f} ms  "
              f"GPU {gpu/frames:.3f} ms  present median/p95 {statistics.median(p):.3f}/{p[int(.95*len(p))]:.3f} ms")
    for label, diffs in zip(("frame", "CP"), zip(*changes)):
        print(f"Paired {label} change ON minus OFF {statistics.median(diffs):+.3f} ms, "
              f"faster in {sum(d < 0 for d in diffs)}/8 pairs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["run", "report"])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--copies", action="store_true", help="compare copy batching with draw reads on")
    args = parser.parse_args()
    if args.action == "run":
        run(args.folder, args.copies)
    report(args.folder, args.copies)
