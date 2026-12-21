@echo off
rem Proof B (docs/cp-coherence.md): the wide shot with the guest-memory mirror on or off (KYTY_MIRROR).
rem Usage: tools\mirror-wide.cmd on|off|verify
rem Start the game with this, set up the wide shot, press F12 once (a 20 s capture: one beep at the start,
rem two at the end), then close the game. Logs, the pace log and the capture's name go to
rem work\scratch\mirror-wide-<mode>-<n>. Alternate "off" and "on" runs of the same view.
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0.." || exit /b 1
set "MODE=%~1"
if /i "%MODE%"=="on" (set "KYTY_MIRROR=1") else if /i "%MODE%"=="off" (set "KYTY_MIRROR=0") else if /i "%MODE%"=="verify" (set "KYTY_MIRROR=verify") else (
    echo Usage: tools\mirror-wide.cmd on^|off^|verify
    pause
    exit /b 1
)
if not exist run-hybrid\play-hybrid.cmd exit /b 1
tasklist /fi "imagename eq mlb26.exe" | findstr /i /c:"mlb26.exe" >nul
if not errorlevel 1 (
    echo Close the game before starting this run.
    pause
    exit /b 1
)
set "OUT=%CD%\work\scratch\mirror-wide-%MODE%-%RANDOM%"
mkdir "%OUT%" || exit /b 1
set "KYTY_PACE_LOG=%OUT%\pace.csv"
set "KYTY_GPU_TIMING=1"
set "KYTY_FAULT_COST_LOG=10"
echo Mirror %MODE%. Run folder: "%OUT%"
call run-hybrid\play-hybrid.cmd
copy /y run-hybrid\logs\stdout.log "%OUT%\" >nul
copy /y run-hybrid\logs\stderr.log "%OUT%\" >nul
set "CAP="
for /f "delims=" %%d in ('dir /b /ad /o-d run-hybrid\captures 2^>nul') do if not defined CAP set "CAP=%%d"
if defined CAP (echo %CAP%> "%OUT%\capture.txt" & echo Newest capture: %CAP%) else (echo No capture found.)
pause
exit /b 0
