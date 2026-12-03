# FPS measurement plan — Kyty hybrid (`run-hybrid/`)

Written 2026-12-03 for whoever picks this up. Read `AGENTS.md` (sections "How the user works" and "Kyty hybrid")
first. Goal: find where the frame time goes in a match and remove the biggest cost, with numbers before and after.

## Where we stand

- The user's numbers (tutorial game, RTX 3060 Ti): about **24–28 fps pitching** (36–42 ms frames) and **8–10 fps in
  wide shots** (100–125 ms). The user's overlay showed GPU 31 % and CPU 32 %: neither is saturated, which points to
  a chain of things that wait on each other (as Fastball found, below), not to one maxed-out unit.
- Evidence already on disk: `work/scratch/hybrid-user2/stdout.log` (the user's session with crowd and seats working).
  It holds 35 per-minute "Kyty fault cost" lines; see "Lead 1".
- Injected into the process in that session (stdout "Kyty platform" line): `RTSSHooks64.dll`, `RTSSVkLayer64.dll`
  (RivaTuner overlay), `graphics-hook64.dll` (OBS), `windhawk.dll`. Measurement runs should be done with the
  overlay and OBS closed, or at least the same way before and after.

## Method (from Fastball, same game code)

Fastball (`C:\Users\Ariel Osvaldo\Documents\mlbts-native`) measured this engine on Switch. Read its
`docs/frame-rate.md` and the "Logs" and "diagnostic keys" parts of its `AGENTS.md`. What carries over:

- **The frame is a chain, not parallel work.** There, a frame = game code (5–7 ms) + GPU command replay (7–10 ms) +
  GPU tail (~2 ms) in series, because the game waits for its own frame's GPU signal before it starts the next one.
  Making any link shorter helps; making work parallel only helps if it shortens the chain.
- **Replay was dominated by per-draw resource binding** (`prepare_draw` / `bind_resources`), not by the GPU.
- **Sampling profiler** (`MLB_SAMPLER`, `runtime/core/platform/prof_win.c`): every 1 ms it suspends a thread, reads
  RIP, copies the stack, resumes, and unwinds the copy later (never walks a live stack). `MLB_SAMPLER_SLOW=<ms>`
  dumps only frames slower than that. `tools/prof_report.py` symbolizes with the link map.
- **Rules:** same scene, same machine; alternate before/after runs (A B A B) because runs drift; the sampler is off
  for fps numbers (it costs time) and on only to find *where* time goes.

## A hybrid frame, link by link

1. **Game threads** (guest code, run by AnyPS5): simulate, build command buffers, submit, then flip.
2. **Kyty's command processor (CP) thread** (single thread): reads the PM4 packets, prepares each draw (programs,
   bindings, texture heap, buffers), records Vulkan commands, submits. Page faults and protection calls land on
   whichever thread touches protected guest memory, the CP thread included.
3. **GPU** runs the Vulkan work.
4. **Flip** reaches the screen. The game may block in "done" waits (`agc-done-prefix`) until the GPU finished
   earlier submissions; that is the link that turns the three stages into a chain.

## Tools that already exist (all off unless set)

| Switch / tool | Cost | Gives |
|---|---|---|
| `KYTY_PACE_LOG=<file.csv>` | tiny | One row per flip (µs since start): `present_us, vblank, reserve_us, ready_us, flipsub_us, framesub_us, cpstart_us, done_us, donewait_us, present_cost_us, gpu_busy_us, gpu_idle_us, gpu_starved_us, gpu_cmdbufs, gpu_last_end_us`; `<file>.waits.csv`: every guest event-queue wait ≥ 0.1 ms (`begin_us, end_us, tid, filter, ident, events, name`). `src/common/paceLog.cpp` |
| `KYTY_GPU_TIMING=1` | small | Fills the `gpu_*` columns (GPU timestamps per command buffer) |
| `KYTY_CP_GAP_STATS=1` | 0.2–0.4 ms/frame | Every 10 s a "CpGaps" line: the CP thread's wall time split into exclusive categories (commit, program lookup, bind, rebind, emit, GPU waits, faults/protection on that thread, idle, blocked…), ms per frame. `drawPrep/cpGaps.h` documents every category |
| `KYTY_CP_PASS_STATS=1` | with the above | Same, per render pass |
| `KYTY_FAULT_COST_LOG=<s>` | default 60 s, on | "Kyty fault cost" line: faults/frame and µs in the handler, protect/unprotect calls/frame and µs each |
| `KYTY_FAULT_MAP=1` | diagnostic | Every 10 s, "FaultMap" lines: which guest ranges fault, from which threads (CP, guest, other), how often the same page faults again, protection calls per thread and direction, handler time by cache. `src/graphics/host_gpu/faultCost.h` |
| `KYTY_TEXTURE_HEAP_STATS=1` | tiny | Texture heap counters every 2,000 binds |
| `KYTY_CP_SAMPLER=<µs>` | sampler | Samples the CP thread with stack copies, `cp-sample-*.txt` in `KYTY_CP_SAMPLER_DIR`; symbolize with `llvm-symbolizer` against `run-hybrid/kyty_gpu.pdb` |
| `tools/thread_sampler.cpp` | sampler, external | `thread_sampler mlb26.exe <seconds> <ms> <out>`: every thread, CPU time per thread, top locations by module+offset; `tools/symbolize_cdb.py` names AnyPS5 frames. External, so it cannot trip AnyPS5's crash handler |
| `KYTY_GPU_OP_PROFILE=…` | heavy | GPU timestamps per operation or per render pass (`gpuOpProfiler.cpp` header) |

