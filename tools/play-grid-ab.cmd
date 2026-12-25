@echo off
setlocal
rem The full game while KYTY_PUBLISHED_BLOCKS (Kyty publishedBlocks.h: game threads read the bodies' collision
rem grids without waiting for the GPU) turns itself on and off every 3 seconds, for one before/after comparison
rem of every scene played.
rem Results: run-hybrid\logs\grid-ab\ (pace.csv) and logs\stdout.log. Report:
rem   py -3 -I tools\live_ab.py report run-hybrid\logs\stdout.log --keys KYTY_PUBLISHED_BLOCKS --ref KYTY_PUBLISHED_BLOCKS=0 --min-frames 40 --min-ms 17
cd /d "%~dp0"
set "OUT=%~dp0logs\grid-ab"
if not exist "%OUT%" mkdir "%OUT%"
del /q "%OUT%\live.txt" "%OUT%\stop.txt" 2>nul
set "KYTY_LIVE_FILE=%OUT%\live.txt"
set "KYTY_PACE_LOG=%OUT%\pace.csv"
set "KYTY_GPU_TIMING=1"
set "KYTY_CAPTURE_GPU_OPS=0"
start "KYTY_PUBLISHED_BLOCKS on/off" /min py -3 -I "%~dp0..\tools\live_ab.py" run --file "%KYTY_LIVE_FILE%" --stop-file "%OUT%\stop.txt" --period 3 --duration 5400 --state KYTY_PUBLISHED_BLOCKS=0 --state KYTY_PUBLISHED_BLOCKS=1
call "%~dp0play-full.cmd" %1
set "RC=%errorlevel%"
echo stop> "%OUT%\stop.txt"
exit /b %RC%
