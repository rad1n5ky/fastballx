"""heavy_frames.py <run-dir> [window-s]: where slow frames go. Per window: fps and the median of each phase;
then, over all frames longer than 40 ms, which phase was the longest (the bottleneck of that frame).

Phases per pace.csv row (one flip):
  game   = framesub - previous framesub  (the game's frame-to-frame submit interval: game code + its waits)
  lag    = cpstart - framesub            (submitted frame waiting for the command thread)
  cp     = reserve - cpstart             (command thread translating the frame up to its flip)
  tail   = ready - reserve               (GPU finishing after the command thread)
  busy   = gpu_busy_us                   (GPU busy time in the frame)
"""
import csv
import sys

d = sys.argv[1]
window = float(sys.argv[2]) if len(sys.argv) > 2 else 10.0
rows = []
for r in csv.DictReader(open(d + "/pace.csv")):
    if None in r.values() or "" in r.values():
        continue
    rows.append({k: int(x) for k, x in r.items()})
rows = [r for r in rows if r["reserve_us"] and r["cpstart_us"] and r["ready_us"] and r["framesub_us"]]


def med(v):
    v = sorted(v)
    return v[len(v) // 2] / 1000 if v else float("nan")


def pct(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, int(len(v) * q))] / 1000 if v else float("nan")


frames = []
for a, b in zip(rows, rows[1:]):
    frames.append({
        "t": b["present_us"] / 1e6,
        "period": b["present_us"] - a["present_us"],
        "game": b["framesub_us"] - a["framesub_us"],
        "lag": b["cpstart_us"] - b["framesub_us"],
        "cp": b["reserve_us"] - b["cpstart_us"],
        "tail": b["ready_us"] - b["reserve_us"],
        "busy": b["gpu_busy_us"],
        "idle": b["gpu_idle_us"],
    })

print(f"{'window s':>12} {'fps':>5} | median ms: {'period':>6} {'game':>6} {'lag':>6} {'cp':>6} {'tail':>6} "
      f"{'gpubusy':>7} | p95 period")
start = frames[0]["t"]
end = frames[-1]["t"]
t = start
while t < end:
    w = [f for f in frames if t <= f["t"] < t + window]
    if len(w) > 5:
        fps = len(w) / window
        print(f"{t:6.0f}-{t + window:<5.0f} {fps:5.1f} | {'':10} {med([f['period'] for f in w]):6.1f} "
              f"{med([f['game'] for f in w]):6.1f} {med([f['lag'] for f in w]):6.1f} {med([f['cp'] for f in w]):6.1f} "
              f"{med([f['tail'] for f in w]):6.1f} {med([f['busy'] for f in w]):7.1f} | {pct([f['period'] for f in w], .95):6.1f}")
    t += window

slow = [f for f in frames if f["period"] > 40000]
print(f"\nframes over 40 ms: {len(slow)} of {len(frames)}")
counts = {}
for f in slow:
    phase = max(("game", "cp", "tail", "busy"), key=lambda k: f[k])
    counts[phase] = counts.get(phase, 0) + 1
print("longest phase in those frames:", counts)
for k in ("period", "game", "lag", "cp", "tail", "busy"):
    print(f"  {k:6} median {med([f[k] for f in slow]):6.1f}  p90 {pct([f[k] for f in slow], .9):6.1f}")
