@echo off
rem Dispatch findings (FINDINGS.md: the dispatch grouping's memory index; compute chains with an
rem image stay ungrouped), in the wide shot. All three runs count the refused image programs
rem (KYTY_DISPATCH_GROUP_STATS=1). "base": today's memory index; "bucket": the bucketed index
rem (KYTY_DISPATCH_GROUP_INDEX=bucket); "verify": both indexes answer every query and are compared.
rem Usage: tools\bench-dispatch.cmd base^|bucket^|verify
rem Start the tutorial, go to the wide shot, keep it for 40 seconds, then close the game from there.
rem The logs are copied to work\scratch\dispatch-<mode>-<n>.
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0.." || exit /b 1
set "MODE=%~1"
if /i not "%MODE%"=="base" if /i not "%MODE%"=="bucket" if /i not "%MODE%"=="verify" (
    echo Usage: tools\bench-dispatch.cmd base^|bucket^|verify
    exit /b 1
)
tasklist /fi "imagename eq mlb26.exe" | findstr /i /c:"mlb26.exe" >nul
if not errorlevel 1 (
    echo Close the game before starting this run.
    pause
    exit /b 1
)
set "OUT=%CD%\work\scratch\dispatch-%MODE%-%RANDOM%"
mkdir "%OUT%" || exit /b 1
set "KYTY_DISPATCH_GROUP_STATS=1"
set "KYTY_CP_GAP_STATS=1"
set "KYTY_PACE_LOG=%OUT%\pace.csv"
if /i "%MODE%"=="bucket" set "KYTY_DISPATCH_GROUP_INDEX=bucket"
if /i "%MODE%"=="verify" set "KYTY_DISPATCH_GROUP_INDEX=verify"
echo Mode %MODE%. Start the tutorial, hold the wide shot for 40 seconds, then close the game from there.
call run-hybrid\play-hybrid.cmd
copy /y run-hybrid\logs\stdout.log "%OUT%\stdout.log" >nul
copy /y run-hybrid\logs\anyps5.log "%OUT%\anyps5.log" >nul
echo Logs in "%OUT%"
pause
exit /b 0
