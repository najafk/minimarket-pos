"""Repository manajemen pelanggan dan pembayaran bon/piutang."""

from contextlib import closing
from datetime import datetime
import math
from pathlib import Path
from typing import Any, Optional, Union

from src import database

DbPath = Optional[Union[str, Path]]

_ALLOWED_UPDATE_FIELDS = frozenset({"nama", "no_hp", "alamat", "limit_utang"})


def _now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _validate_amount(value: Any, field_name: str, allow_zero: bool = True) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field_name} harus berupa angka yang valid.")
    num = float(value)
    if not math.isfinite(num):
        raise ValueError(f"{field_name} harus berupa angka yang valid.")
    rounded = round(num, 2)
    if allow_zero and rounded < 0:
        raise ValueError(f"{field_name} tidak boleh negatif.")
    if not allow_zero and rounded <= 0:
        raise ValueError(f"{field_name} harus lebih besar dari 0.")
    return rounded


def list_customers(
    keyword: Optional[str] = None,
    db_path: DbPath = None,
) -> list[dict]:
    """Mengambil daftar pelanggan dengan filter opsional nama atau nomor HP."""
    with closing(database.get_connection(db_path)) as conn:
        if keyword is not None and keyword.strip():
            pattern = f"%{keyword.strip()}%"
            rows = conn.execute(
                """
                SELECT * FROM customers
                WHERE nama LIKE ? OR no_hp LIKE ?
                ORDER BY nama ASC;
                """,
                (pattern, pattern),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM customers ORDER BY nama ASC;"
            ).fetchall()
        return [dict(row) for row in rows]


