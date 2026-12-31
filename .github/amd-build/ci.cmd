@echo off
rem The steps of .github/workflows/graphics.yml that need Visual Studio's environment: ci.cmd configure, build or link.
call C:\fbx\tools\dev-env.cmd || exit /b 1
set "LLVM=%FBX_LLVM:\=/%/bin"
if "%1"=="configure" goto configure
if "%1"=="build" goto build
if "%1"=="link" goto link
echo ci.cmd: configure, build or link 1>&2
exit /b 1

rem The options of tools\build_kyty.cmd. The speed profile that it uses is not in the repository, so this takes the one of
rem Kyty's own release. It fits the code that no patch has changed, and it was recorded from C:\kyty-src19.
:configure
mklink /J C:\kyty-src19 C:\fbx\refs\kyty-int21 || exit /b 1
cmake -S C:\kyty-src19 -B C:\fbx\work\kyty-build -G Ninja ^
  -DCMAKE_BUILD_TYPE=Release ^
  -DCMAKE_C_COMPILER="%LLVM%/clang-cl.exe" -DCMAKE_CXX_COMPILER="%LLVM%/clang-cl.exe" ^
  -DCMAKE_LINKER="%LLVM%/lld-link.exe" -DCMAKE_AR="%LLVM%/llvm-lib.exe" ^
  -DKYTY_BUILD_LAUNCHER=OFF -DKYTY_EMULATOR_IPO=ON -DKYTY_CP_DIAGNOSTICS=OFF ^
  -DKYTY_BUILD_ORIGIN=Source -DKYTY_MARCH=x86-64-v3 ^
  -DKYTY_PGO_USE=C:/kyty-src19/tools/pgo/u59-int21-1.profdata || exit /b 1
exit /b 0

:build
cmake --build C:\fbx\work\kyty-build --target kyty_emulator --parallel 6 || exit /b 1
exit /b 0

:link
python -I C:\fbx\refs\kyty-int21\tools\hybrid\build_kyty_gpu.py C:\fbx\work\kyty-build C:\fbx\work\kyty-gpu || exit /b 1
dumpbin /nologo /exports C:\fbx\work\kyty-gpu\kyty_gpu.dll | findstr /i KytyGpuGetApi || exit /b 1
exit /b 0
