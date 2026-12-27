"""Explain the slow frames of one F12 performance capture (Kyty common/perfCapture.h).

Usage: py -3 -I tools/capture_report.py <capture folder> [--slow-ms MS] [--top N] [--run DIR]

<capture folder> is run-hybrid/captures/cap-<date>-<time> (the newest one when the argument is
"latest"). The report goes to stdout and to <folder>/report.txt:

  1. frame times      presented-frame intervals: median, p95, p99, frames over 25/33/50 ms
  2. cadence          whether the slow frames repeat: the most common distance between slow frames
                      (frames and ms) and the strongest autocorrelation lags of the frame times
  3. where it grows   slow frames against typical ones, stage by stage of the frame's timeline:
                      game (guest frame to frame), command processor (CP: first submission to the
                      flip), GPU tail after the CP, present wait, guest wait in SuspendPoint, GPU busy
  4. CP categories    the command processor's own time per frame (cp-frames.csv), slow windows against
                      typical ones, by how much each category grew; faults and protection calls
  5. counters         profiler events and waits per frame (counters.csv) that grow in slow frames
  6. guest waits      waits >= 100 us by name (pace.csv.waits.csv)
  7. CP stacks        functions of the CP thread (cp-samples.csv) by share of samples in slow windows
                      against typical ones
  8. threads          busy time per thread per frame (thread-samples.csv) and what the thread that
                      grew most was running
  9. GPU passes       the GPU op profiler's summary (gpuops/, KYTY_CAPTURE_GPU_OPS=1): mean per frame by
                      key; with runs of consecutive frames (KYTY_CAPTURE_GPU_OPS_FRAMES) the GPU time
                      of each frame and what the heaviest frame of a run has more than the others.
                      Raw pass traces identify the shaders sharing each timed compute segment.
 10. verdict          which stage is over the frame budget
 11. lockstep reads   command-stream reads of GPU-touched memory (lockstep-reads.csv), by what first
                      marked the page and by range

A frame is slow when its interval is at least --slow-ms (default: 1.5 x the median interval). Its
window is the time from the previous present to its own. Frames within 100 ms after a
"gpuops-frame" marker are left out (the GPU op profiler slows the frame it measures).
Names: kyty_gpu.dll frames through llvm-symbolizer and the capture's own build, kept by make_run_hybrid.py
in work/kyty-gpu-history (else the .dll/.pdb of --run, default C:/fbx/run-hybrid, with a warning),
AnyPS5 libraries (.prx) through their COFF symbols; game code stays mlb26.exe+offset.
"""
import argparse
import bisect
import collections
import csv
import math
import os
import pathlib
import re
import statistics
import subprocess
import sys

LLVM = pathlib.Path(os.environ.get("FBX_LLVM") or r"C:\Program Files\LLVM") / "bin" / "llvm-symbolizer.exe"
MINGW = pathlib.Path(r"C:\fbx\toolchain\mingw64\bin")
OUT = []


def say(text=""):
    OUT.append(text)
    print(text)


def pct(values, q):
    if not values:
        return float("nan")
    values = sorted(values)
    return values[min(len(values) - 1, int(q * len(values)))]


def read_csv(path):
    if not path.exists():
        return []
    with open(path, encoding="utf-8", errors="replace", newline="") as f:
        return list(csv.DictReader(f))


def num(row, key):
    try:
        return int(row[key])
    except (KeyError, ValueError, TypeError):
        return 0


# ---- symbols ------------------------------------------------------------------------------------

HISTORY = pathlib.Path(r"C:\fbx\work\kyty-gpu-history")


