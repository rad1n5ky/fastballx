@echo off
rem Builds work\tools\spvtool.exe (tools\spvtool.cpp) against the SPIRV-Tools libraries of Kyty's build tree.
setlocal
set "K=C:\fbx\work\kyty-build\3rdparty\SPIRV-Tools\source"
call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 10
if not exist C:\fbx\work\tools mkdir C:\fbx\work\tools
"C:\Program Files\LLVM\bin\clang-cl.exe" /nologo /O2 /EHsc /std:c++17 /MD -fuse-ld=lld ^
  /I C:\fbx\refs\kyty-int21\3rdparty\SPIRV-Tools\include ^
  C:\fbx\tools\spvtool.cpp /Fe:C:\fbx\work\tools\spvtool.exe /Fo:C:\fbx\work\tools\spvtool.obj ^
  /link "%K%\opt\SPIRV-Tools-opt.lib" "%K%\SPIRV-Tools.lib" || exit /b 11
exit /b 0
