"""Draw-commit cost per step and per frame from KYTY_CP_COMMIT_STATS=steps logs.

Usage: py -3 -I tools/commit_steps.py <stdout.log> [--blocks A:B] [--min-draws N] [--top N]

Reads the "Steps 10s: ..." lines (diagnostics build, KYTY_CP_COMMIT_STATS=steps; commitStats.cpp,
PrintSteps). Each line gives, per draw-run decision (cont, first, instance, pipeline, structure,
dynamic, writes, runmiss), the draws a frame and the microseconds per draw of every step of the
commit and of the gap before the draw. This script turns them into milliseconds a frame (draws a
frame x us per draw, summed over the decisions), averaged over the selected blocks, and groups the
steps by subsystem. The "calib" step is the cost of one step boundary; every step includes one, so
the timers add about calib x (steps on the draw's path) per draw (shown as "timer overhead").
--blocks A:B selects Steps lines by index (Python slice, after --min-draws filtering);
--min-draws N keeps blocks with at least N draws a frame (default 1000, the wide shot has ~1,800).
"""

import argparse
import collections
import re
import statistics

GROUPS = {
    "buffers": ["findbuffers", "bda", "rbhead", "rbbindings", "rbmipstats", "rbtables", "rbbatchend"],
    "textures/images": ["prepstages", "images"],
    "descriptors": ["cbhead", "cbtransitions", "cbbuild", "cbpushconst", "cbdescriptors", "cbtail"],
    "certificate/prepared": ["takeprepared", "validate", "apply"],
    "draw runs": ["runcandidate", "markbindings", "latecheck", "runrecord"],
    "vertex/index": ["vertexacquire", "indexprepare", "vertexcommit", "indexcommit"],
    "targets/rendering": ["targetops", "acquire", "barriersafe", "begin", "dynamicstate"],
    "pipeline": ["pipelinesel", "bindpipeline"],
    "draw command": ["drawscope", "drawcmd", "occlusion"],
    "setup/teardown": ["bindregs", "popready", "debuginfo", "lock", "beginrun", "vscheck", "drawchecks",
                       "statereset", "psactive", "restart", "exechead", "resetbindings", "committail"],
}
STEP_GROUP = {step: group for group, steps in GROUPS.items() for step in steps}

BLOCK = re.compile(r"\| (\w+) ([\d.]+)/f commit ([\d.]+) gap ([\d.]+) \[([^\]]*)\] gapsteps\[([^\]]*)\]")
PAIR = re.compile(r"([\w.]+) ([\d.]+)")


def parse(path):
    blocks = []
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if not line.startswith("Steps "):
                continue
            reasons = {}
            for m in BLOCK.finditer(line):
                reason, per_frame, commit, gap, steps, gapsteps = m.groups()
                reasons[reason] = {
                    "per_frame": float(per_frame),
                    "commit": float(commit),
                    "gap": float(gap),
                    "steps": {k: float(v) for k, v in PAIR.findall(steps)},
                    "gapsteps": {k: float(v) for k, v in PAIR.findall(gapsteps)},
                }
            if reasons:
                blocks.append(reasons)
    return blocks


def per_frame_ms(block, field):
    total = collections.Counter()
    for r in block.values():
        for step, us in r[field].items():
            total[step] += r["per_frame"] * us / 1000.0
    return total


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("log")
    parser.add_argument("--blocks", default=":")
    parser.add_argument("--min-draws", type=float, default=1000.0)
    parser.add_argument("--top", type=int, default=25)
    args = parser.parse_args()
    blocks = [b for b in parse(args.log) if sum(r["per_frame"] for r in b.values()) >= args.min_draws]
    start, _, stop = args.blocks.partition(":")
    blocks = blocks[slice(int(start) if start else None, int(stop) if stop else None)]
    if not blocks:
        print("no Steps blocks selected")
        return
    print(f"{len(blocks)} Steps blocks")
    draws = statistics.fmean(sum(r["per_frame"] for r in b.values()) for b in blocks)
    reasons = sorted({r for b in blocks for r in b})
    print(f"draws a frame {draws:.0f}")
    print(f"{'decision':10s} {'draws/f':>8s} {'commit us':>10s} {'gap us':>8s} {'commit ms/f':>12s}")
    for reason in reasons:
        rows = [b[reason] for b in blocks if reason in b]
        pf = statistics.fmean(r["per_frame"] for r in rows)
        cu = statistics.fmean(r["commit"] for r in rows)
        gu = statistics.fmean(r["gap"] for r in rows)
        print(f"{reason:10s} {pf:8.1f} {cu:10.3f} {gu:8.3f} {pf * cu / 1000:12.3f}")
    commit = collections.Counter()
    gap = collections.Counter()
    for b in blocks:
        commit.update({k: v / len(blocks) for k, v in per_frame_ms(b, "steps").items()})
        gap.update({k: v / len(blocks) for k, v in per_frame_ms(b, "gapsteps").items()})
    calib = commit.pop("calib", 0.0)
    total = sum(commit.values())
    gap_total = sum(gap.values())
    print(f"\ncommit {total:.3f} ms a frame (+ calib step {calib:.3f}), gap before draws {gap_total:.3f} ms")
    print(f"timer overhead estimate: calib us/draw x steps ~ {calib / max(draws, 1) * 1000:.3f} us per boundary")
    grouped = collections.Counter()
    for step, ms in commit.items():
        grouped[STEP_GROUP.get(step, "other:" + step)] += ms
    print(f"\n{'subsystem':24s} {'ms/f':>8s} {'share':>7s}")
    for group, ms in grouped.most_common():
        print(f"{group:24s} {ms:8.3f} {ms / total * 100:6.1f}%")
    print(f"\ntop {args.top} commit steps")
    for step, ms in commit.most_common(args.top):
        print(f"  {step:16s} {ms:8.3f} ms/f  ({STEP_GROUP.get(step, '?')})")
    print("\ngap steps")
    for step, ms in gap.most_common(10):
        print(f"  {step:16s} {ms:8.3f} ms/f")


if __name__ == "__main__":
    main()
