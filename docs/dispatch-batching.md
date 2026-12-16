# Dispatch chain batching (design, 2026-12-05)

Goal: cut the command thread's per-dispatch cost in the wide stadium shot (CP-bound at 26 ms a frame; ~1,380
guest dispatches a frame, ~8.8 ms of CP in the `disp.*` categories) by turning many guest dispatches into few
host dispatches. It generalizes the morph batch (`KYTY_DISPATCH_BATCH`, `dispatchBatch.cpp`), which needs a
hand-written kernel per shader, to any eligible guest compute program.

## Evidence (port-notes 2026-12-05, hybrid-run234/235)

- `KYTY_BINDING_VLOG=compute` logs every compute dispatch's buffer ranges and the command-processor ops
  between dispatches; `work/scratch/chain_analysis.py <stdout.log>` analyzes it.
- **Segment:** a run of guest dispatches with no other CP op between them. Kyty already runs a segment's
  dispatches with no barrier between them (`KYTY_DISPATCH_OVERLAP`, on), and any other op breaks the chain.
  On the console too, dispatches without a CS partial flush between them may run concurrently. So the
  game does not order them, and running a segment's dispatches in any order or merged is a legal
  execution.
- Menu, 1,771 logged dispatches: grouping by shader inside segments leaves **349** host dispatches. The wide
  shot runs the same shaders.
- The chain shaders (`8e625f40`, `85a341ea`, `c453f32c`, `4aefa94b`, `1fb6a8cd`, `f43d6273`, `c7075ac1`,
  `f45b40c2`, `e21b1ab3`, `c65049bd`, `a79b74ab`, `0e472476`) bind buffers only (no images) and dispatch 1-D
  grids. `05d38a22`, `e8ccd810` and `6aff9a78` have images and stay on the normal path.
- Bindings overlap inside segments: for example, six `85a341` dispatches write one character's buffer
  `0x1380017880+0x33b50`. These are V#-level ranges. The writes themselves must be disjoint or order-free,
  since the game orders nothing. Verify mode checks this before batching is turned on.
- Same-shader V#s move inside compact windows (`8e625f`, 204 jobs: three reads cover a contiguous
  12.1 MiB; its write falls in a 36 MiB window with 21 MiB used).

## Design

### Recompiler: batched program variant (`CompileOptions::batched`)

The variant has the same IR, and only the SPIR-V emitter differs:
- **Job table** (a new storage-buffer binding): header `[job_count, row_dwords]`, `prefix[job_count]` (first
  global workgroup of each job), then one row per job:
  - the shader data as the normal program reads it: user-data registers, dispatch-thread extent;
  - per buffer: a 32-bit byte offset of the job's V# base inside the bound window, and the job's byte size;
  - the job's workgroup counts x, y, z.
- **Prologue:** global group g = `gl_WorkGroupID.x` (host grid is (total, 1, 1)); binary search `prefix` for
  the job; local linear group = g - prefix[job]; local group id = unflatten by the job's counts.
- `EmitShaderDataDwordLoad`: reads the job row instead of push data / shader-data storage.
- `EmitMemoryOffsets`: reads the 32-bit offsets from the row (the normal variant packs 8-bit offsets).
- `EmitInputComponentU32(WorkgroupId / NumWorkgroups)`: the job-local values.
- Buffer bounds: an address at or past the job's size for that buffer becomes out of range (UINT32_MAX, as
  `ByteAddress` already does for wrap), because the window binding no longer ends at the V#'s end.
- **Eligible:** compute, only `Buffers` descriptor kinds, no flattened SRT reads, no GDS, no BDA, no images,
  no indirect resources. Everything else takes the normal path.

### Command processor: segment window

