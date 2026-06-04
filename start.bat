@echo off
setlocal
title AI Workflow Visualizer

echo ============================================
echo   AI Workflow Visualizer - Traffic Light
echo ============================================
echo.

cd /d "%~dp0"

where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found. Install Python 3.8+ and check "Add to PATH".
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] Creating virtual environment .venv ...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create venv.
        pause
        exit /b 1
    )
)

echo [2/3] Installing dependencies ...
".venv\Scripts\python.exe" -m pip install -q -r backend\requirements.txt
if errorlevel 1 (
    echo [ERROR] pip install failed. Try a mirror:
    echo   .venv\Scripts\python.exe -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r backend\requirements.txt
    pause
    exit /b 1
)

echo [3/3] Starting backend on http://localhost:5000 ...
start "AI-Workflow-Backend" cmd /k "%~dp0.venv\Scripts\python.exe %~dp0backend\app.py"

echo Waiting for backend ...
powershell -NoProfile -Command "Start-Sleep -Seconds 3" >nul 2>&1

echo Opening browser ...
start "" "http://localhost:5000/"

echo.
echo ============================================
echo   Started.
echo   Open in browser:  http://localhost:5000/
echo ============================================
echo.
pause
endlocal
