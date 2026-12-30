"""Modul fondasi database SQLite untuk Aplikasi Kasir & Inventaris Minimarket.

Hanya menggunakan library bawaan Python agar kompatibel di lingkungan Android/Python
murni (Fase 1) maupun desktop Windows (Fase 2–5).
"""

from contextlib import closing
import hashlib
import hmac
import os
from pathlib import Path
import sqlite3
from typing import Optional, Union

BASE_DIR: Path = Path(__file__).resolve().parent.parent
DATA_DIR: Path = BASE_DIR / "data"
DB_PATH: Path = DATA_DIR / "supermarket.db"

PBKDF2_ALGORITHM: str = "sha256"
PBKDF2_ITERATIONS: int = 100_000
SALT_LENGTH: int = 16
HASH_SCHEME: str = "pbkdf2_sha256"
SCHEMA_VERSION: int = 9

SCHEMA_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nama TEXT NOT NULL,
        username TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('admin', 'kasir')),
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS categories (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nama_kategori TEXT UNIQUE NOT NULL
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        barcode TEXT UNIQUE,
        nama TEXT NOT NULL,
        category_id INTEGER REFERENCES categories(id),
        satuan TEXT NOT NULL DEFAULT 'pcs',
        is_curah INTEGER NOT NULL DEFAULT 0 CHECK(is_curah IN (0, 1)),
        harga_beli REAL NOT NULL DEFAULT 0,
        harga_jual REAL NOT NULL DEFAULT 0,
        stok REAL NOT NULL DEFAULT 0,
        stok_minimum REAL NOT NULL DEFAULT 5,
        is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0, 1)),
        updated_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS product_tiers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
        min_qty REAL NOT NULL,
        harga_satuan REAL NOT NULL,
        UNIQUE(product_id, min_qty)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS product_units (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
        nama_satuan TEXT NOT NULL,
        konversi REAL NOT NULL CHECK(konversi > 0),
        barcode TEXT UNIQUE,
        harga_jual REAL NOT NULL DEFAULT 0,
        UNIQUE(product_id, nama_satuan)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS customers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nama TEXT NOT NULL,
        no_hp TEXT,
        alamat TEXT,
        limit_utang REAL NOT NULL DEFAULT 0,
        total_utang REAL NOT NULL DEFAULT 0,
        poin INTEGER NOT NULL DEFAULT 0,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    """,
    """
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
        is_void INTEGER NOT NULL DEFAULT 0 CHECK(is_void IN (0, 1)),
        void_reason TEXT,
        voided_at TEXT,
        voided_by INTEGER REFERENCES users(id),
        poin_earned INTEGER NOT NULL DEFAULT 0,
        poin_redeemed INTEGER NOT NULL DEFAULT 0,
        poin_discount REAL NOT NULL DEFAULT 0,
        is_split INTEGER NOT NULL DEFAULT 0,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS transaction_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        transaction_id INTEGER NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
        product_id INTEGER NOT NULL REFERENCES products(id),
        qty REAL NOT NULL,
        harga_beli_saat_itu REAL NOT NULL,
        harga_jual_saat_itu REAL NOT NULL,
        subtotal REAL NOT NULL,
        unit_name TEXT,
        unit_qty REAL,
        unit_conversion REAL NOT NULL DEFAULT 1.0
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS transaction_payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        transaction_id INTEGER NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
        metode TEXT NOT NULL CHECK(metode IN ('tunai', 'qris', 'bon')),
        jumlah REAL NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS debt_payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        customer_id INTEGER NOT NULL REFERENCES customers(id),
        transaction_id INTEGER REFERENCES transactions(id),
        jumlah_bayar REAL NOT NULL,
        catatan TEXT,
        user_id INTEGER NOT NULL REFERENCES users(id),
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS stock_movements (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        product_id INTEGER NOT NULL REFERENCES products(id),
        tipe TEXT NOT NULL CHECK(tipe IN ('masuk', 'keluar', 'opname', 'rusak')),
        qty REAL NOT NULL,
        keterangan TEXT,
        user_id INTEGER NOT NULL REFERENCES users(id),
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS held_carts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        kode_hold TEXT UNIQUE NOT NULL,
        user_id INTEGER NOT NULL REFERENCES users(id),
        customer_id INTEGER REFERENCES customers(id) ON DELETE SET NULL,
        catatan TEXT,
        diskon REAL NOT NULL DEFAULT 0,
        items_json TEXT NOT NULL,
        total_estimasi REAL NOT NULL DEFAULT 0,
        item_count INTEGER NOT NULL DEFAULT 0,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS returns (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nomor_retur TEXT UNIQUE NOT NULL,
        transaction_id INTEGER NOT NULL REFERENCES transactions(id),
        tipe TEXT NOT NULL CHECK(tipe IN ('retur', 'void')),
        alasan TEXT NOT NULL,
        total_refund REAL NOT NULL DEFAULT 0,
        potong_utang REAL NOT NULL DEFAULT 0,
        refund_tunai REAL NOT NULL DEFAULT 0,
        user_id INTEGER NOT NULL REFERENCES users(id),
        authorized_by INTEGER REFERENCES users(id),
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS return_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        return_id INTEGER NOT NULL REFERENCES returns(id) ON DELETE CASCADE,
        transaction_item_id INTEGER NOT NULL REFERENCES transaction_items(id),
        product_id INTEGER NOT NULL REFERENCES products(id),
        qty REAL NOT NULL,
        harga_beli_saat_itu REAL NOT NULL,
        harga_jual_saat_itu REAL NOT NULL,
        subtotal REAL NOT NULL
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS cashier_shifts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        kode_shift TEXT UNIQUE NOT NULL,
        user_id INTEGER NOT NULL REFERENCES users(id),
        opened_at TEXT DEFAULT CURRENT_TIMESTAMP,
        closed_at TEXT,
        start_trx_id INTEGER NOT NULL DEFAULT 0,
        end_trx_id INTEGER,
        start_debt_payment_id INTEGER NOT NULL DEFAULT 0,
        end_debt_payment_id INTEGER,
        start_return_id INTEGER NOT NULL DEFAULT 0,
        end_return_id INTEGER,
        modal_awal REAL NOT NULL DEFAULT 0,
        total_tunai_sistem REAL NOT NULL DEFAULT 0,
        total_qris_sistem REAL NOT NULL DEFAULT 0,
        total_bon_sistem REAL NOT NULL DEFAULT 0,
        total_bayar_bon_tunai REAL NOT NULL DEFAULT 0,
        total_refund_tunai REAL NOT NULL DEFAULT 0,
        total_kas_masuk REAL NOT NULL DEFAULT 0,
        total_kas_keluar REAL NOT NULL DEFAULT 0,
        ekspektasi_tunai REAL NOT NULL DEFAULT 0,
        uang_fisik_akhir REAL,
        selisih REAL,
        jumlah_transaksi INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open', 'closed')),
        catatan TEXT
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS cash_drawer_movements (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        shift_id INTEGER NOT NULL REFERENCES cashier_shifts(id) ON DELETE CASCADE,
        tipe TEXT NOT NULL CHECK(tipe IN ('masuk', 'keluar', 'setor')),
        jumlah REAL NOT NULL,
        keterangan TEXT NOT NULL,
        user_id INTEGER NOT NULL REFERENCES users(id),
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS suppliers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nama TEXT NOT NULL,
        sales_nama TEXT,
        no_hp TEXT,
        alamat TEXT,
        catatan TEXT,
        total_utang REAL NOT NULL DEFAULT 0,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS purchases (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nomor_faktur TEXT UNIQUE NOT NULL,
        supplier_id INTEGER NOT NULL REFERENCES suppliers(id),
        user_id INTEGER NOT NULL REFERENCES users(id),
        tanggal TEXT NOT NULL,
        jatuh_tempo TEXT,
        subtotal REAL NOT NULL DEFAULT 0,
        diskon REAL NOT NULL DEFAULT 0,
        ongkir REAL NOT NULL DEFAULT 0,
        total_harga REAL NOT NULL DEFAULT 0,
        bayar REAL NOT NULL DEFAULT 0,
        sisa_utang REAL NOT NULL DEFAULT 0,
        metode_bayar TEXT NOT NULL CHECK(metode_bayar IN ('lunas', 'tempo')),
        status_bayar TEXT NOT NULL CHECK(status_bayar IN ('lunas', 'sebagian', 'tempo')),
        hpp_mode TEXT NOT NULL DEFAULT 'moving_average',
        catatan TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS purchase_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        purchase_id INTEGER NOT NULL REFERENCES purchases(id) ON DELETE CASCADE,
        product_id INTEGER NOT NULL REFERENCES products(id),
        qty REAL NOT NULL,
        unit_name TEXT,
        unit_qty REAL,
        unit_conversion REAL NOT NULL DEFAULT 1.0,
        harga_beli_satuan REAL NOT NULL,
        subtotal REAL NOT NULL
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS supplier_payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        supplier_id INTEGER NOT NULL REFERENCES suppliers(id),
        purchase_id INTEGER REFERENCES purchases(id),
        jumlah_bayar REAL NOT NULL,
        catatan TEXT,
        user_id INTEGER NOT NULL REFERENCES users(id),
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS product_batches (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
        batch_code TEXT,
        expired_date TEXT NOT NULL,
        qty REAL NOT NULL DEFAULT 0,
        catatan TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS promos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nama TEXT NOT NULL,
        tipe TEXT NOT NULL CHECK(tipe IN ('percent', 'nominal', 'bundle')),
        product_id INTEGER REFERENCES products(id) ON DELETE CASCADE,
        category_id INTEGER REFERENCES categories(id) ON DELETE CASCADE,
        min_qty REAL NOT NULL DEFAULT 1,
        discount_value REAL NOT NULL DEFAULT 0,
        free_qty REAL NOT NULL DEFAULT 0,
        start_date TEXT NOT NULL,
        end_date TEXT NOT NULL,
        is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0, 1)),
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS audit_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
        username TEXT,
        aksi TEXT NOT NULL,
        entitas TEXT NOT NULL,
        entitas_id TEXT,
        detail TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_products_nama ON products(nama);",
    "CREATE INDEX IF NOT EXISTS idx_products_barcode ON products(barcode);",
    "CREATE INDEX IF NOT EXISTS idx_products_active_nama ON products(is_active, nama);",
    "CREATE INDEX IF NOT EXISTS idx_products_active_stok ON products(is_active, stok, stok_minimum);",
    "CREATE INDEX IF NOT EXISTS idx_products_category_id ON products(category_id);",
    "CREATE INDEX IF NOT EXISTS idx_product_tiers_product_id ON product_tiers(product_id);",
    "CREATE INDEX IF NOT EXISTS idx_product_units_product_id ON product_units(product_id);",
    "CREATE INDEX IF NOT EXISTS idx_product_units_barcode ON product_units(barcode);",
    "CREATE INDEX IF NOT EXISTS idx_transactions_created_at ON transactions(created_at);",
    "CREATE INDEX IF NOT EXISTS idx_transactions_customer_id ON transactions(customer_id);",
    "CREATE INDEX IF NOT EXISTS idx_transaction_items_transaction_id ON transaction_items(transaction_id);",
    "CREATE INDEX IF NOT EXISTS idx_transaction_payments_trx_id ON transaction_payments(transaction_id);",
    "CREATE INDEX IF NOT EXISTS idx_debt_payments_customer_id ON debt_payments(customer_id);",
    "CREATE INDEX IF NOT EXISTS idx_stock_movements_product_id ON stock_movements(product_id);",
    "CREATE INDEX IF NOT EXISTS idx_stock_movements_created_at ON stock_movements(created_at DESC);",
    "CREATE INDEX IF NOT EXISTS idx_held_carts_created_at ON held_carts(created_at DESC);",
    "CREATE INDEX IF NOT EXISTS idx_returns_transaction_id ON returns(transaction_id);",
    "CREATE INDEX IF NOT EXISTS idx_returns_created_at ON returns(created_at DESC);",
    "CREATE INDEX IF NOT EXISTS idx_return_items_return_id ON return_items(return_id);",
    "CREATE INDEX IF NOT EXISTS idx_return_items_trx_item_id ON return_items(transaction_item_id);",
    "CREATE INDEX IF NOT EXISTS idx_cashier_shifts_status ON cashier_shifts(status, opened_at DESC);",
    "CREATE INDEX IF NOT EXISTS idx_cash_drawer_movements_shift_id ON cash_drawer_movements(shift_id);",
    "CREATE INDEX IF NOT EXISTS idx_purchases_supplier_id ON purchases(supplier_id);",
    "CREATE INDEX IF NOT EXISTS idx_purchases_tanggal ON purchases(tanggal DESC);",
    "CREATE INDEX IF NOT EXISTS idx_purchase_items_purchase_id ON purchase_items(purchase_id);",
    "CREATE INDEX IF NOT EXISTS idx_supplier_payments_supplier_id ON supplier_payments(supplier_id);",
    "CREATE INDEX IF NOT EXISTS idx_product_batches_product_id ON product_batches(product_id);",
    "CREATE INDEX IF NOT EXISTS idx_product_batches_expired ON product_batches(expired_date ASC);",
    "CREATE INDEX IF NOT EXISTS idx_promos_active_dates ON promos(is_active, start_date, end_date);",
    "CREATE INDEX IF NOT EXISTS idx_audit_logs_created_at ON audit_logs(created_at DESC);",
)


def get_connection(db_path: Optional[Union[str, Path]] = None) -> sqlite3.Connection:
    """Membuka koneksi SQLite dengan row_factory sqlite3.Row, WAL, & foreign_keys aktif."""
    target: Union[str, Path] = DB_PATH if db_path is None else db_path
    is_memory = str(target) == ":memory:"
    if not is_memory:
        Path(target).parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(target, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 10000;")
    conn.execute("PRAGMA temp_store = MEMORY;")
    conn.execute("PRAGMA cache_size = -16000;")
    if not is_memory:
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
    return conn


def hash_password(plain_password: str) -> str:
    """Menghasilkan hash password menggunakan PBKDF2-HMAC-SHA256 (100.000 iterasi)."""
    if not isinstance(plain_password, str):
        raise TypeError("Password harus berupa string.")
    if not plain_password:
        raise ValueError("Password tidak boleh kosong.")

    salt = os.urandom(SALT_LENGTH)
    derived_key = hashlib.pbkdf2_hmac(
        PBKDF2_ALGORITHM,
        plain_password.encode("utf-8"),
        salt,
        PBKDF2_ITERATIONS,
    )
    return f"{HASH_SCHEME}${PBKDF2_ITERATIONS}${salt.hex()}${derived_key.hex()}"


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Memverifikasi password plaintext terhadap hash PBKDF2 dengan perbandingan waktu-konstan."""
    if not isinstance(plain_password, str) or not isinstance(password_hash, str) or not password_hash:
        return False

    parts = password_hash.split("$")
    if len(parts) != 4:
        return False

    scheme, iter_str, salt_hex, dk_hex = parts
    if scheme != HASH_SCHEME:
        return False

    try:
        iterations = int(iter_str)
        if iterations <= 0:
            return False
        salt = bytes.fromhex(salt_hex)
        expected_dk = bytes.fromhex(dk_hex)
    except ValueError:
        return False

    if not salt or not expected_dk:
        return False

    candidate_dk = hashlib.pbkdf2_hmac(
        PBKDF2_ALGORITHM,
        plain_password.encode("utf-8"),
        salt,
        iterations,
    )
    return hmac.compare_digest(candidate_dk, expected_dk)


def _ensure_column(
    conn: sqlite3.Connection,
    table_name: str,
    column_name: str,
    column_def: str,
) -> None:
    """Menambahkan kolom baru secara aman pada database lama tanpa menghapus data."""
    existing = {
        row["name"]
        for row in conn.execute(f'PRAGMA table_info("{table_name}");').fetchall()
    }
    if column_name not in existing:
        conn.execute(f'ALTER TABLE "{table_name}" ADD COLUMN {column_name} {column_def};')


def _run_migrations(conn: sqlite3.Connection) -> None:
    """Menjalankan migrasi skema database versi-demi-versi secara idempoten (aman untuk DB lama)."""
    # Migrasi v1 -> v2 (v1.5.1): kolom void pada tabel transactions (untuk DB eksisting v1.0-v1.4)
    _ensure_column(conn, "transactions", "is_void", "INTEGER NOT NULL DEFAULT 0")
    _ensure_column(conn, "transactions", "void_reason", "TEXT")
    _ensure_column(conn, "transactions", "voided_at", "TEXT")
    _ensure_column(conn, "transactions", "voided_by", "INTEGER REFERENCES users(id)")
    # Migrasi v2 -> v3 (v1.5.2): watermark ID pada cashier_shifts
    _ensure_column(conn, "cashier_shifts", "start_trx_id", "INTEGER NOT NULL DEFAULT 0")
    _ensure_column(conn, "cashier_shifts", "end_trx_id", "INTEGER")
    _ensure_column(conn, "cashier_shifts", "start_debt_payment_id", "INTEGER NOT NULL DEFAULT 0")
    _ensure_column(conn, "cashier_shifts", "end_debt_payment_id", "INTEGER")
    _ensure_column(conn, "cashier_shifts", "start_return_id", "INTEGER NOT NULL DEFAULT 0")
    _ensure_column(conn, "cashier_shifts", "end_return_id", "INTEGER")
    # Migrasi v3 -> v4 (v1.5.3): snapshot multi-satuan pada transaction_items
    _ensure_column(conn, "transaction_items", "unit_name", "TEXT")
    _ensure_column(conn, "transaction_items", "unit_qty", "REAL")
    _ensure_column(conn, "transaction_items", "unit_conversion", "REAL NOT NULL DEFAULT 1.0")
    # Migrasi v6 -> v7 (v1.5.7): poin pelanggan & transaksi
    _ensure_column(conn, "customers", "poin", "INTEGER NOT NULL DEFAULT 0")
    _ensure_column(conn, "transactions", "poin_earned", "INTEGER NOT NULL DEFAULT 0")
    _ensure_column(conn, "transactions", "poin_redeemed", "INTEGER NOT NULL DEFAULT 0")
    _ensure_column(conn, "transactions", "poin_discount", "REAL NOT NULL DEFAULT 0")
    # Migrasi v7 -> v8 (v1.5.8): penanda split payment pada transactions
    _ensure_column(conn, "transactions", "is_split", "INTEGER NOT NULL DEFAULT 0")
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION};")


def init_db(db_path: Optional[Union[str, Path]] = None) -> None:
    """Membuat seluruh tabel skema database, migrasi aman, dan indeks pendukung secara idempoten."""
    with closing(get_connection(db_path)) as conn:
        with conn:
            for statement in SCHEMA_STATEMENTS:
                conn.execute(statement)
            _run_migrations(conn)


def has_any_user(db_path: Optional[Union[str, Path]] = None) -> bool:
    """Mengembalikan True jika minimal satu akun pengguna sudah terdaftar di database."""
    with closing(get_connection(db_path)) as conn:
        row = conn.execute("SELECT 1 FROM users LIMIT 1;").fetchone()
        return row is not None


def seed_data(db_path: Optional[Union[str, Path]] = None) -> None:
    """Mengisi data awal (dummy) secara idempoten untuk pengujian lokal & demo."""
    default_users = (
        ("Pemilik Toko", "admin", "admin123", "admin"),
        ("Kasir 1", "kasir1", "kasir123", "kasir"),
    )
    default_categories = (
        "Makanan & Minuman",
        "Sembako & Curah",
        "Kebutuhan Rumah Tangga",
        "Rokok & Camilan",
    )
    default_products = (
        {
            "barcode": "8998866200011",
            "nama": "Mie Instan Goreng",
            "kategori": "Makanan & Minuman",
            "satuan": "pcs",
            "is_curah": 0,
            "harga_beli": 2300.0,
            "harga_jual": 3000.0,
            "stok": 120.0,
            "stok_minimum": 20.0,
            "tiers": ((10.0, 2700.0), (24.0, 2500.0)),
        },
        {
            "barcode": "8992761111014",
            "nama": "Air Mineral 600ml",
            "kategori": "Makanan & Minuman",
            "satuan": "pcs",
            "is_curah": 0,
            "harga_beli": 2200.0,
            "harga_jual": 3500.0,
            "stok": 96.0,
            "stok_minimum": 24.0,
            "tiers": ((12.0, 3200.0), (24.0, 3000.0)),
        },
        {
            "barcode": "8999999001234",
            "nama": "Sabun Mandi Batang 80g",
            "kategori": "Kebutuhan Rumah Tangga",
            "satuan": "pcs",
            "is_curah": 0,
            "harga_beli": 3500.0,
            "harga_jual": 4500.0,
            "stok": 4.0,
            "stok_minimum": 10.0,
            "tiers": (),
        },
        {
            "barcode": "CURAH-BERAS01",
            "nama": "Beras Premium Curah",
            "kategori": "Sembako & Curah",
            "satuan": "kg",
            "is_curah": 1,
            "harga_beli": 13000.0,
            "harga_jual": 15000.0,
            "stok": 50.5,
            "stok_minimum": 10.0,
            "tiers": ((5.0, 14500.0), (25.0, 14000.0)),
        },
        {
            "barcode": "CURAH-GULA01",
            "nama": "Gula Pasir Curah",
            "kategori": "Sembako & Curah",
            "satuan": "kg",
            "is_curah": 1,
            "harga_beli": 15500.0,
            "harga_jual": 17500.0,
            "stok": 25.25,
            "stok_minimum": 5.0,
            "tiers": (),
        },
        {
            "barcode": "CURAH-MINYAK01",
            "nama": "Minyak Goreng Curah",
            "kategori": "Sembako & Curah",
            "satuan": "liter",
            "is_curah": 1,
            "harga_beli": 14000.0,
            "harga_jual": 16000.0,
            "stok": 30.75,
            "stok_minimum": 5.0,
            "tiers": (),
        },
    )
    default_customers = (
        ("Pelanggan Umum", "-", "-", 0.0, 0.0),
        ("Warung Bu Siti", "081234567890", "Jl. Melati No. 12", 500000.0, 0.0),
        ("Pak Budi (Langganan)", "081398765432", "Jl. Kenanga No. 5", 200000.0, 0.0),
    )

    with closing(get_connection(db_path)) as conn:
        with conn:
            for nama, username, plain_password, role in default_users:
                existing_user = conn.execute(
                    "SELECT id FROM users WHERE username = ?;",
                    (username,),
                ).fetchone()
                if existing_user is None:
                    conn.execute(
                        """
                        INSERT INTO users (nama, username, password_hash, role)
                        VALUES (?, ?, ?, ?);
                        """,
                        (nama, username, hash_password(plain_password), role),
                    )

            admin_row = conn.execute(
                "SELECT id FROM users WHERE username = ?;",
                ("admin",),
            ).fetchone()
            admin_id: int = int(admin_row["id"])

            for nama_kategori in default_categories:
                conn.execute(
                    "INSERT OR IGNORE INTO categories (nama_kategori) VALUES (?);",
                    (nama_kategori,),
                )

            category_rows = conn.execute("SELECT id, nama_kategori FROM categories;").fetchall()
            category_map = {row["nama_kategori"]: int(row["id"]) for row in category_rows}

            for product in default_products:
                existing_product = conn.execute(
                    "SELECT id FROM products WHERE barcode = ?;",
                    (product["barcode"],),
                ).fetchone()
                if existing_product is None:
                    cursor = conn.execute(
                        """
                        INSERT INTO products (
                            barcode, nama, category_id, satuan, is_curah,
                            harga_beli, harga_jual, stok, stok_minimum
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            product["barcode"],
                            product["nama"],
                            category_map[product["kategori"]],
                            product["satuan"],
                            product["is_curah"],
                            product["harga_beli"],
                            product["harga_jual"],
                            product["stok"],
                            product["stok_minimum"],
                        ),
                    )
                    product_id = int(cursor.lastrowid)
                    conn.execute(
                        """
                        INSERT INTO stock_movements (product_id, tipe, qty, keterangan, user_id)
                        VALUES (?, 'masuk', ?, 'Stok awal seed', ?);
                        """,
                        (product_id, product["stok"], admin_id),
                    )
                else:
                    product_id = int(existing_product["id"])

                for min_qty, harga_satuan in product["tiers"]:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO product_tiers (product_id, min_qty, harga_satuan)
                        VALUES (?, ?, ?);
                        """,
                        (product_id, min_qty, harga_satuan),
                    )

            for nama, no_hp, alamat, limit_utang, total_utang in default_customers:
                existing_customer = conn.execute(
                    "SELECT id FROM customers WHERE nama = ?;",
                    (nama,),
                ).fetchone()
                if existing_customer is None:
                    conn.execute(
                        """
                        INSERT INTO customers (nama, no_hp, alamat, limit_utang, total_utang)
                        VALUES (?, ?, ?, ?, ?);
                        """,
                        (nama, no_hp, alamat, limit_utang, total_utang),
                    )


def backup_database(
    destination_path: Union[str, Path],
    source_path: Optional[Union[str, Path]] = None,
) -> Path:
    """Menyalin database SQLite secara aman menggunakan SQLite Backup API.

    Args:
        destination_path: Lokasi file tujuan backup (mis. ``backup_supermarket_YYYYMMDD_HHMM.db``).
        source_path: Lokasi database sumber (default ``DB_PATH``).

    Returns:
        Objek ``Path`` file backup yang berhasil dibuat.
    """
    src_path = Path(DB_PATH if source_path is None else source_path)
    if not src_path.exists():
        raise FileNotFoundError(f"Database sumber tidak ditemukan: {src_path}")

    dest_path = Path(destination_path)
    if src_path.resolve() == dest_path.resolve():
        raise ValueError("Lokasi tujuan backup tidak boleh sama dengan database aktif.")

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(src_path)) as src_conn:
        with closing(sqlite3.connect(dest_path)) as dest_conn:
            src_conn.backup(dest_conn)
    return dest_path


if __name__ == "__main__":
    init_db()
    seed_data()
    with closing(get_connection()) as conn:
        table_rows = conn.execute(
            """
            SELECT name FROM sqlite_master
            WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
            ORDER BY name;
            """
        ).fetchall()
        table_names = [row["name"] for row in table_rows]
        print(f"Database siap: {DB_PATH}")
        print(f"Jumlah tabel: {len(table_names)} ({', '.join(table_names)})")
        print("Ringkasan jumlah baris:")
        for table_name in table_names:
            count = conn.execute(f'SELECT COUNT(*) AS cnt FROM "{table_name}";').fetchone()["cnt"]
            print(f"  - {table_name}: {count}")
