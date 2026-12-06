@echo off
rem Entry point for ~/.jetbrains/acp.json on Windows: what run-agent.sh does. Run `uv sync` in ai/ once before.
rem Nothing may be printed here: stdout carries the protocol.
cd /d "%~dp0"
set "PYTHONPATH=..\data\store;%PYTHONPATH%"
set "PYTHONUTF8=1"
.venv\Scripts\python.exe -m agent
