# AGENTS.md — FastballX, MLB The Show 26 (PS5) native on Windows

A native Windows port of **MLB The Show 26 for PS5** (`PPSA30630`, version **01.018.000**, no other versions yet).
The game's own x86-64 code runs directly on the PC: the decrypted executable is relinked into a Windows program with
AnyPS5's relinker, its imports bind to reimplemented PS5 system libraries, and the GPU's command buffers and shaders
are translated to Vulkan at run time. It is not an emulator and not a recompilation to C.
Goal: offline play (Exhibition, Road to the Show, Franchise, menus, local saves). Online and Diamond Dynasty are out
of scope. Status and roadmap: [PLAN.md](PLAN.md). Newest findings first: [docs/port-notes.md](docs/port-notes.md).

**Current path (2026-12-03): the Kyty hybrid** (section "Kyty hybrid" below). AnyPS5 runs the game's code and system
libraries; KytyPS5 int21's GPU stack, built as `kyty_gpu.dll`, answers libSceAgc, libSceAgcDriver and libSceVideoOut.
It plays the tutorial game with crowd and seats at about 24–28 fps pitching and 8–10 fps in wide shots; frame rate
is the open problem. AnyPS5's own GPU path (`run/`) needs about 3 minutes for the stadium's first lighting bake
(Kyty: 15 s), then aborts at the menu on an unsupported alpha-to-coverage target; it is kept, not developed.

