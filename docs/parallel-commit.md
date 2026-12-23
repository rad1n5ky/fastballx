# Parallel commit (A2, full version): taking the cache work off the command thread

Status 2026-12-08: stage 0 (measurement), stage 1 (worker-readable binding memo and tracker, with a verify
mode), stage 2 (stream copies on the workers, `KYTY_WORKER_STREAM`) and the first part of stage 3 (memo hits,
`KYTY_WORKER_HITS`) built, off by default; see their sections. The concrete plan for stages 4-5 is in "Stages 4-5:
the concrete plan"; 4a (fragments), 4b (chunk edges, `KYTY_CP_FRAGMENT_OPS`) and 4c (image-state logs,
`KYTY_CP_IMAGE_LOG`) built, off by default; 5a's first slice (dispatch binding plans,
`KYTY_DRAW_PREP_DISPATCH_PLAN`) and 5b's first three slices (the GPU-write log, `KYTY_GPU_WRITE_LOG`; worker probes of written bindings,
`KYTY_WRITTEN_PROBE`, bound by the CP with `=1`; formatted written bindings, `KYTY_WRITTEN_EPOCH_TEXEL`) built, off
by default. 5b's fourth slice (2026-12-09): texel reads of pages without images through the read memo,
`KYTY_TEXEL_READ_MEMO`, on in `hybrid-env.cmd`; the worker ring split by worker count. Fifth slice: the "WorkerMiss"
breakdown and the memo hash fix (dispatch stages a worker could take whole: 21 % -> 53 %, 75 % with a 2^18 read memo). Design written 2026-12-05. Evidence: the player's captures cap-20261205-213620
(wide shot) and cap-20261205-213650 (substitution screen) of hybrid-run256-user, CP sampler profile
(`tools/cp_profile.py`), menu commit steps of hybrid-run254 (`KYTY_CP_COMMIT_STATS=steps`).

## Why

Both slow scenes stay at 30 fps because the command thread (CP, `Thread_Gpu`) needs more than one vblank:

| Scene | CP busy a frame | Commits a frame | Draw commit | Dispatch work | GPU a frame |
|---|---|---|---|---|---|
| Wide shot | 25.9 ms | 2,060 | 12.4 ms | ~9.5 ms (1,550 dispatches) | 13.7 ms |
| Substitution screen | 21.0 ms | 1,685 | 11.1 ms | ~5.7 ms | 26.8 ms |

60 fps needs the CP under ~14 ms (room for spikes). Cheaper single steps have been taken for months (KYTY_CP_COMMIT,
draw runs, memos, dispatch grouping): what is left is spread over many cache operations, none worth more than a
few percent alone. The only remaining step change is to do the per-draw cache work on several threads.

## Where the CP's time goes (wide shot, CP sampler, 20 s)

Function names are approximate (the LTO build folds identical code), but the shares are consistent with the menu
step timers:

- **Buffer cache, ~35-40 %:** `RebindBuffers` 21 % inclusive, `ObtainBufferNow` (memo misses: stream copies of
  CPU-written rings, uploads) 11 %, `ObtainReadBindingMemo` 9 %, `SynchronizeBuffer` 5 %,
  `PreserveImagesForGpuWrite` 5 %, `ObtainWrittenEpoch` 5 %.
- **Textures and images, ~10 %:** `PrepareBindings`/`RebindImages`/`ResolveTexture`, texture memo runs, views.
- **Descriptors and commands, ~10 %:** `CommitBindings` (5 % self), the command-stream encoder, push descriptors.
- **Programs and pipelines, ~5 %:** `GetGraphicsPrograms`, `MaterializeResources`.
- The rest: dispatch grouping and batching, draw prep validation, waits, `memcpy`.

Menu commit steps (hybrid-run254, diagnostics build, per starting draw, 11.2 µs): buffers 2.01, prepare bindings
1.69 (textures 1.40), commit bindings 1.68, emit 1.26, programs 0.95, images 0.84, vertex/index 0.73, targets
0.46, acquisition 0.44, FindBuffers 0.43, rest ~0.7. Grouped: **buffer cache ~3.2 µs, texture cache ~2.7 µs,
descriptors and encoding ~2.9 µs, programs ~1.1 µs, rest ~1.3 µs.**

## What the draw-prep workers do now, and why they stop there

The draw-prep workers (P4b, `drawPrep/bindingPlan.h`) already compute every pure part of a draw ahead: V# ranges,
user data, sampler handles, texture memo hashes, pipeline lookups. The CP takes an item only when its certificate
(a generation counter) still holds. A worker never calls into the buffer cache, texture cache, tracker, scheduler
or Vulkan objects, because these are owned by the CP and have almost no locking (bufferCache.cpp and
textureCache.cpp are ~14,500 lines; three mutexes, for side paths).

Everything left on the CP is a side effect or reads state the CP mutates in the same draw:

| State | What a draw does to it | Order needed |
|---|---|---|
| Read-binding memo (`BindingMemo`, 32k slots) | reads; records on a miss; touch marks | per binding; misses write slots another draw reads |
| Memory tracker (CPU-dirty/GPU-owned pages, region serials) | reads signatures; GPU-write marks for written bindings; dirty clears after uploads | yes: a later read of a written range must see the mark |
| Stream ring (copies of CPU-written ranges, ~6,300 a frame in the menu) | reserves space; copy deferred to the recorder | ordered against CP guest writes (`NoteGuestWrite` drains) |
| Buffer registry (FindBuffer, ObtainBuffer, joins, GC/LRU) | reads; creates/joins on a miss; touches | creation and joins are rare but structural |
| Texture cache (FindImage, views, DCC/CMASK metadata, uploads) | reads; memo runs; creates views; uploads dirty images | uploads and metadata decisions are ordered |
| Image layout state (`Image::Transit`) | every bound image transitions in `CommitBindings` | strictly sequential |
| Command stream (encoder for the recorder thread) | appends descriptors, barriers, draws | strictly sequential |
| Draw-run and dispatch-run state (`m_run`, `m_dispatch_run`) | continuation decisions from the previous draw | sequential |

## The CPU budget

The PC has 12 logical CPUs (6 cores with SMT). In the wide shot the GPU stack already keeps about 5.5 busy:
`Thread_Gpu` (CP) 99 %, `CpSequencer` 97 %, `CP recorder` 88 %, `DrawPrep#1`/`#2` 75 % each, `DrawPrep#3`-`#6`
~24 % each, `DrawPrep#0` 15 %. Much of the sequencer, recorder and draw-prep time is spinning (hybrid-run254
sampler: the recorder is ~20 % in the driver, draw-prep #1/#2 mostly spin). So parallel commit must not add threads.
It must turn the existing spinning workers into commit workers and cut spin budgets where they then wait.

## Design: chunked commit of sync-free runs

The end state follows Regaliant's model, with Kyty's caches kept:

1. **Ordering points split the command stream into runs.** These are CP guest writes, waits, event writes, DMA,
   flips, and anything that drains today. Inside a run, draws and dispatches only read guest memory the CP does
   not write during the run.
2. **The CP cuts a run into chunks of N commands (N ~ 16-64) and hands them to workers in order.** A worker
   commits its whole chunk: lookups, misses, uploads, descriptors. It records into its own command-stream fragment.
   The recorder thread replays fragments in chunk order.
3. **Shared state gets three kinds of treatment:**
   - **Read concurrently, written rarely:** buffer and image registries, the binding memo table, tracker
     signatures, the program cache. Readers use a sequence counter (seqlock) per structure and retry on a
     concurrent change. Objects are freed only after every worker has passed an epoch (deferred reclamation),
     like the "structure guard" epochs the buffer cache already keeps.
   - **Per worker, merged at the chunk's end:** stream-ring segments (each worker reserves a block and fills it),
     memo records (a worker-local memo shard that the CP publishes in chunk order), LRU touches (a log), and
     counters.
   - **Ordered effects:** GPU-write marks, image uploads, metadata decisions, buffer creation and joins. A worker
     that needs one of these inside its chunk either takes a short global lock (creation, joins: rare), or stops
     the chunk there and leaves the rest of it to the next ordered step. GPU-write marks are logged per chunk and
     applied in chunk order before the next chunk's reads are validated. A later chunk that read a range marked
     by an earlier one is redone (the same check as the existing certificates).
4. **Image layouts become a splice problem.** Each chunk records the first and last layout of every image it
   touches, assuming the layouts at its start. At splice time the recorder inserts the transitions from the
   previous chunk's final layouts. The recorder already batches barriers.
5. **Draw-run and dispatch-run continuations restart at each chunk boundary.** A continuation never crosses a
   chunk. That costs one starting draw per chunk, about 1-3 % more draws starting a run.

What stays serial on the CP: walking the packets (the sequencer already pre-parses them), cutting chunks,
ordering points, publishing memo shards and GPU-write logs, and anything a chunk stopped on.

**Expected.** With 3 commit workers on the existing threads, the 2,000-2,600 draws and dispatches of a wide-shot
frame (~21 ms of commit work) take ~7 ms of wall time each. Allow ~2-3 ms for splicing, ordering points and
redone chunks. The CP frame then drops from ~26 to ~12-14 ms, at 60 fps on the CP side. The substitution screen
also needs the GPU work (26.8 ms) cut further.

## Stages (each measured on its own, each with a verify mode, as Kyty's certificates are)

0. **Measure the runs** (diagnostics only, gated): the commands between ordering points and their distribution
   (chunks need runs of tens of draws), and how often a draw has a miss, an upload, a GPU-written binding or an
   image transition, in the menu and the wide shot. This decides N and the expected redo rate. Cost: a day.
1. **Worker-readable caches.** Seqlock counters and deferred reclamation for the buffer registry, binding memo,
   tracker signatures, image registry and texture memo. Verify mode: a worker resolves every binding of the
   prepared draws read-only and compares with the CP's result, with no speed change by itself. This is the
   foundation and the riskiest part (races), so it ships alone with verify runs.
2. **Hits on the workers.** A worker resolves memo hits (buffers and textures) and the CP checks one certificate per
   binding instead of doing the lookup. This is the first gain, probably 2-4 ms in the wide shot (hits are about
   half of the binding time). It is also P4b extended into the caches.
3. **Per-worker side effects.** Stream-ring segments, memo shards, touch logs, GPU-write logs: misses move to the
   workers too.
4. **Per-worker command fragments and layout splicing.** Descriptors, push constants, barriers and draws are
   encoded on the worker, and the recorder splices. After this the CP no longer touches a draw's bindings.
5. **Chunk scheduling.** Cut runs into chunks, run them on the workers, redo on conflict, and turn spinning
   draw-prep threads into commit workers.

Each stage is a Kyty patch-queue change with an on/off switch and a verify mode. Each is measured as a menu A/B
(no player needed) and in the wide shot with the player. Stages 1-2 take days each. Stages 3-5 are the bulk
(weeks), and stage 4 (layouts) has the most new logic.

## Stage 0 results: menu (hybrid-run257, `KYTY_RUN_STATS=1`)

`KYTY_RUN_STATS=1` (Kyty `drawPrep/runStats.h`, off by default, one branch per hook when off) prints a block
every 10 s on the GPU thread. Menu, steady 10-s window, 573 frames (the timers add ~1 µs per op):

- **Runs are long.** Hard ordering points per frame: `WaitRegMem` 177, `WriteData` 78, `Flip` 1. Between them,
  31 work ops per run on average. Share of draw and dispatch time by run length:

  | Run length | 1-15 | 16-63 | 64-255 | 256+ |
  |---|---|---|---|---|
  | between hard points | 12.5 % | 7.6 % | 8.1 % | **71.9 %** |
  | between soft points too | 21.7 % | 7.8 % | 46.6 % | 23.8 % |

  Soft points (310 partial flushes, 240 RELEASE_MEM, 179 cache writebacks a frame) are GPU-timeline barriers. A
  chunk can carry them as barriers in its fragment, so the hard points are the ones that matter: chunks of 16-64
  ops cover ~80 % of the time.
- **Draws (1,206 a frame, 9.2 µs each with timers): nearly every draw changes shared state.**
  - 95 % miss the binding memo (4.4 misses each).
  - 94 % make stream copies of CPU-written ranges (4.0 each). These are per-draw constants the game writes every
    frame.
  - 26 % synchronize a cache buffer, 5.7 % do a full image lookup, 4.6 % change an image layout.
  - Only 2.8 % of draws (0.4 % of draw time) are pure cache hits.
- **Dispatches (2,091 a frame, 1.85 µs each):** 76 % are pure hits (26 % of dispatch time). The other 24 % carry
  74 % of dispatch time: memo misses, stream copies (2.9 each), buffer syncs (5.5 each). 2.3 % write buffers.

**What this changes in the plan.**
- Stage 2 as written (hits on the workers) would gain almost nothing for draws, because draws have no hit-only
  path.
- The dominant side effect is the stream copy. It is also the easiest one to move:
  - it reserves ring space, records a memo that is only valid for the current tick, and queues a host copy that
    the recorder already performs (`KYTY_STREAM_COPY_DEFER`);
  - it leaves the tracker as it was (the pages stay CPU-dirty and unprotected).
- With a stream-ring segment per worker and a worker-side "is this range CPU-dirty" query (the tracker's
  lock-free mirror), a worker can take a draw's stream copies itself.

New order:
1. Worker-readable caches (stage 1, unchanged).
2. Per-worker stream copies and the memo misses they come from (formerly part of stage 3).
3. Hits (formerly stage 2).
4. Buffer syncs and the rest of stage 3.
5. Then stages 4-5.

The wide shot with the player decides the numbers.

## Stage 0 results: wide shot and substitution screen (hybrid-run259-user, 2026-12-07)

The player stayed on each scene and pressed F12 there (substitution screen: cap-20261207-114150, RunStats windows
11:41:57-11:42:17; wide shot: cap-20261207-114246, windows 11:42:57-11:43:07). One 10-s window of each:

| | Menu | Substitution | Wide shot |
|---|---|---|---|
| Frames in 10 s | 573 | 379 | 377 |
| Draw + dispatch time a frame (CP thread) | - | 18.8 ms (draws 13.4, dispatches 5.5) | 23.8 ms (draws 15.0, dispatches 8.8) |
| Draws a frame, time each | 1,206, 9.2 µs | 1,678, 8.0 µs | 2,028, 7.4 µs |
| Dispatches a frame, time each | 2,091, 1.9 µs | 3,299, 1.7 µs | 7,088, 1.2 µs |
| Hard points a frame (`WaitRegMem` + `WriteData`) | 177 + 78 | 296 + 248 | 184 + 115 |
| Time in runs of 256+ ops between hard points | 71.9 % | 61.8 % | 75.7 % |
| Time in runs of 16+ ops between hard points | 87.5 % | 81.6 % | 89.0 % |
| Draws with a memo miss / a stream copy | 95 % / 94 % | 95 % / 94 % (4.1 / 3.8 each) | 95 % / 93 % (3.8 / 3.5 each) |
| Draws with a buffer sync (share of draw time) | 26 % | 23 % (31 %) | 24 % (37 %) |
| Draws with an image lookup / layout change | 5.7 % / 4.6 % | 8.5 % / 6.8 % | 6.2 % / 4.4 % |
| Pure-hit draws (share of draw time) | 2.8 % (0.4 %) | 2.9 % (0.5 %) | 3.4 % (0.6 %) |
| Pure-hit dispatches (share of dispatch time) | 76 % (26 %) | 81 % (33 %) | 86 % (37.5 %) |
| Buffer syncs per syncing dispatch | 5.5 | 5.4 | 5.9 |

What it says:

- **The gameplay scenes look like the menu, only more so.** Runs are long: 82-89 % of the draw and dispatch
  time sits in runs of 16 or more ops between hard ordering points, most of it in runs of 256+. Chunks of 32-64 ops
  fit. The substitution screen has twice the hard points of the wide shot (545 a frame) and many runs of 4-7 ops
  (10 % of its time), probably one per player portrait. Those stay serial.
- **Almost every draw makes stream copies and misses the memo, in every scene.** So the stream copy on the
  workers (stage 2 of the new order) is still what opens draws to parallel commit. Hits alone (stage 3) would move
  only dispatches.
- **Pure-hit dispatches are a third of dispatch time:** 1.8 ms a frame on the substitution screen and 3.3 ms in
  the wide shot.
- **"Buffer sync" counts calls, not uploads.** `RunStats` notes it at the top of `BufferCache::SynchronizeBuffer`,
  before its early returns: shared buffers, `RelaxedNothingToUpload`, the written-sync skip and range-memo clean
  hits. The capture counters show what actually moved: 3.2 MB of buffer uploads a frame on the substitution screen
  and 4.9 MB in the wide shot, against ~6,300 sync calls a frame in the wide shot (the dispatches' 5.9 per
  syncing dispatch). Most calls end in those checks, and the checks only read tracker state. A worker can run them
  from stage 1's readable tracker. Only a real upload is an ordered effect that stops a chunk.
- **What each stage reaches (wide shot, lower bounds).** Draws with no buffer sync, image lookup, image upload or
  layout change hold at least 44 % of draw time (6.6 ms). Pure-hit dispatches hold 3.3 ms. Stages 1-3 therefore
  open about 10 ms of the 23.8 ms, and the substitution screen about 7.6 of 18.8 ms. With 3 workers that saves
  roughly 5-7 ms of CP time a frame, before chunking overhead. The read-only sync checks (above) push the reach up
  to most of the remaining dispatch time. The rest (real uploads, image lookups, layout changes) needs stage 4.

The order stands: (1) worker-readable caches, tracker included; (2) stream copies and their memo misses on the
workers; (3) hits plus the read-only buffer-sync checks; (4) real uploads, image lookups and layouts; then
fragments and scheduling.

**Side finding: the substitution screen re-uploads 88 MB of images a frame.** `ImageUploadBytes` runs at a steady
3.4 GB/s on that screen (2.2 GB/s through the tiler), against 0.64 GB/s in the wide shot. On the CP the uploads
are cheap (0.8 % of draws, 1.9 % of draw time). On the GPU, uploads, buffer copies and detiling cost ~1.7 ms of
the frame (gpuops, 6 frames). The host-side copy, `wait.ReadMemory` 65 ms per second, also costs. The obvious
question is whether these images really change every frame, or whether GPU-rendered targets are being taken for
CPU-dirty ones. That is a separate fix from parallel commit.

## Stage 1 (built, 2026-12-07): the binding memo and the tracker are readable from workers

What changed (Kyty, `cache/bindingProbe.h`, switch `KYTY_BINDING_PROBE`, off by default):

- **Tracker:** `MemoryTracker::ProbeDirty` reads a range's dirty bits from any thread as one consistent snapshot,
  together with the signature it describes. Tracker regions are never freed, so reading them was already safe.
  What was missing is consistency: a transition takes the region lock, advances the serial, changes the bits and
  republishes the mirrors before it unlocks. So the probe reads the mirrors between two equal signatures and only
  while no lock of the range is held (`TrackingSpinLock::IsLocked`).
- **Binding memo:** each slot has a sequence word in its two spare bytes, so the table stays at 64 bytes a slot.
  The CP's writes (`PublishBindingMemo`, plus the in-place epoch and clean updates) store every field atomically
  between an odd and an even sequence value. A reader never takes a half-written slot.
- **`BufferCache::ProbeReadBinding`** (any thread, changes nothing) answers what the CP's read binding would do
  now:
  - a cache-buffer hit (buffer, offset), a stream-copy hit of this tick, a stream-copy decision for a miss, or a
    miss the CP must resolve;
  - with a certificate: the tracker signature, the sync epoch, and the buffer-structure epoch or scheduler tick.
  The shared-buffer test (`IsShared`) was already lock-free.
- **Verify mode** (`KYTY_BINDING_PROBE=verify|exit`):
  - the draw-prep workers probe every plain read binding of the draws they prepare (`StagePlan::probes`);
  - the CP checks each certificate at the binding and compares the probe with its own lookup;
  - a disagreement while a guest write fault dirtied the range during the CP's own lookup counts as a race, as in
    the memo verify modes.
  Results are unchanged; nothing uses a probe yet. The buffer registry (`FindBuffer`) and deferred reclamation are
  not needed yet: a probe passes the buffer pointer along without reading it. They come with the stages that read
  buffers on workers.

Evidence:
- Unit test `--binding-epoch-memo-only` passes with probe predictions and agreements at every step (stream hit,
  racing stream hit, stream decision after an epoch and after a tick, cache-buffer hit, cross-epoch hit, misses
  after a GPU write, a write fault, a join and a hot page). It passes with the memo on, in its verify mode, with
  cross-epoch off, with the memo off, and with the hot tier live.
- Menu, hybrid-run261 (`KYTY_BINDING_PROBE=verify`, ~100 s): **49.5 million held probes agreed, 0 mismatches,
  0 races.** The first run (hybrid-run260, before the race rule) had 2 disagreements in ~30 million. Both were
  cache-buffer hits on small per-frame ranges that the CP turned into stream copies, which is the guest-fault race
  the rule now classifies.
- Gameplay, the player's run hybrid-run263-user (`KYTY_BINDING_PROBE=verify`, menu and ~70 s of the tutorial
  pitch): **86 million held probes agreed, 0 mismatches, 0 races.** In gameplay the workers answered 82-85 % of
  the CP's memo hits and 96-97 % of its stream copies. Stream decisions held 98-99 % of the time.
