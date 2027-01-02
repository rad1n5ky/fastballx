# FastballX — MLB The Show 26 (PS5) on Windows: plan

Written 2026-12-02, after studying the dump and six reference projects. Facts are tagged **[C]** (confirmed from
the files), **[I]** (inferred) or **[H]** (hypothesis to check).

## 1. What kind of port this is

The PS5 has an x86-64 CPU (AMD Zen 2), so the game's own code can run directly on a PC CPU. Unlike Fastball
(Switch, ARM64 translated to C ahead of time), nothing is recompiled here. The port:

1. **unwraps** the decrypted SELF files (`eboot.bin`, the bundled `.prx` modules) into plain ELF files;
2. **relinks** them into a native Windows program whose imports (by NID) bind to our own implementations of the
   PS5 system libraries (kernel, libc, files, memory, threads, audio, pad, save data, video out ...);
3. **translates the GPU path at run time**: the game writes AMD PM4 command buffers through libSceAgc and ships
   RDNA2 shader binaries; these become Vulkan commands and SPIR-V shaders (cached on disk);
4. **patches a few bytes of game code** at load or relink time, each patch checked against the expected bytes, for
   PC features and for things the host cannot do the same way.

This is the AnyPS5 model. No game code, data or keys are ever in the repository or in a release.

## 2. The dump (`PPSA30630/`)