Sister project: **Fastball** (https://github.com/sam110411/fastball), the same game for Switch, recompiled from
ARM64. Its game-level findings (offline services, walk-up freeze, Packages server, settings) apply here; its addresses
do not.

## How the user works (read first)

- The user tests in the game themselves and reports what they see. Don't launch long runs unasked; short smoke runs
  (start, read the log, kill) are fine.
- Performance comes first. Diagnostics must cost nothing in normal play: gate them behind a key, a setting or an
  environment variable.
- Real fixes backed by evidence (logs, RenderDoc, traces), not rounds of guesses.
- Plain language in explanations.
- Commit on your own once a fix is built and proven (tests or verify mode pass, before/after evidence shows the
  gain or the bug gone), with the Kyty/AnyPS5 patch queue refreshed. Only the files of the task; never game files.
  Otherwise commit when asked. Never push unasked.
- Big gains first: go after what keeps the game from a stable 60 fps and drops heavy scenes to 10-15 fps
  (multi-millisecond and spike costs) before micro-costs of a few microseconds per call.
- Never guess how long an implementation will take ("days", "weeks", "multi-week build") and never stop, pause or
  hand an implementation back to the user because it looks long or large. Size is not a reason to stop: once a
  plan is chosen, build it step by step (switch, verify mode, measurement) until it is done or the evidence says
  it does not pay. Describe work by its steps and risks, not by an estimated duration.
- Always write and edit files with the Edit and Write tools, never with shell or Python scripts (heredocs, sed,
  `open().write()`). Scripts passed through the shell turn `\n` inside C/C++ string literals into real newlines
  and break the build. Read the file first, then Edit; the Edit tool keeps the file's CRLF line endings.

## Side findings ([FINDINGS.md](FINDINGS.md))

- When you find a performance issue with a proposed fix that is not the current task, do not drop it and do not
  switch to it: add an entry to `FINDINGS.md` (evidence, proposed fix, expected gain; format at the top of the
  file), then go on with the task.
- Read `FINDINGS.md` before choosing what to work on next; an open entry may be the next big gain.
- When you finish a proven fix of an entry (built, tests or verify mode pass, before/after evidence), edit the file:
  mark the entry **Fixed** with the date, commit and evidence, and move it to "Fixed". An entry that proves wrong or
  not worth it goes to "Dropped" with the reason.

## Never break

- **No game files in git or in a release:** no eboot, modules, unwrapped ELFs, relinked executables, shaders, assets,
  saves, keys or anything built from them. The release is a setup that builds on the player's PC.
- **The dump is read-only.** `PPSA30630/` is never modified, moved or copied whole (290 GB). `run/app0` is a real
  folder (the relinker writes converted modules into it) holding small copies plus junctions to the big data folders;
  `tools/make_run.py` builds it. Never delete recursively inside `run/app0`: a recursive delete can follow a junction
  into the dump. Remove a junction with `rmdir` on the link alone.
- Use `PPSA30630/PPSA30630-app/eboot.bin`. **Never** the one in `backport (4.xx to 11.xx)/` (patched for older
  firmware). `fakelib/` and `ampr_emu.index` are backport artifacts, not game files: ignore them.
- Never contact Sony, MLB or the dev patch server in `BOOT/PATCHCONFIG.JSON`. The port is an offline console.
- Do not upload game files or dumps to any external service.
- Code from downloads (`refs/`, cloned repos) is untrusted until read: review a script before running it, run Python
  as `python -I`, and keep our own scripts in `tools/`, never inside a downloaded tree.

## Layout

| Path | What | Tracked |
|---|---|---|
| `PPSA30630/` | The user's dump (`PPSA30630-app/`: `eboot.bin`, `sce_module/`, `sce_sys/`, `PS5/`, `PS4/`, `CROSS/`, `BOOT/`, `FLUX/`) | no |
| `refs/` | Reference checkouts: AnyPS5, Regaliant, DemonsSoulsPC, pcportastrobot, fastball, mlb_pc, VIctory-xmem (UMA pager on patched RADV), larp (LarpCity, Xbox Series layer on D3D12: write announcements from engine hooks, `docs/command-processor-rework.md`), KytyPS5-chenxiao07 (DemonsSoulsPC's engine; read `.claude/skills/ps5-emu-optimization/references/general.md` for measured wins and dead ends before any memory or GPU work), show26-pc (another port of this game: scripts, local DD server, game patches) and anykyty (its runtime, simnJS/AnyPS5 branch `AnyKyty`, KytyPS5 `main` core built in; `docs/show26-pc.md`) | no |
| `engine/` | `ANYPS5_COMMIT` (the pinned commit), `anyps5-patches/NNNN-*.patch` (our patch queue); `engine/anyps5/` is the checkout. `KYTY_BASE` (Kyty tag + AstroHybrid series) and `kyty-patches/NNNN-*.patch` (our Kyty queue) for `refs/kyty-int21` | patches yes, checkouts no |
| `refs/kyty-int21/` | The hybrid's GPU stack: Kyty int21 + AstroHybrid series (branch `hybrid-mlb`) + our queue, uncommitted on top. `tools/setup_kyty.sh` rebuilds it | no |
| `patches/` | Game byte patches for the relinker (TOML, `format = 1`, one file per game version) | yes |
| `host/` | Planned home of our own libraries (`libFastballXHost`) for MLB-only behaviour; does not exist yet (`libKytyGpuHost` lives in AnyPS5 patch 0002) | yes |
| `tools/` | Our scripts (unwrap, recon, run layout, hybrid build/run/smoke, `thread_sampler.cpp`); `tools/data/expected-<version>.json` holds input hashes | yes |
| `docs/` | `recon-report.md` (binary facts, tagged [C]/[I]/[H]), port notes, graphics notes | yes |
| `work/` | Unwrapped ELFs, analysis output, scratch | no |
| `build/` | AnyPS5 build tree | no |
| `run/` | `mlb26.exe`, `libs/` (hard links to the build), `app0/` (copies + junctions), logs | no |
| `run-hybrid/` | The hybrid's run folder: its own `mlb26.exe` (relinked with `--frame-red-zone`), `app0/`, `libs/` with three forwarder shims, `kyty_gpu.dll`, `play-hybrid.cmd`, `hybrid-env.cmd` + `kyty-preset.cmd` (switches), `logs/`. Same junction rules as `run/app0` | no |
| `work/kyty-build/`, `work/kyty-gpu/` | Kyty's Ninja build tree and the built `kyty_gpu.dll` (+ `.pdb`) | no |
| `toolchain/` | WinLibs GCC 15.2.0 r7 (`mingw64/`), Ninja 1.13.2 | no |
| `target/` | Existing folder (`target/logs`) | no |

## Engine rules (from AnyPS5, keep them so fixes can go upstream)

- An export we cannot implement calls `NotImplemented_nid_no_patch(__func__)`. Never return a made-up success.
- Implement a function for every input. Never special-case a value, ID or path seen in MLB's trace inside AnyPS5's
  libraries; MLB-only behaviour goes into a game patch or `host/`.
- AnyPS5 changes are numbered patches in `engine/anyps5-patches/`, applied on the pinned commit by script. Never edit
  the checkout without turning the change into a patch. Conventional-commit subjects. The same holds for Kyty
  (`engine/kyty-patches/`): before ending a task that changed `engine/anyps5` or `refs/kyty-int21`, refresh the
  queue so a fresh checkout gets the work (`git add -N <new files>`, then `git diff --binary HEAD -- <files>` into the
  patch), and check it applies to a clean tree.
- Changing the pinned commit means rebasing the queue and re-testing the reference scenes (menu, match, fly-in).

## Game patches

- TOML in AnyPS5's patch format: each entry has `target`, `va`, `expected` and `value`; the relinker refuses a patch
  whose bytes differ, so a patch can never apply to another game version.
- Every patch has a comment: what the game does there, the address and instructions before and after, why it is safe.
  Fastball's `tools/data/patches-1.0.20.txt` is the model.
- Addresses are virtual addresses of the unwrapped 01.018.000 `eboot.elf`. Find Fastball/mlb_pc sites again by strings
  and code patterns, never by copying addresses.

## Build and run (once Phase 1 exists)

- Toolchain: WinLibs GCC 15.2.0 posix-seh UCRT (the one AnyPS5 pins) and Ninja in `toolchain/`, CMake 4.2, Python
  3.13 (`py -3 -I`; `python` is only the Store alias), Git for Windows with Bash. Smart App Control is off.
- Everything builds through the junction `C:\fbx` → this folder, to stay under Windows' path-length limit.
- `tools/build_engine.sh [configure|build|libs|all]` builds AnyPS5 into `build/` (tests off). After a library
  change: `tools/build_engine.sh libs`, then `tools/relink.sh` (it re-links `run/libs`).
- `tools/relink.sh` checks the game hashes, lays out `run/` and relinks `work/elf/eboot.elf` with
  `work/elf/sce_module/libc.prx`. `PS5/SCE_MODULE` is not converted: the game loads JobManager and NpCppWebApi through
  `sceSysmoduleLoadModule`, which AnyPS5's own libraries answer.
- `run/mlb26.exe` is locked while the game runs; check `tasklist` before relinking.
- Logs: copy a log that holds evidence to `work/scratch/` before the next launch overwrites it.
- Useful AnyPS5 switches: `ANYPS5_LOG_FILE=<path>`, `--trace-imports` at relink time, `APS5_LOG_SYNC=1` for ordered
  logs; full list in `refs/AnyPS5/docs/`.
- The game's own developer switches are in `BOOT/CONFIG_MAIN.TXT` of the dump (read-only: use a path overlay, never
  edit the dump).

## Kyty hybrid (the current path)

How it fits together: `run-hybrid/mlb26.exe` is the same relinked eboot as `run/`, plus `--frame-red-zone` (Kyty
write-protects guest GPU memory, so guest stores fault, and Windows writes the exception frame over the System V red
zone). In `run-hybrid/libs/`, `libSceAgc.prx`, `libSceAgcDriver.prx` and `libSceVideoOut.prx` are tiny forwarder DLLs
whose exports point at `kyty_gpu.dll` by NID (`refs/kyty-int21/src/hybrid/kytyGpuNids.inc`). `APS5_GPU_ENGINE=kyty`
makes AnyPS5's kernel hand guest memory to Kyty (AnyPS5 patch 0002, which also adds `libKytyGpuHost`, copied as
`kyty_gpu_host.dll`). The design is pcportastrobot's (Astro Bot); its `Source/kyty-hybrid` series is our base.