- Cost with the switch off (hybrid-run262 against hybrid-run257, menu, `KYTY_RUN_STATS=1`): draw commit 8.6-8.8 µs
  against 9.2-9.5 µs before, 1,205 draws a frame in both. No cost is visible (session noise).

What the workers could already answer, a steady menu window:

| | Share |
|---|---|
| CP memo hits answered by a probe whose certificate still held | 86-88 % |
| CP stream copies answered (a stream decision whose certificate held) | 97 % |
| Probes by kind: stream decision / stream hit / cache-buffer hit / miss / abstain | 49 % / 34 % / 17 % / 0.8 % / 0.2 % |
| Certificates still holding at the binding: stream decisions / cache-buffer hits / stream hits | 99.7 % / 88 % / 78 % |

Stream hits lose their certificate most often because the tick moves between preparation and commit (a
submission). That does not matter for stage 2: a worker making its own stream copy needs only the decision, which
holds 99.7 % of the time. Abstentions: 0.2 % (small ranges in shared buffers, a held region lock, a slot being
rewritten).

Next: stage 2, the stream copies on the workers. Per-worker stream-ring segments, a deferred host copy logged by
the worker, and the CP checking the decision's certificate (the tracker signature) instead of deciding. The
draw-prep workers then also need probes for dispatches, which they do not prepare plans for yet.

## Stage 2 (built, 2026-12-07): the stream copies on the workers

**First, a correction to the profiles.** The release build has no debug information, so a frame of a function
without its own public symbol gets the name of the function placed before it. In the CP sampler and the F12
captures, `PageManager::Impl::UpdateRegionWatchers<0,1,0>` between `ExecuteOp` and `DispatchDirect` is really the
dispatch handler, not page protection (it looked like 15-20 % of the CP). The wide-shot capture
cap-20261207-114246, read correctly: the CP is busy 99.6 % of the time; draws (`DrawPrep::Engine::Commit`) 49 % of
it, dispatches 29.5 %, the whole read-binding path (`ObtainReadBindingMemo`) 8.5 %. The substitution screen
(cap-20261207-114150): draws 53 %, dispatches 22.5 %, read bindings 7.5 %, the stream ring itself 0.2 %. So moving
the stream copies saves little CP time on its own. What it does is remove the side effect that 94 % of draws had.
`KYTY_DEBUG_LINES=ON` (below) builds a DLL whose samples are named correctly.

What changed (Kyty, `cache/workerStream.h`, switch `KYTY_WORKER_STREAM=1|verify`, off by default):

- **Worker ring:** a second stream ring (64 MiB, `KYTY_WORKER_STREAM_MB`) split into 16 segments, one per
  draw-prep thread. A worker that probes a read binding as a stream decision (stage 1) copies the bytes into its
  segment right away (`PlanProbes`): through `TryReadBackingDirect` into cached memory, then into the ring, with
  their XXH3-64 digest. The segment is written in order. The CP notes, per tick, the end of the last copy it saw,
  and releases the space once the GPU finished that tick. A copy older than one already seen is refused, and a
  full segment makes no copy.
- **Certificate at the binding** (the CP, `CheckWorkerCopy`):
  - the range's tracker signature is the probe's (no transition since);
  - the range is not in a shared buffer;
  - no ordering point passed since the copy started (`SyncEpoch::CurrentExceptDispatches`), or the guest bytes
    now have the copy's digest.
  A certified copy is bound and recorded in the binding memo for the tick, as the CP's own copies are. Otherwise
  the CP copies as before.
- **Why the digest:** in sequencer mode the parser publishes a draw (and a worker copies) before the CP has
  executed the packets before it. In about 30 % of the copies an ordering point (a wait on a label, a cache
  invalidation) passes before the binding. The copy could then miss a guest write ordered by that point, so the
  CP compares. In the menu the bytes were the same every time.
- **The ring is slow to read back.** It is GPU-visible memory. A first version compared the bytes against the ring
  with `memcmp` and the draw time went from 9 to 30 µs (CP sampler: 61 % in `memcmp`). The digest avoids reading
  it. `GuestBackingAlias` takes the address-space lock on every call, so the guest bytes are read through
  `TryReadBackingDirect` (a per-thread mapping record).

Evidence (menu, `KYTY_RUN_STATS=1` on and off runs, steady 10-s windows):

| | On (hybrid-run275, 277) | Off (hybrid-run276) |
|---|---|---|
| Draws with no shared-state side effect | 43-44 % | 2.8 % |
| Draws with a CP stream copy | 34 % (2.5 each) | 94 % (4.05 each) |
| Draw commit on the CP | 8.8-9.1 µs | 9.1-9.25 µs |
| Work ops a frame | 14.3-14.8 ms | 14.65-15.0 ms |
| Worker copies certified and bound | 99.7 % (30 % of them by digest) | - |

- Verify (hybrid-run278, `KYTY_WORKER_STREAM=verify`): ~3 million certified copies per 10 s, **0 whose guest bytes
  changed**, and the CP made a stream copy of every one too. The earlier verify run hybrid-run265 (before the
  digest rule) also had 0 differences in 4.3 million.
- No segment filled and no read failed (~150 MB of copies per 10 s).
- Speed: within run-to-run noise, perhaps 2-3 % less draw commit. As expected from the corrected profile.
- Unit tests: `--worker-stream-ring-only` (positions, alignment, wrap, a full segment, release after the GPU tick,
  out-of-order refusal, read failure, a second thread's segment) and `--binding-epoch-memo-only` with
  `KYTY_WORKER_STREAM=1` / `verify` (bound, recorded for the tick, kept over a dispatch's epoch advance,
  certified by digest after an ordering point, refused after one when the bytes changed, refused when older than
  a seen copy, refused after a GPU write).

What is left of the draws' stream copies (34 % of draws) comes from draws without a worker plan (serial
preparation) or bindings without a probe. Dispatches still make their own copies (no worker plans).

Next, in the plan's order: stage 3 (hits plus the read-only buffer-sync checks on the workers). Like this stage,
it mostly moves work and makes draws free of side effects. The frame-rate gain comes with stages 4-5 (fragments
and chunked commit), when the CP stops doing the per-draw work at all.

## Stage 3, first part (built, 2026-12-07): the CP binds the workers' memo hits

What changed (Kyty, switch `KYTY_WORKER_HITS=1|verify`, off by default; `cache/bindingProbe.h`):

- A worker's probe that found a memo hit (a cache buffer, or this tick's stream copy) is armed for its binding.
  The CP checks the probe's certificate (`BufferCache::CheckProbeHit`) and binds the probe's answer without its own
  memo lookup. The certificate is the one stage 1's verify called "held":
  - same range, no memo verify mode on;
  - the range's tracker signature is the probe's;
  - cache buffer: the buffer-structure epoch is unchanged (no buffer created, joined or deleted). The sync epoch is
    unchanged too, or the probe was "cross": no page of the range was CPU-dirty, so with
    `KYTY_BINDING_MEMO_CROSS_EPOCH` the same signature means the same bytes in the buffer, in any epoch;
  - stream copy: the same sync epoch and the same scheduler tick (the ring space is kept until that tick's GPU work
    ends).
  A refused probe goes to the CP's normal lookup. `verify` checks the certificate, does the lookup anyway and
  compares the two bindings.
- First verify runs showed 13 % of the probes refused for "epoch": a same-epoch cache-buffer hit with an ordering
  point before its binding. Such a hit is as valid as a cross-epoch one when no page was CPU-dirty, so the probe now
  marks it cross. Cache-buffer epoch refusals went from ~350,000 to ~3,500 per 10 s.

Evidence (menu, `KYTY_WORKER_STREAM=1`, steady 10-s windows):

