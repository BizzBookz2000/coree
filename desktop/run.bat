@echo off
rem Runs the editor straight from source (no EXE build). Run build.bat once first to set up .venv.
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    echo Run build.bat first to install everything.
    pause
    exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" main.py %*
