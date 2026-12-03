"""Summarize FastballX Kyty profiling logs without touching the game.

Example: py -3 -I tools/pace_report.py run-hybrid/logs/profile-a-... ^
           --scene menu 50 80 --scene pitching 100 160 --scene wide 170 200
Scene boundaries are seconds on the pace.csv clock (present_us / 1e6).
"""

import argparse
from bisect import bisect_right
from collections import defaultdict
import csv
import math
from pathlib import Path
import re


PACE_FIELDS = ("present_us", "ready_us", "cpstart_us", "framesub_us", "donewait_us",
               "gpu_busy_us", "gpu_idle_us", "gpu_starved_us", "gpu_cmdbufs")
WAIT_FIELDS = ("begin_us", "end_us", "tid", "name")
NUMBER = r"\d+(?:\.\d+)?"
FAULT_COST = re.compile(
    rf"Kyty fault cost: last {NUMBER} s, {NUMBER} fps: .*?\(({NUMBER}) ms/frame\); "
    rf"protect ({NUMBER}) calls/frame at ({NUMBER}) us \([^)]*\); "
    rf"unprotect ({NUMBER}) calls/frame at ({NUMBER}) us"
)
CP_GAPS = re.compile(
    rf"CpGaps {NUMBER}s: frames \d+ wall ({NUMBER}) ms/frame \| commit ({NUMBER}) "
    rf"\([^)]*\) \| gap ({NUMBER}) = (.*?) \| in commit:(.*?)(?: \||$)"
)


def csv_rows(path, fields):
    with path.open(encoding="utf-8-sig", errors="replace", newline="") as source:
        rows = csv.DictReader(source)
        if not set(fields).issubset(rows.fieldnames or ()):
            raise ValueError(f"{path}: missing expected columns")
        yield from rows


def read_frames(path):
    frames = []
    previous = None
    skipped = 0
    for row in csv_rows(path, PACE_FIELDS):
        try:
            current = {name: int(row[name]) for name in PACE_FIELDS}
            if min(current.values()) < 0:
                raise ValueError
        except (TypeError, ValueError):
            skipped += 1
            previous = None
            continue
        if previous is not None:
            begin, end = previous["present_us"], current["present_us"]
            if end > begin and (not frames or begin >= frames[-1][1]):
                metrics = {"frame interval": end - begin, "done wait": current["donewait_us"]}
                for label, start, stop in (
                    ("CP latency", current["cpstart_us"], current["ready_us"]),
                    ("game submit cadence", previous["framesub_us"], current["framesub_us"]),
                ):
                    if 0 < start < stop:
                        metrics[label] = stop - start
                if current["gpu_cmdbufs"]:
                    metrics.update((label, current[column]) for label, column in (
                        ("GPU busy", "gpu_busy_us"), ("GPU idle", "gpu_idle_us"),
                        ("GPU starved", "gpu_starved_us"),
                    ))
                frames.append((begin, end, metrics))
            else:
                skipped += 1
        previous = current
    return frames, skipped


def read_waits(path):
    waits = defaultdict(list)
    skipped = 0
    for row in csv_rows(path, WAIT_FIELDS):
        try:
            start, stop, tid = (int(row[field]) for field in WAIT_FIELDS[:3])
            if start < 0 or stop <= start or row["name"] is None:
                raise ValueError
        except (TypeError, ValueError):
            skipped += 1
            continue
        waits[tid, row["name"] or "(unnamed)"].append((start, stop))
    return waits, skipped


def wait_by_frame(frames, intervals):
    """Split waits across present boundaries; union overlapping waits for this thread/name."""
    merged = []
    for start, stop in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(stop, merged[-1][1]))
        else:
            merged.append((start, stop))
    ends = [end for _, end, _ in frames]
    per_frame = defaultdict(int)
    for start, stop in merged:
        i = bisect_right(ends, start)
        while i < len(frames) and frames[i][0] < stop:
            begin, end, _ = frames[i]
            per_frame[i] += min(stop, end) - max(start, begin)
            i += 1
    return per_frame