- Verify (hybrid-run285, `KYTY_WORKER_HITS=verify`): ~3.1 million hits certified and compared per 10 s, **0
  mismatches**, 0 races (an earlier run, hybrid-run284, before the cross rule: 1 race, 0 mismatches).
- On (hybrid-run286): ~3.5 million armed hits per 10 s, 3.06 million bound (1.09 million cache buffer, 1.97
  million stream copy). Refused: ~340,000 stream copies across an ordering point (the CP's lookup cannot reuse
  those either), ~90,000 of an earlier tick, ~2,500 for a signature change, ~3,500 cache buffers.
- Speed, A/B/A/B (hybrid-run286 on, 287 off, 288 on, 289 off): draw commit 9.2-9.35 / 8.8-8.9 / 8.6-9.3 /
  9.1-9.3 µs. **No measurable change**: the run-to-run spread (±0.3 µs a draw) is larger than what a hit saves.
  That is expected: a memo lookup is tens of nanoseconds (hash, slot, signature), and the CP still reads the
  signature to check the certificate. Its value is that these bindings no longer touch the memo on the CP. The
  costs are the buffer syncs and stream copies (~71 % of draw time in the menu).
- Unit tests (`--binding-epoch-memo-only`, section "worker hits", in on and verify modes, with and without
  cross-epoch memo hits and the worker stream): a hit bound, across an ordering point (bound when cross, refused
  without cross-epoch hits), after a write fault (signature), after a join (the grown buffer), a stream hit bound,
  refused after an ordering point and after a new tick, no mismatch.

Next: probes and worker stream copies for dispatches (they have no worker plans yet, and are 30 % of the CP in the
wide shot), then the read-only buffer-sync checks on the workers.

## Stages 4-5: the concrete plan (2026-12-08)

Where the CP stands after the stage 3 fixes (player capture cap-20261208-010442, wide shot): CP ~27 ms a frame,
GPU starved ~16 ms. Its profile is flat: the top self entries are 2-6 % each (texture memo runs, descriptor
build, image byte ownership, buffer write marks), so no local fix gives a step. The step is to run the commit
itself on more threads. Stages 1-3 made a draw's bindings answerable off the CP. What still ties the commit to
one thread is shared emission state, not the caches:

| Emission state | Where | What a worker-run commit needs |
|---|---|---|
| The packet ring (`CommandStream::Ring`, SPSC) | `CommandRecorder` | its own packet buffer, spliced in order |
| Barrier batcher, rendering instance, push-constant / push-descriptor / dynamic-state shadows | `CommandBuffer` (render.h) | a per-fragment copy that starts empty (first draw rebinds) |
| Scratch (`m_graphics_bindings`, `m_descriptor_*`, draw-run and dispatch-run records) | `RenderExecutor` | an executor per worker; continuations end at a chunk edge |
| Image layouts (`Image::Transit`) | texture cache | a per-chunk log; the CP applies logs in chunk order and emits the transitions |
| Descriptor sets beyond push limits (`DescriptorHeap::Commit`) | descriptor heap | a heap block per worker |

The pieces, each with a switch, a verify mode and a measurement:

- **4a. Fragments** (infrastructure, no speed change). `CommandStream::Fragment`: a packet buffer in the ring's
  format, filled by an `Encoder` that targets it instead of the ring, from any thread. The CP splices it with one
  `Op::Fragment` packet (pointer, size, packet count, digest); the recorder replays its packets in place and
  returns the buffer to a pool. Verify: the fragment's own sequence numbers and per-packet hashes, and its digest
  checked against the one the splice packet carries. Switch `KYTY_CP_FRAGMENTS=1`: the CP encodes each draw's
  and dispatch's emission tail (after the safe point) into a fragment and splices it, so the whole path runs in
  the game with nothing else changed. Unit tests in `CpRecorderTests`. Proof: verify runs clean; the per-draw
  cost of the extra packet within noise.
- **4b. Emission state per fragment.** The `CommandBuffer` state above split into an `EmitState` the fragment
  owns. A fragment begins outside rendering with empty shadows. At the splice the recorder drops an
  `EndRendering` + `BeginRendering` pair when the next fragment begins the same instance (same attachments,
  load-op LOAD), so chunk edges do not cost the GPU a render-pass break. Verify: CP-side fragments per N ops
  (N = 32) against the normal stream, same native commands apart from the rebinds. (Measured in "Stage 4b"
  below: the render-pass break costs nothing measurable; the pending barrier batch and the dispatch-overlap
  chain must be carried across the edge instead of flushed.)
- **4c. Layout logs.** A worker's commit records, per image it binds or targets, the layout it assumed at the
  chunk start and the one it leaves. The CP applies the logs in chunk order: when an image's real layout differs
  from the assumed one, it emits the transition into the ring before splicing that fragment. A chunk whose
  assumption cannot be met by a transition (an upload, a metadata decision) is redone serially. (Built as a
  log with a verify mode; the measurement in "Stage 4c" below makes the transitions-before-the-fragment part
  unnecessary: a worker stops at the first image-state change, and the CP only checks the logged assumptions.)
- **5a. Commit workers for pure ops.** A `RenderExecutor` per draw-prep thread, committing a chunk of
  consecutive draws and dispatches that need no ordered effect: probes certified (stage 3), worker stream copies
  (stage 2), texture memo hits, no upload, no buffer creation or join, no GPU-write mark (or a logged one, 5b).
  The worker stops its chunk at the first op that needs an ordered effect; the CP commits that op and the rest of
  the run itself. The draw-prep threads already spin waiting for work; they become the commit workers (no new
  threads).
- **5b. Logged side effects.** GPU-write marks, LRU touches and memo records as per-chunk logs applied in chunk
  order. A later chunk that read a range an earlier chunk marked is redone (the same check as the certificates).

Expected (wide shot): stage 0 put at least 44 % of draw time (6.6 ms) and 3.3 ms of pure-hit dispatches in ops
with no ordered effect; 5a with 3 workers takes ~2/3 of that off the CP, ~6 ms a frame, before chunk overhead.
5b raises the reachable share. 4a-4c alone change nothing measurable; they are the base.

## Stage 4a (built, 2026-12-08): fragments

What changed (Kyty, switch `KYTY_CP_FRAGMENTS=1`, off by default):

- `CommandStream::Fragment` (commandStream.h): a growing packet buffer in the ring's format. An `Encoder` built
  without a ring writes into the fragment it is `Retarget`ed to, from any thread; its verify sequence and digest
  restart in every fragment. `Encoder::fragment()` splices a filled fragment into a ring with one `Op::Fragment`
  packet (pointer, bytes, packets, digest, release callback). `Replay` walks the fragment's packets in place
  (only commands and host copies; no Begin, Submit, drain marker or nested fragment), checks their sequence and
  digest against the splice packet (a new mismatch kind, "fragment digest"), then calls the release callback.
- `CommandRecorder` keeps a pool of fragments (a scope opens only with fewer than 1,024 in flight; the recorder
  thread returns them after replay) and a fragment encoder for the CP. `CommandBuffer::FragmentScope` points the
  sinks at it. A Begin, Submit or drain inside a scope first splices what the scope encoded so far and continues
  in a new fragment, so the ring order is the encoding order. A deferred stream copy (`hostCopy`) is refused
  inside a scope (the caller copies at once), because its ring position is only known at the splice.
- With the switch on, the emission tail of every draw (from `EmissionSink`) and every direct and indirect
  dispatch (from `BeginEmission`) goes through a fragment. Nothing else changes: this proves the path in the
  game before workers fill fragments.

Evidence:
- Unit tests (`cp_recorder_tests`): random commands encoded into fragments (filled on the same thread and on
  another one, most of them growing) and spliced between packets encoded directly replay in splice order with
  their arguments; every fragment is released once; verify finds a corrupted argument inside a fragment (argument
  and fragment digest) without touching the outer sequence and digest; a reused fragment verifies again.
- Menu, hybrid-run303 (`KYTY_CP_FRAGMENTS=1 KYTY_CP_RECORDER_VERIFY=1`): ~950,000 fragments per 10 s (5.9 packets,
  ~1.4 KB each), **0 verify mismatches**, 0 interrupted, 0 refused; the pool settles at 88 fragments.
- Cost, menu A/B/A/B (`KYTY_RUN_STATS=1`, steady 10-s windows, ~590 frames each): work ops a frame 14.30-14.79 /
  13.87-14.32 / 14.12-14.34 / 14.09-14.36 ms (hybrid-run304 on, 305 off, 306 on, 307 off). At most ~0.1-0.2 ms a
  frame for ~1,640 fragments, under 0.1 µs each, inside the run-to-run spread.

Next: 4b (emission state per fragment), so that a fragment can be filled without the CP's `CommandBuffer`
state.

## Stage 4b (built, 2026-12-08): chunk edges

What changed (Kyty, `KYTY_CP_FRAGMENT_OPS=<N>` with `KYTY_CP_FRAGMENTS=1`, off by default):

- The CP cuts its ops into chunks, the units a commit worker will take in stage 5. A chunk is one fragment: it
  opens at the first draw, dispatch or soft op (end-of-pipe, release-mem, event-write, reference clock, LOD
  stats) and closes after N draws and dispatches, at any hard op (everything else: `WaitRegMem`, `WriteData`,
  flips, DMA, ...), when the CP starves, and when `ResolveSubmission` returns (an open chunk must not hold back
  work a wait depends on). Only in the threaded front (`FrontMode::Thread`). `CommandProcessor::ChunkBeforeOp`,
  `ChunkAfterOp`, `CloseChunk` (graphicsRun.cpp); a draw's or dispatch's own fragment scope does nothing inside an open chunk.
- A deferred stream copy inside a fragment no longer refuses: the open fragment is spliced first, then the copy
  goes into the ring at a known position (`CommandSink::HostCopyAfterFragment`).
- At both ends of a chunk, `RenderExecutor::FragmentEdge` puts the emission state into the **edge state**, the
  state a worker can assume without knowing what came before: batched dispatches flushed, rendering ended, bound
  state and dynamic-state shadows forgotten, draw and dispatch runs ended. The **pending barrier batch and the
  dispatch-overlap chain are carried** across the edge, not reset (below). `KYTY_CP_FRAGMENT_EDGE=<mask>`
  (diagnostic) picks the parts: 1 batched dispatches, 2 rendering, 4 pending barriers, 8 shadows, 16 runs,
  32 overlap chain; default 27.

Attribution (menu, N = 32, `KYTY_GPU_TIMING=1`, GPU busy median over the second half of each run, ~2,500
frames): a full edge (flush everything) cost the GPU ~1 ms a frame; ending rendering and forgetting shadows cost
nothing measurable. The cost was the barrier flush (barriers recorded before the work they could otherwise sink
past, plus the render-pass break that comes with them) and the closed overlap chain (dependent dispatches
serialized).

| Run | Edge parts left out | GPU busy median | p95 |
|---|---|---|---|
| hybrid-run310 / 312 | fragments off | 10.40 / 10.40 ms | 13.0 / 14.8 ms |
| hybrid-run309 / 311 | none (full edge) | 11.40 / 11.18 ms | 14.9 / 16.1 ms |
| hybrid-run315 | rendering end | 11.27 ms | 16.1 ms |
| hybrid-run316 | runs and overlap chain | 11.24 ms | 15.3 ms |
| hybrid-run317 | shadows | 11.11 ms | 13.8 ms |
| hybrid-run318 | barrier flush | 10.75 ms | 15.0 ms |
| hybrid-run319 | barrier flush, runs and overlap chain | 10.40 ms | 15.1 ms |
| hybrid-run320 | all (empty edge) | 10.40 ms | 15.6 ms |

Edge counts: ~610 a frame at N = 32, ~450 of them at hard points (each frame has ~183 `WaitRegMem` and ~78
`WriteData`); N = 8 doubled the full edge's GPU cost (hybrid-run314, 12.27 ms), N = 65536 (hard points only)
cost +0.4 ms (hybrid-run313).

Evidence with the carried state (default mask 27):
- Verify, hybrid-run321 (`KYTY_CP_RECORDER_VERIFY=1`): ~1,016,000 fragments per 10 s, ~343,000 chunk edges,
  **0 recorder mismatches**, 0 refused. 84 % of the edges carry pending barriers, 20 % an open overlap chain.
- A/B/A/B (hybrid-run322 on, 323 off, 324 on, 325 off; `KYTY_GPU_TIMING=1 KYTY_RUN_STATS=1`): GPU busy median
  10.39 / 10.31 / 10.40 / 10.33 ms; CP work ops a frame (10-s windows) 14.63-15.18 / 14.36-14.98 / 14.25-14.72 /
  14.35-14.92 ms. No cost outside the spread.

What this means for stage 5: the pending barrier batch is non-empty at almost every edge, so it is part of the
edge state handed from chunk k to chunk k+1, not something to flush. A worker commits chunk k+1 with an empty
batch of its own and leaves its first flush point open; the CP, splicing in order, knows chunk k's leftover batch
and merges it into that first flush (or records it before the fragment when the fragment's first command needs
it). The overlap chain is handed over the same way (a flag and the LDS bit). Rendering and the shadows need no
handover.

Next: 4c (layout logs).

## Stage 4c (built, 2026-12-08): image-state logs

Image state in Kyty is a `VulkanImageState` (stage, access, layout, guest flag) per image, or per level and layer
once part of an image was transitioned. It changes in two places only: `Image::GetBarriers` (every transition,
uploads and helper passes included) and `Image::AdoptState`; a new image starts in its own state. A transition
that is a no-op (`TransitIsNoOp`, Transit's skip) changes nothing.

What changed (Kyty, `KYTY_CP_IMAGE_LOG=1|verify`, with chunks on; off by default):

- `ImageLog` (image/imageLog.h): the log of one CP chunk. For every image the chunk transitions or relies on (a
  skipped no-op transition), the state at the first touch (what a worker committing the chunk would have to
  assume) and the state it leaves (what the CP would apply in chunk order). `GetBarriers`, the skip and
  `AdoptState` report to the CP thread's current log (thread-local; one load when off); `~Image` drops its
  entry. The CP opens the log with each chunk, after the opening edge, and closes it after the closing edge (the
  batched dispatches that edge flushes belong to the chunk).
- Verify: at every touch and at the chunk's end, the image's real state must be the one the log last recorded,
  so no change escaped the log, on this thread or another.
- Every 10 s an "ImageLog" line: chunks, the share that change image state, images and changes a chunk, and the
  share of draws and dispatches that come before their chunk's first change.

Evidence, menu verify run hybrid-run326 (N = 32, steady 10-s windows):
- ~170,000 chunks per 10 s, ~8.7 million checks, **0 unlogged changes** (at a touch or at the end), 0 images
  destroyed inside a chunk.
- **83 % of chunks change no image state**; a chunk relies on ~12.8 images and changes ~0.34.
- **92 % of draws and dispatches come before their chunk's first image-state change.** (A dispatch batch's
  transitions are recorded at its flush, so this slightly overstates; still the bulk.)
