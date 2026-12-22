@echo off
rem MLB The Show 26 (hybrid) under RenderDoc. F1 in the game captures two guest flips into
rem run-hybrid\_RenderDoc\kyty_<time>_capture.rdc (Kyty's in-app capture, KYTY_RENDERDOC=1);
rem open it in RenderDoc or with the renderdoc MCP server. Not for frame-rate numbers.
rem Shift+F1 captures KYTY_RENDERDOC_FLIPS consecutive flips (10 unless set, 2 to 60) into one file, for
rem a glitch that flickers; F1 again ends it early. Two high tones: file written. A low tone: refused
rem (less than 4 GiB free on the disk) or failed; the reason is in logs\stdout.log.
rem tools/make_run_hybrid.py copies this file into run-hybrid/.
rem renderdoccmd.exe is looked for in %RENDERDOC_DIR%, Program Files, then %USERPROFILE%\tools\renderdoc-*.
setlocal
cd /d "%~dp0"
set "RD="
if defined RENDERDOC_DIR if exist "%RENDERDOC_DIR%\renderdoccmd.exe" set "RD=%RENDERDOC_DIR%\renderdoccmd.exe"
if not defined RD if exist "%ProgramFiles%\RenderDoc\renderdoccmd.exe" set "RD=%ProgramFiles%\RenderDoc\renderdoccmd.exe"
rem Anywhere below a renderdoc-* folder (the portable zip unpacks into x\RenderDoc_<ver>_64\), but not
rem its 32-bit copy in x86\.
if not defined RD for /d %%d in ("%USERPROFILE%\tools\renderdoc-*") do if not defined RD call :find_rd "%%~d"
if not defined RD (
    echo renderdoccmd.exe not found: set RENDERDOC_DIR to the RenderDoc folder
    pause
    exit /b 1
)
echo RenderDoc: %RD%
rem RivaTuner's present hook stacked on RenderDoc's: a present never returned and the game hung
rem (2026-12-21, stacks in work/scratch/rdtest). Close RivaTuner Statistics Server first.
tasklist /fi "imagename eq RTSS.exe" 2>nul | find /i "RTSS.exe" >nul
if not errorlevel 1 (
    echo RivaTuner Statistics Server is running: it hung the game under RenderDoc. Close it from the tray first,
    echo or press a key to start anyway.
    pause
)
rem Sparse texture residency lost the device under RenderDoc (at the title intro); every texture is
rem fully resident instead. Set before hybrid-env.cmd, whose preset keeps a value already set.
set "KYTY_TEXTURE_SPARSE_RESIDENCY=0"
call "%~dp0hybrid-env.cmd"
set "KYTY_RENDERDOC=1"
set "ANYPS5_LOG_FILE=%~dp0logs\anyps5.log"
if not exist logs mkdir logs
if not exist _RenderDoc mkdir _RenderDoc
rem --opt-soft-memory-limit (MiB): RenderDoc prepares a capture's resource copies in batches under it
rem (Fastball: without it a capture in a match ran out of memory at the key press).
"%RD%" capture -w --opt-soft-memory-limit 2048 -c "%~dp0_RenderDoc\kyty" "%~dp0mlb26.exe" > logs\stdout.log 2> logs\stderr.log
exit /b %errorlevel%

rem for /r takes no loop variable as its root, hence this subroutine.
:find_rd
for /r "%~1" %%f in (renderdoccmd.exe) do if not defined RD if exist "%%f" (
    echo %%f| findstr /i /c:"\x86\" >nul
    if errorlevel 1 set "RD=%%f"
)
exit /b 0
