"""Pengujian unit Fase 1 untuk modul src/database.py (Python stdlib murni)."""

from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from src import database


EXPECTED_TABLES = {
    "users",
    "categories",
    "products",
    "product_tiers",
    "product_units",
    "customers",
    "transactions",
    "transaction_items",
    "transaction_payments",
    "debt_payments",
    "stock_movements",
    "held_carts",
    "returns",
    "return_items",
    "cashier_shifts",
    "cash_drawer_movements",
    "suppliers",
    "purchases",
    "purchase_items",
    "supplier_payments",
    "product_batches",
    "promos",
    "audit_logs",
}


class TestDatabase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "nested" / "dir" / "test_pos.db"

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_get_connection_creates_parent_dir_and_configures_pragma(self) -> None:
        self.assertFalse(self.db_path.parent.exists())
        with closing(database.get_connection(self.db_path)) as conn:
            self.assertTrue(self.db_path.parent.exists())
            self.assertIs(conn.row_factory, sqlite3.Row)
            fk_status = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
            self.assertEqual(fk_status, 1)

            row = conn.execute("SELECT 42 AS answer;").fetchone()
            self.assertEqual(row["answer"], 42)

        # Pastikan FK benar-benar memblokir referensi tidak valid
        database.init_db(self.db_path)
        with closing(database.get_connection(self.db_path)) as conn:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO products (nama, category_id) VALUES (?, ?);",
                    ("Produk Invalid FK", 9999),
                )

    def test_hash_and_verify_password(self) -> None:
        hash_one = database.hash_password("Rahasia123!")
        hash_two = database.hash_password("Rahasia123!")

        self.assertNotEqual(hash_one, hash_two)

        parts = hash_one.split("$")
        self.assertEqual(len(parts), 4)
        self.assertEqual(parts[0], "pbkdf2_sha256")
        self.assertEqual(parts[1], "100000")
        self.assertEqual(len(parts[2]), 32)  # 16 byte salt in hex
        self.assertEqual(len(parts[3]), 64)  # 32 byte SHA-256 digest in hex

        self.assertTrue(database.verify_password("Rahasia123!", hash_one))
        self.assertTrue(database.verify_password("Rahasia123!", hash_two))
        self.assertFalse(database.verify_password("Salah123!", hash_one))

        for malformed in (
            "",
            "plain_text",
            "pbkdf2_sha256$100000$abcd",
            "bcrypt$100000$" + "00" * 16 + "$" + "aa" * 32,
            "pbkdf2_sha256$abc$" + "00" * 16 + "$" + "aa" * 32,
            "pbkdf2_sha256$0$" + "00" * 16 + "$" + "aa" * 32,
            "pbkdf2_sha256$100000$zzzz$" + "aa" * 32,
            "pbkdf2_sha256$100000$$" + "aa" * 32,
        ):
            self.assertFalse(database.verify_password("Rahasia123!", malformed))

        with self.assertRaises(ValueError):
            database.hash_password("")
        with self.assertRaises(TypeError):
            database.hash_password(12345)  # type: ignore[arg-type]

    def test_init_db_tables_columns_and_idempotency(self) -> None:
        database.init_db(self.db_path)
        database.init_db(self.db_path)  # idempoten

        with closing(database.get_connection(self.db_path)) as conn:
            tables = {
                row["name"]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%';"
                ).fetchall()
            }
            self.assertEqual(tables, EXPECTED_TABLES)
            self.assertEqual(
                conn.execute("PRAGMA user_version;").fetchone()[0],
                database.SCHEMA_VERSION,
            )

            products_cols = {
                row["name"]: row["type"]
                for row in conn.execute("PRAGMA table_info(products);").fetchall()
            }
            self.assertEqual(products_cols["stok"], "REAL")
            self.assertEqual(products_cols["is_curah"], "INTEGER")
            self.assertEqual(products_cols["is_active"], "INTEGER")

            customers_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(customers);").fetchall()
            }
            self.assertIn("limit_utang", customers_cols)
            self.assertIn("total_utang", customers_cols)

            trx_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(transactions);").fetchall()
            }
            for col in ("is_void", "void_reason", "voided_at", "voided_by"):
                self.assertIn(col, trx_cols)

    def test_legacy_db_migration_preserves_data(self) -> None:
        """Memastikan database lama (v1.4.0 tanpa kolom void/tabel retur) bermigrasi aman."""
        legacy_db = Path(self._tmpdir.name) / "legacy_v140.db"
        with closing(database.get_connection(legacy_db)) as conn:
            with conn:
                conn.execute(
                    "CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, nama TEXT NOT NULL, username TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL, role TEXT NOT NULL);"
                )
                conn.execute(
                    "CREATE TABLE transactions (id INTEGER PRIMARY KEY AUTOINCREMENT, nomor_struk TEXT UNIQUE NOT NULL, user_id INTEGER NOT NULL, customer_id INTEGER, subtotal REAL NOT NULL, diskon REAL DEFAULT 0, total_harga REAL NOT NULL, bayar REAL DEFAULT 0, kembalian REAL DEFAULT 0, sisa_utang REAL DEFAULT 0, metode_bayar TEXT NOT NULL, status_bayar TEXT NOT NULL, created_at TEXT);"
                )
                conn.execute(
                    "INSERT INTO users (nama, username, password_hash, role) VALUES ('Admin', 'admin', 'h', 'admin');"
                )
                conn.execute(
                    "INSERT INTO transactions (nomor_struk, user_id, subtotal, total_harga, bayar, metode_bayar, status_bayar) VALUES ('TRX-OLD-0001', 1, 10000, 10000, 10000, 'tunai', 'lunas');"
                )

        database.init_db(legacy_db)
        with closing(database.get_connection(legacy_db)) as conn:
            row = conn.execute(
                "SELECT nomor_struk, is_void FROM transactions WHERE nomor_struk = 'TRX-OLD-0001';"
            ).fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row["is_void"], 0)
            self.assertEqual(
                conn.execute("PRAGMA user_version;").fetchone()[0],
                database.SCHEMA_VERSION,
            )

    def test_check_constraints_cascade_and_decimal_values(self) -> None:
        database.init_db(self.db_path)
        with closing(database.get_connection(self.db_path)) as conn:
            with conn:
                user_id = conn.execute(
                    "INSERT INTO users (nama, username, password_hash, role) VALUES (?, ?, ?, ?);",
                    ("Tester", "tester", database.hash_password("pw"), "kasir"),
                ).lastrowid
                product_id = conn.execute(
                    """
                    INSERT INTO products (barcode, nama, satuan, is_curah, harga_beli, harga_jual, stok)
                    VALUES (?, ?, ?, ?, ?, ?, ?);
                    """,
                    ("DEC-001", "Telur Curah", "kg", 1, 24000.0, 28000.0, 12.75),
                ).lastrowid
                conn.execute(
                    "INSERT INTO product_tiers (product_id, min_qty, harga_satuan) VALUES (?, ?, ?);",
                    (product_id, 5.0, 27000.0),
                )

            # CHECK constraints
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO users (nama, username, password_hash, role) VALUES (?, ?, ?, ?);",
                    ("Bad Role", "badrole", "hash", "owner"),
                )
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO products (nama, is_curah) VALUES (?, ?);",
                    ("Bad Curah", 2),
                )
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    """
                    INSERT INTO transactions (nomor_struk, user_id, subtotal, total_harga, metode_bayar, status_bayar)
                    VALUES (?, ?, ?, ?, ?, ?);
                    """,
                    ("STR-BAD1", user_id, 1000.0, 1000.0, "transfer", "lunas"),
                )
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    """
                    INSERT INTO transactions (nomor_struk, user_id, subtotal, total_harga, metode_bayar, status_bayar)
                    VALUES (?, ?, ?, ?, ?, ?);
                    """,
                    ("STR-BAD2", user_id, 1000.0, 1000.0, "tunai", "pending"),
                )
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO stock_movements (product_id, tipe, qty, user_id) VALUES (?, ?, ?, ?);",
                    (product_id, "hilang", 1.0, user_id),
                )

            # Round-trip nilai desimal stok & qty
            stored_stok = conn.execute(
                "SELECT stok FROM products WHERE id = ?;", (product_id,)
            ).fetchone()["stok"]
            self.assertEqual(stored_stok, 12.75)

            with conn:
                trx_id = conn.execute(
                    """
                    INSERT INTO transactions (nomor_struk, user_id, subtotal, total_harga, bayar, metode_bayar, status_bayar)
                    VALUES (?, ?, ?, ?, ?, 'tunai', 'lunas');
                    """,
                    ("STR-001", user_id, 56000.0, 56000.0, 56000.0),
                ).lastrowid
                for qty in (0.5, 1.25, 0.25):
                    conn.execute(
                        """
                        INSERT INTO transaction_items (
                            transaction_id, product_id, qty, harga_beli_saat_itu, harga_jual_saat_itu, subtotal
                        )
                        VALUES (?, ?, ?, ?, ?, ?);
                        """,
                        (trx_id, product_id, qty, 24000.0, 28000.0, qty * 28000.0),
                    )

            qtys = [
                row["qty"]
                for row in conn.execute(
                    "SELECT qty FROM transaction_items WHERE transaction_id = ? ORDER BY id;",
                    (trx_id,),
                ).fetchall()
            ]
            self.assertEqual(qtys, [0.5, 1.25, 0.25])

            # ON DELETE CASCADE pada transactions -> transaction_items
            with conn:
                conn.execute("DELETE FROM transactions WHERE id = ?;", (trx_id,))
            remaining_items = conn.execute(
                "SELECT COUNT(*) FROM transaction_items WHERE transaction_id = ?;", (trx_id,)
            ).fetchone()[0]
            self.assertEqual(remaining_items, 0)

            # ON DELETE CASCADE pada products -> product_tiers
            with conn:
                conn.execute("DELETE FROM products WHERE id = ?;", (product_id,))
            remaining_tiers = conn.execute(
                "SELECT COUNT(*) FROM product_tiers WHERE product_id = ?;", (product_id,)
            ).fetchone()[0]
            self.assertEqual(remaining_tiers, 0)

    def test_seed_data_contents_and_idempotency(self) -> None:
        database.init_db(self.db_path)
        database.seed_data(self.db_path)

        with closing(database.get_connection(self.db_path)) as conn:
            counts_first = {
                table: conn.execute(f'SELECT COUNT(*) FROM "{table}";').fetchone()[0]
                for table in EXPECTED_TABLES
            }

            admin = conn.execute(
                "SELECT password_hash, role FROM users WHERE username = 'admin';"
            ).fetchone()
            kasir = conn.execute(
                "SELECT password_hash, role FROM users WHERE username = 'kasir1';"
            ).fetchone()
            self.assertIsNotNone(admin)
            self.assertIsNotNone(kasir)
            self.assertEqual(admin["role"], "admin")
            self.assertEqual(kasir["role"], "kasir")
            self.assertTrue(database.verify_password("admin123", admin["password_hash"]))
            self.assertTrue(database.verify_password("kasir123", kasir["password_hash"]))

            curah_count = conn.execute(
                "SELECT COUNT(*) FROM products WHERE is_curah = 1;"
            ).fetchone()[0]
            self.assertEqual(curah_count, 3)

            mie = conn.execute(
                "SELECT id FROM products WHERE barcode = '8998866200011';"
            ).fetchone()
            mie_tiers = conn.execute(
                "SELECT min_qty, harga_satuan FROM product_tiers WHERE product_id = ? ORDER BY min_qty;",
                (mie["id"],),
            ).fetchall()
            self.assertEqual(
                [(r["min_qty"], r["harga_satuan"]) for r in mie_tiers],
                [(10.0, 2700.0), (24.0, 2500.0)],
            )

        # Panggil ulang untuk memverifikasi idempotensi
        database.seed_data(self.db_path)
        with closing(database.get_connection(self.db_path)) as conn:
            counts_second = {
                table: conn.execute(f'SELECT COUNT(*) FROM "{table}";').fetchone()[0]
                for table in EXPECTED_TABLES
            }

        self.assertEqual(counts_first, counts_second)
        self.assertEqual(counts_first["users"], 2)
        self.assertEqual(counts_first["categories"], 4)
        self.assertEqual(counts_first["products"], 6)
        self.assertEqual(counts_first["product_tiers"], 6)
        self.assertEqual(counts_first["customers"], 3)
        self.assertEqual(counts_first["stock_movements"], 6)


if __name__ == "__main__":
    unittest.main()