| Item | Value |
|---|---|
| Title | MLB The Show 26, `PPSA30630`, content ID `UP9000-PPSA30630_00-MLBTHESHOW26SHIP` **[C]** |
| Version | `contentVersion` 01.018.000, SDK `0x12000000`, needs firmware `0x13600000` **[C]** |
| Build | Perforce change 1318290, 2026-09-07 (`CHANGELIST.TXT`) **[C]** |
| Size | about 290 GB: `PS5/` 279 GB (STADIUMS 102 GB, UNIFORMS 73 GB, UNIFORMS25 55 GB, CHARACTERS 19 GB, AUDIO 16 GB, UI 14 GB), `PS4/` 8.4 GB, `CROSS/` 3 GB **[C]** |
| `eboot.bin` | 55 MB SELF (magic `4F153D1D`), 12 records. Record flags have **no encrypted and no compressed bit**, file size = memory size, the text starts with plain x86-64 (`push rbp; mov rbp, rsp`). The inner ELF is `e_type 0xFE10` (ET_SCE_DYNEXEC), OSABI 9, 14 program headers, text about 40 MB **[C]** |
| `sce_module/libc.prx` | decrypted SELF, identical to `PS5/SCE_MODULE/LIBC.PRX` **[C]** |
| `PS5/SCE_MODULE/` | `LIBC.PRX`, `LIBSCEJOBMANAGER.PRX` (72 KB), `LIBSCENPCPPWEBAPI.PRX` (8.3 MB), all decrypted SELFs. Probably loaded with `sceKernelLoadStartModule` from `/app0/PS5/SCE_MODULE/` **[H]** |
| `fakelib/`, `ampr_emu.index` | Not part of the retail package: artifacts of the firmware-backport tool (ampr_emu). Ignore them; the host provides libSceAmpr and libScePlayGo **[I]** (same finding in pcportastrobot's notes) |
| `backport (4.xx to 11.xx)/eboot.bin` | The backported eboot (141 bytes differ from the original). **Use `PPSA30630-app/eboot.bin`, never the backport one** **[C]** |
| `BOOT/CONFIG_MAIN.TXT` | Developer switches the game reads (`#NoWad`, `#FileSys=ROM`, `#NoDOF`, `#FlyCamToggle`, ...): a free debugging lever **[C]** |
| `BOOT/PATCHCONFIG.JSON` | Points at a dev patch server. Must never be contacted **[C]** |
| Assets | `.TEX` 42k, `.MOD` 16.6k, `.XML` 8.5k, `.BVHP`, `.XVAG` 4.6k (Sony audio), `.BK2` 330 (Bink 2 movies), `.AT9`, `.FXBPS5` 498 (compiled shader banks) with `.INLINED.FX` beside them (maybe readable shader source **[H]**), `SHADERLISTPS5*.TXT` **[C]** |

The engine is the same codebase as the Switch build (`MLBPS3/SRC` in Switch build paths) and the PS4 builds, so
game-level knowledge from Fastball and from mlb_pc carries over even where addresses do not **[I]**.

## 3. What the reference projects teach

| Project | Approach | What we take |
|---|---|---|
| **AnyPS5** (boykopovar) | Relinker (C++20) turning a PS5 ELF into a native PE/ELF, plus about 400 reimplemented system libraries (`core/libs/prx`), exports renamed to NIDs. GPU: PM4 interpreter in libSceAgcDriver, RDNA2→SPIR-V recompiler with disk cache, Vulkan. Windows build uses MinGW-w64 GCC (WinLibs 15.2.0). Game patches are TOML files with `expected` bytes. GPL-2.0. | **The base.** Relinker, libraries, `tools/unwrap_self.py`, the patch format, `tools/export_gap.py`/`import_audit.py` for import coverage, and its rules (no fake success, `NotImplemented`, no title-specific hacks in shared code). |
| **pcportastrobot** (Astro Bot) | Stock AnyPS5 first, then a **patch queue** on AnyPS5 (`Source/anyps5/*.patch`) and finally a hybrid: AnyPS5 for CPU and libraries, KytyPS5's GPU stack as `kyty_gpu.dll` standing in for libSceAgc/AgcDriver/VideoOut by NID. Measured AnyPS5's GPU path at 1.2 fps vs Kyty's 29 fps in the heaviest scene. C# launcher, RecompLauncher manifest. | The way of working: pinned AnyPS5 commit + numbered patches, a `Build/Run` layout with `app0` as a **junction to the dump** (no 290 GB copy), measure before choosing a GPU backend, the hybrid seam as a plan B. Their docs (`REVERSE_ENGINEERING.md`, `HYBRID_GPU_PLAN.md`) are a template. |
| **Regaliant** (Demon's Souls) | Its own Rust loader and runtime (load-time patching with iced-x86: `fs:` TLS rewritten to Windows TLS slots, `syscall`→`ud2`, SSE4A rewrite, title fixes as trampolines), its own AGC→Vulkan and RDNA→SPIR-V, launcher with shader pre-play. GPL-3.0. | Ideas, not code: in-game PC settings tab, frame pacing, shader preparation pass, upscalers fed by the game's own motion vectors. Shows that a custom runtime is possible but is the most work. |
| **DemonsSoulsPC** | A C# launcher. 0.1 used AnyPS5's relinker (with a C# port of `unwrap_self.py`); 0.2 switched to a tuned KytyPS5 fork. | Launcher and RecompLauncher integration (`recomplauncher.json`), exit-code messages, settings and save handling. Confirms the engine choice can change late if the launcher is separate. |
| **fastball** (your Switch port of MLB 26) | ARM64→C static recompilation, own runtime, NVN→Vulkan. Playable offline. | The game itself: the offline contract (services that refuse cleanly), the local Packages server and equipment unlocks, the walk-up freeze fix and its lighting analysis, the game's print function and boot sequence, settings menu, frame-rate decoupling, release model (the setup builds on the player's PC, never ships the game), F12 capture and RenderDoc workflow. Addresses do not carry over; the reasoning does. |
| **mlb_pc** (MLB 24, PS4) | bloodborne_pc loader + HLE runtime + shadPS4 renderer, MSYS2 clang. | The closest sibling in ISA and SDK: what MLB needs from libSceJson2, Audio3d (songs), ATRAC9 config fields, mapping addresses away from the game's fixed pools, SSE4A rewrite (98 sites), aspect-ratio and render-resolution findings, the forward renderer layout (no velocity buffer in MLB 24), crowd "table images", player-face bugs. A checklist of likely problems. |

## 3a. Measured: AnyPS5's coverage of MLB 26's imports (2026-12-02)

`tools/import_coverage.py` reads the eboot and the three `PS5/SCE_MODULE` modules and checks every imported function
against AnyPS5's sources (`refs/AnyPS5`, the commit cloned that day). It counts a function as "stub" when its body
starts with `NotImplemented` and as "partial" when it throws only for some inputs. Full list: `work/coverage.json`.

| | Functions |
|---|---|
| Imported from system libraries (libc, JobManager and NpCppWebApi are the game's own modules and not counted) | 985 |
| Implemented | 952 (97 %) |
| Partial (real code that throws for some cases: Json2, Ajm batches, sockets, Http2, AMPR file read) | 27 |
| Stub | 1 (`sceAmprAmmSetPageTablePoolOccupancyNotificationThreshold`) |
| Not in AnyPS5 | 5 (3 libkernel, 2 libSceLibcInternal; names to be looked up) |

All of libSceAgc (211), libSceAgcDriver (44) and libSceVideoOut (18) are present. The NP libraries answer "signed
out", which is the offline contract we want. **Library coverage is not the risk.** A function being present does not
prove it behaves right for every input MLB sends; that only shows at run time.

The risk for graphical fidelity and performance is the **GPU path**: translating PM4 command buffers and RDNA2
shaders to Vulkan, and keeping the PS5's shared CPU/GPU memory consistent on a PC with separate VRAM. That is where
AnyPS5 lost on Astro Bot (pcportastrobot's measurements). Hence the GPU decision in Phase 3, and the renderer track
in Phase 7.

## 3b. Unified memory (UMA): how the others handle it, and our design

On the PS5 the CPU and GPU share one 16 GB memory: the game writes a buffer and the GPU reads it a moment later,
or the GPU writes and the CPU reads. A PC has system RAM and VRAM joined by PCIe. Every port has to decide, per piece
of memory, where the real copy lives and when to copy. Get it wrong and you get either low fps (copies, waits,
barriers) or wrong pictures (stale data). This is the problem the GTA ports are fighting.

### What each project does (read 2026-12-02)

| Project | Model | Measured lessons |
|---|---|---|
| **VIctory-xmem** (Xbox, Linux + AMD) | A **patched Mesa RADV driver** adds a private Vulkan extension (`VkMemoryAliasInfoRADV`): the title's memory is mapped into the GPU at the same addresses, backed per page either by system RAM or by VRAM. A pager promotes GPU-hot pages to VRAM and demotes a page after CPU access (`VICTORY_PAGE_*` settings); CPU reads of VRAM pages go through the card's copy engine. | True sharing, nothing copied per frame. Needs a driver you can patch, so Linux + AMD only. The ideas that carry over: per-page home, budgeted paging passes, demotion after CPU access, never letting "pages seen once" fill VRAM. |
| **DemonsSoulsPC** | Only a launcher. 0.1: AnyPS5. Then the AnyPS5 + Kyty-GPU hybrid. Since 0.2: chenxiao07's **KytyPS5** fork, tuned with env switches (`KYTY_BDA_HOT_EPOCH`, `KYTY_BUFFER_RANGE_FIXES`, `KYTY_BARRIER_BATCH`). | The memory model is Kyty's, below. |
| **KytyPS5 (chenxiao07)** | GPU-resident copies of game buffers and textures, CPU writes caught by page protection (`VirtualProtect`, fault handler), readbacks on a transfer-only queue that waits only for the last writer, dirty ranges only, garbage collection by last use. | Its `.claude/skills/ps5-emu-optimization` notes list measured wins and **dead ends**. Every protection *downgrade* interrupts all cores (1000 pairs/frame cost 3.5–5 %). Pages left writable to avoid faults multiplied uploads 2000×. Constant rings moved to VRAM were slower: the game rewrites them within ~100 µs. Narrowing readbacks halved fps. Native replacement of engine passes *under the translator* was 10–35 % slower (thousands of memory-reuse proofs per frame). |
| **Regaliant** | Guest memory imported into Vulkan (`VK_EXT_external_memory_host`) and bound in place; **VRAM "homes"** for large buffers the GPU writes (a 112 MB cull output: 66 → 8 µs per dispatch); an opt-in VRAM mirror with per-page states. | **Write-protecting pages imported into the GPU caused device losses on an RTX 4090** (3 of 5 runs), so it detects CPU writes from *announced* writes (file reads, driver writes) and sampled hashing instead. |
| **AnyPS5** | Host imports where the driver accepts them, copies otherwise, `GetWriteWatch` write tracking. On NVIDIA Windows, draw inputs are copied (reading host imports was far slower: 164 vs 45 ms of draws on Astro Bot). | pcportastrobot's patches 0001–0020 moved it toward residency (snapshots in ReBAR memory, GPU-produced buffers bound in place, VRAM shadows). |

### This PC (measured with `vulkaninfo`)

RTX 3060 Ti, 8 GB, driver 610.88, Vulkan 1.4. **Resizable BAR is on**: memory type 5 is `DEVICE_LOCAL | HOST_VISIBLE`
over the whole 7.84 GiB heap, so the CPU can write straight into VRAM (writes are fast; CPU *reads* from VRAM are very
slow). Available: `VK_EXT_external_memory_host`, `VK_EXT_memory_budget`, `VK_EXT_pageable_device_local_memory`,
`VK_KHR_buffer_device_address`, `VK_EXT_descriptor_buffer`, `VK_EXT_device_fault`. **Not available:
`VK_EXT_map_memory_placed`**, so VRAM cannot be mapped at the game's own addresses. VIctory's exact trick is impossible on
Windows/NVIDIA. With 8 GB of VRAM against the PS5's 16 GB shared, a budgeted pager is required, not optional.

### Our design: a memory layer we own, driven by what MLB actually does

The memory layer is the one part we write ourselves whatever the GPU backend (AnyPS5's or Kyty's), because it decides
both fps and correctness.

1. **Measure first (Phase 3).** Classify every guest range the GPU touches by who writes and who reads per frame:
   CPU→GPU (constants, rings, streamed vertices), GPU→GPU (render targets, cull and compute outputs), GPU→CPU
   (readbacks: queries, GPU-compressed textures such as the BC7 player portraits Fastball found), and load-once data
   (textures and meshes from disk).
2. **A home per class:**
   - load-once assets: VRAM, uploaded once. We see them arrive through AMPR/APR file reads, so we know exactly when
     and where the data lands. No page faults needed (Regaliant's "announced writes");
   - GPU→GPU: VRAM homes, never copied back unless the CPU really reads them (Regaliant's homes);
   - CPU→GPU per frame: stay in system RAM or are copied through ReBAR at submission. Do not move rings to VRAM
     (Kyty's dead end);
   - GPU→CPU: readback on a transfer queue that waits only for the last writer (Kyty's win), and only for the pages
     written.
3. **CPU-write detection:** announced writes first (file I/O, command-processor writes, our own library calls), page
   protection only for what is left. Never protect imported pages (Regaliant's device losses on NVIDIA). Keep
   protection downgrades few and batched (Kyty's cost data).
4. **VRAM pager:** a budget from `VK_EXT_memory_budget`, eviction by last use, a per-pass move budget like VIctory's
   (`PAGE_PASS_MS` / `PAGE_MOVE_MB`), and demotion of a page the CPU starts touching.
5. **Game knowledge over guesswork:** once Phase 4 runs, name MLB's big pools (render pool, streaming pools, constant
   rings) from their allocation sites and give them fixed homes. This is the step a generic emulator cannot take, and
   it is why a per-game port can beat one.
6. **Later, optional:** a Linux + AMD backend with VIctory-style true shared mapping (patched RADV), for players with
   that setup. Not on Windows/NVIDIA unless a driver adds placed mappings.

Phase 7 (native renderer) is the end state of this: when the engine's PC back end allocates its own resources, each
one's home is known at creation and the UMA problem disappears for it. Kyty's dead end is a warning about the order:
replacing passes while the translator still owns the memory lost speed. So resource ownership moves first, draws
after.

## 4. Strategy

- **Start on stock AnyPS5, pinned to one commit.** It runs PS5 titles on Windows already and is maintained. Getting
  a first boot log costs days, not months.
- **Keep our changes as a patch queue** (`engine/anyps5-patches/NNNN-*.patch`) on top of the pinned commit, like
  pcportastrobot. Generic fixes are written to upstream standards so they can be sent to AnyPS5; MLB-only behaviour
  goes into game patches (TOML) or a separate `libFastballXHost` library, never into shared library code as a
  special case.
- **Choose the GPU backend by measurement, not by guess.** MLB's renderer was forward and fairly light on PS4
  (mlb_pc). AnyPS5's own Vulkan path may be enough; if a match scene is far below 60 fps because of the GPU path,
  evaluate the Kyty hybrid seam that pcportastrobot proved.
- **Never touch the dump.** Read it in place through a junction; build products go to `build/` and `run/`.
- **Offline only**, like Fastball: Exhibition, Road to the Show, Franchise, menus, local saves, and Diamond Dynasty with a
  server on the same PC (docs/diamond-dynasty.md). Online modes are out of scope.

## 5. Phases

Each phase ends in a check you can see. The previous working build stays runnable.

### Phase 0 — Workspace and reconnaissance

1. `git init` in `FastballX/` with a `.gitignore` that excludes `PPSA30630/`, `refs/`, `build/`, `run/`, `work/`,
   `target/` and every game file type. Only code, docs and patches are tracked.
2. Pin AnyPS5 (record the commit in `engine/ANYPS5_COMMIT`), clone it with submodules into `engine/anyps5/`.
3. Unwrap `eboot.bin` and the three `PS5/SCE_MODULE` modules into `work/elf/` (AnyPS5's `unwrap_self.py`, after
   reviewing it, or our own small reader under `tools/`). Record SHA-256 of inputs and outputs in
   `tools/data/expected-01.018.000.json` so every later step can refuse a different game version.
4. Write `docs/recon-report.md`: program headers, TLS size, `SCE_PROCPARAM`, imports per library (with NID names),
   relocation counts, `syscall` and SSE4A sites, `.eh_frame` function count, strings that name subsystems
   (boot, WAD, logging, online), `param.json` memory sizes.
5. Import coverage: compare the imports with AnyPS5's exports (`tools/export_gap.py` / `import_audit.py`). The output
   is the to-do list of missing functions, grouped by library.

**Done when:** the recon report exists and lists every import AnyPS5 does not provide.

### Phase 1 — Build and relink

1. Install the toolchain AnyPS5 documents for Windows: WinLibs GCC 15.2.0 posix-seh UCRT, CMake, Ninja, Python 3,
   Git for Windows with Bash. Turn off Smart App Control and exclude `build/` from Defender (AnyPS5 build notes).
   Keep the checkout path short (Windows 260-character limit).
2. Full build of AnyPS5 (`cmake -G Ninja -DCMAKE_BUILD_TYPE=Release`, then `--target libs`); about an hour.
3. Relink: `relinker --windows --registry work/elf/eboot.elf run/mlb26.exe`, with the module directories
   (`--sce-module-path`, `--module-dir PS5/SCE_MODULE` as needed). Add `--to-intel` only if the PC is Intel.
4. `run/` layout: `mlb26.exe`, `libs/` (hard links to the built `.prx` + MinGW runtime DLLs), and `app0/` as a
   real folder: the relinker writes converted modules into `app0/<module dir>/`, so a junction to the dump would
   let it write into the dump. `app0` holds small copies (eboot, `sce_sys`, `BOOT`, `PS5/SCE_SYS`) and junctions to
   the big data folders. `tools/make_run.py` builds it (create-only, never deletes); `tools/relink.sh` runs it and
   the relinker.

**Done when:** `mlb26.exe` starts and writes a log, wherever it stops.

### Phase 2 — Boot to the title screen

Iterate: run, read the first fatal error or `NotImplemented`, fix, repeat. Expected work areas, from the imports and
the sibling ports:

- **Files:** WAD files and the game's file systems (`CONFIG_MAIN.TXT` switches help here), AMPR/APR async reads
  (libSceAmpr), PlayGo (report everything installed), upper-case paths.
- **Modules:** `sceKernelLoadStartModule` of `PS5/SCE_MODULE/*`; libSceJobManager (bundled, but check what it
  imports); libSceNpCppWebApi (8 MB, PSN web API) must fail every call in the way the game handles offline.
- **Services:** user service (one local user), save data, system service parameters, trophies (local only), NP
  sign-in refused cleanly (see Fastball's `services.c` and mlb_pc's `runtime_mlb.c` for the contracts MLB accepts),
  libSceJson2, random, temporary data.
- **Memory:** flexible and direct memory sizes from `param.json`; keep mappings away from addresses the game later
  maps at fixed places (mlb_pc lost its shaders that way).
- **Audio:** XVAG/AT9 through libSceAjm/AudioOut2, Audio3d objects (MLB's songs), Bink 2 movies (Bink is probably
  linked into the game; check).
- **Find the game's own log function** early (Fastball found the engine's print function) and route it to our log.

**Done when:** the title screen shows with sound and the pad works.

### Phase 3 — Graphics correctness and the GPU decision

1. Menus and a first match on AnyPS5's Vulkan path. Use RenderDoc (MCP server available) and AnyPS5's frame
   capture and replay tools for wrong pictures.
2. Measure fps and frame time split in three scenes: main menu, a match from the pitching camera, a stadium
   fly-in. Use `KYTY_PACE_LOG` summaries (AGENTS.md, "Kyty hybrid").
3. If the GPU path holds the frame far below 60 fps, prototype the Kyty hybrid seam (AnyPS5 keeps CPU and
   libraries; a GPU DLL answers libSceAgc/AgcDriver/VideoOut NIDs), measured in the same scenes.

**Status (2026-12-03): decided for the Kyty hybrid.** AnyPS5's GPU path took ~3 min for the stadium's first lighting
bake and aborts at the menu; the hybrid bakes in 15 s, reaches the menu at 53 s and plays the tutorial game with the
crowd and seats (bindless texture heap) at about 24–28 fps pitching, 8–10 fps in wide shots. Next: find where the
frame time goes and raise it, following `docs/fps-measurement-plan.md`. Details in `docs/port-notes.md`.
4. Shader preparation: 498 shader banks are on disk, so a pre-pass that compiles them into the shader and pipeline
   caches before play is possible; this removes first-sight stutter.

**Done when:** a full exhibition game plays with correct pictures at a measured, recorded frame rate.

### Phase 4 — Game modes and stability

Exhibition, Road to the Show, Franchise, saves across restarts, long soak runs (a whole season sim). Port Fastball's
game-level fixes where the PS5 build has the same behaviour (walk-up freeze: same lighting re-bake? verify first),
the local Packages server and equipment option, with addresses found again in the PS5 eboot by strings and code
patterns.

**Done when:** each mode completes without a crash in a two-hour session.

### Phase 5 — PC features

Settings menu, resolution, aspect ratio (mlb_pc's table and camera findings say where to look), render scale and
upscalers (only once the renderer's passes are identified; MLB 24 had no velocity buffer), frame-rate limit with
normal game speed, keyboard and mouse, controller prompts, HDR, fullscreen toggle, performance overlay.

### Phase 6 — Release

A setup that checks the player's dump (version and hashes), unwraps and relinks **on their PC**, lays out `run/`
with a junction, and ships no game code or data. A `recomplauncher.json` like Fastball's. GPL-2.0 for the engine
parts (AnyPS5's licence).

### Phase 7 — Native renderer track (long term, for the best fidelity and performance)

Any translator (AnyPS5's or Kyty's) pays for reading PM4 packets, recompiling shaders and tracking shared memory at
run time. The best result comes from going one level higher: the MLB engine has per-platform graphics back ends (AGC
on PS5, GNM on PS4, NVN on Switch, where Fastball has already seen names such as
`Engine::NVN::EngineGraphicsContext`). Find the PS5 back end's entry points (match strings and call structure against
the Switch binary), then replace them one at a time with a PC back end that issues Vulkan directly:

1. Identify the engine's graphics interface on PS5: context, render-target, texture, draw and present calls.
2. Hook present and render-target creation first: native resolution, aspect ratio, HDR and upscalers fed by the
   engine's own camera and depth, without guessing from command streams.
3. Move texture and buffer creation to PC memory (device-local VRAM) so the shared-memory tracking is no longer
   needed for them.
4. Move draws pass by pass. The translator stays underneath as the fallback for everything not yet moved, so the
   game keeps running at every step.

Start only after Phase 4 works on the translator. It needs the running game to compare against, and it is the
largest reverse-engineering job in the project.

## 6. Risks

| Risk | Plan |
|---|---|
| Online-heavy boot: the game may wait on PSN, the web API module or the dev patch server | Find each wait and give it the "offline" answer the game already handles; patch the code if none exists |
| GPU memory model (CPU and GPU share memory on PS5) is where AnyPS5 lost most time on Astro Bot | Measure early (Phase 3); Resizable BAR on; hybrid seam as plan B |
| 290 GB of data | Never copy: junction `app0`; later a `.zar` archive is optional |
| AMD-only instructions (SSE4A) | Relinker `--to-intel` on Intel PCs |
| Antivirus and Smart App Control blocking built programs | Exclusions on `build/` and `run/`, documented |
| Game update changes the eboot | Every address and patch is tied to 01.018.000 by hash; a new version gets its own patch file, as in Fastball |
| Upstream AnyPS5 moves fast | Pin a commit; rebase the patch queue deliberately, re-test the three scenes |

## 7. First concrete steps

1. Create the git repo and `.gitignore` (Phase 0.1).
2. Pin and clone AnyPS5 with submodules; install WinLibs GCC and Ninja.
3. Unwrap the four SELF files and write the import list.
4. Start the AnyPS5 build in the background while the recon report is written.
