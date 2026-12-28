@echo off
rem Puts back what came with FastballX: the graphics library and the list of switches.
cd /d "%~dp0"
if not exist FastballX.exe goto wrongfolder
if not exist amd-build\original\kyty_gpu.dll goto nothing
tasklist /fi "imagename eq FastballX.exe" | find /i "FastballX.exe" >nul && goto running
tasklist /fi "imagename eq mlb26.exe" | find /i "mlb26.exe" >nul && goto running
set "NOW="
set "WAS="
set /p NOW=<VERSION
set /p WAS=<amd-build\original\VERSION
if not "%NOW%"=="%WAS%" goto updated
copy /y amd-build\original\kyty_gpu.dll engine\runtime\kyty_gpu.dll >nul
if errorlevel 1 goto failed
if not exist game\kyty_gpu.dll goto placed
copy /y amd-build\original\kyty_gpu.dll game\kyty_gpu.dll >nul
if errorlevel 1 goto failed
:placed
copy /y amd-build\original\environment.json engine\data\environment.json >nul
if errorlevel 1 goto failed
echo Done. FastballX is as it came again.
goto end
:nothing
echo There is nothing to put back.
goto end
:updated
echo FastballX was updated since: the update has already replaced the library. If the game does not start, use
echo Tools, Repair the game in FastballX.
goto end
:wrongfolder
echo Start this file in the FastballX folder, next to FastballX.exe.
goto end
:running
echo Close FastballX and the game first, then start this again.
goto end
:failed
echo A file could not be replaced. Is the game still running?
:end
pause