Do not use Kyty's hang watchdog or any in-process sampler that walks live guest stacks: AnyPS5's vectored crash
handler sees the fault first and prints a false FATAL report (AGENTS.md, "Known traps").

## Lead 1 (evidence in hand): memory protection costs up to ~40 % of the frame

From `work/scratch/hybrid-user2/stdout.log` (handler time + protect calls × cost + unprotect calls × cost, per frame):

| Period | fps | frame | faults | protect | unprotect | total | share |
|---|---|---|---|---|---|---|---|
| menus / loading | 17–25 | 40–60 ms | 0.2–0.8 ms | 0.1–0.3 ms | 0.1 ms | ~1 ms | 1–2 % |
| gameplay minutes | 12–27 | 37–80 ms | 3–8 ms | 6–16 ms | 0.8–2.2 ms | **11–26 ms** | **15–41 %** |

In gameplay each protect call took ~100–200 µs (55–66 pages per call, ~25 calls per frame), while Kyty's startup
benchmark on this PC measured a few µs per call. Something makes the live calls 30–50× slower: contention on the
process-wide protection lock, TLB shootdowns across all cores (KytyPS5-chenxiao07's notes measured protection
downgrades interrupting every core), or the injected hooks. The share is an upper bound until we know which
thread pays it: on the CP thread or a game thread waiting for a done signal, it is on the chain; on a worker, it
may not be.

The crowd render job writes its output arrays into GPU-visible direct memory that Kyty write-protects (port-notes,
"bake in 15 s, main menu at 53 s": the red-zone crash). Those stores fault every frame, which fits "faults appear
in gameplay, not in menus". `AGENTS.md`'s memory rules say the fix is to give such memory a home and prefer
announced writes over page protection.

To confirm (run B below): `KYTY_FAULT_MAP=1` names the ranges, threads and re-fault rates; `KYTY_CP_GAP_STATS=1`
shows how much of it sits on the CP thread. Before changing anything, read `refs/KytyPS5-chenxiao07/.claude/skills/
ps5-emu-optimization/references/general.md` (measured wins and dead ends of protection schemes) and the existing
switches in `refs/kyty-int21/src/graphics/host_gpu/pageManager.cpp` (`KYTY_DEFER_UNPROTECT`,
`KYTY_DEFER_PROTECTS_*`).

## Other leads, to rank with the runs

