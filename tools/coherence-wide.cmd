@echo off
rem Proof A (docs/cp-coherence.md): records the CPU writes the GPU reads in the wide shot.
rem Start the game with this, set up the wide shot, press F12 once (a normal capture starts and the trace
rem records the next 600 frames), wait for the two beeps, then close the game. The trace and logs go to
rem work\scratch\coh-wide-<n>; tell the agent "done, check".
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0.." || exit /b 1
if not exist run-hybrid\play-hybrid.cmd exit /b 1
tasklist /fi "imagename eq mlb26.exe" | findstr /i /c:"mlb26.exe" >nul
if not errorlevel 1 (
    echo Close the game before starting this run.
    pause
    exit /b 1
)
set "OUT=%CD%\work\scratch\coh-wide-%RANDOM%"
mkdir "%OUT%" || exit /b 1
set "KYTY_COHERENCE_TRACE=%OUT%\trace.bin"
set "KYTY_COHERENCE_TRACE_SKIP=capture"
set "KYTY_COHERENCE_TRACE_FRAMES=600"
echo Trace folder: "%OUT%"
call run-hybrid\play-hybrid.cmd
copy /y run-hybrid\logs\stdout.log "%OUT%\" >nul
copy /y run-hybrid\logs\stderr.log "%OUT%\" >nul
if exist "%OUT%\trace.bin" (echo Trace saved in "%OUT%".) else (echo No trace was written: was F12 pressed in the wide shot?)
pause
exit /b 0
