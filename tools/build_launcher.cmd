@echo off
rem Builds the players' launcher, launcher\*.cpp, into work\launcher\FastballX.exe. Dear ImGui and nlohmann/json come
rem from Kyty's checkout (refs\kyty-int21\3rdparty). /MT: no Visual C++ runtime needed, it is one of the things it checks.
rem Dear ImGui is compiled once into work\launcher\imgui.lib; "build_launcher.cmd clean" compiles it again.
setlocal
call "%~dp0dev-env.cmd" || exit /b 1
cd /d C:\fbx\launcher || exit /b 1
set "OUT=C:\fbx\work\launcher"
set "IMGUI=C:\fbx\refs\kyty-int21\3rdparty\imgui"
if not exist "%OUT%" mkdir "%OUT%"
if "%~1"=="clean" if exist "%OUT%\imgui.lib" del "%OUT%\imgui.lib"
set /p VERSION=<C:\fbx\VERSION
set "COMMAS=%VERSION:.=,%,0"
set CL_OPTIONS=/nologo /O2 /EHsc /std:c++20 /utf-8 /MT /DUNICODE /D_UNICODE /DNOMINMAX /DWIN32_LEAN_AND_MEAN ^
  /D_WIN32_WINNT=0x0A00 /D_CRT_SECURE_NO_WARNINGS /I "%IMGUI%" /I "%IMGUI%\backends"
if exist "%OUT%\imgui.lib" goto launcher
"%FBX_LLVM%\bin\clang-cl.exe" %CL_OPTIONS% /c "%IMGUI%\imgui.cpp" "%IMGUI%\imgui_draw.cpp" "%IMGUI%\imgui_tables.cpp" ^
  "%IMGUI%\imgui_widgets.cpp" "%IMGUI%\backends\imgui_impl_dx11.cpp" "%IMGUI%\backends\imgui_impl_win32.cpp" ^
  /Fo"%OUT%\\" || exit /b 2
"%FBX_LLVM%\bin\llvm-lib.exe" /nologo /out:"%OUT%\imgui.lib" "%OUT%\imgui*.obj" || exit /b 2
:launcher
rc /nologo /dFBX_VERSION_COMMAS=%COMMAS% /fo "%OUT%\launcher.res" launcher.rc || exit /b 2
"%FBX_LLVM%\bin\clang-cl.exe" %CL_OPTIONS% /W4 -fuse-ld=lld /imsvc C:\fbx\refs\kyty-int21\3rdparty\nlohmann_json\single_include ^
  main.cpp app.cpp worker.cpp "%OUT%\launcher.res" "%OUT%\imgui.lib" /Fo"%OUT%\\" /Fe"%OUT%\FastballX.exe" ^
  /link /SUBSYSTEM:WINDOWS /MANIFEST:NO /DYNAMICBASE /HIGHENTROPYVA d3d11.lib d3dcompiler.lib dxgi.lib dwmapi.lib ^
  user32.lib gdi32.lib shell32.lib ole32.lib uuid.lib imm32.lib advapi32.lib || exit /b 3
exit /b 0
