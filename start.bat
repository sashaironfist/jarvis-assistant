@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Jarvis isn't set up yet. Run setup.bat first.
    pause
    exit /b 1
)
rem No options: open the Jarvis window (no console; errors go to jarvis.log).
rem With options (--console, --text, --say ...): run in this terminal.
if "%~1"=="" (
    start "" ".venv\Scripts\pythonw.exe" -m jarvis
    exit /b 0
)
".venv\Scripts\python.exe" -m jarvis %*
if errorlevel 1 pause
