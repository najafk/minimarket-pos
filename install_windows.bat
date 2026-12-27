@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================================
echo   INSTALASI APLIKASI KASIR ^& INVENTARIS MINIMARKET (WINDOWS)
echo ============================================================
echo.

set "PYTHON_CMD="
where python >nul 2>nul
if %errorlevel%==0 (
    set "PYTHON_CMD=python"
) else (
    where py >nul 2>nul
    if %errorlevel%==0 (
        set "PYTHON_CMD=py -3"
    )
)

if "%PYTHON_CMD%"=="" (
    echo [GAGAL] Python belum terpasang atau belum masuk ke PATH Windows.
    echo.
    echo Langkah perbaikan:
    echo   1. Download Python 3.11 atau 3.12 dari https://www.python.org/downloads/windows/
    echo   2. Saat instalasi, WAJIB centang "Add Python to PATH".
    echo   3. Setelah selesai, klik ganda install_windows.bat lagi.
    echo.
    pause
    exit /b 1
)

echo [1/3] Python ditemukan: %PYTHON_CMD%
%PYTHON_CMD% --version
echo.

if not exist ".venv\Scripts\python.exe" (
    echo [2/3] Membuat virtual environment ^(.venv^)...
    %PYTHON_CMD% -m venv .venv
    if errorlevel 1 (
        echo [GAGAL] Tidak dapat membuat virtual environment .venv.
        pause
        exit /b 1
    )
) else (
    echo [2/3] Virtual environment .venv sudah tersedia.
)
echo.

echo [3/3] Memasang dependensi ^(PySide6, python-escpos, pyusb, openpyxl^)...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo [GAGAL] Pemasangan dependensi gagal. Pastikan PC terhubung internet saat instalasi awal.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo   INSTALASI SELESAI!
echo   - Klik ganda "jalankan_kasir.bat" untuk membuka aplikasi.
echo   - Klik ganda "build_exe.bat" jika ingin membuat file .exe.
echo ============================================================
echo.
pause
endlocal