`RenderExecutor::DispatchDirect` already appends morph jobs to a list that `ExecuteOp` flushes before any
non-dispatch op. Generalized:
- An eligible dispatch is appended to the open segment after its program lookup: the compiled program
  (identity of the specialization), the resource snapshot (V# ranges, user data), the groups and the
  write ranges.
- An ineligible dispatch is appended as a "keep" entry. Dispatches of one segment may run in any order, so it
  is recorded at flush, before the groups.
- Flush, at any non-dispatch op or the end of the submission: per compiled program, one host dispatch.
  - Each buffer binding is bound once as the window [min base, max end) over the jobs, through the normal
    binding path (read: `ObtainBuffer`; written: written binding).
  - The job table goes into the stream buffer.
  - The usual barrier comes before the batch, none between batches of one segment.
- Writes: at first the whole written window is marked GPU-written. If gaps cost readbacks, mark per-job ranges
  instead.

### Verify mode (`KYTY_DISPATCH_GROUP=verify`)

As the morph batch does it:
- Each segment runs the normal path.
- The batched variant runs on copies of every written window taken before the segment.
- The outputs are compared when the recording completes; mismatches are counted per shader.
- Any mismatch in a shader excludes it.

## Steps

1. Variant + table in the recompiler; a unit check that a single-job batch equals the normal program
   (verify mode with every dispatch batched alone).
2. Segment window and flush in the CP, verify mode, menu runs (hybrid smoke) until no mismatch.
3. On mode, menu A/B (CP `disp.*` time, fps), then the player's wide shot.

## As built (2026-12-05, verify runs hybrid-run241 to 248)

Where the implementation differs from the design above, and what the verify runs showed:

- **Flattened SRT reads are allowed.** Each job's SRT dwords go after the rows in the job table.
- **Order.** Grouping runs a group's jobs at the end of the segment, all at once. So the CP keeps the guest's
  order wherever memory meets. Pending groups are recorded in the order they were created.
  - A job may meet jobs of earlier groups, since those still run first.
  - A job that meets its own group or a later group records that group and every group before it first.
  - "Meet" means a write against a read or a write. It uses the read buffers' whole ranges and the written
    buffers' proven write spans.
  - A dispatch that is not grouped records groups the same way. If it has images, BDA or address writes,
    every group is recorded first.
- **Write spans were loose by 8 bytes on each side.** `WriteRangeEvaluator::AccessSpan` padded every span to
  `[lo - 8, hi + 12)` to allow for 64-bit elements, but only 64-bit atomics use them.
  - The chain shaders (`1fb6`, `4aef`, `c453`) are one-dword fills and copies on neighbouring blocks. The
    padding made every block "overlap" the next.
  - Buffers without atomics now get exact dword spans. The emitter indexes the dword of the guest address,
    so the span is `[(base+lo) & ~3, ((base+hi) & ~3) + 4)`.
  - Result at the menu: 3.3 to 7.7 jobs per batch, 9.5k to 0.7k single-job batches per 10 s, and no early
    flushes left. So the segments really are order-free, as the evidence above said; the order rule
    stays as the safety net.
- **Verify harness.**
  - Every buffer of a job, not only the written ones, is copied before its normal dispatch. The variant
    runs on these copies only. Windows that overlap share one copy, because aliased bindings share
    memory; `a79b74ab` binds one buffer twice, 4 bytes apart.
  - The reference for each job's written spans is copied right after that job's normal dispatch. A later
    dispatch may write the same bytes again (run 244 compared against the end of the segment and
    reported such false mismatches).
  - Run 248: about 222k spans checked per 10 s, 0 mismatches.
- **Coverage at the menu** (per 10 s in verify, about 12 fps):
  - 50k dispatches grouped;
  - 15k not grouped because they have images;
  - 41k with no variant: 14 programs whose memory is "address memory" (BDA); not covered yet.

## Address-memory programs and layers (2026-12-09, verify runs hybrid-run452 to 455)

**The "address memory" programs had no address memory.** In the wide shot, the costliest dispatches on the
command thread were the character chain shaders `85a341ea`, `f43d6273`, `c7075ac1`, `e21b1ab3`, `f45b40c2`,
`0e472476`, `711f9942`, `d8567fa0`, `2d8458d5` and `f7b054f9`. The menu's `KYTY_DISPATCH_PROGRAM_STATS`
(hybrid-run451) shows them at 3.8-11.9 µs each on the normal path, about half of all `DispatchDirect` time,
against 0.3-1.1 µs for the grouped ones. All of them were refused a variant as "address memory". They have no
address access, though: their scalar reads of the SRT are replaced by reads of the flattened SRT
(`SrtWalker::PatchReads`), and each replaced read leaves its `MemoryInfo` behind (kind `ScalarAddress`,
accessed by no instruction). Their normal SPIR-V has no physical pointers, and `uses_dma` is false.
`BatchedDispatchIneligible` now counts address memory only when an instruction still accesses it.
`KYTY_DISPATCH_GROUP_UNUSED_ADDRESS=0` brings back the old rule, for before/after runs.

**Returning atomics.** Verify (hybrid-run452/453, with a new per-shader tally) found one mismatching shader:
`f45b40c2`, in about half of its spans, every dword. It allocates output slots with an atomic add whose returned
value it uses (append), so where its output goes depends on the order its workgroups run in. The normal path
runs the jobs one after the other; the variant interleaves them. A program with a buffer atomic whose result is
used now gets no variant ("returning buffer atomic"). After that (hybrid-run454): 314k spans checked per 10 s,
0 mismatches, every grouped shader included.

**Layers (`KYTY_DISPATCH_GROUP_LAYERS`, on; 0 off).** With the chain shaders grouped, about 9,500 jobs per 10 s
met an earlier job of their own group: one character runs the same shader several times on one buffer. The old
rule then recorded every pending group up to that one, which left 2.5 jobs per batch. Now a job joins its
program's latest pending group after the last group its memory meets, or opens a new group after every pending
one. The order argument is the same as before: a job runs after every pending group its memory meets, and
before only groups that do not meet it. A program's repeated passes become one group per pass, each holding
that pass of every character. Verify (hybrid-run455): 0 mismatches in 132k spans. Verify covers fewer groups
with layers, because larger groups more often span a submitted recording, which the harness skips.

**Inside a run, meeting keeps only the recording order (2026-12-15, Kyty 0017).** Layers gave every group whose
jobs met an earlier group a full barrier, and broke the overlap before a direct dispatch that met one. Inside a
run the guest orders nothing, and the direct path overlaps those same dispatches, so those barriers only cost
GPU time: 59 a frame in the menu, 87 in the runner pitch. Now only a run that went across a partial flush orders
with a barrier (`KYTY_DISPATCH_GROUP_RUN_BARRIERS=1`, live, restores it everywhere). Menu GPU busy median 11.68 ->
11.05 ms; verify 0 mismatches. Details: `docs/port-notes.md`, 2026-12-15.

## Across partial flushes, and the memory index (2026-12-09, hybrid-run467 to 492)

**Why runs ended too early.** In the wide shot (cap-20261209-162021) the character chain is one stretch of
compute per character (`1fb6`, `4aef`, `c453`, `f43d` x3, `c650`). The game separates each character's passes
with an `EventWrite` CS_PARTIAL_FLUSH (event type 0x07), and every partial flush ended the run. A group then held
one character's pass, about 1,400 host dispatches a frame. In the menu, partial flushes ended about 48k runs per
10 s.

**Absorbing them (`KYTY_DISPATCH_GROUP_ACROSS_FLUSH`, on; live).** A CS partial flush with pending groups and no
pending morph batch now leaves the run open (`AbsorbComputePartialFlush`, `graphicsRun.cpp`). The partial flush
orders compute work against compute work recorded before it. Grouped jobs are recorded later, so the rules are
these:
- A group whose jobs meet an earlier group (`met >= 0`) is "ordered". It gets a full write barrier, and it does
  not join the dispatch-overlap chain.
- The partial flush still emits its own barrier, which orders the direct dispatches recorded before it.
- A direct dispatch or a morph job that meets pending groups records them first and then breaks the overlap
  chain.
- The command thread reads guest memory to prepare a dispatch. When that memory is written by a pending group,
  the group is recorded first (`FlushDispatchGroupsBeforeRead`). The check uses the prepared dispatch's
  certificate ranges (`DrawPrep::PreparedReadRanges`); a serial preparation records every pending group.

**Memory index.** "Which pending group does this job meet last" was a scan over every pending job, which grows
with the square of the characters. It is now an index per run: the written spans and the read ranges, each
range with the highest group that touches it. A job is placed in its program's first pending group after that
group, else in a new group (list scheduling by depth).
- The first index was a `std::map` of disjoint ranges. It cost 1.36 µs per job (hybrid-run483), because most
  notes were fresh ranges, so most of them made a tree node.
- It is now an unsorted buffer of 64 to 256 notes, which queries scan. A full buffer is merged into a sorted
  array of disjoint pieces in one sweep, and that sweep also drops pieces of groups already recorded. An exact
  repeat of one of the last 16 notes only raises its group.
- Standalone check (`work/scratch/rmm`): 1.9M random queries against a brute-force list, 0 wrong. Speed per
  note: 0.4x to 0.8x of the map's time.
- In the game the note cost fell from 1.36 µs to under 0.8 µs per job.

**Morph jobs.** Their hazard check derived the guest range of every buffer of the program: 0.72 µs, about 770k
times per 10 s in the menu. It now uses the ranges the batch already decoded (`AppendDispatchBatch`):
- the job's four windows, every time;
- BITS and OUT only at a batch's first job, because any other dispatch, which is what grows a group, records
  the batch first.

**Verify** (`KYTY_DISPATCH_GROUP=verify`): 0 mismatches in every run.
- hybrid-run470: across partial flushes, 15.6 jobs a batch.
- hybrid-run471: morph jobs take the hazard check.
- hybrid-run485: the flat index and the morph ranges, 274k spans checked per 10 s.

**Menu A/B** (hybrid-run486 to 491, order A C D A C D, last 40 s of 60 s at the menu).
- A: old rules (`UNUSED_ADDRESS=0 LAYERS=0`).
- C: layers, runs end at partial flushes.
- D: C plus runs across partial flushes, the default.

| | dispatches grouped / 10 s | jobs a batch | `disp.*` ms/frame | `disp.other` | game frame median / p95 |
|---|---|---|---|---|---|
| A | 231k-235k | 7.5 | 4.21, 4.16 | 1.48, 1.49 | 17.64 / 21.14, 17.24 / 20.27 |
| C | 375k-386k | 5.4 | 4.75, 4.37 | 3.13, 2.89 | 19.67 / 23.45, 18.15 / 21.16 |
| D | 387k-402k | 14.0 | 4.80, 4.48 | 3.30, 3.06 | 18.28 / 21.37, 18.02 / 21.47 |

In the menu, which has 2-3 characters, D still costs about 0.3-0.6 ms more of dispatch time than A:
- the grouped path's own costs (append about 1.7 µs a job, flush about 12.7 µs a batch) sit in `disp.other`;
- they outweigh what the grouped dispatches save in `rebind`, `emit` and `bind` (-1.3 ms).

Across launches, D is cheaper than C: across partial flushes, batches hold 14 jobs instead of 5.4.

**Same-process A/B.** `tools/live_ab.py` alternates the live switches `KYTY_DISPATCH_GROUP_PAUSE` and
`KYTY_DISPATCH_GROUP_ACROSS_FLUSH` within one run, and compares each slot with the nearest slot of the reference
state.
- Harness check (hybrid-run492, menu, 3 s slots): a known 2 ms CP spin a flip read as +2.1 ms of CP a frame.
- Same run, paired against C:

  | State | CP a frame |
  |---|---|
  | No grouping | +0.54 ms |
  | D | +0.57 ms |

- Gameplay (`work/scratch/wide-live-ab`, the player's tutorial game, 2 s slots, 110 slots before a power cut),
  paired against no grouping:

  | State | All slots | Heavy slots (25 ms a frame or more, 17 pairs) |
  |---|---|---|
  | C | -0.56 ms a frame | -1.16 ms |
  | D | +0.06 ms | -0.65 ms |

**Decision: `KYTY_DISPATCH_GROUP_ACROSS_FLUSH` is off by default.** It stays a live switch, for later work.
Collapsing the chain into fewer host dispatches did not pay, because each job still costs about as much as
the direct dispatch it replaces:
- the append, about 1.7 µs;
- the flush;
- the ordered groups' barriers;
- the checks before command-thread reads.

What is left to win is in that per-job work, not in the number of host dispatches. The flat index and the
morph-job hazard check stay, since they also make C cheaper.

## 2026-12-11 – Reuse compute descriptor layouts during preparation

The first experiment targets work before the command processor appends each job. It still publishes
one slot per dispatch. `KYTY_DISPATCH_EARLY=1` (live, enabled by the launcher) lets a worker recognize a sealed
compute plan with five or six buffers and a dense table of eight or twelve words. This includes both
morph decoders and other shaders with these layouts. The worker remembers where the descriptor words
come from. It reads current values on every job, checks active sources, uses the normal clean-memory
certificate and builds the usual specialization. Unrecognized layouts and failed reads fall back.
The shaders, dispatch counts and output formats stay the same.

**Correctness.** With `KYTY_DISPATCH_BATCH=verify`, the grouping path deferred the reference dispatch
until after the comparison. All 2,887 checks failed in `work/scratch/early-verify`. With grouping off,
all 3,368 passed in `early-verify-solo`. Patch 0002 records the reference immediately during verification.
With grouping back on, `early-checked` passed 4,115 GPU output checks. In that run
`KYTY_DISPATCH_EARLY=verify` compared at least 196,608 snapshots and specializations with zero differences
and returned the normal result. With the optimized result in use, `early-active-verify` also passed
3,924 GPU output checks. These are menu tests.

**Measurement.** Set `KYTY_DISPATCH_PREP_LOG=<path.csv>` for attribution. Run
`py -3 -I tools/dispatch_prep.py <path.csv> --last 450` or select a range with `--first-flip` and
`--last-flip`. The file covers window dispatches, grouped by prepared shader and completed CP flip.
Failed preparations use hash zero. Preparation sums elapsed time across workers and any CP work on
the slot, which can overlap. Head includes waiting and CP preparation. Execute includes validation,
recording and in-call flushes. Later batch flushes are outside these timers.

Same menu, alternating every two seconds for twelve slots per run. The per-frame figures exclude the
first and last slots and four flips at each edge. The instrumented run (`work/scratch/early-ab`) had
528 off and 547 on frames. Both settings had a median 994 morph jobs and 1,907 total dispatches per
frame, with no morph failures. The separate pace run (`early-pace`) had the prep log and samplers off.

| Menu measurement, ms per frame | Off median / p95 | On median / p95 |
|---|---:|---:|
| Morph preparation, summed | 1.250 / 1.449 | 0.714 / 0.873 |
| Morph CP head + execute | 0.443 / 0.556 | 0.395 / 0.538 |
| All dispatch preparation, summed | 4.125 / 4.761 | 3.302 / 3.915 |
| All dispatch CP head + execute | 3.359 / 4.278 | 3.179 / 4.132 |
| Present interval, 554 off and 555 on frames | 16.676 / 17.011 | 16.675 / 17.042 |

The median paired CP saving in the pace run was 0.15 ms per frame. Menu FPS stayed at the cap.

**Player's wide shot.** In `work/scratch/early-wide-13154-16304`, the original two-state launcher
alternated every three seconds. The 792 off and 822 on frames gave 44.51 and 45.49 FPS respectively
using total flips divided by elapsed time. Mean CP time was 22.30 and 21.82 ms. Mean GPU busy time
was 14.96 and 14.99 ms. The trimmed present intervals had median / p95 of 16.821 / 33.561 ms off
and 16.813 / 33.555 ms on. Comparing each on slot to the following off slot produced five wins in
six pairs, with changes ranging from -1.42 to +0.94 ms. The default stayed off pending a repeat.

## 2026-12-11 – Share preparation within a morph batch

`KYTY_DISPATCH_RUN_PREP=1` (live, enabled by the launcher) lets the sequencer omit a draw-prep slot for
consecutive direct dispatches of an address the resolver has already batched. Each dispatch keeps
its own register snapshot and place in the command stream. The sequencer asks for a full preparation
at least every 64 eligible jobs. A stale address hint can only force a serial lookup.

The first validated job lends its read certificate to the open batch. The resolver checks the CS
registers, program permutation, wide-dispatch flag, shader map and read certificate. In log mode
it can share a successful check across jobs until the coherence generation changes. Unowned reads
and value mode always recheck. Every job reads its current descriptor table through the exact clean
backing check. Only buffer addresses and record counts may change without a new specialization.
The existing batch append still checks aliases, shared bindings, shape, capacity and window bounds.
Pending dependencies across partial flushes take the original path.

`KYTY_DISPATCH_RUN_PREP=verify` repeats the serial lookup before accepting a continuation and checks
the program, specialization and every buffer. Combine it with `KYTY_DISPATCH_BATCH=verify` to compare
the GPU result against the original dispatches. Leave both verifiers off for timing.

The first prototype (`early-runcost`, menu attribution) reduced morph slots from 978 to 36 per
median frame. `KYTY_DISPATCH_PREP_LOG` only measures slots. It excludes the work moved onto the CP.
With timers off (`early-runpace`), the two switches together cost 0.59 ms more CP time per frame
than the baseline in the median block. The revised path shares the log check within a generation
and reads only the buffers the kernel consumes.

The revised path (`early-runverify2`, both switches enabled) passed at least 131,072 serial
comparisons and 3,331 GPU output checks in the menu. Both decoder hashes appeared in the checks.
The warm menu comparison (`early-runpace2`, 1.5 s slots, six balanced blocks, no samplers or
verification) showed no consistent gain. Each configuration below used the same DLL.

| Settings | FPS | Present median / p95 (ms) | Median CP change vs off (ms) |
|---|---:|---:|---:|
| Both off | 58.52 | 16.672 / 17.082 | 0 |
| Early descriptors only | 57.06 | 16.709 / 32.721 | +0.151 |
| Early descriptors and shared preparation | 58.08 | 16.672 / 17.142 | +0.324 |

Both switches together beat the baseline in three of the six menu blocks.

**Player's wide shot, `work/scratch/early-wide-18882-27409`.** All six orders completed.
FPS and mean busy times use the 18 measured slots. Present intervals also exclude four flips
at each slot edge. The last column counts intervals spanning two display refreshes.

| Settings | Frames | FPS | Mean CP / GPU busy (ms) | Present median / p95 (ms) | Two refreshes |
|---|---:|---:|---:|---:|---:|
| Both off | 524 | 43.54 | 22.80 / 14.77 | 16.861 / 33.540 | 180/476 (37.8%) |
| Early descriptors only | 532 | 44.08 | 22.52 / 14.79 | 16.808 / 33.601 | 175/484 (36.2%) |
| Early descriptors and shared preparation | 547 | 45.53 | 21.80 / 14.71 | 16.804 / 33.551 | 160/499 (32.1%) |

Both changes together beat each alternative in five of six blocks. The median within-block
frame-time saving was 1.341 ms versus both off and 0.358 ms versus early descriptors alone.
Omitting any one block left a gain of 1.41–2.80 FPS over both off. The command processor
still limits throughput. The menu verification checks are separate from these timing runs.

The hybrid launcher now enables both switches. Set both to 0 for the original behavior.
To measure the full worker workload with `KYTY_DISPATCH_PREP_LOG`, set
`KYTY_DISPATCH_RUN_PREP=0` so that every eligible job gets its own slot.

**Wide-shot test.** Start `tools/bench-dispatch-early.cmd` with the game closed. Get to a repeatable
wide shot, press a key in the console, then return to the game within six seconds. Hold the view
steady for 40 seconds without an F12 capture. The launcher uses two-second slots. Each of six blocks
tests both switches off, early descriptors alone and both switches on, in a different order.
The report excludes one warm-up and one cool-down slot and compares within each block. The game
ends the comparison with both switches off. Logs go in `work/scratch/early-wide-*`. To repeat the report, run
`tools/bench-dispatch-early.cmd report <run-folder>`. Use a full pace log from the same launch.
If the camera changes during the comparison, repeat with a stable view.
