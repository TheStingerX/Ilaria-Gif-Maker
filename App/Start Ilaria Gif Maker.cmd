@echo off
cd /d "%~dp0"
if exist "runtime\pythonw.exe" (
    start "" "runtime\pythonw.exe" "%~dp0studio.py" %*
    exit /b 0
)
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" "%~dp0studio.py" %*
    exit /b 0
)
echo Missing Python runtime (checked runtime\pythonw.exe and .venv\Scripts\pythonw.exe).
echo Run Setup.cmd in the App folder first.
pause
exit /b 1
