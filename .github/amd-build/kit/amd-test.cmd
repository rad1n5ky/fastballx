@echo off
rem Plays FastballX with the graphics library of this kit (built with the fixes for AMD cards) and collects its logs.
rem Extract the kit into the FastballX folder, next to FastballX.exe. amd-undo.cmd puts everything back.
cd /d "%~dp0"
if not exist FastballX.exe goto wrongfolder
if not exist amd-build\kyty_gpu.dll goto nodll
if not exist engine\runtime\kyty_gpu.dll goto wrongfolder
tasklist /fi "imagename eq FastballX.exe" | find /i "FastballX.exe" >nul && goto running
tasklist /fi "imagename eq mlb26.exe" | find /i "mlb26.exe" >nul && goto running

rem What came with FastballX is kept, once for each version of it
set "KEEP=amd-build\original"
if not exist %KEEP% mkdir %KEEP%
set "NOW="
set "WAS="
set /p NOW=<VERSION
if exist %KEEP%\VERSION set /p WAS=<%KEEP%\VERSION
if "%NOW%"=="%WAS%" goto kept
copy /y engine\runtime\kyty_gpu.dll %KEEP%\kyty_gpu.dll >nul
if errorlevel 1 goto failed
copy /y engine\data\environment.json %KEEP%\environment.json >nul
if errorlevel 1 goto failed
copy /y VERSION %KEEP%\VERSION >nul
if errorlevel 1 goto failed
:kept
copy /y amd-build\kyty_gpu.dll engine\runtime\kyty_gpu.dll >nul
if errorlevel 1 goto failed
if not exist game\kyty_gpu.dll goto placed
copy /y amd-build\kyty_gpu.dll game\kyty_gpu.dll >nul
if errorlevel 1 goto failed
:placed
rem The list of switches as FastballX came (the first kits set a longer wait for "Compiling shaders" in it)
copy /y %KEEP%\environment.json engine\data\environment.json >nul
if errorlevel 1 goto failed

if exist amd-build\out rmdir /s /q amd-build\out
mkdir amd-build\out
set "KYTY_FRAME_TIMES_LOG=%~dp0amd-build\out\frametimes.csv"
rem F12: 15 seconds of GPU times (one beep at the start, two at the end)
set "KYTY_CAPTURE_KEY=1"
set "KYTY_CAPTURE_GPU_OPS=1"
set "KYTY_CAPTURE_SECONDS=15"
set "KYTY_CAPTURE_CP_SAMPLE_US=0"
set "KYTY_CAPTURE_THREAD_SAMPLE_MS=0"
set "KYTY_CAPTURE_COUNTERS=0"
set "KYTY_CAPTURE_DIR=%~dp0amd-build\out"
rem Nothing of the add-on (capture-shader.bat) in this run: the library has to do it alone
set "VK_INSTANCE_LAYERS="
set "VK_ADD_LAYER_PATH="
set "SHADER_READS="
echo 1. Start the game from the FastballX window. The first start takes longer: "Compiling shaders" has to do all of them
echo    again. Let it finish.
echo 2. At the uniforms, wait until a player stands there, then press F12 once. One beep, then two beeps 15 seconds later.
echo 3. Play. While you bat or pitch, press F12 once more.
echo 4. Close the game and FastballX, but not this window. The same after a crash.
start "" /wait FastballX.exe

copy /y game\logs\stderr.log amd-build\out\stderr.log >nul
copy /y game\logs\stdout.log amd-build\out\stdout.log >nul
copy /y game\logs\anyps5.log amd-build\out\anyps5.log >nul
copy /y VERSION amd-build\out\VERSION.txt >nul
copy /y amd-build\SOURCE.txt amd-build\out\SOURCE.txt >nul
certutil -hashfile game\kyty_gpu.dll SHA256 > amd-build\out\library.txt
if exist amd-test.zip del amd-test.zip
powershell -NoProfile -Command "Compress-Archive -Path 'amd-build\out\*' -DestinationPath 'amd-test.zip' -Force"
echo Done. Send amd-test.zip from the FastballX folder.
goto end

:wrongfolder
echo Extract the whole kit into the FastballX folder, next to FastballX.exe, and start this file there.
goto end
:nodll
echo amd-build\kyty_gpu.dll is missing. Extract the whole kit into the FastballX folder.
echo If it was there before, your antivirus may have removed it.
goto end
:running
echo Close FastballX and the game first, then start this again.
goto end
:failed
echo A file could not be replaced. Run amd-undo.cmd, then try again.
:end
pause
