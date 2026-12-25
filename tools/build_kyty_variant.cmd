@echo off
rem Builds kyty_gpu.dll in its own build tree with extra CMake options, next to the normal one (build_kyty.cmd).
rem Usage: set "KYTY_VARIANT_OPTIONS=-DOPTION=VALUE ..." then build_kyty_variant.cmd <name> [configure|build|dll|all]
rem   (cmd splits batch arguments at "=", so the CMake options come through that variable).
rem   tree work\kyty-build-<name>, DLL in work\kyty-gpu-<name>. Same base options as build_kyty.cmd.
rem Variants in use:
rem   opt     -DKYTY_MARCH=x86-64-v3 -DKYTY_EMULATOR_IPO=ON
rem   pgogen  the same + -DKYTY_PGO_GENERATE=ON -DKYTY_PGO_IR=ON (instrumented; run with KYTY_PGO_FILE=<file.profraw>)
rem   pgo     the same as opt + -DKYTY_PGO_USE=<file.profdata> -DKYTY_PGO_IR=ON
rem   prof    the release options (pgo with C:/fbx/work/pgo/kyty.profdata) + -DKYTY_DEBUG_LINES=ON:
rem           line tables, so CP samplers and F12 captures name internal and inlined functions (the release
rem           PDB has public symbols only and credits them to a neighbour). Copy its kyty_gpu.dll/.pdb into
rem           run-hybrid for a profiling run; py -3 -I tools/make_run_hybrid.py puts the release DLL back.
rem PGO profiles match functions by name, and clang-cl names functions in anonymous namespaces after the
rem source path, so every variant configures from the same path (C:/fbx/refs/kyty-int21, KYTY_PGO_SOURCE_DIR).
rem The options are compile options, not CMAKE_CXX_FLAGS: Kyty's codegen version (shader cache key) stays.
setlocal
if "%~1"=="" (echo usage: build_kyty_variant.cmd ^<name^> [configure^|build^|dll^|all] [-D...] & exit /b 2)
set "NAME=%~1"
set "STEP=%~2"
if "%STEP%"=="" set "STEP=all"
set "SRC=C:/fbx/refs/kyty-int21"
set "OUT=C:\fbx\work\kyty-build-%NAME%"
set "DLL=C:\fbx\work\kyty-gpu-%NAME%"
set "LLVM=C:/Program Files/LLVM/bin"
set "EXTRA=%KYTY_VARIANT_OPTIONS%"
call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 10
set "PATH=C:\Program Files\LLVM\bin;C:\Users\Ariel Osvaldo\tools\glslang-16.6.0\bin;C:\fbx\toolchain\ninja;%PATH%"
if "%STEP%"=="build" goto build
if "%STEP%"=="dll" goto dll
cmake -S "%SRC%" -B "%OUT%" -G Ninja ^
  -DCMAKE_BUILD_TYPE=Release ^
  -DCMAKE_C_COMPILER="%LLVM%/clang-cl.exe" -DCMAKE_CXX_COMPILER="%LLVM%/clang-cl.exe" ^
  -DCMAKE_LINKER="%LLVM%/lld-link.exe" -DCMAKE_AR="%LLVM%/llvm-lib.exe" ^
  -DKYTY_BUILD_LAUNCHER=OFF -DKYTY_CP_DIAGNOSTICS=OFF -DKYTY_BUILD_ORIGIN=Source ^
  -DKYTY_PGO_SOURCE_DIR=%SRC% %EXTRA% || exit /b 11
if "%STEP%"=="configure" exit /b 0
:build
cmake --build "%OUT%" --target kyty_emulator --parallel 12 || exit /b 12
if "%STEP%"=="build" exit /b 0
:dll
py -3 -I "C:\fbx\refs\kyty-int21\tools\hybrid\build_kyty_gpu.py" "%OUT%" "%DLL%" || exit /b 13
exit /b 0
