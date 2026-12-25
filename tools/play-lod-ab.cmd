@echo off
setlocal
rem The full game while the detail level of the characters switches every 4 seconds: the PS5's offset (eboot
rem 0x31bef98, -14) and the one of game patch character_detail_1080p, 4 levels coarser (-10: the same detail per
rem pixel at 1080p as -14 at 4K). KYTY_LIVE_TEST_CP_SPIN_US (1 us) only marks the switches in the log.
rem For the frame time and to see whether the change can be seen.
rem Results: run-hybrid\logs\lod-ab\ (pace.csv, values.txt) and logs\stdout.log. Report (=1 is the coarser one):
rem   py -3 -I tools\live_ab.py report run-hybrid\logs\stdout.log --keys KYTY_LIVE_TEST_CP_SPIN_US --ref KYTY_LIVE_TEST_CP_SPIN_US=0 --min-frames 40 --min-ms 17
cd /d "%~dp0"
set "OUT=%~dp0logs\lod-ab"
if not exist "%OUT%" mkdir "%OUT%"
del /q "%OUT%\live.txt" "%OUT%\stop.txt" 2>nul
set "KYTY_LIVE_FILE=%OUT%\live.txt"
set "KYTY_PACE_LOG=%OUT%\pace.csv"
set "KYTY_GPU_TIMING=1"
set "KYTY_CAPTURE_GPU_OPS=0"
start "distant detail on/off" /min py -3 -I "%~dp0..\tools\live_ab.py" run --file "%KYTY_LIVE_FILE%" --stop-file "%OUT%\stop.txt" --period 4 --duration 5400 --state KYTY_LIVE_TEST_CP_SPIN_US=1 --state KYTY_LIVE_TEST_CP_SPIN_US=0
start "distant detail value" /min py -3 -I "%~dp0..\tools\game_value_ab.py" --log "%OUT%\values.txt" --file "%KYTY_LIVE_FILE%" --stop-file "%OUT%\stop.txt" --marker KYTY_LIVE_TEST_CP_SPIN_US --va 0x31bef98 --original=-10 --value 0=-14 --value 1=-10
call "%~dp0play-full.cmd" %1
set "RC=%errorlevel%"
echo stop> "%OUT%\stop.txt"
exit /b %RC%
