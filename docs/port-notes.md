# Port notes — boot progress and open problems

Newest first. Evidence lives in `work/scratch/runN/` (not tracked); each entry says which run.

## 2026-12-03 - The scene rendered at 3840x2160; first game patch renders it at 1920x1080 (settable)

**Found.** `KYTY_CP_PASS_STATS` showed the main scene pass (about 800-1,000 draws a frame) at 3840x2160. The GPU is busy
about half of every frame (`profile-a-20261203-150152-938`: 13.0 of 24.7 ms in fast frames, 29.2 of 55.7 ms in 45-70 ms
frames, 60.8 of 149 ms in the slowest), and the game waits for its own frame's GPU work, so GPU time is frame time.
The size comes from a table of nine (width, height) u32 pairs at `0x2d34270`, 1920x1080 to 3840x2160 (dynamic
resolution levels); all readers index it by level (`0x7719c0`, `0x7670be`, `0x7687f5`, `0x770967`, `0x770d21`,
`0x77101d`). Details in the comment of `patches/01.018.000.toml`.

**Patch.** `patches/01.018.000.toml` (the first game patch) sets every row to 1920x1080 as 18 named `u32` entries
(`render_size_N_width/height`). `tools/relink_hybrid.sh` applies it; the relinker writes `run-hybrid/mlb26.patches.toml`
with each value's position in `mlb26.exe`, so the planned in-game settings menu can change the size without
relinking. Boot check (`hybrid-run30`): the scene passes are 1920x1080; only the output and UI passes (3-4 draws) stay
3840x2160, the display buffer.

**Play result** (`profile-a-20261203-152241-362`, the user's session, light timeline mode, against
`profile-a-20261203-150152-938` at 3840x2160; different sessions, and the 4K one also had `KYTY_READ_FAULT_UNOWNED`
on): average 39.7 → 30.7 ms (25.2 → 32.6 fps), median 33.3 → 17.1 ms, p95 83.5 → 50.3 ms, p99 133 → 83 ms. GPU busy
per frame 13.0 → 9.0 ms in fast frames and 29.2 → 17.1 ms in 45-70 ms frames; frames of 70 ms or more 6.8 % → 1.6 %.
The slowest 10 s windows of the command processor fell from 60-111 to 36-43 ms a frame.

**CP side, for the next step** (`profile-b-20261203-145015-312`, CP sampler symbolized with that run's DLL rebuilt in
`work/scratch/dll-145015`): compute dispatches are 30 % of the command processor's samples, draws 24 %. One shader,
`cs:0xe2dac2006a9b042f`, runs ~80,000 times a second in wide shots (6 groups each, 6 buffers that change every time,
3.8 us of CP each, about 3 of every 10 s). Inside `DispatchDirect`: `RebindBuffers` 51 % (buffer lookups and
synchronization), `GetComputeProgram` 21.5 % (SRT materialization, permutation lookup), `CommitBindings` 5.6 %.

## 2026-12-03 - Serving reads of bytes the GPU does not own moves the wait instead of removing it

