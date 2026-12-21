# Proof A: can the CPU's writes reach a GPU copy of guest memory cheaply?

Status 2026-12-15: **passed** with write-watch (wide shot 1.45 ms a frame median, 2.58 p95, none on the CP;
section "Wide shot"). Decides whether the command-processor redesign below is built; proof B (GPU cost) is next.

## Why this decides the redesign

The census of 2026-12-12 (`docs/table-mode.md`, "Wide-shot census with tables, draw reads, runs off") shows a
draw commit made of ~15 steps of 0.3-1.6 µs; none can be removed for more than ~1 ms a frame. A large gain needs
the CPU out of per-op resource handling: shaders read their resource tables and buffers from a GPU copy of guest
memory (a mirror) as the PS5's GPU reads its memory, and the CP keeps programs, pipelines, targets, images and
emission. From the census that leaves ~3.4 of 7.05 µs a pipeline draw and ~2 of ~7 ms of dispatch work: CP
~11-12 ms a frame in the wide shot instead of ~20.3, the GPU (14.5 ms) the limit.

Every version of that design (`docs/command-processor-rework.md` Part A, GPU-resolved chains, Part B on cheaper
ops) needs one piece that is not solved: the mirror must receive the CPU's writes before each submission that
reads them, without per-binding work. Measured dead ends: GPU reads of host memory across PCIe (one 61 MiB ring:
GPU 10.9 -> 41.7 ms a frame), page compares per binding (hot pages: 39.7 -> 29 fps), Kyty's protection faults
(30-80 µs each), write-watch on Kyty's guest memory (it is a pagefile section with views and a writable alias;
write-watch needs private memory).

## Pass condition

The CPU writes of a wide-shot frame delivered to the mirror for **under ~1.5 ms a frame in total**, off the CP
thread or on game threads with idle time, with **no write missed** (each submission sees what today's
translation-time copy sees). Fail: the redesign is not built.

## Method

1. `KYTY_COHERENCE_TRACE=<file>` (Kyty patch 0008, off by default): for a window of frames, each 4 KiB page of
   CPU-written data the CP hands to the GPU (stream copies, uploads into cached buffers) with an XXH3 hash of the
   whole page, plus guest submissions and CP slices. `KYTY_COHERENCE_TRACE_SKIP` / `_FRAMES` pick the window.
   `KYTY_COHERENCE_TRACE_SKIP=capture` starts the window with the first F12 capture; `tools/coherence-wide.cmd`
   is the player's launcher for the wide shot (trace and logs into `work/scratch/coh-wide-<n>`).
2. `py -3 -I tools/coherence_trace.py <trace> --gap-mib 0.0625 [--batch] --replay <file>`: models a mirror that
   takes the CPU's writes once per CP slice (`--batch`: one take serves every submission admitted before it):
   page changes a frame, slices that need a take, rewrites inside one slice (writes a per-slice take would
   miss), the address layout a detector must watch, changes by block, pages by change rate. Hash changes are a
   lower bound of the pages a detector reports. `--kinds 5` models the resource tables alone.
3. `work/tools/writewatch_bench.exe replay <file> ww|prot` (`tools/writewatch_bench.cpp`) replays the takes:
   `ww` private write-watch memory (GetWriteWatch with reset over every region per take); `prot` a pagefile
   section, read-only pages, a minimal vectored handler (the floor of a protection detector; Kyty's own path
   costs 30-80 µs a fault). Both copy the delivered pages into a staging buffer.

## Results

### Menu (agent smoke runs, 2026-12-12)

`work/scratch/coh-menu1` (copies and uploads) and `coh-menu2` (also resource-table reads), 600 frames each
after frame 2400, release DLL with the trace. `coh-menu2`, per frame (median / p95):

| | median | p95 |
|---|---:|---:|
| page hand-overs by the CP today (stream copies, uploads, table reads, by page) | 8,128 | 15,093 |
| distinct pages | 1,862 | 3,111 |
| page changes a mirror must receive | 581 | 1,094 |
| CP slices with a change (a take each, the naive model) | 24 | 44 |
| takes when one take serves every submission admitted before it | 2 | 3 |
| pages rewritten inside one slice (a take would miss them) | 0 | 1 |

- Today the CP hands ~14 times more pages to the GPU than change: the same unchanged bytes are copied again
  for each binding.
- The layout is small: 11,694 distinct pages in 112 regions, 47.9 MiB (64 KiB gaps). By block: 0x2_0000_0000
  2,886 pages, 0x13_8000_0000-0x13_c... 6,364, the double-mapped 0x10_8000_0000 view 2,301, 0x14_8000_0000 127.
- The changes are all in singly mapped blocks: 0x2_0000_0000 468 a frame, 0x13_8000_0000 67, 0x13_c000_0000 47.
  The double-mapped block (0x10_8000_0000 / 0x16_8000_0000, phys 0x2c4a00000) is read but never changed in the
  window: it needs no per-frame detection.
- Resource tables alone (the pages a GPU-side walk would read): 445 changes a frame in 12.4 MiB, 98 % in
  0x2_0000_0000.
