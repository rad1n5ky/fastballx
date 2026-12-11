# FINDINGS.md — performance issues found on the side, with a proposed fix

Issues an agent found while working on something else: each has evidence and a proposed fix that could improve
performance, but fixing it was not the task at the time. They are kept here so they are not forgotten.

Rules (also in AGENTS.md, section "Side findings"):

- Add an entry when you find such an issue and do not fix it now. Give the evidence (run, capture, counter,
  file:line) and the proposed fix, and what it could gain.
- Newest entries go at the top of "Open". Keep each entry short; details go to `docs/port-notes.md` or a doc.
- When a fix of an entry is built and proven (same rules as any fix: tests or a verify mode, before/after
  evidence), edit its entry: change the status to **Fixed**, add the date, the commit and the evidence in one or two
  lines, and move it to "Fixed". An entry that turns out wrong or not worth doing goes to "Dropped" with the reason.

Entry format:

```
### <short title>
Status: Open | Fixed (<date>, <commit>) | Dropped (<date>)
Found: <date>, <where: run, capture, file:line>
Issue: <what costs time, with numbers>
Proposed fix: <what to change>
Expected gain: <estimate, scene>
```

## Open

### Six draw-prep workers oversubscribe the 6-core CPU; three were faster in the menu
Status: Open
Found: 2026-12-11, menu smoke runs, `KYTY_PACE_LOG`, last 45 s (hybrid-run568 vs hybrid-run570)
Issue: with `KYTY_DRAW_PREP_WORKERS=6` (the default) the game frame was median 17.06 / p95 20.37 ms; with 3 it was
16.65 / 18.67 ms (one run each). The menu capture shows the Kyty threads plus the game's using ~6.4 cores of the
6-core / 12-thread CPU, so extra spinning workers share cores through SMT with the CP, sequencer and recorder.
Menu, two alternating rounds (hybrid-run574 to run581, game frame median / p95 ms): 6 workers 16.77 / 19.64 and
16.78 / 19.29; 4 workers 16.73 / 19.61 and 16.69 / 18.81; **3 workers 16.68 / 18.57 and 16.68 / 18.80**; 2 workers
16.87 / 19.52 and 17.03 / 19.97. With 3, present p99 stayed at 17.1-17.3 ms (no 2-vblank frames in the top 1 %);
with 6 it was 33 ms.
Proposed fix: measure 3 against 6 in the tutorial gameplay (`GAMEPLAY_FOR=70`, alternating, two each; it needs the
player to start the pitch). If gameplay agrees, set `KYTY_DRAW_PREP_WORKERS=3` in `tools/hybrid-env.cmd` (Kyty's
built-in default is 6, `drawPrep.cpp`), or size it from the core count.
Expected gain: menu p95 -0.5 to -0.8 ms, fewer 2-vblank frames; median about -0.1 ms. Gameplay unknown.

### Dispatch grouping's hazard index and the GPU-write tick map cost ~5 % of the CP (menu)
Status: Open
Found: 2026-12-09, CP sampler on the census DLL, menu, tables on (hybrid-run527, `cp_profile.py --inline`)
Issue: `AppendDispatchGroup` is 6.4 % of the CP, 45 % of it in `GroupMemoryIndex::Note`/`Last` (`RangeMaxMap`:
insertion sorts, `partition_point`, merges per job) = 2.9 % of the CP. The GPU-write tick map (`WriteTickMap`, a
`std::map` keyed by address) is searched by `ObtainWrittenEpoch` (`ApplyWrittenEpochHit` -> `Assign`, node
extract/insert), `SynchronizeBuffer` and group flushes: ~1.5-2 % of the CP in tree walks alone. The wide shot has
~3x the menu's dispatches (6,239 a frame), so likely 2-3 ms a frame there.
Proposed fix: a page- or bucket-indexed hazard index for the open group (jobs note ranges into fixed buckets, a
lookup reads one bucket) instead of sorted range maps rebuilt per job; a flat, page-indexed tick table (or a small
sorted vector with a last-hit cursor) instead of the `std::map` in `WriteTickMap`.
Expected gain: ~0.8-1 ms a frame of CP in the menu, more in the wide shot.

