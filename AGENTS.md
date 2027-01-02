# AGENTS.md — FastballX, MLB The Show 26 (PS5) native on Windows

A native Windows port of **MLB The Show 26 for PS5** (`PPSA30630`, version **01.018.000** only). The game's own x86-64
code runs directly on the PC: AnyPS5's relinker turns the decrypted executable into a Windows program, its imports bind
to reimplemented PS5 system libraries, and the GPU's command buffers and shaders are translated to Vulkan at run time.
It is not an emulator and not a recompilation to C.
Goal: offline play (Exhibition, Road to the Show, Franchise, Diamond Dynasty with a server on the same PC, menus, local
saves) at a stable 60 fps. Online play is out of scope ([docs/diamond-dynasty.md](docs/diamond-dynasty.md)).

**Current path: the Kyty hybrid** (section below). AnyPS5 runs the game's code and system libraries; KytyPS5 int21's GPU
stack, built as `kyty_gpu.dll`, answers libSceAgc, libSceAgcDriver and libSceVideoOut. The menu runs at 60 fps; heavy
match scenes do not yet, and that is the open problem. AnyPS5's own GPU path is no longer developed (its
run folder `run/` was deleted on 2026-12-25).

| Read | For |
|---|---|
| [FINDINGS.md](FINDINGS.md) | Open performance issues with a proposed fix, and what was fixed or dropped. Read it before choosing what to work on |
| [docs/port-notes.md](docs/port-notes.md) | What was found and changed, newest first, with the evidence |
| [docs/frame-analysis.md](docs/frame-analysis.md) | Where a heavy frame's time goes and which reworks are worth building |
| [docs/kyty-switches.md](docs/kyty-switches.md) | Every Kyty switch: measuring, checking, tuning |
| [docs/upscalers.md](docs/upscalers.md) | DLSS, FSR and frame generation: where they work in the frame, what went wrong before |
| [docs/frame-replay.md](docs/frame-replay.md) | Replaying recorded frames with the game closed |
| [docs/fps-measurement-plan.md](docs/fps-measurement-plan.md) | How frame-rate costs are found |
| [PLAN.md](PLAN.md) | Roadmap and design (memory: section 3b) |
| [docs/building.md](docs/building.md) | Setting up a PC to build this: tools, checkouts, the game, first build |
| [docs/release.md](docs/release.md) | The players' download: launcher, setup, how a release is made and checked |

**Paths.** Nothing here depends on whose PC it is, and it stays so: `C:\fbx` is a junction to the checkout, wherever that
is (`tools\setup_dev.cmd` makes it), `tools/dev-env.cmd` finds the build tools, and everything else is relative to the
checkout. Write no user folder (`C:\Users\<name>`) into a tracked file; the commit hook refuses it.
Measurements in these documents are from the development PC (Ryzen 5 5600X, RTX 3060 Ti 8 GB, 32 GB, Windows 11).

