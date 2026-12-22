@echo off
rem Builds work\tools\kyty_replay.exe (tools\kyty_replay.cpp), the player of frame recordings (docs\frame-replay.md).
setlocal
call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 10
if not exist C:\fbx\work\tools mkdir C:\fbx\work\tools
"C:\Program Files\LLVM\bin\clang-cl.exe" /nologo /O2 /EHsc /std:c++20 /MT /W4 -fuse-ld=lld ^
  /D_CRT_SECURE_NO_WARNINGS /I C:\fbx\refs\kyty-int21\src ^
  C:\fbx\tools\kyty_replay.cpp /Fe:C:\fbx\work\tools\kyty_replay.exe /Fo:C:\fbx\work\tools\kyty_replay.obj ^
  /link /DYNAMICBASE /HIGHENTROPYVA || exit /b 11
exit /b 0
