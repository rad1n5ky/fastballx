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
