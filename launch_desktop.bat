@echo off
setlocal enabledelayedexpansion

cd /d "%~dp0"

set "APP_VERSION=1.0.0"
if exist "VERSION" (
    set /p APP_VERSION=<VERSION
)

set "LAUNCH_MODE=dev"
set "WIZARD_FLAG="

:parse_args
if "%~1"=="" goto :args_done
if /i "%~1"=="--prod" set "LAUNCH_MODE=prod"
if /i "%~1"=="--dev" set "LAUNCH_MODE=dev"
if /i "%~1"=="--wizard" set "WIZARD_FLAG=--wizard"
if /i "%~1"=="--help" goto :show_help
if /i "%~1"=="-h" goto :show_help
shift
goto :parse_args

:show_help
echo Yum AI Companion v%APP_VERSION% Launcher
echo.
echo Usage: launch_desktop.bat [--dev ^| --prod] [--wizard]
echo.
echo   --dev      Start Python engine + Electron app from source (default)
echo   --prod     Launch packaged desktop\dist\win-unpacked\Yum.exe
echo   --wizard   Open the First-Run Setup Wizard on launch
endlocal
exit /b 0

:args_done
title Yum AI Companion v%APP_VERSION% Launcher
echo ============================================================
echo   Yum AI Companion v%APP_VERSION% (Dynamic Island)
echo ============================================================
echo.

if /i "%LAUNCH_MODE%"=="prod" (
    if exist "desktop\dist\win-unpacked\Yum.exe" (
        echo Launching packaged Yum AI Companion v%APP_VERSION%...
        start "" "desktop\dist\win-unpacked\Yum.exe" %WIZARD_FLAG%
        endlocal
        exit /b 0
    ) else (
        echo [WARN] Packaged executable not found at desktop\dist\win-unpacked\Yum.exe.
        echo        Build it first with: cd desktop ^&^& npm run build:exe
        echo        Falling back to development mode...
        echo.
    )
)

set "PYTHON_EXE="
if exist "%~dp0.venv\Scripts\python.exe" (
    set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"
) else (
    where python >nul 2>&1
    if errorlevel 1 (
        echo [ERROR] Python virtual environment .venv and system Python were not found.
        echo         Please run setup.bat first.
        pause
        endlocal
        exit /b 1
    )
    echo [WARN] .venv not found; using system Python. Run setup.bat for an isolated environment.
    set "PYTHON_EXE=python"
)

echo [1/2] Starting Python AI Engine ^& WebSocket Bridge...
start "Yum AI Engine v%APP_VERSION%" cmd /k ""%PYTHON_EXE%" yum_assistant.py"

echo [2/2] Waiting for engine bridge to initialize...
timeout /t 3 /nobreak >nul

echo Starting Dynamic Island Desktop App...
if defined WIZARD_FLAG echo        Opening First-Run Setup Wizard...
pushd desktop
if defined WIZARD_FLAG (
    call npm start -- %WIZARD_FLAG%
) else (
    call npm start
)
popd

echo.
echo Desktop application closed.
pause
endlocal
exit /b 0
