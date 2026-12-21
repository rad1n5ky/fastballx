@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0.." || exit /b 1
set "PY=%LocalAppData%\Programs\Python\Python313\python.exe"
if not exist "%PY%" set "PY=%UserProfile%\AppData\Local\Programs\Python\Python313\python.exe"
if not exist "%PY%" set "PY=py.exe"
set "EXTRA="
set "PREFIX=drawreads"
set "KYTY_DRAW_READS=verify"
set "KYTY_DRAW_COPIES=0"
if "%FASTBALLX_BENCH_DRAW_COPIES%"=="1" (
    set "EXTRA=--copies"
    set "PREFIX=drawcopies"
    set "KYTY_DRAW_READS=1"
    set "KYTY_DRAW_COPIES=verify"
)
"%PY%" -I tools\bench_draw_reads.py --help >nul || exit /b 1
if /i "%~1"=="report" goto report
if not exist run-hybrid\play-hybrid.cmd exit /b 1
tasklist /fi "imagename eq mlb26.exe" | findstr /i /c:"mlb26.exe" >nul
if not errorlevel 1 (
    echo Close the game before starting this comparison.
    pause
    exit /b 1
)
set "OUT=%CD%\work\scratch\%PREFIX%-wide-%RANDOM%-%RANDOM%"
mkdir "%OUT%" || exit /b 1
set "KYTY_LIVE_FILE=%OUT%\live.txt"
set "KYTY_PACE_LOG=%OUT%\pace.csv"
set "KYTY_GPU_TIMING=1"
set "KYTY_DISPATCH_PREP_LOG="
start "" /b cmd.exe /d /c run-hybrid\play-hybrid.cmd
echo Set up a repeatable wide shot. Press a key here, then return to the game within six seconds.
echo Keep the same view for 40 seconds without F12. Wait for the report before closing the game.
pause >nul
timeout /t 6 /nobreak >nul
"%PY%" -I tools\bench_draw_reads.py run "%OUT%" %EXTRA%
set "RESULT=%ERRORLEVEL%"
echo Results in "%OUT%"
echo Close the game normally when finished.
pause
exit /b %RESULT%

:report
"%PY%" -I tools\bench_draw_reads.py report "%~f2" %EXTRA%
exit /b %ERRORLEVEL%
