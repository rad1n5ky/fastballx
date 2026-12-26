# Kyty switches: measuring, checking and tuning the GPU stack

Environment variables of `kyty_gpu.dll`. The rules for using them are in [AGENTS.md](../AGENTS.md).

**Where they are set.** `tools/hybrid-env.cmd` (copied to `run-hybrid/`) holds the environment of both launchers and of
the smoke script: the required `KYTY_LABEL_MODE=split` and `KYTY_HANG_WATCHDOG=0`, Astro Bot's measured tuning (submit
batching, thread priorities, persistent shader cache under `ASTROHYBRID_CACHE_TITLE_ID=PPSA30630` in
`run-hybrid/_PipelineCache`, never tracked), our own switches, then `kyty-preset.cmd`, which `make_run_hybrid.py`
generates from Kyty's release preset `refs/kyty-int21/tools/u59-preset.json`. Kyty's built-in defaults are its slow
settings. Each line keeps a value already set, so a variable set before the launcher wins.
`FASTBALLX_KYTY_TUNING=0` runs on the built-in defaults. Kyty's own docs list its other switches:
`refs/kyty-int21/docs/` (`EXPERIMENTAL.md`, `CHANGE-CATALOG.md`, `PIPELINE-STUTTER.md`).

**Conventions.** Unless a row says otherwise:

- A switch is off by default and costs nothing while unset. **On** means `hybrid-env.cmd` sets it for normal play.
- `verify` does the work both ways and compares; its MISMATCH (or DIFFER) count must stay 0. It is slow.
- `exit` is `verify` that ends the game at the first mismatch. *Live* switches can be changed while the game runs.
- A named line ("ImageSets" and so on) is printed to stdout every 10 s while the switch is on.
- CP: the command thread. Kyty 00NN: the patch in `engine/kyty-patches/`.

When you add a switch, add its row here, not in AGENTS.md.

## Measuring frame time

