@echo off
setlocal
rem The full game while KYTY_DISPATCH_HOLD (Kyty dispatchHold.h: cloth of several characters in the same GPU
rem steps) turns itself on and off every 2 seconds, for one before/after comparison of every scene played.
rem Every 20 seconds it is checked for 2 seconds (verify: slow, every result is compared with the serial one).
rem Results: run-hybrid\logs\hold-ab\ (pace.csv) and logs\stdout.log. Report:
rem   py -3 -I tools\live_ab.py report run-hybrid\logs\stdout.log --keys KYTY_DISPATCH_HOLD --ref KYTY_DISPATCH_HOLD=0 --min-frames 15 --min-ms 20
cd /d "%~dp0"
set "OUT=%~dp0logs\hold-ab"
if not exist "%OUT%" mkdir "%OUT%"
del /q "%OUT%\live.txt" "%OUT%\stop.txt" 2>nul
set "KYTY_LIVE_FILE=%OUT%\live.txt"
set "KYTY_PACE_LOG=%OUT%\pace.csv"
set "KYTY_GPU_TIMING=1"
set "KYTY_CAPTURE_GPU_OPS=0"
set "OFF=--state KYTY_DISPATCH_HOLD=0"
set "ON=--state KYTY_DISPATCH_HOLD=1"
set "PAIRS=%OFF% %ON% %OFF% %ON%"
start "KYTY_DISPATCH_HOLD on/off" /min py -3 -I "%~dp0..\tools\live_ab.py" run --file "%KYTY_LIVE_FILE%" --stop-file "%OUT%\stop.txt" --period 2 --duration 5400 %PAIRS% %PAIRS% %OFF% --state KYTY_DISPATCH_HOLD=verify
call "%~dp0play-full.cmd" %1
set "RC=%errorlevel%"
echo stop> "%OUT%\stop.txt"
exit /b %RC%
