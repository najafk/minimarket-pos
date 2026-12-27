"""Repository transaksi penjualan (POS) atomik dengan dukungan grosir, curah, dan bon."""

from collections import defaultdict
from contextlib import closing
from datetime import datetime
import math
from pathlib import Path
import sqlite3
from typing import Any, Optional, Sequence, Union

from src import database
from src.services.pricing_service import calculate_item_price

DbPath = Optional[Union[str, Path]]

_ALLOWED_PAYMENT_METHODS = frozenset({"tunai", "qris", "bon"})


def _validate_non_negative_amount(value: Any, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field_name} harus berupa angka yang valid.")
    num = float(value)
    if not math.isfinite(num) or num < 0:
        raise ValueError(f"{field_name} tidak boleh negatif.")
    return round(num, 2)


def _generate_nomor_struk(conn: sqlite3.Connection, now: datetime) -> str:
    date_str = now.strftime("%Y%m%d")
    prefix = f"TRX-{date_str}-"
    row = conn.execute(
        """
        SELECT nomor_struk FROM transactions
        WHERE nomor_struk LIKE ?
        ORDER BY nomor_struk DESC
        LIMIT 1;
        """,
        (f"{prefix}%",),
    ).fetchone()

    next_seq = 1
    if row is not None:
        last_nomor: str = row["nomor_struk"]
        try:
            next_seq = int(last_nomor.rsplit("-", 1)[-1]) + 1
        except ValueError:
            next_seq = 1

    return f"{prefix}{next_seq:04d}"


