@echo off
setlocal EnableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================================
echo   INSTALASI OTOMATIS KASIR ^& INVENTARIS MINIMARKET (WINDOWS)
echo ============================================================
echo.

set "PYTHON_EXE="
set "PYTHON_ARGS="

call :FIND_PYTHON
if defined PYTHON_EXE goto :PYTHON_READY

echo [INFO] Python 3.11+ belum ditemukan di PC ini.
echo [INFO] Memulai pemasangan otomatis Python 3.12 untuk pengguna ini...
echo        ^(Membutuhkan koneksi internet, mohon tunggu 1-3 menit^)
echo.

REM 1) Coba pasang otomatis lewat winget (bawaan Windows 10/11)
where winget >nul 2>nul
if %errorlevel%==0 (
    echo [STEP] Memasang Python 3.12 melalui winget...
    winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements --silent
    call :FIND_PYTHON
    if defined PYTHON_EXE goto :PYTHON_READY
)

REM 2) Fallback: Download installer resmi Python 3.12 dari python.org
echo [STEP] Mengunduh installer resmi Python 3.12.8 ^(64-bit^) dari python.org...
set "PY_INSTALLER=%TEMP%\python-3.12.8-amd64.exe"
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
    "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/3.12.8/python-3.12.8-amd64.exe' -OutFile '%PY_INSTALLER%'"
if errorlevel 1 (
    echo.
    echo [GAGAL] Tidak dapat mengunduh installer Python.
    echo Periksa koneksi internet Anda atau download manual dari https://www.python.org/downloads/windows/
    pause
    exit /b 1
)

echo [STEP] Memasang Python 3.12.8 secara otomatis...
"%PY_INSTALLER%" /passive InstallAllUsers=0 PrependPath=1 Include_pip=1 Include_test=0
if errorlevel 1 (
    echo [GAGAL] Instalasi Python dibatalkan atau gagal.
    pause
    exit /b 1
)
del /f /q "%PY_INSTALLER%" >nul 2>nul

call :FIND_PYTHON
if not defined PYTHON_EXE (
    echo.
    echo [PERHATIAN] Python sudah terpasang namun belum terbaca di sesi ini.
    echo Tutup jendela ini lalu klik ganda "install_windows.bat" sekali lagi.
    pause
    exit /b 1
)

:PYTHON_READY
echo [1/4] Python 3.11+ siap digunakan: "%PYTHON_EXE%" %PYTHON_ARGS%
"%PYTHON_EXE%" %PYTHON_ARGS% --version
echo.

if not exist ".venv\Scripts\python.exe" (
    echo [2/4] Membuat virtual environment ^(.venv^)...
    "%PYTHON_EXE%" %PYTHON_ARGS% -m venv .venv
    if errorlevel 1 (
        echo [GAGAL] Tidak dapat membuat virtual environment .venv.
        pause
        exit /b 1
    )
) else (
    echo [2/4] Virtual environment .venv sudah tersedia.
)
echo.

echo [3/4] Memasang dependensi aplikasi ^(PySide6, python-escpos, pyusb, openpyxl^)...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo [GAGAL] Pemasangan dependensi gagal. Pastikan PC terhubung ke internet.
    pause
    exit /b 1
)
echo.

echo [4/4] Membuat ikon shortcut "Kasir Minimarket" di Desktop...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
    "$ws = New-Object -ComObject WScript.Shell; " ^
    "$lnk = $ws.CreateShortcut([Environment]::GetFolderPath('Desktop') + '\Kasir Minimarket.lnk'); " ^
    "$lnk.TargetPath = '%~dp0.venv\Scripts\pythonw.exe'; " ^
    "$lnk.Arguments = '\"%~dp0src\main.py\"'; " ^
    "$lnk.WorkingDirectory = '%~dp0'; " ^
    "$lnk.Description = 'Aplikasi Kasir & Inventaris Minimarket (Offline)'; " ^
    "$lnk.Save()"

echo.
echo ============================================================
echo   INSTALASI SELESAI ^& SIAP DIPAKAI!
echo   - Ikon "Kasir Minimarket" sudah dibuat di Desktop Anda.
echo   - Login Admin: admin / admin123  ^|  Kasir: kasir1 / kasir123
echo ============================================================
echo.
set /p "RUN_NOW=Buka Aplikasi Kasir sekarang? (Y/N): "
if /i "%RUN_NOW%"=="Y" (
    start "" ".venv\Scripts\pythonw.exe" "src\main.py"
)
exit /b 0

:FIND_PYTHON
REM Uji python di PATH (menghindari alias palsu Microsoft Store WindowsApps)
python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul
if %errorlevel%==0 (
    for /f "delims=" %%I in ('python -c "import sys; print(sys.executable)"') do set "PYTHON_EXE=%%I"
    set "PYTHON_ARGS="
    exit /b 0
)

REM Uji py launcher
py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul
if %errorlevel%==0 (
    for /f "delims=" %%I in ('py -3 -c "import sys; print(sys.executable)"') do set "PYTHON_EXE=%%I"
    set "PYTHON_ARGS="
    exit /b 0
)

REM Cek lokasi instalasi standar Python 3.12 / 3.11 (user & system)
for %%P in (
    "%LocalAppData%\Programs\Python\Python312\python.exe"
    "%LocalAppData%\Programs\Python\Python311\python.exe"
    "%ProgramFiles%\Python312\python.exe"
    "%ProgramFiles%\Python311\python.exe"
) do (
    if exist %%~P (
        %%~P -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul
        if !errorlevel!==0 (
            set "PYTHON_EXE=%%~P"
            set "PYTHON_ARGS="
            exit /b 0
        )
    )
)
exit /b 1