**Measured** (`profile-b-20261203-145015-312`, 200 s of play, watch with per-instruction totals): block
`0x024d7e0000` cost the main ('host') thread ~14 ms a frame. One read, `mlb26.exe+0x22d8531` at `+0x85f0`, took
20 s of 29 s watched (2,946 faults, ~6.8 ms each); `+0x792d10` at `+0x8536` 14–19 ms each. The GPU-written ranges of
that page are `+0x8550+0x30` (`e2b0a639`), `+0x8680/+0x8770/+0x8860` `+0x34` (`d50b05c7`) and `+0xe0` (`b052f3c8`),
`+0x87a8+0x80` (`fddefe7a`), `+0x87c0+0x10` (`4aefa94b`): those reads touch none of them. The store of 1.0f at
`+0x60` of each record (`0x1802892`, 4,277 faults, 7.3 s) is inside `b052f3c8`'s binding. `KYTY_READ_FAULT_PUBLISHED
=verify`: mostly equal, but 2-byte reads in `0x2496bxxxx` differ (up to 130 per 10 s), so serving published bytes
is not safe in general.

**Tried: `KYTY_READ_FAULT_UNOWNED=1`** (Kyty patch 0001, bufferCache.cpp, default off; needs
`ASTROHYBRID_GUEST_LOAD_FAULTS=1`). A plain-load read fault asks the CP whether its bytes are GPU-dirty
(`m_gpu_modified_ranges`, which is byte-exact), pending publication or side readback, under a GPU image, or exposed
to an unbounded writer; if not, it completes the load from the backing. `KYTY_READ_FAULT_UNOWNED_CHECK=<N>`
compares every Nth with the waited bytes. Result (`profile-a-20261203-150152-938`, 200 s): ~2,100 reads served,
155 checks equal, 0 different (the rule is exact). But the watched wait rose from 32 s to 39 s and the user saw
lower fps: `0x22d8531` fell 20 → 5.9 s, while `0x17ffd89` (`+0x837c`) appeared at 10.9 s, `0x792d1c`
(`+0x8538`) 0.0 → 4.5 s and the store `0x1802892` 7.3 → 12.8 s. Before, the first read's wait published the page
and left it readable, so later accesses in the frame did not fault; now the page stays no-access and the next
access that cannot be served (non-plain loads such as `0x17ffd89`, ~200 per 10 s "not a plain load", and the
store into GPU bytes) waits for the same GPU work. Served round trips also average 0.2–1.7 ms with 15–31 ms maxima
(the CP reaches a service-command boundary late). Left off.

**What would help instead:** the main thread needs this page's GPU result (or overwrites GPU bytes) every frame, so
someone waits for the writer; the wait is the latency from the game's submit to the GPU finishing that dispatch
on a CP-bound pipeline. Next candidates: whether `b052f3c8` really writes `+0x60` (if not, its written range is
too wide and `KYTY_FALSE_SHARING_WRITES` could release the store), and the CP's own per-frame cost (wide-shot
dispatch rebind/materialize/emit), which shortens that latency for every waiter.

## 2026-12-03 - Hyper-V off; the remaining fault cost is CPU and GPU writes sharing 4 KiB pages

**Hyper-V off** (user's change, `bcdedit /set hypervisorlaunchtype off`; `work/scratch/play-novbs`): protection
calls fell from 250–420 µs to 15–33 µs, gameplay windows 24.5–32.6 fps (60 s lines), "stable 30 in many scenes".

**Profile** (`profile-b-20261203-142433-249`, the user's run, mode b so fps numbers are depressed): submits are no
longer a cost (`flush` 0.03–0.12 ms/frame, 72–300 a frame). Per frame on the CP: wide-shot dispatch work
(`disp.rebind` 8–14.5 + `prog.materialize` 3.7–6.7 + `disp.emit` 3–5.5 ms); `protect` 2.6–6.9 ms (inflated by
mode b); in lighter windows `idle` 8–12 ms, the CP waiting for the game. Game threads: write faults 15–22 ms a frame
in several windows, 13–19 ms of it on one 64 KiB block, `0x024d7e0000`, ~3 faults a frame at 4.6–5.5 ms each
(`flush` = waiting for a readback of GPU-owned bytes). `KYTY_READBACK_EAGER_WRITES` did not remove it.

**Who writes it.** FaultMap's `kyty+` is relative to the main executable, i.e. the relinked game: ELF VA = offset
- 0x10000. The faulting stores are game code: `0x17F2892` `mov dword [rcx+rdx+0x60], 0x3F800000` (1.0f) and
`0x17F2ACC` `vmovups [rax+rcx+0x80], ymm0`, into a structure whose address comes from a handle table (hi16 << 32
| lo32). New switch `KYTY_GPU_WRITE_WATCH=<hex>[,…]` (Kyty patch 0001, faultCost.cpp, off by default) prints, per
watched 64 KiB block, each distinct GPU-ownership marking (path, range, last compute shader, call stack) and each
distinct CPU fault (instruction, offset, handler time), plus 10 s counts. First result at the menu
(`hybrid-run25`, `hybrid-run26`): compute shader `0xd50b05c7ca4baf94` (the 1 ms dispatch) binds a 52-byte written
range, `0x24d7e8860 + 0x34`, and the game writes other bytes of the same 4 KiB page (`+0x87d0`, `+0x88c0`, from
`mlb26.exe+0x1802892`). Kyty owns memory per 4 KiB page, so a CPU write to bytes the GPU never touches still
waits for the GPU. Gameplay confirmation: the next `profile-hybrid.cmd b` run with the watch on the eight slowest
blocks.

**Fix direction** (after that run): let a CPU write fault on a GPU-owned page whose GPU-written bytes it does not
overlap proceed without the readback wait (byte ranges are known: the written binding's range), or keep that
small written range out of page ownership. The hybrid bridge already links Kyty's x86 instruction decoder
(`Loader::X64InstructionEmulator`, used by `ASTROHYBRID_GUEST_LOAD_FAULTS`), which gives a store's exact bytes.

## 2026-12-03 - Game threads wait ~1 ms per write fault on GPU-written pages: eager write readbacks on

**First numbers with the tuning** (`work/scratch/play-tuned-1400`, the user's play session, no diagnostics; Kyty's
always-on 60 s `Kyty fault cost` line): gameplay windows at 24.0 and 19.0 fps (the untuned diagnostic capture
showed 8.6–18 fps per 10 s window; not a matched comparison). The same lines show 18–19 write faults a frame at
1,007–1,177 µs each in the handler, 17.9–22.7 ms a frame across game threads (untuned: 15–23 faults at
130–630 µs).

**Where a fault's time goes** (`profile-b-20261203-133716-702`, FaultMap): 15.1 write faults a frame, 295 µs each,
of which `flush` 252.6 µs. A write to a page the GPU wrote must first read the GPU's bytes back
(`MemoryTracker::InvalidateRegionOnWriteFault` → `BufferCache::ReadMemory`); the faulting thread queues that on the
command thread (`SendCommandSync`), which submits the writing recording and issues a side copy, then waits for the
copy. The command thread is the frame's bottleneck, so the wait grows with its load. The same pages fault again
1–7 frames later (`same page faulted again after`), and the two slowest blocks (`0x020b060000`,
`0x020ce60000`) cost 2.5–5 ms a fault.

**Change** (`tools/hybrid-env.cmd`): `KYTY_READBACK_EAGER_WRITES=1`, `KYTY_READBACK_EAGER_PAGES=256`, Astro Bot's
int22 setting. Write-faulted GPU-owned pages become hot like read-faulted ones; at each submit Kyty appends a copy
of the hot pages their recording wrote, and the next write finds the bytes published (or waits only for that copy,
not for the command thread). `hybrid-run23`: boots, menu at 34 s, no errors. To check in play: the `Kyty fault
cost` lines (faults a frame and µs in the handler) against `play-tuned-1400`.

Also from that line: Kyty measures this PC's tightening `VirtualProtect` at ~250–270 µs a call beyond its pages
("slow level 2") and names the cause: active VBS/Hyper-V (`VirtualizationBasedSecurityStatus=2`). Turning the
hypervisor off (`bcdedit /set hypervisorlaunchtype off`) is an OS choice for the user, not a port change.

## 2026-12-03 - The hybrid ran on Kyty's slow defaults: launchers now apply its preset and Astro Bot's tuning

**Wide-shot attribution** (`profile-b-20261203-133716-702`, the user's capture; `CpGaps`, CP samples windows
012–018, `gpuops`). Wall 83–95 ms per frame, CP-bound:
- `flush` 10.8–11.2 ms/frame from ~850 submits a frame (~13 µs each in `vkQueueSubmit`, win32u/nvoglv64).
  Cause: `MaybeFlushIdleGpu` submits every 8 draws/dispatches whenever the GPU is idle, and with a CP-bound frame
  it always is. `BufferFlush` was 13.6% of CP samples, three quarters of it from dispatches.
- `protect` 7–12.7 ms/frame from only 30–45 calls: 96% of the samples sit in the `NtProtectVirtualMemory` system
  call (`cp_profile.py --raw-leaves`), not a lock. Downgrades are the slow ones (`FaultMap`): read-only 290 µs a
  call, no-access 600–800 µs even for one page, read-write in the fault handler ~30 µs. That is the price of a
  cross-core TLB flush on this PC; only fewer downgrades help.
- `disp.rebind` 12 ms + `disp.emit` 7 ms: one game shader, `cs:0xe2dac2006a9b042f`, runs 2,000–4,000 times a frame
  back to back in the same command buffers (1–10 workgroups each, no barriers between them), ~8 µs of CP each;
  its share of GPU time in the capture (31%) is inflated by the per-op timestamps.

**The bigger finding.** Kyty's release ships `tools/u59-preset.json` (105 switches: CP recorder and sequencer,
draw reuse, program/pipeline caches, deferred re-protection on the upload worker, EOP batching, …) and its code
warns that a start without it runs on "built-in defaults, which are slower". Astro Bot's hybrid
(`refs/pcportastrobot/Run-AstroHybrid.bat`) applies it plus measured settings. MLB's launchers set only 3
switches; the stdout line `Kyty stability switches: KYTY_DEFER_PROTECTS=0 …` showed the defaults.

**Change.** `tools/hybrid-env.cmd` (copied into `run-hybrid/`, called by `play-hybrid.cmd`, `profile-hybrid.cmd`;
`hybrid_smoke.sh` reads the same lines): `KYTY_LABEL_MODE=split`, `KYTY_HANG_WATCHDOG=0`, then Astro Bot's
`KYTY_SUBMIT_MIN_INTERVAL_US=500`, `KYTY_GFX_SLICE_DRAWS=512`, CP/draw-prep priorities, `ASTROHYBRID_OPT_1/2=1`,
`ASTROHYBRID_COMMIT_EPOCH_FASTPATH=read`, `ASTROHYBRID_CACHE_TITLE_ID=PPSA30630` (persistent caches in
`run-hybrid/_PipelineCache`, derived from game shaders: never tracked), process priority above normal, then
`kyty-preset.cmd`, generated by `make_run_hybrid.py` from the preset. Each line keeps a value already set;
`FASTBALLX_KYTY_TUNING=0` gives the old defaults. Not taken from Astro Bot: `KYTY_DISPATCH_OVERLAP=0` (it would
put a barrier between MLB's thousands of small dispatches; set it if the GPU ever resets in a match).

**Result so far.** `hybrid-run20` (empty caches): boots, menu at 88 s, no new errors. `hybrid-run21` (warm
caches): menu at 35 s instead of ~53 s, stadium bake 6 s instead of 15 s; menu frames 40 ms wall with CP commit
8.5–10 ms, `flush` 0.04 ms/frame (81–87 submits). The user reached pitching in a tuned run: "overall FPS seems much
higher already". Still to take: matched `profile-hybrid.cmd a` timelines (pitching, wide) against
`FASTBALLX_KYTY_TUNING=0`. Side effects to watch: `KYTY_PIPELINE_SKIP` skips a draw up to 2 ms while its new
pipeline builds (brief pop-in on a first visit), `KYTY_TEXTURE_SPARSE_RESIDENCY=auto` is on for this 8 GB GPU,
`KYTY_CPU_RESERVE=cp` reserves logical CPUs 2–3 for the command thread.

**Next leads:** the no-access protections (~4–5 ms/frame wide, Kyty's read watchers on GPU-written pages); the
e2dac2 dispatch runs (per-dispatch rebind of the same buffers).

## 2026-12-03 - Compute dispatch flood: new reports, first menu numbers (`hybrid-run18`, `hybrid-run19`)

Two new switches (Kyty patch 0001, both off by default; `profile-hybrid.cmd b` sets them with
`KYTY_GPU_OP_PROFILE=20`, at most 8 captures into `gpuops\`):
- `KYTY_DISPATCH_PROGRAM_STATS=1` (renderCompute.cpp): every 10 s the direct dispatches per compute shader (hash
  as in the GPU op profiler's `cs:` keys), CP time each, workgroups, bindings, share repeating the same resources.
- `KYTY_TEXTURE_UPLOAD_STATS=1` (textureCache.cpp `UploadImage`): every 10 s uploads per guest range, and the
  textures uploaded more than once, with whether CPU or buffer writes made them dirty.

Menu (run 18/19, not the wide scene yet):
- 22,000 dispatches a second from ~41 shaders; one captured frame (`gpuops-1575.csv`) had 4,438 dispatches of
  3–10 µs GPU time each. The GPU is nearly idle; the cost is CP overhead per dispatch (5–25 µs).
- 1,489 of them are Kyty's own detile dispatches (`tiler.detile_image`, one per mip level, 797 of a single
  workgroup) for texture uploads during draw preparation. The game's top shader `cs:0xe2dac2006a9b042f`: 1,162 per
  frame, ~5 workgroups each, 8 µs CP each, issued in runs.
- Uploads: 582 per 10 s (1.2 GiB). Several render targets alias `0x1388420000` (256×512 fmt 7, 768×768,
  1920×1080 fmt 22 and fmt 13), each rebuilt ~6 times a second after buffer (compute) writes to that memory.
  The menu movie's R8 planes (2048×1024, 1024×512) are CPU-written ~2.4 times a second (expected).

Next: the same reports in the wide scene (`profile-hybrid.cmd b`), then decide between (a) batching or cheapening the
game's tiny dispatches and (b) avoiding rebuilds of aliased render-target memory.

## 2026-12-03 - Texture heap: crowd draws stop re-checking 1,024 textures (FPS up, user-confirmed)

**Cause** (Run B CP samples, `tools/cp_profile.py run-hybrid/kyty_gpu.dll <cp files> --focus PrepareTextureHeap
--focus CommitTextureHeap`; output in `work/scratch/cp-profile-pitching.txt` and `cp-profile-wide.txt`). The crowd
T# table has 1,024 usable textures. Every crowd/seat draw (~2,300 a second) visited all of them about four times:
validity check in prepare, LRU touch + bind mark, the same check in commit, and the layout transition plus a
1,024-entry descriptor comparison. Self time sat in `SlotVector<Image>::operator[]`, `TouchImage`, `try_get` and
`Image::Transit`, i.e. cache misses on 1,024 `Image` objects per pass. Prepare + commit were 13.1% + 12.2% of
CP samples pitching and 7.2% + 7.1% wide.

**Fix** (`engine/kyty-patches/0001`, textureHeap.cpp, image.h/.cpp, textureCache.cpp). A heap-only change counter,
`g_texture_heap_epoch`, advances only when an image some heap holds (`Image::texture_heap_member`) changes in a way
the validation reads: layout/access state (`Image::GetBarriers`), unregister/delete, replacement or expansion
(the three rebind-request sites, now regardless of binding), a depth association, CPU-dirty markings
(`NoteDirtySpan`, `MarkMaybeCpuDirty`, `MarkResidencyDirty`) and `MarkBufferModified`. After a full commit
that left every slot current, the heap stores the counter, the texture cache's GC tick and frame. While all three
hold, and no heap image is a target or storage image of the draw (`TextureHeapTargetConflict`, from
`m_bound_images`), the draw just binds the existing set. Kyty's own `ImageStateEpoch` could not serve: render
targets take a new content serial on nearly every draw. Residual (same as the old continuation-draw path): a
heap image replaced by a still-registered alias in the same draw that skipped the bind marks is caught by the next
GC tick or frame.

**Result.** Smoke/play session (`work/scratch/hybrid-run17/stderr-partial.log`, `KYTY_TEXTURE_HEAP_STATS=1`):
302,751 of 334,000 heap binds (90.6%) took the fast path, 909 resolutions, 10 sets written, no errors. The user
played it: FPS higher in both pitching and the wide view, crowd intact. Matched pace-log numbers (Run A, same
scenes) are still to take.

**Next lead (wide view):** ~37,000 compute dispatches a second (`DispatchOverlap`: 364–376k per 10 s), ~4,000 per
frame. `RenderExecutor::DispatchDirect` is 34% of wide CP samples: buffer rebinding 14% (`ObtainBuffer`, stream
reads), compute program lookup 6%, driver calls 6%. Find which programs issue them before changing anything.

## 2026-12-03 - Gameplay with `streamread` enabled

Both captures used `KYTY_CP_COMMIT=streamread`, confirmed by `KYTY_CP_COMMIT: parts 0x4` in stdout. The
launches set `DISABLE_VULKAN_OBS_CAPTURE=1` and `DISABLE_RTSS_LAYER=1`. Kyty's startup log confirmed the
OBS and RTSS hooks were absent. The earlier hooked launch at `work/scratch/profile-a-streamread-20261203-125017-022`
was excluded.

The timeline capture in `work/scratch/profile-a-streamread-20261203-125334-385` used pace logging and GPU
timestamps with both samplers and the attribution probes off. The player reported pitching around 12:54 and
the wide view around 12:56, so the scene windows below are approximate. The player said the wide view felt
about as slow as before.

| Timeline view and pace clock | Frames | Frame p50 / p95 (ms) | CP-to-ready p50 (ms) | GPU busy / starved p50 (ms) |
|---|---:|---:|---:|---:|
| Pitching, 75–104 s | 390 | 58.27 / 133.31 | 54.59 | 26.92 / 26.42 |
| Wide, 155–183 s | 282 | 99.59 / 133.39 | 92.35 | 22.59 / 65.06 |

The diagnostic capture in `work/scratch/profile-b-streamread-20261203-125728-903` added CP accounting,
`KYTY_STREAM_COPY_PROBE=1`, `KYTY_BINDING_MEMO_STATS=1` and the samplers. The built-in CP stack sampler
recorded windows 000–004 through about 50 s, then stopped after a stack-unwind fault (`0xc0000005`). The
game continued and exited normally. The two external 30 s samples, `threads-early-gameplay.txt` and
`threads-later-gameplay.txt`, and the buffer counters survived. The busiest thread used 23.2 s and 26.7 s
of CPU time in those samples. The camera for each diagnostic window is unconfirmed.

| Diagnostic window on pace clock | CP-to-ready p50 (ms) | GPU busy / starved p50 (ms) |
|---|---:|---:|
| Early gameplay, 110–139 s | 58.54 | 27.82 / 29.80 |
| Later gameplay, 197–226 s | 76.62 | 22.64 / 54.84 |

The GPU spent more time waiting for submissions in the later diagnostic window. Use `tools/pace_report.py`
with the archive directories and the pace-clock ranges above to reproduce the timings. A speedup estimate
still needs a matched `KYTY_CP_COMMIT=0` timeline capture with the same camera views and capture settings.

## 2026-12-03 - Compute dispatches drive the rise in wide-shot buffer rebinding

Evidence from `work/scratch/profile-b-20261203-120603-265`. `tools/pace_report.py` reproduces the comparison
with `--scene pitching 119 148 --scene wide 205 233`. Median CP-to-ready latency was 55.73 ms pitching and
108.35 ms wide. Median GPU busy time was 26.85 and 25.81 ms, respectively.

Summing `frames × wall ms/frame` across the `CpGaps` reports places two complete pitching windows at roughly
128–148 s and two wide windows at 208–228 s. `disp.rebind` rose from 2.87–2.94 to 14.97–15.86 ms/frame in those
windows. It includes compute image and local-memory bindings as well as buffers. Nearby `DispatchOverlap`
reports counted 149–164k direct dispatches per reporting window pitching and 371–376k wide. The two counters
use independent windows of about 10 s, so these counts show the change in workload volume.

The Run B CP stacks were symbolized with the profiled `kyty_gpu.dll` and its PDB using `llvm-symbolizer
--relative-address`. Each stack line's count contributes to every matching path below. The denominator is all
CP samples in the indicated windows, and nested rows can overlap.

| Path in the sample | Pitching, windows 012–013 (17,876) | Wide, windows 021–022 (18,335) |
|---|---:|---:|
| `RebindBuffers` | 2,158 (12.07%) | 3,238 (17.66%) |
| ↳ `DispatchDirect` (compute) | 1,377 (7.70%) | 2,594 (14.15%) |
| ↳ `ExecutePreparedDraw` (graphics) | 781 (4.37%) | 644 (3.51%) |
| `ObtainReadBindingMemo` entering `ObtainBufferNow` | 682 (3.82%) | 1,218 (6.64%) |
| Stream copy in `GuestBackingStore::TryReadBacking` | 380 (2.13%) | 816 (4.45%) |
| ↳ Locked `TryTransferBacking` | 260 (1.45%) | 652 (3.56%) |
| `SynchronizeBuffer` | 466 (2.61%) | 451 (2.46%) |

Compute accounted for 239 of the 380 stream-read samples pitching and 683 of the 816 wide. `RebindBuffers`
gets each shader buffer through `NativeStorageBuffer`. After a read memo miss, `ObtainBufferNow` can reserve
space in the stream ring for a read of up to 16 KiB whose tracked pages are CPU-dirty and GPU-clean. The
baseline backing read only tries its lock-free mapping cache for reads up to 256 bytes. The fallback takes
the backing mapping lock, validates the range, then looks up its mappings again to copy the bytes. That
fallback explains the biggest identified increase within the read path. The samples cannot tell how much
comes from more reads, larger reads, lookup work, or lock contention. Texture-heap preparation is a separate
pitching lead (13.13% pitching, 7.20% wide).

The existing `KYTY_CP_COMMIT=streamread` is available in this DLL for a single-variable gameplay test.
It copies fresh bytes from the backing alias, which stays mapped for the store's lifetime, into the same
stream reservation. Only the address translation is cached. The cached mapping must cover the full range.
Kyty checks its generation after copying and repeats the read under the mapping lock on a miss or a racing
remap. The ring commits the reservation only after a successful read. The existing Vulkan buffer-range memo
test passed with `KYTY_CP_COMMIT=0` and `KYTY_CP_COMMIT=streamread`, including the check for fresh bytes
after a write between two stream reads. The eight backing-transfer tests passed too.

For paired timings, use `run-hybrid\profile-hybrid.cmd a` with `KYTY_CP_COMMIT=0` and then with
`KYTY_CP_COMMIT=streamread` on the same DLL. Repeat in alternating order. Use warmed shaders and the same
pitching and wide scenes with both samplers off and capture hooks closed. The variant should print
`KYTY_CP_COMMIT: parts 0x4` in stdout. Use the scene windows from the pace log to compare frame p50 and p95.
In a separate attribution capture, `KYTY_STREAM_COPY_PROBE=1` records attempted read counts, sizes and cycles, and
`KYTY_BINDING_MEMO_STATS=1` records memo outcomes. `KYTY_BUFFER_LOOKUP_STATS` is compiled out of the hybrid
build.

## 2026-12-03 - Run B: buffer rebinding rises in the wide view

Session `profile-b-20261203-120603-265` under `run-hybrid/logs/` (the launcher also archives it after exit).
The player's camera cues started two 30 s external samples, `threads-pitching.txt` at pace time ~118 s and
`threads-wide.txt` at ~204 s. The frame timeline uses trimmed windows within those samples.

| Run B window | Frames | p50 / p95 frame (ms) | CP latency p50 (ms) | GPU busy / starved p50 (ms) |
|---|---:|---:|---:|---:|
| Pitching, 119–148 s | 434 | 66.35 / 83.47 | 55.73 | 26.85 / 29.72 |
| Wide, 205–233 s | 253 | 116.34 / 117.05 | 108.35 | 25.81 / 83.05 |

The busiest thread, which predominantly ran Kyty code, used 23.8 of 30 s CPU in pitching and 27.5 s wide.
In symbolized CP stack windows 012–013 (17,876 samples) and 021–022 (18,335 samples), respectively,
`RebindBuffers` appeared in 12.1% and 17.7% of samples. `PrepareTextureHeap` appeared in 13.1% and 7.2%;
`CommitTextureHeap` in 12.2% and 7.1%; `VirtualMemory::Protect` in 1.7% and 1.0%. These inclusive percentages
can overlap and are not exclusive times; they rank leads, not expected savings. GPU execution barely changed
with the wide view, but the GPU spent much longer waiting for submissions. The capture still had graphics
hooks loaded, and both profilers were active, so don't compare its FPS with Run A. Start by splitting out the
wide-view buffer rebind work (backing-store reads, refresh/upload, and cache hits) before changing buffer
reuse or protection. Keep texture-heap cost as a separate pitching lead.

## 2026-12-03 - Kyty hybrid: first Run A points to CPU-side work

Evidence: `work/scratch/profile-a-20261203-114719-730`. The original pace log was created at 11:47:22.851
local time. The user noted the title screen at 11:48 and pitching plus wide shots from 11:49. The capture
does not identify the exact camera changes, so the gameplay windows below are labeled by pace, not by camera.

| Pace clock (s) | Window | Frames | p50 / p95 frame (ms) | GPU busy / starved p50 (ms) |
|---|---|---:|---:|---:|
| 60–105 | Approximate title screen | 641 | 66.75 / 83.46 | 19.84 / 45.13 |
| 120–140 | Faster mixed gameplay | 319 | 50.27 / 116.57 | 27.47 / 24.12 |
| 180–190 | Slow gameplay | 64 | 133.41 / 244.76 | 38.19 / 92.45 |
| 240–250 | Slow gameplay | 77 | 116.49 / 166.61 | 25.72 / 83.48 |

In both slow windows the GPU spent much more time waiting for submissions than executing work. In the
heavier 10-second CP log windows, draw commits averaged 48–55 ms/frame and protection outside commits
another 10–15 ms/frame. Those stdout windows are not individually aligned to the table. The recorded
`donewait_us` is zero in these slices; this does not rule out other kinds of waits. RTSS and an OBS
capture hook were still injected, so this is a useful diagnostic capture, not a clean before/after baseline.
Next: capture separate camera windows with the overlay/capture hooks absent, then use Run B to attribute
the draw-commit and protection costs. No engine changes were made.

## 2026-12-03 - Kyty hybrid: FPS profiling ready for the first scene-matched run

`run-hybrid/profile-hybrid.cmd a|b` creates a separate log directory per session and archives it after exit.
`tools/pace_report.py` reports frame-time percentiles, flip/submit timing, GPU activity and per-thread waits
for selected scene windows. Both launcher modes and archive creation were checked with a stub executable, not
the game. The report passed its tests and read 35 one-minute fault-cost windows from
`work/scratch/hybrid-user2/stdout.log`: p50 5.72 and p95 19.66 ms/frame for the approximate combined
handler/protect/unprotect cost. These are percentiles of window averages across mixed scenes, can include
overlap, and do not show time on the critical path. No optimization or gameplay FPS result yet.

## 2026-12-03 — Kyty hybrid: crowd and seats missing → bindless texture heap (`work/scratch/hybrid-user2`)

The fly-ball fix held in the user's test. The crowd and the stadium seats were not drawn at all. Their pixel
shaders (`0xcf88ed5aa7622975`, `0x08c919116f8d9bb3`, dumps in `work/scratch/shaderdump`) pick the texture per
wave: a flat vertex attribute holds a packed 16-bit texture index, `V_READFIRSTLANE` takes one lane's, and
`S_BUFFER_LOAD_DWORDX8` reads T# number `key` from a table through the V# at `s[28:31]` (sampler at `s28+96`).
The table has 1,024 entries and more than 255 distinct T#s: a bindless texture heap. Kyty only knew indirect
tables keyed by a material record (it enumerates every T# a draw can reach into its own binding, at most 64), so
it skipped both shaders, and every crowd and seat draw with them.

Kyty now has a real texture heap (`refs/kyty-int21`, `KYTY_TEXTURE_HEAP`, default on, `=0` off):

- Recompiler: such a read (no material record behind the key) becomes a whole-table indirect image
  (`IndirectDescriptor::WholeTable`). The SPIR-V samples `heap[min(key, 1023)]` from descriptor set 1, binding 0,
  an array of 1,024 sampled images (non-uniform indexing). The image's own specialization is fixed (2D, float,
  no conversion), so every heap slot is a self-contained view with its T#'s swizzle.
- Renderer (`pipeline/textureHeap.cpp`): a pipeline whose program samples a heap gets a layout with set 1.
  MLB writes the table anew every frame at another address with the same T#s, so heaps are found by the XXH3
  digest of the table bytes (hashed in place each draw), not by address. A new heap's usable 2D T#s are resolved
  through the texture cache like any binding, and again when an image is replaced or due for a refresh. The
  commit transitions the images, writes a new set only when a view or layout changed, and binds it as set 1;
  replaced sets are freed once the GPU is done with them. Unusable entries (not a 2D float format, invalid) and
  empty slots hold a null texture.
- `stderr` prints the first heap once (`TextureHeap: first heap, T# table at …, N usable 2D textures`);
  `KYTY_TEXTURE_HEAP_STATS=1` prints counters every 2,000 binds.