### Compute chains with an image stay ungrouped (~1.5 ms of CP a frame in the wide shot)
Status: Open
Found: 2026-12-09, menu `KYTY_DISPATCH_PROGRAM_STATS` (hybrid-run451) and wide-shot GPU ops (cap-20261209-162021)
Issue: dispatch grouping takes only programs without images. `cs:0x05d38a223b1daa65` (6 buffers, 1 image,
~4.5 workgroups) costs 7.1 µs of CP per dispatch and runs ~168 times a frame in the wide shot (~1.2 ms);
`cs:0x6aff9a78726acbd9` (16 buffers, 4 images) 8.3 µs, `cs:0xe8ccd8103dea7343` (1 image) 4.4 µs. Grouped
programs cost 0.3-1.1 µs a dispatch.
Proposed fix: let a group hold jobs whose image and sampler words are equal (key: program + T#/S# words), with
sampled (read-only) images only; bind the images once at the flush through the normal path; a job whose
images' memory meets a pending group's written spans records that group first (as a buffer read would).
Check first (`KYTY_BINDING_VLOG`) how often consecutive jobs of these programs share their image words.
Expected gain: up to ~1.5 ms of CP a frame in the wide shot, if the jobs share their images.

### Substitution screen: the GPU is the limit (29 ms a frame)
Status: Open
Found: 2026-12-08, player captures cap-20261207-134931 and cap-20261208-010311 (`docs/port-notes.md`, same date)
Issue: the GPU is busy 28.8-29.4 ms a frame with no idle time, while the CP idles ~4.7 ms a frame. So CP work
cannot raise this screen's frame rate. The GPU time is spread out (`gpuops/gpuops-summary.csv`, section
`pipeline`): compute shader `cs:0x3883335bdf871ce5`, one dispatch of ~2.9 ms a frame; `cs:0x6aff9a78726acbd9`,
66 dispatches, 1.75 ms; `vs:0x57450dfb50aeb341|ps:0x3c65138b81c66f44`, 14 draws, 0.6-1.2 ms; the rest smaller.
Proposed fix: (1) Nsight GPU Trace of that screen (Nsight MCP, `memory/nsight-mcp.md`) and the shader profiler on
`0x3883335bdf871ce5`: compare its translated SPIR-V (`tools/progcache.py extract`) with what the guest code does
(slow translation patterns, wrong workgroup size, extra barriers). (2) Check the render resolution and the passes
the PS5 would not run at this size. (3) The image re-upload loop below.
Expected gain: unknown until traced; this screen needs ~12 ms of GPU off for 60 fps.

### Substitution screen: ~88 MB of images re-uploaded every frame
Status: Open
Found: 2026-12-07, hybrid-run280 (`KYTY_TEXTURE_UPLOAD_STATS=1`), `docs/port-notes.md` 2026-12-07
Issue: images in one reused 20 MB block at `0x1388420000` hand their bytes back and forth every frame: the 16.7 MB
1920x1080 image (format 71) is copied into a buffer 3 times a frame (tiler downloads) and uploaded 3 times, the
8.8 MB one (format 22) 3 times, five smaller ones 1-2 times; all "buffer-written", ~3.2 GB/s, ~1.7 ms of GPU a
frame.
Proposed fix: trace who writes the range on that screen (a player run with `KYTY_HANG_TRACE=1` and
`KYTY_HANG_TRACE_CP_WATCH=0x1388420000:0x1900000`), then keep the bytes in the image (alias the buffer view, or
skip the download/upload round trip when the buffer write came from the image itself).
Expected gain: ~1.7 ms of GPU a frame on the substitution screen.
Progress 2026-12-09 (depth part done, `KYTY_DEPTH_CLEAR_DISCARD`, on in `hybrid-env.cmd`): the menu has the same
block (hybrid-run406 trace). Compute passes write scratch buffers there every frame, and the depth targets laid
over the same memory (1920x1080 8.8 MB, 768x768, 256x512) were re-uploaded from those bytes and then cleared by
their draw's load op. They are no longer uploaded: ~575 MB/s less in the menu, GPU busy -0.2 ms median and
-0.5 ms p95 (hybrid-run408-411), verify 0 mismatches. Left: the colour targets in the block (menu: the 4.7 MB
1920x1080 render target, once a frame; substitution screen: the 16.7 MB format-71 image), not proven fully
overwritten by their first draw. Substitution screen (player capture cap-20261209-130112 vs cap-20261208-010311):
image uploads 88.9 -> 60.1 MB a frame (8 depth uploads, 28.8 MB, skipped), GPU busy median 30.95 -> 29.78 ms,
emulator GPU segments 3.71 -> 2.94 ms; the frame stays at 33 ms (two vblanks: the GPU is still over 16.7 ms).
Left there: the tiler round trip, 5 uploads (58 MB) and 3 downloads (50 MB) a frame, unchanged.

