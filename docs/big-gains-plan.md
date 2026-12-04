# Big gains plan: from 10-17 fps in heavy scenes to a stable 60 (2026-12-04)

## What the slow scenes are (the user's match, `work/scratch/profile-b-20261204-081724-408`)

Per 2 s window (`py -3 -I tools/heavy_frames.py <run> 2`), the windows under 20 fps are of two kinds:

| window | fps | command thread (CP) ms/frame | GPU busy ms/frame | GPU tail after CP | bound by |
|---|---|---|---|---|---|
| 226-232 s | 10.5-18.5 | 20-31 | **46-66** | 30-41 | **GPU** |
| 256-266 s | 15.5-17.5 | **51-58** | 16-21 | ~1 | **command thread** |

So both halves need a step change. Halving either one alone leaves the other scene where it is.

**Command thread, heaviest 10 s block (220-230 s): 49.8 ms a frame.**
- Draws: 1,700 a frame at ~10 us each = 17.4 ms.
- Compute dispatches: ~3,200 a frame at ~5 us each = ~16 ms. Of those, the morph shader `cs:0xe2dac2` is ~1,700 a frame.
- The rest is waits, page protection, and a few dispatches that cost 250-640 us each (`cs:0x747e3213`, `cs:0xe2b0a639`).

Over the whole capture, buffer-binding resolution (`RebindBuffers` + `FindBuffers`) is about 20 % of all command-thread samples, and ~29 % of its busy time. Pipeline creation on the command thread is ~9 % (stutter).

**GPU, steady play: 19-21 ms busy a frame on the RTX 3060 Ti**, which is roughly a PS5-class GPU. On the console the same frame fits in 16.7 ms, so everything above ~14 ms is translation overhead. Compute is 55-63 % of GPU time, and one shader, `cs:0x17052baf`, is 5.9 ms a frame. That is 12 dispatches of 18 workgroups each, bound by the latency of a single wave, and Kyty turns its 5,824 guest instructions into ~966,000 SPIR-V words. There is no GPU capture of the 226-232 s scene yet.

## What the other projects show