- One take serves many submissions because the game admits them in bursts ahead of the CP: a take delivers every
  write made before it, and a submission admitted earlier has all its data written by then (on the console the
  GPU may run it at once). Pages are not rewritten while their submission is translated (0 a frame median).

Replay of `coh-menu2` (`writewatch_bench replay`, 53 MiB laid out, three passes agree), per frame:

| Detector | takes | game-thread stores | take + copy (helper thread) | total median / p95 |
|---|---:|---:|---:|---:|
| write-watch, a take per changed slice | 23 | 0.45 ms | 3.1-3.6 ms | 3.5-4.1 / 6.7-8.5 ms |
| protection floor, a take per changed slice | 23 | 2.2 ms | 0.45 ms | 2.7 / 5.5 ms |
| **write-watch, batched takes** | **2** | **0.32 ms** | **0.37 ms** | **0.69 / 1.23 ms** |
| protection floor, batched takes | 2 | 1.56 ms | 0.29 ms | 1.85 / 3.3 ms |

A write-watch take costs ~2 µs per MiB queried plus ~1 µs per region (39 MiB: ~100 µs; 199 MiB: ~270 µs), so the
regions must be tight. The protection numbers are a floor (a minimal first-in-chain handler, ~3.7 µs a fault);
Kyty's real fault path costs 30-80 µs.

Feasibility of write-watch on guest memory (`tools/placeholder_writewatch_test.cpp`): a placeholder (as Kyty
reserves the guest address space) can be replaced by private `MEM_WRITE_WATCH` memory at its fixed address, and
writes there, also to a page protected and unprotected in between, are reported exactly. The changing blocks are
mapped once, so they can be private memory; the double-mapped block stays a section.

### Wide shot (player's run, 2026-12-15, `work/scratch/coh-wide-14664`)

`tools/coherence-wide.cmd`, F12 in the wide shot, 600 frames from frame 3136 (capture cap-20261215-060539; CP
wall 30.4 ms median with the trace's page hashing and the capture on, so the CP numbers of that run do not
count). Per frame, median / p95:

| | median | p95 |
|---|---:|---:|
| page hand-overs by the CP today | 14,928 | 17,125 |
| distinct pages | 3,379 | 4,325 |
| KiB handed (range bytes) | 14,200 | 18,767 |
| page changes a mirror must receive | 1,414 | 1,946 |
| takes, batched (a take serves every earlier admission) | 2 | 3 |
| pages rewritten inside one slice | 0 | 0 |

- Layout: 13,834 distinct pages in 170 regions, 56.7 MiB. Changes by block: 0x2_0000_0000 873 a frame,
  0x13_c000_0000 393, 0x13_8000_0000 137; the double-mapped 0x10_8000_0000 view none.
- **The game admits a frame's submissions in one burst**: 54 submissions in 20.7 µs median (46.9 µs p95), then
  ~30 ms of nothing. So one take right after the burst serves the whole frame whatever the CP's speed (a CP with
  no queue at all: 1 take a frame, `admission bursts` line). No resumed slices (32,396 slices for 32,410
  submissions): no waits on CPU-written labels that would need a take of their own.

Replay (`replay-batch.txt`, 64.7 MiB laid out, three passes agree), per frame:

| Detector | game-thread stores | take + copy (helper thread) | total median / p95 | on the CP |
|---|---:|---:|---:|---:|
| **write-watch** | 0.72 ms | 0.72 ms | **1.45 / 2.58 ms** | 0 |
| protection floor | 3.45 ms | 0.64 ms | 4.08 / 7.5 ms | 0 |

**Verdict: pass for write-watch, at the bar's edge.** 1.45 ms a frame median, 0 of it on the CP; the p95 (2.6 ms)
is over the 1.5 ms bar. The game-thread part is the first store to each changed page after a take (~0.5 µs a
page, spread over the game's threads, which wait on the CP most of the frame); the helper part is the
`GetWriteWatch` over ~57 MiB and the copy of ~1,400 pages (5.6 MB). Against it, today's CP copies 14 MB a frame
in ~15,000 page hand-overs, and the draw-prep workers walk the resource tables per draw (~54 ms of CPU a frame,
`command-processor-rework.md`, "The CPU budget"): the mirror is a CPU saving, not a cost. Protection faults fail
(4.1 / 7.5 ms at their floor, on the game's threads).

What it requires: the two singly mapped blocks (0x2_0000_0000, 0x13_8000_0000) as private `MEM_WRITE_WATCH`
memory replacing their placeholders (tested), Kyty's writes through the backing alias into those blocks done
another way (no alias for private memory), a take after each admission burst (and after any CP wait on CPU
memory), regions kept tight (~2 µs per MiB queried).

Next: proof B, the GPU cost of shaders resolving their own resources from the mirror.

Menu verdict: **pass** with write-watch and batched takes (0.69 ms median, 1.23 ms p95, almost all on a helper
thread). Open: the wide shot (more draws, a deeper queue), and the guest's waits on CPU-written labels (a
submission that waits on a label the CPU writes later needs a take after the wait; resumed slices were ~0 in the
menu: 25,252 slices for 25,280 submissions).

# Proof B: read bindings served from a GPU mirror of guest memory (shaders unchanged)

Kyty patch 0014, `KYTY_MIRROR=1` (off by default; `verify` checks every served page against guest memory). Design
in the header of `src/graphics/host_gpu/renderer/cache/guestMirror.h`. In short: guest memory is mirrored into
sparse 1 GiB device buffers (offset = guest address - window base, 64 KiB blocks bound on first use); a read
binding (storage, draw read, read binding, memo) whose pages are all valid binds the window at that offset and
skips the memo, stream copies and uploads. Once per batch of admitted submissions a collection compares the pages
that need it with a CPU shadow and copies the changed ones (staging -> window, one barrier before the batch's first
mirror binding). Write detection is the mirror's own page-manager write watchers (not the tracker's CPU-dirty
bits, which belong to the buffer cache's buffers), with fault-ahead (16 pages) and hot pages (faulted in this and
one of the two previous collections: left writable, compared every collection). Write-watch (proof A) is not used
yet: it needs the placeholders replaced by `MEM_WRITE_WATCH` memory.