Smoke runs: run 15 (heaps keyed by address) reached the tutorial game, pitches thrown, no error, but wrote
30,170 sets in 260,000 binds (a new table address every frame). Run 16 (keyed by content): 280,000 binds,
3 distinct tables, 9 sets written, 334 resolutions, no error, gameplay reached. About 2,300 heap binds a second
in the game; each hashes the 32 KiB table, checks and transitions its 1,024 images. The user confirmed in the
game that the crowd and the seats show. The per-draw cost is not measured yet (`docs/fps-measurement-plan.md`).

The recompiler change invalidates the program cache: the first start after it recompiles every shader once.

## 2026-12-03 — Kyty hybrid: tutorial game at 20–25 FPS, crash on a fly ball (`work/scratch/hybrid-user1`)

The user's run went past the menu into the automatic tutorial game and pitched at 20–25 FPS, then ended on a fly
ball. Two separate things were in the logs:

- **A false FATAL report at 45 s.** Kyty's hang watchdog fired on a 6 s shader compile at the menu and walked every
  thread's stack (`hangWatchdog.cpp` `Unwind`, `RtlVirtualUnwind` inside `__try`). A walk through a guest frame
  read `0x2000000008`; AnyPS5's vectored `ReportCrash` sees every access violation before any `__except` and
  printed FATAL (`ntdll!RtlpUnwindPrologue`, watchdog thread 12832, its frame ~0x34000 bytes of arrays), but
  Kyty's `__except` caught the fault and the game ran nine more minutes. `play-hybrid.cmd` now sets
  `KYTY_HANG_WATCHDOG=0`. Side effect to remember: after such a report AnyPS5's `reported` flag is set, so a
  later real fault on another thread sleeps instead of reporting.
