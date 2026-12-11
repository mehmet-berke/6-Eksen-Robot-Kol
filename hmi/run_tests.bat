@echo off
cd /d "%~dp0"
if not exist .venv ( call run_hmi.bat --help >nul 2>&1 )
.venv\Scripts\python -m pytest -q tests
pause
