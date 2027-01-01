@echo off
setlocal enabledelayedexpansion

cd /d "%~dp0"

set "APP_VERSION=1.0.0"
if exist "VERSION" (
    set /p APP_VERSION=<VERSION
)

set "NON_INTERACTIVE=0"
set "WITH_TTS=0"
set "NO_LAUNCH=0"

:parse_args
if "%~1"=="" goto :args_done
if /i "%~1"=="--non-interactive" set "NON_INTERACTIVE=1"
if /i "%~1"=="--with-tts" set "WITH_TTS=1"
if /i "%~1"=="--no-launch" set "NO_LAUNCH=1"
if /i "%~1"=="--help" goto :show_help
if /i "%~1"=="-h" goto :show_help
shift
goto :parse_args

:show_help
echo Usage: setup.bat [--non-interactive] [--with-tts] [--no-launch]
echo.
echo   --non-interactive  Run without interactive prompts
echo   --with-tts         Automatically download Kokoro local TTS models (~354 MB)
echo   --no-launch        Do not prompt to launch Yum after setup completes
endlocal
exit /b 0

:args_done
title Yum AI Companion v%APP_VERSION% - First-Time Setup
echo ============================================================
echo   Yum AI Companion v%APP_VERSION% -- First-Time Setup
echo ============================================================
echo.

REM ------------------------------------------------------------
REM [1/7] Check Python 3.10+
REM ------------------------------------------------------------
echo [1/7] Checking Python 3.10+...
where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python was not found on your PATH.
    echo         Please install Python 3.10 or newer from:
    echo         https://www.python.org/downloads/
    echo         Make sure to check "Add Python to PATH" during installation.
    goto :fail
)

python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if errorlevel 1 (
    for /f "delims=" %%v in ('python --version 2^>^&1') do set "PY_VER=%%v"
    echo [ERROR] Python 3.10+ is required, but found: !PY_VER!
    echo         Please download a newer Python release from:
    echo         https://www.python.org/downloads/
    goto :fail
)
for /f "delims=" %%v in ('python --version 2^>^&1') do echo        [OK] Found %%v

REM ------------------------------------------------------------
REM [2/7] Check Node.js 18+ (required when packaged Yum.exe is absent)
REM ------------------------------------------------------------
echo [2/7] Checking desktop runtime...
set "HAS_NPM=0"
where npm >nul 2>&1
if not errorlevel 1 set "HAS_NPM=1"

if exist "desktop\dist\win-unpacked\Yum.exe" (
    echo        [OK] Packaged desktop binary detected: desktop\dist\win-unpacked\Yum.exe
    goto :step3
)

where node >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Node.js 18+ is required to run the Desktop App from source.
    echo         Please install Node.js LTS from:
    echo         https://nodejs.org/
    goto :fail
)

node -e "process.exit(parseInt(process.versions.node.split('.')[0], 10) >= 18 ? 0 : 1)" >nul 2>&1
if errorlevel 1 (
    for /f "delims=" %%v in ('node --version 2^>^&1') do set "NODE_VER=%%v"
    echo [ERROR] Node.js 18+ is required, but found: !NODE_VER!
    echo         Please upgrade Node.js from:
    echo         https://nodejs.org/
    goto :fail
)
for /f "delims=" %%v in ('node --version 2^>^&1') do echo        [OK] Found Node.js %%v

:step3
REM ------------------------------------------------------------
REM [3/7] Create Python virtual environment (.venv)
REM ------------------------------------------------------------
echo [3/7] Setting up Python virtual environment (.venv)...
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create .venv virtual environment.
        goto :fail
    )
    echo        [OK] Created .venv
) else (
    echo        [OK] Existing .venv found.
)

set "VENV_PYTHON=%~dp0.venv\Scripts\python.exe"

REM ------------------------------------------------------------
REM [4/7] Upgrade pip and install Python requirements
REM ------------------------------------------------------------
echo [4/7] Upgrading pip and installing Python dependencies...
"%VENV_PYTHON%" -m pip install --upgrade pip
if errorlevel 1 (
    echo [ERROR] Failed to upgrade pip in .venv.
    goto :fail
)

