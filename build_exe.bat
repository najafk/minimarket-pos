@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================================
echo   BUILD FILE .EXE WINDOWS (PYINSTALLER) - KASIR MINIMARKET
echo ============================================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo [INFO] Virtual environment belum ada. Menjalankan install_windows.bat terlebih dahulu...
    call "%~dp0install_windows.bat"
    if errorlevel 1 exit /b 1
)

echo [1/2] Memasang / memperbarui PyInstaller di .venv...
".venv\Scripts\python.exe" -m pip install --upgrade pyinstaller
if errorlevel 1 (
    echo [GAGAL] Tidak dapat memasang PyInstaller. Pastikan koneksi internet aktif saat proses build.
    pause
    exit /b 1
)
echo.

echo [2/2] Mem-build KasirMinimarket.exe ...
".venv\Scripts\pyinstaller.exe" --noconfirm --onedir --windowed --name "KasirMinimarket" --add-data "src;src" src\main.py
if errorlevel 1 (
    echo.
    echo [GAGAL] Proses build PyInstaller mengalami error.
    pause
    exit /b 1
)

if exist "README.md" (
    copy /Y "README.md" "dist\KasirMinimarket\README.md" >nul
)

echo.
echo ============================================================
echo   BUILD .EXE BERHASIL!
echo   Lokasi folder siap pindah ke PC kasir lain:
echo     %~dp0dist\KasirMinimarket\
echo.
echo   Copy seluruh folder "KasirMinimarket" ke flashdisk lalu
echo   klik ganda "KasirMinimarket.exe" di PC kasir Windows.
echo ============================================================
echo.
explorer "%~dp0dist\KasirMinimarket"
pause
endlocal
