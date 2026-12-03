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
rem Graphics slices end every 512 draws instead of 128 (fewer slice-end flushes; Astro Bot's setting).
if not defined KYTY_GFX_SLICE_DRAWS set "KYTY_GFX_SLICE_DRAWS=512"
rem Command thread at THREAD_PRIORITY_HIGHEST, draw-prep helpers at its priority with short spins, the
rem process above normal (Astro Bot A/B: about 1.2 ms less command-thread time per frame).
if not defined KYTY_CP_PRIORITY set "KYTY_CP_PRIORITY=2"
if not defined KYTY_DRAW_PREP_PRIORITY set "KYTY_DRAW_PREP_PRIORITY=2"
if not defined KYTY_DRAW_PREP_SPIN_US set "KYTY_DRAW_PREP_SPIN_US=10"
if not defined KYTY_DRAW_PREP_COLD_SPIN_US set "KYTY_DRAW_PREP_COLD_SPIN_US=5"
set "FASTBALLX_PRIORITY=abovenormal"
rem A deferred unprotect skips the region's host lock when its pages are already settled; texture binding
rem memo of 32768 entries (common/astroHybrid.h).
if not defined ASTROHYBRID_OPT_1 set "ASTROHYBRID_OPT_1=1"
if not defined ASTROHYBRID_OPT_2 set "ASTROHYBRID_OPT_2=1"
rem Read-only half of the buffer binding memo's epoch fast path (the writable half corrupted cloth in
rem Astro Bot; "read" is its shipped setting).
if not defined ASTROHYBRID_COMMIT_EPOCH_FASTPATH set "ASTROHYBRID_COMMIT_EPOCH_FASTPATH=read"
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
rem each. Set KYTY_DISPATCH_OVERLAP=0 if the GPU ever resets (device lost) in a match.

if exist "%~dp0kyty-preset.cmd" (
    call "%~dp0kyty-preset.cmd"
) else (
    echo kyty-preset.cmd is missing: run py -3 -I tools/make_run_hybrid.py. Kyty's built-in defaults are used. 1>&2
)
exit /b 0

:defaults
echo FASTBALLX_KYTY_TUNING=0: Kyty's built-in defaults, no preset.
exit /b 0
