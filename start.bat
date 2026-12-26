@echo off
cd /d "%~dp0"

if not exist ".env" (
    echo [INFO] .env not found, copying from .env.example...
    copy /Y ".env.example" ".env" >nul
)

if exist ".venv\Scripts\python.exe" goto RUN_APP

echo [INFO] Creating Python virtual environment .venv ...
where python >nul 2>&1
if %errorlevel%==0 (
    python -m venv .venv
    goto RUN_APP
)

where py >nul 2>&1
if %errorlevel%==0 (
    py -3 -m venv .venv
    goto RUN_APP
)

echo [ERROR] Python 3.10+ not found. Please install Python and check "Add Python to PATH".
pause
exit /b 1

:RUN_APP
echo [INFO] Installing/checking dependencies (first run may take 1-2 minutes)...
".venv\Scripts\python.exe" -m pip install -r requirements.txt --disable-pip-version-check
if %errorlevel% neq 0 (
    echo [ERROR] Failed to install dependencies. Please check your network or Python version.
    pause
    exit /b 1
)

echo [INFO] Starting Hyperliquid Quant Starter...
echo [INFO] Open browser: http://127.0.0.1:8090
".venv\Scripts\python.exe" run_demo.py
echo.
echo [INFO] Process exited with code %errorlevel%.
pause
