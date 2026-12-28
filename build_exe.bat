@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================================
echo   BUILD .EXE ^& INSTALLER WINDOWS - KASIR MINIMARKET
echo ============================================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo [INFO] Virtual environment belum ada. Menjalankan install_windows.bat terlebih dahulu...
    call "%~dp0install_windows.bat"
    if errorlevel 1 exit /b 1
)

echo [1/3] Memasang / memperbarui PyInstaller di .venv...
".venv\Scripts\python.exe" -m pip install --upgrade pyinstaller
if errorlevel 1 (
    echo [GAGAL] Tidak dapat memasang PyInstaller. Pastikan koneksi internet aktif saat proses build.
    pause
    exit /b 1
)
echo.

echo [2/3] Mem-build KasirMinimarket.exe ^(termasuk PySide6, python-escpos, pyusb, openpyxl, pdfplumber^)...
".venv\Scripts\pyinstaller.exe" --noconfirm --onedir --windowed --name "KasirMinimarket" --add-data "src;src" --collect-all openpyxl --collect-all pdfplumber --collect-all pdfminer --collect-all escpos --collect-all usb src\main.py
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
echo [3/3] Mengecek Inno Setup 6 untuk membuat KasirMinimarket-Setup.exe...
set "ISCC_EXE="
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC_EXE=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC_EXE=%ProgramFiles%\Inno Setup 6\ISCC.exe"

if defined ISCC_EXE (
    "%ISCC_EXE%" "installer\KasirMinimarket.iss"
    if errorlevel 1 (
        echo [PERINGATAN] Build Setup.exe gagal, namun versi portable di dist\KasirMinimarket\ tetap siap dipakai.
    ) else (
        echo [OK] Installer Windows siap: dist\installer\KasirMinimarket-Setup.exe
    )
) else (
    echo [INFO] Inno Setup 6 tidak terpasang di PC ini ^(opsional^).
    echo        Versi portable siap pakai tetap tersedia di: dist\KasirMinimarket\
)

echo.
echo ============================================================
echo   BUILD SELESAI!
echo   - Portable ^(tanpa Python^): %~dp0dist\KasirMinimarket\
echo   - Setup.exe ^(jika Inno Setup ada^): %~dp0dist\installer\
echo ============================================================
echo.
explorer "%~dp0dist"
pause
endlocal
