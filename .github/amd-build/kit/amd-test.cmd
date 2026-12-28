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
rem The game notes what the graphics card is working on. If the card stops answering, stdout.log names that work.
set "KYTY_DEVICE_FAULT_DIAGNOSTICS=1"
rem It counts the copies of a frame's data that come too late (Kyty 0099), and the fix goes off and on every 15 seconds.
set "KYTY_STREAM_DEFER_CHECK=1"
set "KYTY_UPLOAD_DMA_LATE_AUDIT=1"
rem Only that fix changes in this run: pipelines are built as before (Kyty 0101 off)
set "KYTY_PIPELINE_AHEAD=0"
set "KYTY_LIVE_FILE=%~dp0amd-build\out\live.txt"
start "The fix goes off and on" /min powershell -NoProfile -ExecutionPolicy Bypass -Command "$n = 0; while (-not (Test-Path 'amd-build\out\stop.txt') -and $n -lt 960) { $n++; Set-Content -LiteralPath 'amd-build\out\live.txt' -Encoding ascii -Value ('KYTY_EOP_AHEAD_COPIES=' + ($n %% 2)), ('KYTY_LIVE_SEQ=' + $n); Start-Sleep -Seconds 15 }"
rem Nothing of the add-on (capture-shader.bat) in this run: the library has to do it alone
set "VK_INSTANCE_LAYERS="
set "VK_ADD_LAYER_PATH="
set "SHADER_READS="
echo In this run the new fix is off half of the time, to compare. The game may stop by itself again. That is fine.
echo.
echo 1. Start the game from the FastballX window. The first start takes longer: "Compiling shaders" has to do all of them
echo    again. Let it finish.
echo 2. Play a game, or let CPU play against CPU, for at least 5 minutes.
echo 3. Close the game and FastballX, but not this window. The same if the game stops by itself.
echo.
echo After this one, start with play-with-notes.cmd. There the fix is always on.
start "" /wait FastballX.exe
echo stop> amd-build\out\stop.txt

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