- Cost with the switch off (the hooks stay compiled in): hybrid-run327 / 328, everything off, CP work ops a frame
  14.62-14.94 / 14.46-14.77 ms and GPU busy 10.45 / 10.41 ms, against 14.36-14.98 / 14.35-14.92 ms and
  10.31 / 10.33 ms in the off runs of 4b (hybrid-run323 / 325): inside the spread.

What this means for stage 5: transitions inside a worker chunk are rare enough that a worker treats the first
image-state change as an ordered effect, like an upload: its chunk stops before that op, and the CP commits that
op and the rest itself. A worker chunk then holds only assumptions; at the splice, in chunk order, the CP compares
the ~13 assumed states with the real ones (`ImageLog::Snapshot`) and redoes the chunk serially on a difference.
Emitting transitions ahead of a fragment (the original 4c plan) would add at most the ~8 % of work after a first
change and is left out. Open point: code that reads image state without a transition (descriptor and
texture-heap layouts, draw-run marks, `descriptors.cpp`, `textureHeap.cpp`, `renderDraw.cpp`) is not logged.
Where it follows a transition of the same draw the assumption covers it; where it does not (a bindless heap
entry), 5a has to log it too or check it against the CP's own commit in its verify mode.

Next: 5a (commit workers for pure ops).

## Stage 5a, first slice (built, 2026-12-08): dispatch binding plans

Where dispatch time goes (menu, `KYTY_CP_GAP_STATS`, ~4,000 dispatch ops a frame: ~2,600 batched or grouped,
the rest through the full path): `disp.rebind` (buffer resolution) 1.4 ms a frame, `disp.other` (batching,
grouping, the rest of the handler) 1.35 ms, `disp.emit` 0.45, `disp.bind` (prepare bindings) 0.4, program 0.2.
The player's wide-shot capture (cap-20261208-010442): dispatches ~9.6 ms a frame of a 27-ms CP frame, of it
`disp.other` 3.8, `disp.rebind` 2.9, `disp.program` 1.1, `disp.emit` 1.0, `disp.bind` 0.8.

What changed (Kyty, `KYTY_DRAW_PREP_DISPATCH_PLAN=1`, off by default; needs `KYTY_DRAW_PREP_DISPATCH` and
`KYTY_DRAW_PREP_BINDINGS`, both on in the preset): the worker that prepares a dispatch's program also plans its
compute stage's bindings (`ComputeDispatchBindingPlan`, `plan.vertex`): V# ranges and their probes, user data,
samplers, texture hashes, the same `PlanStage` the draws use. `DispatchDirect` and `DispatchIndirect` activate
the plan when `ValidateDispatch` accepts the preparation and pass it to `PrepareBindings`, so every existing
certificate and verify mode applies to dispatches, and stages 1-3 (probes, worker stream copies, worker hits)
reach dispatch bindings. A "DispatchPlan" line every 10 s: dispatches committed from the window, with a plan,
used, and the plan-item verify totals.

Evidence (menu):
- Verify, hybrid-run331 (`KYTY_DRAW_PREP_BINDINGS_VERIFY=1 KYTY_BINDING_PROBE=verify`): ~1.08 million window
  dispatches per 10 s, **99.9 % with a plan, all used**; ~41 million plan-item checks per 10 s (draws and
  dispatches), **0 mismatches**; probes ~7.1 million per 10 s (6.5 million draws only, hybrid-run261), **0
  mismatches, 0 races**.
- A/B/C/A/B/C (hybrid-run332-337, A = worker stream + hits, B = A + dispatch plans, C = all off):
  `disp.bind` 0.37-0.41 / **0.29-0.31** / 0.39-0.41 ms a frame; `disp.rebind` 1.28-1.44 in all three;
  dispatches a frame 3.54-3.92 / 3.65-3.88 / 3.69-3.86 ms. The plan takes ~0.1 ms of preparation off the CP;
  buffer resolution does not move, as stage 3 found for draws.
- Why `disp.rebind` does not move (CP sampler, hybrid-run339, B): `RebindBuffers` is 42 % of `DispatchDirect`.
  Inside it, a third is the side effects of **written** buffers: the GPU-write mark (`NoteBufferContentWrite`,
  15 %, its largest leaf), `PreserveImagesForGpuWrite`, image lookups and `Image::DisownBytes`,
  `InvalidateMemoryFromGPU`, `IsGpuOwned`, `ResolveWrittenRanges`; buffer syncs another ~10 %; memo lookups,
  the part probes answer, are small. Nearly every dispatch writes a buffer.

What this means for the next slice: a worker can only take a dispatch off the CP once its written-buffer effects
are logged and applied in order (5b's GPU-write logs), so 5b moves ahead of worker-encoded dispatch fragments.
The write marks are also the largest single CP cost a dispatch has, so the log has to be cheaper to apply than
the marks are to make today (batched per chunk, one tracker transition per range instead of one per binding).

## Stage 5b, first slice (built, 2026-12-08): the GPU-write log

Measured first (menu, diagnostics build `work/kyty-build-diag`, hybrid-run341,
`KYTY_BUFFER_LOOKUP_STATS=keys`, which now also counts written ranges per recording):
- Writable storage bindings ~67,000 a second, about 0.6 ms of CP time a frame (diagnostics build): formatted
  writable bindings 48,000/s at 0.33 µs (the written-epoch memo never takes them), written-epoch hits 10,600/s at
  0.41 µs, full written path 3,400/s at 1.05 µs, narrowed (write-range proof) 4,700/s at 1.5 µs; image
  invalidation 50 ns a binding (almost always the no-image skip); write-range resolution another 0.1 ms.
- Their written ranges: ~96 a recording; 39 % repeat a range the same recording already wrote, 1 % first-in-tick
  ranges the previous recording had.
- For comparison, the largest binding cost is not on the written side: read misses copied into the stream ring
  (258,000/s at 0.48 µs, ~2 ms a frame in that build), which is stage 2's ground.

What changed (Kyty, `KYTY_GPU_WRITE_LOG=1` or `verify`, off by default): `WriteTickLog` (`writeTickMap.h`) in
front of the buffer cache's write-tick map. Every GPU-write mark (`NoteBufferContentWrite`, all callers) notes its
range with the recording's tick; the log keeps the tick's distinct ranges in a vector (a 1,024-slot table drops
exact repeats) and assigns them to the `std::map` once: at the first read (side readbacks, shared buffers, eager
publication: `MaxTick`), at a prune, or when the tick changes. Within one tick the order of the notes cannot matter
(they all assign the same tick, and ticks only grow), so every read sees the map eager assignment would have made.
`verify` keeps an eagerly assigned map beside it and compares every read. This is the structure a commit worker
hands the CP for its chunk: ranges noted off the CP and applied in chunk order. A "GpuWriteLog 10s" line: marks,
repeats dropped, ranges assigned, batches, map size, verify checks and mismatches.

Evidence:
- `memory_tracker_tests`: `TestWriteTickLogModel` (40,000 random notes, ticks, prunes and reads, both modes)
  against an eagerly assigned map: same answers, same entries.
- Verify, hybrid-run342 (menu): ~104,000 marks a second (every source, not only storage bindings), **9 %** exact
  repeats in their recording (the 39 % above is storage bindings alone), ~100 ranges a batch, map 290-434 entries;
  ~2,600 read checks per 10 s, **0 mismatches**.
- A/B/A/B (hybrid-run343-346, menu, `KYTY_CP_GAP_STATS=1`, log on / off): `disp.rebind` 1.30-1.37 / 1.36-1.41 ms
  a frame, about 0.04 ms less with the log; CP wall 16.74-16.94 / 16.92-17.08 ms. A small gain, as expected from
  9 % repeats: the batching itself saves little, because the folded ranges still take one map update each.

**Replaced 2026-12-23 (Kyty 0040), now on in `hybrid-env.cmd`:** the log no longer feeds the `std::map`. Ticks only
grow, so a byte's last writer is the highest tick noted over it, whatever the order of the notes: the ranges go to a
256-entry buffer that is merged into one sorted array (`RangeMaxMap`, `rangeMaxMap.h`, shared with the dispatch
groups), and a read or a prune needs no batch to be assigned first. Port notes 2026-12-23.

What this leaves for 5b's next slice: the log is the hand-off, but a worker that commits a written binding still
needs the binding's buffer and a certificate that its synchronization would do nothing. The written-epoch memo
holds exactly that (signature, structure epoch, removal stamp; `ObtainWrittenEpoch`), but only the CP reads it
today. Next: a sequence word per written-epoch slot (as the binding memo got in stage 1), a worker probe of written
bindings, and a verify mode comparing it with the CP's decision. Narrowed bindings are keyed by their write ranges,
which only the CP resolves today (`ResolveWrittenRanges`), so the probe covers whole written bindings first.

## Stage 5b, second slice (built, 2026-12-08): workers probe written bindings

What changed (Kyty, `KYTY_WRITTEN_PROBE=verify` or `exit`, off by default; needs the written-epoch memo,
`ASTROHYBRID_COMMIT_EPOCH_FASTPATH`, on in `hybrid-env.cmd`):
- Each written-epoch memo slot has a sequence word. `RecordWrittenEpoch` writes the slot as a seqlock (odd from the
  invalidation to the end, every field stored atomically) and now also keeps the binding itself (buffer pointer and
  offset), so a reader needs neither the slot vector nor the CP. Always on; a few thousand records a second, two
  extra plain stores each.
- `BufferCache::ProbeWrittenBinding` (any thread, changes nothing): `ObtainWrittenEpoch`'s inputs in its order
  (structure epoch, removal stamp, a consistent tracker snapshot with its signature, then the slot through its
  sequence word). A record whose certificate holds is a `WrittenHit` carrying the certificate (signature, structure
  epoch, removal stamp, the key's caller buffer id) and the binding; otherwise `WrittenMiss`, or `Abstain` (a slot
  being rewritten, a tracker lock).
- The draw-prep workers probe every whole writable binding (not formatted, no raw image sync) of the draws and
  dispatches they plan (`PlanProbes`; dispatches need `KYTY_DRAW_PREP_DISPATCH_PLAN=1`). `RebindBuffers` arms each
  written probe; `ObtainWrittenEpoch` takes it, checks the certificate before its own lookup and, after it, compares
  the binding it obtained (memo hit or full path) with the probe's. A binding the CP narrows (write-range proof) is
  counted apart: the probe asked about the whole binding. "WrittenProbe 10s" line.

Evidence, hybrid-run347 (menu, 60 s, `KYTY_WRITTEN_PROBE=verify KYTY_DRAW_PREP_DISPATCH_PLAN=1`), steady 10 s
blocks:
- ~19,500 written probes a second, about 78 % of the CP's written-epoch lookups (~25,000/s; the rest come from
  draws and dispatches without a plan). Of the probes: 14 % narrowed at commit, 16 % probe misses, under 0.1 %
  abstained, **69 % hits**.
- Every hit's certificate still held at the binding (after the first block, which had 7,157 structure refusals
  while buffers were still being created at load), and **every held probe agreed** with the CP's binding:
  ~135,000 per block, **0 mismatches, 0 races**, in all six blocks.
- About 9 % of the held probes were answered by a record the CP's own lookup no longer found (another key took the
  slot in the 4,096-slot table between the probe and the binding); the CP's full path then gave the same binding.
  So a worker probe already covers slightly more than the CP's own memo does.
- Probe misses the CP's lookup then hit (a record made by an earlier draw after the probe): ~3,700 per block,
  2 % of the probes.

What this leaves for 5b: a worker now knows, with a certificate the CP can check in a few loads, which buffer a whole
written binding gets and that its synchronization would do nothing. That is what a worker needs to commit a
dispatch's written bindings itself; their side effects (content version, write marks, known fills, image
invalidation) then go through the GPU-write log of the first slice. Not done yet: binding certified written
probes on the CP without its lookup (as stage 3 does for reads; little gain on its own, the lookup is ~0.4 µs),
narrowed bindings (the write-range proof would have to run on the worker), and the commit of written bindings on
the workers.

## Stage 5b, third slice (built, 2026-12-09): the CP binds workers' written answers; formatted written bindings

What changed (Kyty):
- `KYTY_WRITTEN_PROBE=1` (on; `verify` and `exit` as before): a written probe whose certificate holds at the
  binding answers it; the CP applies the memo hit's effects (`ApplyWrittenEpochHit` with the probe's buffer and
  offset) without its lookup. Refused while the memo's own verify mode is on.
- `KYTY_WRITTEN_EPOCH_TEXEL=1` (off by default): formatted (texel) writable bindings go through the written-epoch
  memo and the written probes too. Written, the texel flag changes nothing in `ObtainBufferNow` or
  `SynchronizeBuffer` (the image synchronization is for texel reads; the flag only names an upload in the hang
  trace), so the same record answers both.
- **Memo key fix (always on):** a written-epoch record's key included the caller's buffer id, and a range is bound
  with no id from some paths and with `FindBuffers`' id from others. The hash leaves the caller out, so the two
  keys took turns in one slot and each missed. A hit now also accepts the record's own buffer as the caller's id
  (`ObtainBufferNow` then binds that buffer directly, as the record did); the probe carries the record's id for
  the same rule.
- `KYTY_WRITTEN_EPOCH_BITS` (default 12): the table size, 2^bits slots.
- A "WorkerRebind" line every 10 s with any worker probe on: per draw and dispatch stage, the buffer bindings the
  workers answered (bound without a CP lookup), null and reused ones, the CP's remaining lookups by kind (read,
  texel read, written, texel written, narrowed), and the stages that needed no CP lookup at all: what a commit
  worker could take whole.
- Unit test `shader_recompiler_compute_tests --written-probe-only` (on and verify): a probe made on another thread
  finds the record; a formatted writable binding and a binding naming the record's own buffer take the record; an
  armed probe is bound (on) or agrees (verify); a CPU write gets the stale probe refused and the range recorded
  again.

