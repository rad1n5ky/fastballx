@echo off
rem Starts FastballX as usual, and the game notes what the graphics card is working on. If the card stops answering
rem again, the log then names the work it was stuck in: Tools > Problem report.
rem Put this file into the FastballX folder, next to FastballX.exe.
cd /d "%~dp0"
if not exist FastballX.exe goto wrongfolder
tasklist /fi "imagename eq FastballX.exe" | find /i "FastballX.exe" >nul && goto running
tasklist /fi "imagename eq mlb26.exe" | find /i "mlb26.exe" >nul && goto running
set "KYTY_DEVICE_FAULT_DIAGNOSTICS=1"
start "" FastballX.exe
exit /b

:running
echo FastballX is open. Close it, then start this file again.
pause
exit /b

:wrongfolder
echo Put this file into the FastballX folder, next to FastballX.exe, and start it there.
pause
