@echo off
title Phalombe Flood Risk and Evacuation Support System
cd /d "%~dp0"

echo.
echo ==========================================
echo   PHALOMBE FLOOD RISK SUPPORT SYSTEM
echo ==========================================
echo.

if not exist "venv\Scripts\python.exe" (
    echo ERROR: Project virtual environment not found.
    pause
    exit /b 1
)

set "APP_PORT="
echo Checking for a current Phalombe backend...
for /f "delims=" %%P in ('powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0_SELECT_PHALOMBE_PORT.ps1"') do set "APP_PORT=%%P"
if "%APP_PORT%"=="" set "APP_PORT=5000"

powershell -NoProfile -Command "$h=$null; try{$h=Invoke-RestMethod 'http://127.0.0.1:%APP_PORT%/api/health' -TimeoutSec 2}catch{}; if($h -and $h.api_schema -eq 'gis-susceptibility-v2'){exit 0}; exit 1"
if errorlevel 1 (
    echo Starting Flask backend on port %APP_PORT%...
    start "Phalombe Backend" "%~dp0_RUN_PHALOMBE_BACKEND.bat" %APP_PORT%
    echo Waiting for the GIS API to become ready...
    powershell -NoProfile -Command "$port=%APP_PORT%; $ready=$false; for($i=0;$i -lt 45;$i++){try{$h=Invoke-RestMethod ('http://127.0.0.1:'+$port+'/api/health') -TimeoutSec 2; if($h.api_schema -eq 'gis-susceptibility-v2'){$ready=$true;break}}catch{}; Start-Sleep -Seconds 1}; if(-not $ready){exit 1}"
    if errorlevel 1 (
        echo ERROR: The current Flask GIS API did not start successfully.
        echo Check the Phalombe Backend window for startup errors.
        pause
        exit /b 1
    )
) else (
    echo Current Phalombe backend is already running on port %APP_PORT%.
)

echo Opening application in your default browser...
start "" "http://127.0.0.1:%APP_PORT%/"
echo.
echo PHALOMBE SYSTEM OPENED. Keep the backend window running while using the application.
echo.
pause
