@echo off
rem The full game (play-full.cmd's settings) under RenderDoc: F1 in the game captures two guest flips
rem into run-hybrid\_RenderDoc\. See renderdoc-hybrid.cmd for the details; that one is the quick match.
rem tools/make_run_hybrid.py copies this file into run-hybrid/.
call "%~dp0play-full.cmd" renderdoc
exit /b %errorlevel%
