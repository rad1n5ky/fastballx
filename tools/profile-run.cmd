@echo off
rem Whole-run profile of the Kyty hybrid: play normally, close the game, read the report.
rem tools/make_run_hybrid.py copies this file into run-hybrid/.
rem
rem From launch to exit the game records, like an F12 capture but for the whole run: the time line of
rem every presented frame (game, command thread, GPU), the command thread's categories, profiler counters
rem and call stacks. Every hitch (a frame well above the frames around it; Kyty common/perfCapture.h) is
rem kept in detail, with what every busy thread was doing during it. F12 marks a moment (one beep): press
rem it right after a stutter you saw, and the report lists the hitches of the 3 s before it.
rem
rem The folder is run-hybrid\profiles\run-<date>-<time>\ (logs included); when the game exits,
rem tools\run_report.py writes report.txt there. The samplers cost frame time (an F12 capture measured about
rem 1 ms a frame): fine for finding hitches, not for comparing frame rates (play-hybrid.cmd or profile-hybrid.cmd a).
rem KYTY_RUN_PROFILE_HITCH_MS=<ms> replaces the relative hitch rule with a fixed threshold.
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
if not exist "mlb26.exe" (
    echo Launch this from run-hybrid, next to mlb26.exe. 1>&2
    exit /b 1
)
set "stamp="
for /f %%T in ('powershell.exe -NoProfile -Command "[DateTime]::Now.ToString('yyyyMMdd-HHmmss', [Globalization.CultureInfo]::InvariantCulture)"') do set "stamp=%%T"
if not defined stamp exit /b 1
set "profile=%~dp0profiles\run-%stamp%"
if exist "%profile%" exit /b 1
mkdir "%profile%" || exit /b 1

set "KYTY_RUN_PROFILE=1"
set "KYTY_RUN_PROFILE_DIR=%profile%"
rem The GPU op profiler slows the frames it measures by design: off unless set before this launcher.
if not defined KYTY_CAPTURE_GPU_OPS set "KYTY_CAPTURE_GPU_OPS=0"
rem Textures a draw had to create without an announcement (stdout.log).
if not defined KYTY_TEXTURE_AHEAD_LOG set "KYTY_TEXTURE_AHEAD_LOG=1"
rem New GPU buffers, and each of 16 MiB and more (stdout.log).
if not defined KYTY_BUFFER_GROWTH_LOG set "KYTY_BUFFER_GROWTH_LOG=1"
rem Pictures whose memory is reused and that are saved into buffers first (stdout.log).
if not defined KYTY_ALIAS_LOG set "KYTY_ALIAS_LOG=1"
rem The player's switches (hybrid-env.cmd keeps every value set above).
call "%~dp0hybrid-env.cmd"
set "ANYPS5_LOG_FILE=%profile%\anyps5.log"
echo Run profile: "%profile%"
echo Play as usual; F12 marks a stutter you just saw. Close the game to get the report.
rem When the game bakes its stadium lighting and who asked (bakes.csv); ends with the game.
start "" /b py -3 -I "%~dp0..\tools\bake_watch.py" "%profile%\bakes.csv" "%profile%\info.txt" 2>"%profile%\bake-watch.log"
start "" /b /wait /%FASTBALLX_PRIORITY% "%~dp0mlb26.exe" >"%profile%\stdout.log" 2>"%profile%\stderr.log"
set "game_status=%errorlevel%"

rem The thread sampler writes its stack and thread lists after the game exits; wait for it (at most 60 s).
set /a waited=0
:wait_sampler
tasklist /fi "imagename eq thread_sampler.exe" 2>nul | find /i "thread_sampler.exe" >nul || goto report
if %waited% geq 60 goto report
timeout /t 1 /nobreak >nul
set /a waited+=1
goto wait_sampler

:report
echo Writing the report...
py -3 -I "%~dp0..\tools\run_report.py" "%profile%" --run "%~dp0."
if errorlevel 1 echo The report failed; run: py -3 -I tools\run_report.py "%profile%" 1>&2
echo Report: "%profile%\report.txt"
exit /b %game_status%
