@echo off
rem Starts Pip's Cottage from the project folder (the code as it is, not the downloaded .exe).
rem Works wherever the project lives: every path is relative to this file.
cd /d "%~dp0"

if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" "desktop.py"
    exit /b
)

rem No .venv yet: set one up the first time (needs Python 3.12 from python.org).
where py >nul 2>nul || (
    echo Pip's Cottage needs Python 3.12. Get it from https://www.python.org/downloads/ and run this again.
    pause
    exit /b 1
)
echo Setting up Pip's Cottage for the first time, this takes a minute or two...
py -3.12 -m venv .venv || (pause & exit /b 1)
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt pywebview pystray pillow || (pause & exit /b 1)
start "" ".venv\Scripts\pythonw.exe" "desktop.py"