def percentiles(values):
    ordered = sorted(values)
    result = []
    for pct in (0.50, 0.95, 0.99):
        i = (len(ordered) - 1) * pct
        lo, hi = math.floor(i), math.ceil(i)
        result.append(ordered[lo] + (ordered[hi] - ordered[lo]) * (i - lo))
    return result


def line(label, values, scale=1000, count=None):
    if not values:
        return
    p50, p95, p99 = (v / scale for v in percentiles(values))
    print(f"  {label:<34} {p50:>8.2f} {p95:>8.2f} {p99:>8.2f}  {count if count is not None else len(values):>6}")


def table_header():
    print(f"  {'ms':<34} {'p50':>8} {'p95':>8} {'p99':>8}  {'n':>6}")


def verdict(frames):
    if len(frames) < 30:
        return "too few frames to rank the bottlenecks"
    metrics = [row[2] for row in frames]

    def share(name):
        ratios = [m[name] / m["frame interval"] for m in metrics if name in m]
        return percentiles(ratios)[0] if len(ratios) >= len(frames) / 2 else None

    busy, starved, cp, done = map(share, ("GPU busy", "GPU starved", "CP latency", "done wait"))
    if busy is None:
        return "not enough GPU timestamp coverage to distinguish CPU from GPU limits"
    if busy >= 0.80:
        return "GPU work is a likely limit; check the busiest render passes"
    if starved is not None and cp is not None and starved >= 0.20 and cp >= 0.65:
        return "GPU starvation and long CP latency point to CPU-side draw preparation or synchronization"
    if done >= 0.35 and busy < 0.65:
        return "completion waits are large while GPU utilization is low; inspect the game/CP/GPU dependency chain"
    return "no clear dominant stage; compare the CPU breakdown, wait names and tail frames"


def scene_report(name, frames, waits, top_waits):
    print(f"\n{name}: {len(frames)} complete present intervals")
    if not frames:
        return
    all_metrics = defaultdict(list)
    for _, _, metrics in frames:
        for label, value in metrics.items():
            all_metrics[label].append(value)
    median_us = percentiles(all_metrics["frame interval"])[0]
    print(f"  {1_000_000 / median_us:.1f} FPS from p50 present interval")
    table_header()
    for label, values in all_metrics.items():
        line(label, values)
    overlap = [(sum(samples.values()), key, samples)
               for key, intervals in waits.items() if (samples := wait_by_frame(frames, intervals))]
    if overlap and top_waits:
        print(f"  Waits by total blocked time (top {min(top_waits, len(overlap))}/{len(overlap)}, "
              "n = frames with waits; percentiles include zero-wait frames):")
        for _, (tid, wait_name), samples in sorted(overlap, reverse=True)[:top_waits]:
            line(f"{tid} {wait_name}", [samples.get(i, 0) for i in range(len(frames))], count=len(samples))
    print(f"  Verdict (heuristic): {verdict(frames)}.")