class Symbols:
    def __init__(self, run, folder=None):
        self.run = pathlib.Path(run)
        self.cache = {}
        self.coff = {}
        self.pdb = None
        self.kyty = None
        # The capture's own build (info.txt "--- kyty_gpu.dll <path> written <FILETIME>"), kept by
        # make_run_hybrid.py; the run folder's DLL names a capture of an older build wrongly.
        info = pathlib.Path(folder) / "info.txt" if folder else None
        written = None
        if info is not None and info.exists():
            match = re.search(r"^--- kyty_gpu\.dll .* written (\d+)", info.read_text(errors="replace"), re.M)
            written = match.group(1) if match else None
        if written:
            dll, pdb = HISTORY / f"kyty_gpu-{written}.dll", HISTORY / f"kyty_gpu-{written}.pdb"
            current = self.run / "kyty_gpu.dll"
            if dll.exists() and pdb.exists():
                self.kyty, self.pdb = dll, pdb
            elif current.exists() and str(current.stat().st_mtime_ns // 100 + 116444736000000000) != written:
                print(f"warning: the capture's kyty_gpu.dll (written {written}) is not in {HISTORY}; "
                      "kyty_gpu.dll names come from a different build and may be wrong", file=sys.stderr)

    def module_file(self, module):
        if module.lower() == "kyty_gpu.dll" and self.kyty is not None:
            return self.kyty
        for candidate in (self.run / module, self.run / "libs" / module):
            if candidate.exists():
                return candidate
        return None

    def coff_table(self, module):
        if module in self.coff:
            return self.coff[module]
        table = None
        path = self.module_file(module)
        if path is not None and (MINGW / "nm.exe").exists():
            try:
                dump = subprocess.run([str(MINGW / "objdump.exe"), "-p", str(path)], capture_output=True,
                                      text=True, check=True).stdout
                base = int(re.search(r"ImageBase\s+([0-9a-f]+)", dump).group(1), 16)
                nm = subprocess.run([str(MINGW / "nm.exe"), "-C", "--defined-only", str(path)],
                                    capture_output=True, text=True, check=True).stdout
                entries = []
                for line in nm.splitlines():
                    parts = line.split(" ", 2)
                    if len(parts) == 3 and parts[1] in ("t", "T"):
                        entries.append((int(parts[0], 16) - base, parts[2]))
                entries.sort()
                if entries:
                    table = ([e[0] for e in entries], [e[1] for e in entries])
            except (subprocess.CalledProcessError, AttributeError, ValueError, OSError):
                table = None
        self.coff[module] = table
        return table

    def name_all(self, frames):
        """frames: iterable of 'module+0xoff' / 'module+off' strings -> dict frame -> name."""
        by_module = collections.defaultdict(set)
        parsed = {}
        for frame in frames:
            if frame in self.cache:
                continue
            module, _, offset = frame.rpartition("+")
            try:
                value = int(offset, 16)
            except ValueError:
                self.cache[frame] = frame
                continue
            parsed[frame] = (module, value)
            by_module[module].add(value)
        for module, offsets in by_module.items():
            names = {}
            if module.lower() == "kyty_gpu.dll" and LLVM.exists() and self.module_file(module):
                ordered = sorted(offsets)
                text = "\n".join(hex(o) for o in ordered) + "\n"
                try:
                    pdb = [f"--pdb={self.pdb}"] if self.pdb is not None else []
                    out = subprocess.run([str(LLVM), "--relative-address", "--no-inlines",
                                          f"--obj={self.module_file(module)}"] + pdb, input=text,
                                         capture_output=True, text=True, check=True).stdout
                    blocks = [b for b in out.replace("\r\n", "\n").split("\n\n") if b.strip()]
                    if len(blocks) == len(ordered):
                        for offset, block in zip(ordered, blocks):
                            function = block.strip().splitlines()[0]
                            if function.endswith(")") and "(" in function:
                                depth = 0
                                for i in range(len(function) - 1, -1, -1):
                                    depth += {")": 1, "(": -1}.get(function[i], 0)
                                    if depth == 0:
                                        function = function[:i]
                                        break
                            if function and function != "??":
                                names[offset] = function
                except (subprocess.CalledProcessError, OSError):
                    pass
            elif module.lower().endswith(".prx"):
                table = self.coff_table(module)
                if table is not None:
                    for offset in offsets:
                        i = bisect.bisect_right(table[0], offset) - 1
                        if i >= 0 and offset - table[0][i] < 0x100000:
                            names[offset] = f"{module}!{table[1][i]}"
            for frame, (frame_module, value) in parsed.items():
                if frame_module == module:
                    self.cache[frame] = names.get(value, frame)
        return self.cache


# ---- frames -------------------------------------------------------------------------------------

def load_frames(folder):
    rows = read_csv(folder / "pace.csv")
    waits = read_csv(folder / "pace.csv.waits.csv")
    markers = [num(w, "begin_us") for w in waits if w.get("name", "") == "marker:gpuops-frame"]
    frames = []
    for prev, row in zip(rows, rows[1:]):
        present = num(row, "present_us")
        interval = (present - num(prev, "present_us")) / 1000.0
        if interval <= 0:
            continue
        excluded = any(0 <= present - m <= 100_000 for m in markers)
        fs, pfs = num(row, "framesub_us"), num(prev, "framesub_us")
        cp0, res, ready = num(row, "cpstart_us"), num(row, "reserve_us"), num(row, "ready_us")
        frames.append({
            "start": num(prev, "present_us"), "end": present, "interval": interval, "excluded": excluded,
            "game": (fs - pfs) / 1000.0 if fs and pfs and fs > pfs else None,
            "cp": (res - cp0) / 1000.0 if res and cp0 and res >= cp0 else None,
            "gpu_tail": (ready - res) / 1000.0 if ready and res and ready >= res else None,
            "present_wait": (present - ready) / 1000.0 if ready and present >= ready else None,
            "done_wait": num(row, "donewait_us") / 1000.0,
            "gpu_busy": num(row, "gpu_busy_us") / 1000.0,
            "gpu_idle": num(row, "gpu_idle_us") / 1000.0,
            "vblanks": num(row, "vblank") - num(prev, "vblank"),
        })
    return frames, waits, markers


class Windows:
    """Slow-frame windows [start, end] and typical-frame windows, for classifying timestamps."""

    def __init__(self, frames, threshold):
        self.spans = sorted((f["start"], f["end"], f["interval"] >= threshold) for f in frames if not f["excluded"])
        self.starts = [s[0] for s in self.spans]

    def kind(self, t_us):
        i = bisect.bisect_right(self.starts, t_us) - 1
        if i < 0 or t_us > self.spans[i][1]:
            return None
        return "slow" if self.spans[i][2] else "typical"

    def count(self, kind):
        return sum(1 for s in self.spans if s[2] == (kind == "slow"))

    def duration(self, kind):
        """Total ms of the windows of that kind."""
        return max(1e-9, sum((s[1] - s[0]) / 1000.0 for s in self.spans if s[2] == (kind == "slow")))


def frame_times(frames, threshold):
    kept = [f for f in frames if not f["excluded"]]
    intervals = [f["interval"] for f in kept]
    if not intervals:
        say("no frames in pace.csv")
        return
    span = sum(intervals) / 1000
    say(f"1. frame times: {len(intervals)} frames in {span:.1f} s of included intervals ({len(intervals) / span:.1f} fps), "
        f"{sum(1 for f in frames if f['excluded'])} left out (GPU op profiler frames)")
    say(f"   median {statistics.median(intervals):.1f} ms, p95 {pct(intervals, 0.95):.1f}, p99 {pct(intervals, 0.99):.1f}, "
        f"max {max(intervals):.1f}; over 25 ms {sum(1 for v in intervals if v > 25)}, over 33 ms "
        f"{sum(1 for v in intervals if v > 33.4)}, over 50 ms {sum(1 for v in intervals if v > 50)}")
    slow = [f for f in kept if f["interval"] >= threshold]
    say(f"   slow (>= {threshold:.1f} ms): {len(slow)} frames, {100.0 * len(slow) / len(kept):.1f}%")


def cadence(frames, threshold):
    kept = [f for f in frames if not f["excluded"]]
    if len(kept) < 20:
        return
    idx = [i for i, f in enumerate(kept) if f["interval"] >= threshold]
    say("")
    say("2. cadence")
    if len(idx) >= 3:
        gaps = collections.Counter(b - a for a, b in zip(idx, idx[1:]))
        times = [(kept[b]["end"] - kept[a]["end"]) / 1000.0 for a, b in zip(idx, idx[1:])]
        top = ", ".join(f"{gap} frames x{count}" for gap, count in gaps.most_common(5))
        say(f"   distance between slow frames: {top}; median {statistics.median(times):.0f} ms")
        runs = collections.Counter()
        run = 1
        for a, b in zip(idx, idx[1:]):
            if b == a + 1:
                run += 1
            else:
                runs[run] += 1
                run = 1
        runs[run] += 1
        say("   slow frames in a row: " + ", ".join(f"{k} x{v}" for k, v in sorted(runs.items())))
    values = [f["interval"] for f in kept]
    mean = statistics.fmean(values)
    var = sum((v - mean) ** 2 for v in values)
    if var > 0:
        lags = []
        for lag in range(2, min(240, len(values) // 3)):
            c = sum((values[i] - mean) * (values[i + lag] - mean) for i in range(len(values) - lag)) / var
            lags.append((c, lag))
        lags.sort(reverse=True)
        say("   strongest repeats of the frame times (autocorrelation): "
            + ", ".join(f"every {lag} frames ({c:.2f})" for c, lag in lags[:5]))
        say("   (above ~0.3 is a clear cycle; near 0 means the slow frames come at random)")


def stages(frames, threshold):
    kept = [f for f in frames if not f["excluded"]]
    slow = [f for f in kept if f["interval"] >= threshold]
    typical = [f for f in kept if f["interval"] < threshold]
    if not slow or not typical:
        return
    say("")
    say("3. where the slow frames grow (median ms: typical -> slow)")
    names = {"interval": "frame interval", "game": "game (guest frame to frame)",
             "cp": "command processor (submission to flip)", "gpu_tail": "GPU after the CP's flip",
             "present_wait": "ready to present", "done_wait": "guest waiting in SuspendPoint",
             "gpu_busy": "GPU busy", "gpu_idle": "GPU idle", "vblanks": "vblanks per frame"}
    grow = []
    for key, label in names.items():
        a = [f[key] for f in typical if f[key] is not None]
        b = [f[key] for f in slow if f[key] is not None]
        if not a or not b:
            continue
        ma, mb = statistics.median(a), statistics.median(b)
        say(f"   {label:42s} {ma:7.2f} -> {mb:7.2f}  ({mb - ma:+.2f})")
        if key not in ("interval", "vblanks", "gpu_idle"):
            grow.append((mb - ma, label))
    grow.sort(reverse=True)
    if grow:
        say(f"   grows most: {grow[0][1]} ({grow[0][0]:+.2f} ms)")


def cp_categories(folder, windows):
    rows = read_csv(folder / "cp-frames.csv")
    if not rows:
        return
    say("")
    keys = [k for k in rows[0].keys() if k not in ("t_us",)]
    sums = {"slow": collections.Counter(), "typical": collections.Counter()}
    counts = collections.Counter()
    walls = []
    for row in rows:
        kind = windows.kind(num(row, "t_us"))
        walls.append(num(row, "wall_us") / 1000.0)
        if kind is None:
            continue
        counts[kind] += 1
        for k in keys:
            sums[kind][k] += num(row, k)
    say(f"4. command-processor frames: {len(rows)}, wall median {statistics.median(walls):.2f} ms, p95 "
        f"{pct(walls, 0.95):.2f}, max {max(walls):.2f}")
    if not counts["slow"] or not counts["typical"]:
        say("   (no CP frame inside a slow window)" if not counts["slow"] else "")
        return
    say(f"   per CP frame, typical ({counts['typical']}) -> in slow windows ({counts['slow']}), ms (or count):")
    diffs = []
    for k in keys:
        a = sums["typical"][k] / counts["typical"]
        b = sums["slow"][k] / counts["slow"]
        diffs.append((b - a, k, a, b))
    diffs.sort(reverse=True)
    counted = {"commits", "faults", "protect_calls", "protect_pages", "unprotect_calls", "unprotect_pages"}
    for d, k, a, b in diffs:
        if k.startswith("drain") or k.startswith("side") or k in counted:
            continue
        if abs(d) < 50 and k not in ("wall_us", "loop_us"):
            continue
        say(f"   {k:22s} {a / 1000:7.2f} -> {b / 1000:7.2f}  ({d / 1000:+.2f})")
    for k in ("commits", "faults", "fault_handler_us", "protect_calls", "protect_pages", "protect_us",
              "unprotect_calls", "unprotect_pages", "unprotect_us", "drain.write", "drain.current",
              "drain.unbounded", "drain.other", "drain.cp"):
        a = sums["typical"][k] / counts["typical"]
        b = sums["slow"][k] / counts["slow"]
        if a or b:
            say(f"   {k:22s} {a:9.1f} -> {b:9.1f}")


def counters(folder, windows, top):
    rows = read_csv(folder / "counters.csv")
    if not rows:
        return
    say("")
    sums = {"slow": collections.Counter(), "typical": collections.Counter()}
    for row in rows:
        kind = windows.kind(num(row, "t_us"))
        if kind is not None:
            sums[kind][row["name"]] += num(row, "delta")
    ns, nt = windows.count("slow"), windows.count("typical")
    if not ns or not nt:
        return
    say("5. profiler counters per frame, typical -> slow (largest growth; .ns in ms)")
    diffs = []
    for name in set(sums["slow"]) | set(sums["typical"]):
        scale = 1e6 if name.endswith(".ns") else 1.0
        a = sums["typical"][name] / nt / scale
        b = sums["slow"][name] / ns / scale
        rel = (b - a) / max(abs(a), 1e-9) if a else math.inf
        weight = (b - a) if name.endswith(".ns") else (b - a) / max(a, 1.0)
        diffs.append((weight, name, a, b, rel))
    diffs.sort(reverse=True)
    for weight, name, a, b, rel in diffs[:top]:
        if b <= a:
            break
        say(f"   {name:48s} {a:10.3f} -> {b:10.3f}")


def guest_waits(waits, windows, top):
    rows = [w for w in waits if not w.get("name", "").startswith("marker:")]
    if not rows:
        return
    say("")
    sums = {"slow": collections.Counter(), "typical": collections.Counter()}
    for w in rows:
        kind = windows.kind(num(w, "end_us"))
        if kind is not None:
            sums[kind][w["name"] or f"filter {w['filter']}"] += (num(w, "end_us") - num(w, "begin_us")) / 1000.0
    ns, nt = windows.count("slow"), windows.count("typical")
    if not ns or not nt:
        return
    say("6. guest waits >= 100 us per frame by name, ms, typical -> slow")
    diffs = sorted(((sums["slow"][k] / ns - sums["typical"][k] / nt, k) for k in set(sums["slow"]) | set(sums["typical"])),
                   reverse=True)
    for d, k in diffs[:top]:
        say(f"   {k:48s} {sums['typical'][k] / nt:8.2f} -> {sums['slow'][k] / ns:8.2f}")


def load_stacks(path, symbols):
    stacks = {}
    if not path.exists():
        return stacks
    raw = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line or line.startswith("#"):
            continue
        ident, _, rest = line.partition(" ")
        raw[int(ident)] = rest.split(";")
    names = symbols.name_all({f for frames in raw.values() for f in frames})
    for ident, frames in raw.items():
        stacks[ident] = [names.get(f, f) for f in frames]
    return stacks


def cp_stacks(folder, windows, symbols, top):
    samples = read_csv(folder / "cp-samples.csv")
    if not samples:
        return
    stacks = load_stacks(folder / "cp-stacks.txt", symbols)
    say("")
    incl = {"slow": collections.Counter(), "typical": collections.Counter()}
    leaf = {"slow": collections.Counter(), "typical": collections.Counter()}
    total = collections.Counter()
    for s in samples:
        kind = windows.kind(num(s, "t_us"))
        ident = num(s, "stack")
        if kind is None or ident < 0 or ident not in stacks:
            continue
        total[kind] += 1
        frames = stacks[ident]
        leaf[kind][frames[0]] += 1
        for f in set(frames):
            incl[kind][f] += 1
    if not total["slow"] or not total["typical"]:
        return
    # Shares of the samples, not time per displayed frame: a slow frame spans two vblanks, so every
    # function would seem to double its time.
    say(f"7. CP thread samples: {total['typical']} typical, {total['slow']} in slow windows; share of the "
        f"CP thread's samples (inclusive), typical -> slow; first the functions that grow, then the largest")
    share = {k: {f: 100.0 * c / total[k] for f, c in incl[k].items()} for k in incl}
    rows = []
    for f in set(incl["slow"]) | set(incl["typical"]):
        a, b = share["typical"].get(f, 0.0), share["slow"].get(f, 0.0)
        rows.append((b - a, f, a, b))
    rows.sort(reverse=True)
    for d, f, a, b in rows[:top // 2]:
        if d <= 0.5:
            break
        say(f"   {a:5.1f}% -> {b:5.1f}%  (+{d:.1f})  {f}")
    say("   largest (inclusive):")
    largest = sorted(rows, key=lambda r: r[3], reverse=True)
    for d, f, a, b in [r for r in largest if r[3] < 99.0][:top]:
        say(f"   {a:5.1f}% -> {b:5.1f}%  {f}")
    say("   leaf functions in slow windows (self):")
    for f, c in leaf["slow"].most_common(top // 2):
        say(f"   {100.0 * c / total['slow']:5.1f}%  {f}")


def threads(folder, windows, symbols, top):
    samples = read_csv(folder / "thread-samples.csv")
    if not samples:
        return
    names = {num(r, "tid"): r.get("name", "") for r in read_csv(folder / "thread-samples-threads.csv")}
    interval = 4.0
    info = folder / "info.txt"
    if info.exists():
        m = re.search(r"thread_sample_ms (\d+(?:\.\d+)?)", info.read_text(errors="replace"))
        if m:
            interval = float(m.group(1))
    # A round (suspending every thread) takes time too: the real period is the run's length over its
    # rounds ("pid N, S s, R rounds of I ms").
    summary = folder / "threads.txt"
    if summary.exists():
        m = re.search(r"pid \d+, ([\d.]+) s, (\d+) rounds", summary.read_text(errors="replace"))
        if m and int(m.group(2)) > 0:
            interval = 1000.0 * float(m.group(1)) / int(m.group(2))
    raw = {}
    path = folder / "thread-samples-stacks.txt"
    if path.exists():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            ident, _, rest = line.partition(" ")
            if ident.isdigit():
                raw[int(ident)] = rest.split(";")
    # The CP thread's id (cp-stacks.txt header), for naming it.
    cp_tid = None
    cp_header = folder / "cp-stacks.txt"
    if cp_header.exists():
        m = re.search(r"tid=(\d+)", cp_header.read_text(errors="replace").split("\n", 1)[0])
        if m:
            cp_tid = int(m.group(1))
    busy = {"slow": collections.Counter(), "typical": collections.Counter()}
    by_thread = collections.defaultdict(collections.Counter)
    modules = collections.defaultdict(collections.Counter)
    for s in samples:
        tid = num(s, "tid")
        frames = raw.get(num(s, "stack"))
        if frames:
            modules[tid][frames[0].rpartition("+")[0]] += 1
        kind = windows.kind(num(s, "t_us"))
        if kind is None:
            continue
        busy[kind][tid] += 1
        if kind == "slow":
            by_thread[tid][num(s, "stack")] += 1
    ns, nt = windows.count("slow"), windows.count("typical")
    if not ns or not nt:
        return

    def label(tid):
        name = names.get(tid, "")
        if tid == cp_tid:
            name = (name + " (command processor)").strip()
        mix = modules.get(tid)
        if mix:
            module, count = mix.most_common(1)[0]
            name += f" [{module} {100.0 * count / sum(mix.values()):.0f}%]"
        return name

    say("")
    say(f"8. running threads (samples every {interval:g} ms; a thread in a system call counts as waiting): "
        f"share of wall time running, typical -> slow windows, by the busiest; [module it mostly runs in]")
    ws, wt = windows.duration("slow"), windows.duration("typical")
    rows = []
    for tid in set(busy["slow"]) | set(busy["typical"]):
        if names.get(tid, "") in ("Kyty.CpSampler", "Kyty.Capture"):
            continue
        a = 100.0 * busy["typical"][tid] * interval / wt
        b = 100.0 * busy["slow"][tid] * interval / ws
        rows.append((max(a, b), tid, a, b))
    rows.sort(reverse=True)
    for _, tid, a, b in rows[:top]:
        say(f"   {a:5.0f}% -> {b:5.0f}%  thread {tid} {label(tid)}")
    rows.sort(key=lambda r: r[3] - r[2], reverse=True)
    if rows and rows[0][3] > rows[0][2]:
        tid = rows[0][1]  # the thread whose share grew most
        wanted = {f for ident in by_thread[tid] for f in raw.get(ident, [])[:3]}
        named = symbols.name_all(wanted)
        leaves = collections.Counter()
        for ident, count in by_thread[tid].items():
            frames = raw.get(ident, ["?"])
            leaves[" <- ".join(named.get(f, f) for f in frames[:3])] += count
        total = sum(by_thread[tid].values())
        say(f"   thread {tid} {names.get(tid, '')} in slow windows, top locations (leaf <- 2 stack values):")
        for where, count in leaves.most_common(top // 2):
            say(f"   {100.0 * count / total:5.1f}%  {where}")


def verdict(folder, frames):
    """Which stage needs more than the display's frame. A stage over the budget makes frames
    alternate between one and two vblanks (a regular cadence of slow frames) without any spike."""
    kept = [f for f in frames if not f["excluded"]]
    # Over all frames, not frame by frame: a picture shown when it is ready (KYTY_PRESENT_WHEN_READY) falls
    # between two steps of the vblank clock, so one frame's count says little about its length.
    vblanks = sum(f["vblanks"] for f in kept)
    if vblanks <= 0:
        say("")
        say("10. verdict unavailable (no measured vblank period)")
        return
    budget = sum(f["interval"] for f in kept) / vblanks
    stages = []
    cp_rows = read_csv(folder / "cp-frames.csv")
    if cp_rows:
        busy = [(num(r, "wall_us") - num(r, "idle") - num(r, "blocked")) / 1000.0 for r in cp_rows]
        stages.append((statistics.median(busy), pct(busy, 0.9), "the command processor (busy time per CP frame)"))
    gpu = [f["gpu_busy"] for f in kept if f["gpu_busy"] > 0 and f["interval"] < 1.5 * budget]
    if gpu:
        stages.append((statistics.median(gpu), pct(gpu, 0.9), "the GPU (busy time per frame under 1.5 vblanks)"))
    game = [f["game"] for f in kept if f["game"] is not None]
    say("")
    say("10. verdict")
    for median, p90, label in stages:
        say(f"   {label}: median {median:.1f} ms, p90 {p90:.1f} ms (frame budget {budget:.1f} ms)")
    if game:
        say(f"   the game's frame-to-frame pace: median {statistics.median(game):.1f} ms (set by the slowest stage)")
    over = sorted((s for s in stages if s[0] > budget * 1.02), reverse=True)
    near = sorted((s for s in stages if s[1] > budget), reverse=True)
    if over:
        say(f"   -> {over[0][2].split(' (')[0]} exceeds one vblank on a median frame.")
    elif near:
        say(f"   -> {near[0][2].split(' (')[0]} goes over budget on its slower frames (p90): those frames slip a "
            f"vblank. Sections 4-8 show what grows in them.")
    elif game and statistics.median(game) > budget * 1.02:
        say("   -> neither the command processor nor the GPU is over budget: the game's own threads or a wait set "
            "the pace (sections 6 and 8).")
    else:
        say("   -> no stage is over budget on a typical frame: the slow frames are spikes (sections 4-8).")


def compute_segments(directory, summary_rows, pass_runs, per_frame, top):
    """Attribute each segment.compute stamp once to the set of shaders that shared it."""
    times, dispatches = collections.Counter(), collections.Counter()
    frames = 0
    for capture in sorted(pass_runs, key=int):
        run = [r for r in summary_rows if r["capture"] == capture]
        totals = {r["key"]: r for r in run if r["section"] == "totals"}
        if any(num(totals.get(key, {}), "count") for key in ("truncated", "overflow_ops", "unavailable_stamps")):
            continue
        path = directory / f"gpuops-{totals['pass_stamps']['flip']}.csv"
        if not path.is_file():
            continue
        # Boundaries and cb_begin are explicit rows. Emulator dispatches end in a
        # different segment. With multiple shaders the stamp measures their combined time.
        shaders = collections.Counter()
        run_times, run_dispatches = collections.Counter(), collections.Counter()
        segments = 0
        with path.open(encoding="utf-8", errors="replace", newline="") as stream:
            for row in csv.DictReader(stream):
                if row.get("category") == "dispatch":
                    shaders[row.get("shaders") or "unknown"] += 1
                    continue
                if row.get("site") == "segment.compute" and row.get("delta_ns") and shaders:
                    key = tuple(sorted(shaders))
                    run_times[key] += int(row["delta_ns"])
                    run_dispatches[key] += shaders.total()
                    segments += 1
                shaders.clear()
        expected = next((r for r in run if r["section"] == "scope" and r["key"] == "segment.compute"), None)
        if expected and (segments != num(expected, "count") or run_times.total() != num(expected, "gpu_ns")):
            continue  # Partial detail files would understate the per-frame cost.
        times.update(run_times)
        dispatches.update(run_dispatches)
        frames += len(per_frame.get(capture, {})) or 1
    if times:
        say(f"   compute segments by shader set, {frames} pass-stamped frames (ms and dispatches per frame):")
        for shaders, ns in times.most_common(top):
            say(f"     {ns / frames / 1e6:7.3f} ms  x{dispatches[shaders] / frames:7.1f}  " + " + ".join(shaders))


def gpu_passes(folder, top):
    summary = folder / "gpuops" / "gpuops-summary.csv"
    if not summary.exists():
        return
    rows = read_csv(summary)
    if not rows:
        return
    # Each capture covers one or more consecutive frames (section "frame": key = frame index).
    per_frame = collections.defaultdict(dict)  # capture -> {frame: ms}
    pass_runs = set()  # runs with pass stamps; the others stamp every op (timed per draw and dispatch)
    for r in rows:
        if r["section"] == "frame" and r.get("gpu_ns"):
            per_frame[r["capture"]][int(r["key"])] = num(r, "gpu_ns") / 1e6
        if r["section"] == "totals" and r["key"] == "pass_stamps" and r.get("count") == "1":
            pass_runs.add(r["capture"])
    captures = {r["capture"] for r in rows}
    op_runs = captures - pass_runs

    def frames_of(group):
        return sum(len(per_frame[c]) if c in per_frame else 1 for c in group)

    def by_key(section, group, nframes, limit):
        sums, counts = collections.Counter(), collections.Counter()
        for r in rows:
            if r["capture"] in group and r["section"] == section and r.get("gpu_ns"):
                sums[r["key"]] += num(r, "gpu_ns")
                counts[r["key"]] += num(r, "count")
        if sum(sums.values()) <= 0:
            return False
        say(f"   by {section}:")
        for key, ns in sums.most_common(limit):
            if ns <= 0:
                break
            say(f"     {ns / nframes / 1e6:7.2f} ms  x{counts[key] / nframes:7.1f}  {key[:110]}")
        return True

    # Pass-stamped runs keep the GPU's overlap (frame and pass times close to an unprofiled frame);
    # op-stamped runs time each draw and dispatch, so they name the costly shaders, with totals that run high.
    main = pass_runs or captures
    nframes = frames_of(main)
    say("")
    say(f"9. GPU time of {nframes} measured frames in {len(main)} "
        f"{'pass-stamped ' if pass_runs else ''}runs (gpuops/), mean ms per frame by key; details in {summary}")
    for section in ("category", "scope", "render_target", "pipeline"):
        by_key(section, main, nframes, top // 2 if section != "category" else top)
    compute_segments(summary.parent, rows, pass_runs, per_frame, top)
    if pass_runs and op_runs:
        n_op = frames_of(op_runs)
        say(f"   per draw and dispatch, from {n_op} frames in {len(op_runs)} op-stamped runs (each op stamped, so "
            f"overlap is lost and totals run high; the order is what counts):")
        by_key("scope", op_runs, n_op, top // 2)
        by_key("pipeline", op_runs, n_op, top)
    runs = {c: v for c, v in per_frame.items() if len(v) >= 3}
    if not runs:
        return
    say("   GPU ms of consecutive frames, per run (ops = op-stamped):")
    for c in sorted(runs, key=int):
        mode = "ops" if pass_runs and c in op_runs else "   "
        say(f"     run {c:>3} {mode}: " + " ".join(f"{runs[c][f]:5.1f}" for f in sorted(runs[c])))
    if pass_runs:
        runs = {c: v for c, v in runs.items() if c in pass_runs} or runs
    # What the heaviest frame of each run has more than the run's other frames (mean over runs).
    for section, label in (("frame_target", "render target (whole passes)"), ("frame_scope", "scope")):
        extra = collections.Counter()
        for c, times in runs.items():
            heavy = max(times, key=times.get)
            values = collections.defaultdict(lambda: collections.Counter())
            for r in rows:
                if r["capture"] == c and r["section"] == section and r.get("gpu_ns"):
                    frame, key = r["key"].split("|", 1)
                    values[key][int(frame)] += num(r, "gpu_ns") / 1e6
            others = [f for f in times if f != heavy]
            for key, by in values.items():
                extra[key] += (by[heavy] - sum(by[f] for f in others) / len(others)) / len(runs)
        say(f"   the heaviest frame of a run against its other frames, by {label} (ms):")
        for key, ms in extra.most_common(top // 2):
            if ms < 0.1:
                break
            say(f"     +{ms:5.2f}  {key[:110]}")


def lockstep_reads(folder, top, waits, frames):
    """The sequencer's lockstep reads (lockstep-reads.csv): GPU-touched guest memory read by the command
    stream; each one stops the sequencer until the command processor catches up."""
    rows = read_csv(folder / "lockstep-reads.csv")
    if not rows:
        return
    marks = {r["name"]: num(r, "begin_us") for r in waits if r.get("name") in
             ("marker:capture-start", "marker:capture-end")}
    span_us = marks.get("marker:capture-end", 0) - marks.get("marker:capture-start", 0)
    if len(marks) != 2 or span_us <= 0:
        span_us = frames[-1]["end"] - frames[0]["start"]
    seconds = span_us / 1e6
    say("")
    say(f"11. lockstep reads (the command stream read GPU-touched memory, the sequencer stopped): {len(rows)}, "
        f"{len(rows) / seconds:.2f}/s over {seconds:.1f} s")
    kinds = collections.Counter((r["what"], r["mark_source"], r.get("mark_overlaps_read", "")) for r in rows)
    for (what, source, overlaps), n in kinds.most_common(top // 2):
        where = {"1": "on the bytes read", "0": "elsewhere on the page"}.get(overlaps, "")
        say(f"   {n:7d}  {what:14s} page first marked by {source} {where}")
    if rows and "last_age_ms" in rows[0]:
        # Whether the GPU side marks these pages again while the capture runs: a recent mark on the bytes
        # read is a real GPU-to-command-stream dependency; none since the capture began is a stale mark.
        buckets = collections.Counter()
        for r in rows:
            if not r["last_age_ms"]:
                buckets["not marked again during the capture"] += 1
                continue
            age = float(r["last_age_ms"])
            where = "on the bytes read" if r["last_overlaps_read"] == "1" else "elsewhere on the page"
            span = "< 1 frame" if age < 17 else "< 10 frames" if age < 167 else ">= 10 frames"
            buckets[f"marked again {span} before, {where}"] += 1
        say("   latest mark on the pages read:")
        for key, n in buckets.most_common():
            say(f"   {n:7d}  {100.0 * n / len(rows):5.1f}%  {key}")
    ranges = collections.Counter()
    info = {}
    for r in rows:
        key = (r["mark_begin"], r["mark_end"])
        ranges[key] += 1
        info[key] = (r["mark_source"], r["mark_age_ms"])
    say("   by the first mark's range (begin..end, size, source, age at read):")
    for (b, e), n in ranges.most_common(top // 2):
        size = int(e, 16) - int(b, 16) if b.startswith("0x") and e.startswith("0x") else 0
        src, age = info[(b, e)]
        say(f"   {n:7d}  {b}..{e} {size / 1024:9.1f} KB  {src}, {float(age) / 1000:.1f} s before")
    addresses = collections.Counter(int(r["address"], 16) >> 12 for r in rows)
    say(f"   distinct pages read: {len(addresses)}; busiest: " +
        ", ".join(f"0x{p << 12:x} x{n}" for p, n in addresses.most_common(6)))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder")
    parser.add_argument("--slow-ms", type=float, default=0.0)
    parser.add_argument("--top", type=int, default=16)
    parser.add_argument("--run", default=r"C:\fbx\run-hybrid")
    args = parser.parse_args()
    folder = pathlib.Path(args.folder)
    if args.folder == "latest":
        caps = sorted((pathlib.Path(args.run) / "captures").glob("cap-*"))
        if not caps:
            sys.exit("no capture")
        folder = caps[-1]
    if not (folder / "pace.csv").exists():
        sys.exit(f"{folder}: no pace.csv")
    say(f"capture {folder}")
    frames, waits, markers = load_frames(folder)
    intervals = [f["interval"] for f in frames if not f["excluded"]]
    if not intervals:
        sys.exit("no frames")
    threshold = args.slow_ms or 1.5 * statistics.median(intervals)
    windows = Windows(frames, threshold)
    symbols = Symbols(args.run, folder)
    frame_times(frames, threshold)
    cadence(frames, threshold)
    stages(frames, threshold)
    cp_categories(folder, windows)
    counters(folder, windows, args.top)
    guest_waits(waits, windows, args.top)
    cp_stacks(folder, windows, symbols, args.top)
    threads(folder, windows, symbols, args.top)
    gpu_passes(folder, args.top)
    verdict(folder, frames)
    lockstep_reads(folder, args.top, waits, frames)
    (folder / "report.txt").write_text("\n".join(OUT) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