- **The real crash** is a Kyty assertion at the end of `anyps5.log`: `image.cpp:752` in
  `Image::CopyImageWithBuffer`, the fallback of `TextureCache::CopyImage`. Two views of the same memory with
  different bytes per texel block (or one block-compressed) reached it; it copies texel for texel and exits on
  such a pair. Fix in `refs/kyty-int21` `textureCache.cpp`: such copies (`CopiesTexelForTexel` false) move the
  source's pixels into guest memory (`MaterializeOwnedBytes`) and mark the destination buffer-modified, so its
  next refresh reads them back in its own layout; `SyncAliasFromOwner` takes its existing partial-owner path for
  them. The first 8 such copies print `TextureCache: … goes through guest memory` with both formats. Smoke run 9
  (`work/scratch/hybrid-run9`) reaches the menu with the new `kyty_gpu.dll`; the fly ball itself needs the user.

## 2026-12-03 — Kyty hybrid: bake in 15 s, main menu at 53 s (hybrid runs 3–8)

**Setup.** `run-hybrid/`: the same eboot relinked with `--frame-red-zone` (`work/scratch/tools/relink_hybrid.sh`),
AnyPS5 for CPU and system services, Kyty int21 (`kyty_gpu.dll`) for AGC/VideoOut through forwarder shims, patch
0002 (`APS5_GPU_ENGINE=kyty`). Run 8 (`KYTY_LABEL_MODE=split`): Lineup intro 38 s, `PM_Main_Alternate` 53 s, so
the bake takes **15 s** (AnyPS5's renderer: ~3 min, run 44). The picture stands still during it (Kyty watchdog:
no flip or submission for 15 s at 37–52 s), then the menu comes.

