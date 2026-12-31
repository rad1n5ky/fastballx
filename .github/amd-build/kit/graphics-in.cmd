@echo off
rem Puts the graphics library of this kit into FastballX. graphics-undo.cmd takes it out again.
cd /d "%~dp0"
if not exist FastballX.exe goto wrongfolder
if not exist engine\runtime\kyty_gpu.dll goto wrongfolder
if not exist amd-build\kyty_gpu.dll goto nodll
tasklist /fi "imagename eq FastballX.exe" | find /i "FastballX.exe" >nul && goto running
tasklist /fi "imagename eq mlb26.exe" | find /i "mlb26.exe" >nul && goto running
set "NOW="
set /p NOW=<VERSION
if not "%NOW:~0,5%"=="0.1.2" goto version
if exist amd-build\original-0.1.2\kyty_gpu.dll goto kept
if not exist amd-build\original-0.1.2 mkdir amd-build\original-0.1.2
copy /y engine\runtime\kyty_gpu.dll amd-build\original-0.1.2\kyty_gpu.dll >nul
if errorlevel 1 goto failed
:kept
copy /y amd-build\kyty_gpu.dll engine\runtime\kyty_gpu.dll >nul
if errorlevel 1 goto failed
if not exist game\kyty_gpu.dll goto uniforms
copy /y amd-build\kyty_gpu.dll game\kyty_gpu.dll >nul
if errorlevel 1 goto failed
:uniforms
rem The game makes the club's uniforms again when this folder is gone. It holds nothing else.
if exist game\download0\ARENAUNIFORMS rmdir /s /q game\download0\ARENAUNIFORMS
echo Done. Start FastballX.exe as usual. The first start takes longer: it compiles all shaders again.
goto end
:wrongfolder
echo Extract the whole kit into the FastballX folder, next to FastballX.exe, and start this file there.
goto end
:nodll
echo amd-build\kyty_gpu.dll is missing. Extract the whole kit into the FastballX folder.
goto end
:running
echo Close FastballX and the game first, then start this again.
goto end
:version
echo This library is only for FastballX 0.1.2.
goto end
:failed
echo A file could not be replaced. Run graphics-undo.cmd, then try again.
:end
pause
