@echo off
setlocal
rem The full game while KYTY_DISPATCH_AHEAD (Kyty dispatchAhead.h: hair built before the draws) turns itself
rem on and off every 2 seconds, for one before/after comparison of every scene played. Copy to run-hybrid first.
rem Results: run-hybrid\logs\ahead-ab\ (pace.csv) and logs\stdout.log. Report:
rem   py -3 -I tools\live_ab.py report run-hybrid\logs\stdout.log --keys KYTY_DISPATCH_AHEAD --ref KYTY_DISPATCH_AHEAD=0 --min-frames 15 --min-ms 20
cd /d "%~dp0"
set "OUT=%~dp0logs\ahead-ab"
if not exist "%OUT%" mkdir "%OUT%"
del /q "%OUT%\live.txt" "%OUT%\stop.txt" 2>nul
set "KYTY_LIVE_FILE=%OUT%\live.txt"
set "KYTY_PACE_LOG=%OUT%\pace.csv"
set "KYTY_GPU_TIMING=1"
set "KYTY_CAPTURE_GPU_OPS=0"
start "KYTY_DISPATCH_AHEAD on/off" /min py -3 -I "%~dp0..\tools\live_ab.py" run --file "%KYTY_LIVE_FILE%" --stop-file "%OUT%\stop.txt" --period 2 --duration 5400 --state KYTY_DISPATCH_AHEAD=0 --state KYTY_DISPATCH_AHEAD=1
call "%~dp0play-full.cmd" %1
set "RC=%errorlevel%"
echo stop> "%OUT%\stop.txt"
exit /b %RC%