Evidence (menu, all with `KYTY_WORKER_STREAM=1 KYTY_WORKER_HITS=1 KYTY_DRAW_PREP_DISPATCH_PLAN=1`):
- Verify with the memo's own verify mode (`ASTROHYBRID_COMMIT_EPOCH_FASTPATH=verify`, texel on): hybrid-run353
  (old key) and hybrid-run359 (key fix): ~270,000-300,000 memo hits per 10 s checked against the full path,
  **0 mismatches**; written probes ~340,000-360,000 held per 10 s, **0 mismatches, 0 races**.
- What blocks dispatches (hybrid-run348, before the texel switch): **0 %** of dispatch stages had every binding
  answered by a worker. Of ~2.98 million dispatch bindings per 10 s, 53 % are formatted: texel reads ~980,000 and
  texel writes ~590,000, which no memo or probe took. Draw stages: ~38 % needed no CP lookup.
- Texel on, before the key fix (hybrid-run354/356): workers answer ~740,000-770,000 dispatch bindings per 10 s
  (twice as many), but memo acceptance fell from 86 % to 58 % ("other key" misses 30,000 -> 270,000 per 10 s);
  32,768 slots did not help (hybrid-run358, 62 %): not capacity, the caller-id alternation above.
- Key fix (hybrid-run360 / 361, texel on): acceptance 75 % with 4,096 slots, **81 %** with 32,768; probes bound
  ~386,000 / ~450,000 per 10 s, caller refusals 0. What still misses: ~139,000 per 10 s are records made after the
  probe (an earlier dispatch wrote the range first), the rest ranges that move from frame to frame.
- Speed: none measurable. Written probe on/off (hybrid-run349-352): `disp.rebind` 0.43-0.47 / 0.48-0.51 µs a
  dispatch, inside the spread. The whole set (probe on, texel, 15 bits) against probe off (hybrid-run362-365):
  `disp.rebind` 1.435 / 1.429 / 1.453 / 1.422 ms a frame. As stage 3 found for reads, the lookup is not the cost;
  the written binding's side effects and the formatted reads are.

What this leaves: dispatch stages with no CP lookup are still ~1 %. The blocker now is formatted **reads** (~900,000
per 10 s, `SynchronizeBufferFromImage`: an image lookup under the texture-cache lock and the alias-bytes move), then
plain read misses the workers did not copy (~480,000). A texel read of a range no image overlaps is a plain read; the
next slice is a certificate for "no image in this range" (a texture-cache registry generation, as the buffer
structure epoch is for buffers) so those reads take the binding memo, the probes and the worker copies. Only then can
5a's commit workers take whole dispatches, and only that moves the CP time.

## Stage 5b, fourth slice (built, 2026-12-09): texel reads through the read memo; the worker ring per worker

What changed (Kyty):
- `KYTY_TEXEL_READ_MEMO` (`1` on, `verify`, `exit`; **on in `hybrid-env.cmd`**): a texel read (formatted, or raw
  with the raw image sync setting) differs from a plain read only in `SynchronizeBufferFromImage`: download a
  GPU-written image that aliases the range and move alias bytes. Every tracker step is the same. When no image is
  registered on the range's 1 MiB image pages, that step finds nothing. That is `TextureCache::NoImagesOnPages`:
  lock-free and exact, the same page counts `KYTY_GPU_WRITE_IMAGE_SKIP` (default on) relies on. So such a read
  goes through the binding memo (`ObtainReadBinding`) like a plain read. No new generation counter was needed: the
  page counts already are the "no image here" certificate, and the CP checks them again at the binding.
  `verify`: the claim is checked under the texture-cache lock (`FindImageFromRange` finds none,
  `MayOverlapImages` is false), and the read takes the full path. A "TexelReadMemo" line comes every 10 s.
- The draw-prep workers probe texel reads too (`ProbeTexelReadBinding`, which abstains with `Why::Image` when an
  image is on the pages), so worker copies and memo hits serve them.
- **Worker ring split by worker count (always on with `KYTY_WORKER_STREAM`):** the ring was split into 16
  segments, one per copying thread, but only the 6 draw-prep workers (`KYTY_DRAW_PREP_WORKERS`) copy. So 40 of the
  64 MiB were never used, while the workers' 4 MiB segments ran full: 1.8 million refused copies per 10 s already
  before this slice, 3.8 million with texel reads. Now there are workers + 1 segments (the CP prepares slots
  inline or by stealing), about 9 MiB each.
- Unit tests: `--texel-read-memo-only` (on and verify): texel reads of a page without images hit the memo, a
  probe predicts the hit, and a plain read gets the same binding; with an image on the page the probe abstains
  and the memo declines. `--worker-stream-ring-only`: a two-segment ring splits in halves, and a third thread
  gets no segment.

Evidence (menu):
- Verify (hybrid-run366, worker set on): ~890,000 texel reads per 10 s; **every one** was on pages with no image.
  **0 mismatches** against the locked lookup.
- On, with the memo's and the probes' verify modes (hybrid-run367: `KYTY_BINDING_EPOCH_MEMO_VERIFY=1`,
  `KYTY_BINDING_PROBE=verify`, `KYTY_WORKER_STREAM=verify`, `KYTY_WORKER_HITS=verify`): every texel read through
  the memo, **0 mismatches** in the memo and all probe kinds.
- Ring (worker set, texel reads on): 64 MiB in 16 segments (hybrid-run368): segment full 3.8 million per 10 s.
  Draw stages with no CP lookup: 37.6 % (61.7 % with texel reads off, hybrid-run369). 256 MiB (hybrid-run370 /
  371): 0 full, 84 %. 64 MiB in 7 segments (hybrid-run374): **0 full, 85.2 %**. Same as 256 MiB, with no extra
  memory.
- Coverage (hybrid-run374 against 369): the CP's own texel-read lookups for dispatches went from ~960,000 to
  ~335,000 per 10 s. Worker-answered dispatch bindings went from 738,000 to 1,645,000. With
  `KYTY_WRITTEN_EPOCH_TEXEL=1` and 15 bits too (hybrid-run382): **20.6 %** of dispatch stages need no CP lookup
  (~1 % before), and 84.6 % of draw stages.
- Speed, `disp.rebind` medians, alternating runs:
  - Worker set: on 1.290 / 1.254 ms a frame, off 1.412 / 1.402 ms (hybrid-run374-377).
  - Default setup (no worker switches): on 1.230 / 1.261 ms, off 1.361 / 1.411 ms (hybrid-run378-381).
  - About **-0.13 ms a frame** (-10 % of dispatch rebinding). Commit total (9.15-9.41 ms) and fps (52.4-53.6) stay
    inside their spread.

What this leaves: the dispatches the workers cannot answer still have ~330,000 texel reads and ~250,000 texel
writes per 10 s that the CP resolves. Those are probes that did not hold at the binding: misses, and stream copies
from before an ordering point. They are not yet broken down by kind; that breakdown is the next step toward
commit workers taking whole dispatches.

## Stage 5b, fifth slice (built, 2026-12-09): why workers miss; the memo hash fix

What changed (Kyty):
- **"WorkerMiss" line** (with any worker probe on, next to "WorkerRebind"): for each kind of binding the CP still
  looked up itself (read, texel read, written, texel written, narrowed), why no worker answer was bound. The
  causes are:
  - the probe's kind: not probed, abstained (and why), a miss, a stream decision without a copy, a hit while
    `KYTY_WORKER_HITS` is off;
  - or the certificate the cache refused (`BufferCache::TakeProbeRefusal`: copy, hit and written refusals by
    reason; an image on the pages at the binding).

  A miss is also split by whether the CP's own lookup hit (then the record was made after the worker probed) or
  missed too. For the latter, it shows what the CP's lookup missed on (`LastLookupMiss`: empty slot, another
  range, signature, old stream, structure, epoch, removals). The line also counts stages that came without probes,
  and the read memo's records and skipped records. `KYTY_WORKER_MISS_LOG=<n>` prints n sampled dispatch misses
  (shader, binding slot, range).
- **Memo hash fix (always on):** the read binding memo, the written-epoch memo, the range memo and the GPU-write
  log hashed `(vaddr >> 4) * K ^ size * K2`. MLB's dispatches bind formatted ranges in pairs 8 bytes apart with
  one size (shader e21b1ab31337e525: slots 4 and 6 at X and X + 8, 9,600 bytes; slots 12 and 16 likewise for
  writes). Both took one slot and evicted each other at every dispatch, whatever the table size. The hashes now
  use every address bit. Unit test `--binding-memo-hash-only` (the measured pairs, and pairs 4-12 bytes apart
  over 4,096 bases).