def get_customer_summary(db_path: DbPath = None) -> dict:
    """Mengambil jumlah pelanggan & total piutang aktif dalam 1 query SQL agregat."""
    with closing(database.get_connection(db_path)) as conn:
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_customers,
                COALESCE(SUM(total_utang), 0.0) AS total_piutang
            FROM customers;
            """
        ).fetchone()
        return {
            "total_customers": int(row["total_customers"]),
            "total_piutang": round(float(row["total_piutang"]), 2),
        }


def get_customer(customer_id: int, db_path: DbPath = None) -> Optional[dict]:
    """Mengambil satu pelanggan berdasarkan ID."""
    with closing(database.get_connection(db_path)) as conn:
        row = conn.execute(
            "SELECT * FROM customers WHERE id = ?;",
            (customer_id,),
        ).fetchone()
        return dict(row) if row is not None else None


def create_customer(
    nama: str,
    no_hp: Optional[str] = None,
    alamat: Optional[str] = None,
    limit_utang: float = 0.0,
    db_path: DbPath = None,
) -> dict:
    """Menambahkan pelanggan baru dengan ``total_utang`` awal 0."""
    if not isinstance(nama, str) or not nama.strip():
        raise ValueError("nama pelanggan tidak boleh kosong.")
    limit_val = _validate_amount(limit_utang, "limit_utang", allow_zero=True)
    now_str = _now_str()

    with closing(database.get_connection(db_path)) as conn:
        with conn:
            cursor = conn.execute(
                """
                INSERT INTO customers (nama, no_hp, alamat, limit_utang, total_utang, created_at)
                VALUES (?, ?, ?, ?, 0.0, ?);
                """,
                (nama.strip(), no_hp, alamat, limit_val, now_str),
            )
            row = conn.execute(
                "SELECT * FROM customers WHERE id = ?;",
                (cursor.lastrowid,),
            ).fetchone()
            return dict(row)


def update_customer(customer_id: int, db_path: DbPath = None, **fields: Any) -> dict:
    """Memperbarui data pelanggan yang diizinkan."""
    if not fields:
        raise ValueError("Tidak ada field yang diberikan untuk diperbarui.")

    unknown_fields = set(fields.keys()) - _ALLOWED_UPDATE_FIELDS
    if unknown_fields:
        raise ValueError(
            f"Field pelanggan tidak dikenal: {', '.join(sorted(unknown_fields))}."
        )

    validated: dict[str, Any] = {}
    for key, value in fields.items():
        if key == "nama":
            if not isinstance(value, str) or not value.strip():
                raise ValueError("nama pelanggan tidak boleh kosong.")
            validated[key] = value.strip()
        elif key == "limit_utang":
            validated[key] = _validate_amount(value, "limit_utang", allow_zero=True)
        else:
            validated[key] = value

    with closing(database.get_connection(db_path)) as conn:
        with conn:
            existing = conn.execute(
                "SELECT id FROM customers WHERE id = ?;",
                (customer_id,),
            ).fetchone()
            if existing is None:
                raise ValueError(f"Pelanggan dengan id={customer_id} tidak ditemukan.")

            assignments = ", ".join(f"{col} = ?" for col in validated)
            params = list(validated.values()) + [customer_id]
            conn.execute(
                f"UPDATE customers SET {assignments} WHERE id = ?;",
                params,
            )
            row = conn.execute(
                "SELECT * FROM customers WHERE id = ?;",
                (customer_id,),
            ).fetchone()
            return dict(row)


def get_unpaid_transactions(customer_id: int, db_path: DbPath = None) -> list[dict]:
    """Mengambil daftar nota milik pelanggan yang masih memiliki ``sisa_utang > 0`` dan tidak di-void."""
    with closing(database.get_connection(db_path)) as conn:
        rows = conn.execute(
            """
            SELECT * FROM transactions
            WHERE customer_id = ? AND sisa_utang > 0 AND COALESCE(is_void, 0) = 0
            ORDER BY created_at ASC, id ASC;
            """,
            (customer_id,),
        ).fetchall()
        return [dict(row) for row in rows]


def get_debt_payments(customer_id: int, db_path: DbPath = None) -> list[dict]:
    """Mengambil riwayat pembayaran/cicilan bon milik pelanggan beserta nomor struk."""
    with closing(database.get_connection(db_path)) as conn:
        rows = conn.execute(
            """
            SELECT dp.*, t.nomor_struk
            FROM debt_payments dp
            LEFT JOIN transactions t ON t.id = dp.transaction_id
            WHERE dp.customer_id = ?
            ORDER BY dp.created_at DESC, dp.id DESC;
            """,
            (customer_id,),
        ).fetchall()
        return [dict(row) for row in rows]


def delete_customer(customer_id: int, db_path: DbPath = None) -> None:
    """Menghapus pelanggan jika tidak memiliki sisa utang maupun riwayat transaksi."""
    with closing(database.get_connection(db_path)) as conn:
        with conn:
            cust = conn.execute(
                "SELECT id, nama, total_utang FROM customers WHERE id = ?;",
                (customer_id,),
            ).fetchone()
            if cust is None:
                raise ValueError(f"Pelanggan dengan id={customer_id} tidak ditemukan.")
            if float(cust["total_utang"]) > 0:
                raise ValueError(
                    f"Pelanggan '{cust['nama']}' masih memiliki sisa utang."
                )

            trx_cnt = conn.execute(
                "SELECT COUNT(*) AS cnt FROM transactions WHERE customer_id = ?;",
                (customer_id,),
            ).fetchone()["cnt"]
            pay_cnt = conn.execute(
                "SELECT COUNT(*) AS cnt FROM debt_payments WHERE customer_id = ?;",
                (customer_id,),
            ).fetchone()["cnt"]
            if int(trx_cnt) > 0 or int(pay_cnt) > 0:
                raise ValueError(
                    f"Pelanggan '{cust['nama']}' tidak dapat dihapus karena sudah memiliki "
                    "riwayat transaksi / pembayaran bon."
                )

            conn.execute("DELETE FROM customers WHERE id = ?;", (customer_id,))


def record_debt_payment(
    customer_id: int,
    transaction_id: Optional[int],
    jumlah_bayar: float,
    user_id: int,
    catatan: str = "",
    db_path: DbPath = None,
) -> dict:
    """Mencatat pembayaran cicilan/pelunasan bon secara atomik.

    Catatan:
        Kolom ``transactions.bayar`` sengaja tidak diubah agar kas masuk pada saat
        penjualan dan pembayaran piutang berikutnya di ``debt_payments`` tidak
        terhitung ganda dalam laporan.
    """
    bayar_amount = _validate_amount(jumlah_bayar, "jumlah_bayar", allow_zero=False)
    now_str = _now_str()

    with closing(database.get_connection(db_path)) as conn:
        with conn:
            customer = conn.execute(
                "SELECT id, total_utang FROM customers WHERE id = ?;",
                (customer_id,),
            ).fetchone()
            if customer is None:
                raise ValueError(f"Pelanggan dengan id={customer_id} tidak ditemukan.")

            current_total_utang = round(float(customer["total_utang"]), 2)
            if current_total_utang <= 0:
                raise ValueError("Pelanggan ini tidak memiliki sisa utang.")
            if bayar_amount > current_total_utang:
                raise ValueError(
                    f"Jumlah bayar ({bayar_amount}) melebihi total utang pelanggan "
                    f"({current_total_utang})."
                )

            new_sisa_utang: Optional[float] = None
            new_status: Optional[str] = None
            if transaction_id is not None:
                trx = conn.execute(
                    "SELECT id, customer_id, sisa_utang FROM transactions WHERE id = ?;",
                    (transaction_id,),
                ).fetchone()
                if trx is None:
                    raise ValueError(
                        f"Transaksi dengan id={transaction_id} tidak ditemukan."
                    )
                if trx["customer_id"] != customer_id:
                    raise ValueError(
                        "Transaksi tersebut bukan milik pelanggan yang dipilih."
                    )

                current_sisa = round(float(trx["sisa_utang"]), 2)
                if current_sisa <= 0:
                    raise ValueError("Nota tersebut sudah lunas.")
                if bayar_amount > current_sisa:
                    raise ValueError(
                        f"Jumlah bayar ({bayar_amount}) melebihi sisa utang nota "
                        f"({current_sisa})."
                    )

                raw_sisa = round(current_sisa - bayar_amount, 2)
                new_sisa_utang = 0.0 if raw_sisa <= 0 else raw_sisa
                new_status = "lunas" if new_sisa_utang == 0.0 else "sebagian"

                conn.execute(
                    """
                    UPDATE transactions
                    SET sisa_utang = ?, status_bayar = ?
                    WHERE id = ?;
                    """,
                    (new_sisa_utang, new_status, transaction_id),
                )

            new_total_utang = max(0.0, round(current_total_utang - bayar_amount, 2))
            conn.execute(
                "UPDATE customers SET total_utang = ? WHERE id = ?;",
                (new_total_utang, customer_id),
            )

            cursor = conn.execute(
                """
                INSERT INTO debt_payments (
                    customer_id, transaction_id, jumlah_bayar, catatan, user_id, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (customer_id, transaction_id, bayar_amount, catatan, user_id, now_str),
            )
            payment_id = int(cursor.lastrowid)

            return {
                "payment_id": payment_id,
                "customer_id": int(customer_id),
                "transaction_id": transaction_id,
                "jumlah_bayar": bayar_amount,
                "sisa_utang_nota": new_sisa_utang,
                "status_bayar_nota": new_status,
                "total_utang_pelanggan": new_total_utang,
            }
