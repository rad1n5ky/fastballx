# Table mode: one resource block per draw instead of per-binding preparation

Status 2026-12-23: buffer tables (stage 1) are off again: constants read through pointers cost the GPU ~1 ms a frame and
the tables no longer save command-thread time (port notes). Image tables and image sets stay on.

Status 2026-12-09: design, stage 0 (census) under way. Replaces the end state of `docs/parallel-commit.md`
(commit workers); see "Why not parallel commit".

## The problem (wide shot, player capture cap-20261209-130150)

The command processor (CP, `Thread_Gpu`) is the frame: 26.5 ms of wall time a frame, idle 0.13 ms, and the game's
frame-to-frame time is the same 26.5 ms (the game waits for its frame's GPU work). The GPU is busy 13.3 ms and idle
17 ms. Per CP frame (medians, `cp-frames.csv`): draw commit 13.0 ms (2,092 commits), dispatch work ~9.5 ms
(`disp.other` 3.6, `disp.rebind` 2.7, `disp.program` 1.1, `disp.emit` 0.9, `disp.bind` 0.7), resolver 1.1,
drawop 0.8, fault handler 0.75, head 1.1. RunStats (hybrid-run259-user): 2,028 draws at 7.4 µs and 7,088
dispatches at 1.2 µs a frame.

The other GPU-stack threads are not the limit yet: the CP recorder is ~57 % in its spin loop and ~16 % in the
NVIDIA driver; the sequencer and the draw-prep threads mostly spin. Game threads are light.

So the wide shot runs at 30 fps because one thread spends ~7 µs preparing each draw. The profile is flat
(`tools/cp_profile.py`): buffer cache ~35-40 % (memo lookups, misses, stream copies, syncs), textures ~10 %,
descriptors and encoding ~10 %, programs ~5 %. Months of single-step trims (memos, runs, certificates) each moved
it by a few percent, because the cost is spread over many structures a draw touches, each touch a likely cache
miss (DemonsSoulsPC's finding: per-draw cost is memory latency, not instructions).

## Why not parallel commit

DemonsSoulsPC's Kyty (`refs/KytyPS5-chenxiao07`, `.claude/skills/ps5-emu-optimization/references/general.md`)
measured our plan's end state: "Render thread split; speculative parallel translation (8 workers)": flat to -15 %,
because only 25-30 % of the work is thread-private (the caches are shared). Our stages 1-5b confirm the pattern on
our side: ~0.3 ms in total. The workers stay useful for pure work (plans, probes), but they cannot take the
commit.

## What worked there: table mode

DemonsSoulsPC (`docs/GPU-DRIVEN-XPR.md` of that tree, sections 3.4-3.14) took its draws to ~1.4 µs and gained
+10-19 % fps in CPU-bound scenes with:

1. **A per-draw block, snapshotted at translation.** Every resource-table slot the draw's shaders read (the
   flattened SRT dwords) and, per buffer, its device address and length go into one block in an upload ring with a
   device address. The shaders read slots from the block and buffers through physical pointers (one level, no page
   table, no dependency chain). Pushed per draw: user data and the block's address.
2. **V# resolution through a direct-mapped cache** (65,536 x 64 B entries), each entry proven by the buffer
   registration epoch of its 4 MiB tracking region, the mapping epoch and a per-region CPU-write generation,
   re-proved on dirty pages. Resolves were ~0.2 µs a draw.
3. **Image sets** keyed by the T#/S# words (LOD-statistics fields masked): a persistent descriptor set of images
   and samplers, validated once a frame (image still registered, same state), bound only when it changes. Layouts
   checked per draw inside a transit group.
4. **Table dispatches** with the same block for compute (+2-4 %), with exact format specializations (the CPU
   checks the V# format/dst_sel per use; a mismatching buffer falls back to a portable decode).
5. Lessons that cost them days: register the buffers first and check the buffer registration epoch after every
   lookup (a buffer join moved an address already written into the block: GPU hangs on first use of an effect);
   key programs by every specialization input (start-instance SGPR); table programs and pipelines compile on their
   own background workers and get their own driver cache; GPU-side reads of guest memory (UMA, no snapshot) are
   wrong because the game rewrites constants after translation.

## What it changes for us

Our draw path already has most of the inputs: the draw-prep workers compute each draw's V# ranges, user data,
samplers and texture memo hashes ahead (P4b), the CP flattens the SRT into an upload (`FlattenedSrt`), cache
buffers and the stream ring have device addresses (`eShaderDeviceAddress`), and the SPIR-V emitter already
loads, stores and does atomics through `PhysicalStorageBuffer` pointers (BDA page-table path). What a draw does
today and what remains in table mode:

| Today, per draw | Table mode |
|---|---|
| FindBuffers, RebindBuffers: per V# a binding memo lookup, a stream copy or a cache buffer, a `vk::DescriptorBufferInfo` | per V#: a direct-mapped resolve to (device address, bytes); stream copies as today |
| PrepareBindings: per T# texture memo / FindImage, view | per draw: one image-set lookup by T#/S# words; the set's images proven once a frame |
| CommitBindings: image transitions per image, descriptor writes per binding, push descriptor set | transitions only when the set's state serial changed; bind the set when it changes; push constants: user data + block address |
| UploadShaderData + flattened SRT upload | one block in the ring (slots + buffer table) |

## Stages (each behind a switch, each with a verify mode, measured in the menu and the wide shot)

0. **Census** (now): a diagnostics build with line tables (`tools/build_kyty_variant.cmd census`,
   `KYTY_CP_DIAGNOSTICS=ON`, `KYTY_DEBUG_LINES=ON`) and `KYTY_CP_COMMIT_STATS=steps`, one wide-shot F12 capture by
   the player. Gives the per-step cost of a draw and a dispatch in that scene, and a CP profile with exact function
   names. Decides what table mode must remove and the expected gain.
1. **Buffers by address in the shader.** A table variant of each program: buffer resources become (address,
   bytes) entries of the block, read and written through physical pointers with the guest's bounds behaviour
   (reads past the range return 0, writes past it are dropped, as the descriptor path's robustness does now).
   The runtime fills the entries from the same resolution as today. Verify: per draw, the entry equals the device
   address of today's descriptor (buffer base + offset) and its range.
2. **Resolve cache.** The V# -> (address, bytes) direct-mapped cache with region epochs, replacing the binding memo
   lookup on the table path. Verify: every hit compared with the full lookup.
3. **Image sets.** Persistent descriptor sets for images and samplers keyed by T#/S# words, frame validation,
   transitions by state serial. Verify: the set's images and layouts compared with PrepareBindings' result.
4. **Table dispatches** (the 7,000 a frame).
5. **Workers fill the block.** The draw-prep workers already evaluate the slots; with stage 1-3 in place the CP's
   share of a draw is the certificate check, the resolves that are not memo hits, the ring copy and the emit.

**Stage 0, menu (hybrid-run412, census DLL, `KYTY_CP_COMMIT_STATS=steps`; timers inflate small steps).** Draws
by why they start, per frame and µs each, with the steps table mode replaces (prepbind + findbuf + images +
buffers + commitbind) against the rest:

| Kind | Per frame | µs/draw | Replaced steps | Rest (emit, programs, vtx/idx, targets, acquire, setup) |
|---|---|---|---|---|
| pipeline change | 403 | 13.0 | 8.3 (prepbind 2.31, buffers 2.41, commitbind 2.15, images 0.91, findbuf 0.54) | 4.7 |
| structure change | 252 | 9.9 | 6.4 | 3.5 |
| instance (new targets) | 122 | 14.4 | 7.5 | 6.9 |
| run continuation | 370 | 4.1 | 2.2 | 1.9 |

About 60-65 % of the time of every draw kind is the per-binding resource work table mode removes.

**Stage 0, wide shot (player census, work/scratch/profile-c-20261209-132159-143, windows 13:23:42-13:24:22,
~310-345 frames per 10 s, diagnostics build).** RunStats: work ops 27.2 ms a frame, draws 19.0 ms (1,754 a frame,
10.8 µs each), dispatches 8.2 ms (6,239 a frame, 1.31 µs each, 84.6 % pure hits = 35.8 % of dispatch time).
Every draw has 4.1 memo misses and 3.9 stream copies. Draws by kind:

| Kind | Per frame | µs/draw | ms a frame | Replaced steps µs | Rest µs |
|---|---|---|---|---|---|
| pipeline change | 610 | 12.8 | 7.8 | 8.5 | 4.3 |
| structure change | 196 | 10.3 | 2.0 | 6.8 | 3.5 |
| instance | 175 | 11.4 | 2.0 | 5.1 | 6.3 |
| run continuation | 645 | 3.5 | 2.3 | 1.8 | 1.7 |

A pipeline-change draw binds on average **20 textures, 11 samplers and 17.5 buffers** (12.6 memo hits, 5.0
misses) and writes 12.4 descriptors. Its texture side alone: texture resolution 2.20 µs, views 1.03, transitions
0.56, plus most of the descriptor build and push (push 1.96, descbuild 0.58, descset 0.57). Its buffer side:
RebindBuffers 2.36 (read hits 0.61, misses 0.98, signatures 0.15).

**Order changed by the census: image sets first.** The textures are the largest single block of a draw, and an
image set keyed by the draw's T#/S# words replaces ~20 lookups, views and transitions with one hash lookup and a
proof, without touching buffer access in the shaders (only the set index of image and sampler bindings changes).
Buffers by address follow.

## Image sets: the proof must be per set, not per binding

Kyty int21 already caches texture sets across frames (`KYTY_XFRAME_REUSE`, `pipeline/textureSetCache.h`,
`drawPrep/xframeReuse.h`) and measured -1.0 % (Sky Garden, 2026-10-07): each reused set is re-proved binding by
binding under the texture-cache lock (`TextureBindingMemo::TryRepeatResolve`: memo tag, registered, no stencil
association or rebind request, resident level, first-page structure version, alias partner), and the views,
transitions, `BindImage` bookkeeping and the descriptor writes all still run per binding. In the wide shot the
current set + history (`RepeatStageTextures`) also mostly miss: per pipeline-change draw, 1.60 set misses against
0.43 hits. DemonsSoulsPC's lesson is the same ("memoizing per-draw results by key: slower"; "hit rate is not
savings"). A set only pays when one O(1) proof replaces all per-binding work.

**The proof: a static-image epoch.** An image is *static* while it is sampled only: registered, fully resident
for the views in sets, not GPU-modified, not a render or depth target, not bound for storage, not CPU-dirty,
maybe-dirty or buffer-modified, no stencil association or rebind request, in its shader-read layout. The texture
cache keeps one counter, `static_epoch`, bumped (atomically: guest write faults mark images CPU-dirty from game
threads) whenever an image that is a member of a cached set stops being static or changes structure:
unregistration, page-version bumps on its pages, CPU-dirty and buffer-modified marks, GPU writes
(`MarkImageGpuModified`, `CommitGpuWrite`), target and storage acquisition, a layout transition away from
shader-read, residency changes, DCC/metadata decisions.

**An image set** is keyed by the draw's programs and their T# and S# words. It holds the resolved bindings
(image ids, descriptions, views), the samplers, a persistent `VkDescriptorSet` with all image and sampler
descriptors of the draw's stages, and the `static_epoch` it was proven at. Built the normal way (full resolution,
then a check that every image is static); used by a later draw while `static_epoch` is unchanged:
- no ResolveTexture, no views, no transitions (static images are already in the shader-read layout), no image or
  sampler descriptor writes: one `vkCmdBindDescriptorSets` when the set differs from the bound one;
- the per-image bookkeeping that must still happen moves to once a frame per set (LRU touch,
  `tick_accessed_last`) — images used by a set this frame are kept alive;
- a set with any non-static image (render targets sampled later, storage images, GPU-written textures) takes the
  normal path; such draws are measured separately.

Shader side: image and sampler bindings move from the push descriptor set (set 0) to their own set (set 2; set 1
is the texture heap), behind a codegen option that is part of the shader cache key. Verify mode: every set hit
also runs the full resolution and view acquisition and compares image ids, descriptions, views and layouts.

Expected (to be checked against stage 0): draws from ~7.4 to ~2-2.5 µs and dispatches from ~1.2 to ~0.7 µs would
take the wide shot's CP from ~26.5 to ~14-16 ms a frame. Its GPU (13.3 ms) then allows 60 fps.

## Image sets as built (`KYTY_IMAGE_SETS`, 2026-12-09)

What was built differs from the plan above in the proof: instead of one global static epoch (which every render
target change would move), each image has two change counters, and a set records its members' values.

- **Push notifications first (dropped).** A change notified every set holding the image. Menu CP 17.36 ->
  19.31 ms a frame: depth and render-target images are held by thousands of sets, so every target change fanned
  out (targets 4.55 µs, post 4.59 µs a continuation draw).
- **Per-image counters.** A structural counter (everything a texture heap's validation reads: registration,
  deletion, rebind requests, stencil association, residency, CPU dirtiness, buffer modification) and a state
  counter (layout/access/stage). A use compares its ~20 members' counters: one load each, no fan-out. A new
  image registration anywhere (`g_image_registry_epoch`) re-proves the set. Verify mode (full resolution
  compared with the set, and every skipped transition checked against `Image::RecordedTransitions`): 0
  mismatches (hybrid-run418, 424).
- **Result (menu, hybrid-run425/427 on vs 426/428 off): draw commit 9.67 -> 9.49 ms a frame (-2 %), p95 game
  frame 20.2 -> 19.8 ms.** About 93 % of stage preparations find their current set; 6 % are refused because a
  binding was not an exact memo answer.

**Why so little: the misses moved.** Census of pipeline-change draws in the menu, sets off (hybrid-run422)
against on (hybrid-run429), µs a draw:

| Step | Off | On |
|---|---|---|
| texture resolution (`textures`) | 2.06 | 1.66 |
| views | 0.86 | 0.04 |
| `images` step | 0.90 | 0.07 |
| transitions | 0.52 | 0.83 |
| run record | 0.87 | 1.14 |
| descriptor build | 0.62 | 0.72 |
| draw total | 12.27 | 11.75 |

Resolution and views disappeared, but transitions, the run record and the descriptor build became slower by
nearly the same amount: without the views, they were now the first to touch each member's `Image`. An `Image` is
about 1 KB; the set check, `BindImage`, the transitions, `ResetBindings` after the draw and the run record each
read or wrote fields on different cache lines of ~20 scattered objects a draw. Caching a step's result only moves
the misses to the next step that touches the object (DemonsSoulsPC: per-draw cost is memory latency).

## Image hot state (dense per-slot records)

The per-draw part of an image's state moves out of the `Image` object into a dense table indexed by the image's
slot (`ImageHot`, `TextureCache::m_image_hot`, `image/image.h`): the two change counters, the binding marks
(`ImageBinding`: bound, target, storage, force-general, rebind request, attachment layout) and the last-use tick.
`Image::binding` and `Image::tick_accessed_last` are references into the record, so every other reader is
unchanged. A slot's record outlives its images; a new image continues the slot's counters (constructor and
destructor advance them), so a set that recorded an earlier image sees the change.

- `ResetBindings` after each draw clears the marks of its bound images on the records, without visiting them.
- A current set's check reads its members' records; the last-use tick is written there; only the once-a-frame
  LRU touch visits the images.
- `BindImage` for a current set's members, and a draw-run continuation's marks (`DrawRunMarkBindings`), write the
  records only.
- Transitions per member instead of per set: a member is skipped when its state counter is unchanged since the
  set's last commit and it is not one of the draw's targets or storage images, now or then. The commit visits
  only the other members (before: all ~20 when any one changed, about half the draws). Binding marks no longer
  advance the state counter (the current marks are read instead), so `ResetBindings` writes nothing else.
- The draw-run record keeps a current set's texture marks in the set (`ImageSets::Entry::run_marks`) and copies
  them while every member still has the structural counter of the set's proof and the state counter it had
  when they were taken. For that the state counter also moves with an image's content serial
  (`NotePossibleWrite`, `AdoptContentSerial`). `KYTY_IMAGE_SET_MARKS_VERIFY=1` takes the marks anyway and
  compares: 0 mismatches (hybrid-run435, 175,000 copies in 10 s; `KYTY_DRAW_RUN_IMAGE_EPOCH=verify` clean too).
- Fix found on the way: releasing an image's page watch (`UntrackImage`, head/tail and chunk untracking) did
  not count as a structural change, although it makes the next use refresh the image
  (`TextureBindingMemo::RefreshIsNoOp`). A set could have skipped that refresh (a later CPU write to the
  released page would then be missed). It now advances the structural counter (and the texture heap epoch).
- Verify (hybrid-run430): 0 mismatches over ~450,000 set uses in 10 s; member transitions skipped 97 % of the
  time (7.5 M skipped, 0.25 M run in 10 s), against 47 % of whole sets before.
- The frame touch: 75 % of set uses are a set's first of the frame (a set is used ~1.3 times a frame), and that
  touch still visited every member (LRU, last-use frame). `frame_accessed_last`, `lru_tick` and `lru_id` moved
  to the record too; `TextureCache::TouchHot` visits an image only when its LRU item must move.
- Draw-run recall found a stage's earlier set in the per-stage texture history, which image sets do not fill:
  recalls fell from ~15,400 to ~1,400 per 10 s and those draws took the full path. Recall now takes the set
  from the image-set table (`DrawRunRecallImageSet`). `KYTY_DRAW_RUN=verify`: 0 mismatches over 588,000 checks
  (hybrid-run443).

**Result.** Census (menu, draw time a frame by kind, hybrid-run444 on with marks verify vs 445 off): 11.22 vs
11.90 ms; continuations 413 vs 365 a frame. Release, alternating (hybrid-run446-449, menu, last 40 s): CP draw
commit 9.39 / 9.24 ms a frame on vs 10.30 / 10.29 off (-10 %); game frame median 16.93 / 16.84 vs 17.29 /
17.31 ms, p95 20.08 / 19.75 vs 21.01 / 21.05 ms. The off path itself is ~0.6 ms slower than before the hot
records (hybrid-run428: 9.66 ms): `Image::binding` is now one indirection away, a second cache line for code
that also reads the image; against that old baseline the gain is ~4 %.

The lesson stands: each removed per-image touch moved part of the cost to the next consumer until all of them
read the dense records. Table mode's remaining per-draw work (descriptor writes, buffer resolution, the emit)
must be judged the same way: by the draw's total, not one step.

## Stages 1 and 3 as built (2026-12-09, not committed, off by default)

**Stage 1, `KYTY_TABLE_BUFFERS=1` (codegen).** Graphics programs with buffers read and write them through
`PhysicalStorageBuffer` pointers taken from a buffer table in their shader data (per buffer: address low, high,
bytes; `BindingLayout::buffer_table_dword`), bounds-checked in the shader. The shader data itself is a stream-ring
upload whose device address is pushed in two push-constant dwords (`shader_data_address_dword`), so these programs
have no Buffers/UniformBuffers/ShaderData descriptors. The first version kept the table in push constants or a
ShaderData binding and hung the GPU in player rendering (hybrid-run495, "Kick failed"); the address version has
reached the menu in every run since (496-509). `KYTY_TABLE_BUFFERS_ONLY=vs|ps|ro|rw` limits it (diagnostic).

**Stage 3, `KYTY_TABLE_IMAGES=1` (codegen).** A graphics program's images and samplers (not one sampling a
texture heap) are descriptor set `2 + binding group` (`IR::ImageTableSet`); set 1 is the heap or an empty layout.
Renderer binding lists carry the set in the binding number's high bits (`EncodeLayoutBinding`), and
`AcquirePipelineLayout` splits them (image table layouts interned per device). `CommitImageTable`: a proven image
set (`pipeline/imageSet.h`) owns a persistent set (`DescriptorHeap::AllocatePersistent`, FREE_DESCRIPTOR_SET
pools), written from the bindings of its last resolution (`Entry::proof`) and bound by handle while the samplers
and, when transitions ran, the members' layouts are those it was written with; otherwise a new one replaces it
(the old one is freed once its tick completes). Stages without a proven set write a per-tick set; a draw-run
continuation binds the stage's last set again. `CommandBuffer::BindImageTable` shadows sets 2-5 per bind point and
drops the shadow at any descriptor command with another pipeline layout (or the first set 0/heap command with
this one), which is when Vulkan may disturb them. `KYTY_TABLE_IMAGES_VERIFY=1` compares every bound table with the
descriptors the stage would write; "ImageTables" line every 10 s.

**Measured, menu (both on vs stage 1 alone).** hybrid-run503 (verify): 217,463 table binds checked, 0 MISMATCH;
78 % of stage commits bind a kept table, 10 % continuations, 11 % per-tick sets (image sets that never prove,
"refused: memo"). Census (hybrid-run509 vs 502, start draws): 10.41 -> 9.94 µs; CommitBindings 1.37 -> 1.00
(descbuild 0.58 -> 0.37, descset 0.24 -> 0.06, writes 5.65 -> 2.44 a draw). Alternating release runs 505-508
(images on / off / on / off): draw commit 9.89 / 9.67 / 10.69 / 10.26 ms a frame, game frame median 17.81 / 17.70
/ 18.63 / 17.85 ms: the ~0.45 ms a frame the census predicts is inside the run-to-run spread.

Stages 1 + 3 together (census, start draw 10.59 -> 9.94 µs) removed the descriptor work; what is left of a start
draw is spread over many steps (buffers 2.06, emit 1.57, prepbind 1.35, commitbind 1.16, runrecord 1.10,
programs 0.79, vtxidx 0.75). The largest is buffer resolution, stage 2's target.

## Stage 2 groundwork: where buffer resolution goes (menu, stages 1 + 3 on)

CP profile with line tables (hybrid-run511, census DLL, `KYTY_CP_SAMPLER=500`, `cp_profile.py --inline`): the
CP is 95 % busy; draws 60 %, dispatches 20 %. No function above ~3 % self. Inclusive: RebindBuffers 15 %
(ObtainReadBindingMemo 10.4 %, of which the memo slot's cache miss at the key check 1.9 %), CommitBindings 7.9 %,
PrepareBindings 7.7 %, PrepareDrawRenderState 7.2 %, ReadyHead 6.9 % (3.2 % waiting for the draw-prep head),
PrepareImageSet 6.3 % (ImageSetMembersHold 3.7 %), DrawRunRecordDraw 5.1 %, RefreshShaders 4.8 %, memcpy 5.6 %
(guest backing reads for stream copies, shader-data vector copies and compares in UploadShaderData).

Memo outcomes (`KYTY_BINDING_MEMO_STATS`, ~17,500 read lookups a frame, draws and dispatches): hits 64.6 %
(stream 31.9, cached 32.7); misses other-key 14.5, signature 12.7, guard 5.1, epoch 3.1. With
`KYTY_BINDING_MEMO_BITS=18` (hybrid-run513-516, alternating) other-key falls to 3.5 % but signature misses rise to
21 %: the colliding keys were mostly ranges the CPU had rewritten anyway. Hits +2 %, frame time within noise. The
misses are CPU-written constants (`KYTY_STREAM_COPY_STATS`: ~3,600 stream copies a frame, 2.9 MB, 80 % of them
<= 256 bytes, ~700 ranges copied twice in a frame); a copy is needed for each, so a resolve cache's ceiling is the
hit path plus the miss overhead around the copy (~1 ms a frame in the menu), not the whole 2 µs a draw.

## Draw runs off with table mode (2026-12-09, the default in `tools/hybrid-env.cmd`)

With stages 1 + 3 on, a draw run's bookkeeping costs more than its continuations save in the menu. Census with
the CP sampler (hybrid-run527, tables on, runs on): `DrawRunRecordDraw` 4.4 % of the CP, 57 % of it in
`DrawRunSetMarks`, which takes each member's mark from its `Image` object again in two of three records ("run
marks copied 121k, taken 254k" per 10 s: a set used once a frame meets changed state counters every time);
recall 0.5 %, `DrawRunKeep` 0.5 %. Per start draw (census steps, pipeline-change draws) runrecord 1.6 µs and
runcandidate +0.5 µs, while 27 % of draws continue.

Menu A/B, release DLL, alternating, last 40 s of each run (`run_summary.py`, CpGaps):

| Runs | Setup | Draw commit ms/frame | µs/draw | Game frame median / p95 | Frames over one vblank |
|---|---|---|---|---|---|
| 517, 519 | tables, runs off | 8.16-8.64, 8.07-8.43 | 8.47, 8.41 | 17.06 / 19.69, 16.97 / 19.68 | 85, 67 |
| 518, 520 | tables, runs on | 9.46-9.58, 8.99-9.18 | 9.60, 9.10 | 17.25 / 20.92, 17.28 / 20.44 | 126, 122 |
| 521, 522, 524 | old default (no tables, runs on) | 9.30-9.97 | 9.36-9.73 | 17.21-17.70 / 20.99-21.21 | 132-162 |
| 523, 525 | tables, runs off | 7.87-8.74 | 8.15, 8.41 | 16.96 / 19.34, 16.77 / 19.15 | 67, 31 |

No "Kick failed", depth clears normal in all. With runs off every draw is a start draw at ~8 µs (census
hybrid-run526, pipeline-change draws): buffers 2.3 (bindings 1.53, FindBuffers 0.41, shader data 0.26), image set
check 1.25, commit binding 0.98, programs 0.45, vertex/index 0.69, acquisition 0.61, targets 0.31.

Open: the wide shot, where draw runs continued 37 % of the draws (cap-20261209-130150). If it loses there, the fix
is a record that keeps the image set entries and their state counters instead of per-member marks.

## Wide-shot census with tables, draw reads, runs off (2026-12-12)

Player's wide shot on the census DLL (`tools/build_kyty_variant.cmd census`, current queue 0001-0006 + 0007 off),
`KYTY_CP_COMMIT_STATS=steps`, `KYTY_CP_GAP_STATS=1`, F12 capture cap-20261212-022631; evidence in
`work/scratch/census-wide-20261212` (logs, capture, DLL + PDB, `cp-profile.txt`, `cp-focus-*.txt`). Census timing
inflates every number (MakeCommitShape 5.7 %, CommitStats ~5 %, XXH3 1.7 % of CP samples are its own); scale by
about 0.75 for the release DLL. `py -3 -I tools/commit_steps.py <stdout.log> --min-draws 1500` (the six blocks with
1,580 draws a frame):

| Draw kind (runs off) | Draws a frame | µs a draw | ms a frame |
|---|---:|---:|---:|
| pipeline change | 897 | 6.58 | 5.91 |
| structure change | 193 | 7.17 | 1.38 |
| instance | 161 | 8.75 | 1.41 |
| shape-equal, no run (runmiss) | 293 | 4.30 | 1.26 |
| dynamic | 35 | 3.91 | 0.14 |

Draw commit 10.09 ms a frame (capture: CP wall 23.4 ms median, commit 12.9, all dispatch phases 6.6). By subsystem:
buffers 2.90, textures/images 1.42, render targets 1.32, descriptors 1.08, vertex/index 0.99, target resolution
("draw runs" group: with runs off `markbindings` is `DrawRunTargets`, `runcandidate` the programs tail) 0.87,
setup 0.70, certificate 0.47, draw command 0.19, pipeline 0.16. Largest steps: `rbbindings` 1.90, `prepstages` 1.32,
`acquire` 0.92, `vertexacquire` 0.60, `markbindings` 0.44, `findbuffers` 0.44.

A pipeline-change draw (7.05 µs, block 14): buffers 1.64 (7.4 memo hits 0.40, 4.3 stream copies 0.79, signatures
0.10), image preparation 1.26 (11 textures from a current image set 1.07, 6.5 samplers), binding commit 1.08
(descriptor build 0.30, member transitions 0.25), vertex/index 0.55, acquisition 0.49 (depth 0.26, colour 0.15),
programs 0.41, emission 0.33, FindBuffers 0.31, setup 0.30, target resolution 0.27. Items: 1.47 targets a draw are
the previous draw's (`target-repeat`), 0.05 looked up; image sets: 93 % of stage preparations are the current set
(515k of 552k in 10 s), slow paths 2 %.

Profile with line tables, `PrepareGraphicsBindings` 13 % of CP samples: `RebindBuffers` 78 % of it
(`ObtainReadBindingMemo` 12.5, `UploadShaderData` 8.6, memcpy 6.7, `NativeStorageBuffer` 5.1, `CopyStreamRead`
3.6), `FindBuffers` 11.5 %. `PrepareBindings` (images) 4.5 %: the set hit path itself (word compare, per-member
serial check, `MarkImageBound`, touches), `ResolveTexture` 17 % of it for the slow 7 %.

What is removable (release estimates):

- **Repeated targets: ~0.8-1.0 ms.** Target resolution plus acquisition (~0.8 µs a draw) are redone for targets
  that are the previous draw's. `KYTY_DRAW_RUN_ACQUIRE`/`_TARGETS` skip them only inside draw runs, which are off.
- **Image-set hit path: ~0.5-0.7 ms.** Already O(members) on dense records (~90 ns a texture, memory latency);
  the members' serial check, marks and transitions are repeated for every draw of a set that did not change.
- **Buffers: ~0.3-0.5 ms.** Stream copies (4.3 a draw) are CPU-written constants and needed; batching them
  (patch 0007) stayed within run-to-run spread; what remains is memo-hit overhead and FindBuffers.

Together ~2 ms a frame. Draw commit alone cannot take the CP (about 20.3 ms in the release wide shot) under
16.67 ms; the other large block is dispatch grouping's hazard index (`disp.other` 4-5 ms, FINDINGS.md).

## Risks

- **Shader cache:** table variants are new SPIR-V; the first start after each stage recompiles them (the
  persistent cache holds them after that). Programs and pipelines of the table path need background compilation
  from the start, so a new effect falls back to the normal path for a frame instead of stalling.
- **GPU cost of physical pointers** on NVIDIA: DemonsSoulsPC measured GPU time flat to -0.6 ms with exact format
  specializations; a portable (runtime format decode) program cost +1.2 ms there.
- **Coherence:** the block is a snapshot at translation, the same semantics as today's flattened SRT and stream
  copies. Buffer joins and re-registrations during a draw's lookups invalidate addresses already resolved: the
  registration epoch is checked after the last lookup, and the draw falls back to the normal path when it moved.