| Switch | What it gives |
|---|---|
| `KYTY_PACE_LOG=<file.csv>` | One row per flip: present, reserve, ready, flip/frame submit, CP start, done and done-wait times (µs), GPU busy/idle/starved; plus `<file>.waits.csv`. Separates game time, CP translation and GPU time |
| `KYTY_GPU_TIMING=1` | GPU timestamps per submission (feeds the pace log's GPU columns) |
| `KYTY_FPS_LIMIT_HOTKEY=1` | **On.** Ctrl+F2 turns a frame cap on mid-run; each change is logged as `marker:fps-limit` in the pace log's waits.csv |
| `KYTY_CAPTURE_KEY=1` | **On. F12 performance capture** (below) |
| `KYTY_FRAME_RECORD=1` (`play-record.cmd`) | **Frame recording** (F10) for replays with the game closed (below) |
| `KYTY_RUN_PROFILE=1` (`profile-run.cmd`) | **Whole-run hitch profile** (below) |
| `KYTY_CP_SAMPLER=<µs>` | Samples the CP (copies its stack, unwinds later); writes `cp-sample-*.txt` (`KYTY_CP_SAMPLER_DIR`). `py -3 -I tools/cp_profile.py <the kyty_gpu.dll of that run> <files> [--focus NAME]` gives inclusive/self samples per function. `KYTY_CP_SAMPLER_THREADS=prep1,prep2,prep3` samples the draw-prep workers too (Kyty 0041) |
| `KYTY_CP_GAP_STATS`, `KYTY_CP_COMMIT_STATS`, `KYTY_CP_PASS_STATS`, `KYTY_CP_OP_STATS`, `KYTY_GPU_OP_PROFILE` | Per-phase counters of the CP |
| `KYTY_CP_SLOW_FRAME_MS=<ms>` | With `KYTY_CP_GAP_STATS`: a "CpSlow" line per slow frame (categories against the typical frame). With `KYTY_CP_SAMPLER`: also `cp-slow-*.txt`, stacks of slow frames only |
| `KYTY_GPU_OP_DRAW_STATS=1` | With `KYTY_CAPTURE_GPU_OPS=1` or `KYTY_GPU_OP_PROFILE`: the GPU's counters of each draw in the `stat_*` columns of `gpuops-*.csv` (triangles in and after clipping, vertex and pixel shader runs, samples passed; Kyty 0037). Shows hidden or sub-pixel geometry |
| `KYTY_LEAVE_OUT=<hash>,...` | Leaves out the direct dispatches of these compute programs and the draws with these vertex programs (64-bit hex hashes; Kyty 0048). The picture is wrong; the frame time shows the most that any rework of them can gain. Use it before building one: times stamped per operation (`gpuops`) count waiting that overlaps in a normal frame |
| `KYTY_DRAW_LIST=<file>`, `KYTY_SKIP_DRAWS=<file>` | For replays (Kyty 0066). The first writes the indexed draws of the second pass (`frame,ordinal,index address,index count,instances`). The second drops the draws a file names (`frame,ordinal` lines) before anything is prepared for them, as if the game had not sent them; only their register packets are still read. `KYTY_LEAVE_OUT` drops them late and understates what they cost the command thread. `KYTY_REPLAY_PASS_FRAMES` (8): frames a pass |
| `KYTY_CULL_ALL=<hash>,...` | The draws with these vertex programs run them, then the device discards every triangle (Kyty 0050). Together with `KYTY_LEAVE_OUT` it splits a pass: left out minus this is what vertices cost, this minus normal what triangles and pixels do. A near-empty vertex program (`KYTY_SPIRV_OVERRIDE`) splits the first part again into the program and the fixed path |
| `KYTY_FAULT_COST_LOG=<s>`, `KYTY_FAULT_MAP=1` | Page-fault and memory-protection cost per frame (on every 60 s by default), and which ranges and threads fault |
| `KYTY_PROTECT_SLOW_US=<µs>` | A "SlowProtect" line per page-protection call over the threshold: size, address, thread, lock wait versus the host call |

`tools/thread_sampler.cpp` (built: `work/tools/thread_sampler.exe`) samples from outside every thread using 5 % of a core
or more: `thread_sampler mlb26.exe|pid:N <s> <ms> <out> [<samples.csv> <origin ns> [<stop event>]]` (the optional part:
timestamped samples, used by the F12 capture). `tools/symbolize_cdb.py` names AnyPS5 frames. With samples it also writes
`thread-samples-waits.csv` (what the game's own threads waited for) and `other-programs.csv`: what the rest of the PC used, and
how busy the other half of the command thread's core was. A remote desktop that compresses on the CPU (AnyDesk) costs ~4 ms a
frame: check section 9 of `run_report.py` before comparing two runs.

### F12 performance capture

Captures the scene on screen for 20 s (`KYTY_CAPTURE_SECONDS`): a beep at the start, two at the end, F12 again ends it
early. While capturing a frame costs ~1 ms more. The folder `run-hybrid/captures/cap-<date>-<time>/` gets:

- pace.csv, cp-frames.csv (CP categories and faults per frame), counters.csv (profiler events and waits per frame);
- timestamped CP stacks and samples of the busy threads (`run-hybrid/tools/thread_sampler.exe`);
- with `KYTY_CAPTURE_GPU_OPS=1` (**on**), GPU time of 6 consecutive frames every 2 s (`KYTY_CAPTURE_GPU_OPS_FRAMES`),
  alternating per pass and per draw/dispatch (so per shader);
- lockstep-reads.csv: sequencer stops on GPU-touched memory, with what first marked the page;
- slow-faults.csv: page faults that took `KYTY_CAPTURE_SLOW_FAULT_US` (500) or more: time, thread, address, the game code
  and its callers, how it waited, and the last GPU mark of those bytes with the compute shader before it (section 8 of
  `run_report.py`).

`py -3 -I tools/capture_report.py <folder or latest>` explains the slow frames (stages, cadence, what grows).
`KYTY_CAPTURE_AT=<s>` starts one capture unattended (agents' smoke runs). Spec: Kyty `src/common/perfCapture.h`.

### F10 frame recording (Kyty 0034, [frame-replay.md](frame-replay.md))

F10 (or `KYTY_FRAME_RECORD_AT=<s>` for smoke runs) writes the next `KYTY_FRAME_RECORD_FRAMES` (8) frames to
`KYTY_FRAME_RECORD_DIR`. The player (`tools/replay.sh`) takes `KYTY_REPLAY_SECONDS`, `KYTY_REPLAY_LOOPS` and
`KYTY_REPLAY_CSV`; `KYTY_REPLAY_OVERLAP=1` lets frames overlap as in the game (Kyty 0039); `KYTY_REPLAY_GPU_BYTES=0`
for recordings from before 2026-12-25 whose GPU hangs or whose pictures are compared (Kyty 0051, 0065);
`KYTY_REPLAY_REWIND=0` starts each pass with what the GPU wrote in the last one, as before Kyty 0065.

### Whole-run hitch profile

One capture from launch to exit (`KYTY_RUN_PROFILE_DIR`, else `<capture dir>/run-<date>-<time>/`).

- **A hitch** is a game frame time (framesub to framesub, not the vblank-stepped presents) of at least 1.4 x the pace and
  the pace + 8 ms. The pace is the mean of the last 61 frames, clipped at 2.5 x their median;
  `KYTY_RUN_PROFILE_HITCH_MS` fixes a threshold.
- **Files:** windows.csv lists the hitches, one baseline frame a second and the F12 marks (F12 marks the last 3 s instead
  of ending the capture). The thread sampler runs the whole run (5 ms) with an 8 s ring and writes only those windows'
  samples; counters.csv has only those frames, counters-10s.csv 10 s sums. bakes.csv: every bake of the stadium's lighting,
  blocking or in the background, and the game code that asked (`tools/bake_watch.py`, started by `profile-run.cmd`).
- **Report:** `py -3 -I tools/run_report.py <folder or latest>`: hitches by cause and time lost, each hitch's stages, CP
  categories, counters, guest waits, busy threads and CP functions, the timeline, the steady cost.

## Work and memory censuses

| Switch | What it gives |
|---|---|
| `KYTY_RUN_STATS=1` | Every 10 s: runs of draws/dispatches between ordering points (count, share of time by length), the ordering points a frame, and which shared-state side effects (memo misses, stream copies, buffer syncs, image lookups/uploads, layout changes) each draw and dispatch had. For [parallel-commit.md](parallel-commit.md) |
| `KYTY_RUN_TRACE=1` | While an F12 capture (or `KYTY_CAPTURE_AT`) runs: one 16-byte record per CP op (start, duration, class, name, shared-state events) in `<capture>/run-trace.bin`; ops are timed only then. `py -3 -I tools/run_trace_schedule.py <capture>` replays the frames on 1-6 simulated recorders ([command-processor-rework.md](command-processor-rework.md), gate 1; `--stops strict,nomirror,worker,none` picks which shared-state events stop a chunk, `worker~written epoch` removes one) |
| `KYTY_RUN_STOP_STACKS=<prefix>` | With `KYTY_RUN_STATS=1`: the stacks of the stop events in draws and dispatches, to `<prefix>-<event>.txt` for `tools/cp_profile.py` (`parallel-commit.md`, "Stage 5 census") |
| `KYTY_STREAM_COPY_STATS=1` | Every 600 frames: the read bindings' stream copies (CPU-written data the GPU reads) by size, page and 1 GiB block of guest address |
| `KYTY_SUBMIT_STATS=1` | Every 10 s: guest graphics/compute submissions a second and their size. Each `MapDirectMemory` also prints a "DirectMap" line (address, size, physical, CPU/GPU protection) |
| `KYTY_STREAM_RECHECK_STATS=1` | Stream copies ended by an epoch advance (same tick and signature), timed against a byte recheck of the guest bytes, and whether those bytes changed ("StreamRecheck"). Hashes every stream copy while on (~1 ms a frame). Menu: recheck ~145 ns vs copy ~110 ns, so no recheck certificate |
| `KYTY_TEXTURE_HEAP_STATS=1` | Texture heap counters every 2,000 binds (crowd/seat bindless heap). Without it the log still names each new largest table, tables read back after GPU writes, and tables that could not be read (first 4 each) |
| `KYTY_BUFFER_LOOKUP_STATS=1` (or `keys`) | Only in a diagnostics build (`KYTY_CP_DIAGNOSTICS=ON`, e.g. `tools/build_kyty_variant.cmd diag`): cost per V# binding by outcome and the other binding parts ("BufferLookup"); `keys` also counts distinct keys per frame and written ranges per recording (repeats) |
| `KYTY_DISPATCH_HOLD_LOG=<n>` | After n dispatch holds, 400 of them are printed: what ended each and its jobs by step and program ("HoldLog", Kyty 0051) |
| `KYTY_DRAW_PREP_PHASES=1` | Every 10 s: where the draw-prep helpers' time goes per draw ("PrepPhases"), and the draws that took over 20 µs, which the command thread waits for ("PrepLong": number a frame, share not running, steps, programs) |
| `KYTY_SRT_TRACE_STATS=1` | Every 10 s: refreshes of shader resources served from a recorded trace and those walked the slow way, with time, reason and program ("SrtTrace 10s", Kyty 0075), and the memory the traces take |
| `KYTY_UNOWNED_READ_STATS=1` | Every 10 s: checks whether memory Kyty does not manage can be read, µs each and the longest, by the way Windows was asked ("UnownedReads", Kyty 0074) |
| `KYTY_OP_MEM_TRACE=1` (`play-memtrace.cmd`) | An F12 capture also writes `op-memory.txt`, the guest memory every op of 3 frames in 120 touches (traced frames are slow). `tools/hold_sim.py` replays it through the dispatch hold's rules (what ends holds, dependent layers), `tools/op_reorder_sim.py` asks how far chosen programs' dispatches could be deferred |
| `KYTY_GUEST_CALLERS=<file>` | Which game code sends the draws and dispatches (Kyty 0065): every 5 s the file is rewritten with kind, index count, calls and the return addresses (relative to the executable) of the calls since the last time. Costs time on the game's threads |

## After a device loss

A draw with impossible counts is the first thing to rule out: `KYTY_INDIRECT_VALIDATE=2` prints indirect draws whose
counts no real draw has, with the CPU's and the GPU's copy of the record, and leaves them out (Kyty 0065; it waits for the
GPU at each, so a race may hide). `=1` prints the first 256 indirect draws. `KYTY_GPU_BREADCRUMBS=1` prints the operations
the GPU had not finished.

`run-hybrid/_device_fault.nv-gpudmp` holds the driver's dump (copy it before the next loss). It names the shader without
any switch:

1. Write the file again without its first 56 bytes (Vulkan's own header).
2. Nsight's MCP server: `gpu_crash_debugging.write_json_report` on that copy. It gives the fault (address, kind), and the
   shader's type, size, hash of the driver and the place in its code.
3. `KYTY_FIND_DRIVER_SHADER=<hash>[,...]` with `KYTY_PIPELINE_PREWARM_COMPUTE=1` in a run to the menu (Kyty 0053): builds
   every recorded compute pipeline once more into a cache of its own and prints "Driver shader ... is compute program ..."
   for the ones that hold the hash. Compute programs only so far. Slow: for such a run alone.

## Finding wrong pictures and wrong data

| Switch | What it gives |
|---|---|
| `KYTY_BUFFER_WATCH=<hex address>` | Which programs read or write a guest buffer (Kyty 0032) |
| `KYTY_MEMORY_PEEK=<hex address>,<bytes>[,<s>]` | The bytes at an address, read as the game would read them, every 10 s (Kyty 0032) |
| `KYTY_ZERO_STRIDE_LOG=1` or `<program hash>` | Which buffers of a program were folded to zero (zero stride, nulled, zeroed by the activity proof), with where each descriptor comes from; a hash also prints the user data and all-zero descriptors. `KYTY_ZERO_STRIDE_DUMP=1` adds that program's small constant buffers (Kyty 0032). A/B checks: `KYTY_ACTIVE_SOURCES=0` turns the activity proof off, `KYTY_ACTIVE_USER_DATA=0` and `KYTY_ACTIVE_BUFFER_CONDITIONS=1` undo Kyty 0024 and 0025 |
| `KYTY_STREAM_DEFER_CHECK=1` | With `KYTY_STREAM_COPY_DEFER` (preset): the CP also copies each deferred stream copy at its draw, and the recorder compares it with the bytes it copies later. A "StreamDeferCheck" line per changed copy (address, size, first changed dword; first 64). A change means the game rewrote memory a draw reads after the CP prepared it (port notes 2026-12-21, Kyty 0025) |
| `ASTROHYBRID_GUEST_PATCH=<program hash>@<pc>=<word>[,...]` | Replaces words of one shader's guest code before translation, to switch one step of it off and look at the screen. That program bypasses the shader cache (Kyty 0032) |
| `KYTY_SPIRV_OVERRIDE=<dir>` | A program's SPIR-V is taken from `<dir>/<program hash>.spv` when that file exists (Kyty 0045), to time or look at an edit by hand without a build: `tools/progcache.py extract`, `spvtool dis`, edit, `spvtool as`, `spvtool val`. The shader cache keeps the translator's version |
| `KYTY_CFG_FALLBACK_LOG=1` | With `KYTY_PROGRAM_CACHE=0`: each program whose control flow did not structure (dispatcher fallback), and why |
| `ASTROHYBRID_SHADER_DUMP=<hash,...>`, `ASTROHYBRID_SHADER_DUMP_DIR=<dir>` | With `KYTY_PROGRAM_CACHE=0`: dumps those programs' guest code |
| `KYTY_READBACK_SIZES` | **On** (`256x512` is the skin tone palette). Images of the listed sizes are written back to guest memory after each GPU write, for tables the game's CPU copies from GPU-made images (they read zeros otherwise) |
| `KYTY_AUTO_IMAGE_READBACK=1` (`play-rtts-diagnostic.cmd`) | Experimental (Kyty 0027): watches GPU-written colour images and copies one back when the game's CPU first reads it; "Image CPU read:" lines |

## On in normal play

| Switch | What it does |
|---|---|
| `ASTROHYBRID_PAD_PREFER=auto` (or `ps`, `xbox`, `switch`, `generic`; built-in default: off) | Which controller the game gets (`controller.cpp`). `auto`: the one last connected or used (a button; since Kyty 0068 also a stick or trigger moved half its way). Off: the first one Windows lists, for good, so an idle virtual pad of a remote desktop blocked the real one. stderr names every pad and "controller N is player 1 now"; the pad that takes over buzzes (not a PlayStation one). To test without a pad: `tools/xpad_test.py` plugs in a virtual Xbox pad that plays a list of inputs and prints the rumble it gets; `SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS=1` lets the game read pads without the focus |
| `KYTY_PAD_VIEW_TOUCHPAD=1` | Kyty 0068 (`hostInput.cpp`): on a pad without a touchpad (Xbox), View/Back clicks the touchpad's left half, as Backspace does. 0: Kyty's default, tilt while held |
| `KYTY_PRESENT_WHEN_READY` (live, built-in default 1; `=0` off) | Kyty 0063 (`videoOut.cpp`): a finished picture is shown at once, but not sooner than 1/60 s after the one before. 0: it waits for the next step of a fixed 60 Hz clock, so a frame that takes 17 ms is shown for 33. Only without a frame cap and with `KYTY_GPU_PRESENT_MODE` unset (immediate) |
| `KYTY_SHADER_STEP=1` | Kyty 0043, [shader-startup.md](shader-startup.md): the game waits at start behind "Compiling shaders" until the shaders and pipelines recorded by earlier runs are ready; all cores work on it. "Shader step". Goes on after `KYTY_SHADER_STEP_STALL_S` (60) without progress. When most of the driver cache belongs to older builds, leaves `<title>.refresh`, and the next start fills a new cache |
| `KYTY_PIPELINE_JOURNAL_RETARGET=1` | A recorded pipeline whose shaders came out differently in this build is rebuilt with today's shaders and their layout (Kyty 0043). "Pipeline journal: replay" (built, with new code or layout, repeats) |
| `KYTY_DISPATCH_GROUP_ASYNC=1` | Kyty 0043: a grouped shader variant nobody recorded yet is built in the background with its pipeline; its dispatches run one by one until then. 0: on the command thread (deterministic, for tests) |
| `KYTY_CPU_RESERVE=cp` | The command thread gets one processor core to itself; every other thread keeps off it (`common/cpuPlacement.h`). "Kyty CPU placement". It is the core Windows prefers least, where the fewest other programs run (Kyty 0071). `KYTY_CPU_RESERVE_CORE=<logical processor>` (live) picks another |
| `KYTY_CPU_RESERVE_IDEAL=1` (default; Kyty 0044) | The command thread prefers its core's first half. 0: Windows picks one by the number of threads started before, so any change can move it to the slow half (0.9-1.6 ms a frame): only for comparisons |
| `KYTY_SRT_TRACE_TABLE=1` (live, built-in default) | Kyty 0075: every shader plan keeps its recorded resource traces in a place of its own (per thread). 0: 4,096 places shared by a hash, where two plans of one scene can evict each other at every draw |
| `KYTY_UNOWNED_READ_CHECK=1` (live, built-in default) | Kyty 0074: whether a page Kyty does not manage can be read is asked from the working set (0.7 µs). 0: `VirtualQuery`, which walks the whole run of equal pages under the process's memory lock (8-10 µs) |
| `KYTY_DISPATCH_HOLD=1` (or `verify`; live) | Grouped dispatches of a serial chain stay pending across the work between two characters (draws without a pixel shader, labels, image dispatches), so every character's cloth runs in the same GPU steps; shared scratch buffers get private copies (`renderer/dispatchHold.h`, `tests/DispatchHoldTests.cpp`). "Kyty dispatch hold" (holds, jobs, groups, private copies, what ended them) and "met by" (which program met which held one). `KYTY_DISPATCH_HOLD_LEVELS=0` (live; default 1, Kyty 0036): the older placement, which could run the characters' chains one after another. Player A/B: `tools/play-hold-ab.cmd` |
| `KYTY_DISPATCH_HOLD_RETRY_MS=250` (live) | Kyty 0073: a program whose job ended a hold it had joined freely is recorded at once for this long, then joins freely again (twice as long each time it clashes right away). 0: for good, as before 0073. -1: every program is out from the start, only for comparisons. "N jobs kept out" in "Kyty dispatch hold" |
| `KYTY_DISPATCH_AHEAD=1` (or `2`/`verify`; live) | Hair is built before the draws, every piece in private memory, in a command buffer submitted right before the current one (`renderer/dispatchAhead.h`, `tests/DispatchAheadTests.cpp`). A program goes ahead only after 32 of its pieces, recorded both ways, compared equal. "Kyty dispatch ahead" (ahead, in place and why, written back, compared). `2` with `KYTY_DISPATCH_AHEAD_KEEP=1` compares every piece (the whole check runs on a frame recording). `KYTY_DISPATCH_AHEAD_MB` (256): the private memory. Player A/B: `tools/play-ahead-ab.cmd` |
| `KYTY_DISPATCH_RUN_OPS=1` (or `verify`; live) | Kyty 0041: the sequencer sends consecutive morph jobs as one op (up to 64, `CpSeq::DispatchRunOp`) and reads their descriptor tables while it parses; the CP checks the run once and appends the jobs (`RenderExecutor::AppendDispatchRun`; wide shot: CP -0.9 ms a frame). A job it refuses takes the normal path. Needs `KYTY_DISPATCH_RUN_PREP=1`, `KYTY_DISPATCH_BATCH=1`. "DispatchRunOps" |
| `KYTY_DISPATCH_GROUP_INDEX=bucket` (or `verify`) | The pending dispatch groups' memory index in 64 KiB buckets instead of sorted ranges (wide shot: CP -0.7 ms a frame). `verify` needs `KYTY_DISPATCH_GROUP_STATS=1` to print its line |
| `KYTY_GPU_WRITE_LOG=1` (or `verify`) | Kyty 0040: the buffer cache's GPU-write times (write ticks) in flat arrays (`WriteTickLog` in `writeTickMap.h`, `rangeMaxMap.h`) instead of a `std::map`; exact repeats dropped. "GpuWriteLog" (marks, repeats, merges, entries) |
| `KYTY_WIDE_ACCESS=15` (0 off; bits 1 loads, 2 stores, 4 8-byte pieces, 8 small formats) | Kyty 0038: shaders read and write records of two to four words in one or two accesses instead of one per word (close-ups -8 % a frame). Changes the shader cache key. `KYTY_WIDE_ACCESS_LOG=1` prints the shape of each access as programs are translated. After touching it: `shader_recompiler_compute_tests --buffer-records-only` and `--cases-only` |
| `KYTY_CONSTANT_BASE=1` | Kyty 0045: constant buffers are bound at aligned addresses only (the few that are not get an aligned copy, `BufferCache::AlignConstants`), and the run-time offset is taken out of the shaders as they go to the driver (`spirvConstantBase.h`, `spirv_constant_base_tests`), so it reads constants inside instructions instead of holding each in a register. The shader cache stays valid, the driver compiles its pipelines anew. "Kyty constant base" every 65,536 copies |
| `KYTY_UNIFORM_VIEWS=1` | Kyty 0049 (`BindingLayout.cpp`, `UniformBufferResources`): a buffer that a graphics program only reads, partly at fixed offsets (4 reads or more) and partly in other ways, is bound twice; the fixed reads take a uniform view, the others the storage view. Before, one read of another kind put them all on the storage path. Needs `KYTY_UNIFORM_BUFFERS=1` and buffer tables off. Changes the shader cache key. After touching it: `shader_recompiler_compute_tests --cases-only` and pictures of a replay (compute programs never get the second view) |
| `KYTY_CONSTANT_LOOPS=1` | Kyty 0055 (`FindConstantLoops`, `spirvEmitterAnalysis.cpp`): a compute shader's loop whose number of passes follows from constants (at most 64) branches without a vote over the wave, and a small one is unrolled by the driver (the lighting average after each pitch: 2.4 times faster). Changes the shader cache key. `KYTY_CONSTANT_LOOPS_LOG=1` names each program with such loops as it is translated. After touching it: `shader_recompiler_compute_tests --constant-loops-only`, and `--cases-only` with the switch on |
| `KYTY_GATHER_WRITES=1` | Kyty 0046 (`spirvEmitterGather.cpp`): a lane-local compute program of one wave a group whose lanes each write several records of a buffer in a loop keeps them in workgroup memory (at most 20 KB a group) and writes them out at its end in memory order. The hair simulation only, so far. Needs `KYTY_LANE_LOCAL=1` and `KYTY_WIDE_ACCESS` with bits 2 and 4. Changes the shader cache key. `KYTY_GATHER_WRITES_LOG=1` names each program as it is translated. Not covered: a program that reads the same memory back through another descriptor. After touching it: `shader_recompiler_compute_tests --gather-writes-only` (random strands, checked against the CPU) |
| `KYTY_HIDDEN_VERTICES=1` (or `verify`) | Kyty 0047 (`renderer/hiddenVertices.h`): of a mesh drawn twice in a row, depth first and then EQUAL, the second draw draws only the triangles the first one left visible (hair close up; pieces of 100,000 vertices, and small ones near them). Pairs are learned, then checked on the GPU: "Hidden vertices: programs ... approved" in the log, with the pixels checked and the ties (a few percent at most). `verify` checks forever, leaves nothing out and prints totals every 10 s. Uses ~85 MB of video memory from the first such pair on. After touching it: `hidden_vertex_program_tests [file.spv...]`, and pictures of a replay |
| `KYTY_STRIP_MESH=1` | Kyty 0050 (`pipeline/stripMeshProgram.h`): a direct, non-indexed triangle strip or list of 3,000 vertices or more, one instance, 1 or 4 samples, runs as a mesh program made from its vertex program's SPIR-V, and triangles that can touch no sample are left out. Order, primitive numbers and outputs stay. Needs mesh shaders and subgroups of 32 lanes; a program with more than one 32-bit attribute, memory writes or outputs the rewrite does not know stays a vertex program. "Strip mesh: shader ... made" in the log. The device's draw counters (`stat_*`) read zero for these draws. After touching it: `strip_mesh_program_tests [--out <dir>] [file.spv...]`, and pictures of a replay |
| `KYTY_SUBMIT_BUSY_US=2000`, `KYTY_SUBMIT_BUSY_DEPTH=2` (live) | Kyty 0051 (`graphicsRun.cpp`): while the GPU has at least DEPTH earlier submissions unfinished, optional submits keep this far apart, and the end of a guest command list submits nothing when the next list of the same frame is waiting. What is held goes out before the CP sleeps, waits, runs a service command or changes queue. 0: off, one submit per list. Needs `KYTY_SUBMIT_MIN_INTERVAL_US`, and `KYTY_WRITE_FAULT_UNOWNED=1`: without it one batter got 1.7 ms slower |
| `KYTY_WRITE_FAULT_UNOWNED=1` (live) | Kyty 0051: a plain store of the game's code (up to 32 bytes) to a page the GPU owns is done by the CP, in guest memory and in the GPU's buffer, and the game thread goes on after ~10 µs; the page stays protected. Before, it waited until the GPU had caught up. A page's stores are served until they cost as much as the last wait on it (`cache/storeBudget.h`, `store_budget_tests`), so loops that fill a page still wait once. "Kyty write-fault unowned" every 10 s (served, and why others waited; `burst`: waiting was cheaper). `KYTY_WRITE_FAULT_UNOWNED_LOG=<n>` prints the first n stores that were not served. Decoder check: `amd_cpu_emulation_tests` |
| `KYTY_DISCARD` (live, built-in default 1; `=0` off; `=2` checks only) | Kyty 0058 (`cache/bufferCache.cpp`, `DiscardMemory`): when the game frees a block of its heap (game patch `heap_free_advise_*`, `madvise(..., MADV_FREE)`), the bytes the GPU wrote there are dropped instead of being copied back when the block's next owner writes to it. Exactly the freed bytes; the pages are released at the first CPU access. Since 0059 a free also takes its bytes out of the eager copies (`KYTY_READBACK_EAGER`) under way, and the game also announces its emptied frame memory (game patch `frame_memory_advise_*`). "Kyty discard" every 10 s: blocks freed, how many of whole pages, MiB dropped, the CP's time, accesses that did not wait, early copies stopped and shortened. `=2` drops nothing and names every read of bytes that were freed and not written since (there should be none). `KYTY_TEST_DISCARD=<n>` (test only, replays; wrong pictures): discards n random pieces of GPU memory a frame, makes n random GPU-written pages read-hot, and stops or shortens the early copies under way from another thread |
| `KYTY_GPU_BLOCKS` (live, built-in default 1; `=0` off; `=2` checks only) | Kyty 0070 (`BufferCache::HandToGpu`): memory without contents that only the GPU uses next. The game says so with `madvise(..., MADV_FREE)` and then `madvise(..., MADV_DONTNEED)` of the same range (game patch `prop_instances_advise_*`: the instances of its animated props). The pages become the GPU's at once: the first GPU write uploads nothing, and when the CPU writes another freed block nearby they stay the GPU's. Needs `KYTY_DISCARD=1`. "Kyty GPU blocks" every 10 s: blocks handed over, how many were the GPU's already, MiB not uploaded, pages the CPU took back. `=2` changes nothing and compares the bytes at the hand-over with those the GPU's first write uploads: "different" must stay 0 |
| `KYTY_TEXTURE_AHEAD` (live, built-in default 1; `=0` off) | Kyty 0060 (`cache/textureAhead.h`): the game announces each texture it has loaded (game patch `texture_ready_advise_*`, `madvise(T#, 32, MADV_WILLNEED)`), and the CP builds and uploads its image whenever it has nothing else to do, in slices of 200 µs, while video memory has room for it below the collector's trigger. Before, the first draw did it, and a camera cut made up to 1,550 images in one frame. When the game frees a texture's memory, its image is freed four frames later. "Kyty textures ahead" every 10 s: announced, built, why some were not, and the images draws still had to create, by reason (`never announced`: made by the GPU itself, e.g. the uniforms). `KYTY_TEXTURE_AHEAD_LOG=1` names the first 4,000 of those of 64 KiB and more (set in `profile-run.cmd`) |
| `KYTY_PUBLISHED_BLOCKS` (live, built-in default 1; `=0` off) | Kyty 0067 (`publishedBlocks.h`): the game names memory that the GPU writes and its jobs read without waiting, as on the console: the bodies' collision grids (game patch `body_grid_advise_*`, `madvise(..., MADV_NOSYNC)`). The submission after a write copies the new bytes, the completion runner puts them into guest memory, and from a page's first copy on reads of it no longer fault: they take the last finished result. CPU writes still fault. Needs `KYTY_READBACK_EAGER`. "Kyty published blocks" every 10 s. `KYTY_PUBLISHED_BLOCKS_TEST=address:size,...` announces blocks at the start (replays of older recordings); `KYTY_PUBLISHED_BLOCKS_DUMP=<folder>` writes each block's first 64 copies, to compare with a recording. Player A/B: `tools/play-grid-ab.cmd` |
| `KYTY_VRAM_IDLE_FRAMES=0`, `KYTY_VRAM_GC_TRIGGER=93` (live, percent of the budget, built-in default 75, at most 93), `KYTY_VRAM_GC_REUSABLE` (live, built-in default 1) | Kyty 0060/0061 (`vramBudget.h`): images stay while video memory has room. Kyty's preset freed whatever was unused for 600 frames, and above 75 % of the budget whatever was unused for 30; the menu alone is above that. `REUSABLE`: memory freed inside the allocator's blocks counts as free, for the image and the buffer collector, until the driver's own budget is close. "Kyty VRAM: the buffer collector runs" in the log should not appear: it takes buffers unused for a few frames, and "waits for the GPU" stops the game for as long. To test a full card: `KYTY_VRAM_BUDGET_MB=5300` |
| `KYTY_VRAM_RESERVE_MB=448` (built-in default 0: an eighth of the driver's budget, at most 1 GiB) | Kyty 0062: what the caches leave of the driver's video memory budget when they plan (never less than a sixteenth, which stays free above that for bursts). On an 8 GB card the collector's mark moves from 5.8 to 6.2 GB. "video memory X of Y MiB" at the end of "Kyty textures ahead" shows usage and mark. To fill a card on purpose: `KYTY_DISPATCH_AHEAD_MB=1024` (768 MiB more) |
| `KYTY_BUFFER_GROWTH` (live, built-in default 1; `=0` off) | Kyty 0061 (`BufferCache::ResolveOverlaps`): a GPU buffer that grows takes room for more in that direction, a quarter of its size and at most 8 MiB. Each growth is a new buffer and a copy of the old one; grown to the byte, one frame of loading made 124 buffers of 16 MiB and more, 4.6 GiB. `KYTY_BUFFER_GROWTH_LOG=1` (set in `profile-run.cmd`): "Kyty buffers 10s", and one line for each buffer of 16 MiB and more |
| `KYTY_INDEXED_VGPR_WINDOW` (built-in default 1; `=0` off) | Kyty 0042: a compute shader with relative register moves keeps only its arrays in workgroup memory (cloth: 40 -> 25 KB a group, so more groups run at once); a lane whose index leaves the arrays runs a second, exact copy of the program. Changes the shader cache key. After touching it: `shader_recompiler_compute_tests --movrel-only` (random programs, with and without the window) |
| `KYTY_IMAGE_SET_REST=0` (or `verify`; live) | Off: every draw checks all its textures again. Default (on): a texture that has not changed for 30 frames rests, and an image set visits only its other textures until one global count says a resting one (or its page) changed. The binding marks and last-use stamps left out are written when someone reads them. `verify` checks every resting texture at the use and at the commit; the "ImageRest 10s" console line's MISMATCH must stay 0 |
| `KYTY_IMAGE_SETS=1` (or `verify`) | Image sets (`pipeline/imageSet.h`, [table-mode.md](table-mode.md)): a stage's textures are resolved once per (program, T# words) and reused while every member's change counters hold. The counters, binding marks and LRU/last-use stamps live in dense per-slot records (`ImageHot`), so a reused set touches no `Image` object; only changed members are transitioned; draw-run records copy the set's marks and recalls take sets from the table. Menu draw commit -10 %. "ImageSets". `KYTY_IMAGE_SET_PAGES=0` (default on; Kyty 0056): any new image makes every set be resolved again; `=pages`: those with a change on their textures' pages; default (Kyty 0057): on such a page only that texture is looked up again, and the set is resolved again when the answer changed ("registry N (held M, members looked up L)"). `KYTY_TEST_IMAGE_REGISTRY_BUMP=1` (test only): every frame counts as one with a new image; `=2`: on the pages of ~20 textures in use. `KYTY_IMAGE_SET_MARKS_VERIFY=1` compares copied run marks |
| `KYTY_TEXEL_READ_MEMO=1` (or `verify`, `exit`) | A formatted (texel) read of pages with no registered image is a plain read, served by the binding memo and probed by the draw-prep workers (~0.13 ms a frame less dispatch rebinding in the menu). `verify` checks the "no image" claim under the texture-cache lock and takes the full path. "TexelReadMemo" |
| `KYTY_DEPTH_CLEAR_DISCARD=1` (or `verify`) | A depth target whose draw clears it whole (load-op clear over every texel of a single-level image) is not uploaded from memory first (~575 MB/s less in the menu, GPU -0.2 ms a frame median). "DepthClearDiscard": targets, uploads skipped (`verify`: skippable, uploads as before), draws checked to begin a new rendering instance |
| `KYTY_DEPTH_REUSE_DISCARD` (live, built-in default 1; `=0` off; needs `KYTY_DEPTH_CLEAR_DISCARD=1`) | Kyty 0064 (`cache/textureCache.cpp`, `BeginDepthClearLookup`): when memory the game used for another picture becomes a depth target, the older picture is copied (into the target or into a buffer) only if the draw does not clear the target whole. "DepthClearDiscard" ends with the older pictures not copied and the lookups whose copy was needed after all |
| `KYTY_ALIAS_LOG=1` (on in `profile-run.cmd`) | "Kyty alias moves" every 10 s: which pictures' bytes were saved into buffers because their memory is used in another way, for which picture, how many MiB and how long; one line for each that took 2 ms or more |

## Built, off: no gain by themselves

Stages of [parallel-commit.md](parallel-commit.md) and related memo work. Results are unchanged by any of them.

| Switch | What it does |
|---|---|
| `KYTY_BINDING_PROBE=verify` (or `exit`) | Stage 1 check: the draw-prep workers probe each read binding of the draws they prepare (binding memo and tracker read without locks, `cache/bindingProbe.h`), and the CP compares each probe with its own lookup. "BindingProbe": how many CP memo hits and stream copies a still-valid probe answered |
| `KYTY_WORKER_STREAM=1` (or `verify`) | Stage 2: the draw-prep workers make the draws' stream copies into their own segments of a second ring (`cache/workerStream.h`), and the CP binds a copy whose certificate holds instead of copying. `verify` compares each certified copy with the guest bytes. "WorkerStream" (copies, bound, refused by reason). `KYTY_WORKER_STREAM_MB` (64) sizes the ring |
| `KYTY_WORKER_HITS=1` (or `verify`) | Stage 3, first part: a worker's memo-hit probe (cache buffer or this tick's stream copy) is bound by the CP when its certificate holds, without the CP's memo lookup. "WorkerHits" (seen, bound, refused by reason) |
| `KYTY_CP_FRAGMENTS=1` | Stage 4a: each draw's and dispatch's emission tail is encoded into a fragment (`CommandStream::Fragment`) and spliced into the recorder ring with one packet; the recorder replays it in place. Check with `KYTY_CP_RECORDER_VERIFY=1` (fragment packets carry their own sequence and digest). "CpFragments" (spliced, packets and bytes each, interrupted by a submit or drain, refused, chunk edges, pool) |
| `KYTY_CP_FRAGMENT_OPS=<N>` | Stage 4b, with `KYTY_CP_FRAGMENTS=1`: the CP cuts its ops into chunks of N draws and dispatches, one fragment each, closed early at hard ops (waits, writes, flips), starvation and the end of a submission resolve. Each edge ends rendering, forgets bound state and ends draw/dispatch runs; pending barriers and the dispatch-overlap chain are carried over (flushing them cost the GPU ~1 ms a frame). `KYTY_CP_FRAGMENT_EDGE=<mask>` picks the edge parts (diagnostic) |
| `KYTY_CP_IMAGE_LOG=1` (or `verify`) | Stage 4c, diagnostic, with chunks on: a per-chunk log of the image states each chunk relied on and changed (`image/imageLog.h`). "ImageLog": chunks, share that change image state, images and changes a chunk, share of work before the chunk's first change; `verify` checks that no image-state change escaped the log |
| `KYTY_DRAW_PREP_DISPATCH_PLAN=1` | Stage 5a, first slice: the workers also plan a dispatch's bindings (V# ranges and probes, user data, samplers), so the binding-plan verify (`KYTY_DRAW_PREP_BINDINGS_VERIFY=1`) and stages 1-3 cover dispatches. "DispatchPlan" (window dispatches, with a plan, used, plan verify checks and mismatches). ~0.1 ms a frame less dispatch preparation in the menu |
| `KYTY_WRITTEN_PROBE=1` (or `verify`, `exit`) | Stage 5b: the workers probe each whole writable binding in the written-epoch memo (through its per-slot sequence word, `ProbeWrittenBinding`), and the CP binds a probe whose certificate holds without its own lookup. "WrittenProbe" (probes seen, bound, abstained, narrowed at commit, probe misses and hits, refused by reason, held, agree). Needs the written-epoch memo (`ASTROHYBRID_COMMIT_EPOCH_FASTPATH`, on in `hybrid-env.cmd`); dispatches only with `KYTY_DRAW_PREP_DISPATCH_PLAN=1` |
| "WorkerRebind" line | With any worker probe on: per draw and dispatch stage, how many buffer bindings the workers answered and how many stages needed no CP lookup at all, with the CP's remaining lookups by kind |
| "WorkerMiss" line, `KYTY_WORKER_MISS_LOG=<n>` | With any worker probe on: per kind of binding the CP still looked up itself, why no worker answer was bound (probe kind, refused certificate, miss with the CP's own miss reason), stages without probes, and the read memo's records. `KYTY_WORKER_MISS_LOG` prints n sampled dispatch misses (shader, slot, range) |
| `KYTY_BINDING_MEMO_BITS=<11-20>` | Read memo size (default 15 with `KYTY_CP_COMMIT` bindslots; 18 took dispatch stages without CP lookups from 53 % to 75 %) |
| `KYTY_WRITTEN_EPOCH_TEXEL=1`, `KYTY_WRITTEN_EPOCH_BITS=<10-18>` | Off / 12 by default: formatted (texel) writable bindings use the written-epoch memo and the written probes too (written, the texel flag changes nothing in their synchronization); the memo table's size (2^bits slots; 15 measured better with texel on) |
| `KYTY_STREAM_CROSS_DISPATCH=1` (or `verify`) | The binding memo reuses a stream copy across dispatch packets' epoch advances (no ordering point since the copy), and worker stream hits are bound across them. "StreamCross": reuses, and copies ended by a real ordering point; `verify` copies again and compares bytes, and turns `KYTY_STREAM_COPY_DEFER` off |
