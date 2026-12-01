@echo off
cd /d "%~dp0"
set "PHALOMBE_PORT=%~1"
if "%PHALOMBE_PORT%"=="" set "PHALOMBE_PORT=5000"
"%~dp0venv\Scripts\python.exe" "%~dp0app.py"
if errorlevel 1 (
    echo Flask exited with an error. Check the message above.
    pause
)
