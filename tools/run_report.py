"""Every hitch of a whole-run profile, and what caused it (Kyty common/perfCapture.h, KYTY_RUN_PROFILE).

Usage: py -3 -I tools/run_report.py <profile folder | latest> [--hitch-ms MS] [--segment S] [--list N]
                                    [--run DIR]

<profile folder> is run-hybrid/profiles/run-<date>-<time> (profile-run.cmd), "latest" the newest one. An
F12 capture folder works too (20 s instead of the whole run). The report goes to stdout and to
<folder>/report.txt:

  1. whole run       frame times, hitches a minute, time lost to hitches, stalls (frames of 1 s or more,
                     loading screens and the like, kept apart)
  2. timeline        per segment: game fps, median, p95, worst frame, hitches, time lost, player marks
  3. causes          the hitches grouped by cause, ranked by the time they cost (frame time minus the
                     pace around it), with the functions inside each cause; then by frame stage only
  4. hitches         each hitch (the worst --list when there are more): the stage that grew (game,
                     command processor, GPU, present), the command thread's categories that grew, the
                     profiler counters that fired, the guest's waits, the threads busier than usual and
                     their top functions, the command thread's functions that grew
  5. stalls          the same for frames of 1 s or more
  6. player marks    the hitches of the 3 s before each F12
  7. steady cost     what limits the frame rate outside hitches: the slowest segments' frames by stage,
                     the command thread's categories and functions over the whole run, threads.txt
  8. slow faults     game threads that waited in a page fault (reads and writes of memory the GPU owns), by
                     game code, thread and GPU program (slow-faults.csv)
  9. other programs  what the rest of the PC took: processors in use, the command thread's core shared with
                     other programs, which ones (other-programs.csv)

Hitch rule (the game's, perfCapture.cpp), on the game's frame time (pace.csv framesub_us, submission to
submission; before Kyty 0063 the presents came in steps of a 60 Hz clock, 16.7/33.4 ms at a steady rate):
frame >= max(1.4 x pace, pace + 8 ms), pace = mean of the previous 61 frame times, each clipped to 2.5 x
their median; or frame >= --hitch-ms. A slow scene is not a hitch: the pace follows it within a second or
two; section 7 is about those.
"""
import argparse
import bisect
import collections
import csv
import pathlib
import re
import statistics
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from capture_report import Symbols, load_stacks, pct  # noqa: E402  (our own tools folder)

OUT = []
RECENT, RECENT_MIN, CLIP, FACTOR, FLOOR_MS, LEAD_MS = 61, 15, 2.5, 1.4, 8.0, 50.0
STALL_MS = 1000.0
STAGES = (("game", "game"), ("cp", "command processor"), ("gpu_tail", "GPU after the flip"),
          ("present_wait", "present wait"), ("done_wait", "guest done-wait"), ("gpu_busy", "GPU busy"))
# The stages a hitch is blamed on: the frame's chain (game -> command processor -> GPU tail). GPU busy
# and the present wait grow in any frame that spans one more vblank, as a consequence.
CHAIN = ("game", "cp", "gpu_tail", "done_wait")
# Command-thread categories that mean it waited for the game, not worked.
CP_WAITING = {"idle", "blocked", "starved", "loop_us", "wall_us"}
SYSTEM = re.compile(r"(?i)^(ntdll|kernelbase|kernel32|ucrtbase|msvcp140|vcruntime140|win32u|user32)\.dll\+")


def say(text=""):
    OUT.append(text)
    print(text)


