@echo off
rem Prepares a checkout for development on any PC (docs\building.md): run it once, and again after moving the checkout.
rem It makes the junction C:\fbx, which leads to this checkout, and says which build tools are missing. No administrator
rem rights needed; it installs nothing.
rem
rem Why C:\fbx: AnyPS5's and Kyty's build trees go over Windows' path length limit under a longer folder, and Kyty's
rem speed profile names functions by their source path, so everybody builds from the same one.
setlocal
for %%i in ("%~dp0..") do set "REPO=%%~fi"
if exist "C:\fbx\" (
    fsutil reparsepoint query C:\fbx >nul 2>&1 || (echo C:\fbx is a real folder: move it away first. 1>&2 & exit /b 1)
    rem rmdir without /s takes only the link away
    rmdir C:\fbx || exit /b 1
)
mklink /J C:\fbx "%REPO%" >nul || exit /b 1
echo C:\fbx leads to %REPO%
rem The check that keeps game data, keys and personal paths out of commits (tools\check_content.py)
git -C C:\fbx config core.hooksPath .githooks

set "MISSING="
call :tool git "Git for Windows: winget install Git.Git"
call :tool cmake "CMake 4: winget install Kitware.CMake"
call :tool py "Python 3.13 or newer from python.org (winget install Python.Python.3.13)"
if not exist "C:\fbx\toolchain\mingw64\bin\g++.exe" call :missing "WinLibs GCC 15.2.0 r7 (UCRT, POSIX threads, SEH), unpacked to toolchain\mingw64: https://winlibs.com"
if not exist "C:\fbx\toolchain\ninja\ninja.exe" call :missing "Ninja 1.13.2, unpacked to toolchain\ninja: https://github.com/ninja-build/ninja/releases"
rem dev-env.cmd looks for Visual Studio, LLVM and glslang itself
call "%~dp0dev-env.cmd" || set "MISSING=1"
where glslang.exe >nul 2>&1 || call :missing "glslang 16.6, unpacked to toolchain\glslang: https://github.com/KhronosGroup/glslang/releases"
if not exist "C:\fbx\PPSA30630\PPSA30630-app\eboot.bin" echo Note: no game yet. Link your copy: mklink /J "%REPO%\PPSA30630\PPSA30630-app" "your folder with eboot.bin"
if defined MISSING (echo. & echo Install what is listed above, then run this again. & exit /b 2)
echo Every build tool was found.
exit /b 0

:tool
where %1 >nul 2>&1 || call :missing %2
exit /b 0

:missing
echo Missing: %~1
set "MISSING=1"
exit /b 0