"%VENV_PYTHON%" -m pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Failed to install Python packages from requirements.txt.
    echo         Check your internet connection and try running setup.bat again.
    goto :fail
)
echo        [OK] Python dependencies installed.

REM ------------------------------------------------------------
REM [5/7] Install Playwright Chromium browser
REM ------------------------------------------------------------
echo [5/7] Installing Playwright Chromium browser...
"%VENV_PYTHON%" -m playwright install chromium
if errorlevel 1 (
    echo [ERROR] Failed to install Playwright Chromium.
    echo         You can retry later with: .venv\Scripts\python.exe -m playwright install chromium
    goto :fail
)
echo        [OK] Playwright Chromium ready.

REM ------------------------------------------------------------
REM [6/7] Install Desktop App (Electron) dependencies
REM ------------------------------------------------------------
echo [6/7] Checking Desktop App dependencies...
if exist "desktop\node_modules" (
    echo        [OK] desktop\node_modules already installed.
    goto :step7
)

if "%HAS_NPM%"=="1" (
    echo        Running npm install in desktop\...
    pushd desktop
    call npm install
    set "NPM_ERR=!errorlevel!"
    popd
    if not "!NPM_ERR!"=="0" (
        echo [ERROR] npm install failed in desktop\.
        goto :fail
    )
    echo        [OK] Desktop dependencies installed.
) else (
    echo        [WARN] npm not found; skipping desktop\node_modules install.
)

:step7
REM ------------------------------------------------------------
REM [7/7] Initialize .env configuration (never overwrite existing)
REM ------------------------------------------------------------
echo [7/7] Checking configuration file (.env)...
if exist ".env" (
    echo        [OK] Existing .env preserved - not overwritten.
    goto :step_tts
)

if exist ".env.example" (
    copy ".env.example" ".env" >nul
    if errorlevel 1 (
        echo [ERROR] Failed to copy .env.example to .env.
        goto :fail
    )
    echo        [OK] Created .env from .env.example.
) else (
    echo        [WARN] .env.example not found; Setup Wizard will create .env on first run.
)

:step_tts
REM ------------------------------------------------------------
REM Optional: Download Kokoro local TTS models (~354 MB)
REM ------------------------------------------------------------
echo.
set "DO_TTS=0"
if "%WITH_TTS%"=="1" set "DO_TTS=1"
if "%DO_TTS%"=="0" if "%NON_INTERACTIVE%"=="0" (
    set /p "TTS_CHOICE=Download Kokoro local offline TTS models (~354 MB)? [y/N]: "
    if /i "!TTS_CHOICE!"=="y" set "DO_TTS=1"
    if /i "!TTS_CHOICE!"=="yes" set "DO_TTS=1"
)

if "!DO_TTS!"=="1" (
    echo Downloading Kokoro local TTS models...
    "%VENV_PYTHON%" scripts\setup_models.py
    if errorlevel 1 (
        echo [WARN] Kokoro model download failed. You can retry later via:
        echo        .venv\Scripts\python.exe scripts\setup_models.py
        echo        or inside the Setup Wizard.
    ) else (
        echo [OK] Kokoro TTS models downloaded.
    )
) else (
    echo [INFO] Skipped Kokoro TTS download. You can download it later in the Setup Wizard.
)

echo.
echo ============================================================
echo   Setup complete! Yum AI Companion v%APP_VERSION% is ready.
echo ============================================================
echo.

if "%NON_INTERACTIVE%"=="0" if "%NO_LAUNCH%"=="0" (
    set /p "LAUNCH_CHOICE=Launch Yum AI Companion now? Opens Setup Wizard on first run [Y/n]: "
    if /i not "!LAUNCH_CHOICE!"=="n" if /i not "!LAUNCH_CHOICE!"=="no" (
        call "%~dp0launch_desktop.bat"
    )
)

endlocal
exit /b 0

:fail
echo.
echo ============================================================
echo   Setup did not complete. Please resolve the error above
echo   and run setup.bat again.
echo ============================================================
if "%NON_INTERACTIVE%"=="0" pause
endlocal
exit /b 1
