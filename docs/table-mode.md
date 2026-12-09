# Table mode: one resource block per draw instead of per-binding preparation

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

## Risks

- **Shader cache:** table variants are new SPIR-V; the first start after each stage recompiles them (the
  persistent cache holds them after that). Programs and pipelines of the table path need background compilation
  from the start, so a new effect falls back to the normal path for a frame instead of stalling.
- **GPU cost of physical pointers** on NVIDIA: DemonsSoulsPC measured GPU time flat to -0.6 ms with exact format
  specializations; a portable (runtime format decode) program cost +1.2 ms there.
- **Coherence:** the block is a snapshot at translation, the same semantics as today's flattened SRT and stream
  copies. Buffer joins and re-registrations during a draw's lookups invalidate addresses already resolved: the
  registration epoch is checked after the last lookup, and the draw falls back to the normal path when it moved.
