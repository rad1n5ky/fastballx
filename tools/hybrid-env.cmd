@echo off
rem Environment of the Kyty hybrid, shared by play-hybrid.cmd and profile-hybrid.cmd (tools/make_run_hybrid.py
rem copies it into run-hybrid/ and generates kyty-preset.cmd next to it). The launchers call it after setting
rem their own switches: every tuning line below keeps a value that is already set, so a terminal or a
rem launcher can override any of them.
rem
rem FASTBALLX_KYTY_TUNING=0 skips the tuning and the preset: Kyty's built-in defaults, as every run before
rem 2026-12-03. Use it for before/after comparisons.

set "APS5_GPU_ENGINE=kyty"
rem The settings of the first run that reached the menu.
set "KYTY_LABEL_MODE=split"
rem Kyty's hang watchdog walks every thread's stack when the GPU stalls 5 s (a long shader compile at the
rem menu is enough). A walk through a guest frame faults inside its own __try, but AnyPS5's crash handler
rem sees the fault first and prints a FATAL report although the game goes on. Set before the preset, whose
rem "auto" would turn it on.
set "KYTY_HANG_WATCHDOG=0"
rem Black faces (FastballX, Kyty patch 0023): the game fills its skin tone palette (SkinTonePalette2016,
rem 256x512) on the GPU once, then its CPU copies the palette's memory into a table and looks skin colours up
rem there. Kyty kept GPU-written images on the GPU, so the table held zeros and every face whose skin is
rem tone-scaled rendered black (eyes, beard and relief intact; mlb_pc found the same on MLB 24). Images of
rem these sizes are written back to guest memory after each GPU write. Correctness, not tuning: set before
rem FASTBALLX_KYTY_TUNING=0 skips the rest. Set KYTY_READBACK_SIZES=0 to turn it off. Menu with it on: 59.3 fps,
rem the same as before (hybrid-run703; a 2 GB RenderDoc replay left open on the 8 GB card had made runs 28-34 fps).
rem Hair physics samples a 512x512 scalp map on the CPU to anchor the guides. Limit this readback to
rem VK_FORMAT_R16G16B16A16_UINT (95, Kyty patch 0026) to skip unrelated render targets of this size.
if not defined KYTY_READBACK_SIZES set "KYTY_READBACK_SIZES=256x512,512x512@95"
rem A created club's logo and uniform (Kyty patch 0027): the game draws them on the GPU, packs them with its own compute
rem programs and saves them from the CPU (download0/ARENAUNIFORMS). The files came out empty, so the logo was missing in
rem play. A list of sizes is not enough here: its copies reach the game's memory after the game has heard that the GPU is
rem done (KYTY_EOP_AHEAD). This watches the memory, and the first read there waits for its picture. Files are written from
rem such memory, too: AnyPS5 patch 0012. Set KYTY_AUTO_IMAGE_READBACK=0 to turn it off.
if not defined KYTY_AUTO_IMAGE_READBACK set "KYTY_AUTO_IMAGE_READBACK=1"
rem The start's legal text behind a menu page: the game clears its 3D scene (2560x1440, 4 samples) through the metadata
rem alone (CMASK), and Kyty leaves that clear out for multisampled pictures unless this is 1. Set KYTY_CMASK_MSAA=0 to
rem turn it off.
if not defined KYTY_CMASK_MSAA set "KYTY_CMASK_MSAA=1"
rem Controllers (Kyty patch 0068). The game gets one pad, and Kyty gave it the first one Windows lists for good:
rem an idle virtual pad (remote desktop, Steam) kept a real Xbox pad from doing anything. "auto": the pad last
rem connected or used plays (also ps, xbox, switch, generic; 0 would be auto too, unset is the old behaviour).
if not defined ASTROHYBRID_PAD_PREFER set "ASTROHYBRID_PAD_PREFER=auto"
rem On a pad without a touchpad (Xbox), View clicks the touchpad.
if not defined KYTY_PAD_VIEW_TOUCHPAD set "KYTY_PAD_VIEW_TOUCHPAD=1"
rem Xbox button icons over the game's PlayStation ones (Kyty patch 0093), while a pad with Xbox labels plays or the
rem settings menu says so. The file (tools/data/, made by tools/button_icons/) lies in the run folder; 0 or a file
rem that is not there: the game's own icons.
if not defined KYTY_TEXTURE_PACK set "KYTY_TEXTURE_PACK=xbox-buttons.pack"
rem The player's settings (frame-rate limit, fullscreen, overlay, vibration, ...) are in settings.ini here, written by
rem the in-game settings menu: F1, or the pad's two sticks pressed together (L3 + R3). A variable set before the start wins
rem over the file: ASTROHYBRID_FPS_LIMIT=30 (10-360, or unlimited), KYTY_GPU_FULLSCREEN, ASTROHYBRID_OVERLAY, ...
rem Ctrl+F2 steps through the same frame-rate limits.
if not defined KYTY_FPS_LIMIT_HOTKEY set "KYTY_FPS_LIMIT_HOTKEY=1"
rem Above 60 frames a second the game must not sleep to 60 in its own code: Kyty sets this byte while the limit is
rem above 60 or off, and the game patch frame_unlock_* reads it. The game measures its time step, so it keeps its speed.
if not defined KYTY_GUEST_UNLOCK_FLAG set "KYTY_GUEST_UNLOCK_FLAG=0x40757fd"
rem DLSS and FSR (settings menu, Graphics) let the game draw its scene smaller: the engine's own render scale and the byte
rem that makes it build its targets again (docs/upscalers.md). Nothing is written while the upscaler is off or at Native.
if not defined KYTY_GUEST_RENDER_SCALE set "KYTY_GUEST_RENDER_SCALE=0x35bf044,0x3ab01bc"
rem F12 records a 20 s performance capture of the scene on screen (one beep at the start, two at the
rem end, F12 again ends it early) into run-hybrid\captures\cap-<date>-<time>\: per-frame timings of the
rem game, the command thread and the GPU, page faults, profiler counters and timestamped call stacks.
rem py -3 -I tools\capture_report.py <folder> explains the slow frames. Idle until F12 (measured, see
rem docs/port-notes.md). KYTY_CAPTURE_SECONDS sets the length; KYTY_CAPTURE_GPU_OPS=1 adds the GPU
rem time per render pass of one frame every 2 s (those frames run slower and are left out of the timings).
if not defined KYTY_CAPTURE_KEY set "KYTY_CAPTURE_KEY=1"
if not defined KYTY_CAPTURE_GPU_OPS set "KYTY_CAPTURE_GPU_OPS=1"
set "FASTBALLX_PRIORITY=normal"
if "%FASTBALLX_KYTY_TUNING%"=="0" goto defaults

