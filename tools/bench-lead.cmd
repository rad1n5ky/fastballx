@echo off
rem Weave step 3.1 (docs/parallel-commit.md, "Step 3"): how far ahead of the command processor the
rem draws are known in the wide shot, with today's sequencer caps ("base") and larger ones ("lead":
rem a 256-slot draw-prep window and 256 register snapshots). Usage: tools\bench-lead.cmd base|lead
rem Start the tutorial, go to the wide shot, keep it for 40 seconds, then close the game from there.
rem The logs are copied to work\scratch\lead-<mode>-<n>.
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0.." || exit /b 1
set "MODE=%~1"
if /i not "%MODE%"=="base" if /i not "%MODE%"=="lead" (
    echo Usage: tools\bench-lead.cmd base^|lead
    exit /b 1
)
tasklist /fi "imagename eq mlb26.exe" | findstr /i /c:"mlb26.exe" >nul
if not errorlevel 1 (
    echo Close the game before starting this run.
    pause
    exit /b 1
)
set "OUT=%CD%\work\scratch\lead-%MODE%-%RANDOM%"
mkdir "%OUT%" || exit /b 1
set "KYTY_AHEAD_CENSUS=1"
set "KYTY_CP_GAP_STATS=1"
set "KYTY_PACE_LOG=%OUT%\pace.csv"
if /i "%MODE%"=="lead" (
    set "KYTY_DRAW_PREP_WINDOW=256"
    set "KYTY_CP_SEQ_SNAPSHOTS=256"
    set "KYTY_CP_SEQ_RING_KB=1024"
)
echo Mode %MODE%. Start the tutorial, hold the wide shot for 40 seconds, then close the game from there.
call run-hybrid\play-hybrid.cmd
copy /y run-hybrid\logs\stdout.log "%OUT%\stdout.log" >nul
copy /y run-hybrid\logs\anyps5.log "%OUT%\anyps5.log" >nul
echo Logs in "%OUT%"
pause
exit /b 0