- **Regaliant** (Demon's Souls, Rust, GPL-3.0-or-later): 40-55 fps in the busiest places on a 5900X + 4090. The speed comes from its design, not the language:
  1. It records sync-free runs of commands on up to ~10 threads in parallel (`par.rs`); each worker records its own Vulkan command buffers.
  2. All GPU work binds one sparse "mirror" buffer over guest memory (`fe2.rs`, `resident.rs`). A binding is an address, with no per-binding cache lookup, buffer joins or per-binding page protection. CPU writes are found by write-watching, and GPU writes go back to guest memory with a scatter kernel at sync points.
  3. Smaller items: video-memory homes for large GPU-written buffers, a translation cache across runs, thread placement on one cache group, and slab allocation of image memory.
- **Upstream KytyPS5** (chenxiao07, Nov 22) added parallel translation (`KYTY_SPECULATE=4`, and "the weave"). It gained 0-10 % on Demon's Souls with 8 threads, because the in-order commit on the GPU thread stays serial and still does all the cache work. Both modes also need 28 GB of RAM or 10 logical CPUs on the performance cores.
- On the same game, Kyty (DemonsSoulsPC, 60 fps on a 9800X3D) and Regaliant are in the same range. Regaliant is not faster because it is Rust. It is faster where its design removes serial work.

**License:** AnyPS5 and KytyPS5 are GPL-2.0-only and Regaliant is GPL-3.0-or-later. FastballX is private research and is never distributed, so the user has cleared Regaliant code for use here. That does not change the rule that no game files are ever committed.

## Decision

We rework the hybrid's GPU front end around Regaliant's two structural ideas, as our own code inside the Kyty tree (C++, patch queue). It is not a fresh Rust front end:

- Kyty already renders MLB correctly: the shader recompiler, texture cache, tiling and formats are tens of thousands of lines. A new front end would start from a black screen and spend weeks getting back to today's image before it could be faster.
- The language buys nothing. The gains are in removing serial cache work and spreading recording over threads, and both can be built in place.
- Each stage below keeps the game playable and is measured on its own, before and after, in the same scene.

### Track A: the command thread (the 256-266 s scenes)

1. **A1. Mirror bindings.** Buffer bindings of draws and dispatches go to one sparse device-local buffer over the guest GPU range, at guest address minus base. That removes `FindBuffer`, `ObtainBuffer`, buffer joins and per-binding page lookups from the hot path. Coherence keeps Kyty's tracker for now (CPU-dirty pages are uploaded into the mirror, GPU-written pages are read back on a CPU fault), then moves to write-watching. Expected: most of the ~29 % binding share of busy CP time, about 50 -> 36 ms in the heaviest block. It is also the precondition for A2, because bindings no longer touch shared cache state.
2. **A2. Parallel recording of sync-free runs.** Split runs between ordering points into chunks recorded on 2-4 workers. Each worker gets its own command buffers and a register-state copy, and chunks are submitted in order. Kyty's draw-prep workers already prepare programs ahead, so this extends them to record. The target is the heavy block under 20 ms on the 6-core 5600X.
3. **A3. Morph-run merging.** Merge a run of `cs:0xe2dac2` dispatches into one dispatch with a per-workgroup table of the moving constant and output slice. That is ~1,700 dispatches a frame becoming a few hundred, and it cuts GPU time too.
4. **A4. Pipeline creation off the command thread.** Every compute pipeline is built ahead on the workers, and the command thread never compiles.

### Track B: the GPU (the 226-232 s scenes, and the 19-21 ms steady frame)

1. **B0. Capture first.** We need a GPU operation profile (`KYTY_GPU_OP_PROFILE`) in the wide shot that drops to 10 fps, so we know what the 46-66 ms are before changing anything. This needs the user in the game.
2. **B1. `cs:0x17052baf`:** 5.9 ms a frame, ~30 % of steady GPU time. Fix the recompiler's code for it: indexed VGPRs as a real array instead of a switch ladder, and the SPIR-V size that follows from that.
3. **B2.** Whatever B0 finds. Likely candidates from Regaliant's notes are GPU reads and writes of system memory across PCIe (imported or shared buffers), and large per-frame copies.

## A1 in Kyty's terms (analysis, 2026-12-04, nothing built)

What a binding costs now (smoke scene, port-notes "Where a draw's 10 us go now"): ~20,000 buffer bindings a
frame, 130-540 ns each in the fast protection state (stream copy of a small CPU-written range 535 ns, cached hit
139, texel 312, written ~2.4 us), ~0.4-0.6 us per buffer of a dispatch. Removing it is worth ~4-5 ms of a 24 ms
command-thread frame here and more in the heavy block.

Pieces Kyty already has:
- A whole-memory upload pass, `BufferCache::SynchronizeBdaBuffers` (programs with address-based access): once
  per sync epoch or per submission (`KYTY_BDA_SYNC_PER_SUBMISSION`), incremental through the fault dirty log
  (`KYTY_BDA_DIRTY_LOG`), uploading every CPU-dirty page of the registered buffers. That is Regaliant's upload
  model, already written and in use.
- A sparse BDA page table (`KYTY_BDA_PAGETABLE_SPARSE=1`, on).

The catch is not the binding side but how CPU writes are found. Kyty finds them by page protection: a page
uploaded by the pass is protected again, and the next game write faults. MLB's per-frame rings (3-17 MiB in the
match) are rewritten every 2-4 frames, so a mirror fed by the pass would fault on every ring page every few
frames, the cost the hot-page experiment ran into (port-notes, "Ring buffers and hot pages"). Today's stream
copies avoid it because a small CPU-dirty read leaves its pages dirty and unprotected. Regaliant has no such cost
because it uses write-watching (`GetWriteWatch`), which Windows offers only for `VirtualAlloc(MEM_WRITE_WATCH)`
private memory. AnyPS5/Kyty map guest memory as a section with alias views, where write-watch does not work.

So A1 is in two parts, and the first decides whether the second pays:
1. **A1a, write-watched guest memory (AnyPS5 + Kyty).** Back the GPU-visible guest ranges with write-watch
   private memory (or keep the section and diff ring pages against a shadow at pass time, as hot pages do,
   which is what cost CP time in run140). Without this, every page-granular upload scheme re-faults the rings.
2. **A1b, epoch-synced bindings.** At the first draw or dispatch of a submission, run the whole-memory pass;
   inside the submission a read binding of a range in a registered buffer is FindBuffer + offset, with no
   tracker query, memo, or stream copy. Written bindings keep today's path (they are ~10 % of bindings).
   Semantics: CPU writes made after the submit reach the GPU in the next submission
   (`KYTY_BDA_SYNC_PER_SUBMISSION`'s rule, already accepted for BDA programs).

Measure before building A1a: the number of distinct CPU-written pages a frame that bindings read (the stream
copies' pages), and their fault rate if protected. If it is a few hundred pages a frame, protection-based A1b
alone may be cheaper than the per-binding path.

## Order of work

The B0 capture (`profile-g-20261204-124624-157`, wide shot at 105-145 s) changed the order. There the command thread spends 4.2 s of every 10 s in direct dispatches:

- `cs:0xe2dac2`: 65,000 a second, 2.4 us each, 1.55 s per 10 s. This is A3.
- Three dispatches that run once a frame and cost 0.6-2.9 ms each: `cs:0xe2b0a639` 2.9 ms, `cs:0x747e3213` 2.1 ms and `cs:0xf5783d3c` 0.6 ms, about 5.5 ms a frame together.

So the order is: A3 first (done, `KYTY_DISPATCH_BATCH`), then the three once-a-frame dispatches, then A1/A2. B1 is parked. The indexed registers of `cs:0x17052baf` span almost its whole register file (bases v0, v24, v48 and v72, stride-3 index), so an array would put nearly every register in memory. It needs a different idea.
