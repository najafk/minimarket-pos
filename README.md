# Aplikasi Kasir (POS) & Inventaris Minimarket Desktop

Aplikasi kasir (Point of Sale) dan manajemen inventaris **100% offline** untuk operasional 1 PC Windows, dibangun dengan **Python 3.11+**, **PySide6 (Qt6)**, **SQLite3**, dan **python-escpos**.

## Fitur Utama (MVP v1.0)
- **Autentikasi & Hak Akses:** Login dengan hashing password `PBKDF2-HMAC-SHA256` (100.000 iterasi), pemisahan menu **Admin** vs **Kasir**.
- **Master Produk, Harga Grosir & Import Excel/CSV:** CRUD barang, kategori, barcode/SKU, HPP, harga jual normal, stok minimum alert, barang curah desimal (`is_curah`), tier harga grosir otomatis (`product_tiers`), serta **Import Excel (`.xlsx`) / CSV** dari aplikasi kasir lain + **Unduh Template `.xlsx`**.
- **Layar Kasir (POS) Bergaya SID Retail PRO v5:** Ribbon Toolbar ikon, display total belanja jumbo, auto-focus barcode scanner USB (HID mode), barang curah desimal (hingga 3 digit), shortcut `F1` (cari), `F2` (ubah qty), `F8` (simpan & bayar), `F9` (cetak ulang), `Esc` (batal), diskon struk, pembayaran langsung **Tunai / QRIS / Bon**, dan **Notifikasi Suara QRIS Masuk** (nada bel + suara Bahasa Indonesia 100% offline).
- **Printer Thermal 58mm / 80mm:** Mode simulasi (output ke `data/receipts/{nomor_struk}.txt`) dan mode USB langsung via `python-escpos`.
- **Inventaris & Mutasi Stok:** Restok barang masuk (otomatis update stok & HPP), stok opname, catat barang rusak, alert stok menipis, dan riwayat `stock_movements`.
- **Manajemen Bon / Piutang:** Data pelanggan, batas `limit_utang`, daftar nota belum lunas, cicilan & pelunasan atomik.
- **Laporan & Backup Database:** Ringkasan omzet, estimasi laba kotor berbasis snapshot HPP saat transaksi, kas masuk vs piutang baru, produk terlaris, dan **Backup Database 1-klik** (`backup_supermarket_YYYYMMDD_HHMM.db`).

---

## Cara Install untuk Orang Awam *(Tanpa Perlu Install Python!)*

