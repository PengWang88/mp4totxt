@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" goto missing
start "" ".venv\Scripts\pythonw.exe" "app\main.py"
exit /b 0
:missing
echo Environment missing. Run scripts\setup.ps1 first.
pause