Build (Kyty needs Visual Studio 2022 Build Tools, LLVM clang-cl in `C:\Program Files\LLVM`, glslang 16.6 in
`C:\Users\Ariel Osvaldo\tools\glslang-16.6.0`):

1. `tools/setup_kyty.sh` once, if `refs/kyty-int21` is missing (Kyty tag + AstroHybrid series + `engine/kyty-patches`).
2. `cmd //c "tools\\build_kyty.cmd configure"` once; then after each Kyty change
   `cmd //c "tools\\kyty_ninja.cmd -k 0"` (compile) and `cmd //c "tools\\build_kyty.cmd dll"` (link `kyty_gpu.dll`
   into `work/kyty-gpu`). The build is x86-64-v3 + LTO, plus PGO with `work/pgo/kyty.profdata` when it exists
   (command-thread work per gameplay frame 14.0 -> 9.6 ms). `bash tools/train_kyty_pgo.sh` makes that profile
   (instrumented build, replays of the recordings in `work/recordings/`, one game run to the menu, merge; needs no
   player, but a heavy match scene and the menu must have been recorded once), then `configure` again. Retrain only
   after a batch of larger command-thread changes, when a new kind of heavy scene was recorded, or before a release, not
   after each gain: retraining an old profile took 9 % off the command thread's work in a match (port notes 2026-12-22),
   adding the wide shot 0.7 ms there, and a retrain on the same scenes after one change gave nothing measurable
   (2026-12-23). A stale profile is safe. `tools/build_kyty_variant.cmd` builds variants in their own trees for A/B runs.
3. `py -3 -I tools/make_run_hybrid.py` copies the DLL into `run-hybrid/` and rebuilds the shims. After an AnyPS5
   library change: `tools/build_engine.sh libs`, then `py -3 -I tools/make_run_hybrid.py`. After a relinker or
   game-patch change: `tools/relink_hybrid.sh` (checks `tasklist`, hashes, lays out `run-hybrid/`, relinks).

Run: the user starts `run-hybrid/play-hybrid.cmd` (logs in `run-hybrid/logs/`). Smoke run for agents, which stops at
the main menu plus `AFTER_MENU` seconds and copies the logs:
`AFTER_MENU=120 bash tools/hybrid_smoke.sh work/scratch/hybrid-runN 400`.
Agents: start every smoke or game run itself as the background task (Bash `run_in_background`) and wait for its
completion notification. Never launch a separate command to wait on a background task (`sleep`, polling its
output file, a wait loop): the notification is the signal, and a waiting command only blocks or delays the reply.
The game does not enter gameplay by itself: the user starts the tutorial pitch from the menu
(`ATT_SCREEN: Gameplay_ready` in the log), so a gameplay run needs the user at the keyboard. Menu and gameplay costs
differ a lot, so compare the same scene: `GAMEPLAY_FOR=70` (instead of `AFTER_MENU`) waits for gameplay and stops
70 s after it starts, and
`py -3 -I tools/run_summary.py work/scratch/hybrid-runN --last 60` summarizes the pace log, fault map and command
thread over that final minute (pass `KYTY_PACE_LOG=C:/fbx/run-hybrid/logs/pace.csv` and copy it into the run folder).
A recompiler change invalidates Kyty's program cache, so the first start after it is slow (every shader recompiles).

