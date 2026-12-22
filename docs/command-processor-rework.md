# Command-processor rework: one GPU address space and parallel recording

Status 2026-12-10: design and evidence only; nothing built. Gate 1 decides whether it is built.

## The bottleneck, measured (wide shot, player capture cap-20261210-130914, tables on)

- The game waits on the CP the whole frame (guest wait `AstroHybridProxy` 26.4 ms a frame). The CP takes 24.9 ms
  from submission to flip; the GPU is busy 15.5 ms and idle 13.2 ms a frame, waiting for it. The frame (33 ms,
  two vblanks) is set by the CP. Every ms off the CP is a ms off the frame until the GPU (15.5 ms median, 22.5 p95)
  limits.
- The CP's work is ~2,100 draws (~5.4 µs each, commit 11.4 ms) and ~6,200 dispatches (~10 ms), done one after
  another on one thread. No function is above ~3 % self time: the cost is spread over every step of every op.
- Per op, almost everything touches shared caches (RunStats, wide shot, profile-c-20261209-132159-143): 94 % of
  draws have binding-memo misses (4.1 each), 92 % stream copies (3.9 each), 25 % buffer syncs between cached
  buffers; dispatches the same in smaller numbers. That is why each op is slow and why ops cannot run in parallel.
- Around one CP thread, Kyty runs the sequencer (19.1 of 20 CPU-seconds), the recorder (17.3), and six draw-prep
  workers (15.3, 15.3, 4 x ~5.5): about 7 busy cores on a 6-core / 12-thread Ryzen 5600X. The sequencer and the
  recorder spend most of it spinning in waits (`Sequencer::WaitSlow` ~57 %, `Ring::WaitPublished` ~65 % of their
  samples).

## What was tried before, and why it did not move the frame

| Attempt | Result | Why |
|---|---|---|
| Hot pages: ring pages left unprotected, compared to a shadow at every binding (port-notes 2026-12-04) | 39.7 -> 29 fps | 30,000 page compares a frame, 99.8 % unchanged: a check per binding |
| A1 mirror (big-gains-plan, 2026-12-05) | not built, judged blocked | assumed every ring page must be write-protected to know it changed (~15 ms of faults a frame) |
| Parallel-commit stages 1-5b (`docs/parallel-commit.md`) | ~0.3 ms in total | moved pieces of each op to workers; the CP still did every op, in order |
| Table mode stages 1 + 3, image sets | draw commit -1.7 ms (wide shot) | removed descriptor work, ~15 % of an op |
| DemonsSoulsPC: 8-worker speculative translation | flat to -15 % | only 25-30 % of an op was thread-private; the rest wrote shared caches |
| Upstream Kyty parallel translation (`KYTY_SPECULATE`) | 0-10 % | same: the in-order commit stays serial |

Each of these trimmed the cost of an op or moved part of it; none changed that one thread does every op through
shared caches. That is what this rework changes, and it is why it can give a large gain where those could not.

## The design

Two parts, the first the precondition of the second.