**Crash fixed: Windows exception frames over the System V red zone.** Runs 3–7 crashed ~10–30 s after the
Lineup intro at `0x2174b1d` (crowd render job `0x2174940`, "Crowd Render CPU" in `0x214a0b0`), reading
`[0 + idx*4]`. The job keeps the counts-array pointer at `[rsp-0x30]`, below RSP. Its output arrays live in
GPU-visible direct memory that Kyty write-protects, so its stores fault into Kyty's handler, and Windows writes
the exception frame below RSP, over that slot. Same registers in every run; the frame variables (run 7,
`APS5_CRASH_STACK_BYTES=0x2000`) held a valid pointer. `--frame-red-zone` fixes it (run 8). AnyPS5's own renderer
avoids faults on guest stores, which is why `run/` never showed it; any future write-protection there would.

**Ruled out.** Label timing (`KYTY_LABEL_MODE=split`, run 4: same crash); file reads refused with
ERROR_NOACCESS into protected pages (staged-read fallback, run 5: never triggered, dropped). The stadium block is
mapped twice on purpose: phys `0x2c4a00000` at `0x1680000000` and at the reserved slot `0x1080000000` (run 6).

## 2026-12-02 — "Lineup intro" = the stadium's first lighting bake, run blocking (runs 25–44)

