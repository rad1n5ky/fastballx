@echo off
setlocal
set "FASTBALLX_BENCH_DRAW_COPIES=1"
if /i "%~1"=="report" goto report
call "%~dp0bench-draw-reads.cmd"
exit /b %ERRORLEVEL%

:report
call "%~dp0bench-draw-reads.cmd" report "%~f2"
exit /b %ERRORLEVEL%