**Part A: one GPU address space for buffers (the mirror).** One sparse device-local buffer over the guest GPU
ranges, 64 KiB pages bound on first use. Every buffer binding (read or written, draw or dispatch, vertex/index
fetch) is the mirror at guest address minus base: through table mode's buffer table it is one add, no cache
lookup, no buffer joins, no syncs between cached buffers (one GPU copy of each byte). Page states (atomic, per 4
KiB page):
- quiet CPU data: uploaded once, then write-protected; a CPU write faults and makes the page dirty again;
- volatile CPU data (written within the last few frames: the game's per-frame rings): never protected; each
  binding copies the bytes it reads into its recorder's staging ring at translation time and the batch copies
  them into the mirror. This is today's stream copy without the shared memo, the signature and the shared ring,
  so its cost is the memcpy plus a staging append. It is not a compare at every binding (the hot-page dead end),
  and it keeps DemonsSoulsPC's lesson: CPU data is captured when the CP translates it, because the game rewrites
  constants after submitting.
- GPU-written pages: the mirror is authoritative; guest pages are protected no-access in batches at submission
  end and read back from the mirror when the CPU touches them (Kyty's current read-back path, fed from one place).

Ordering on the GPU follows the game's own synchronization, as on the hardware: its partial flushes, cache
actions, RELEASE_MEM and waits become global barriers (Kyty does this already, `EmitGlobalBarrier`); the
per-binding hazard work (write ticks, dispatch-group memory index, ShaderWriteHazard) goes, because with one
address space and staging copies in batch prologues the emulator no longer inserts copies of its own between ops.
Images stay in the texture cache. Image uploads and the reverse copies of buffer-written image memory read from
and write to the mirror.

Write-watch is not needed: volatile pages are never protected, quiet pages fault rarely. MLB maps one block twice
(phys 0x2c4a00000, 644 MB, at 0x1080000000 and 0x1680000000; the rings at 0x1085... are in it), so the mirror and
its page states are keyed by physical address for direct memory, and both views share them.

**Part B: parallel recording of synchronization-free runs** (Regaliant's `par.rs`, adapted). A run of ops between
the game's sync packets is split into chunks of at least 64 ops. Each recorder has its own register-state copy,
staging ring and command buffers, and records its chunk with the same code. Chunks are submitted in program
order. An op that needs shared mutable state a recorder cannot touch (image creation or upload, a new pipeline, a
mapping change) ends the chunk there, and the main CP records the rest of that chunk itself. The recorders replace
the draw-prep workers and the sequencer, and the recorder thread if command buffers are recorded directly; they
are not added on top of them (the CPU is already at ~7 busy cores of 6 physical).

## What LarpCity (`refs/larp`, Xbox Series layer on D3D12) adds

Read 2026-12-10 (`crates/larp-gpu/src`: `heapfeed.rs`, `finals.rs`, `wcheap.rs`, `watch.rs`, `regions.rs`,
`list.rs`).

- **Translation at record time does not carry over.** LarpCity zeroes the console command list's write limits so
  every command reaches it as a call, and translates on the game's own recording threads (`list.rs`). MLB builds
  its command buffers through libSceAgc calls too, but on one render thread (thread 20644 in cap-20261210-130914:
  6.5 of 20 CPU-seconds, the Agc calls; the job workers use almost none). Moving translation there would put the
  CP's 25 ms on that thread: no parallelism. Part B stays the way to parallel work.
- **Write announcements instead of watching memory (`heapfeed.rs`, `finals.rs`).** Hooks on the engine's own
  calls (cache write-back, frame-heap flip, transient page release, constant pools, ring lock/unlock) name the byte
  ranges the CPU just wrote; the bytes go to upload memory at once on the caller's thread and into the one GPU
  buffer before the next submission. No protection, no write-watch, no compares, no per-binding check. A range
  stays "final" (one generation, copied once) until the engine's next call over it. A check mode checksums final
  ranges and compares title memory with what went up, at each flip and each submission. For MLB this would
  replace Part A's bind-time ring copies: the copies leave the CP for the render thread, which is idle ~2/3 of
  the frame, and it does not care which of the two views (0x1080... / 0x1680...) the game writes through. It
  needs MLB's constant-ring allocator found in the eboot (strings and code patterns; Fastball may name it), as a
  game hook in `host/`, with the check mode as its verify.
- **The game's own memory labels (`regions.rs`, `wcheap.rs`).** Memory the title declares GPU-only (or a buffer
  created for GPU writes) is "the GPU's from its creation to its release": never refreshed, snapshotted, compared
  or written back. The PS5 equivalent is the protection of `sceKernelMapDirectMemory` (CPU read/write and GPU
  read/write bits), which AnyPS5's log does not print today. Mappings without CPU write need no CPU-write
  tracking at all in Part A.

None of this changes where the large gain comes from (Part B); it makes Part A cheaper per op and removes its
riskiest piece (deciding per page whether CPU data is volatile).

## What vodka (`refs/vodka`, the GTA 6 Xbox layer grown from larp) adds

Read 2026-12-22 at e71f45a (GPL-3.0; source and docs read, nothing run). Its own numbers are quoted, not checked here.

- **Deferred lists (`list/thin.rs`): right idea, wrong machine and engine for us.** The game's threads only write a
  call's arguments down; other threads translate whole lists in 384-word chunks. `list/thin/adapt.rs` records what
  testers saw: frames 12-24 % shorter where cores sit idle, worse and uneven where the game already fills them, so
  vodka tries both ways live and keeps the faster. MLB records on one thread, hands a frame's ~54 submissions over in
  one burst, and already uses ~7 busy threads on 6 cores. Our own attempts agree (`docs/parallel-commit.md`): a draw
  made on a worker cost 10.7 µs against 5.3 µs. Untried: a worker that takes a whole submission and keeps its own
  warm memos.
- **Barriers only where the game puts them (`barriers.rs`): would cost us frame rate.** The dispatch hold
  (Kyty 0030) gains because it runs cloth jobs across the game's partial flushes, which needs the hazard index
  (~1.05 ms of CP a frame). Crowded scenes went from 32.6 to 28.3 ms with it.
- **No tracking for memory the GPU owns (`regions.rs`, `wcheap.rs`): at most ~1-1.5 ms.** cap-20261221-075520 with
  its own DLL (`tools/cp_union.py`): written bindings 3.3 % of CP samples, BDA write preparation 1.0 %, publication
  checks ~0.25 %. That is ~4.6 %: ~1.1 ms of its 23.4 ms frame, ~1.3-1.6 ms scaled to a frame the CP limits. It
  replaces an estimate of 13-14 % made from the December 15 shares. `SnapshotPendingBackingPublication` shows 21 % in
  that profile, but that is draw execution under a name shared by identical-code folding (`CommitPublished` has the
  same share). The real gain is lower: readbacks and lockstep reads still need to know what the GPU wrote. The capture
  is GPU-limited and was taken before 0030, and no December 22 capture has its DLL any more, so a wide shot on the
  current build has to confirm this before anything is built.
- **Offline replay (`docs/cpu-replay.md`, `docs/gpu-replay.md`): the most useful idea, though not for its own speed.**
  vodka replays one table decoder and one shader pass with the game closed, with alternating blocks and A/A noise.
  For us it should be whole frames. Every gameplay comparison today needs the player and never shows the same scene
  twice, and menu gains did not predict matches (hair ahead of the draws; the read mirror).
  AnyPS5 at our pinned commit already has the parts: `FrameRecorder.cpp` stores driver calls, a memory snapshot and
  the memory changes between calls, and `agc_frame_replay` plays them back without the game. It sits in AnyPS5's own
  driver, which the hybrid does not use, so the recorder and player must be connected at Kyty's boundary
  (`src/hybrid/kytyGpuBridge.cpp`). Open questions: Kyty keeps GPU-written images and buffers on the GPU, so the
  snapshot must write them back first; the guest's fault handler and memory views must exist in the player; and the
  replay has no game threads competing for cores. First check: one recorded wide shot, replayed, must match the live
  capture's CP time per category (`cp-frames.csv`) and draw and dispatch counts, with an A/A spread small enough to
  see 0.3 ms.

## Expected gain, and what it rests on

Wide shot, release build: ops ~21 ms of the CP's 25. Share of op time in sync-free runs of 64 ops or more: 73 %
(RunStats soft runs, profile-c). With 4 recorders at today's per-op cost: 4 + 21 x (0.27 + 0.73 / 4) = ~13.5 ms; with
the mirror's cheaper ops (~25-35 % less per op: no memo, no syncs, no hazard index) ~10-11 ms. That puts the CP
under the GPU's 15.5 ms: the wide shot goes from two vblanks (33 ms) to GPU-bound (~16-17 ms median).

What this rests on, and is not proven yet:
1. That the ops inside long runs really need no shared mutable state once buffers are in the mirror. The image
   share (7 % of draws find an image, 5 % change layouts) and pipeline creation must be rare enough that chunks
   rarely stop.
2. That per-op cost does not rise on recorders (cache misses, atomics). Regaliant's own scaling: +6 % fps from 2 to
   4 workers on 8 logical CPUs, measured where the GPU may have limited; not a CP-scaling number.
3. That the GPU keeps up: its p95 is 22.5 ms in the wide shot, so a stable 60 also needs GPU work (FINDINGS GPU
   entries); the CP rework alone gives the median.

## Gate 1, menu (2026-12-10, hybrid-run528, cap-20261210-134218)

`KYTY_RUN_TRACE=1 KYTY_CAPTURE_AT=100 KYTY_CAPTURE_GPU_OPS=0`, 20 s of menu, 5.0 M op records (80 MB), no GPU
errors. `py -3 -I tools/run_trace_schedule.py <capture> --max-frames 300` (289 frames). Per frame: 1,208 draws
10.2 ms, 2,218 dispatches 4.0 ms, 729 soft points 0.85 ms, 204 hard points 0.14 ms; GPU-thread wall 16.9 ms (the
menu is capped at 60 Hz). Ops with the event: memo miss 40 %, stream copy 40 %, buffer sync 13 %, image find 3.2 %,
layout change 2.6 %, image upload 0.1 %, pipeline creation none.

| Recorders | ops ms (median) | wall ms median / p95 | same, ops at 70 % cost |
|---|---|---|---|
| 1 (today) | 14.9 | 16.9 / 20.6 | 12.8 / 15.4 |
| 2 | 10.0 | 12.1 / 14.5 | 9.3 / 11.1 |
| 4 | 7.9 | 10.0 / 12.0 | 7.8 / 9.5 |
| 6 | 7.2 | 9.2 / 11.0 | 7.3 / 8.8 |

Runs cut at hard points only, strict stops (22 % of 4-recorder chunks stop early, mostly at image lookups and
transitions); with image lookups made worker-safe 9.8 ms. Cut also at soft points (Regaliant's rule) 10.8 ms. Only
55 % of the menu's op time is in runs of 64+ ops (the wide shot: ~82 %), so the menu is the harder case. The
parallel ceiling is real: 4 recorders halve the CP's op time.

## The CPU budget: the limit after the CP (found with Gate 1)

Thread samples with exact symbols (census DLL, menu, cap-20261210-134533) split each helper's time into real work
and waiting: CpSequencer 17.8 CPU-s of 20, ~80 % spinning (`Sequencer::WaitSlow`, `ReadyRef`); CP recorder 16.1,
~67 % spinning (`Ring::WaitPublished`), the rest the driver's recording; draw-prep workers 12.8 + 12.8 + 4 x ~4.8,
15-35 % spinning (`workerGate.h:229`). Draw-prep is used, not wasted (99 % of prepared draws and all prepared
dispatches are committed), and costs ~8.6 µs of CPU per op: about twice the CP's own work. Its real work: ~40 %
guarded guest reads (`TryReadShaderCleanBacking`), ~25 % the resource-table walk (`SrtTraceSession`), ~15 %
recording the reads for the commit's certificate (`ReadSet::Record`).

Applied to the wide-shot capture (cap-20261210-130914, 37.6 fps): ~4.3 cores of real work, ~114 ms of CPU a frame
(draw-prep ~54, CP ~25, game and audio ~22, recorder ~8, sequencer ~5), plus ~1.8 cores of spinning. At 60 fps the
same work is ~6.9 cores, on a 6-core / 12-thread Ryzen 5600X worth ~7.5 cores with SMT. So a parallel CP alone
would run into the CPU's total throughput before 60 fps in the wide shot. The rework must also cut work per op:

1. Draw-prep's table walks are the largest CPU consumer. Regaliant moves them to the GPU for buffers ("GPU-resolved
   chains", `rdna/src/translate/mod.rs` `Spec::gpu_loads` / `gpu_res`): with the mirror, a shader reads its scalar
   loads and buffer V#s from guest addresses itself, as the PS5's GPU does, and the CPU walks nothing for them.
   Images stay CPU-resolved (image sets). This needs Part A and recompiler work; it is the largest work cut
   available.
2. The mirror (Part A) removes the CP's buffer work (memo, stream copies, syncs: ~30 % of an op).
3. The helpers' spinning (~1.8 cores) has to go, or the recorders have no cores: the spin limits
   (`KYTY_CP_SEQ_SPIN_US` 200, `KYTY_CP_RECORDER_SPIN_US` 30, `KYTY_DRAW_PREP_SPIN_US` 10) are a settings A/B.

Order: Part A (mirror) -> GPU-resolved buffer descriptors -> Part B (parallel recording), each measured.
(Superseded by the next section: Part A does not pay without write announcements; Part B goes first.)

## Part A measured: the mirror does not pay without write announcements (2026-12-10)

Four measurements, menu:

1. **Where the CPU-written data comes from** (`KYTY_STREAM_COPY_STATS=1`, now split by 1 GiB block,
   hybrid-run534). Stream copies per frame: 3,991 (3.1 MB, ~450 distinct 4 KiB pages). By block: 0x2_0000_0000
   (1.8 GB, mapped once, prot 0xf2) 3,123 copies, 158 pages; 0x13_8000_0000 (3 GB) 692 copies, 189 pages;
   0x14_8000_0000 116 copies, 81 pages; the double-mapped ring block at 0x10_8000_0000 only 10. So the double
   mapping was not the obstacle.
2. **The mappings' protections** (Kyty's `MapDirectMemory`, now one "DirectMap" line each on stdout): every GPU
   block is CPU read-write and GPU read-write (prot 0xf2; 0x33 for the aliased view and a 2 MB block); two blocks
   are GPU no-access (0x16_c000_0000 128 MB, 0x17_0000_0000 12 MB). Little memory is GPU-only by label.
3. **Write-watch cost** (`tools/writewatch_bench.cpp`, private `MEM_WRITE_WATCH` memory, 10 GiB reserved, 4 GiB
   touched): one `GetWriteWatch` take with reset over everything costs 5.0 ms (64 MiB windows) to 7.3 ms (4 MiB
   windows), ~1 µs per resident MiB; over 30 known 4 MiB windows 0.12 ms. The first write to a watched page
   after a take costs ~0.6 µs (a protection fault in Kyty: 30-80 µs). Guest memory is also a section here
   (Kyty's `GuestBackingStore`, `CreateFileMappingA` + `MapViewOfFile3`, plus a whole-backing writable alias),
   so write-watch would mean private memory without that alias.
4. **How often CPU writes must reach the GPU** (`KYTY_SUBMIT_STATS=1`, hybrid-run535): ~2,720 graphics
   submissions a second, ~45 a frame, 12 KiB each. A mirror must have each submission's CPU writes in it
   before the submission runs. Per submission: a write-watch take of the right windows (~0.12 ms x 45 = 5.4 ms a
   frame) or protection faults on ~450 ring pages a frame (the hot-pages lesson); re-uploading the ~450 volatile
   pages each time is ~80 MB a frame. Today's per-binding stream copies (3.1 MB a frame, ~110 ns each) are
   cheaper than any of these.

Kyty's own coherence traffic is small (menu, cap-20261210-134218 counters, per frame): 22 guest write faults,
~1,490 pages unprotected and protected again, 13.6 buffer uploads of 4.4 MB, plus the stream copies. The cost
is the per-binding decision path, not the detection. A mirror becomes worth it only with LarpCity's model: the
game's own allocator announces its writes (a `host/` hook on MLB's constant rings), so nothing is detected.
That stays a later step, after the allocator is found.

What the announcements would have to cover (hybrid-run538, menu, `StreamCopyWindow` lines: the copied pages of
six consecutive frames as runs):
- **Double-buffered frame heaps, ~280 pages a frame:** 0x2_0af6_3000-0x2_0b0x_xxxx and 0x2_0cd6_3000-0x2_0ce5_xxxx
  alternate frame by frame (30 MB apart), as do 0x13_8641_8000.. and 0x13_8741_8000.. (16 MB apart). A linear
  per-frame allocator, reset each frame: the natural hook point.
- **~350 fixed pages rewritten in place every frame:** the same addresses each frame, scattered over
  0x13_86.. -0x13_b7.., 0x14_8b.. -0x14_9c.., 0x2_4b0e.., 0x13_d3.. and 11 single pages at 0x10_834f.. -0x10_83a8..
  (the double-mapped view). Persistent buffers updated where they live; no allocator call names those writes,
  so they would need write-watch over their (known, fixed) windows or per-submission compares.

## Gate 1 without the mirror: parallel recording on today's buffer cache (2026-12-10, hybrid-run536)

The trace's "buffer sync" event fired on every `SynchronizeBuffer` call, including the lock-free read-only
check that uploads nothing; it now fires only past that check (12.6 % of ops -> 3.8 %). New menu trace
(cap-20261210-140824, 196 frames), `run_trace_schedule.py --stops strict,nomirror --splits hard`:

| Recorders | strict (buffer events private) | nomirror (real uploads and written bindings stop a chunk) |
|---|---|---|
| 1 (today) | ops 14.2 ms, wall 16.8 / 20.8 | same |
| 2 | 9.6 ms, wall 12.3 / 14.7 | 12.4 ms, wall 15.0 / 18.6 |
| 4 | 7.6 ms, wall 10.2 / 12.3 | 10.7 ms, wall 13.2 / 16.5 |
| 6 | 6.8 ms, wall 9.4 / 11.1 | 10.1 ms, wall 12.3 / 15.7 |

So Part B is worth building without the mirror: -25 % of the CP's op time with 4 recorders when uploads stay
serial, -47 % when they are handled on the recorders too (an upload must reach the GPU before every earlier
chunk's reads in GPU order, so a recorder cannot just clear the dirty state: uploads are hoisted to the start
of the run from the draw-prep binding plans, or logged per chunk). The menu has only 55 % of its op time in
runs of 64+ ops; the wide shot ~82 %, so its gain is larger. Part B is the same thing as
`docs/parallel-commit.md` stage 5a ("commit workers for pure ops"), whose groundwork (stages 1-4: worker-readable
memo and tracker, worker stream copies and hits, fragments, chunk edges, image logs, dispatch plans, written
probes) is built; 5a itself is not. The draw-prep threads become the commit workers, so no threads are added.

Next: build stage 5a behind a switch with a verify mode; then hoisted uploads.

## Execution plans for repeated draw groups: measured, not built (2026-12-11)

Proposal: compile recurring groups of 8-16 draws into reusable execution plans (pipeline, bindings, descriptors
prepared once), validate their dependencies each frame, and take the normal path on a miss. It rested on the
player's wide-shot test (45.53 fps, CP 21.80 ms a frame, 32.1 % two-refresh presents; `docs/port-notes.md`,
`work/scratch/early-wide-18882-27409`) and on op sequences of 66 captured GPU-op frames (Dec 10 and 11): 85 % of
draws in repeated groups of 4, 46-54 % in groups of 16, only 37 % at the same position as in the previous frame.

**The repetition is structural only.** Wide-shot run with `KYTY_CP_REPEAT_TRACE=1` (player, 2026-12-11 23:35,
`work/scratch/wide-repeat-20261211/cprepeat-24192`, 1,151 steady frames of 1,819 draws and 6,606 dispatches).
Share of a frame's draws whose key also occurs in the previous frame (`m1`) and two frames back (`m2`), median:

| Key | m1 | m2 | at the same index |
|---|---:|---:|---:|
| shaders, programs, state, targets, viewport, T#, S#, V# shape without address | 100 % | 100 % | 40-70 % |
| V# words (with addresses) | 4.7 % | 8.1 % | 4.7 % |
| user SGPRs | 0 % | 4.3 % | 0 % |
| user data of the resource snapshot | 4.7 % | 5.1 % | 4.7 % |
| preparation's read set (ranges and bytes) | 5.0 % | 5.2 % | 5.0 % |
| read-set bytes only (any address) | 40 % | 44 % | 11 % |
| payload (first 4 KiB behind every V#) | 7.1 % | 8.5 % | 7.1 % |
| dispatch registers + user SGPRs (`dfull`) | 0 % | 89.8 % | 0 % |

Groups (`tools/repeat_groups.py`, 9 burst-frame pairs; a draw is covered when a window of k draws around it
recurs anywhere in the earlier frame):

| Key | k=4 | k=8 | k=16 | k=32 |
|---|---:|---:|---:|---:|
| structure | 99.7 % | 99.5 % | 79.1 % | 41.8 % |
| bindings (structure + arguments, V# words, SRT, user data, user SGPRs), frame-1 | 0 % | 0 % | 0 % | 0 % |
| bindings, frame-2 | 4.3 % | 4.3 % | 4.3 % | 4.3 % |

So the game gives about 95 % of its draws new buffer addresses and new user SGPRs every frame (per-frame
allocations, in a different order each frame). A plan can reuse only what is keyed on structure: programs,
pipelines, image sets and descriptor layouts, which the program cache, pipeline cache and image sets
(`docs/table-mode.md`) already reuse. The per-binding work (memo misses, stream copies) is redone because the
addresses are new, so no group-level validation can skip it. Draw-side execution plans are not built.

The proposal's other two parts, against the same data:
- **B, resource version tracking** (share a resource's preparation while its version holds): the draws do not
  bind the same resources at a new version; they bind new addresses, so a version per resource would rarely
  match. It would help only for the 40 % of read-set bytes that recur at other addresses, which needs a key that
  ignores addresses (content-addressed), a different design.
- **C, compute batching further upstream** (recognize compatible compute sequences before the per-dispatch
  snapshot, scheduling and validation work): this is lead 2 below; dispatches are the case where inputs do
  repeat.

The repeat trace runs without the CP sequencer ("Kyty CP sequencer: off (KYTY_CP_REPEAT_TRACE needs the direct
CP)"), and dispatch batching and grouping need the sequencer front (`allow_batch`, `graphicsRun.cpp` ~3263). That
run's timings (CP 45 ms a frame, every dispatch recorded singly) are not comparable with normal runs; its hashes
are, since they come from the same preparation.

**Where the wide shot's CP time is** (`tools/cp_frame_breakdown.py`, cap-20261210-130914, 754 frames, median ms;
the categories are exclusive and add up to the CP wall time, 25.0 ms):

| Category | ms | |
|---|---:|---|
| `commit` (draw commits) | 10.5 | |
| `disp.*` (dispatch ops) | 9.7 | of which `disp.other` 6.5, `disp.program` 1.2, `disp.rebind` 1.1, `disp.emit` 0.6, `disp.bind` 0.4 |
| `resolver` | 1.1 | |
| `drawop` (draw ops outside their commit) | 0.9 | |
| `headself` + `headwait.deep` | 1.2 | |
| `prog.*` (program-lookup parts, any caller) | 0.3 | |

`disp.other` is dispatch-op time outside the named phases (`renderCompute.cpp`, `DispatchDirect`; the group
flush's own `DispatchOp` scope, `dispatchGroup.cpp:1371`). A grouped or batched dispatch returns before the named
phases, so its whole op lands there: about 1 µs each over ~6,200 dispatches, plus group flushes and the CP's
packet handling. `KYTY_DISPATCH_GROUP_STATS=1` splits the group part (append, index query, index note, write
proofs, flush, hazard); it needs a run without the repeat trace. NVIDIA driver time on the CP thread is 0.1 % of
samples in the Dec 10 and 11 captures (recording is on the recorder thread; the Dec 3 profile with 24 % predates
that).

**`disp.other` split** (player's wide shot with `KYTY_DISPATCH_GROUP_STATS=1`, sequencer on, 2026-12-11 23:49,
`work/scratch/wide-groupstats-20261211`, capture cap-20261211-234927: CP wall 22.7 ms median, commit 9.4,
`disp.*` 8.2, `disp.other` 5.25). The 10 s group block during the capture (~411 CP frames), per frame:

| Part | ms a frame | Count a frame, cost each |
|---|---:|---|
| group append (`AppendDispatchGroup`) | 2.00 | 1,814 calls (1,389 jobs grouped, the rest refused), 1.1 µs |
| of which memory index note | 0.69 | 1,389, 0.49 µs |
| of which memory index query | 0.36 | 1,389, 0.26 µs |
| of which write proofs | 0.24 | 1,389, 0.17 µs |
| group flush (`FlushDispatchGroup`) | 1.42 | 341 groups of 4.1 jobs (191 with one job, 56 %), 4.2 µs |
| hazard flushes (includes the groups they record) | 0.13 | 169 |
| rest of `disp.other` (by subtraction): morph batch path and dispatch-op handling | ~1.8 | 5,956 morph dispatches in 84 batches, ~0.3 µs |

Not grouped, a frame: 247 dispatches with images, 121 without a batched variant, 53 first seen. The memory index
holds up to 1,319 ranges; written notes merge 67 pieces each and read notes 326. The release DLL's CP sampler
(cp-stacks.txt) is not usable for names here: identical-code folding gives `CpOpAcquireMem` 98 % inclusive.

Leads from this:
1. The memory index and write proofs cost 1.3 ms a frame (FINDINGS, hazard-index entry). Group flushes cost
   4.2 µs each and over half the groups hold one job, so a lone job pays append plus flush (~5 µs) where the
   prepared direct path costs ~1.6 µs; how much a one-job flush costs is not measured yet.
2. Dispatches repeat with a two-frame period (`dfull` m2 90 %: same shader, registers, group counts and user SGPRs
   as two frames ago). Unlike draws, their user SGPRs (which hold the resource-table pointers) come back, so a
   dispatch's program lookup and binding plan
   could be kept for two frames and checked against the SRT bytes. Measure first: extend the repeat trace's
   dispatch record with the prepared V#/T# words and read set (as for draws), and the per-dispatch CP cost of the
   ones that would hit.
3. For draws, the cost is the per-binding resolution of new addresses; that stays the target of parts A and B
   above (address-independent bindings, parallel recording), not of a reuse cache.

## Gates (each a measurement, before the next build)

- **Gate 1, the ceiling, from a trace (no rework).** A per-op trace in Kyty (off by default): per op its cost, its
  run, and whether it touched state the mirror would not make private (image find/create/upload, layout change,
  pipeline creation, buffer creation, mapping change). A script schedules the trace on N recorders with chunk stops
  at those ops and gives the CP time a frame for N = 1..6. Pass: under 14 ms in the wide shot with 4 recorders.
  If it fails, the rework is not built, and the trace says which shared state to remove first. Alongside: log
  the protection of each `MapDirectMemory` (AnyPS5) to size the GPU-only memory, and look for MLB's
  constant-ring allocator (LarpCity's announcement model).
- **Gate 2, the mirror alone, menu and wide shot.** Part A behind `KYTY_MIRROR` with a verify mode (each binding
  compared with today's resolution). Pass: per-op cost down at least 25 % and no visual change.
- **Gate 3, parallel recording.** Part B behind its switch; same scenes, alternating runs, median and p95.
