@echo off
rem One run of FastballX as on a new PC: without the shaders that this PC has already built. They are set aside for the run
rem and put back at the end. If this window is closed too early, start this file again: it puts them back first.
rem It belongs into the FastballX folder, next to FastballX.exe. amd-test.cmd comes first: it installs the library.
cd /d "%~dp0"
set "OUT=%~dp0first-launch"
set "AMD=%LOCALAPPDATA%\AMD"
if not exist FastballX.exe goto wrongfolder
if not exist game\kyty_gpu.dll goto wrongfolder
tasklist /fi "imagename eq FastballX.exe" | find /i "FastballX.exe" >nul && goto running
tasklist /fi "imagename eq mlb26.exe" | find /i "mlb26.exe" >nul && goto running

if exist game\_PipelineCache.kept goto interrupted
if exist "%AMD%\VkCache.kept" goto interrupted
goto start
:interrupted
echo The last test was interrupted. Its shaders go away, those of this PC come back.
call :putback
if exist game\_PipelineCache.kept goto notback
if exist "%AMD%\VkCache.kept" goto notback

:start
if exist first-launch rmdir /s /q first-launch
if exist first-launch.zip del first-launch.zip
mkdir first-launch
if errorlevel 1 goto failed
if exist game\_PipelineCache ren game\_PipelineCache _PipelineCache.kept
if exist game\_PipelineCache goto inuse
rem AMD's driver keeps the shaders of all Vulkan games here
dir /s /-c "%AMD%" > first-launch\amd-before.txt 2>nul
if exist "%AMD%\VkCache" ren "%AMD%\VkCache" VkCache.kept
if exist "%AMD%\VkCache" goto inuse

set "KYTY_FRAME_TIMES_LOG=%OUT%\frametimes.csv"
set "KYTY_PIPELINE_STATS=1"
rem The game notes what the graphics card is working on, in case it stops answering
set "KYTY_DEVICE_FAULT_DIAGNOSTICS=1"
rem Nothing of earlier tests in this run
set "VK_INSTANCE_LAYERS="
set "VK_ADD_LAYER_PATH="
set "SHADER_READS="

echo This run is like the very first one on a new PC. It will stutter, and at the uniforms the picture can stand still
echo for up to a minute. Let it.
echo.
echo 1. Start the game from the FastballX window.
echo 2. Exhibition: Yankees at Mariners, in T-Mobile Park, CPU against CPU.
echo 3. At the uniforms, wait until a player stands there. Then start the game and let it play for 5 minutes.
echo 4. Close the game and FastballX, but not this window.
echo.
start "" /wait FastballX.exe

copy /y VERSION first-launch\VERSION.txt >nul
copy /y game\logs\stderr.log first-launch\stderr.log >nul
copy /y game\logs\stdout.log first-launch\stdout.log >nul
copy /y game\logs\anyps5.log first-launch\anyps5.log >nul
if exist amd-build\SOURCE.txt copy /y amd-build\SOURCE.txt first-launch\SOURCE.txt >nul
certutil -hashfile game\kyty_gpu.dll SHA256 > first-launch\library.txt
rem Which pipelines were built (no code of the game in it), and how big the new shader folders are
if exist game\_PipelineCache\PPSA30630.pipelines.journal copy /y game\_PipelineCache\PPSA30630.pipelines.journal first-launch\ >nul
dir /-c game\_PipelineCache > first-launch\pipeline-cache.txt 2>nul
dir /s /-c "%AMD%" > first-launch\amd-after.txt 2>nul
call :putback
powershell -NoProfile -Command "Compress-Archive -Path 'first-launch\*' -DestinationPath 'first-launch.zip' -Force"
if exist game\_PipelineCache.kept goto notback
if exist "%AMD%\VkCache.kept" goto notback
if not exist first-launch.zip goto nozip
echo Done, and the shaders of this PC are back. Send first-launch.zip from the FastballX folder.
goto end

:putback
if not exist game\_PipelineCache.kept goto putback2
if exist game\_PipelineCache rmdir /s /q game\_PipelineCache
ren game\_PipelineCache.kept _PipelineCache
:putback2
if not exist "%AMD%\VkCache.kept" exit /b
if exist "%AMD%\VkCache" rmdir /s /q "%AMD%\VkCache"
ren "%AMD%\VkCache.kept" VkCache
exit /b

:wrongfolder
echo Put this file into the FastballX folder, next to FastballX.exe, and start it there.
goto end
:running
echo Close FastballX and the game first, then start this again.
goto end
:inuse
call :putback
echo A shader folder is in use by another program. Close other games and start this again, or restart Windows first.
goto end
:notback
echo The shaders of this PC could not be put back, because another program uses the folder. Close other games, or restart
echo Windows, and start this file again. It puts them back first. Then close it, if you don't want another test.
goto end
:nozip
echo The zip could not be made. Send the files in the folder first-launch instead. The shaders of this PC are back.
goto end
:failed
echo The folder first-launch could not be made. Close it if it is open, then try again.
:end
pause