Hitches over a whole session: the user starts `run-hybrid/profile-run.cmd` (Fastball's `MLB_SAMPLER_SLOW`, done on the
F12 capture's machinery). From launch to exit it records the F12 capture's files, keeps every hitch (a spike in the
game's frame time against the pace around it) with all busy threads' stacks, and F12 marks a stutter the player saw.
On exit `tools/run_report.py` writes `run-hybrid/profiles/run-<date>-<time>/report.txt`: hitches by cause ranked by
time lost, each hitch's evidence, a timeline, and what limits the steady frame rate. Agents: pass
`KYTY_RUN_PROFILE=1 KYTY_RUN_PROFILE_DIR=C:/fbx/work/scratch/<dir> KYTY_CAPTURE_GPU_OPS=0` to `hybrid_smoke.sh`, then
`py -3 -I tools/run_report.py work/scratch/<dir>`. Not for frame-rate comparisons (samplers on).

Same frames again without the player (`docs/frame-replay.md`): the user starts `run-hybrid/play-record.cmd` and
presses F10 in a heavy scene; 8 frames go to `work/recordings/` (game memory: never tracked, never uploaded). Then
`bash tools/replay.sh work/scratch/<name> work/recordings/<rec> [VAR=value]` plays them through `kyty_gpu.dll` with
the game closed, and `tools/replay_compare.py` compares command-thread times. Use it for every command-thread change
before asking for a match; compare replay with replay only, and confirm a gain once live.

Switches: `tools/hybrid-env.cmd` (copied to `run-hybrid/`) holds the environment of both launchers and of the smoke
script: the required `KYTY_LABEL_MODE=split` and `KYTY_HANG_WATCHDOG=0`, Astro Bot's measured tuning (submit
batching, thread priorities, persistent shader cache under `ASTROHYBRID_CACHE_TITLE_ID=PPSA30630` in
`run-hybrid/_PipelineCache`, never tracked), then `kyty-preset.cmd`, which `make_run_hybrid.py` generates from
Kyty's release preset `refs/kyty-int21/tools/u59-preset.json`. Kyty's built-in defaults are its slow settings.
Each line keeps a value already set; `FASTBALLX_KYTY_TUNING=0` runs on the built-in defaults (before/after runs).

Known traps:

- Keep `KYTY_HANG_WATCHDOG=0`. Its stack walk faults inside its own `__try`, AnyPS5's vectored crash handler sees
  the fault first and prints a FATAL report although the game goes on. Any in-process sampler that walks guest
  stacks has the same problem; sample from outside (`tools/thread_sampler.cpp`) or copy the stack first, as
  `KYTY_CP_SAMPLER` does.
- `KYTY_LABEL_MODE=split` is required (the settings of the first run that reached the menu).
- Kyty's own docs (`refs/kyty-int21/EXPERIMENTAL.md`, `CHANGE-CATALOG.md`, `PIPELINE-STUTTER.md`) list its switches.

Measuring frame time (all off by default, costless when unset):

| Switch | What it gives |
|---|---|
| `KYTY_PACE_LOG=<file.csv>` | One row per flip: present, reserve, ready, flip/frame submit, CP start, done and done-wait times (µs), GPU busy/idle/starved; plus `<file>.waits.csv`. Separates game time, command-processor (CP) translation and GPU time |
| `KYTY_GPU_TIMING=1` | GPU timestamps per submission (feeds the pace log's GPU columns) |
| `KYTY_CP_SAMPLER=<µs>` | Samples the CP thread (copies its stack, unwinds later); writes `cp-sample-*.txt` (`KYTY_CP_SAMPLER_DIR`). `py -3 -I tools/cp_profile.py <the kyty_gpu.dll of that run> <files> [--focus NAME]` gives inclusive/self samples per function. `KYTY_CP_SAMPLER_THREADS=prep1,prep2,prep3` samples the draw-prep workers too (Kyty 0041) |
| `KYTY_CP_GAP_STATS`, `KYTY_CP_COMMIT_STATS`, `KYTY_CP_PASS_STATS`, `KYTY_CP_OP_STATS`, `KYTY_GPU_OP_PROFILE` | Per-phase counters of the CP thread |
| `KYTY_GPU_OP_DRAW_STATS=1` | With `KYTY_CAPTURE_GPU_OPS=1` or `KYTY_GPU_OP_PROFILE`: the GPU's counters of each draw in the `stat_*` columns of `gpuops-*.csv` (triangles in and after clipping, vertex and pixel shader runs, samples passed; Kyty 0037). Shows hidden or sub-pixel geometry |
| `KYTY_TEXTURE_HEAP_STATS=1` | Texture heap counters every 2,000 binds (crowd/seat bindless heap) |
| `tools/thread_sampler.cpp` | External sampler of the threads using 5 % of a core or more (built: `work/tools/thread_sampler.exe`): `thread_sampler mlb26.exe|pid:N <s> <ms> <out> [<samples.csv> <origin ns> [<stop event>]]` (the optional part: timestamped samples, used by the F12 capture); `tools/symbolize_cdb.py` names AnyPS5 frames |
| `KYTY_FAULT_COST_LOG=<s>`, `KYTY_FAULT_MAP=1` | Page-fault and memory-protection cost per frame (on every 60 s by default), and which ranges and threads fault |
| `KYTY_CP_SLOW_FRAME_MS=<ms>` | With `KYTY_CP_GAP_STATS`: a "CpSlow" line per slow frame (categories against the typical frame). With `KYTY_CP_SAMPLER`: also `cp-slow-*.txt`, stacks of slow frames only |
| `KYTY_RUN_STATS=1` | Every 10 s on stdout: runs of draws/dispatches between ordering points (count, share of time by length), the ordering points a frame, and which shared-state side effects (memo misses, stream copies, buffer syncs, image lookups/uploads, layout changes) each draw and dispatch had. For `docs/parallel-commit.md` |
| `KYTY_RUN_TRACE=1` | While an F12 capture (or `KYTY_CAPTURE_AT`) runs: one 16-byte record per op of the CP thread (start, duration, class, name, shared-state events) in `<capture>/run-trace.bin`. `py -3 -I tools/run_trace_schedule.py <capture>` replays the frames on 1-6 simulated recorders (`docs/command-processor-rework.md`, gate 1; `--stops strict,nomirror,worker,none` picks which shared-state events stop a chunk, `worker~written epoch` removes one). Ops are timed only while a capture runs. `KYTY_RUN_STOP_STACKS=<prefix>` (with `KYTY_RUN_STATS=1`) writes the stacks of the stop events in draws and dispatches to `<prefix>-<event>.txt` for `tools/cp_profile.py` (`docs/parallel-commit.md`, "Stage 5 census") |
| `KYTY_STREAM_COPY_STATS=1`, `KYTY_SUBMIT_STATS=1` | Every 600 frames: the read bindings' stream copies (CPU-written data the GPU reads) by size, page and 1 GiB block of guest address. Every 10 s: guest graphics/compute submissions a second and their size. Each `MapDirectMemory` also prints a "DirectMap" line (address, size, physical, CPU/GPU protection) |
| `KYTY_BINDING_PROBE=verify` (or `exit`) | Parallel-commit stage 1 check: the draw-prep workers probe each read binding of the draws they prepare (binding memo and tracker read without locks, `cache/bindingProbe.h`), and the CP compares each probe with its own lookup. Every 10 s a "BindingProbe" block: how many CP memo hits and stream copies a still-valid probe answered, and MISMATCH counts (must stay 0). Results unchanged |
| `KYTY_WORKER_STREAM=1` (or `verify`) | Parallel-commit stage 2 (off by default, no speed change by itself): the draw-prep workers make the draws' stream copies into their own segments of a second ring (`cache/workerStream.h`), and the CP binds a copy whose certificate holds instead of copying. `verify`: the CP copies as before and compares each certified copy with the guest bytes. Every 10 s a "WorkerStream" line (copies, bound, refused by reason; verify: bytes changed, must stay 0). `KYTY_WORKER_STREAM_MB` (default 64) sizes the ring |
| `KYTY_WORKER_HITS=1` (or `verify`) | Parallel-commit stage 3, first part (off by default, no measurable speed change by itself): a draw-prep worker's memo-hit probe (cache buffer or this tick's stream copy) is bound by the CP when its certificate holds, without the CP's memo lookup. `verify`: the CP looks up anyway and compares. Every 10 s a "WorkerHits" line (seen, bound, refused by reason; verify: MISMATCH must stay 0) |
| `KYTY_CP_FRAGMENTS=1` | Parallel-commit stage 4a (off by default, no speed change by itself): each draw's and dispatch's emission tail is encoded into a fragment (`CommandStream::Fragment`) and spliced into the recorder ring with one packet; the recorder replays it in place. Check with `KYTY_CP_RECORDER_VERIFY=1` (fragment packets carry their own sequence and digest). Every 10 s a "CpFragments" line (spliced, packets and bytes each, interrupted by a submit or drain, refused, chunk edges, pool) |
| `KYTY_CP_FRAGMENT_OPS=<N>` | Parallel-commit stage 4b (with `KYTY_CP_FRAGMENTS=1`; off by default, no speed change by itself): the CP cuts its ops into chunks of N draws and dispatches, one fragment each, closed early at hard ops (waits, writes, flips), starvation and the end of a submission resolve. Each edge ends rendering, forgets bound state and ends draw/dispatch runs; pending barriers and the dispatch-overlap chain are carried over (flushing them cost the GPU ~1 ms a frame). `KYTY_CP_FRAGMENT_EDGE=<mask>` picks the edge parts (diagnostic; `docs/parallel-commit.md`, "Stage 4b") |
| `KYTY_DRAW_PREP_DISPATCH_PLAN=1` | Parallel-commit 5a, first slice (off by default): draw-prep workers also plan a dispatch's bindings (V# ranges and probes, user data, samplers), so the binding-plan verify (`KYTY_DRAW_PREP_BINDINGS_VERIFY=1`) and stages 1-3 (`KYTY_BINDING_PROBE`, `KYTY_WORKER_STREAM`, `KYTY_WORKER_HITS`) cover dispatches. Every 10 s a "DispatchPlan" line (window dispatches, with a plan, used, plan verify checks and mismatches). ~0.1 ms a frame less dispatch preparation in the menu |
| `KYTY_CP_IMAGE_LOG=1` (or `verify`) | Parallel-commit stage 4c (with chunks on; off by default, diagnostic): a per-chunk log of the image states each chunk relied on and changed (`image/imageLog.h`). Every 10 s an "ImageLog" line: chunks, share that change image state, images and changes a chunk, share of work before the chunk's first change; `verify`: checks that no image-state change escaped the log (must stay 0) |
| `KYTY_GPU_WRITE_LOG=1` (or `verify`) | On in `hybrid-env.cmd` (Kyty 0040): the buffer cache's GPU-write times (write ticks) live in flat arrays (`WriteTickLog` in `writeTickMap.h`, `rangeMaxMap.h`) instead of a `std::map`; exact repeats dropped. Every 10 s a "GpuWriteLog" line (marks, repeats, merges, entries; `verify`: the map kept beside it and compared at every read, mismatches must stay 0) |
| `KYTY_DISPATCH_GROUP_INDEX=bucket` (or `verify`) | On in `hybrid-env.cmd`: the pending dispatch groups' memory index in 64 KiB buckets instead of sorted ranges (wide shot: command thread -0.7 ms a frame). `verify` (with `KYTY_DISPATCH_GROUP_STATS=1` for the line) answers from both and compares; MISMATCH must stay 0 |
| `KYTY_DISPATCH_RUN_OPS=1` (or `verify`; live) | On in `hybrid-env.cmd` (Kyty 0041): the sequencer sends consecutive morph jobs as one op (up to 64, `CpSeq::DispatchRunOp`) and reads their descriptor tables while it parses; the CP checks the run once and appends the jobs (`RenderExecutor::AppendDispatchRun`; wide shot: command thread -0.9 ms a frame). A job it refuses takes the normal path. Needs `KYTY_DISPATCH_RUN_PREP=1`, `KYTY_DISPATCH_BATCH=1`. Every 10 s a "DispatchRunOps" line; `verify`: every job takes the normal path and the tables are compared (MISMATCH must stay 0) |
| `KYTY_WRITTEN_PROBE=1` (or `verify`, `exit`) | Parallel-commit 5b (off by default): the draw-prep workers probe each whole writable binding in the written-epoch memo (through its per-slot sequence word, `ProbeWrittenBinding`). `1`: the CP binds a probe whose certificate holds without its own lookup; `verify`: the CP looks up and compares. Every 10 s a "WrittenProbe" line (probes seen, bound, abstained, narrowed at commit, probe misses and hits, refused by reason, held, agree; MISMATCH must stay 0). With any worker probe on, a "WorkerRebind" line too: per draw and dispatch stage, how many buffer bindings the workers answered and how many stages needed no CP lookup at all, with the CP's remaining lookups by kind. Needs the written-epoch memo (`ASTROHYBRID_COMMIT_EPOCH_FASTPATH`, on in `hybrid-env.cmd`); dispatches only with `KYTY_DRAW_PREP_DISPATCH_PLAN=1` |
| `KYTY_WRITTEN_EPOCH_TEXEL=1`, `KYTY_WRITTEN_EPOCH_BITS=<10-18>` | Off / 12 by default: formatted (texel) writable bindings use the written-epoch memo and the written probes too (written, the texel flag changes nothing in their synchronization); the memo table's size (2^bits slots; 15 measured better with texel on) |
| "WorkerMiss" line, `KYTY_WORKER_MISS_LOG=<n>`, `KYTY_BINDING_MEMO_BITS=<11-20>` | With any worker probe on, every 10 s after "WorkerRebind": per kind of binding the CP still looked up itself, why no worker answer was bound (probe kind, refused certificate, miss with the CP's own miss reason), stages without probes, and the read memo's records. `KYTY_WORKER_MISS_LOG` prints n sampled dispatch misses (shader, slot, range). `KYTY_BINDING_MEMO_BITS`: read memo size (default 15 with `KYTY_CP_COMMIT` bindslots; 18 took dispatch stages without CP lookups from 53 % to 75 %) |
| `KYTY_TEXEL_READ_MEMO=1` (or `verify`, `exit`) | On in `hybrid-env.cmd`: a formatted (texel) read of pages with no registered image is a plain read, served by the binding memo and probed by the draw-prep workers (~0.13 ms a frame less dispatch rebinding in the menu). `verify`: checks the "no image" claim under the texture-cache lock and takes the full path; a "TexelReadMemo" line every 10 s (mismatches must stay 0) |
| `KYTY_IMAGE_SETS=1` (or `verify`), `KYTY_IMAGE_SET_MARKS_VERIFY=1` | On in `hybrid-env.cmd`: image sets (`pipeline/imageSet.h`, `docs/table-mode.md`). A stage's textures are resolved once per (program, T# words) and reused while every member's change counters hold; the counters, binding marks and LRU/last-use stamps live in dense per-slot records (`ImageHot`), so a reused set touches no `Image` object; only changed members are transitioned; draw-run records copy the set's marks and recalls take sets from the table. Menu draw commit -10 %. An "ImageSets" line every 10 s; `verify` resolves anyway and compares, `KYTY_IMAGE_SET_MARKS_VERIFY` compares copied run marks (MISMATCH must stay 0) |
| `KYTY_DEPTH_CLEAR_DISCARD=1` (or `verify`) | On in `hybrid-env.cmd`: a depth target whose draw clears it whole (load-op clear over every texel of a single-level image) is not uploaded from memory first (~575 MB/s less in the menu, GPU -0.2 ms a frame median). A "DepthClearDiscard" line every 10 s: targets, uploads skipped (`verify`: skippable, uploads as before), draws checked to begin a new rendering instance (MISMATCH must stay 0) |
| `KYTY_STREAM_CROSS_DISPATCH=1` (or `verify`) | Off by default (no measured gain): the binding memo reuses a stream copy across dispatch packets' epoch advances (no ordering point since the copy), and worker stream hits are bound across them. A "StreamCross" line every 10 s: reuses, and copies ended by a real ordering point; `verify` copies again and compares bytes (DIFFER must stay 0; it turns `KYTY_STREAM_COPY_DEFER` off) |
| `KYTY_STREAM_RECHECK_STATS=1` | Diagnostic: stream copies ended by an epoch advance (same tick and signature), timed against a byte recheck of the guest bytes, and whether those bytes changed; a "StreamRecheck" line every 10 s. Hashes every stream copy while on (~1 ms a frame). Menu result: recheck ~145 ns vs copy ~110 ns, so no recheck certificate |
| `KYTY_DISPATCH_HOLD=1` (or `verify`; live) | On in `hybrid-env.cmd`: grouped dispatches of a serial chain stay pending across the work between two characters (draws without a pixel shader, labels, image dispatches), so every character's cloth runs in the same GPU steps; shared scratch buffers get private copies (`renderer/dispatchHold.h`, `tests/DispatchHoldTests.cpp`). Every 10 s a "Kyty dispatch hold" line (holds, jobs, groups, private copies, what ended them) and "met by" (which program met which held one); `verify`: every job also takes the normal path and the results are compared (MISMATCH must stay 0; slow). `KYTY_DISPATCH_HOLD_LEVELS=0` (live; default 1, Kyty 0036): the older placement, which could run the characters' chains one after another; for comparison. Player A/B: `tools/play-hold-ab.cmd` |
| `KYTY_DISPATCH_AHEAD=1` (or `2`/`verify`; live) | On in `hybrid-env.cmd`: hair is built before the draws, every piece in private memory, in a command buffer submitted right before the current one (`renderer/dispatchAhead.h`, `tests/DispatchAheadTests.cpp`). A program goes ahead only after 32 of its pieces, recorded both ways, compared equal. Every 10 s a "Kyty dispatch ahead" line (ahead, in place and why, written back, compared, MISMATCH must stay 0); `2` with `KYTY_DISPATCH_AHEAD_KEEP=1` compares every piece (slow; the whole check runs on a frame recording). `KYTY_DISPATCH_AHEAD_MB` (256): the private memory. Player A/B: `tools/play-ahead-ab.cmd` |
| `KYTY_WIDE_ACCESS=15` (0 off; bits 1 loads, 2 stores, 4 8-byte pieces, 8 small formats) | On in `hybrid-env.cmd` (Kyty 0038): shaders read and write records of two to four words in one or two accesses instead of one per word (close-ups -8 % a frame). Changes the shader cache key. `KYTY_WIDE_ACCESS_LOG=1` prints the shape of each access as programs are translated. After touching it: `shader_recompiler_compute_tests --buffer-records-only` and `--cases-only`, one at a time (each instance reserves a lot of memory) |
| `KYTY_INDEXED_VGPR_WINDOW=0` | Turns Kyty 0042 off (built-in default: on). A compute shader with relative register moves keeps only its arrays in workgroup memory (cloth: 40 -> 25 KB a group, so more groups run at once); a lane whose index leaves the arrays runs a second, exact copy of the program. Changes the shader cache key. After touching it: `shader_recompiler_compute_tests --movrel-only` (random programs, with and without the window) |
| `KYTY_OP_MEM_TRACE=1` (`play-memtrace.cmd`) | Diagnostic: an F12 capture also writes `op-memory.txt`, the guest memory every op of 3 frames in 120 touches (traced frames are slow). `tools/hold_sim.py` replays it through the hold's rules (what ends holds, dependent layers), `tools/op_reorder_sim.py` asks how far chosen programs' dispatches could be deferred |
| `KYTY_BUFFER_WATCH=<hex address>`, `KYTY_MEMORY_PEEK=<hex address>,<bytes>[,<s>]`, `KYTY_ZERO_STRIDE_DUMP=1` | Diagnostics (Kyty 0032): which programs read or write a guest buffer; the bytes at an address read as the game would read them, every 10 s; the small constant buffers of the program named in `KYTY_ZERO_STRIDE_LOG` |
| `ASTROHYBRID_GUEST_PATCH=<program hash>@<pc>=<word>[,...]` | Diagnostic (Kyty 0032): replaces words of one shader's guest code before translation, to switch one step of it off and look at the screen. That program bypasses the shader cache |
| `KYTY_AUTO_IMAGE_READBACK=1` (`play-rtts-diagnostic.cmd`) | Experimental (Kyty 0027), off by default: watches GPU-written colour images and copies one back when the game's CPU first reads it; "Image CPU read:" lines |
| `KYTY_BUFFER_LOOKUP_STATS=1` (or `keys`) | Only in a diagnostics build (`KYTY_CP_DIAGNOSTICS=ON`, e.g. `tools/build_kyty_variant.cmd diag`; the release build compiles it out): cost per V# binding by outcome and the other binding parts, every 10 s a "BufferLookup" line; `keys` also counts distinct keys per frame and written ranges per recording (repeats) |
| `KYTY_STREAM_DEFER_CHECK=1` | With `KYTY_STREAM_COPY_DEFER` (preset): the CP also copies each deferred stream copy at its draw, and the recorder compares it with the bytes it copies later. A "StreamDeferCheck" line per changed copy (address, size, first changed dword; first 64). A change means the game rewrote memory a draw reads after the CP prepared it (port notes 2026-12-21, Kyty 0025) |
| `KYTY_ZERO_STRIDE_LOG=1` or `<program hash>` | Which buffers of a program were folded to zero (zero stride, nulled, zeroed by the activity proof), with where each descriptor comes from; a hash also prints the user data and all-zero descriptors. `KYTY_ACTIVE_SOURCES=0` turns the activity proof off, `KYTY_ACTIVE_USER_DATA=0` and `KYTY_ACTIVE_BUFFER_CONDITIONS=1` undo Kyty 0024 and 0025 (A/B checks) |
| `KYTY_PROTECT_SLOW_US=<µs>` | A "SlowProtect" line per page-protection call over the threshold: size, address, thread, lock wait versus the host call |
| `KYTY_FPS_LIMIT_HOTKEY=1` | Ctrl+F2 turns a frame cap on mid-run (on in `hybrid-env.cmd`); each change is logged as `marker:fps-limit` in the pace log's waits.csv |
| `KYTY_CAPTURE_KEY=1` (on in `hybrid-env.cmd`) | **F12 performance capture** of the scene on screen: 20 s (`KYTY_CAPTURE_SECONDS`), beep at start, two at the end, F12 again ends it early. Folder `run-hybrid/captures/cap-<date>-<time>/` with pace.csv, cp-frames.csv (CP categories + faults per frame), counters.csv (profiler events/waits per frame), timestamped CP stacks and samples of the busy threads (`run-hybrid/tools/thread_sampler.exe`; while capturing a frame costs ~1 ms more), and with `KYTY_CAPTURE_GPU_OPS=1` (on) GPU time of 6 consecutive frames every 2 s (`KYTY_CAPTURE_GPU_OPS_FRAMES`), runs alternating per pass and per draw/dispatch (so per shader), and lockstep-reads.csv (sequencer stops on GPU-touched memory, with what first marked the page). `py -3 -I tools/capture_report.py <folder or latest>` explains the slow frames (stages, cadence, what grows). `KYTY_CAPTURE_AT=<s>` starts one capture unattended (agents' smoke runs). Spec: Kyty `src/common/perfCapture.h` |
| `KYTY_FRAME_RECORD=1` (`play-record.cmd`) | **Frame recording** for replays with the game closed (Kyty 0034, `docs/frame-replay.md`): F10 (or `KYTY_FRAME_RECORD_AT=<s>` for smoke runs) writes the next `KYTY_FRAME_RECORD_FRAMES` (8) frames to `KYTY_FRAME_RECORD_DIR`. The player (`tools/replay.sh`) takes `KYTY_REPLAY_SECONDS`, `KYTY_REPLAY_LOOPS`, `KYTY_REPLAY_CSV` |
| `KYTY_RUN_PROFILE=1` (`profile-run.cmd`) | **Whole-run hitch profile**: one capture from launch to exit (`KYTY_RUN_PROFILE_DIR`, else `<capture dir>/run-<date>-<time>/`). A hitch is a game frame time (framesub to framesub, not the vblank-stepped presents) of at least 1.4 x the pace and the pace + 8 ms (pace: mean of the last 61 frames, clipped at 2.5 x their median; `KYTY_RUN_PROFILE_HITCH_MS` fixes a threshold). windows.csv lists the hitches, one baseline frame a second and the F12 marks (F12 marks the last 3 s instead of ending the capture); the thread sampler runs the whole run (5 ms) with an 8 s ring and writes only those windows' samples; counters.csv only those frames, counters-10s.csv 10 s sums. `py -3 -I tools/run_report.py <folder or latest>`: hitches by cause and time lost, each hitch's stages, CP categories, counters, guest waits, busy threads and CP functions, the timeline, the steady cost |

The plan for finding and fixing the frame-rate costs, with the evidence so far: `docs/fps-measurement-plan.md`.

Fastball (`C:\Users\Ariel Osvaldo\Documents\mlbts-native`, same game code on Switch) measured the same engine; read
its `docs/frame-rate.md` first. A frame there is game code + GPU replay + GPU tail in series, because the game waits
for its own frame's GPU signal, and replay was dominated by per-draw resource binding. Its rules apply here: same
scene, alternate before/after runs, samplers off for fps numbers.

## Memory (UMA) rules

The design is PLAN.md section 3b. In short: give each memory class a home (VRAM, RAM, or ReBAR at submission);
prefer announced writes (file reads, command-processor writes) over page protection; never write-protect pages that
are imported into the GPU (device losses on NVIDIA); keep protection downgrades few and batched. Dev PC: RTX 3060 Ti 8 GB,
ReBAR on, no `VK_EXT_map_memory_placed`.

## Debugging

- Inspect a cached GPU program offline with `py -3 -I tools/progcache.py extract HASH work/scratch/OUTDIR`.
  Use `list` to find shader hashes. Keep the extracted guest code and SPIR-V under `work/`.
  `tools/build_spvtool.cmd` builds `work/tools/spvtool.exe` (`dis`, `val`, `opt` on a `.spv`, from Kyty's
  SPIRV-Tools). A loop around one `OpSwitch` with a case per guest block is the dispatcher fallback (the CFG
  did not structure); `KYTY_CFG_FALLBACK_LOG=1 KYTY_PROGRAM_CACHE=0` prints each such program and why, and
  `ASTROHYBRID_SHADER_DUMP=<hash,...> ASTROHYBRID_SHADER_DUMP_DIR=<dir>` (with `KYTY_PROGRAM_CACHE=0`) dumps
  its guest code. A GPU-bound shader needs Nsight's stall data first (MCP server `nsight`, `gpu_trace.*`): SPIR-V size alone
  did not predict GPU time (FINDINGS "Dropped", table-mode reads). **After every Nsight GPU Trace check the clock**
  (`nvidia-smi --query-gpu=clocks.gr --format=csv` under load, ~1950 MHz here): a trace that terminates its program
  can leave the GPU locked at the base clock (1410), which slows the game and every measurement. To release it,
  launch a session (`mode` launch, `terminate_after_session` false), detach it and let the program end by itself.
- Boot problems: the first `NotImplemented` or exception in the log names the library and function. Check
  `refs/mlb_pc/src/runtime_mlb.c` and `refs/fastball/runtime/mlb/services.c` for how the MLB engine expects that
  service to answer offline.
- Graphics: RenderDoc 1.43 (`C:\Users\Ariel Osvaldo\tools\renderdoc-1.43`) with the renderdoc MCP server, and
  AnyPS5's frame capture/replay tools. Trace a wrong pixel to its draw before changing anything. The user starts
  `run-hybrid/renderdoc-hybrid.cmd` and takes the captures (F1, two flips, `run-hybrid/_RenderDoc/`); agents only
  analyze them. **Always close RenderDoc when you finish working with the MCP**: close the capture and stop the
  `renderdoc-mcp.exe` replay process you started (check `tasklist`), before ending the task and before any game
  run. The replay holds ~2 GB of VRAM, and with it open the game ran at 25-34 fps instead of 59 (port notes
  2026-12-21).
- CPU reads of GPU-made images: Kyty keeps GPU-written images on the GPU, so a table the CPU copies from one reads
  zeros. `KYTY_READBACK_SIZES` (set in `hybrid-env.cmd`, `256x512` for the skin tone palette) writes images of the
  listed sizes back to guest memory after each GPU write.
- Performance claims: same scene, same machine, before and after, with `KYTY_PACE_LOG` summaries (section "Kyty
  hybrid"); give the median and the 95th percentile frame time, not one fps reading.
