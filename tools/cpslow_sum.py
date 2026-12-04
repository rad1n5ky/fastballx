"""cpslow_sum.py <stdout.log> [skip-first-N]: over all CpSlow lines, the excess time (value - typical avg) of
each category, summed, and how often it was the largest excess. Shows what makes slow command-thread frames slow."""
import collections
import re
import sys

lines = [l for l in open(sys.argv[1], errors="replace") if l.startswith("CpSlow frame")]
lines = lines[int(sys.argv[2]) if len(sys.argv) > 2 else 0:]
excess = collections.Counter()
top = collections.Counter()
walls = []
for l in lines:
    m = re.search(r"wall ([\d.]+) ms \(typical ([\d.]+)\)", l)
    if not m:
        continue
    walls.append(float(m.group(1)) - float(m.group(2)))
    body = l.split("|")[1] if "|" in l else ""
    best, best_v = None, 0.0
    for name, value, avg in re.findall(r"([\w.]+) ([\d.]+) \(avg ([\d.]+);", body):
        e = float(value) - float(avg)
        if e > 0:
            excess[name] += e
            if e > best_v:
                best, best_v = name, e
    if best:
        top[best] += 1
print(f"{len(walls)} slow frames, excess wall total {sum(walls) / 1000:.1f} s, median "
      f"{sorted(walls)[len(walls) // 2]:.1f} ms")
total = sum(excess.values())
for name, e in excess.most_common(15):
    print(f"  {name:16} {e / 1000:7.2f} s  {100 * e / total:5.1f} %   largest in {top[name]} frames")
