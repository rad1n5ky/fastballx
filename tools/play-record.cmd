@echo off
setlocal
rem The full game with frame recording armed (docs/frame-replay.md): F10 records the next 8 frames into
rem work\recordings\rec-<date>-<time>, for replays with the game closed (tools\replay.sh).
rem One beep: it starts, and the game stands still for several seconds. Two beeps: done.
rem A recording needs about 20 GB free on this disk while it is written and takes 5 to 10 GB.
rem F12 captures work as always; take one of the same scene right before F10.
set "KYTY_FRAME_RECORD=1"
if not defined KYTY_FRAME_RECORD_DIR set "KYTY_FRAME_RECORD_DIR=%~dp0..\work\recordings"
if not exist "%KYTY_FRAME_RECORD_DIR%" mkdir "%KYTY_FRAME_RECORD_DIR%"
call "%~dp0play-full.cmd" %1
exit /b %errorlevel%
