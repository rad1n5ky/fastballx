@echo off
setlocal
rem Full game with the two local installation chunks. Keep play-hybrid.cmd for the quick match.
set "APS5_PLAYGO_UNLISTED_CHUNKS=0,1"
rem Dispatch overlap stays on, as in play-hybrid.cmd. It was off here from 2026-12-21 to 2026-12-22 after a
rem GPU loss, but the next loss (07:59, same shader hung) came with it off, and off also turns off dispatch
rem grouping (docs/port-notes.md, 2026-12-22).
if /i "%~1"=="renderdoc" (
    call "%~dp0renderdoc-hybrid.cmd"
) else (
    call "%~dp0play-hybrid.cmd"
)
exit /b %errorlevel%
