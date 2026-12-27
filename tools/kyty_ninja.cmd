@echo off
rem Runs ninja in work\kyty-build inside the Visual Studio x64 environment. Arguments go to ninja.
call "%~dp0dev-env.cmd" || exit /b 1
cd /d C:\fbx\work\kyty-build || exit /b 1
C:\fbx\toolchain\ninja\ninja.exe %*
