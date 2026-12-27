# Product Requirements Document (PRD) — Aplikasi Kasir & Inventaris Minimarket

**Versi Dokumen:** MVP v1.0  
**Platform Target:** Desktop Windows (Offline)  
**Tech Stack:** Python, PySide6, SQLite3, python-escpos  
**Tanggal:** 25 Desember 2026  

---

## 1. Ringkasan Proyek

| Aspek | Keterangan |
| :--- | :--- |
| **Nama Proyek** | Aplikasi Kasir (POS) & Inventaris Minimarket Desktop |
| **Target Platform** | Desktop Windows (1 PC operasional, 100% offline) |
| **Perangkat Keras** | Barcode Scanner USB (HID mode) & Printer Thermal 58mm/80mm |
| **Tujuan Utama** | Mempercepat transaksi kasir, mengontrol stok (termasuk barang curah & harga grosir), mengelola piutang/bon pelanggan, serta menyajikan laporan laba kotor harian otomatis. |
| **Pengguna** | 1) **Admin / Pemilik** (akses penuh termasuk HPP, restok, laporan, user, bon)<br>2) **Kasir** (layar POS, pencarian produk, cetak struk, pencatatan transaksi tunai/QRIS/bon) |

## 2. Ruang Lingkup Fitur (MVP - Versi 1)

| Modul | Deskripsi Fitur Utama | Prioritas |
| :--- | :--- | :--- |
| Autentikasi & Akses | Login username/password dengan enkripsi hash, pemisahan hak akses admin vs kasir. | Wajib |
| Master Produk | CRUD barang, kategori, barcode/SKU, HPP (harga beli), harga jual normal, stok desimal, stok minimum, satuan (`pcs`/`kg`/`liter`/`dus`), dan penanda barang curah (`is_curah`). | Wajib |
| Harga Grosir / Bertingkat | Satu produk dapat memiliki beberapa tingkatan harga berdasarkan qty minimal beli (contoh: 1 pcs = Rp3.000, ≥10 pcs = Rp2.700, ≥24 pcs = Rp2.500). | Wajib |
| Barang Curah / Timbangan | Mendukung input qty desimal (contoh: 0.5 kg, 1.25 kg, 0.25 liter) dengan kalkulasi subtotal otomatis. | Wajib |
| Kasir (POS) | Scan barcode auto-focus, pencarian barang cepat, shortcut keyboard (`F1` cari, `F2` qty, `F8` bayar, `Esc` batal), diskon, kalkulasi kembalian, bayar Tunai / QRIS / Bon. | Wajib |
| Cetak Struk Thermal | Cetak langsung ke printer thermal 58mm/80mm tanpa dialog Print Preview Windows, plus opsi cetak ulang struk terakhir. | Wajib |
| Manajemen Bon / Piutang | Data pelanggan, batas maksimal utang (`limit_utang`), transaksi bon penuh/sebagian, cicilan/pelunasan bon, riwayat utang per pelanggan. | Wajib |
| Inventaris & Restok | Input barang masuk dari supplier (otomatis menambah stok & update HPP), stok opname, catat barang rusak, alert stok menipis. | Wajib |
| Laporan | Ringkasan harian & rentang tanggal: total omzet, estimasi laba kotor (snapshot HPP), kas masuk vs piutang baru, produk terlaris. | Wajib |
| Backup Database | Tombol 1-klik untuk menyalin file SQLite (`.db`) ke folder backup / flashdisk. | Penting |

## 3. Di Luar Scope Versi 1 (Ditunda)

- Sinkronisasi cloud / multi-cabang secara real-time (fokus 1 PC Windows offline).
- Integrasi API payment gateway QRIS otomatis (konfirmasi QRIS dilakukan manual oleh kasir).
- Sistem poin member / loyalitas pelanggan dan akuntansi buku besar penuh.

## 4. Kebutuhan Non-Fungsional

- **Performa:** Respon scan barcode hingga barang masuk ke tabel keranjang kurang dari 200 ms.
- **Reliabilitas:** Beroperasi 100% offline tanpa ketergantungan koneksi internet.
- **Usability:** Antarmuka kasir dirancang *keyboard-first* untuk meminimalkan penggunaan mouse saat antrean padat.

---

## 5. Alur Kerja Pengguna (User Flow)

### 5.1 Alur Transaksi Kasir (POS)

1. Kursor berada otomatis (*auto-focus*) di kolom Scan Barcode / Cari Produk.
2. Kasir men-scan barang: jika barang biasa, qty otomatis `+1`; jika barang curah (`is_curah = 1`), muncul input cepat qty desimal lalu tekan `Enter`.
3. Sistem mengecek tabel `product_tiers` setiap kali qty berubah. Jika qty memenuhi syarat grosir, harga satuan berubah otomatis.
4. Kasir menekan `F8` (Bayar) lalu memilih metode: **Tunai** (hitung kembalian), **QRIS** (konfirmasi manual), atau **Bon** (pilih pelanggan, cek `limit_utang`, input DP jika sebagian).
5. Sistem menyimpan transaksi, memotong stok, mencatat `stock_movements` dalam satu transaksi atomik, dan mencetak struk thermal.

### 5.2 Alur Restok Barang Masuk & Pelunasan Bon

- **Restok Barang Masuk:** Admin membuka menu Inventaris & Restok → scan barcode / pilih barang → input jumlah masuk (`qty`) dan harga beli terbaru (opsional) → Simpan → stok bertambah, HPP terbarui, dan tercatat di `stock_movements`.
- **Pelunasan Bon / Piutang:** Admin/Kasir membuka menu Piutang / Bon → pilih pelanggan → sistem menampilkan nota belum lunas & `total_utang` → input nominal pembayaran → simpan ke `debt_payments` → `sisa_utang` nota dan `total_utang` pelanggan berkurang otomatis.

---

## 6. Alur Eksekusi Bertahap

| Fase | Fokus Pekerjaan | Output / Kriteria Selesai |
| :--- | :--- | :--- |
| Fase 0 | Setup Workspace & Dokumen | Folder `minimarket-pos` berisi `docs/PRD.md` & `docs/TDD.md` sebagai acuan tunggal AI agent. |
| Fase 1 | Database & Seeding | `requirements.txt`, `src/database.py` lengkap dengan seluruh 9 tabel SQLite & data dummy (curah + grosir). |
| Fase 2 | Repository & Business Logic | `pricing_service.py` (logika grosir & desimal), repo di `src/models/`, uji atomik via CLI test. |
| Fase 3 | UI Login, Navigasi & Master Data | `login_window.py`, `main_window.py`, `products_view.py` (CRUD + tiers), `stock_view.py`. |
| Fase 4 | Layar Kasir (POS) | `pos_view.py`: auto-focus barcode, dialog qty curah, shortcut `F1`/`F8`/`Esc`, bayar Tunai/QRIS/Bon. |
| Fase 5 | Printer, Bon, Laporan & Build EXE | `printer_service.py` (escpos 58/80mm + mode simulasi), `debt_view.py`, `reports_view.py`, backup DB, build PyInstaller. |