2. **CP thread per-draw cost** (Fastball's main cost). `CpGaps` shows commit / bind / rebind / program lookup per
   frame. Includes the new **texture heap**: about 2,300 heap binds a second, each hashing the 32 KiB T# table
   (XXH3) and checking its ~1,024 images under the texture cache lock (`pipeline/textureHeap.cpp`,
   `PrepareTextureHeap` / `TextureHeapHolds`). The heap has no CpGaps category of its own (it sits inside rebind and
   commit); the CP sampler will show it by function name. Possible fix if it matters: check the heap once per
   table per submission instead of per draw.
3. **The chain itself**: `donewait_us` large and `gpu_starved_us` large together mean the game waits for the GPU,
   which waits for the CP thread. The fix there is to shorten the CP link (lead 1 or 2), or let the game run
   ahead where the engine allows it.
4. **GPU-bound wide shots**: `gpu_busy_us` close to the frame interval in wide shots means the GPU work itself is
   too slow (translated shaders). Then use Nsight / RenderDoc on the heaviest passes (`KYTY_GPU_OP_PROFILE` with
   `KYTY_GPU_OP_PROFILE_STAMPS=passes` to find them).
5. **Hitches**: p95/p99 spikes from program or pipeline creation (first sight of a shader), visible as single long
   rows in the pace log.

## Runs (the user plays; an agent does not launch these unasked)

Two runs, one build. Same scenes both times. Scenes: main menu idle 30 s; a match from the pitching camera, about
60 s; a wide shot (ball in play, fielding, a replay), about 30 s. The user notes the clock time each scene starts
(or the agent finds them from `ATT_SCREEN` lines in `anyps5.log`).

**Run A, timeline (fps numbers are trustworthy):**
`KYTY_PACE_LOG=logs\pace.csv`, `KYTY_GPU_TIMING=1`, `KYTY_CP_GAP_STATS=1`, `KYTY_FAULT_COST_LOG=10`,
`KYTY_TEXTURE_HEAP_STATS=1`, plus the usual `play-hybrid.cmd` settings.

**Run B, attribution (fps is lower, only for "where"):**
run A's switches + `KYTY_FAULT_MAP=1` + `KYTY_CP_PASS_STATS=1` + `KYTY_CP_SAMPLER=500` with `KYTY_CP_SAMPLER_DIR=logs\cp`,
and from a second terminal during the pitching and wide-shot scenes:
`work/tools/thread_sampler.exe mlb26.exe 30 2 logs\threads-<scene>.txt` (build it from
`tools/thread_sampler.cpp` first if it is missing).

From the project root, run `.\run-hybrid\profile-hybrid.cmd a` for the baseline or
`.\run-hybrid\profile-hybrid.cmd b` for attribution. The launcher prints its log folder
(`run-hybrid\logs\profile-<a|b>-<date-time>`) and archives it in `work\scratch\` when the game exits.
For run B's external sampler, put its text outputs in that same session folder before exiting the game.
The standard `play-hybrid.cmd` launch is unchanged.

## Analysis (`tools/pace_report.py`)

From the project root, pass the session directory to the report. Scene bounds are seconds on the pace clock
(`present_us / 1e6`), not wall-clock times or seconds since the first recorded present:

```powershell
.\.venv\Scripts\python.exe -I tools/pace_report.py run-hybrid/logs/profile-a-... --scene menu 50 80 --scene pitching 100 160 --scene wide 170 200
```

Use the timestamps you noted in-game and the original (not archived) `pace.csv` creation time as an approximate
clock alignment, or the `ATT_SCREEN` timestamps when available. Leave a margin around scene changes. Omitting
`--scene` reports the whole run. The stdout diagnostics are session-wide window averages; Kyty does not give them
pace-clock timestamps, so the report does not assign them to scenes.

Input: `pace.csv`, `pace.csv.waits.csv`, the stdout "CpGaps" / "Kyty fault cost" / "FaultMap" lines, optional scene
start times. Output per scene: median, p95 and p99 of each quantity below, and one verdict line.

- frame interval = `present_us[i] − present_us[i−1]` (the fps number; report p50/p95, not the mean)
- CP latency = `ready_us − cpstart_us` (from the CP starting the frame to its flip being ready)
- game submit cadence = `framesub_us[i] − framesub_us[i−1]`
- `donewait_us`: game time blocked on GPU completion during the frame
- `gpu_busy_us`, `gpu_idle_us`, `gpu_starved_us` (starved: the GPU was idle because nothing was submitted yet)
- waits.csv: blocked time per thread id and wait name per frame
- CpGaps categories in ms/frame; fault-cost total in ms/frame (as in the Lead 1 table)

Reading it: GPU busy ≈ frame interval → GPU-bound (lead 4). GPU starved high + CP latency ≈ frame interval → CP-bound
(leads 1 and 2; CpGaps says which). Done-wait high with both GPU and CP partly idle → the chain (lead 3). Fault
and protection time on the CP thread counts in full; on other threads only if a done-wait or a game wait covers it.

## Doing the fixes

- One change at a time, measured with run A against the previous build in the same scenes (A B A B), p50 and p95
  frame time recorded in `docs/port-notes.md` with the evidence folder.
- Every new switch is off by default and costs nothing when off (environment variable read once).
- Kyty changes go into `engine/kyty-patches/` (AGENTS.md, engine rules) before the task ends.
