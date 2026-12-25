@echo off
setlocal
rem The full game while three amounts of detail take turns, 4 seconds each (KYTY_LIVE_TEST_CP_SPIN_US, 0-2 us, only marks
rem them in the log):
rem   0  characters and hair as on the PS5 (eboot 0x31bef98 = -14), crowd as the game picks it
rem   1  characters and hair as shipped (-10, game patch character_detail_1080p), crowd as the game picks it
rem   2  as 1, and the crowd's detail distances times 0.675 (eboot 0x3b0b3c8 = 1.134, the game's own unused setting):
rem      the game keeps fine spectators 1.35 times farther out at 4K than at 1080p, although they cover 2 times the pixels
rem For the frame time and to see whether a change can be seen.
rem Results: run-hybrid\logs\detail-ab\ (pace.csv, character.txt, crowd.txt, watch.txt) and logs\stdout.log. Report:
rem   py -3 -I tools\live_ab.py report run-hybrid\logs\stdout.log --keys KYTY_LIVE_TEST_CP_SPIN_US --ref KYTY_LIVE_TEST_CP_SPIN_US=1 --min-frames 40 --min-ms 17
cd /d "%~dp0"
set "OUT=%~dp0logs\detail-ab"
if not exist "%OUT%" mkdir "%OUT%"
del /q "%OUT%\live.txt" "%OUT%\stop.txt" 2>nul
set "KYTY_LIVE_FILE=%OUT%\live.txt"
set "KYTY_PACE_LOG=%OUT%\pace.csv"
set "KYTY_GPU_TIMING=1"
set "KYTY_CAPTURE_GPU_OPS=0"
set "AB=%~dp0..\tools\game_value_ab.py"
set "ABARGS=--file "%KYTY_LIVE_FILE%" --stop-file "%OUT%\stop.txt" --marker KYTY_LIVE_TEST_CP_SPIN_US"
start "detail states" /min py -3 -I "%~dp0..\tools\live_ab.py" run --file "%KYTY_LIVE_FILE%" --stop-file "%OUT%\stop.txt" --period 4 --duration 5400 --state KYTY_LIVE_TEST_CP_SPIN_US=0 --state KYTY_LIVE_TEST_CP_SPIN_US=1 --state KYTY_LIVE_TEST_CP_SPIN_US=2
start "character detail" /min py -3 -I "%AB%" --log "%OUT%\character.txt" %ABARGS% --va 0x31bef98 --original=-10 --value 0=-14 --value 1=-10 --value 2=-10
start "crowd detail" /min py -3 -I "%AB%" --log "%OUT%\crowd.txt" %ABARGS% --va 0x3b0b3c8 --original=0 --value 0=0 --value 1=0 --value 2=1.134
if exist "%~dp0..\work\scratch\cull\crowdwatch.py" start "crowd watch" /min cmd /c "py -3 -I "%~dp0..\work\scratch\cull\crowdwatch.py" "%OUT%\stop.txt" > "%OUT%\watch.txt" 2>&1"
if defined DETAIL_AB_CHECK exit /b 0
call "%~dp0play-full.cmd" %1
set "RC=%errorlevel%"
echo stop> "%OUT%\stop.txt"
exit /b %RC%
