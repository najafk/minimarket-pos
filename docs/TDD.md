# Technical Design Document (TDD) — Aplikasi Kasir & Inventaris Minimarket

**Versi Dokumen:** MVP v1.0  
**Platform Target:** Desktop Windows (Offline)  
**Pengembangan Awal (Fase 1–2):** Python 3 murni (lintas platform / Android)  
**Tanggal:** 25 Desember 2026  

---

## 1. Tech Stack

| Komponen | Teknologi / Library | Alasan Pemilihan |
| :--- | :--- | :--- |
| Bahasa & UI | Python 3.11+ & PySide6 (Qt6) | Rapi untuk tabel transaksi besar, responsif, dan kuat untuk shortcut keyboard kasir. |
| Database | SQLite3 (`data/supermarket.db`) | Cepat untuk 1 PC lokal, nol konfigurasi server, mudah di-backup. |
| Barcode Scanner | USB HID Keyboard Mode | Menangani event `returnPressed` pada input auto-focus tanpa driver khusus. |
| Printer Thermal | `python-escpos` | Cetak struk 58mm/80mm instan tanpa popup Print Preview Windows. |
| Keamanan Password | `hashlib` (PBKDF2-HMAC-SHA256) | Standar library bawaan Python (bebas kompilasi native pada Fase 1; kompatibel penuh di Android & Windows). |
| Packaging | PyInstaller | Membungkus aplikasi menjadi file executable (`.exe`) siap pakai di Windows. |

> **Catatan Fase 1:** `PySide6`, `python-escpos`, dan `bcrypt` tidak dipasang atau diimpor selama pengembangan & pengujian awal di lingkungan Android/Python murni.

---

## 2. Arsitektur Folder Proyek

```text
minimarket-pos/
├── data/
│   └── supermarket.db          # Database SQLite (dibuat otomatis)
├── docs/
│   ├── PRD.md                  # Kebutuhan produk & alur pengguna
│   └── TDD.md                  # Desain teknis & skema database
├── src/
│   ├── __init__.py
│   ├── database.py             # Koneksi SQLite, hashing PBKDF2, init_db, seed_data
│   ├── models/                 # Repository / akses data (Fase 2)
│   ├── services/               # Logika bisnis: pricing, transaksi, printer (Fase 2–5)
│   └── ui/                     # Antarmuka PySide6 desktop Windows (Fase 3–5)
├── tests/
│   └── test_database.py        # Pengujian unit Fase 1
└── requirements.txt            # Dependensi khusus fase desktop Windows
```

---

## 3. Keamanan Password (PBKDF2-HMAC-SHA256)

Diimplementasikan di `src/database.py` menggunakan library bawaan Python (`hashlib`, `hmac`, `os`):

- Algoritma: `PBKDF2-HMAC-SHA256`
- Iterasi: `100.000`
- Salt: `16` byte acak kriptografis (`os.urandom(16)`)
- Format tersimpan: `pbkdf2_sha256$<iterasi>$<salt_hex>$<hash_hex>`
- Verifikasi menggunakan perbandingan waktu-konstan `hmac.compare_digest` untuk mencegah timing attack.

---

## 4. Konfigurasi Koneksi SQLite

- Path default: `data/supermarket.db` relatif terhadap root proyek (`minimarket-pos/`). Folder induk dibuat otomatis jika belum ada.
- `row_factory = sqlite3.Row` agar hasil query dapat diakses berdasarkan nama kolom maupun indeks.
- `PRAGMA foreign_keys = ON;` dijalankan pada setiap koneksi baru karena sifatnya per-koneksi di SQLite.
- Mode jurnal tetap menggunakan default SQLite (tanpa mengaktifkan WAL) demi kompatibilitas maksimal antara storage Android/Termux dan PC Windows tunggal.

---

## 5. Skema Database SQLite (Final — 9 Tabel)

```sql
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nama TEXT NOT NULL,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('admin', 'kasir')),
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nama_kategori TEXT UNIQUE NOT NULL
);

CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    barcode TEXT UNIQUE,
    nama TEXT NOT NULL,
    category_id INTEGER REFERENCES categories(id),
    satuan TEXT NOT NULL DEFAULT 'pcs',
    is_curah INTEGER NOT NULL DEFAULT 0 CHECK(is_curah IN (0, 1)), -- 0: biasa, 1: curah/desimal
    harga_beli REAL NOT NULL DEFAULT 0,
    harga_jual REAL NOT NULL DEFAULT 0,
    stok REAL NOT NULL DEFAULT 0,
    stok_minimum REAL NOT NULL DEFAULT 5,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0, 1)),
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS product_tiers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    min_qty REAL NOT NULL,
    harga_satuan REAL NOT NULL,
    UNIQUE(product_id, min_qty)
);

CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nama TEXT NOT NULL,
    no_hp TEXT,
    alamat TEXT,
    limit_utang REAL NOT NULL DEFAULT 0,
    total_utang REAL NOT NULL DEFAULT 0,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nomor_struk TEXT UNIQUE NOT NULL,
    user_id INTEGER NOT NULL REFERENCES users(id),
    customer_id INTEGER REFERENCES customers(id),
    subtotal REAL NOT NULL,
    diskon REAL NOT NULL DEFAULT 0,
    total_harga REAL NOT NULL,
    bayar REAL NOT NULL DEFAULT 0,
    kembalian REAL NOT NULL DEFAULT 0,
    sisa_utang REAL NOT NULL DEFAULT 0,
    metode_bayar TEXT NOT NULL CHECK(metode_bayar IN ('tunai', 'qris', 'bon')),
    status_bayar TEXT NOT NULL CHECK(status_bayar IN ('lunas', 'sebagian', 'bon')),
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS transaction_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    transaction_id INTEGER NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
    product_id INTEGER NOT NULL REFERENCES products(id),
    qty REAL NOT NULL,
    harga_beli_saat_itu REAL NOT NULL,
    harga_jual_saat_itu REAL NOT NULL,
    subtotal REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS debt_payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    transaction_id INTEGER REFERENCES transactions(id),
    jumlah_bayar REAL NOT NULL,
    catatan TEXT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS stock_movements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id),
    tipe TEXT NOT NULL CHECK(tipe IN ('masuk', 'keluar', 'opname', 'rusak')),
    qty REAL NOT NULL,
    keterangan TEXT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
```

### Indeks Pendukung Performa

- `products(nama)` dan `products(category_id)` — pencarian produk cepat (< 200 ms)
- `product_tiers(product_id)` — lookup harga grosir bertingkat saat qty berubah
- `transactions(created_at)` dan `transactions(customer_id)` — laporan harian/rentang tanggal & daftar bon
- `transaction_items(transaction_id)` — detail struk & perhitungan laba kotor
- `debt_payments(customer_id)` — riwayat cicilan/pelunasan per pelanggan
- `stock_movements(product_id)` — riwayat mutasi stok per barang
