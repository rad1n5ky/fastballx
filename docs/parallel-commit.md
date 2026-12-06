# Parallel commit (A2, full version): taking the cache work off the command thread

Status 2026-12-05: investigation and design, nothing built. Evidence: the player's captures cap-20261205-213620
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

## Alternative kept in view

The mirror bindings of A1 (big-gains-plan.md) would delete most of the buffer-cache work instead of spreading it.
They are blocked on finding CPU writes to aliased section memory cheaply (write-watch does not work there,
protection costs ~23 µs a fault). If a cheap detector turns up, A1 shrinks stage 3. The two are not exclusive.
