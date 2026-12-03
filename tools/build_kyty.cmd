@echo off
rem Builds Kyty int21 + the AstroHybrid series (refs\kyty-int21) for the FastballX feasibility test.
rem Usage: build_kyty.cmd [configure|build|dll]
setlocal
set "SRC=C:\fbx\refs\kyty-int21"
set "OUT=C:\fbx\work\kyty-build"
set "DLL=C:\fbx\work\kyty-gpu"
set "LLVM=C:/Program Files/LLVM/bin"
call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 10
set "PATH=C:\Program Files\LLVM\bin;C:\Users\Ariel Osvaldo\tools\glslang-16.6.0\bin;C:\fbx\toolchain\ninja;%PATH%"
if "%1"=="build" goto build
if "%1"=="dll" goto dll
cmake -S "%SRC%" -B "%OUT%" -G Ninja ^
  -DCMAKE_BUILD_TYPE=Release ^
  -DCMAKE_C_COMPILER="%LLVM%/clang-cl.exe" -DCMAKE_CXX_COMPILER="%LLVM%/clang-cl.exe" ^
  -DCMAKE_LINKER="%LLVM%/lld-link.exe" -DCMAKE_AR="%LLVM%/llvm-lib.exe" ^
  -DKYTY_BUILD_LAUNCHER=OFF -DKYTY_EMULATOR_IPO=OFF -DKYTY_CP_DIAGNOSTICS=OFF ^
  -DKYTY_BUILD_ORIGIN=Source -DKYTY_MARCH= || exit /b 11
if "%1"=="configure" exit /b 0
:build
cmake --build "%OUT%" --target kyty_emulator --parallel 12 || exit /b 12
if "%1"=="build" exit /b 0
:dll
py -3 -I "%SRC%\tools\hybrid\build_kyty_gpu.py" "%OUT%" "%DLL%" || exit /b 13
exit /b 0