### Substitution screen: fault handler time 0.8 to 3.5 ms a CP frame
Status: Open
Found: 2026-12-08, cap-20261208-010311 vs cap-20261207-134931 (`cp-frames.csv`, `fault_handler_us` median)
Issue: page-fault handler time on the CP rose from 0.84 to 3.48 ms a frame for about the same number of faults (18
to 24). Harmless now (the CP idles on that screen), but it is CP time that will count once the GPU is faster.
Proposed fix: `KYTY_FAULT_COST_LOG` / `KYTY_PROTECT_SLOW_US` on that screen to see whether the faults wait on a lock
or on slow protection calls; compare with the old capture's ranges (`KYTY_FAULT_MAP=1`).
Expected gain: up to ~2.6 ms of CP a frame there.

### Draws refused at commit as "cert unclean" (~11 a frame)
Status: Open
Found: 2026-12-08, both player captures (`event.DrawPrepFallbackCertUnclean`, median 11-12 a frame)
Issue: draws whose prepared reads became GPU-dirty (or are owned by a GPU-written image) before the commit fall back
to the serial preparation on the CP (~6 µs each of program preparation).
Proposed fix: find which reads (`KYTY_HANG_TRACE=1` unclean.csv, reasons and callers) and whether the serial path
reads the same GPU-written bytes; if they are read-only resource descriptors written by the GPU once, a later
re-preparation on a worker could replace the CP's.
Expected gain: ~0.07 ms a frame (small; only worth it together with other draw-prep work).

## Fixed

(none yet)

## Dropped

### Sequencer and recorder threads spin most of their time (~1.5 cores)
Status: Dropped (2026-12-10)
Found: 2026-12-10, wide-shot capture cap-20261210-130914 (`thread-samples*.csv`, release DLL)
Issue: CpSequencer uses 19.1 and the CP recorder 17.3 of 20 CPU-seconds, ~57 % and ~65 % of their samples in
`Sequencer::WaitSlow` and `Ring::WaitPublished`.
Proposed fix: spin briefly, then block (shorter spin limits).
Why dropped: menu A/B, alternating runs (hybrid-run530/532 defaults, 531/533 with `KYTY_CP_SEQ_SPIN_US=10
KYTY_CP_RECORDER_SPIN_US=5 KYTY_DRAW_PREP_SPIN_US=2 KYTY_DRAW_PREP_COLD_SPIN_US=1`), last 40 s: process CPU
6.27 / 6.52 vs 6.19 / 6.28 cores (no real saving: parked threads wake often), game frame p95 18.4 / 18.6 vs
20.0 / 19.7 ms, double-vblank frames 8 / 12 vs 67 / 45. Spinning is what keeps the hand-offs fast; the threads go
away only with the command-processor rework's recorders (`docs/command-processor-rework.md`).