Bugs found by verify on the way (all fixed): a page compared while still writable then cleaned by the cache kept a
write it never saw (244 MISS on one page); a pre-write `TryWriteBacking` notice let a collection validate old bytes
(a post-write hook added); `IsShared` (containment) let bindings partly over shared buffers through
(`OverlapsShared` now).

Menu, agent smoke runs (2026-12-15), 60 s windows and 20 s captures at the same point:

| | mirror off | first watcher version | final |
|---|---:|---:|---:|
| fps | 59.7 | 56.1 | 59.0 |
| faults a frame (handler ms) | 28 (0.49) | 643 (2.45) | 64 (0.62) |
| CP commit ms a frame (median) | 7.57 | 9.56 | 7.87 |
| verify MISS | | 0 | 0 |

Final version, per collection: ~2.4 a frame in the menu, 0.40 ms (candidate build 0.11, compare 0.27 for ~880
pages of which ~430 hot, copies 0.01), ~125 pages changed; lookups ~40 ns each including the sampling clock
(~19k a frame). 85 % of read bindings are served (the rest: bindings over shared buffers, pages invalid or
GPU-owned). The menu is about even: its CP is vsync-bound with few bindings. The wide shot (CP ~20 ms a frame,
~15,000 page hand-overs) decides: `tools\mirror-wide.cmd off` / `on`, alternating, F12 in the same view.

## Wide shot (player's runs, 2026-12-15, on/off/on/off, `work/scratch/mirror-wide-*`)

Captures cap-20261215-175020 (on), -175211 (off), -175341 (on), -175533 (off); same DLL, only `KYTY_MIRROR`
differs.

| | off | off | on | on |
|---|---:|---:|---:|---:|
| fps (capture) | 42.1 | 41.3 | 35.8 | 38.6 |
| CP wall ms, median | 22.57 | 22.80 | 27.37 | 24.85 |
| commit ms, typical CP frame | 9.88 | 9.45 | 11.68 | |
| faults a frame (handler ms, all threads) | 59 (0.81) | 58 (0.83) | 275 (2.70) | 272 (2.76) |

Mirror counters (on): 85 % of read bindings served, ~2 collections a frame at 0.86 ms (candidates 0.22, compare
0.59 for ~1,690 pages of which ~350 hot, copies 0.04), ~580 pages changed a collection, 240k pages tracked
(950 MiB of sparse memory), verify not run here.

CP samples (share of all, same DLL so names compare), off -> on: read-binding lookups 7.1 -> 1.6 %, read memo
7.0 -> 1.4 %, `ObtainBuffer` 8.0 -> 6.0 %, `ObtainDrawRead` 5.4 -> 3.9 % (both now include the mirror), the
mirror itself 0 -> 5.5-6.0 %; written bindings 6.6 -> 6.7 %, BDA write preparation 2.9 -> 3.6 %, backing
publication snapshots 3.8 -> 4.3 % (untouched by design).

**Verdict: proof B fails.** The read-binding work the mirror removes is ~12-13 % of the release CP's samples, about
1.2 ms a frame; that is the ceiling of any design that only changes how read bindings are resolved, whoever
resolves them. The 4-4.5 ms expected came from the census profile, whose "buffer cache" group also held written
bindings and the census's own instrumentation. Against the 1.2 ms, this mirror costs ~1.7 ms of collections on
the CP, ~1 ms of lookups and ~1.9 ms more fault handling on the game's threads; write-watch (proof A) would remove
most of the faults but not the collections, so even a perfect version gains under ~1 ms of a ~23 ms CP frame. The
CP's wide-shot time is elsewhere: written bindings, BDA write preparation, publication snapshots, dispatch
preparation (`disp.other` ~5-6 ms) and rebind/commit bookkeeping.