def stdout_report(path):
    windows = defaultdict(list)
    fault_maps = []
    with path.open(encoding="utf-8-sig", errors="replace") as source:
        for log_line in source:
            if match := FAULT_COST.search(log_line):
                handler, pc, pt, uc, ut = map(float, match.groups())
                protect, unprotect = pc * pt / 1000, uc * ut / 1000
                for name, value in (("fault handler", handler), ("protect (estimate)", protect),
                                    ("unprotect (estimate)", unprotect),
                                    ("combined (upper bound)", handler + protect + unprotect)):
                    windows[name].append(value)
            elif match := CP_GAPS.search(log_line):
                wall, commit, gap, outside, inside = match.groups()
                for name, value in (("CP wall", wall), ("CP commit", commit), ("CP gap", gap)):
                    windows[name].append(float(value))
                for prefix, categories in (("outside commit: ", outside), ("inside commit: ", inside)):
                    for name, value in re.findall(rf"([\w.-]+)\s+({NUMBER})", categories):
                        windows[prefix + name].append(float(value))
            elif "FaultMap " in log_line:
                fault_maps.append(log_line[log_line.index("FaultMap "):].rstrip())
    print("\nStdout diagnostics (session-wide; log windows have no pace-clock timestamps)")
    if windows:
        print("  Percentiles of window averages, not individual frames. Counts vary by printed category.")
        print("  Fault totals can overlap and span threads; they are not frame-path time.")
        table_header()
        for name, values in windows.items():
            line(name, values, scale=1)
    if fault_maps:
        print(f"  FaultMap: {len(fault_maps)} lines; last window (see stdout for all windows):")
        start = next((i for i in range(len(fault_maps) - 1, -1, -1)
                      if re.match(r"FaultMap \d", fault_maps[i])), 0)
        for log_line in fault_maps[start:]:
            print(f"    {log_line}")
    if not windows and not fault_maps:
        print("  No recognized CpGaps, fault-cost or FaultMap entries.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pace", nargs="?", type=Path, help="pace.csv or its session directory")
    parser.add_argument("--waits", type=Path, help="override pace.csv.waits.csv")
    parser.add_argument("--stdout", type=Path, help="override stdout.log, or summarize it on its own")
    parser.add_argument("--scene", nargs=3, action="append", default=[],
                        metavar=("NAME", "START_S", "END_S"), help="repeat for each non-overlapping scene")
    parser.add_argument("--top-waits", type=int, default=10)
    args = parser.parse_args()
    if not (args.pace or args.stdout) or (not args.pace and (args.scene or args.waits)):
        parser.error("supply pace.csv, a session directory, or --stdout by itself")
    if args.top_waits < 0:
        parser.error("--top-waits cannot be negative")
    try:
        scenes = []
        for name, start, stop in args.scene:
            begin, end = (round(float(s) * 1_000_000) for s in (start, stop))
            if not 0 <= begin < end:
                raise ValueError(f"{name}: scene bounds must be nonnegative and increasing")
            scenes.append((name, begin, end))
        ordered = sorted(scenes, key=lambda scene: scene[1])
        if any(left[2] > right[1] for left, right in zip(ordered, ordered[1:])):
            raise ValueError("scene windows overlap")
        log = args.stdout
        if args.pace:
            pace = args.pace / "pace.csv" if args.pace.is_dir() else args.pace
            frames, skipped = read_frames(pace)
            if not frames:
                raise ValueError(f"{pace}: no valid present intervals")
            print(f"Pace clock: {frames[0][0] / 1e6:.3f} to {frames[-1][1] / 1e6:.3f} s")
            if re.match(r"profile-b-", pace.parent.name, re.IGNORECASE):
                print("Run B: sampling enabled; do not use these FPS figures for comparisons.")
            if skipped:
                print(f"Skipped {skipped} malformed rows or non-monotonic intervals.")
            waits_path = args.waits or pace.with_name(pace.name + ".waits.csv")
            waits = {}
            if args.waits or waits_path.exists():
                waits, skipped = read_waits(waits_path)
                if skipped:
                    print(f"Skipped {skipped} malformed wait events.")
            else:
                print("Waits CSV not found; skipping per-thread wait analysis.")
            if scenes:
                for name, begin, end in scenes:
                    scene_report(name, [f for f in frames if begin <= f[0] and f[1] <= end],
                                 waits, args.top_waits)
            else:
                scene_report("Whole run (may mix scenes)", frames, waits, args.top_waits)
            if log is None and (pace.parent / "stdout.log").exists():
                log = pace.parent / "stdout.log"
        if log is not None:
            stdout_report(log)
    except (OSError, ValueError, OverflowError, csv.Error) as error:
        parser.exit(1, f"pace_report: {error}\n")


if __name__ == "__main__":
    main()