**What it is.** The same lighting manager as Fastball's walk-up freeze (`refs/fastball/docs/walkup-freeze.md`),
found in the 01.018.000 eboot by its flag values: the bake flags live at `+0xb9c` (Switch `+0xd3c`).
- `0x17ed1xx..0x17ed3e6` is the bake request (Switch `f_70012d1e04`): quick buffer swap through `+0xb98`, force flag
  in `r14b`, `mov dword [rbx+0xb9c], 0xef01` at `0x17ed3a0` (blocking bake); `0xec01` (background bake) at
  `0x17ed4f6` and `0x17ed5cd`.
- The runner (Switch `f_70012e0150`): at `0x17fe78a` `cmp dword [rbx+0x288], 0 ; jne ; or byte [rbx+0xb9d], 2`
  sets bit 9 for a scene's first bake (same `+0x288` as on Switch), and `0x17fed80` `test byte [r14+0xb9d], 2 ;
  jne 0x17fe3e2` loops back through every step in one frame.
- Each step is one heavy graphics submission (run 24: serials 1890/1892/1894/1896, 4–10 s of GPU each). The work is
  compute shader `0x14ad03de00`: 8 outer × 2 × 16 inner iterations per thread (constant buffer `+0x10` = 8,
  `+0x18` = 16, read from the captured request, run 41), ~870 small dispatches per step.

**Ruled out as the main cost** (lineup dispatches per 10 s, normal ≈ 1,800–2,200):
- PCIe: run 39 (`APS5_DIAG_SCRATCH_WRITES=14ad03de00`, every written region in VRAM scratch, no copies) ≈ 2,000–2,300;
  run 40 (`APS5_DIAG_SCRATCH_READS=1` too) ≈ 1,400–2,300. Regaliant's VRAM "homes" cannot help.
- Exact float emulation: run 43 (`APS5_FAST_F32=1`) ≈ 900–3,500 (noisy, no clear gain).
- Overlap: the title puts `CS_PARTIAL_FLUSH` + `ACQUIRE_MEM` and draws after every ~14 dispatches (run 36,
  `APS5_TRACE_OVERLAP_PROGRAM`); patch-0002 work already runs those 13–14 together.
- Nsight GPU Trace (MCP `nsight`) hangs on collection with this process (twice); counters need the driver's
  "allow all users" setting.

**It ends (run 44, ~6 min run).** Presents stop at 28 s; after ~20 ten-second dispatch reports (≈ 3 min of
bake) the game enters `PM_Main_Alternate` and `BootFlowConfig`, then aborts on a new problem:
`AGC graphics: alpha-to-coverage into a component-swapped or packed MRT0 target is unsupported`
(`[videoout] presentation failed`, std::runtime_error, SIGABRT). A pad event (buttons 0x8000) was logged at 34 s.

**Left:** the translated shader itself is ~20–40× slower than the PS5 per step (2.6k guest instructions → 184k
SPIR-V words, 255 registers, ~1 warp per SM for a 21-group dispatch).

## 2026-12-02 — "Lineup intro" freeze: hundreds of serialized slow dispatches (open, cause found)

**Cause (runs 20–24).** Not a hang: the GPU is crawling through batches of compute shader `0x14ad03de00`.
- `APS5_PROFILE_GPU=1` (run 21): from ~35 s the GPU spends 5.6 of every 10 s in `0x14ad03de00` (~1000 dispatches,
  ~4–5.5 ms each), plus ~3.7 s in `staging-in`/`staging-out` copies (~20 GiB each way per 10 s, ~9 MiB per dispatch,
  at PCIe speed). Zero presents. The main thread sits in DrawSync waiting for those submissions.
- `APS5_DUMP_SUBMITS` (run 24, decoded by hand): the batches are serials 1890/1892/1894/1896 at 44/52/62/66 s with
  624/816/528/816 dispatches of the shader. Between two of them there is **only a `SET_SH_REG` of 14 user-data
  registers**: the title leaves them unordered so the hardware runs them side by side. One batch is ~16k
  workgroups (mean 21 per dispatch, 192 dispatches of one group).
- AnyPS5 records a leading and trailing barrier around every dispatch on the graphics queue, so they run one at a
  time. Its dispatch overlap (`80ff4017ee`) only runs on compute rings (`submission.queue != 0` in
  `PacketExecution.cpp`), and even there it refuses address-based/BDA builds and dispatches writing ranges the run
  already writes. This shader is both (it reads its SRT through `s12/s13` and writes the same big buffers every
  dispatch), so enabling the gate on queue 0 alone would not join it. The disjointness rule exists because each
  dispatch copies its whole staged window back.
- One wave is slow too: the inner loops run 16 iterations (constant buffer +0x18, all dispatches) and the outer one
  ≤ 8, ~93k guest instructions per wave in ~5 ms (~100 cycles per guest instruction; estimated 25–30× a PS5).
  `APS5_PIPELINE_STATS=1` (run 23): 255 registers, 312 KB binary, no spills (the `Local Memory Size` of every NVIDIA
  compute pipeline reads 2^36 + spill bytes; this one has 0). The SPIR-V is 184k words, mostly exec-mask selects.
  Shape suggests a runtime texture block encoder (outer loop of mips 8…1, inner 4x4 = 16 texels).
- Ruled out: compile stalls (warm NVIDIA cache: 2–5 ms per big pipeline, run 20), the staging shadow budget
  (`APS5_STAGING_SHADOW_MAX_MIB=1536` cut refusals 5767 → 57 but not the time, run 22), loop bounds.

**Fix direction.** Run a title-unordered stretch of dispatches as one overlap run on the graphics queue too, staging
each guest region once for the run and copying it back once at its end, so disjointness is the title's promise
(as on the hardware) rather than something the driver must prove. Estimated batch time ~0.5 s instead of ~5.4 s.
Making one wave faster needs a GPU profiler (Nsight Graphics) first.

### Earlier findings (runs 6–19)

**Symptom.** About 25–36 s after launch the picture freezes for good (the user sees it too). Earlier loading looks
slow on a first run because every shader is compiled then; a second run reads them from `run/shader_cache`
(run 5: 839 cache hits, 0 misses) and that part is fast.

**Measured.**
- Presents stop (run 6/8 `videoout.jsonl`: last present ~frame 1100–1500), GPU utilization goes to **100 % and
  stays there**, the process CPU drops to ~0.4 core (run 8 `load.txt`). So it is a GPU job that never finishes,
  not a CPU deadlock or file loading.
- Thread dump during the freeze (run 7 `stacks.txt`, cdb non-invasive): `qworker 0x0` waits in the NVIDIA Vulkan
  driver for GPU work; every game thread is parked on a condition; only `NCA::PumpThread` runs.
- The game log's last screen line is `ATT_SCREEN: Lineup intro.`
- Ordered dispatch log (run 9, `APS5_TRACE_DISPATCH_IO=1 APS5_LOG_SYNC=1`): the last submission (2340) is 255
  dispatches of compute shader **`0x14ad03de00`**, a shader used nowhere before that submission. Sizes vary
  (1–101 groups); it samples a 1024x512 f170 and a 256x256 f175 texture and a 1024x1024 f69 surface that reads as
  all zero (`nz=0.00`).
- Its IR (run 10, `ir_final.txt`, `spirv-0-14ad03de00.spv`, `shader_14ad03de00.req`) has no atomics, an outer loop
  (pc 0xb14–0x2300, `for i < N`, N = constant buffer word at +0x10) and two inner loops (pc 0x1794–0x1e4c and
  0x1e58–0x22e8). In the dispatches checked (run 11, `APS5_TRACE_DISPATCH_IO=2`) N is 8, 6, 5, 4, 3, 2: sane.

- Skipping `0x14ad03de00` and 17 other new shaders (run 13, `APS5_SKIP_SHADER_FILE`) moved the stall: the queue
  worker then sat for minutes in NVIDIA's compiler (`nvgpucomp64`) under `CreateComputePipeline` (run 18) on a
  cold driver cache. With the cache warm that compile takes milliseconds (run 20).

## 2026-12-02 — fixed

- **Missing `FRONTEND/` in `run/app0`** → nlohmann JSON `abort()` while loading `FRONTEND/Equipment/MlbEquipment.json`
  (run 1). `tools/make_run.py` now junctions every top-level dump folder it does not copy or rebuild.
- **Texture view past MAX_MIP** → AnyPS5 refused a 1x1 R32G32B32A32_UINT 2D-array T# viewing level 9 of a 1-level
  surface and the process aborted (run 2/3). Patch `engine/anyps5-patches/0001-fix-agc-mip-view-past-max-mip.patch`:
  a view whose levels all have the size of the surface's last level reads that level; errors now print the T# words.
  KytyPS5 binds such views as null.

## Tools added

- `tools/apply_patches.sh` applies the AnyPS5 patch queue in order, skipping patches already applied.
- `tools/symbolize_cdb.py` names AnyPS5 library frames of a cdb dump through the export table and `nm`. Only global
  symbols exist, so a frame inside a static function can get a wrong neighbour name: treat its output as a hint.
- Freeze toolkit: `APS5_VIDEOOUT_TELEMETRY_DIR` (present timeline), `APS5_TRACE_WAITS=1`, `APS5_TRACE_SUMMARY_EVERY`,
  `APS5_TRACE_DISPATCH_IO=1|2` with `APS5_LOG_SYNC=1`, `APS5_DUMP_IR`/`APS5_DUMP_SPIRV`/`APS5_DUMP_SHADERS=<hex>` (IR
  only on a compile: move `run/shader_cache` aside for that run), and
  `cdb -y C:\fbx\run\libs -pv -p <pid> -c "~*kn 40;q"` for thread stacks.
- `ANYPS5_LOG_FILE` appends: delete the old log before a run.
- GPU cost: `APS5_PROFILE_GPU=1` prints `[gputime]` every 10 s (GPU ms by guest program and by command class);
  `APS5_PROFILE_DRAW=1` adds driver phase times, `[buffers] staging` (shadow refusals) and pipeline build times;
  `APS5_PIPELINE_STATS=1` prints NVIDIA's registers/binary size per pipeline (changes the pipeline cache key).
- `APS5_DUMP_SUBMITS=<dir>` saves every PM4 submission (`index.txt` + `submission_N.bin`); type-3 headers decode
  as opcode `(h>>8)&0xff`, length `((h>>16)&0x3fff)+2`. Compute programs are set by `SET_SH_REG_INDIRECT` (0x63),
  so find a shader's dispatches by their user-data registers (`SET_SH_REG` offset 0x240+).
- `tools/symbolize_cdb.py` maps `lib!NID+off` through the Export Address Table (objdump's name-table number is the
  hint, not an address). `agc_compute_pipeline_replay` builds, but needs the `unpatched/` libraries and refuses to
  run without `ANYPS5_ENABLE_SPIRV_TOOLS=ON`.