- `KYTY_BINDING_MEMO_BITS` (11-20; default 15 with `KYTY_CP_COMMIT`'s bindslots, else 11): the read memo's size.

Evidence (menu, worker set with `KYTY_WRITTEN_EPOCH_TEXEL=1`, `KYTY_WRITTEN_EPOCH_BITS=15`):
- Before the fix (hybrid-run383-389): CP lookups per 10 s for dispatches were 335,000 texel reads and 259,000 texel
  writes, almost all probe misses. About 115,000 and 137,000 were misses where the CP's later lookup hit; the rest
  missed at the CP too, on "another range in the slot" (165,000 and 117,000). An 8x larger table (2^18,
  hybrid-run386) removed plain-read conflicts but not these. Records were never skipped (4.8 million per 10 s, 0
  skips). The sampled misses (hybrid-run389) were the 8-byte pairs above.
- After the fix (hybrid-run390): **52.9 %** of dispatch stages need no CP lookup (20.8 % before). CP texel-read
  lookups for dispatches fell to 97,000 per 10 s, texel-write lookups to 17,000, written to 8,000. With the read memo
  at 2^18 slots (hybrid-run394): **74.6 %**, texel reads 21,000. The remaining "other key" misses were capacity.
  Draw stages stay at ~86 %.
- The written-epoch memo now accepts 88.1 % at its default 4,096 slots (75 % before; hybrid-run393).
- Verify (hybrid-run393: the read memo's and written memo's verify modes, `KYTY_BINDING_PROBE=verify`, worker
  stream, hits and written probes in verify): **0 mismatches** everywhere.
- Speed: none in the default setup. `disp.rebind` 1.292 / 1.252 ms a frame (hybrid-run391/392) against 1.230 /
  1.261 before the fix (hybrid-run378/380); commit and fps the same. As before, the lookups are not the CP's cost.
  What the fix buys is worker coverage: three quarters of dispatch stages could now be committed whole by a worker.

What is left:
- Draws: their remaining ~450,000-540,000 CP lookups per 10 s are mostly memo hits on stream copies the CP refuses
  (`hit stream-epoch` ~320,000-380,000: the copy was made before an ordering point moved the sync epoch;
  `hit tick` 67,000-110,000).
- Dispatches: about 28,000 narrowed written bindings (written-range proofs, which have no probe of their own),
  ~15,000 texel reads at 2^18 slots, and ~8,000 written misses.

The next step for 5a's commit workers is the stream-epoch refusal: certify a stream copy across an ordering point
whose writes do not touch its range (what `KYTY_WORKER_STREAM` already does for its own copies by comparing bytes).

## Stage 5b, sixth slice: stream copies across dispatch advances (2026-12-09)

The cheap half of that step. A DISPATCH_DIRECT packet moves the sync epoch (`AdvanceForDirectDispatch`) but is no
ordering point: it orders no guest CPU write against later GPU work, and its shader's writes are GPU writes, which
move the range's tracker signature. `KYTY_WORKER_STREAM` already binds its own copies across such advances (the
copy's `SyncEpoch::CurrentExceptDispatches()` unchanged). `KYTY_STREAM_CROSS_DISPATCH` gives the binding memo's
stream entries the same rule:

- A stream entry stores that count (`BindingMemo::order`, in the field cached entries use for `touched`), read
  after the epoch and before the copy. The lookup reuses an entry of an earlier epoch while its signature, tick
  and count still hold, and moves it to the current epoch. Reading the epoch first matters: read the other way, an
  ordering point between the two reads would leave an entry of the new epoch with old bytes.
  `RecordWorkerCopy` had that race (it read the epoch after the byte check); it now records the epoch and count
  `CheckWorkerCopy` read before its check.
- Stream-hit probes carry the count (`BindingProbe::copy_order`). `KYTY_WORKER_HITS` binds them across dispatch
  advances, and the probe verify mode counts them as held.
- `verify` reuses nothing: the lookup copies again and compares the two copies' bytes ("StreamCross" line). It
  turns `KYTY_STREAM_COPY_DEFER` off. The first verify run (hybrid-run395/396) reported 99.9 % "changed" because
  deferred copies were not in the ring yet at the binding.

Evidence (menu):
- Verify, copies made at once (hybrid-run397): ~45,000 reuses per 10 s compared, **all bytes the same, 0
  different**. Worker hits in verify with the switch on (hybrid-run402): 4.1 million held hits per 10 s, 0
  mismatches. Unit tests: `--stream-cross-dispatch-only` (on and verify), the binding-memo suite with worker
  stream, hits and probe verify.
- Coverage: in the default setup ~57,000 stream copies per 10 s are reused (~95 a frame), against ~211,000 still
  ended by a real ordering point (hybrid-run398/400). With the worker set, the CP's own reuses drop to ~9,000 and
  the workers' `hit stream-epoch` refusals stay at ~380,000: **they almost all cross real ordering points**.
- Speed: none. Commit 9.37 ms a frame on (hybrid-run400) against 9.32 / 9.50 off (399/401); hybrid-run398 was a
  slow first start. So the switch is off by default and not in `hybrid-env.cmd`.

What this settles for the stream-epoch refusals: the ordering points are real ones. A steady menu frame has ~140-160
waits, ~70-90 CP slices and 240 end-of-pipe events (`CpGaps`, hybrid-run401), and each of them ends every
stream copy. The bytes
rarely change across them: the worker copies rechecked after an ordering point by hashing the guest bytes,
~1.6 million per 10 s, with 0 changed (hybrid-run395). So the certificate that covers them is a byte recheck after
the ordering point.

Measured (`KYTY_STREAM_RECHECK_STATS=1`, hybrid-run404, default setup): per frame ~560 CP stream copies are
ended by an epoch advance with the same tick and signature, ~3 KB each, and **their bytes never changed** (0 of
~1.26 million over 40 s). But the recheck is dearer than the copy it would save: **~145 ns** to read the guest
bytes and hash them, against **~110 ns** for the CP's whole miss path. With deferred stream copies
(`KYTY_STREAM_COPY_DEFER=1`, the preset) the CP only queues the copy, and the recorder thread does the memcpy. All
of it is ~0.06 ms a frame. Every stream copy together costs the CP ~0.8 ms a frame (~6,000 at ~135 ns).

**Verdict: no byte recheck.** The stream-epoch refusals are not a CP cost worth a certificate. For stage 5, a
commit worker that meets one should copy, as `KYTY_WORKER_STREAM` does, and not recheck. The diagnostic stays
(gated; while on it hashes every stream copy, ~1 ms a frame).

## Stage 5a, build plan (2026-12-10): commit workers

Why now: the mirror (A1) is out without write announcements (`docs/command-processor-rework.md`, "Part A
measured"), and the op trace puts the ceiling of chunked commit on today's buffer cache at -25 to -28 % of the
CP's op time in the menu with 4 recorders (real uploads stopping a chunk; soft or hard cuts), -47 % with uploads
handled on the workers. The wide shot has more of its op time in long runs (73 % soft, 82 % hard), so ~25 -> ~18 ms
of CP is the target there, ~16 ms with uploads.

The unit is the chunk of stage 4b. Chunk 0 of a run stays on the CP; chunk k >= 1 goes to a draw-prep thread,
which commits it with its own `RenderExecutor` into its own fragment, in **worker mode**: any change of shared
state stops the chunk at that op, and the CP commits the rest. The CP splices fragments in chunk order and, before
splicing chunk k, checks what chunk k assumed (binding certificates, the image states of its `ImageLog`, the
structure epochs of the caches) against the state the CP's own commits left; a failed check discards the fragment
and the CP commits the chunk itself. What worker mode allows, from the groundwork:

| Part of a commit | Worker mode |
|---|---|
| Buffer read bindings | probes and worker stream copies (stages 1-3); a miss or an upload stops |
| Written bindings | written probes (5b); the write marks go into the chunk's `WriteTickLog`, applied at the splice |
| Textures | image sets reused unchanged; a set rebuild that changes image state stops (4c) |
| Pipelines | pipeline cache hits; a creation stops |
| Descriptors, push constants, dynamic state, draws | its executor and fragment encoder (4a/4b) |
| LRU touches, memo records, counters | per-worker logs, applied or dropped at the splice |
| Render targets | the same targets as the chunk's start (the edge state); a change stops |

Steps, each with a switch and a verify mode, in this order:
1. **Worker mode as a thread-local flag**, checked at every shared-state mutation reachable from
   `ExecutePreparedDraw` and `DispatchDirect` (buffer cache records, uploads, joins, creations, texture cache
   transitions and creations, pipeline creation, descriptor heap growth, scheduler/command-buffer changes). A
   check records the reason and throws the chunk back (a `WorkerStop`). With the flag never set this costs a
   thread-local load per site.
2. **Shadow verify on the CP thread** (`KYTY_COMMIT_WORKERS=shadow`): before committing a chunk, the CP commits it
   once in worker mode into a throwaway fragment with a second executor, then normally; the two fragments'
   packet digests (up to a worker stop) must match. No concurrency yet: this proves worker mode makes the same
   commands and names every stop reason, at about twice the commit cost.
3. **Concurrent commit** (`KYTY_COMMIT_WORKERS=1`): chunks k >= 1 on the draw-prep threads, assumptions checked at
   the splice, A/B in the menu, then the wide shot.
4. **Uploads on the workers** (hoisted to the run's start from the binding plans), if step 3's stop reasons say
   so.

## Stage 5 census: every reason a worker stops (2026-12-10, hybrid-run539, run541, run542)

Gate 1 counted only cache events, so its ceiling was optimistic. The op trace (`KYTY_RUN_TRACE`) now has five more
events (Kyty `drawPrep/runStats.h`). Each is counted only when it happens for real:

- **direct window**: the recorder drained for a native handle.
- **submit**: a submission inside the op.
- **gpu wait**: a CPU wait on the GPU or the recorder. A scheduler `Wait` on a tick that is already done does not
  count: the stream rings call it for every tick they pass. A `WaitRecorded` counts only when it blocks.
- **defer**: a deferred operation queued.
- **written epoch**: a written binding answered by the written-epoch memo, with its GPU-write marks.

`tools/run_trace_schedule.py` adds stop sets for them:

| Stop set | What stops a chunk |
|---|---|
| `worker` | `nomirror` + direct window, submit, gpu wait |
| `worker-strict` | `worker` + defer, written epoch |
| `none` | nothing (the ceiling) |
| `set~event~...` | a set with those events removed |

`KYTY_RUN_STOP_STACKS=<prefix>` writes the call stack of each stop event in a work op to
`<prefix>-<event>.txt`, for `tools/cp_profile.py`.

Menu, cap-20261210-201822, 4 recorders, runs of 32+ ops (the CP's op time today is 15.5 ms a frame: 1206 draws
10.5 ms, 2084 dispatches 4.0 ms):

| Stop set | Hard cuts, op ms | Soft cuts, op ms |
|---|---|---|
| `worker` | 11.6 (-25 %) | 10.9 (-30 %) |
| `worker-strict` | 12.3 | 11.2 |
| `worker-strict` without written epoch, written, buffer sync | 10.0 (-36 %) | 9.2 (-40 %) |
| `none` | 7.6 (-51 %) | 8.6 |

Where the stops come from (stacks of run542):

- **Draws**: 7 % stop, holding 19 % of draw time. The causes are render-target and texture lookups
  (`FindTargetImage`, `ResolveRender*Target`; image find 4.9 %) and layout changes (4.6 %), at target changes.
  Nearly every draw has a memo miss and a stream copy (95 %), which a worker does with its own stream ring.
- **Dispatches**: 11 % stop, holding 43 % of dispatch time. The causes are written storage buffers (written epoch
  6.0 %, written 2.3 %, all from `NativeStorageBuffer`) and storage-buffer syncs (5.2 %, `ObtainBufferNow` ->
  `SynchronizeBuffer`).
- **Real GPU waits inside work ops**: none.
- **Submits (0.3 %)**: from `CommandProcessor::BufferFlush`.
- **Direct windows**: from MSAA resolves (`Image::Resolve`); defers from `TileManager::DeferRelease`. Both are rare.

So the GPU-write marks (logged per chunk, 5b's `WriteTickLog`) and the storage-buffer syncs (step 4) are the two
stops worth moving onto the workers: together -36 to -40 % of the CP's op time in the menu, against -25 to -30 %
without them. The wide shot keeps more of its op time in long runs.

## Stage 5, commit phases (built, 2026-12-11): they work, and are slower

`KYTY_COMMIT_WORKERS=1` (off by default). At a published direct draw, the resolver looks ahead for the published
draws right behind it (consecutive window positions, no epoch advance, none inheriting instances or carrying a
snapshot). With 8 or more of them prepared (`KYTY_COMMIT_WORKER_MIN`), `Engine::CommitPhase` does this:

1. It ends the CP's rendering instance (`PhaseEdge`) and splits the draws into chunks: at least
   `KYTY_COMMIT_WORKER_CHUNK` (4) each, run by `KYTY_COMMIT_WORKER_THREADS` (3) commit threads plus the CP.
2. Each chunk commits in worker mode into a recorder pool fragment. On a stop it is cut back to the last draw
   boundary where nothing was pending.
3. Fragments are spliced in order up to the first stop, and the kept chunks' deferred effects are applied (image
   touches, writes, ticks, stencil notes; buffer touches).
4. The kept ops are retired, and the CP commits the stopped draw itself.

A "CommitPhases" line every 10 s gives the phases, chunks, offered and kept draws, and the time of setup, chunks,
apply, wake and work.

Bugs fixed on the way:

- The descriptor heap's pool is externally synchronized, so `Commit` locks while phases are on.
- An image set's shared table is never replaced by a worker (stop `Descriptor`).
- A worker executor forgets its descriptor-set reuse entries when its fragment is cut back or not spliced. The
  recorder writes those sets from `UpdateDescriptorSets` packets, so a dropped packet left the set unwritten, and a
  later bind of it crashed the recorder in the driver.
- The worker ring has segments for the commit threads.
- In the pool, a thread that started after the first `Run` waited forever: the CP spun in `CommitPhase` and the game
  hung with "Kick failed". A thread that saw a phase late read the next phase's task count and called a null task.
  Generation and task count are now one atomic ticket.

Menu results (hybrid-run568 to run571, `KYTY_PACE_LOG`, last 45 s), game frame ms, median / p95:

| Phases | Draw-prep workers | Commit threads | Game frame |
|---|---|---|---|
| off | 6 | - | 17.06 / 20.37 |
| on | 3 | 3 | 17.71 / 21.86 |
| off | 3 | - | 16.65 / 18.67 |
| on | 3 | 2 | 17.53 / 21.35 |

About 11 draws are kept a phase (of 16.6 offered, so a third is thrown away after a stop). A phase costs about
95-110 µs of CP wall time, 8.5-10 µs a kept draw. The serial commit costs about 7.5 µs a draw (capture
cap-20261211-011115: commit 9.0 ms a CP frame for 1,204 draws). The phase CP time shows up as "resolver" in the
capture report (8.8 ms a frame with phases, against 0.5 ms without).

Why: a worker-mode draw costs twice a serial one even on one thread. Shadow mode times the same draw both ways on the
CP (a "ShadowTiming" line, hybrid-run572): 10.7 µs in worker mode against 5.3 µs for the real commit (draws that
completed). The extra cost is:

- the worker-ring copies, about 4 a draw, where the real commit gets binding-memo hits;
- no draw-run reuse (`m_run_key` 0);
- per-draw setup (in shadow; per-chunk in phases);
- the C++ exception of every stop.

On top of that, the dev PC has 6 cores, and the game's threads plus Kyty's (CP, sequencer, recorder, draw-prep
workers) already use about 6.4 of its 12 hardware threads in the menu. Commit threads share cores through SMT.

What phases need before they can pay:

- a worker draw at about the serial cost (`ShadowTiming` is the check);
- fewer thrown-away chunks (stops are 4-8 % of worker draws, but a stop throws away every later chunk);
- CPU room: fewer or non-spinning draw-prep workers. See FINDINGS.md: 3 workers beat 6 with phases off.

## The weave model (2026-12-14): DevList1454's KytyPS5 fork, replayed on the wide shot

**Source.** DevList1454/KytyPS5, branch `weave-base`: 45 commits on chenxiao07's `216ce7f` (the commit of our
`refs/KytyPS5-chenxiao07`, where it is fetched as remote `devlist`), described in its `docs/WEAVE.md`. It claims
Demon's Souls' Inner Ward at 50 -> 82 fps on a Ryzen 7 9700X (8 cores / 16 threads) with 8 workers. Its code doesn't
port: it sits on chenxiao07's table path, scout and Vulkan recording, which int21 doesn't have. Its design answers
the three reasons commit phases lost (previous section):

1. **Ahead, not in phases.** A reader thread walks the submissions ahead of the GPU thread and cuts parcels of up to
   128 calls. Workers make them ahead. The GPU thread opens a finished parcel, or makes it itself if its worker
   isn't done within ~20 µs, and otherwise only checks and splices.
2. **Holes, not stops.** A draw a worker can't make is a hole, which the GPU thread makes. Later strands are still
   spliced. Ours throws away every later chunk.
3. **One code path.** Workers run the same functions compiled a second time under a worker policy (template). Where
   shared state would change they note a "need" (upload, layout) for the GPU thread, with no exception.
4. Shared containers change only inside safepoints: the GPU thread waits until no worker is inside a draw.

**Model.** `py -3 -I tools/run_trace_schedule.py <capture> --weave` (`weave_frame`). The frame's runs are split into
parcels, which go in order to the first free worker. All parcels are available at the frame's start
(`--weave-avail flip`). A worker makes each op at `--weave-worker-factor` x its CP cost today and skips stop ops. The CP
walks in order:
- outside parcels it pays today's cost;
- at a parcel whose worker is late by more than 20 µs, it makes the whole parcel;
- otherwise it waits for the worker, pays 10 µs to open the parcel, then per op either a splice
  (`--weave-splice-us`) or a hole (`--weave-hole-cost` x today's cost, plus 2 µs at the next splice).

The rest of today's frame (sequencer hand-offs, submissions, waits: 2.7 ms) stays serial.

Self-test: with parcels off (`--weave-min 100000000`) it reproduces today exactly (24.52 / 34.02 ms). With free
workers and splices only the serial remainder is left (3.71 ms).

**Trace.** The player's wide shot, cap-20261214-232956 (`work/scratch/wide-weave-20261214`), 383 frames. Per frame:
2,075 draws 13.47 ms, 7,947 dispatches 7.89 ms (~1 µs each with dispatch grouping), CP wall 24.52 / 34.02 ms. The
game's main thread is ~29 % busy and `Thread_Gpu` 99 %, so the game waits for the CP.

CP frame wall, median / p95 ms. Stops: `worker`; runs cut at hard points; 2 workers (3 or 4 change nothing):

| Variant | Splice 0.5 µs | 1.0 µs | 1.5 µs |
|---|---|---|---|
| Today | 24.52 / 34.02 | | |
| Chunks as modelled so far (4 recorders, stops throw away the rest of the chunk) | 21.67 / 30.03 | | |
| Weave, draws only; a dispatch is made by the CP and ends the parcel | **15.41 / 21.36** | | **17.39 / 23.35** |
| Weave, dispatches made by the CP inside the parcel | 17.45 / 23.24 | 18.78 / 24.58 | 20.11 / 25.92 |
| ... same, holes as needs (CP pays 0.3 x) | 15.26 / 20.62 | 16.60 / 21.94 | 17.93 / 23.27 |
| Weave, dispatches made and spliced by workers too | 16.78 / 20.35 | | 26.85 / 30.41 |

Worker factor 2.0 (today's `ShadowTiming`) gives the same walls with 2 workers. Only the workers' CPU grows: 21 ms
of CPU a frame instead of 11 (draws-only variant), ~0.7-1.3 cores at 60 fps. In the menu
(cap-20261210-201822, draws-only variant, 2 workers), the CP frame goes from 17.28 to 10.00 / 11.93 ms (factor 1.0,
splice 0.5 µs) or 12.57 / 14.80 ms (factor 2.0, splice 1.5 µs).

What it says:
- **The CP's cost per spliced draw decides the result.** At 1.5 µs and with dispatches spliced too (10,000
  splices a frame) the weave is slower than today. Dispatches already cost about one splice on the CP, so they stay
  there, and each one ends a parcel (28 parcels a frame).
- **Two workers are enough,** even at today's doubled worker cost. That fits the CPU budget if the draw-prep threads
  become the workers and their spinning goes.
- **It reaches the 60 fps edge, not past it:** a median of 15.4-17.4 ms and a p95 of 21-23 ms. What remains is the
  serial 2.7 ms and ~63 holes a frame at full cost. The GPU (14.8 ms busy median in the same capture) becomes the
  co-limit there.
- **Assumption:** a frame's submissions are queued when the CP starts it. That holds today, since the game waits
  for the CP. With no lead at all (`--weave-avail trace`: a parcel available only when today's CP reached it), every
  parcel is late and nothing is gained. With a faster CP, the game's submission timing decides how much of the
  gain remains. The recorder's replay isn't charged, since it runs on its own thread.

### The splice cost, measured (2026-12-14, hybrid-run609 to run611)

Commit phases already do everything a weave's CP does with a draw a worker made, except the check, which our CP
already makes on every prepared draw. They splice the workers' fragments (`SpliceWorkerFragment`), apply the
deferred image and buffer effects (`ApplyWorkerEffects`, `ApplyWorkerTouches`), forget state and retire the window
slots. The `CommitPhases` line times this as "apply", and the gathering of slots and fragments as "setup". Three menu
smoke runs with `KYTY_COMMIT_WORKERS=1` (current build, `AFTER_MENU=90`, first 10 s block left out) vary only the
phase size:

| Run | `KYTY_COMMIT_WORKER_MIN` / `_CHUNK` | Draws kept a phase | Fragments a phase | Setup µs | Apply µs |
|---|---|---|---|---|---|
| 609 | 8 / 4 | 9.71 | 3.42 | 0.76 | 2.98 |
| 610 | 32 / 4 | 31.91 | 4.00 | 2.24 | 5.65 |
| 611 | 32 / 32 | 31.92 | 1.00 | 2.00 | 4.70 |

Fitted as phase + draws + fragments: apply 0.11 µs a draw, 0.32 µs a fragment, 0.8 µs a phase; setup 0.06 µs a draw,
0.08 µs a fragment. The certificate check (`Validate`) costs 0.14 µs a draw in the wide shot (census
`work/scratch/census-wide-20261212`, 0.189 ms a frame for 1,309 draws). The CP's next own draw after a phase edge
starts a new rendering instance: 8.5 µs against 4-7 µs for other draws in the same census, ~2-3 µs a parcel.

So a spliced draw costs the CP about **0.32 µs**, and a parcel about **4 µs**. Rerun (`--weave-dispatch cut
--overhead-us 4`, splice 0.32 µs, and 0.64 µs as margin for wide-shot draws touching more images and buffers than
menu draws; `weave-measured.txt` in the capture folder):

| Workers | Worker factor | Splice 0.32 µs | Splice 0.64 µs |
|---|---|---|---|
| 1 | 1.0 | 14.93 / 20.83 | 15.53 / 21.47 |
| 2 | 1.0 | 14.88 / 20.83 | 15.52 / 21.47 |
| 2 | 2.0 | 14.99 / 21.10 | 15.58 / 21.47 |

**CP frame 24.52 / 34.02 -> ~15 / ~21 ms with two workers.** Of the CP's remaining 12.2 ms of ops, 7.9 ms is
dispatches, which stay on the CP. After the weave, dispatches are the next limit: the dispatch hazard index, about
4-5 ms of `disp.other` (FINDINGS.md). The p95 of ~21 ms comes from the frames that are slow today.

Build order, on the stage 1-4 groundwork, draws only, each step measured:
1. A worker draw at serial cost: one code path compiled under a worker policy, needs instead of exceptions
   (`ShadowTiming` is the check).
2. Holes: a stop leaves the draw to the CP and the worker carries on, so later strands are kept.
3. Parcels made ahead: the draw-prep threads become the weave's workers, and the CP opens finished parcels.

### Step 1, first part: where a worker draw's extra cost goes, and two copies less (2026-12-15)

A worker draw cost about twice its real commit (`ShadowTiming`, `KYTY_COMMIT_WORKERS=shadow`, menu: 10.7 µs
against 5.3 µs, ~5.7 µs extra). The CP sampler on a build with line tables (hybrid-run613, `tools/cp_compare.py`
and `tools/cp_callers.py --inline`: worker part of `ShadowCommit` against the real commit) splits the extra:

| Part | µs a draw | Note |
|---|---|---|
| Stream copies into the worker ring | ~1.5 | Moved work: the real commit defers them to the recorder (`KYTY_STREAM_COPY_DEFER=1`) |
| Probe + `CheckProbeHit` recheck of memo hits | ~0.9 | The draw-prep worker's probe was checked a second time |
| `PreparedDraw` / `BindingPlan` copies a draw | ~0.9 | The shadow commit copied the slot's preparation so the real commit could take it after |
| `WorkerUpload` / `Put` | ~0.7 | Moved work, like the stream copies |
| Image-set copy (`PrepareImageSetWorker`, `prepared.images.assign`) | ~0.65 | Open, see below |
| Exceptions of stopped draws | ~0.5 | Open: stops as returned needs |
| `ShareCaches` | ~0.26 | Shadow mode only |

The `Common::Once` / `StorageRangeCap` frames that the release profile showed at the top are an artefact: the
sampled return address after the `ObtainBuffer` call resolves to the next inlined function.

Changed (Kyty patch 0009):
- Worker mode leaves the slot's preparation as it is: the shadow commit and the phase chunks bind the slot's own
  `PreparedDraw` and `BindingPlan` (no per-draw copies); `PrepareBindings` copies the plan's shader data in worker
  mode instead of taking it, `ApplyPreparedDraw` copies the stage preparations instead of swapping them, and the
  slot's `failure` is put back after the worker commit.
- `ObtainReadBindingInWorker` binds a memo or stream hit straight from the draw-prep worker's probe; its
  certificate was already checked, so the `CheckProbeHit` recheck goes.

A/B, menu, `KYTY_COMMIT_WORKERS=shadow`, no sampler, alternating DLLs (`work/scratch/weave-step1-dll-before` and
`-after`):

| Run | DLL | Worker µs | Real µs | Ratio | Extra µs | Draws completed |
|---|---|---|---|---|---|---|
| 614 | before | 10.87 | 5.13 | 2.12 | 5.74 | 92.14 % |
| 615 | after | 9.74 | 4.87 | 2.00 | 4.87 | 92.15 % |
| 616 | before | 10.52 | 4.85 | 2.17 | 5.68 | 92.09 % |
| 617 | after | 10.18 | 5.13 | 1.99 | 5.06 | 91.98 % |

**A worker draw costs ~0.75 µs less (extra 5.71 -> 4.97 µs, ratio 2.15 -> 1.99)**, with the same share of draws
completing. Of the ~5 µs left, ~2.2 µs is work moved from the recorder thread (stream copies, uploads), which is
not extra CPU once the worker's draws replace the CP's. The open parts:
- The image-set copy (~0.65 µs). A worker can't just point at the set's bindings: `CommitBindings` rewrites each
  binding's layout from the image's state at every commit without advancing the set's proof, and
  `prepared.images` is a vector many consumers read. It needs a view of the bindings with the layout kept apart.
- Stops as exceptions (~0.5 µs on the ~8 % of draws that stop): returned needs instead, which step 2 (holes) needs
  anyway.

### Step 2: holes (2026-12-15)

**Where stops come from.** Stop stacks of a shadow-mode menu run (hybrid-run618, `KYTY_COMMIT_WORKERS_STACKS`):

| Reason | Share of stops | Site |
|---|---|---|
| pipeline cache | 43 % | 61 % no planned pipeline (`DrawIndex`, "a pipeline lookup without a plan"), 38 % a refused certificate (`RefreshShaders` after `Validate`), 1 % `NoteSkipTargets` |
| image find | 36 % | `FindTargetImage` from `ResolveRenderColorTarget` (89 %) and `ResolveRenderDepthTarget`: a render-target lookup the CP never made |
| buffer sync | 14 % | a storage buffer whose pages may be CPU-dirty (`ObtainReadBindingInWorker`, lean miss) |
| layout change | 5 % | `Image::Transit` |

Only the first looks knowable before the draw starts (the slot has no planned pipeline). Shadow mode measured both
that check and the cost of a thrown stop (hybrid-run619, three 10 s blocks, "ShadowTiming" line):
- **Unwinding a thrown stop costs ~7.2 µs** (throw to catch; 7.18 / 6.99 / 7.32). Averaged over all worker draws
  that is the ~0.47 µs of step 1's profile, but each hole costs its worker ~7 µs. It is worker time, not CP time.
- **The up-front check is wrong more often than right**: of ~21,500 draws a block with no planned pipeline,
  ~12,600 complete in worker mode (they return before the pipeline lookup). Used by phases it would turn those
  into holes, so phases don't use it; shadow mode keeps the count (`KnownStop`).

So stops stay thrown for now. Returned values pay ~7 µs of worker time a hole, which matters once workers run ahead
of the CP (step 3) and their CPU time is the limit; the sites to convert first are the target lookup in
`ResolveRenderColorTarget` / `ResolveRenderDepthTarget` and the lean-miss buffer sync.

**Design.** `KYTY_COMMIT_HOLES=1` (with `KYTY_COMMIT_WORKERS=1`, off by default):
- A chunk is a list of strands. A stop ends the strand: its fragment is cut back to the last clean draw end as
  before, and the draws behind the kept ones, up to and including the one that stopped, are holes. The worker starts
  a new strand behind them, in a new fragment, from the edge state (`ResetWorker`, `ShareCaches`). At most 8
  strands a chunk; more ends the chunk there, like a stop without holes.
- The CP applies the phase in draw order: a strand's fragment is spliced and its draws retired, then its holes are
  committed in place by the normal path (`Engine::Commit`, the same as `CommitPublished`), each the window's head in
  turn. Before a hole the CP forgets its bound state (`ForgetAfterPhase`); after it, it returns to the edge state
  (`BeginEmission`, `PhaseEdge`) for the next fragment.
- A hole's commit is watched (`CommitWorker::Watch`): every place that would stop a worker notes its reason
  instead. This reuses the worker-mode invariant: each shared-state change already calls `CommitWorker::Stop` or
  `RunStats::Note`, which now also report in watch mode. The sites that checked their stop condition only in worker
  mode (image transitions through `RunStats`, the GPU wait, occlusion `Prepare`, DCC metadata assignment) check it
  in watch mode too.
- The fragments behind a hole were made before it, so they stay valid only if the hole changed nothing they could
  have read. Safe: lookups and creations they didn't use (a worker draw that needed one stopped there: pipeline
  cache, pipeline creation, image and target lookups, memo records, stream-ring copies, descriptors), uploads of
  CPU-dirty buffer pages (a worker draw reading such a page stopped there) and buffer LRU touches (eviction order
  only; `TouchBuffer` now reports its own reason, `lru touch`). Anything else ends the phase behind the hole: image
  transitions, structural image changes, GPU-write marks, buffer joins, image creation or upload, submissions, waits,
  deferred operations, occlusion queries, other cache changes. Guard on top: the submission tick and the recorder
  must not move during the hole.
- Image changes are noted per thread, not by the global image epochs: those also move when other threads (the
  fault handlers) mark images CPU-dirty, which happened during nearly every hole (hybrid-run624: 7,137 of 7,170
  phase ends). In watch mode `Image::NoteTextureHeapChange` (every structural or state change of an image),
  `Image::~Image` and `TextureCache::RegisterImage` note `image structure` (or `layout change`).
- A repeated stencil association (`AssociateStencil`: found, same depth image, same subresources) changes no
  binding; its notes only make image sets check the record again. A worker defers them to the phase's end
  (`WorkerTarget`); in a hole they don't count as a change. Before this, nearly every hole ended its phase there
  (hybrid-run626: `FindDepthTarget` -> `AssociateStencil` in 1,681 of 1,682 sampled structural notes).
- A hole's commit does not run the after-commit hook (`MaybeFlushIdleGpu`, which may submit); the phase runs it once
  at its end, as before.
- Every 10 s a "CommitHoles" line: phases, draws by workers, holes (time each), holes that ended their phase and
  the draws behind them, and the changes holes made by reason (`*`: ends the phase). With
  `KYTY_COMMIT_WORKERS_STACKS` a watched change writes its stack too (first note of each reason in a hole).

**Results, menu, per 10 s** (`KYTY_COMMIT_WORKERS=1`, same DLL):

| Run | Holes | Draws offered | Committed by the phase | By workers | Holes | Phases ended by a hole |
|---|---|---|---|---|---|---|
| 622 | off | 435,063 | 302,908 (69.6 %) | 302,908 | – | – |
| 621 | on, every change but the safe list ends | 494,894 | 396,926 (80.2 %) | 390,581 | 6,345 | 6,340 |
| 627 | on, final rules | 444,738 | 444,377 (99.9 %) | 433,079 | 11,298 | 29 |

With the final rules a phase loses only 0.1 % of its draws. What still ends one: image transitions (~30 a block),
new image views and memo records (`texture cache`, ~10-20), image creation (~2). A hole takes 21-26 µs of CP time:
the draws that stop are the expensive ones (refused certificates prepare their programs serially, new targets are
looked up), plus a new rendering instance after each splice.

**CP time, menu** (`KYTY_CP_GAP_STATS=1`, alternating, two 10 s blocks each; `resolver` holds the phases):

| Run | Mode | `commit` ms/frame | `resolver` ms/frame | Sum |
|---|---|---|---|---|
| 632 | normal | 8.10 / 7.93 | 0.45 / 0.44 | ~8.4 |
| 633 | phases + holes | 3.99 / 4.02 | 5.32 / 5.41 | ~9.4 |
| 634 | normal | 7.83 / 7.76 | 0.42 / 0.41 | ~8.2 |
| 635 | phases + holes | 4.26 / 4.32 | 4.77 / 4.89 | ~9.1 |

As the model said, holes alone don't pay: phases are still synchronous (the CP wakes the workers, waits for every
chunk, then splices and commits the holes in series), so the CP spends ~0.9 ms a frame more. The menu's frame time
is capped at 60 fps either way (hybrid-run628 to run631: median 16.7 ms both, p95 19.1-20.0 ms). What step 2 gives
step 3 is coverage: a parcel made ahead now loses 0.1 % of its draws instead of a third.

**Checks.** `KYTY_CP_RECORDER_VERIFY=1` (sequence and digest of every spliced fragment's packets, ownership hooks)
in two full menu runs with ~12,000 holes a block (hybrid-run636, and run637 on the final DLL): no mismatch, no
ownership fault. Holes are off by default; nothing changes without `KYTY_COMMIT_WORKERS=1 KYTY_COMMIT_HOLES=1`.
Not checked yet: the picture with holes on (menu and gameplay), and gameplay or the wide shot at all.

### Step 3, before building: how far ahead can a parcel be made? (2026-12-15)

The weave model assumed that every parcel of a frame is available when the frame starts (`--weave-avail flip`).
Before building workers that commit ahead of the CP, two things were measured: how early a draw is known (its
preparation is done), and whether the shared state it would read is still the same when the CP reaches it.

**Census** (`KYTY_AHEAD_CENSUS=1`, diagnostic, off by default: one branch a draw when off). When a draw-prep thread
completes a draw, it stamps the global guards: scheduler tick, sync epoch (and without direct dispatches), submission,
buffer structure, image state / structure / registry epochs, texture heap epoch, and the sync-epoch advances by cause
(`SyncEpoch::Advance(cause)`, counted only while the census is on). Before the draw's commit the CP compares them. Every
10 s an "AheadCensus" line. Menu, three runs (hybrid-run638/639 window 32, run640 window 256, run641 window 1024 and
`KYTY_CP_SEQ_PREFETCH_DRAWS=1024`), ~690,000 draws per 10 s, 98 % prepared by a worker:

| | Window 32 | 256 | 1024 + prefetch 1024 |
|---|---|---|---|
| Lead, prepare to commit | 92-111 µs, 11 draws | 158 µs, 17 draws | 155 µs, 15 draws |
| Tick moved | 3.5-4.8 % | 7 % | 9 % |
| Sync epoch moved | 29-30 % | 33-34 % | 31 % |
| Buffer structure / image registry moved | 0 % | 0 % | 0 % |
| Global image state / structure epochs moved | 93-95 % / 74-76 % | same | same |

Share of draws whose strict guards held (tick, sync epoch, buffer structure, image registry), and in brackets without
the sync epoch, by lead (window 32):

| Lead | < 50 µs | < 200 µs | < 1 ms |
|---|---|---|---|
| Held | 86-88 % (99.5-99.9 %) | 59-64 % (96-97 %) | 44-47 % (80-85 %) |

When the epoch moved, the advances in between came in clusters: release-mem 23 %, event write (flushes) 21 %, self-label
wait 20 %, write data 18 %, direct dispatch 15 %, draws 6-14 % (a fence packet without its own op), service commands
9-10 %. Only service commands were ever the sole cause (5-6 % of draws).

What it says:
- **The global image epochs are useless as guards**: they move between nearly every prepare and commit. A parcel
  needs the per-image counters (`ImageHot` struct/state serials) that image sets already use.
- **The sync epoch is the guard that fails**: at the lead a worker needs (a parcel of ten draws at worker cost is
  100-200 µs), it moves for 40-55 % of draws. Its advances come from release-mem, flushes, CP data writes and
  self-label waits, none of which orders a guest CPU write before the draws after it (the same reasoning P3c uses
  for self-label waits, `IsSelfLabelWait`). Certificates that survive those clusters (a ranged log of CP writes,
  as the fork's "linear copy records" and write ring) are a prerequisite.
- **The lead is short and the window is not what limits it in the menu.** A window 32 times larger adds 4-6 draws.
  The parse stops at the next lockstep op (a wait), and P3c's speculative front goes no further than the wait after.

**The wide shot** (capture cap-20261214-232956, counters per frame): 217 of 218 waits are self-label waits
(`CpSeqBarrierWaitSelfLabel`); the sequencer found the 32-slot window full 2,583 times a frame (dispatches take slots
too) and waited 19.6 ms a frame. So there the window limits the lead, and behind it the waits (one every ~46 ops).

**Model rerun** (`--weave-avail seq|seqwait|seqsoft`, new): a segment's parcels become available only when the CP has
executed the op that starts the segment: every hard op (`seq`), only the sequencer's lockstep ops (`seqwait`), or
soft points too (`seqsoft`, today's epoch rule). Wide shot, 3 workers, splice 0.32 µs, open 4 µs, CP frame median / p95:

| Availability | Worker factor 1.0 | 2.0 |
|---|---|---|
| Today (no weave) | 24.52 / 34.02 | |
| All parcels at the frame start (`flip`) | 14.99 / 21.09 | 14.99 / 21.09 |
| After the CP passes the wait before them (`seqwait`, dispatches end parcels) | 19.52 / 26.95 | 22.23 / 30.80 |
| ... parcels of 16 ops, late rule 20 µs | | **20.70 / 29.17** |
| After every ordering point (`seqsoft`) | 20.72 / 28.73 | 23.35 / 32.09 |

**Most of the weave's gain depends on lead.** With today's lead and today's worker cost (factor 2.0) the weave gives
24.5 -> ~20.7 ms, not ~15. Without lead, parcels made "ahead" are phases again: the CP reaches a segment when its
parcels become available.

Revised order for step 3:
1. **Lead**: the sequencer keeps parsing through self-label waits. They order only GPU work, so the resolver can
   block on its own label instead of answering the front. Then a larger window. The census measures the lead, and
   the wide shot's `CpSeqWindowFull` / `CpSeqSequencerWait` show whether the sequencer still waits.
2. **Ordering certificates**: stream copies and memo hits that survive release-mem, flushes, CP writes outside
   their range and self-label waits.
3. **Concurrent worker commits**: safepoints for structural writes (buffer and image creation and deletion, image
   sets' owned vectors, the dense image table's growth, view creation), per-image counters checked at the open, and
   the draw-prep threads as workers.

### Step 3.1: lead (2026-12-15)

Self-label waits already don't stop the parse: `KYTY_CP_WAIT_JOURNAL=1` (on in the release preset) answers such a wait
from the pending label write, and the resolver executes it in order. `CpSeqBarrierWaitSelfLabel` counts the waits by
kind, not the parse's stops. So in the wide shot the lead is capped by the sequencer's three buffers: the draw-prep
window (`KYTY_DRAW_PREP_WINDOW`, 32 slots, which dispatches take too), the register snapshots (`KYTY_CP_SEQ_SNAPSHOTS`,
64) and the op ring (`KYTY_CP_SEQ_RING_KB`, 512).

Menu, alternating smoke runs with the census and `KYTY_CP_GAP_STATS=1` (hybrid-run642 to run649, last three 10 s
blocks each):

| Run | Window / snapshots / ring KB | Lead | CP commit ms/frame | Frames / 10 s |
|---|---|---|---|---|
| 643, 645, 647 | 32 / 64 / 512 (today) | 102-118 µs, 11-12 draws | 7.14-7.87 | 587-601 |
| 649 | 32 / 1024 / 512 | 105-112 µs | 7.31-7.49 | 600-601 |
| 646 | 256 / 256 / 1024 | 223-234 µs, 22-23 draws | 7.80-7.87 | 586-591 |
| 648 | 1024 / 64 / 512 | 150-176 µs | 8.40-8.83 | 566-589 |
| 642, 644 | 1024 / 1024 / 4096 | 207-323 µs, 14-22 draws | 8.38-9.83 | 505-573 |

The same share of draws fell back to the serial path in every run (~1 %: stale preparations are not the cause), and
no run failed. **The window's size costs the CP**: ~0.45 ms of commit a frame at 256 slots, ~1.1 ms at 1024. More
snapshots cost nothing. The probable cause is that slots prepared further ahead are colder in cache when the CP reads
them; not profiled yet. The menu cannot show more lead than ~0.2 ms, because the game paces its submissions at
60 fps. The wide shot, where the CP is the limit and the window was full 2,583 times a frame, decides:
`tools\bench-lead.cmd base` and `tools\bench-lead.cmd lead` (256 / 256 / 1024) with the player, comparing lead,
guards and CP time.

**Wide shot, with the player** (`work/scratch/lead-base-3235`, `lead-lead-3907`; the last four 10 s blocks and the
last 40 s of the pace log each):

| | Today (32 / 64 / 512) | 256 / 256 / 1024 |
|---|---|---|
| Lead | 85-90 µs, 13.5 draws | 212-237 µs, 23 draws |
| Draws prepared at <50 µs / <200 µs / <1 ms / more of lead | 34 / 59 / 7 / 0 % | 33 / 39 / 22 / 6 % |
| Strict guards held (all draws) | ~71 % | ~58 % |
| ... without the sync epoch | ~93 % | ~83 % |
| Tick moved / sync epoch moved | 6-7 % / 26 % | 18 % / 37 % |
| Draws, dispatches a frame (the scene differed) | 2,051, 16,495 | 1,922, 13,647 |
| CP commit per draw | 4.95 µs | 5.40 µs (+9 %) |
| CP dispatch time (`disp.other`) per dispatch | 0.362 µs | 0.399 µs (+10 %) |
| `headwait.deep` ms/frame | 1.15 | 1.50 |
| CP wall ms/frame | 24.04 | 24.13 |
| Game frame median / p95 ms | 23.12 / 28.59 | 23.21 / 28.54 |

**The window does not give the lead the weave needs.** 256 slots take the lead from 0.09 to 0.22 ms; the model's
gain needs parcels available milliseconds ahead (the `flip` row above). And the further ahead a draw is prepared,
the less of it survives: draws prepared more than 0.2 ms ahead hold their strict guards 0-23 % of the time, without
the sync epoch 11-47 % (tick moves, the epoch's clusters). Meanwhile each draw and dispatch costs the CP ~10 % more,
as in the menu: the lead run did 6 % fewer draws and 17 % fewer dispatches a frame in the same CP time. Defaults
stay at 32 / 64 / 512.

What this means for step 3: parcels made ahead of the CP don't pay on this game, because the lead can't grow past a
fraction of a millisecond without the preparations going stale. What is left of the weave is the commit itself made
concurrent at the CP's position (workers commit the parcels the CP is about to reach, the CP splices; the "commit
phases" of stage 5 were this and slower, the weave's holes and lower splice cost are what changed), and the window's
own cost per slot (FINDINGS.md: the draw-prep window costs CP commit time per slot of depth).

### Step 3.3: concurrent commits (2026-12-15)

**What a normal CP draw changes** (`KYTY_CP_WATCH_CENSUS=1`, diagnostic, off by default, Kyty patch 0012: every draw
the CP commits normally runs watched, as a hole's commit does; a "WatchCensus" line every 10 s). Menu, hybrid-run650,
~680,000 draws a block:

| Class | Draws | Commit µs |
|---|---|---|
| No shared-state change | 2.8 % | 0.66-0.74 |
| Only changes holes treat as safe (`HoleSafeChanges`) | 95.2 % | 6.8-7.3 |
| An unsafe change (layout change 2.0 %, texture cache 0.4 %, uploads, direct windows) | 2.0 % | 18.5-20.2 |

Safe draws come in long runs: 54 % of draws are in runs of 32 or more, and 98.5 % of runs end at a sync-epoch
advance, not at an unsafe draw. So by the holes' rules, worker fragments behind the CP's own draws would stay
valid. But nearly every normal draw writes shared state a concurrent worker reads: a render-target acquisition
(97 %, under the texture cache's lock), the stream ring (97 %), a buffer LRU touch (86 %), a buffer upload (47 %), a
pipeline-cache insert (4 %), an image find (2.3 %). A CP committing normally while workers commit would need each of
those made safe for concurrent readers.

**Where a worker draw's time goes** (menu, phases + holes, hybrid-run651, external `thread_sampler` 30 s): Kyty's
threads use about 5 of the 6 cores. `Thread_Gpu` 97 %, `CpSequencer` 88 % (about half of it spinning in
`Sequencer::WaitSlow`), the recorder 70 % (~38 % in `Ring::WaitPublished`), the draw-prep threads 47-68 % each
(partly spinning), the three commit threads 21-31 %. A chunk's worker draw costs ~16 µs there (68.7 µs a chunk of
~4.2 draws), against ~7 µs for a normal commit, and each chunk starts ~8 µs after the phase does.

**Chunks on the draw-prep threads** (`KYTY_COMMIT_ON_PREP=1` with `KYTY_COMMIT_WORKERS=1`, off by default, patch
0012). The CP posts a phase's chunks on a board (`Engine::Workers::PhaseBoard`: one atomic word, generation, count and
next claim). The draw-prep threads check it before each slot claim, and parked hot ones are woken. The CP commits one
chunk and closes the board. A chunk nobody claimed by then is not part of the phase: its draws stay in the window
for normal commits, so a missing thread never costs worker-mode time. While a draw-prep thread commits, it uses a
second segment of the worker stream ring (`WorkerStreamRing::SetCommitRole`): its own segment's consumer is the CP,
a commit's is the thread itself.

Check, hybrid-run652 (`KYTY_CP_RECORDER_VERIFY=1`, menu): no mismatch, no fatal error. 2.5 % of chunks went
unclaimed. A phase took 84-90 µs (separate commit threads: 94-97), a chunk 51-54 µs (62-64) with a 5 µs start, but
phases held 11.7 draws instead of 13-14: draw-prep threads that commit do not prepare.

A/B, menu, `KYTY_CP_GAP_STATS=1`, last three 10 s blocks:

| Run | Mode | Draw commit + `resolver` ms/frame | `disp.other` | Frames / 10 s |
|---|---|---|---|---|
| 653 | normal | 8.3-8.9 | 2.47-2.65 | 588-597 |
| 654 | phases + holes, chunks on draw-prep | 9.7-10.7 | 2.61-2.93 | 532-584 |
| 633, 635 (step 2) | phases + holes, commit threads | 9.1-9.4 | | |

**Synchronous phases don't pay, whichever threads run them.** With ~12 draws a phase (the lead), worker draws at about
twice a normal commit's cost, ~5 µs to start a chunk and ~12 µs of apply a phase, the phase costs what the serial
commit does or more. On the draw-prep threads it is worse: their preparation falls behind (smaller phases, more
dispatch time).

What would remain is the CP committing its share normally, at full speed, while workers commit the draws behind it.
Rough ceiling from these numbers, if the CP takes ~40 % of a phase and workers the rest at today's cost: phase-covered
draws (~55 % of the menu's) 35 % cheaper, ~1.5 ms a frame in the menu, ~2 ms in the wide shot, before the cost of
making the six frequent writes above safe for concurrent readers and of commit threads competing for cores the
draw-prep threads need. Not built.

## Alternative kept in view

The mirror bindings of A1 (big-gains-plan.md) would delete most of the buffer-cache work instead of spreading it.
They are blocked on finding CPU writes to aliased section memory cheaply (write-watch does not work there,
protection costs ~23 µs a fault). If a cheap detector turns up, A1 shrinks stage 3. The two are not exclusive.
