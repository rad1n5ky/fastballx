@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
if /i "%~1"=="a" goto timeline
if /i "%~1"=="b" goto attribution
if /i "%~1"=="g" goto gpuframes
if /i "%~1"=="c" goto census
echo Usage: %~nx0 a^|b^|g^|c
echo   a   Baseline timeline, no samplers
echo   b   Bottleneck attribution, not for comparing FPS
echo   g   GPU frames: what the GPU spends a frame on, every 5 s (for GPU-bound scenes)
echo   c   Draw census: per-step cost of each draw and dispatch (needs a KYTY_CP_DIAGNOSTICS build)
exit /b 2

:census
rem Table-mode stage 0 (docs/table-mode.md): the command thread's per-step cost of every draw and
rem dispatch every 10 s (stdout "Steps", "StartPhases"), the shared-state side effects of each draw
rem ("RunStats"), and F12 captures as usual. Only meaningful with the diagnostics DLL that
rem tools/build_kyty_variant.cmd census builds (the release DLL compiles the step timers out).
set "mode=c"
set "KYTY_FAULT_MAP="
set "KYTY_CP_PASS_STATS="
set "KYTY_CP_SAMPLER="
set "KYTY_CP_SAMPLER_DIR="
set "KYTY_DISPATCH_PROGRAM_STATS="
set "KYTY_TEXTURE_UPLOAD_STATS="
set "KYTY_GPU_OP_PROFILE="
set "KYTY_PIPELINE_STATS="
set "KYTY_PROTECT_SLOW_US="
goto common

:gpuframes
rem One GPU timestamp capture of a whole frame every 5 s, at most 60 (gpuops\: per-operation GPU time
rem and shader), with dispatch counts by shader; no command-thread sampler, so GPU numbers stay close to
rem normal play. Stay in the slow scene (a wide shot) for 20-30 s so several captures land in it.
set "mode=g"
set "KYTY_FAULT_MAP="
set "KYTY_CP_PASS_STATS="
set "KYTY_CP_SAMPLER="
set "KYTY_CP_SAMPLER_DIR="
set "KYTY_DISPATCH_PROGRAM_STATS=1"
set "KYTY_TEXTURE_UPLOAD_STATS="
set "KYTY_GPU_OP_PROFILE=5"
set "KYTY_GPU_OP_PROFILE_MAX=60"
set "KYTY_PIPELINE_STATS="
set "KYTY_PROTECT_SLOW_US="
goto common

:timeline
set "mode=a"
set "KYTY_FAULT_MAP="
set "KYTY_CP_PASS_STATS="
set "KYTY_CP_SAMPLER="
set "KYTY_CP_SAMPLER_DIR="
set "KYTY_DISPATCH_PROGRAM_STATS="
set "KYTY_TEXTURE_UPLOAD_STATS="
set "KYTY_GPU_OP_PROFILE="
set "KYTY_PIPELINE_STATS="
set "KYTY_PROTECT_SLOW_US="
goto common

:attribution
set "mode=b"
set "KYTY_FAULT_MAP=1"
set "KYTY_CP_PASS_STATS=1"
set "KYTY_CP_SAMPLER=500"
rem Compute dispatches by shader every 10 s (stdout "DispatchPrograms"), and one GPU timestamp
rem capture of a whole frame every 20 s, at most 8 (gpuops\, per-dispatch GPU time and shader).
set "KYTY_DISPATCH_PROGRAM_STATS=1"
set "KYTY_TEXTURE_UPLOAD_STATS=1"
set "KYTY_GPU_OP_PROFILE=20"
set "KYTY_GPU_OP_PROFILE_MAX=8"
rem Pipeline creation every 10 s (stdout "Pipelines"): compiles that a slow frame waited for.
set "KYTY_PIPELINE_STATS=1"
rem Every page-protection call of at least 1 ms (stdout "SlowProtect"): size, address, thread, and
rem the wait for the process-wide protection lock against the host call itself.
set "KYTY_PROTECT_SLOW_US=1000"

:common
rem Slow frames: a "CpSlow" stdout line for every guest frame of at least this many ms on the command
rem thread (its categories against the typical frame's), and in mode b the command thread's stack
rem samples of those frames alone (cp\cp-slow-*.txt; py -3 -I tools/cp_profile.py <dll> cp-slow-*).
if not defined KYTY_CP_SLOW_FRAME_MS set "KYTY_CP_SLOW_FRAME_MS=40"
if not exist "mlb26.exe" (
    echo Launch this from run-hybrid, next to mlb26.exe. 1>&2
    exit /b 1
)
set "stamp="
for /f %%T in ('powershell.exe -NoProfile -Command "[DateTime]::Now.ToString('yyyyMMdd-HHmmss-fff', [Globalization.CultureInfo]::InvariantCulture)"') do set "stamp=%%T"
if not defined stamp exit /b 1
set "session=profile-%mode%-%stamp%"
set "profile=%~dp0logs\%session%"
if exist "%profile%" exit /b 1
mkdir "%profile%" || exit /b 1
if "%mode%"=="b" (
    mkdir "%profile%\cp" || exit /b 1
    mkdir "%profile%\gpuops" || exit /b 1
    set "KYTY_CP_SAMPLER_DIR=%profile%\cp"
    set "KYTY_GPU_OP_PROFILE_DIR=%profile%\gpuops"
)
if "%mode%"=="g" (
    mkdir "%profile%\gpuops" || exit /b 1
    set "KYTY_GPU_OP_PROFILE_DIR=%profile%\gpuops"
)

rem The player's switches (hybrid-env.cmd: Kyty's preset and tuning; FASTBALLX_KYTY_TUNING=0 for the
rem built-in defaults). It keeps every value set above, e.g. this mode's diagnostics.
call "%~dp0hybrid-env.cmd"
set "ANYPS5_LOG_FILE=%profile%\anyps5.log"
set "KYTY_PACE_LOG=%profile%\pace.csv"
set "KYTY_GPU_TIMING=1"
set "KYTY_CP_GAP_STATS=1"
set "KYTY_FAULT_COST_LOG=10"
set "KYTY_TEXTURE_HEAP_STATS=1"
rem Do not inherit heavier diagnostics from the calling terminal (mode b sets the GPU op profile).
set "KYTY_CP_COMMIT_STATS="
set "KYTY_CP_OP_STATS="
if "%mode%"=="c" (
    set "KYTY_CP_COMMIT_STATS=steps"
    set "KYTY_RUN_STATS=1"
)
echo Logs: "%profile%"
if "%mode%"=="b" echo Run the external thread sampler separately for the pitching and wide-shot scenes.
rem Full path: with NoDefaultCurrentDirectoryInExePath set, cmd does not run programs from the
rem current folder by bare name.
start "" /b /wait /%FASTBALLX_PRIORITY% "%~dp0mlb26.exe" >"%profile%\stdout.log" 2>"%profile%\stderr.log"
set "game_status=%errorlevel%"

rem Keep evidence outside the run layout too. Never copy app0 or any game data.
robocopy "%profile%" "%~dp0..\work\scratch\%session%" /E /R:1 /W:1 /XJ >nul
if errorlevel 8 (
    echo Could not archive the session. Original logs are in "%profile%". 1>&2
    if "%game_status%"=="0" exit /b 1
)
exit /b %game_status%
