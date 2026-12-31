@echo off
rem Puts back the graphics library that came with FastballX.
cd /d "%~dp0"
if not exist amd-build\original-0.1.2\kyty_gpu.dll goto nothing
tasklist /fi "imagename eq mlb26.exe" | find /i "mlb26.exe" >nul && goto running
set "NOW="
set /p NOW=<VERSION
if not "%NOW:~0,5%"=="0.1.2" goto nothing
copy /y amd-build\original-0.1.2\kyty_gpu.dll engine\runtime\kyty_gpu.dll >nul
if errorlevel 1 goto failed
if exist game\kyty_gpu.dll copy /y amd-build\original-0.1.2\kyty_gpu.dll game\kyty_gpu.dll >nul
if errorlevel 1 goto failed
echo Done. FastballX has its own graphics library again.
goto end
:nothing
echo There is nothing to put back here.
goto end
:running
echo Close the game first, then start this again.
goto end
:failed
echo A file could not be replaced. Close FastballX and try again.
:end
pause
