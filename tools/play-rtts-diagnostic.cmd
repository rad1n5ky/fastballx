@echo off
setlocal
rem Experimental. Watch additional colour images and log the first CPU reader after GPU writes.
rem The two proven eager readbacks in hybrid-env.cmd stay enabled.
set "KYTY_AUTO_IMAGE_READBACK=1"
rem Record the last GPU checkpoints in case the device is lost at batter walkup.
set "KYTY_DEVICE_FAULT_DIAGNOSTICS=1"
rem For sleeve morphs, bind the draw-time constants instead of fetching them on the recorder later.
set "KYTY_STREAM_COPY_DEFER=0"
call "%~dp0play-full.cmd" %1
exit /b %errorlevel%
