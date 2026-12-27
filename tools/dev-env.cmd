@echo off
rem The build tools of this PC, for the other scripts here: call "%~dp0dev-env.cmd" || exit /b 1
rem Nothing in it depends on whose PC it is. It sets FBX_LLVM and puts Visual Studio's x64 tools, LLVM, glslang and
rem Ninja on PATH. Where a tool is not in its usual place, set before calling any script:
rem   FBX_VCVARS    ...\VC\Auxiliary\Build\vcvars64.bat   (default: the newest Visual Studio or Build Tools, by vswhere)
rem   FBX_LLVM      the LLVM folder                       (default: %ProgramFiles%\LLVM)
rem   FBX_GLSLANG   the folder with glslang.exe           (default: PATH, the Vulkan SDK, toolchain\glslang*\bin,
rem                                                        %USERPROFILE%\tools\glslang*\bin)
if not exist "C:\fbx\tools\dev-env.cmd" (
    echo C:\fbx does not lead to this checkout: run tools\setup_dev.cmd once. 1>&2
    exit /b 1
)
if not defined FBX_LLVM set "FBX_LLVM=%ProgramFiles%\LLVM"
if not exist "%FBX_LLVM%\bin\clang-cl.exe" (
    echo clang-cl.exe was not found in "%FBX_LLVM%\bin": install LLVM ^(winget install LLVM.LLVM^) or set FBX_LLVM. 1>&2
    exit /b 1
)
if not defined FBX_GLSLANG for /f "delims=" %%g in ('where glslang.exe 2^>nul') do if not defined FBX_GLSLANG set "FBX_GLSLANG=%%~dpg"
if not defined FBX_GLSLANG if defined VULKAN_SDK if exist "%VULKAN_SDK%\Bin\glslang.exe" set "FBX_GLSLANG=%VULKAN_SDK%\Bin"
if not defined FBX_GLSLANG for /d %%d in ("C:\fbx\toolchain\glslang*" "%USERPROFILE%\tools\glslang*") do if exist "%%~d\bin\glslang.exe" set "FBX_GLSLANG=%%~d\bin"
if defined VSCMD_VER goto ready
if defined FBX_VCVARS goto visual_studio
set "FBX_VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if exist "%FBX_VSWHERE%" for /f "usebackq delims=" %%i in (`"%FBX_VSWHERE%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "FBX_VCVARS=%%i\VC\Auxiliary\Build\vcvars64.bat"
if not defined FBX_VCVARS (
    echo Visual Studio's C++ tools were not found: install the Build Tools with "Desktop development with C++", or set FBX_VCVARS. 1>&2
    exit /b 1
)
:visual_studio
call "%FBX_VCVARS%" >nul || (echo "%FBX_VCVARS%" failed. 1>&2 & exit /b 1)
:ready
set "PATH=%FBX_LLVM%\bin;%FBX_GLSLANG%;C:\fbx\toolchain\ninja;%PATH%"
exit /b 0
