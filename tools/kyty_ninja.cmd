@echo off
rem Runs ninja in work\kyty-build inside the Visual Studio x64 environment. Arguments go to ninja.
call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
cd /d C:\fbx\work\kyty-build || exit /b 1
C:\fbx\toolchain\ninja\ninja.exe %*
