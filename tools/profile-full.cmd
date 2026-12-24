@echo off
setlocal
rem Whole-run profile (profile-run.cmd) of the full game, as play-full.cmd starts it.
set "APS5_PLAYGO_UNLISTED_CHUNKS=0,1"
call "%~dp0profile-run.cmd"
exit /b %errorlevel%
