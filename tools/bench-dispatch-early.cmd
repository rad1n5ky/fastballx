@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0.." || exit /b 1
set "PY=%LocalAppData%\Programs\Python\Python313\python.exe"
if not exist "%PY%" set "PY=py.exe"
"%PY%" -I tools\live_ab.py --help >nul || exit /b 1
if /i "%~1"=="report" (
    set "OUT=%~f2"
    goto report
)
if not exist run-hybrid\play-hybrid.cmd exit /b 1
tasklist /fi "imagename eq mlb26.exe" | findstr /i /c:"mlb26.exe" >nul
if not errorlevel 1 (
    echo Close the game before starting this comparison.
    pause
    exit /b 1
)
set "OUT=%CD%\work\scratch\early-wide-%RANDOM%-%RANDOM%"
mkdir "%OUT%" || exit /b 1
set "KYTY_LIVE_FILE=%OUT%\live.txt"
set "KYTY_PACE_LOG=%OUT%\pace.csv"
set "KYTY_DISPATCH_PREP_LOG="
set "KYTY_DISPATCH_EARLY=0"
set "KYTY_DISPATCH_RUN_PREP=0"
set "KYTY_GPU_TIMING=1"
start "" /b cmd.exe /d /c run-hybrid\play-hybrid.cmd
echo Set up a slow, repeatable wide shot. Return to this console and press a key.
echo Then switch back to the game within 6 seconds and hold the same view for 40 seconds.
pause >nul
timeout /t 6 /nobreak >nul
"%PY%" -I tools\live_ab.py run --file "%KYTY_LIVE_FILE%" --period 2 --balanced --state KYTY_DISPATCH_EARLY=1,KYTY_DISPATCH_RUN_PREP=1 --state KYTY_DISPATCH_EARLY=1,KYTY_DISPATCH_RUN_PREP=0 --state KYTY_DISPATCH_EARLY=0,KYTY_DISPATCH_RUN_PREP=0
timeout /t 2 /nobreak >nul
copy /y run-hybrid\logs\stdout.log "%OUT%\stdout.log" >nul
:report
findstr /c:"KYTY_DISPATCH_RUN_PREP=" "%OUT%\stdout.log" >nul
if errorlevel 1 goto legacy
"%PY%" -I tools\live_ab.py report "%OUT%\stdout.log" --pace "%OUT%\pace.csv" --balanced --keys KYTY_DISPATCH_EARLY,KYTY_DISPATCH_RUN_PREP --ref KYTY_DISPATCH_EARLY=0,KYTY_DISPATCH_RUN_PREP=0 --min-frames 12
goto done
:legacy
"%PY%" -I tools\live_ab.py report "%OUT%\stdout.log" --pace "%OUT%\pace.csv" --keys KYTY_DISPATCH_EARLY --ref KYTY_DISPATCH_EARLY=0 --min-frames 12
:done
if /i "%~1"=="report" exit /b %errorlevel%
echo Results in "%OUT%"
echo Close the game normally when finished.
pause
