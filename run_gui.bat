@echo off
setlocal

REM PassKey GUI Launcher for Windows
REM Bootstraps virtual environment and launches the GUI application

echo ================================================
echo PassKey GUI Launcher
echo ================================================
echo.

REM Get the directory where this batch file is located
set "PROJECT_DIR=%~dp0"
cd /d "%PROJECT_DIR%"

echo Project directory: %PROJECT_DIR%
echo.

REM Check if Python is available
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found in PATH.
    echo Please install Python 3.11 or newer from https://www.python.org/
    pause
    exit /b 1
)

echo Python found: 
python --version
echo.

REM Check if virtual environment exists
if not exist ".venv\" (
    echo Creating virtual environment...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
        pause
        exit /b 1
    )
    echo Virtual environment created.
    echo.
)

REM Activate virtual environment
echo Activating virtual environment...
call .venv\Scripts\activate.bat
if errorlevel 1 (
    echo [ERROR] Failed to activate virtual environment.
    pause
    exit /b 1
)

echo.

REM Install/update dependencies
echo Checking dependencies...
python -m pip install --quiet --upgrade pip
python -m pip install --quiet -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Failed to install dependencies.
    pause
    exit /b 1
)

echo Dependencies installed.
echo.

REM Launch GUI application
echo Launching PassKey GUI...
echo Close this window to stop the application.
echo.

python main_gui.py

REM Capture exit code
set EXIT_CODE=%errorlevel%

if %EXIT_CODE% neq 0 (
    echo.
    echo ================================================
    echo [ERROR] Application exited with code: %EXIT_CODE%
    echo Check logs in: %PROJECT_DIR%logs\app.log
    pause
)

endlocal
exit /b %EXIT_CODE%