Sister project: **Fastball** (https://github.com/sam110411/fastball), the same game for Switch, recompiled from ARM64. Its game-level findings apply here (offline services, walk-up freeze,
Packages server, settings; `docs/frame-rate.md` for the engine's frame); its addresses do not.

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
  hand an implementation back to the user because it looks long or large. Once a plan is chosen, build it step by step
  (switch, verify mode, measurement) until it is done or the evidence says it does not pay. Describe work by its steps
  and risks, not by an estimated duration.
- Always write and edit files with the Edit and Write tools, never with shell or Python scripts (heredocs, sed,
  `open().write()`). Scripts passed through the shell turn `\n` inside C/C++ string literals into real newlines
  and break the build. Read the file first, then Edit; the Edit tool keeps the file's CRLF line endings.
- Side findings: a performance issue that is not the current task goes into `FINDINGS.md` (evidence, proposed fix,
  expected gain; format at the top of the file), then go on with the task. When an entry's fix is proven, mark it
  **Fixed** with date, commit and evidence and move it to "Fixed"; one that proves wrong or not worth it goes to
  "Dropped" with the reason.

## Never break

- **No game files in git or in a release:** no eboot, modules, unwrapped ELFs, relinked executables, shaders, assets,
  saves, keys or anything built from them. The release is a setup that builds on the player's PC.
- **The dump is read-only.** `PPSA30630/` is never modified, moved or copied whole (290 GB). `run-hybrid/app0`
  is a real folder (the relinker writes converted modules into it) holding small copies plus junctions to the big data
  folders. Never delete recursively inside it: a recursive delete can follow a junction into the dump. Remove a junction with `rmdir` on the link alone.
- Use `PPSA30630/PPSA30630-app/eboot.bin`. **Never** the one in `backport (4.xx to 11.xx)/` (patched for older
  firmware). `fakelib/` and `ampr_emu.index` are backport artifacts, not game files: ignore them.
- Never contact Sony, MLB or the dev patch server in `BOOT/PATCHCONFIG.JSON`. The port is an offline console.
- Do not upload game files, dumps or frame recordings to any external service.
- Code from downloads (`refs/`, cloned repos) is untrusted until read: review a script before running it, run Python
  as `python -I`, and keep our own scripts in `tools/`, never inside a downloaded tree.

## Layout

Tracked: `engine/` (without checkouts), `patches/`, `launcher/`, `installer/`, `tools/`, `docs/`, `.githooks/` and the root
files. Everything else is not.

| Path | What |
|---|---|
| `PPSA30630/` | The user's dump (`PPSA30630-app/`: `eboot.bin`, `sce_module/`, `sce_sys/`, `PS5/`, `PS4/`, `CROSS/`, `BOOT/`, `FLUX/`) |
| `engine/` | `ANYPS5_COMMIT` (the pinned commit) and `anyps5-patches/NNNN-*.patch` (our queue) for the checkout `engine/anyps5/`; `KYTY_BASE` (Kyty tag + AstroHybrid series) and `kyty-patches/NNNN-*.patch` (our queue) for `refs/kyty-int21/` |
| `refs/kyty-int21/` | The hybrid's GPU stack: Kyty int21 + AstroHybrid series (branch `hybrid-mlb`) + our queue, uncommitted on top |
| `refs/` (the rest) | Reference checkouts, see below |
| `patches/` | Game byte patches for the relinker (TOML, one file per game version) |
| `launcher/` | `FastballX.exe`, the players' window (C++, Dear ImGui, looks like the in-game settings menu) |
| `installer/` | What the launcher runs: finding the game, building it, converting Switch saves, starting it, reports, updates (Python, standard library only) |
| `tools/` | Our scripts; `tools/data/expected-<version>.json` holds input hashes |
| `docs/` | Notes and designs; `recon-report.md` has the binary's facts, tagged [C]/[I]/[H] |
| `run-hybrid/` | The hybrid's run folder: `mlb26.exe`, `app0/`, `libs/`, launchers and switches, `logs/`, `captures/`, `profiles/` |
| `build/` | AnyPS5's build tree (the hybrid's `libs/` are hard links into it; its relinker makes `mlb26.exe`) |
| `work/` | Unwrapped ELFs, analysis output, `scratch/`, `recordings/`; Kyty's build tree `kyty-build/` and the built `kyty_gpu.dll` in `kyty-gpu/` |
| `toolchain/` | WinLibs GCC 15.2.0 r7 (`mingw64/`), Ninja 1.13.2 |

