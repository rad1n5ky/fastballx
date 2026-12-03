@echo off
rem MLB The Show 26 with Kyty's GPU stack (FastballX hybrid): Kyty draws, AnyPS5 runs everything else.
rem tools/make_run_hybrid.py copies this file into run-hybrid/ when it is missing there.
rem The switches are in hybrid-env.cmd; FASTBALLX_KYTY_TUNING=0 runs with Kyty's built-in defaults.
setlocal
cd /d "%~dp0"
call "%~dp0hybrid-env.cmd"
set "ANYPS5_LOG_FILE=%~dp0logs\anyps5.log"
if not exist logs mkdir logs
rem Full path: with NoDefaultCurrentDirectoryInExePath set, cmd does not run programs from the
rem current folder by bare name.
start "" /b /wait /%FASTBALLX_PRIORITY% "%~dp0mlb26.exe" > logs\stdout.log 2> logs\stderr.log