### Pilihan A — Pakai Installer `KasirMinimarket-Setup.exe` *(Paling Mudah)*
1. Buka halaman **Releases** (atau tab **Actions → Build Windows Installer**) di repository GitHub ini.
2. Unduh file **`KasirMinimarket-Setup.exe`** (atau **`KasirMinimarket-Windows-Portable.zip`**).
3. Klik ganda `KasirMinimarket-Setup.exe` → **Next → Install → Finish**.
4. Ikon **Kasir Minimarket** langsung muncul di Desktop — **tidak perlu install Python atau buka terminal sama sekali!**
   - Lokasi default: `C:\KasirMinimarket\` (atau pilih `D:\KasirMinimarket\` saat instalasi agar database aman bila Windows di-install ulang).

### Pilihan B — Install dari Source Code *(Otomatis Install Python jika Belum Ada)*
1. Unduh ZIP repository (`Code → Download ZIP`) lalu ekstrak ke **`D:\KasirMinimarket\`**.
2. Klik ganda **`install_windows.bat`**:
   - Jika PC belum punya Python 3.11+, script akan **otomatis mengunduh & memasang Python 3.12** (via `winget` atau installer resmi `python.org`).
   - Memasang semua dependensi (`PySide6`, `python-escpos`, `pyusb`, `openpyxl`) ke `.venv`.
   - Otomatis membuat ikon shortcut **Kasir Minimarket** di Desktop.
3. Selanjutnya cukup klik ganda ikon **Kasir Minimarket** di Desktop (atau **`jalankan_kasir.bat`**).
4. *(Opsional)* Klik ganda **`build_exe.bat`** untuk mem-build `KasirMinimarket.exe` (dan `KasirMinimarket-Setup.exe` bila Inno Setup 6 terpasang).

### Cara Manual (PowerShell / CMD)

1. Buka Command Prompt / PowerShell di folder proyek `minimarket-pos`, lalu buat virtual environment dan install dependensi:
   ```powershell
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```
2. Jalankan aplikasi:
   ```powershell
   python src/main.py
   ```
   Database `data/supermarket.db` dan data contoh (produk biasa, barang curah, harga grosir, pelanggan) akan dibuat otomatis pada saat pertama kali dijalankan.

---

## Akun Demo Bawaan

| Role | Username | Password | Hak Akses |
| :--- | :--- | :--- | :--- |
| **Admin / Pemilik** | `admin` | `admin123` | Penuh (POS, Master Produk & HPP, Inventaris/Restok, Piutang/Bon, Laporan & Backup) |
| **Kasir** | `kasir1` | `kasir123` | Layar POS, lihat daftar produk (tanpa HPP), cetak struk, manajemen Piutang/Bon |

> **Catatan:** Akun kasir bawaan di seed database memakai username `kasir1` (password `kasir123`). Segera ubah/tambah akun operasional toko sebelum digunakan secara live.

---

## Mengaktifkan Mode Printer Thermal USB (`python-escpos`)

Secara default, aplikasi berjalan dalam `mode="simulate"` sehingga setiap struk disimpan ke `data/receipts/{nomor_struk}.txt` untuk memudahkan pengujian tanpa printer fisik.

### 1. Cek Vendor ID (VID) & Product ID (PID) Printer di Windows
- **Via Device Manager:**
  1. Hubungkan printer thermal USB lalu buka **Device Manager** (`Win + X` → *Device Manager*).
  2. Cari printer di bagian **USB Serial Bus controllers** / **Printers** / **USB Printing Support**.
  3. Klik kanan → **Properties** → tab **Details** → pilih properti **Hardware Ids**.
  4. Catat kode `VID_xxxx` dan `PID_xxxx` (contoh: `USB\VID_0416&PID_5011` berarti Vendor ID `0x0416` dan Product ID `0x5011`).
- **Via PowerShell:**
  ```powershell
  Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -match '^USB\\VID_' } | Select-Object FriendlyName, InstanceId
  ```
- *(Opsional jika `python-escpos` kesulitan mengakses USB langsung di Windows)*: Pasang driver **WinUSB** untuk printer thermal menggunakan tool **Zadig** agar `pyusb` dapat berkomunikasi langsung dengan perangkat USB.

### 2. Ubah Konfigurasi di `src/main.py`
Buka `src/main.py` dan ubah dictionary `PRINTER_CONFIG`:
```python
PRINTER_CONFIG = {
    "mode": "usb",
    "paper_width": 58,       # 58 untuk kertas 58mm, atau 80 untuk kertas 80mm
    "usb_vendor_id": 0x0416,  # Ganti dengan VID printer Anda
    "usb_product_id": 0x5011, # Ganti dengan PID printer Anda
    "store_info": {
        "nama": "MINIMARKET BERKAH",
        "alamat": "Jl. Raya Toko No. 1",
        "telepon": "Telp: 0812-0000-0000",
        "footer": "Terima kasih atas kunjungan Anda!",
    },
}
```

---

## Build Aplikasi Menjadi `.exe` (Windows) dengan PyInstaller

1. Pasang PyInstaller di virtual environment Windows:
   ```powershell
   pip install pyinstaller
   ```
2. Jalankan perintah build berikut dari folder root `minimarket-pos`:
   ```powershell
   pyinstaller --noconfirm --onedir --windowed --name "KasirMinimarket" --add-data "src;src" src/main.py
   ```
3. Hasil executable siap pakai berada di folder:
   ```text
   dist/KasirMinimarket/KasirMinimarket.exe
   ```
4. Saat `KasirMinimarket.exe` dijalankan, folder `data/` (`supermarket.db` dan `receipts/`) akan dibuat otomatis di samping file `.exe` agar mudah di-backup ke flashdisk.

---

## Pengujian CLI (Tanpa UI / Lingkungan Python Murni)

Seluruh fondasi database, logika grosir & curah, transaksi atomik, pelunasan bon, laporan, format struk thermal, dan backup SQLite dapat diuji di terminal tanpa PySide6:
```bash
python -m unittest discover -s tests -v
python test_phase2.py
python test_phase5.py
python test_phase6.py
```
