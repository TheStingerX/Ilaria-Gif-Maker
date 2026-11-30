@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" (
        "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" -m venv .venv
    ) else if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
        "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" -m venv .venv
    ) else if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" (
        "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" -m venv .venv
    ) else (
        py -3.13 -m venv .venv 2>nul || py -3.12 -m venv .venv 2>nul || py -3.11 -m venv .venv 2>nul || python -m venv .venv
    )
)
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto fail
if not exist "..\Ilaria Gif Maker.exe" (
    if exist "%SystemRoot%\Microsoft.NET\Framework64\v4.0.30319\csc.exe" (
        echo Compiling Ilaria Gif Maker.exe launcher...
        "%SystemRoot%\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:winexe /optimize+ /win32icon:"assets\icon.ico" /out:"..\Ilaria Gif Maker.exe" /r:System.Windows.Forms.dll "Launcher.cs"
        if errorlevel 1 echo Warning: launcher compilation failed; use App\Start Ilaria Gif Maker.cmd instead.
    )
)
echo Setup complete.
pause
exit /b 0
:fail
echo Setup failed. See the error above.
pause
exit /b 1
