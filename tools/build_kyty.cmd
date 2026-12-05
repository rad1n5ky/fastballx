@echo off
rem Builds Kyty int21 + the AstroHybrid series (refs\kyty-int21) for the FastballX feasibility test.
rem Usage: build_kyty.cmd [configure|build|dll]
rem Optimized like Kyty's releases: x86-64-v3 (AVX2), link-time optimization, and profile-guided
rem optimization when work\pgo\kyty.profdata exists (measured: command-thread work per gameplay frame
rem 14.0 -> 11.5 ms with x86-64-v3 + LTO, -> 9.6 ms with PGO; docs/port-notes.md). The profile
rem counts how often Kyty's own code runs (no game data); it is made by tools\train_kyty_pgo.sh and
rem stays untracked. A missing or stale profile only costs speed: clang skips functions whose code changed.
rem The source path is given with forward slashes and must stay the one the profile was trained
rem from (clang-cl names anonymous-namespace functions after it).
setlocal
set "SRC=C:/fbx/refs/kyty-int21"
set "OUT=C:\fbx\work\kyty-build"
set "DLL=C:\fbx\work\kyty-gpu"
set "LLVM=C:/Program Files/LLVM/bin"
set "PGO=-DKYTY_PGO_USE="
if exist "C:\fbx\work\pgo\kyty.profdata" set "PGO=-DKYTY_PGO_USE=C:/fbx/work/pgo/kyty.profdata"
call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 10
set "PATH=C:\Program Files\LLVM\bin;C:\Users\Ariel Osvaldo\tools\glslang-16.6.0\bin;C:\fbx\toolchain\ninja;%PATH%"
if "%1"=="build" goto build
if "%1"=="dll" goto dll
cmake -S "%SRC%" -B "%OUT%" -G Ninja ^
  -DCMAKE_BUILD_TYPE=Release ^
  -DCMAKE_C_COMPILER="%LLVM%/clang-cl.exe" -DCMAKE_CXX_COMPILER="%LLVM%/clang-cl.exe" ^
  -DCMAKE_LINKER="%LLVM%/lld-link.exe" -DCMAKE_AR="%LLVM%/llvm-lib.exe" ^
  -DKYTY_BUILD_LAUNCHER=OFF -DKYTY_EMULATOR_IPO=ON -DKYTY_CP_DIAGNOSTICS=OFF ^
  -DKYTY_BUILD_ORIGIN=Source -DKYTY_MARCH=x86-64-v3 -DKYTY_PGO_SOURCE_DIR=%SRC% %PGO% || exit /b 11
if "%1"=="configure" exit /b 0
:build
cmake --build "%OUT%" --target kyty_emulator --parallel 12 || exit /b 12
if "%1"=="build" exit /b 0
:dll
py -3 -I "%SRC%\tools\hybrid\build_kyty_gpu.py" "%OUT%" "%DLL%" || exit /b 13
exit /b 0
