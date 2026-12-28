# Aplikasi Kasir (POS) & Inventaris Minimarket Desktop

Aplikasi kasir (Point of Sale) dan manajemen inventaris **100% offline** untuk operasional 1 PC Windows, dibangun dengan **Python 3.11+**, **PySide6 (Qt6)**, **SQLite3**, dan **python-escpos**.

## Fitur Utama (MVP v1.0)
- **Autentikasi & Hak Akses:** Login dengan hashing password `PBKDF2-HMAC-SHA256` (100.000 iterasi), pemisahan menu **Admin** vs **Kasir**.
- **Master Produk, Harga Grosir & Import Excel/CSV/PDF:** CRUD barang, kategori, barcode/SKU, HPP, harga jual normal, stok minimum alert, barang curah desimal (`is_curah`), tier harga grosir otomatis (`product_tiers`), serta **Import Excel (`.xlsx`), CSV (`.csv`), dan PDF (`.pdf`)** dari aplikasi kasir lain + **Unduh Template `.xlsx`** & **Simpan Pratinjau ke `.xlsx`**.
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
4. Ikon **Kasir Minimarket** langsung muncul di Desktop — **tidak perlu install Python atau hak Administrator!**
   - Lokasi default: `%LOCALAPPDATA%\KasirMinimarket\` (bebas masalah izin tulis Windows 10/11). Anda juga bisa memilih `D:\KasirMinimarket\` saat instalasi.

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

---

## Instalasi Baru (100% Kosong & Pengaturan Awal)

Saat aplikasi dibuka untuk pertama kalinya:
1. Database `data/supermarket.db` dibuat dalam keadaan **100% kosong** (belum ada barang, kategori, pelanggan, atau transaksi contoh).
2. Muncul form **Pengaturan Awal** untuk mengisi **Nama Toko, Alamat, Telepon** dan membuat **Akun Admin Pertama** Anda sendiri.
3. Setelah masuk sebagai Admin, Anda bisa langsung:
   - Menambahkan barang manual atau **Import Excel (`.xlsx`) / CSV** di menu **Master Barang**.
   - Menambahkan akun **Kasir**, mengubah profil toko, dan mengatur **Printer Thermal USB** langsung dari menu **Pengaturan** di dalam aplikasi (tanpa perlu mengedit kode).

---

## Mengaktifkan Printer Thermal & Laci Kasir (Cash Drawer RJ11)

Secara default, aplikasi berjalan dalam mode **Simulasi** (menyimpan teks struk & log buka laci ke `data/receipts/`).

### 1. Cara Paling Mudah: Mode Printer Windows + Laci Kasir RJ11 *(Disarankan)*
1. Pasang driver printer thermal Windows (Xprinter, Panda, Eppos, VSC, Epson, Iware, dll.) dan colokkan kabel **RJ11 laci kasir** ke port di belakang printer thermal.
2. Login sebagai **Admin**, lalu buka **Pengaturan → 2. Printer Thermal & Laci Kasir**.
3. Pada **Mode Koneksi**, pilih **Printer Windows — Pilih Nama Printer**, klik **Muat Printer Windows**, lalu pilih printer thermal Anda (tidak perlu mencari VID/PID maupun memasang Zadig).
4. Pada **Aksi Saat Transaksi**, cukup pilih **Print Struk + Buka Laci Kasir (Jika Printer & Laci Terhubung RJ11)** — 1 pengaturan otomatis mencetak struk sekaligus membuka laci kasir.
5. Pilih **Pin Laci RJ11** (standar **Pin 2**; gunakan **Pin 5** jika merek laci Anda memakai pin 5), lalu klik **Simpan Pengaturan** dan uji lewat **Tes Print + Buka Laci** atau **Tes Buka Laci Saja**.
6. Di layar **Kasir (POS)**, kasir juga bisa membuka laci kasir secara manual kapan saja dengan menekan **`[F10] Buka Laci`**.

### 2. Alternatif: Mode USB Langsung (`python-escpos` via VID / PID)
- Jika ingin menggunakan mode USB langsung, buka **Device Manager** (`Win + X` → *Device Manager*) → klik kanan printer → **Properties → Details → Hardware Ids** untuk melihat `VID_xxxx` dan `PID_xxxx` (misal `0x0416` dan `0x5011`), lalu masukkan pada menu **Pengaturan → 2. Printer Thermal & Laci Kasir** (pasang driver WinUSB via Zadig bila diperlukan).

---

## Build Aplikasi Menjadi `.exe` (Windows) dengan PyInstaller

1. Pasang PyInstaller di virtual environment Windows:
   ```powershell
   pip install pyinstaller
   ```
2. Jalankan perintah build berikut dari folder root `minimarket-pos`:
   ```powershell
   pyinstaller --noconfirm --onedir --windowed --name "KasirMinimarket" --add-data "src;src" --collect-all openpyxl --collect-all escpos --collect-all usb src/main.py
   ```
3. Hasil executable siap pakai berada di folder:
   ```text
   dist/KasirMinimarket/KasirMinimarket.exe
   ```
4. Saat `KasirMinimarket.exe` dijalankan, folder `data/` (`supermarket.db`, `config.json`, `receipts/`, dan `sounds/`) akan dibuat otomatis di samping file `.exe` (atau otomatis beralih ke `%LOCALAPPDATA%\KasirMinimarket\data\` jika folder program bersifat read-only).

---

## Pengujian Otomatis

Seluruh fondasi database, logika grosir & curah, transaksi atomik, pelunasan bon, laporan, format struk thermal, import Excel/CSV, suara QRIS, serta simulasi fresh install kosong dapat diuji dengan perintah berikut:
```bash
python -m unittest discover -s tests -v
python test_phase2.py
python test_phase5.py
python test_phase6.py
QT_QPA_PLATFORM=offscreen python test_empty_install.py
```