def rows_of(path):
    """(header -> index, list of rows as string lists); empty when missing."""
    if not path.exists():
        return {}, []
    with open(path, encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.reader(f)
        try:
            header = next(reader)
        except StopIteration:
            return {}, []
        col = {name: i for i, name in enumerate(header)}
        return col, [r for r in reader if len(r) == len(header)]


def to_int(text):
    try:
        return int(text)
    except ValueError:
        try:
            return int(float(text))
        except ValueError:
            return 0


# ---- frames and hitches --------------------------------------------------------------------------

def load_frames(folder):
    col, rows = rows_of(folder / "pace.csv")
    if not rows:
        return []
    wcol, wrows = rows_of(folder / "pace.csv.waits.csv")
    gpuops = sorted(to_int(r[wcol["begin_us"]]) for r in wrows if r[wcol["name"]] == "marker:gpuops-frame") if wrows else []

    def g(r, k):
        return to_int(r[col[k]]) if k in col else 0

    frames = []
    for prev, row in zip(rows, rows[1:]):
        start, end = g(prev, "present_us"), g(row, "present_us")
        if end <= start:
            continue
        i = bisect.bisect_right(gpuops, end) - 1
        fs, pfs, cp0, res, ready = g(row, "framesub_us"), g(prev, "framesub_us"), g(row, "cpstart_us"), g(row, "reserve_us"), g(row, "ready_us")
        game = (fs - pfs) / 1000.0 if fs and pfs and fs > pfs else None
        frames.append({
            # start/end/interval: the presents; frame: the game's frame time (submission to submission),
            # what hitches are judged on; begin: the window of evidence starts at the previous submission.
            "start": start, "end": end, "interval": (end - start) / 1000.0, "frame": game,
            "begin": pfs if game is not None else start,
            "excluded": i >= 0 and end - gpuops[i] <= 100_000,
            "game": game,
            "cp": (res - cp0) / 1000.0 if res and cp0 and res >= cp0 else None,
            "gpu_tail": (ready - res) / 1000.0 if ready and res and ready >= res else None,
            "present_wait": (end - ready) / 1000.0 if ready and end >= ready else None,
            "done_wait": g(row, "donewait_us") / 1000.0,
            "gpu_busy": g(row, "gpu_busy_us") / 1000.0,
        })
    return frames


def mark_hitches(frames, hitch_ms):
    """Sets f["pace"] (clipped mean of the previous RECENT game frame times), f["hitch"] (the game's rule)
    and f["excess"] (frame time minus pace). Frames without a game frame time are never hitches."""
    recent = collections.deque()
    ordered = []
    for f in frames:
        pace = None
        if len(ordered) >= RECENT_MIN:
            clip = ordered[len(ordered) // 2] * CLIP  # element n/2, as the game (nth_element)
            pace = sum(min(v, clip) for v in recent) / len(recent)
        f["pace"] = pace
        value = f["frame"]
        if value is None or f["excluded"]:
            f["hitch"], f["excess"] = False, 0.0
            continue
        if hitch_ms:
            f["hitch"] = value >= hitch_ms
        else:
            f["hitch"] = pace is not None and value >= FACTOR * pace and value >= pace + FLOOR_MS
        f["excess"] = max(0.0, value - pace) if pace is not None else 0.0
        recent.append(value)
        bisect.insort(ordered, value)
        if len(recent) > RECENT:
            ordered.pop(bisect.bisect_left(ordered, recent.popleft()))


class Timed:
    """Rows sorted by time for range queries."""

    def __init__(self, items):
        self.items = sorted(items, key=lambda x: x[0])
        self.times = [x[0] for x in self.items]

    def between(self, begin, end):
        return self.items[bisect.bisect_left(self.times, begin):bisect.bisect_right(self.times, end)]


# ---- evidence per window ---------------------------------------------------------------------------

class Evidence:
    def __init__(self, folder, frames, symbols):
        self.folder, self.symbols = folder, symbols
        self.hitch_spans = Timed((f["begin"], f["end"]) for f in frames if f["hitch"])
        self.typical = Timed((f["end"], f) for f in frames if not f["hitch"] and not f["excluded"])
        self.load_cp_frames()
        self.load_counters()
        self.load_waits()
        self.load_cp_samples()
        self.load_thread_samples()

    def in_hitch(self, t):
        i = bisect.bisect_right(self.hitch_spans.times, t) - 1
        return i >= 0 and t <= self.hitch_spans.items[i][1]

    # typical frames around t: stage medians
    def baseline_stages(self, t):
        near = [f for _, f in self.typical.between(t - 5_000_000, t + 5_000_000)]
        out = {}
        for key, _ in STAGES:
            values = [f[key] for f in near if f[key] is not None]
            out[key] = statistics.median(values) if values else None
        return out

    # command-processor frames
    def load_cp_frames(self):
        col, rows = rows_of(self.folder / "cp-frames.csv")
        self.cp_cats = []
        self.cp = Timed([])
        if not rows:
            return
        names = list(col)
        first, last = names.index("wall_us"), names.index("commits") if "commits" in names else len(names)
        self.cp_cats = names[first:last]
        idx = [col[n] for n in self.cp_cats]
        self.cp = Timed((to_int(r[col["t_us"]]), [to_int(r[i]) for i in idx]) for r in rows)

    def cp_excess(self, begin, end):
        """Per category: ms in the window's CP frames minus typical CP frames (around it) as many times."""
        inside = self.cp.between(begin + 1, end)
        if not inside:
            return []
        near = [v for t, v in self.cp.between(begin - 5_000_000, end + 5_000_000) if not self.in_hitch(t)]
        if not near:
            return []
        n = len(inside)
        out = []
        for i, name in enumerate(self.cp_cats):
            got = sum(v[i] for _, v in inside)
            typ = sum(v[i] for v in near) / len(near) * n
            out.append(((got - typ) / 1000.0, name, got / 1000.0))
        out.sort(reverse=True)
        return out

    # profiler counters
    def load_counters(self):
        self.counters = collections.defaultdict(dict)
        col, rows = rows_of(self.folder / "counters.csv")
        for r in rows:
            self.counters[to_int(r[col["t_us"]])][r[col["name"]]] = to_int(r[col["delta"]])
        self.sums = []  # (t_us, frames, {name: delta})
        col, rows = rows_of(self.folder / "counters-10s.csv")
        blocks = collections.OrderedDict()
        for r in rows:
            t = to_int(r[col["t_us"]])
            blocks.setdefault(t, [to_int(r[col["frames"]]), {}])[1][r[col["name"]]] = to_int(r[col["delta"]])
        self.sums = Timed((t, v[0], v[1]) for t, v in blocks.items())
        if not self.sums.items and self.counters:
            # An F12 capture: every frame has its row; the typical rate is the non-hitch frames' mean.
            total, frames = collections.Counter(), 0
            for t, values in self.counters.items():
                if not self.in_hitch(t - 1):
                    total.update(values)
                    frames += 1
            self.sums = Timed([(0, max(1, frames), dict(total))])
            self.sums_global = True
        else:
            self.sums_global = False

    def counter_rates(self, t):
        if not self.sums.items:
            return {}
        if self.sums_global:
            _, frames, values = self.sums.items[0]
        else:
            i = min(bisect.bisect_left(self.sums.times, t), len(self.sums.items) - 1)
            _, frames, values = self.sums.items[i]
        return {k: v / max(1, frames) for k, v in values.items()}

    def counter_notes(self, t_end, scale):
        """Counters of the frame ending at t_end well above a typical frame's, the typical value scaled by
        `scale` (the frame's length in typical frames: counters that follow time do not stand out)."""
        values = self.counters.get(t_end)
        if values is None:
            for dt in (-1, 1, -2, 2):
                values = self.counters.get(t_end + dt)
                if values is not None:
                    break
        if not values:
            return []
        rates = self.counter_rates(t_end)
        notes = []
        for name, v in values.items():
            base = rates.get(name, 0.0) * scale
            if name.endswith(".ns"):
                extra = (v - base) / 1e6
                if extra >= 1.0 and v >= 2 * base:
                    notes.append((extra, f"{name[:-3]} {v / 1e6:.1f} ms (typ {base / 1e6:.1f})"))
            elif name.endswith(".calls"):
                continue
            elif v - base >= 2 and v >= 4 * base:
                notes.append(((v - base) / max(base, 0.5), f"{name} {v} (typ {base:.1f})"))
        notes.sort(reverse=True)
        return [n for _, n in notes]

    # guest waits (pace.csv.waits.csv)
    def load_waits(self):
        col, rows = rows_of(self.folder / "pace.csv.waits.csv")
        waits, self.marks = [], []
        for r in rows:
            name = r[col["name"]]
            b, e = to_int(r[col["begin_us"]]), to_int(r[col["end_us"]])
            if name == "marker:player-mark":
                self.marks.append(b)
            elif not name.startswith("marker:"):
                waits.append((e, b, name or f"filter {r[col['filter']]}"))
        self.waits = Timed(waits)

    def wait_sums(self, begin, end):
        out = collections.Counter()
        for e, b, name in self.waits.between(begin, end + 10_000_000):
            if b < end and e > begin:
                out[name] += (min(e, end) - max(b, begin)) / 1000.0
        return out

    def waits_in(self, begin, end):
        """Guest waits in the window beyond what typical frames around it wait, scaled to its length (ms)."""
        got = self.wait_sums(begin, end)
        if not got:
            return []
        near = [f for _, f in self.typical.between(begin - 5_000_000, end + 5_000_000)][:60]
        typ, typ_ms = collections.Counter(), 0.0
        for f in near:
            typ.update(self.wait_sums(f["start"], f["end"]))
            typ_ms += f["interval"]
        span = (end - begin) / 1000.0
        out = []
        for name, ms in got.items():
            expected = typ[name] / typ_ms * span if typ_ms else 0.0
            if ms - expected >= 2.0:
                out.append((ms, ms - expected, name))
        out.sort(key=lambda x: -x[1])
        return out

    # command-thread samples
    def load_cp_samples(self):
        self.cp_stacks = load_stacks(self.folder / "cp-stacks.txt", self.symbols)
        col, rows = rows_of(self.folder / "cp-samples.csv")
        self.cp_samples = Timed((to_int(r[0]), to_int(r[1])) for r in rows) if rows else Timed([])
        # Whole run outside hitches: inclusive share per function.
        counts = collections.Counter(s for t, s in self.cp_samples.items if s >= 0 and not self.in_hitch(t))
        self.cp_base_total = sum(counts.values())
        self.cp_base_incl = collections.Counter()
        self.cp_base_self = collections.Counter()
        for ident, n in counts.items():
            frames = self.cp_stacks.get(ident)
            if not frames:
                continue
            self.cp_base_self[first_named(frames)] += n
            for f in set(frames):
                self.cp_base_incl[f] += n

    def cp_growth(self, begin, end):
        """The command thread's function that grew most in the window (deepest of the near-ties)."""
        counts = collections.Counter(s for _, s in self.cp_samples.between(begin, end) if s >= 0)
        total = sum(counts.values())
        if total < 5 or not self.cp_base_total:
            return None
        incl, depth = collections.Counter(), collections.defaultdict(float)
        for ident, n in counts.items():
            frames = self.cp_stacks.get(ident, [])
            seen = set()
            for i, f in enumerate(frames):
                if f in seen:
                    continue
                seen.add(f)
                incl[f] += n
                depth[f] += n * (len(frames) - i)
        growth = []
        for f, n in incl.items():
            share = 100.0 * n / total
            base = 100.0 * self.cp_base_incl.get(f, 0) / self.cp_base_total
            growth.append((share - base, f, share, base, depth[f] / n))
        growth.sort(reverse=True)
        if not growth or growth[0][0] < 10.0:
            return None
        top = growth[0][0]
        # The deepest of the near-ties, but not a Windows frame (a wait or a lock: its caller says more).
        near = [g for g in growth if g[0] >= 0.6 * top]
        named = [g for g in near if not SYSTEM.match(g[1])] or near
        return max(named, key=lambda g: g[4])

    # all threads (thread sampler; windows only in a run profile)
    def load_thread_samples(self):
        col, rows = rows_of(self.folder / "thread-samples.csv")
        self.th = Timed((to_int(r[0]), to_int(r[1]), to_int(r[2])) for r in rows) if rows else Timed([])
        self.th_names = {}
        tcol, trows = rows_of(self.folder / "thread-samples-threads.csv")
        for r in trows:
            self.th_names[to_int(r[tcol["tid"]])] = r[tcol["name"]]
        cp_header = self.folder / "cp-stacks.txt"
        if cp_header.exists():
            with open(cp_header, encoding="utf-8", errors="replace") as f:
                m = re.search(r"tid=(\d+)", f.readline())
            if m:
                tid = int(m.group(1))
                self.th_names[tid] = (self.th_names.get(tid, "") + " (command processor)").strip()
        self.th_raw = {}
        path = self.folder / "thread-samples-stacks.txt"
        if path.exists():
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                ident, _, rest = line.partition(" ")
                if ident.isdigit():
                    self.th_raw[int(ident)] = rest.split(";")
        self.th_period = 5.0
        info = self.folder / "info.txt"
        if info.exists():
            m = re.search(r"thread_sample_ms ([\d.]+)", info.read_text(errors="replace"))
            if m:
                self.th_period = float(m.group(1))
        summary = self.folder / "threads.txt"
        if summary.exists():
            m = re.search(r"pid \d+, ([\d.]+) s, (\d+) rounds", summary.read_text(errors="replace"))
            if m and int(m.group(2)) > 0:
                self.th_period = 1000.0 * float(m.group(1)) / int(m.group(2))
        # Baseline: busy share per thread in the baseline windows (windows.csv), else in typical frames.
        wcol, wrows = rows_of(self.folder / "windows.csv")
        spans = [(to_int(r[wcol["begin_us"]]), to_int(r[wcol["end_us"]])) for r in wrows if r[wcol["kind"]] == "baseline"]
        if not spans:
            spans = [(f["start"], f["end"]) for _, f in self.typical.items]
        self.th_base = Timed((b, e) for b, e in spans)

    def thread_busy(self, begin, end):
        busy, stacks = collections.Counter(), collections.defaultdict(collections.Counter)
        for t, tid, stack in self.th.between(begin, end):
            busy[tid] += self.th_period
            stacks[tid][stack] += 1
        return busy, stacks

    def thread_excess(self, begin, end):
        """Threads busier in the window than in baseline windows around it (ms), with their top functions."""
        busy, stacks = self.thread_busy(begin, end)
        if not busy:
            return []
        near = self.th_base.between(begin - 30_000_000, end + 30_000_000) or self.th_base.items
        base_busy, base_ms = collections.Counter(), 0.0
        for b, e in near[:200]:
            got, _ = self.thread_busy(b, e)
            base_busy.update(got)
            base_ms += (e - b) / 1000.0
        span = (end - begin) / 1000.0
        out = []
        for tid, ms in busy.items():
            expected = base_busy[tid] / base_ms * span if base_ms else 0.0
            if ms - expected >= max(4.0, 2 * self.th_period):
                out.append((ms - expected, tid, ms, expected))
        out.sort(reverse=True)
        result = []
        for extra, tid, ms, expected in out[:3]:
            top = stacks[tid].most_common(3)
            wanted = {f for ident, _ in top for f in self.th_raw.get(ident, [])[:2]}
            named = self.symbols.name_all(wanted)
            where = []
            total = sum(stacks[tid].values())
            for ident, n in top[:2]:
                frames = self.th_raw.get(ident, ["?"])
                where.append(f"{100 * n // total}% {' <- '.join(short(named.get(f, f), 70) for f in frames[:2])}")
            # The group key inside a cause: the top stack's first frame outside the Windows DLLs.
            key = short(first_named([named.get(f, f) for f in self.th_raw.get(top[0][0], ["?"])[:2]]), 90)
            result.append((extra, tid, self.th_names.get(tid, f"thread {tid}") or f"thread {tid}", ms, where, key))
        return result


def short(name, width=60):
    """A readable function name: no template arguments, no class/struct words, no Libs::Graphics::."""
    out, depth = [], 0
    for ch in name:
        if ch == "<":
            depth += 1
            if depth == 1:
                out.append("<>")
        elif ch == ">" and depth:
            depth -= 1
        elif not depth:
            out.append(ch)
    name = re.sub(r"\b(class|struct) |`[^']*'|::<lambda_\d+>", "", "".join(out))
    name = re.sub(r"\b(Libs::Graphics::|Libs::)", "", name)
    return name if len(name) <= width else name[:width - 1] + "~"


def first_named(frames):
    """The first frame outside the Windows DLLs (a wait's or a lock's caller), marked when it was not the leaf."""
    for i, f in enumerate(frames):
        if not SYSTEM.match(f):
            return f if i == 0 else f"{f} (in {frames[0].split('+')[0]})"
    return frames[0] if frames else "?"


def analyse(f, ev):
    """Evidence and a cause label for one hitch frame."""
    begin, end = f["begin"], f["end"]  # the previous frame's submission to this frame's present
    base = ev.baseline_stages(end)
    grew = []
    for key, label in STAGES:
        if f[key] is not None and base.get(key) is not None:
            grew.append((f[key] - base[key], key, label))
    grew.sort(reverse=True)
    chain = {key: (d, key, label) for d, key, label in grew if key in CHAIN}
    stage = max(chain.values(), default=None)
    if stage is not None and stage[0] < 1.0:
        stage = None
    # The game's frame-to-frame time contains its waits for the command processor and the GPU: a
    # command processor that grew too is the cause; a guest done-wait points at what it waited for.
    if stage is not None and stage[1] in ("game", "done_wait"):
        for key in ("cp", "gpu_tail"):
            if key in chain and chain[key][0] >= max(2.0, 0.5 * stage[0]):
                stage = chain[key]
                break
    cp = [c for c in ev.cp_excess(begin, end) if c[1] not in CP_WAITING and c[0] >= 1.0]
    scale = f["frame"] / f["pace"] if f.get("pace") and f["frame"] else 1.0
    counters = ev.counter_notes(end, scale)
    waits = ev.waits_in(begin, end)
    threads = ev.thread_excess(begin - int(LEAD_MS * 1000), end)
    cpfn = ev.cp_growth(begin, end)
    # Cause (the group in section 3) and where (the function inside the group).
    where = None
    if stage is None:
        cause = "no stage grew against the frames around it"
    elif stage[1] == "cp":
        cause = f"command processor: {cp[0][1] if cp else 'no category grew'}"
        where = short(cpfn[1], 90) if cpfn else None
    elif stage[1] == "gpu_tail":
        cause = "GPU after the flip"
        where = counters[0] if counters else None
    elif stage[1] == "done_wait":
        cause = "guest waited for the GPU (done-wait)"
    elif threads:
        cause = f"game: {threads[0][2]}"
        where = threads[0][5]
    elif "gpu_busy" in {k for _, k, _ in grew} and next(d for d, k, _ in grew if k == "gpu_busy") >= 0.5 * stage[0]:
        cause = "GPU work (GPU busy grew with the frame; the game waited)"
        where = counters[0] if counters else None
    else:
        cause = "game (no thread busier than usual)" if ev.th.items else "game (no thread samples)"
    return {"stage": stage, "grew": grew, "cp": cp, "counters": counters, "waits": waits, "threads": threads,
            "cpfn": cpfn, "cause": cause, "where": where, "base": base}


def describe(f, a, origin_s=0.0):
    t = f["end"] / 1e6 - origin_s
    say(f"  t={t:9.3f} s  frame {f['frame'] or 0:7.1f} ms (pace {f['pace'] or 0:.1f}, +{f['excess']:.1f}; "
        f"presented after {f['interval']:.1f})  -> {a['cause']}")
    parts = [f"{label} {d:+.1f}" for d, key, label in a["grew"][:4] if abs(d) >= 1.0]
    if parts:
        say("      stages: " + ", ".join(parts))
    if a["cp"]:
        say("      command thread: " + ", ".join(f"{name} +{d:.1f}" for d, name, _ in a["cp"][:4]))
    if a["cpfn"]:
        d, fn, share, base, _ = a["cpfn"]
        say(f"      command thread grew in: {short(fn, 90)} ({base:.0f}% -> {share:.0f}% of its samples)")
    if a["counters"]:
        say("      counters: " + "; ".join(a["counters"][:4]))
    if a["waits"]:
        say("      guest waits: " + ", ".join(f"{name} {ms:.0f} ms (+{extra:.0f})" for ms, extra, name in a["waits"][:3]))
    for extra, tid, name, ms, where, _ in a["threads"][:2]:
        say(f"      thread {name} busy {ms:.0f} ms (+{extra:.0f}): " + " | ".join(where))


# ---- sections ------------------------------------------------------------------------------------------

def whole_run(frames, hitches, stalls):
    kept = [f for f in frames if not f["excluded"]]
    game = [f["frame"] for f in kept if f["frame"] is not None]
    shown = [f["interval"] for f in kept]
    span = (frames[-1]["end"] - frames[0]["start"]) / 1e6
    lost = sum(f["excess"] for f in hitches)
    say(f"1. whole run: {len(game)} game frames in {span:.0f} s ({len(game) / max(span, 1e-9):.1f} fps average)")
    if game:
        say(f"   game frame time median {statistics.median(game):.1f} ms, p95 {pct(game, 0.95):.1f}, p99 "
            f"{pct(game, 0.99):.1f}, max {max(game):.0f}; over 25 ms {sum(v > 25 for v in game)}, over 33 ms "
            f"{sum(v > 33.4 for v in game)}, over 50 ms {sum(v > 50 for v in game)}, over 100 ms {sum(v > 100 for v in game)}")
    say(f"   presented: median {statistics.median(shown):.1f} ms, p95 {pct(shown, 0.95):.1f}, p99 {pct(shown, 0.99):.1f} "
        f"(not under 16.7), over 25 ms {sum(v > 25 for v in shown)}, over 33 ms {sum(v > 33 for v in shown)}")
    say(f"   hitches: {len(hitches)} ({60 * len(hitches) / max(span, 1e-9):.1f} a minute), "
        f"{lost / 1000:.2f} s lost over the pace around them ({100 * lost / 1000 / max(span, 1e-9):.1f}% of the run)")
    if stalls:
        say(f"   stalls (>= {STALL_MS / 1000:.0f} s, loading and the like, not in the hitch numbers): {len(stalls)}, "
            f"{sum(f['frame'] for f in stalls) / 1000:.1f} s")


def timeline(frames, ev, segment):
    say("")
    say(f"2. timeline ({segment:.0f} s segments; '!' marks the 5 worst by time lost)")
    t0 = frames[0]["start"]
    segs = collections.defaultdict(list)
    for f in frames:
        if not f["excluded"]:
            segs[int((f["end"] - t0) / 1e6 // segment)].append(f)
    lost = {k: sum(f["excess"] for f in v if f["hitch"] and f["frame"] < STALL_MS) for k, v in segs.items()}
    worst = set(sorted(lost, key=lost.get, reverse=True)[:5])
    say("   game frames: from s     fps  median    p95    max  hitches  lost ms  marks")
    for k in sorted(segs):
        v = segs[k]
        iv = [f["frame"] for f in v if f["frame"] is not None]
        if not iv:
            continue
        dur = sum(iv) / 1000
        marks = sum(1 for m in ev.marks if t0 + k * segment * 1e6 <= m < t0 + (k + 1) * segment * 1e6)
        say(f" {'!' if k in worst and lost[k] > 0 else ' '}              {k * segment:6.0f} {len(iv) / max(dur, 1e-9):7.1f} "
            f"{statistics.median(iv):7.1f} {pct(iv, 0.95):6.1f} {max(iv):6.0f} {sum(f['hitch'] for f in v):8d} "
            f"{lost[k]:8.0f}  {marks or ''}")


def causes(hitches, analyses):
    say("")
    say("3. hitch causes by time lost (frame time minus the pace around it), and where inside each cause")
    by = collections.defaultdict(list)
    for f, a in zip(hitches, analyses):
        by[a["cause"]].append((f, a))
    total = sum(f["excess"] for f in hitches) or 1e-9
    say("    lost ms  share  count  median ms    max  cause  (first times, s)")
    for cause, items in sorted(by.items(), key=lambda kv: -sum(f["excess"] for f, _ in kv[1])):
        fs = [f for f, _ in items]
        lost = sum(f["excess"] for f in fs)
        times = ", ".join(f"{f['end'] / 1e6:.1f}" for f in fs[:4])
        say(f"   {lost:8.0f} {100 * lost / total:5.1f}% {len(fs):6d} {statistics.median(f['frame'] for f in fs):9.1f} "
            f"{max(f['frame'] for f in fs):6.0f}  {cause}  ({times})")
        where = collections.defaultdict(float)
        for f, a in items:
            if a["where"]:
                where[a["where"]] += f["excess"]
        for w, ms in sorted(where.items(), key=lambda kv: -kv[1])[:4]:
            say(f"   {ms:8.0f}                                   in {w}")
    say("   by stage:")
    by_stage = collections.defaultdict(list)
    for f, a in zip(hitches, analyses):
        by_stage[a["stage"][2] if a["stage"] else "none"].append(f)
    for stage, fs in sorted(by_stage.items(), key=lambda kv: -sum(f["excess"] for f in kv[1])):
        lost = sum(f["excess"] for f in fs)
        say(f"   {lost:8.0f} {100 * lost / total:5.1f}% {len(fs):6d}  {stage}")


def steady(frames, ev, segment, top):
    say("")
    say("7. steady cost (outside hitches): what the frames of the slowest segments are made of")
    t0 = frames[0]["start"]
    segs = collections.defaultdict(list)
    for f in frames:
        if not f["excluded"] and not f["hitch"]:
            segs[int((f["end"] - t0) / 1e6 // segment)].append(f)
    def median_frame(k):
        values = [f["frame"] for f in segs[k] if f["frame"] is not None]
        return statistics.median(values) if len(values) >= 10 else 0

    ranked = sorted(segs, key=median_frame, reverse=True)
    for k in ranked[:3]:
        v = segs[k]
        if median_frame(k) == 0:
            continue
        parts = []
        for key, label in (("interval", "presented"),) + STAGES:
            values = [f[key] for f in v if f[key] is not None]
            if values:
                parts.append(f"{label} {statistics.median(values):.1f}")
        say(f"   from {k * segment:.0f} s (median ms): " + ", ".join(parts))
        b, e = t0 + int(k * segment * 1e6), t0 + int((k + 1) * segment * 1e6)
        rows = [vals for t, vals in ev.cp.between(b, e) if not ev.in_hitch(t)]
        if rows:
            means = sorted(((sum(r[i] for r in rows) / len(rows) / 1000.0, name) for i, name in enumerate(ev.cp_cats)
                            if name not in CP_WAITING), reverse=True)
            say("      command thread per frame: " + ", ".join(f"{name} {ms:.2f}" for ms, name in means[:8]))
    if ev.cp_base_total:
        say(f"   command thread over the whole run outside hitches ({ev.cp_base_total} samples), self time:")
        for f, n in ev.cp_base_self.most_common(top):
            say(f"   {100.0 * n / ev.cp_base_total:5.1f}%  {short(f, 110)}")
    summary = ev.folder / "threads.txt"
    if summary.exists():
        lines = [line for line in summary.read_text(errors="replace").splitlines() if line.startswith("== thread")]
        if lines:
            say("   busiest threads over the whole run (threads.txt):")
            for line in lines[:top]:
                say("   " + line[3:])


def slow_faults(folder, frames, top):
    col, rows = rows_of(folder / "slow-faults.csv")
    if not rows:
        return
    ends = [f["end"] for f in frames]
    slow = [f["hitch"] for f in frames]
    groups = {}
    totals = [0, 0.0, 0, 0.0]
    for r in rows:
        i = bisect.bisect_left(ends, to_int(r[col["t_us"]]))
        hitch = i < len(frames) and slow[i]
        ms, command = to_int(r[col["us"]]) / 1000.0, to_int(r[col["command_us"]]) / 1000.0
        key = (r[col["rw"]], r[col["code"]], r[col["caller1"]], r[col["mark_shader"]], r[col["mark_overlaps"]])
        g = groups.setdefault(key, {"n": 0, "ms": 0.0, "hn": 0, "hms": 0.0, "max": 0.0, "command": 0.0,
                                    "paths": collections.Counter(), "blocks": collections.Counter(),
                                    "threads": collections.Counter(), "owner": collections.Counter()})
        # Whose byte the access touched (Kyty 0058): the GPU's, another one on a page with GPU bytes, or none left.
        if "byte_gpu" in col and r[col["byte_gpu"]] != "":
            g["owner"]["GPU's bytes" if r[col["byte_gpu"]] == "1" else
                       "beside GPU bytes" if r[col["page_gpu_bytes"]] != "0" else "no GPU bytes"] += 1
        g["threads"][r[col["thread"]]] += 1
        g["n"] += 1
        g["ms"] += ms
        g["max"] = max(g["max"], ms)
        g["command"] += command
        g["paths"][r[col["path"]] or "other"] += 1
        g["blocks"][to_int_hex(r[col["address"]]) >> 16] += 1
        totals[0] += 1
        totals[1] += ms
        if hitch:
            g["hn"] += 1
            g["hms"] += ms
            totals[2] += 1
            totals[3] += ms
    say("")
    say(f"8. slow page faults (slow-faults.csv): {totals[0]}, {totals[1]:.0f} ms over all threads; {totals[2]}, "
        f"{totals[3]:.0f} ms of them in hitches")
    say("   ranked by their time in hitches; 'after' = the compute shader before the last GPU mark of the page")
    for key, g in sorted(groups.items(), key=lambda kv: (-kv[1]["hms"], -kv[1]["ms"]))[:2 * top]:
        rw, code, caller, shader, overlaps = key
        threads = ", ".join(f"{t} x{n}" for t, n in g["threads"].most_common(3))
        blocks = ", ".join(f"0x{b << 16:x} x{n}" for b, n in g["blocks"].most_common(3))
        paths = ", ".join(f"{p} {n}" for p, n in g["paths"].most_common(3))
        say(f"   {g['hms']:7.0f} ms in {g['hn']:4d}, all {g['ms']:7.0f} ms in {g['n']:5d} (max {g['max']:.1f}, command "
            f"thread {g['command'] / g['n']:.2f} each): {'write' if rw == 'w' else 'read'} {code} from {caller or '?'}, "
            f"{len(g['threads'])} threads: {threads}")
        say(f"           after {shader or '?'}, {'its own bytes' if overlaps == '1' else 'other bytes of the page'}; "
            f"{paths}; {len(g['blocks'])} blocks: {blocks}")
        if g["owner"]:
            say("           touched: " + ", ".join(f"{o} {n}" for o, n in g["owner"].most_common()))


def other_programs(folder, frames):
    """What the rest of the PC took from the game (thread_sampler's other-programs.csv)."""
    col, rows = rows_of(folder / "other-programs.csv")
    if not rows:
        return
    begin, end = frames[0]["start"], frames[-1]["end"]
    kept = []
    for r in rows:
        try:
            t, others = to_int(r[col["t_us"]]), float(r[col["others"]])
            halves = float(r[col["cp_core_a"]]), float(r[col["cp_core_b"]])
        except (ValueError, IndexError):
            continue
        if begin <= t <= end:
            kept.append((t, others, float(r[col["game"]]), min(halves), r[col["programs"]]))
    if not kept:
        return
    say("")
    say(f"9. other programs (other-programs.csv): {statistics.mean(k[1] for k in kept):.1f} logical processors on average, "
        f"the game {statistics.mean(k[2] for k in kept):.1f}")
    shared = [k[3] for k in kept]
    say(f"   the other half of the command thread's core was busy {100 * statistics.mean(shared):.0f} % of the time; over "
        f"half the time in {100 * sum(s > 0.5 for s in shared) / len(shared):.0f} % of the seconds")
    use = collections.Counter()
    for k in kept:
        for item in k[4].split(";"):
            name, _, value = item.rpartition(":")
            if name:
                use[name] += float(value)
    say("   most used by: " + ", ".join(f"{name} {total / len(kept):.2f}" for name, total in use.most_common(6)))
    # The game's own driver work counts as "System": about one processor and a quarter of that half without other programs.
    if statistics.mean(k[1] for k in kept) > 1.8 or statistics.mean(shared) > 0.45:
        say("   CAUTION: other programs slow this run down. Compare it only with runs that had the same load.")


def to_int_hex(text):
    try:
        return int(text, 16)
    except ValueError:
        return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder")
    parser.add_argument("--hitch-ms", type=float, default=0.0)
    parser.add_argument("--segment", type=float, default=0.0, help="timeline segment in s (default: about 40 rows)")
    parser.add_argument("--list", type=int, default=150, help="hitches listed in detail (the worst ones)")
    parser.add_argument("--top", type=int, default=12)
    parser.add_argument("--run", default=r"C:\fbx\run-hybrid")
    args = parser.parse_args()
    folder = pathlib.Path(args.folder)
    if args.folder == "latest":
        runs = sorted((pathlib.Path(args.run) / "profiles").glob("run-*"))
        if not runs:
            sys.exit("no run profile")
        folder = runs[-1]
    frames = load_frames(folder)
    if len(frames) < RECENT_MIN + 2:
        sys.exit(f"{folder}: too few frames in pace.csv")
    say(f"run profile {folder}")
    info = folder / "info.txt"
    if info.exists():
        text = info.read_text(errors="replace")
        for key in ("local_time", "hitch_rule", "thread_sample_ms", "cp_sample_us"):
            m = re.search(rf"^{key} (.*)$", text, re.M)
            if m:
                say(f"   {key}: {m.group(1)}")
    mark_hitches(frames, args.hitch_ms)
    stalls = [f for f in frames if f["hitch"] and f["frame"] >= STALL_MS]
    hitches = [f for f in frames if f["hitch"] and f["frame"] < STALL_MS]
    span = (frames[-1]["end"] - frames[0]["start"]) / 1e6
    segment = args.segment or next((s for s in (5, 10, 15, 30, 60, 120, 300) if span / s <= 40), 600)
    symbols = Symbols(args.run, folder)
    ev = Evidence(folder, frames, symbols)
    whole_run(frames, hitches, stalls)
    timeline(frames, ev, segment)
    analyses = [analyse(f, ev) for f in hitches]
    if hitches:
        causes(hitches, analyses)
        say("")
        listed = sorted(range(len(hitches)), key=lambda i: -hitches[i]["excess"])[:args.list]
        more = f", the {len(listed)} worst" if len(listed) < len(hitches) else ""
        say(f"4. hitches in time order{more} (stages: ms against the frames around it)")
        for i in sorted(listed):
            describe(hitches[i], analyses[i])
    else:
        say("")
        say("3./4. no hitches")
    if stalls:
        say("")
        say(f"5. stalls (>= {STALL_MS / 1000:.0f} s)")
        for f in stalls:
            describe(f, analyse(f, ev))
    if ev.marks:
        say("")
        say("6. player marks (F12) and the hitches of the 3 s before each")
        by_end = Timed((f["end"], (f, a)) for f, a in zip(hitches, analyses))
        for m in ev.marks:
            found = by_end.between(m - 3_000_000, m + 200_000)
            say(f"   mark at {m / 1e6:.1f} s: " + (f"{len(found)} hitches" if found else "no hitch (the stutter was "
                "below the hitch rule; try --hitch-ms, or the steady cost of section 7)"))
            for _, (f, a) in found:
                describe(f, a)
    steady(frames, ev, segment, args.top)
    slow_faults(folder, frames, args.top)
    other_programs(folder, frames)
    (folder / "report.txt").write_text("\n".join(OUT) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