def create_transaction(
    user_id: int,
    items: Sequence[dict],
    metode_bayar: str,
    bayar: float = 0.0,
    diskon: float = 0.0,
    customer_id: Optional[int] = None,
    db_path: DbPath = None,
) -> dict:
    """Membuat transaksi penjualan lengkap dalam satu transaksi database atomik.

    Menyimpan ``transactions``, ``transaction_items`` (snapshot HPP & harga jual),
    memotong ``products.stok``, memperbarui ``customers.total_utang`` (jika ada
    ``sisa_utang``), dan mencatat ``stock_movements`` bertipe ``'keluar'``.
    """
    if not items:
        raise ValueError("Daftar item transaksi tidak boleh kosong.")
    if metode_bayar not in _ALLOWED_PAYMENT_METHODS:
        raise ValueError(
            f"metode_bayar tidak valid: {metode_bayar}. Pilih tunai, qris, atau bon."
        )

    bayar_val = _validate_non_negative_amount(bayar, "bayar")
    diskon_val = _validate_non_negative_amount(diskon, "diskon")

    normalized_items: list[tuple[int, float]] = []
    for item in items:
        if not isinstance(item, dict) or "product_id" not in item or "qty" not in item:
            raise ValueError("Setiap item wajib berupa dict dengan 'product_id' dan 'qty'.")
        normalized_items.append((item["product_id"], item["qty"]))

    with closing(database.get_connection(db_path)) as conn:
        with conn:
            user = conn.execute(
                "SELECT id FROM users WHERE id = ?;",
                (user_id,),
            ).fetchone()
            if user is None:
                raise ValueError(f"User dengan id={user_id} tidak ditemukan.")

            priced_items: list[dict] = []
            requested_qty_by_product: dict[int, float] = defaultdict(float)
            product_meta: dict[int, sqlite3.Row] = {}

            for product_id, qty in normalized_items:
                product = conn.execute(
                    "SELECT id, nama, stok, is_active FROM products WHERE id = ?;",
                    (product_id,),
                ).fetchone()
                if product is None:
                    raise ValueError(f"Produk dengan id={product_id} tidak ditemukan.")
                if int(product["is_active"]) == 0:
                    raise ValueError(f"Produk '{product['nama']}' sedang nonaktif.")

                priced = calculate_item_price(conn, product_id, qty)
                priced_items.append(priced)
                requested_qty_by_product[int(product_id)] += priced["qty"]
                product_meta[int(product_id)] = product

            for pid, total_qty in requested_qty_by_product.items():
                available = round(float(product_meta[pid]["stok"]), 4)
                needed = round(total_qty, 4)
                if available < needed:
                    raise ValueError(
                        f"Stok '{product_meta[pid]['nama']}' tidak mencukupi "
                        f"(tersedia {available}, diminta {needed})."
                    )

            subtotal = round(sum(item["subtotal"] for item in priced_items), 2)
            if diskon_val > subtotal:
                raise ValueError("Diskon tidak boleh melebihi subtotal.")
            total_harga = round(subtotal - diskon_val, 2)

            customer: Optional[sqlite3.Row] = None
            if customer_id is not None:
                customer = conn.execute(
                    "SELECT id, nama, limit_utang, total_utang FROM customers WHERE id = ?;",
                    (customer_id,),
                ).fetchone()
                if customer is None:
                    raise ValueError(f"Pelanggan dengan id={customer_id} tidak ditemukan.")

            if bayar_val >= total_harga:
                kembalian = round(bayar_val - total_harga, 2)
                sisa_utang = 0.0
                status_bayar = "lunas"
            else:
                kembalian = 0.0
                sisa_utang = round(total_harga - bayar_val, 2)
                status_bayar = "sebagian" if bayar_val > 0 else "bon"

            if metode_bayar == "bon" or bayar_val < total_harga:
                if customer is None:
                    raise ValueError(
                        "Transaksi bon atau kurang bayar wajib menyertakan customer_id."
                    )
                projected_debt = round(float(customer["total_utang"]) + sisa_utang, 2)
                limit_utang = round(float(customer["limit_utang"]), 2)
                if projected_debt > limit_utang:
                    raise ValueError(
                        f"Total utang pelanggan '{customer['nama']}' ({projected_debt}) "
                        f"melebihi limit utang ({limit_utang})."
                    )

            now = datetime.now()
            now_str = now.strftime("%Y-%m-%d %H:%M:%S")
            nomor_struk = _generate_nomor_struk(conn, now)

            cursor = conn.execute(
                """
                INSERT INTO transactions (
                    nomor_struk, user_id, customer_id, subtotal, diskon,
                    total_harga, bayar, kembalian, sisa_utang,
                    metode_bayar, status_bayar, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    nomor_struk,
                    user_id,
                    customer_id,
                    subtotal,
                    diskon_val,
                    total_harga,
                    bayar_val,
                    kembalian,
                    sisa_utang,
                    metode_bayar,
                    status_bayar,
                    now_str,
                ),
            )
            transaction_id = int(cursor.lastrowid)

            for priced in priced_items:
                pid = priced["product_id"]
                conn.execute(
                    """
                    INSERT INTO transaction_items (
                        transaction_id, product_id, qty,
                        harga_beli_saat_itu, harga_jual_saat_itu, subtotal
                    )
                    VALUES (?, ?, ?, ?, ?, ?);
                    """,
                    (
                        transaction_id,
                        pid,
                        priced["qty"],
                        priced["harga_beli"],
                        priced["harga_satuan"],
                        priced["subtotal"],
                    ),
                )
                conn.execute(
                    """
                    UPDATE products
                    SET stok = ROUND(stok - ?, 4), updated_at = ?
                    WHERE id = ?;
                    """,
                    (priced["qty"], now_str, pid),
                )
                conn.execute(
                    """
                    INSERT INTO stock_movements (product_id, tipe, qty, keterangan, user_id, created_at)
                    VALUES (?, 'keluar', ?, ?, ?, ?);
                    """,
                    (pid, priced["qty"], f"Penjualan {nomor_struk}", user_id, now_str),
                )

            if sisa_utang > 0 and customer_id is not None:
                conn.execute(
                    """
                    UPDATE customers
                    SET total_utang = ROUND(total_utang + ?, 2)
                    WHERE id = ?;
                    """,
                    (sisa_utang, customer_id),
                )

            trx_row = conn.execute(
                "SELECT * FROM transactions WHERE id = ?;",
                (transaction_id,),
            ).fetchone()
            item_rows = conn.execute(
                """
                SELECT ti.*, p.nama, p.barcode, p.satuan
                FROM transaction_items ti
                JOIN products p ON p.id = ti.product_id
                WHERE ti.transaction_id = ?
                ORDER BY ti.id ASC;
                """,
                (transaction_id,),
            ).fetchall()

            result = dict(trx_row)
            result["items"] = [dict(row) for row in item_rows]
            return result


def get_transaction(transaction_id: int, db_path: DbPath = None) -> Optional[dict]:
    """Mengambil satu transaksi beserta daftar itemnya berdasarkan ID."""
    with closing(database.get_connection(db_path)) as conn:
        trx_row = conn.execute(
            "SELECT * FROM transactions WHERE id = ?;",
            (transaction_id,),
        ).fetchone()
        if trx_row is None:
            return None

        item_rows = conn.execute(
            """
            SELECT ti.*, p.nama, p.barcode, p.satuan
            FROM transaction_items ti
            JOIN products p ON p.id = ti.product_id
            WHERE ti.transaction_id = ?
            ORDER BY ti.id ASC;
            """,
            (transaction_id,),
        ).fetchall()

        result = dict(trx_row)
        result["items"] = [dict(row) for row in item_rows]
        return result
