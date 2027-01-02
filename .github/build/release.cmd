@echo off
rem tools\make_release.py in Visual Studio's environment: linking the three forwarders opens its C library.
call C:\fbx\tools\dev-env.cmd || exit /b 1
cd /d C:\fbx || exit /b 1
python -I -u tools\make_release.py --no-zip || exit /b 1
exit /b 0
