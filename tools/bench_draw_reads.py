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
# The first and last slots are discarded. One extra boundary closes the last slot.
SCHEDULE = [0] + [1, 0, 0, 1] * 4 + [0, 0]


def read_log(path):
    return path.read_text(encoding="utf-8", errors="replace")


def run(folder):
    source = Path("run-hybrid/logs/stdout.log")
    before = read_log(source)
    if str(folder.resolve()).replace("\\", "/").lower() not in before.replace("\\", "/").lower():
        raise SystemExit("No live switch log for this launch. Check KYTY_LIVE_FILE.")
    seq = int(time.time())
    try:
        time.sleep(4)
        log = read_log(source)
        checks = CHECK.findall(log[len(before):])
        if len(checks) < 2 or "DrawReads MISMATCH" in log or any(int(c[-1]) for c in CHECK.findall(log)):
            raise SystemExit("Missing scene checks or a binding mismatch. Skipping the comparison.")
        print("Scene checked. Starting eight pairs.", flush=True)
        for i, state in enumerate(SCHEDULE[:-1]):
            write_state(str(folder / "live.txt"), seq + i, [(KEY, state)])
            time.sleep(2)
    finally:
        write_state(str(folder / "live.txt"), seq + len(SCHEDULE) - 1, [(KEY, 0)])
        time.sleep(2)
        shutil.copyfile(source, folder / "stdout.log")


def report(folder):
    log = read_log(folder / "stdout.log")
    checks = CHECK.findall(log)
    if not checks or "DrawReads MISMATCH" in log or any(int(c[-1]) for c in checks):
        raise SystemExit("Verification missing or failed. Discard this run.")
    print("Verification through the last full batch: {} reads, {} hits, {} copies, {} fallback, "
          "{} races, {} mismatches".format(*checks[-1]))
    rows = []
    state = None
    for line in log.splitlines():
        if match := LIVE.search(line):
            seq, flip, wall, cp, gpu, _, _, _, changes = match.groups()
            for key, _, _, value in CHANGE.findall(changes):
                if key == KEY:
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
    args = parser.parse_args()
    if args.action == "run":
        run(args.folder)
    report(args.folder)