rem Kyty's built-in defaults are its slow, safe settings: its release ships u59-preset.json (about 100
rem switches: command recorder, draw reuse, program cache, deferred re-protection, ...) and warns when a
rem start lacks it. Astro Bot's hybrid (refs/pcportastrobot/Run-AstroHybrid.bat) runs with it plus the
rem measured settings below; MLB's hybrid ran without any of them until 2026-12-03.
rem
rem Submits: Kyty submits early whenever the GPU is idle (every 8 draws or dispatches). MLB's frame is
rem command-thread bound, so the GPU is always idle and the wide shot made about 850 submits a frame,
rem 11 ms of the command thread (profile-b-20261203-133716-702, CpGaps "flush"). Optional submits at
rem most every 500 us; waits, flips and readbacks still submit at once.
if not defined KYTY_SUBMIT_MIN_INTERVAL_US set "KYTY_SUBMIT_MIN_INTERVAL_US=500"
rem Since 2026-12-24 the GPU is the limit of the close-ups instead, and every submit costs it time: the
rem render pass ends and the hair starts over in small batches. While the GPU has two or more submits
rem still to do, submits keep 2 ms apart and the game's ~54 command lists a frame are joined (Kyty 0051;
rem replays: 18.2 to 17.2 ms, 20.4 to 18.7, wide shot 17.5 to 17.2).
if not defined KYTY_SUBMIT_BUSY_US set "KYTY_SUBMIT_BUSY_US=2000"
if not defined KYTY_SUBMIT_BUSY_DEPTH set "KYTY_SUBMIT_BUSY_DEPTH=2"
rem Its other half: a game thread that writes next to bytes the GPU owns no longer waits for the GPU
rem (12 ms a frame in a live close-up). Without this, the longer submits make that wait longer still.
if not defined KYTY_WRITE_FAULT_UNOWNED set "KYTY_WRITE_FAULT_UNOWNED=1"
rem Graphics slices end every 512 draws instead of 128 (fewer slice-end flushes; Astro Bot's setting).
if not defined KYTY_GFX_SLICE_DRAWS set "KYTY_GFX_SLICE_DRAWS=512"
rem Command thread at THREAD_PRIORITY_HIGHEST, draw-prep helpers at its priority with short spins, the
rem process above normal (Astro Bot A/B: about 1.2 ms less command-thread time per frame).
if not defined KYTY_CP_PRIORITY set "KYTY_CP_PRIORITY=2"
if not defined KYTY_DRAW_PREP_PRIORITY set "KYTY_DRAW_PREP_PRIORITY=2"
if not defined KYTY_DRAW_PREP_SPIN_US set "KYTY_DRAW_PREP_SPIN_US=10"
if not defined KYTY_DRAW_PREP_COLD_SPIN_US set "KYTY_DRAW_PREP_COLD_SPIN_US=5"
rem Three draw-prep helpers instead of Kyty's six: on the 6-core dev PC six share cores with the command thread.
rem Menu p95 18.6-18.8 ms vs 19.3-19.6 (2 rounds); gameplay capture: commit 5.22 vs 5.65 us a draw, head waits
rem +0.28 ms, net about -0.4 ms of command thread a frame (FINDINGS.md).
if not defined KYTY_DRAW_PREP_WORKERS set "KYTY_DRAW_PREP_WORKERS=3"
set "FASTBALLX_PRIORITY=abovenormal"
rem A deferred unprotect skips the region's host lock when its pages are already settled; texture binding
rem memo of 32768 entries (common/astroHybrid.h).
if not defined ASTROHYBRID_OPT_1 set "ASTROHYBRID_OPT_1=1"
if not defined ASTROHYBRID_OPT_2 set "ASTROHYBRID_OPT_2=1"
rem Read-only half of the buffer binding memo's epoch fast path (the writable half corrupted cloth in
rem Astro Bot; "read" is its shipped setting).
if not defined ASTROHYBRID_COMMIT_EPOCH_FASTPATH set "ASTROHYBRID_COMMIT_EPOCH_FASTPATH=read"
rem Formatted buffer reads of pages with no image on them go through that binding memo too (they are
rem plain reads there): about 0.13 ms a frame less dispatch binding in the menu (hybrid-run374-381), every
rem texel read of the menu qualified, verify mode 0 mismatches. KYTY_TEXEL_READ_MEMO=verify checks it.
if not defined KYTY_TEXEL_READ_MEMO set "KYTY_TEXEL_READ_MEMO=1"
rem A depth target the draw clears whole (load-op clear over every texel) is not re-uploaded from memory
rem first: compute passes reuse the depth targets' memory every frame, so each was uploaded (~575 MB/s in
rem the menu) only to be cleared. GPU busy -0.2 ms a frame median, -0.5 ms p95 in the menu
rem (hybrid-run408-411); KYTY_DEPTH_CLEAR_DISCARD=verify counts and checks it (0 mismatches).
if not defined KYTY_DEPTH_CLEAR_DISCARD set "KYTY_DEPTH_CLEAR_DISCARD=1"
rem Image sets: a stage's textures (program + T# words) are resolved once and reused while their images'
rem change counters hold (dense per-slot records, not the image objects); only changed members are
rem transitioned, and draw-run records and recalls use the sets. Menu draw commit 10.3 -> 9.3 ms a frame,
rem game frame p95 21.0 -> 19.9 ms (hybrid-run446-449). KYTY_IMAGE_SETS=verify and
rem KYTY_IMAGE_SET_MARKS_VERIFY=1 check it (0 mismatches). docs/table-mode.md.
if not defined KYTY_IMAGE_SETS set "KYTY_IMAGE_SETS=1"
rem Table mode, stages 1 and 3 (docs/table-mode.md): graphics shaders read their buffers by device address
rem from a table in their shader data, and their images and samplers come from one persistent descriptor set
rem per image set, bound by handle. Draw runs off with it: a run's record (each start draw's image marks,
rem recall copies) then costs more than its continuations save. Menu A/B, alternating, last 40 s (hybrid-
rem run521/522/524 old settings, 523/525 these): draw commit 9.3-9.97 -> 7.87-8.74 ms a frame, 9.4-9.7 ->
rem 8.2-8.4 us a draw, game frame median 17.2-17.7 -> 16.8-17.0 ms, p95 21.0-21.2 -> 19.2-19.3 ms, frames
rem over one vblank 132-162 -> 31-67. Not yet measured in the wide shot, where draw runs continue more
rem draws (37 %). Changes the shader cache key: the first start after switching recompiles every shader.
rem FASTBALLX_TABLE_MODE=0 restores the earlier settings (no tables, draw runs on).
if "%FASTBALLX_TABLE_MODE%"=="0" goto table_mode_done
rem Buffer tables off again since 2026-12-23: with them every shader constant is a load through a pointer with its
rem own check, without them constants are uniform buffers, which NVIDIA reads for almost nothing. Replays,
rem alternating: close-ups 24.3 to 23.3 and 21.0 to 19.9 ms a frame, wide shot 21.0 to 19.9 ms, command thread there
rem 16.8 to 16.0 ms; the picture is the same pixel for pixel. Image tables stay on, draw runs stay off (still slower).
if not defined KYTY_TABLE_BUFFERS set "KYTY_TABLE_BUFFERS=0"
if not defined KYTY_TABLE_IMAGES set "KYTY_TABLE_IMAGES=1"
rem Constants from the start of their uniform buffer (Kyty 0045): without the run-time offset the driver reads them
rem inside the instructions instead of keeping each in a register. Close-ups 23.67 to 23.25 and 20.24 to 20.06 ms a
rem frame, wide shot unchanged, same picture pixel for pixel. Changes what the driver compiles, not the shader cache.
if not defined KYTY_CONSTANT_BASE set "KYTY_CONSTANT_BASE=1"
rem A second, uniform view for tables with constant reads and others (FastballX, Kyty patch 0049): one looked-up read
rem used to put a whole table on the slow path (skin shader: 255 single-word loads, now 114). Alternating replays: one
rem batter 18.97 to 18.66 ms a frame, two batters and the wide shot -0.06 ms (noise), same picture. Changes the shader
rem cache key: the first start after switching recompiles every shader. Set KYTY_UNIFORM_VIEWS=0 to turn it off.
if not defined KYTY_UNIFORM_VIEWS set "KYTY_UNIFORM_VIEWS=1"
if not defined KYTY_DRAW_RUN set "KYTY_DRAW_RUN=0"
rem Plain read-only buffer tables use one loop per graphics stage. Wide shot 47.24 to
rem 48.92 FPS, faster in 7/8 pairs. Set 0 for the original path, verify to compare decisions.
rem See docs/draw-read-bindings.md.
if not defined KYTY_DRAW_READS set "KYTY_DRAW_READS=1"
:table_mode_done
rem Persistent shader, program and pipeline caches (run-hybrid\_PipelineCache): without a title ID the
rem hybrid never opens them and recompiles shaders every start and during play. Derived from the game's
rem shaders: never commit or ship that folder.
if not defined ASTROHYBRID_CACHE_TITLE_ID set "ASTROHYBRID_CACHE_TITLE_ID=PPSA30630"
rem Write faults on GPU-written pages: the faulting game thread hands the readback to the command thread
rem and waits (SendCommandSync, then the copy). In the wide shot that was 253 of a fault's 295 us
rem (profile-b-20261203-133716-702, FaultMap "flush"), and about 1 ms a fault, 18-23 ms a frame across game
rem threads with the tuning on (play-tuned-1400). The same pages fault again every 1-7 frames, so learn
rem them as hot and copy them back eagerly when their writer's recording is submitted; the write then
rem finds the bytes published (Astro Bot's int22 setting, 256 pages, Kyty's maximum).
if not defined KYTY_READBACK_EAGER_WRITES set "KYTY_READBACK_EAGER_WRITES=1"
if not defined KYTY_READBACK_EAGER_PAGES set "KYTY_READBACK_EAGER_PAGES=256"
rem KYTY_DISPATCH_OVERLAP stays at Kyty's default (on). Astro Bot turned it off after GPU resets, but MLB
rem runs about 4,000 small back-to-back dispatches of one shader a frame, and off puts a barrier between
rem each. Off also turns off KYTY_DISPATCH_GROUP. Do not turn it off against GPU resets: the RTTS device loss
rem of 2026-12-21 happened with it on and with it off, in the same shader (docs/port-notes.md, 2026-12-22).
rem Compute dispatches are prepared ahead on the draw-prep workers like draws: their program lookup (SRT
rem materialization, permutation) leaves the command thread, under the same certificate as a draw's. Off in
rem Kyty's preset because Astro Bot has ~270 dispatches a frame; MLB has ~1,500-3,500. Menu A/B
rem (hybrid-run31/32): 4.0 -> 3.1 us of command thread per dispatch, 98 % prepared.
if not defined KYTY_DRAW_PREP_DISPATCH set "KYTY_DRAW_PREP_DISPATCH=1"
rem Dispatch continuation (FastballX, Kyty patch 0001): a dispatch of the same shader right after another,
rem with nothing in between, keeps the earlier one's resolved buffers wherever its V# and the memory state
rem are unchanged (the morph shader cs:0xe2dac2006a9b042f runs 3,000-10,000 times a heavy frame). Menu A/B
rem (hybrid-run107-110): 3.6 -> 2.9 us of command thread per dispatch of that shader; verify mode
rem (KYTY_DISPATCH_RUN=2) compared 4 million taken bindings with no mismatch. Set KYTY_DISPATCH_RUN=0 to turn
rem it off.
if not defined KYTY_DISPATCH_RUN set "KYTY_DISPATCH_RUN=1"
rem Shared buffers (FastballX, Kyty patch 0001): a small buffer the game and the GPU both keep writing (the
rem 16 KiB one at 0x24d7e8000, behind most play spikes) gets the guest memory itself as its Vulkan memory
rem (VK_EXT_external_memory_host), as on the console: its pages are never protected, so the game's
rem accesses stop faulting and waiting for the GPU. Picked at run time after 32 faults in 120 frames.
rem Measured in matches (docs/port-notes.md, 2026-12-03): fault time per frame 15-20 ms -> 1-4 ms with 256 KiB
rem (the 208 KiB half-float arrays too), GPU work per frame unchanged (18.6 vs 18.8 ms). Set KYTY_SHARED_BUFFERS=0
rem to turn it off. Keep the size limit small: the GPU reads a shared buffer across PCIe, and sharing the
rem 61 MiB buffer the match faults on (limit 65536, the most it takes) took GPU busy from 10.9 to 41.7 ms a
rem frame and 38 -> 21 fps (hybrid-run131/132), with no fewer faults.
if not defined KYTY_SHARED_BUFFERS set "KYTY_SHARED_BUFFERS=1"
if not defined KYTY_SHARED_BUFFERS_MAX_KB set "KYTY_SHARED_BUFFERS_MAX_KB=256"
rem Dispatch batching (FastballX, Kyty patch 0001): back-to-back dispatches of the morph shader
rem cs:0xe2dac2006a9b042f become one dispatch of our own kernel (gpu_morph_batch.comp) with a per-workgroup job
rem table; its results are atomic adds, so their order does not matter. Verify mode (KYTY_DISPATCH_BATCH=2,
rem hybrid-run115) compared 41,477 batches (~1.4 million dispatches) with the guest shader's output: no
rem mismatch. Match A/B (hybrid-run117-120): 3.1 -> 0.4 us of command thread per dispatch of that shader,
rem dispatch gaps 7.9-9.8 -> 6.3-6.6 ms a frame. Set KYTY_DISPATCH_BATCH=0 to turn it off.
rem cs:0xfc2b8b59a055c172 is the same decoder without its flag buffer (5th channel always): verify
rem (hybrid-run126) 45,921 batches of both, no mismatch; match A/B (hybrid-run127-130) 3.0 -> 0.33 us a
rem dispatch of it, dispatch gaps 6.9 -> 6.1 ms a frame, command thread a frame 23.2 -> 21.8 ms (median).
if not defined KYTY_DISPATCH_BATCH set "KYTY_DISPATCH_BATCH=1"
if not defined KYTY_DISPATCH_BATCH_SHADER set "KYTY_DISPATCH_BATCH_SHADER=e2dac2006a9b042f,fc2b8b59a055c172"
rem Reuse dense compute descriptor layouts and share preparation across consecutive morph jobs.
rem Wide shot early-wide-18882-27409 averaged 43.54 FPS off, 44.08 with early descriptors alone,
rem 45.53 with both. Set both switches to 0 to restore the original preparation path.
if not defined KYTY_DISPATCH_EARLY set "KYTY_DISPATCH_EARLY=1"
if not defined KYTY_DISPATCH_RUN_PREP set "KYTY_DISPATCH_RUN_PREP=1"
rem The parsing thread hands consecutive morph jobs to the command thread as one command (up to 64) and reads their
rem tables itself (Kyty 0041; needs the two above and KYTY_DISPATCH_BATCH=1). Wide-shot replay, five alternating
rem rounds: command thread 14.2 to 13.3 ms a frame, frame 18.1 to 17.25; two batters 27.3 to 26.75. "verify"
rem compares every table with a read at today's moment (0 mismatches in 6.5 million). 0: one command a job.
if not defined KYTY_DISPATCH_RUN_OPS set "KYTY_DISPATCH_RUN_OPS=1"
rem The pending dispatch groups' memory index in 64 KiB buckets, and the buffer cache's GPU-write times in flat
rem arrays (no tree node per written range; Kyty 0040). Wide-shot replay, five alternating rounds: command thread
rem 15.0 to 14.3 ms a frame with the index, 14.0 with both. "verify" in either checks it against the old
rem structure (0 mismatches in 28 million and 1.2 million queries). 0 in either: the old one.
if not defined KYTY_DISPATCH_GROUP_INDEX set "KYTY_DISPATCH_GROUP_INDEX=bucket"
if not defined KYTY_GPU_WRITE_LOG set "KYTY_GPU_WRITE_LOG=1"
rem Split waves (EmK530's KYTY_WAVE64_WARPS, in Kyty): a wave64 compute workgroup of exactly one wave runs as
rem 64 host threads, one guest lane each, instead of 32 threads doing two lanes. The heavy compute shader
rem cs:0x17052baf (18 one-wave workgroups, bound by one wave's latency) went 0.489 -> 0.175 ms a dispatch;
rem match A/B, same scene, last 60 s (hybrid-run153 off, 152 on): 36.2 -> 53.0 fps, game frame median/p95
rem 24.4/43.8 -> 17.4/24.8 ms, GPU busy median 21.7 -> 15.3 ms. Changes the shader cache key: the first start
rem after switching recompiles every shader. Set KYTY_WAVE64_WARPS=0 to turn it off.
if not defined KYTY_WAVE64_WARPS set "KYTY_WAVE64_WARPS=1"
rem Wide dispatches (FastballX, Kyty patch 0001): splitting pays for a few latency-bound workgroups, but a
rem shader whose split form puts a workgroup barrier inside a loop (each loop decision becomes a cross-warp
rem ballot) loses on a dispatch of many workgroups, which fills the GPU anyway. A dispatch of at least
rem KYTY_WAVE64_WARPS_WIDE_GROUPS workgroups (default 1024) gets an unsplit variant of such a shader (own cache
rem key); its narrow dispatches stay split. Gameplay A/B (hybrid-run597 on, 598 =0, 8 pitches each, captures
rem cap-20261211-172558 / -172755): cs:0x9a088ba48cbe3047, the lighting colour average the game reads back
rem (DrawSync) after every pitch, 29.7 -> 15.4 ns a workgroup, the game's read wait median 23.9 -> 12.4 ms;
rem cs:0xe2b0a639ae0b6a49 (4096 workgroups) 133.8 -> 83.2 us a dispatch. FINDINGS.md, "Gameplay spikes".
rem Set KYTY_WAVE64_WARPS_WIDE_GROUPS=0 to split every dispatch again.
if not defined KYTY_WAVE64_WARPS_WIDE_GROUPS set "KYTY_WAVE64_WARPS_WIDE_GROUPS=1024"
rem Uniform branches (Kyty's KYTY_WAVE64_WARPS_UNIFORM_BRANCHES): a split wave votes on every whole-wave branch
rem (ballot exchange + workgroup barrier); a branch whose condition is proven the same in both halves skips the
rem vote. Menu verify run (ub-verify): 0 mismatches in 3.8 billion checked decisions. Menu A/B alternating
rem (ub-A/B-1..4): cs:0x6aff9a78 31.5 -> 28.2 us a dispatch (0.85 -> 0.77 ms a frame; 76 a frame in the
rem runner scene). cs:0x17052baf (runner scene, 1.8 ms a frame) has 100 of its 110 barrier blocks proven
rem uniform. Changes the shader cache key. Set KYTY_WAVE64_WARPS_UNIFORM_BRANCHES=0 to vote on every branch,
rem =verify to vote and count decisions where a half's own value differed (SplitWaveVerify lines, must stay 0).
if not defined KYTY_WAVE64_WARPS_UNIFORM_BRANCHES set "KYTY_WAVE64_WARPS_UNIFORM_BRANCHES=1"
rem Constant loops (FastballX, Kyty patch 0055): a compute shader's loop whose number of passes follows from
rem constants branches without a vote over the wave, and the driver is asked to unroll it. For the lighting colour
rem average the game waits for after every pitch (cs:0x9a088ba4, docs/port-notes.md, 2026-12-24). Changes the
rem shader cache key. Set KYTY_CONSTANT_LOOPS=0 to turn it off.
if not defined KYTY_CONSTANT_LOOPS set "KYTY_CONSTANT_LOOPS=1"
rem End-of-frame interrupt ahead of the GPU (FastballX, Kyty patch 0001): MLB waits for the previous frame's
rem end-of-pipe interrupt before submitting the next frame, so each frame cost the command thread plus the
rem GPU's tail in series. The interrupt is raised once its submission is recorded, at most one frame ahead
rem of the GPU (docs/port-notes.md, 2026-12-05). Menu A/B (hybrid-run228/229): 55.1 -> 57.1 fps, frames over
rem one vblank 195 -> 115; the player's runner pitch 54.2 -> 55.8 fps, slow frames 10.8 -> 7.4 %. Set
rem KYTY_EOP_AHEAD=0 to turn it off, =strict to wait for the GPU while a shared buffer has a GPU write pending.
if not defined KYTY_EOP_AHEAD set "KYTY_EOP_AHEAD=1"
rem Dispatch grouping (FastballX, Kyty patch 0001, docs/dispatch-batching.md): the direct dispatches of a run
rem with nothing between them become one dispatch per program (a batched variant reads each job's data from a
rem table), keeping the guest's order wherever their memory meets. Verify mode (KYTY_DISPATCH_GROUP=verify,
rem hybrid-run248): ~222k written spans per 10 s compared with the normal path, no mismatch. Menu A/B,
rem alternating, last 60 s (ab-group-r1/r2): 57.4/58.6 -> 59.1/59.4 fps, game frame p95 20.6/19.8 -> 19.5/19.2
rem ms, frames over one vblank 155/83 -> 56/37. Set KYTY_DISPATCH_GROUP=0 to turn it off.
if not defined KYTY_DISPATCH_GROUP set "KYTY_DISPATCH_GROUP=1"
rem Dispatch hold (FastballX, Kyty patch 0030, renderer/dispatchHold.h): the cloth of every character on screen
rem runs in the same GPU steps instead of one character after another; shared scratch buffers get private
rem copies. Player A/B, switched every 2 s in one session (hold2-play, hold3-play): scenes full of players
rem 32.6 -> 28.3 and 50.7 -> 42.1 ms a frame, faster in 19 of 19 pairs; lighter scenes and the menu unchanged.
rem Verify mode in gameplay: 66,000 written ranges compared, no mismatch. Set KYTY_DISPATCH_HOLD=0 to turn it off.
rem Since Kyty 0036 the characters' chains also start together (KYTY_DISPATCH_HOLD_LEVELS, default 1): replays of two
rem close-ups, 5 alternating pairs each, 35.5 -> 34.0 and 30.7 -> 29.1 ms a frame.
if not defined KYTY_DISPATCH_HOLD set "KYTY_DISPATCH_HOLD=1"
rem Dispatch ahead (FastballX, Kyty patch 0035, renderer/dispatchAhead.h): hair is built before the draws, every
rem piece in memory of its own, instead of one piece at a time between them. Replays of a match with all players in
rem view, 5 alternating pairs: frame 27.9 -> 22.8 ms (median), 30.5 -> 25.0 (p95), GPU 22.8 -> 17.1 ms; menu
rem unchanged. Verify mode on the match and menu recordings: 34,745 pieces (20.4 GB) compared, no mismatch. A
rem program is checked first and only goes ahead when its results are the same. 0 turns it off, 2 checks everything.
if not defined KYTY_DISPATCH_AHEAD set "KYTY_DISPATCH_AHEAD=1"
rem Whole records (FastballX, Kyty patch 0038): a shader's load or store of two to four words goes to memory as
rem one or two accesses, where the translator used to make one per word, each with its own range check. Replays
rem of two recorded close-ups, alternating: 26.5 to 24.3 ms and 22.7 to 21.0 ms a frame. Same bytes: 3,480 cases
rem of size, stride, alignment and buffer end on the GPU. Bits: 1 loads, 2 stores, 4 in 8-byte pieces too, 8 the
rem 8- and 16-bit formats too. Changes the shader cache key: the first start after switching recompiles every
rem shader. Set KYTY_WIDE_ACCESS=0 to turn it off.
if not defined KYTY_WIDE_ACCESS set "KYTY_WIDE_ACCESS=15"
rem Lane-local compute (chenxiao07's KYTY_LANE_LOCAL, in Kyty; FastballX added LDS slots private to each lane to
rem its proof): a wave64 program proven not to read other lanes runs one guest lane per host thread, any
rem workgroup size. 63 of 89 compute programs to the menu (hybrid-run255). The substitution screen's light
rem shader cs:0x3883335b (384-thread groups, spills to per-lane LDS) went 3.45 -> 2.56 ms a dispatch, that
rem screen's GPU frame 32.5 -> 26.8 ms (cap-194357 -> cap-213650, different sessions). Changes the shader cache
rem key: the first start after switching recompiles every shader. Set KYTY_LANE_LOCAL=0 to turn it off.
if not defined KYTY_LANE_LOCAL set "KYTY_LANE_LOCAL=1"
rem Gathered writes (FastballX, Kyty patch 0046; needs the two above): a program whose lanes each write a run of
rem records, one lane's far from the next one's, collects them in shared memory and writes them out side by side
rem at its end. Only the four hair simulation programs qualify. Close-ups, alternating replays: 23.37 to 22.78 and
rem 20.09 to 19.74 ms a frame, wide shot unchanged, same picture pixel for pixel. Changes the shader cache key: the
rem first start after switching recompiles every shader. Set KYTY_GATHER_WRITES=0 to turn it off.
if not defined KYTY_GATHER_WRITES set "KYTY_GATHER_WRITES=1"
rem Hidden vertices (FastballX, Kyty patch 0047): the game draws each hair piece twice, depth first and then with the
rem real shader. The second draw now draws only the triangles the first one left visible. Close-ups, alternating
rem replays: 22.80 to 21.44 and 19.67 to 18.99 ms a frame, wide shot unchanged; no pixel differs by more than 5 of
rem 255. The shader cache stays valid. Set KYTY_HIDDEN_VERTICES=0 to turn it off.
if not defined KYTY_HIDDEN_VERTICES set "KYTY_HIDDEN_VERTICES=1"
rem Strips as mesh programs (FastballX, Kyty patch 0050): a large non-indexed strip or list (hair) runs its own vertex
rem program in a mesh shader, 30 triangles a group, and leaves out the triangles that touch no sample. Close-ups,
rem alternating replays: 21.40 to 20.80 and 18.85 to 18.39 ms a frame, wide shot unchanged, same picture pixel for
rem pixel. The shader cache stays valid. Set KYTY_STRIP_MESH=0 to turn it off.
if not defined KYTY_STRIP_MESH set "KYTY_STRIP_MESH=1"
rem Held pipelines (FastballX, Kyty patch 0016): the start-up pipeline journal replay keeps the graphics
rem pipelines it builds (~440, ~0.2-0.4 s on background threads) instead of only warming the driver cache, so a
rem draw's first use takes the ready pipeline instead of asking the NVIDIA driver on the command thread (~1 ms
rem each, one took ~200 ms: the 233 ms hitch at 149 s of run-20261215-204107). Menu smoke runs: command-thread
rem driver probes 303 (125 ms) -> 27 (3.8 ms, the compute ones), private memory unchanged. Set
rem KYTY_PIPELINE_HOLD=0 to turn it off.
if not defined KYTY_PIPELINE_HOLD set "KYTY_PIPELINE_HOLD=1"
rem Compiling shaders at start (FastballX, Kyty patch 0043, docs/shader-startup.md): the game waits behind a progress
rem screen until every shader and pipeline recorded by earlier runs is ready. ~3 s on a normal start (the menu comes
rem up as fast as before), ~40 s after an update that changes the shaders or the driver. RETARGET rebuilds the
rem pipelines older builds recorded with today's shaders (1,844 instead of 475). GROUP_ASYNC builds a grouped
rem compute shader nobody recorded yet in the background instead of stopping the command thread (cloth: ~7 s once).
rem Set any of them to 0 to turn it off.
if not defined KYTY_SHADER_STEP set "KYTY_SHADER_STEP=1"
if not defined KYTY_PIPELINE_JOURNAL_RETARGET set "KYTY_PIPELINE_JOURNAL_RETARGET=1"
if not defined KYTY_DISPATCH_GROUP_ASYNC set "KYTY_DISPATCH_GROUP_ASYNC=1"
rem Shared exit copies (Kyty's KYTY_CFG_CLONE_EXITS): a small end block (export, s_endpgm) entered from inside
rem nested selections gets one copy per entering branch, so the shader structures instead of falling back to the
rem dispatcher loop (one loop around a switch over every guest block, where the driver cannot schedule loads
rem early). fs 0xf75e82d8 (2104x1184 RGBA16F pass, menu and gameplay) jumps from its first selection straight to
rem its export; it was 20 % of the menu's GPU samples (Nsight). Menu A/B, alternating (clone-A/B-1..4): its two
rem draws ~1.0 -> ~0.02 ms a frame, GPU busy median 11.06/11.04 -> 9.09/9.06 ms. Changes the shader cache key:
rem the first start after switching recompiles every shader. Set KYTY_CFG_CLONE_EXITS=0 to turn it off.
if not defined KYTY_CFG_CLONE_EXITS set "KYTY_CFG_CLONE_EXITS=1"
rem Textures stay in video memory while it has room (FastballX, Kyty patch 0060). Kyty's preset frees every image
rem unused for 600 frames, and above three quarters of the budget (4.8 GB on an 8 GB card, less than the menu uses)
rem those unused for 30: a camera that comes back had to build and upload them again. Nothing is freed for its age
rem now, and the budget collector (oldest first) starts at 93 percent. KYTY_VRAM_IDLE_FRAMES=600 and
rem KYTY_VRAM_GC_TRIGGER=75 are the old behaviour. The same patch builds textures when the game has loaded them
rem (KYTY_TEXTURE_AHEAD, on by itself with the game patch texture_ready_advise).
if not defined KYTY_VRAM_IDLE_FRAMES set "KYTY_VRAM_IDLE_FRAMES=0"
if not defined KYTY_VRAM_GC_TRIGGER set "KYTY_VRAM_GC_TRIGGER=93"
rem The caches plan with the driver's budget minus this (Kyty 0062; 0: an eighth, 894 MiB here). With an eighth they
rem freed textures from 5.8 GB on, although the driver allows 7.1: 100-260 MiB came back every 10 s of a match.
if not defined KYTY_VRAM_RESERVE_MB set "KYTY_VRAM_RESERVE_MB=448"
rem The allocator's memory blocks (Kyty 0090; 0: 256 MiB). A block goes back only when it is empty: small ones leave less
rem unused space (mean 597 against 726 MiB in one match each; vr64, vr256).
if not defined KYTY_VMA_BLOCK_MB set "KYTY_VMA_BLOCK_MB=64"

if exist "%~dp0kyty-preset.cmd" (
    call "%~dp0kyty-preset.cmd"
) else (
    echo kyty-preset.cmd is missing: run py -3 -I tools/make_run_hybrid.py. Kyty's built-in defaults are used. 1>&2
)
exit /b 0

:defaults
echo FASTBALLX_KYTY_TUNING=0: Kyty's built-in defaults, no preset.
exit /b 0
