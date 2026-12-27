@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [INFO] Virtual environment belum ditemukan.
    echo Silakan klik ganda "install_windows.bat" terlebih dahulu untuk instalasi awal.
    echo.
    pause
    exit /b 1
)

if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" "src\main.py"
) else (
    ".venv\Scripts\python.exe" "src\main.py"
    if errorlevel 1 (
        echo.
        echo [ERROR] Aplikasi berhenti dengan kode error %errorlevel%.
        pause
    )
)
endlocal
