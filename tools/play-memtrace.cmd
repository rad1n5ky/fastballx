@echo off
setlocal
rem The full game with the op memory trace (Kyty opMemTrace.h): an F12 capture also writes op-memory.txt, the
rem guest memory that every draw and dispatch of 3 frames in 120 touches. tools/op_reorder_sim.py replays it.
rem The traced frames are slow, so do not compare frame rates with these captures. GPU op timings are off.
set "KYTY_OP_MEM_TRACE=1"
set "KYTY_CAPTURE_GPU_OPS=0"
call "%~dp0play-full.cmd" %1
exit /b %errorlevel%
