@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" "keygen\main.py"
) else (
    start "" pythonw "keygen\main.py"
)