Only `kyty-int21` and `pcportastrobot` are needed to build (`tools/setup_kyty.sh` fetches both). The rest of `refs/` is
whatever public projects a developer cloned to read; a path into it in these documents means that project's own repository.
Worth knowing: **pcportastrobot** (Astro Bot; the hybrid's design and base series), **KytyPS5-chenxiao07**
(DemonsSoulsPC's engine; read `.claude/skills/ps5-emu-optimization/references/general.md` for measured wins and dead ends
before any memory or GPU work), **larp** (Xbox Series layer on D3D12; `docs/command-processor-rework.md`), **VIctory-xmem**
(UMA pager on patched RADV), **show26-pc** and **anykyty** (another port of this game and its runtime;
`docs/show26-pc.md`), **mlb_pc** and **fastball** (how the MLB engine expects its services to answer).

## Engine rules (from AnyPS5, keep them so fixes can go upstream)

- An export we cannot implement calls `NotImplemented_nid_no_patch(__func__)`. Never return a made-up success.
- Implement a function for every input. Never special-case a value, ID or path seen in MLB's trace inside AnyPS5's
  libraries; MLB-only behaviour goes into a game patch or a library of our own (`host/`, not created yet).
- AnyPS5 and Kyty changes are numbered patches (`engine/anyps5-patches/`, `engine/kyty-patches/`; conventional-commit
  subjects). Before ending a task that changed either checkout, refresh its queue so a fresh checkout gets the work
  (`git add -N <new files>`, then `git diff --binary HEAD -- <files>` into the patch), and check it applies to a clean
  tree.
- Changing the pinned commit means rebasing the queue and re-testing the reference scenes (menu, match, fly-in).

## Game patches

- TOML in AnyPS5's patch format: each entry has `target`, `va`, `expected` and `value`; the relinker refuses a patch
  whose bytes differ, so a patch can never apply to another game version.
- Every patch has a comment: what the game does there, the address and instructions before and after, why it is safe.
  Fastball's `tools/data/patches-1.0.20.txt` is the model.
- Addresses are virtual addresses of the unwrapped 01.018.000 `eboot.elf`. Find Fastball/mlb_pc sites again by strings
  and code patterns, never by copying addresses.
- The game's own developer switches are in `BOOT/CONFIG_MAIN.TXT` of the dump (use a path overlay, never edit the dump).

## AnyPS5: build

- Toolchain: WinLibs GCC (the one AnyPS5 pins) and Ninja in `toolchain/`, CMake 4.2, Python 3.13 (`py -3 -I`; `python`
  is only the Store alias), Git for Windows with Bash. Smart App Control is off.
- Everything builds through the junction `C:\fbx` → this folder, to stay under Windows' path-length limit.
- `tools/build_engine.sh [configure|build|libs|all]` builds AnyPS5 into `build/` (tests off).
- `PS5/SCE_MODULE` is not converted: the game loads JobManager and NpCppWebApi through `sceSysmoduleLoadModule`, which
  AnyPS5's own libraries answer.
- AnyPS5 with its own GPU path (only to check something without Kyty): `tools/relink.sh` checks the game hashes and
  makes `run/` again (`tools/make_run.py`).
- Switches: `ANYPS5_LOG_FILE=<path>`, `APS5_LOG_SYNC=1` for ordered logs, `--trace-imports` at relink time; full list in
  `engine/anyps5/docs/dev/ENVIRONMENT.md`.

## Kyty hybrid (the current path)

**How it fits together.** `run-hybrid/mlb26.exe` is the relinked eboot plus `--frame-red-zone` (Kyty write-protects guest
GPU memory, so guest stores fault, and Windows writes the exception frame over the System V red zone). In
`run-hybrid/libs/`, `libSceAgc.prx`, `libSceAgcDriver.prx` and `libSceVideoOut.prx` are tiny forwarder DLLs whose exports
point at `kyty_gpu.dll` by NID (`refs/kyty-int21/src/hybrid/kytyGpuNids.inc`). `APS5_GPU_ENGINE=kyty` makes AnyPS5's
kernel hand guest memory to Kyty (AnyPS5 patch 0002, which also adds `libKytyGpuHost`, copied as `kyty_gpu_host.dll`).

### Build

Needs Visual Studio 2022 Build Tools, LLVM (clang-cl) and glslang 16.6. `tools/dev-env.cmd` finds them in their usual
places; `FBX_VCVARS`, `FBX_LLVM` and `FBX_GLSLANG` point it elsewhere ([docs/building.md](docs/building.md)).

1. `tools/setup_kyty.sh` once, if `refs/kyty-int21` is missing; then `cmd //c "tools\\build_kyty.cmd configure"`.
2. After each Kyty change: `cmd //c "tools\\kyty_ninja.cmd -k 0"` (compile), then `cmd //c "tools\\build_kyty.cmd dll"`
   (link `kyty_gpu.dll` into `work/kyty-gpu`).
3. `py -3 -I tools/make_run_hybrid.py` copies the DLL into `run-hybrid/` and rebuilds the shims.

- After an AnyPS5 library change: `tools/build_engine.sh libs`, then step 3. After a relinker or game-patch change:
  `tools/relink_hybrid.sh`. `mlb26.exe` is locked while the game runs: check `tasklist` first.
- A recompiler change invalidates Kyty's program cache: the first start after it recompiles every shader.
- `tools/build_kyty_variant.cmd` builds variants in their own trees for A/B runs.
- **Speed profile (PGO).** The build is x86-64-v3 + LTO, plus PGO with `work/pgo/kyty.profdata` when it exists.
  `bash tools/train_kyty_pgo.sh` makes the profile from the recordings in `work/recordings/` and one unattended match
  (no player needed), then `configure` again. Retrain only after a batch of larger command-thread changes, when a new
  kind of heavy scene was recorded, or before a release: a retrain after one change gave nothing measurable, and a stale
  profile is safe. But a function whose code changed loses its profile: a change to the busiest functions (a draw's
  commit) looks up to 0.8 ms slower than it is until the profile is retrained (`replay` step alone will do).

### Run

- **The user** starts `run-hybrid/play-hybrid.cmd` (logs in `run-hybrid/logs/`). Copy a log that holds evidence to
  `work/scratch/` before the next launch overwrites it.
- **Settings menu:** F1 in the game, or both sticks pressed on the pad (L3 + R3): frame-rate limit (above 60 too), overlay,
  fullscreen, volume, vibration. Kept in `run-hybrid/settings.ini`, the player's own file: never delete or edit it.
  Agents' runs ignore it (`KYTY_SETTINGS_FILE=off`) and stay at 60 unless `ASTROHYBRID_FPS_LIMIT` says otherwise.
- **Smoke run for agents:** `AFTER_MENU=120 bash tools/hybrid_smoke.sh work/scratch/hybrid-runN 400` stops that many
  seconds after the main menu and copies the logs.
- Start every smoke or game run itself as the background task (Bash `run_in_background`) and wait for its completion
  notification. Never launch a separate command to wait on it (`sleep`, polling its output file, a wait loop).
- **A match without the player:** `bash tools/auto_match.sh work/scratch/<name> <seconds> APS5_PLAYGO_UNLISTED_CHUNKS=0,1
  [VAR=value]` starts the full game, goes through the menu into an exhibition match (~2 minutes), plays it by pressing
  cross and stops it that long after gameplay began. Views differ from run to run: compare two settings inside one match
  with a live switch (`tools/live_ab.py run`, 2 s each). Not while the user plays or wants the PC.
- When the user plays instead: `GAMEPLAY_FOR=70` (instead of `AFTER_MENU`) with `hybrid_smoke.sh` waits for gameplay
  (`ATT_SCREEN: Gameplay_ready` in the log) and stops 70 s after it starts.
- **Summary:** pass `KYTY_PACE_LOG=C:/fbx/run-hybrid/logs/pace.csv`, copy it into the run folder, then
  `py -3 -I tools/run_summary.py work/scratch/hybrid-runN --last 60`.

### Measure

| To find out | Use |
|---|---|
| Whether a change made frames faster, without the player | **Replay:** the user records a heavy scene with `run-hybrid/play-record.cmd` and F10 (into `work/recordings/`); `bash tools/replay.sh work/scratch/<name> work/recordings/<rec> [VAR=value]` plays it with the game closed, `tools/replay_compare.py` compares. Use it for every command-thread change before asking for a match |
| Why a scene is slow | **F12** in the game (20 s), then `py -3 -I tools/capture_report.py latest` |
| Where stutters come from over a session | The user starts `run-hybrid/profile-run.cmd` (`profile-full.cmd`: the full game); on exit `tools/run_report.py` writes `run-hybrid/profiles/run-<date>-<time>/report.txt`. Agents: `KYTY_RUN_PROFILE=1 KYTY_RUN_PROFILE_DIR=C:/fbx/work/scratch/<dir> KYTY_CAPTURE_GPU_OPS=0` with `hybrid_smoke.sh`, then `py -3 -I tools/run_report.py work/scratch/<dir>` |

- Compare the same scene on the same machine, before and after in alternating rounds, samplers off. Give the median and
  the 95th percentile frame time, not one fps reading.
- A setting switched inside a match: judge it with `tools/switch_check.py` (switch in random order). Heavy scenes are a few
  moments a match, so chance alone makes 1-2 ms there. Believe p < 0.02 only, and repeat a surprising gain in a second match.
- Compare replay with replay only, and confirm a gain once live. Menu gains do not predict match gains.
- Warm the shader caches before timing, and discard runs that froze to compile.
- Details, file formats and all other switches: [docs/kyty-switches.md](docs/kyty-switches.md). New switches are
  documented there, not here.

### Known traps

- `KYTY_LABEL_MODE=split` and `KYTY_HANG_WATCHDOG=0` are required (set in `tools/hybrid-env.cmd`). The watchdog's stack
  walk faults inside its own `__try`, AnyPS5's vectored crash handler sees the fault first and prints a FATAL report
  although the game goes on. Any in-process sampler that walks guest stacks has the same problem: sample from outside
  (`tools/thread_sampler.cpp`) or copy the stack first, as `KYTY_CP_SAMPLER` does.
- Kyty keeps GPU-written images on the GPU, so a table the game's CPU copies from one reads zeros; `KYTY_READBACK_SIZES`
  lists the image sizes that are written back (skin tone palette).
- Run `shader_recompiler_compute_tests` one instance at a time: each reserves a lot of memory.

## Memory (UMA) rules

The design is PLAN.md section 3b. In short: give each memory class a home (VRAM, RAM, or ReBAR at submission);
prefer announced writes (file reads, command-processor writes) over page protection; never write-protect pages that
are imported into the GPU (device losses on NVIDIA); keep protection downgrades few and batched. Dev PC: RTX 3060 Ti 8 GB,
ReBAR on, no `VK_EXT_map_memory_placed`.

## Debugging

- **Boot:** the first `NotImplemented` or exception in the log names the library and function. Check
  `refs/mlb_pc/src/runtime_mlb.c` and `refs/fastball/runtime/mlb/services.c` for how the MLB engine expects that
  service to answer offline.
- **Shaders:** `py -3 -I tools/progcache.py extract HASH work/scratch/OUTDIR` extracts a cached GPU program (`list` finds
  hashes); keep guest code and SPIR-V under `work/`. `tools/build_spvtool.cmd` builds `work/tools/spvtool.exe` (`dis`,
  `val`, `opt` on a `.spv`). A loop around one `OpSwitch` with a case per guest block is the dispatcher fallback: the
  control flow did not structure (`KYTY_CFG_FALLBACK_LOG`).
- **A GPU-bound shader** needs Nsight's stall data first (MCP server `nsight`, `gpu_trace.*`): SPIR-V size alone did not
  predict GPU time. **After every Nsight GPU Trace check the clock** (`nvidia-smi --query-gpu=clocks.gr --format=csv` under
  load, ~1950 MHz here): a trace that terminates its program can leave the GPU locked at the base clock (1410), which
  slows the game and every measurement. To release it, launch a session (`mode` launch, `terminate_after_session` false),
  detach it and let the program end by itself.
- **Wrong picture:** RenderDoc 1.43 (`%RENDERDOC_DIR%`, or where `tools/renderdoc-hybrid.cmd` looks) with the renderdoc MCP server. Trace a
  wrong pixel to its draw before changing anything. The user starts `run-hybrid/renderdoc-hybrid.cmd` and takes the
  captures (F1, two flips, `run-hybrid/_RenderDoc/`); agents only analyze them. **Always close RenderDoc when you
  finish**: close the capture and stop the `renderdoc-mcp.exe` replay process you started (check `tasklist`) before ending
  the task and before any game run. It holds ~2 GB of VRAM, and the game ran at 25-34 fps instead of 59 with it open.
