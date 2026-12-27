"""Layanan perhitungan harga item (harga normal, grosir bertingkat, & barang curah)."""

import math
import sqlite3
from typing import Optional


def calculate_item_price(
    conn: sqlite3.Connection,
    product_id: int,
    qty: float,
) -> dict:
    """Menghitung harga satuan dan subtotal item berdasarkan aturan curah & grosir.

    Args:
        conn: Koneksi SQLite aktif.
        product_id: ID produk di tabel ``products``.
        qty: Jumlah pembelian (> 0; wajib bilangan bulat untuk produk non-curah).

    Returns:
        Dict berisi ``product_id``, ``qty``, ``harga_beli``, ``harga_satuan``,
        ``is_grosir``, ``tier_min_qty``, dan ``subtotal``.
    """
    if isinstance(qty, bool) or not isinstance(qty, (int, float)):
        raise ValueError("Qty harus berupa angka yang valid.")

    qty_val = float(qty)
    if not math.isfinite(qty_val) or qty_val <= 0:
        raise ValueError("Qty harus lebih besar dari 0.")

    product = conn.execute(
        """
        SELECT id, harga_jual, harga_beli, is_curah, satuan
        FROM products
        WHERE id = ?;
        """,
        (product_id,),
    ).fetchone()
    if product is None:
        raise ValueError(f"Produk dengan id={product_id} tidak ditemukan.")

    if int(product["is_curah"]) == 0 and not qty_val.is_integer():
        raise ValueError("Produk non-curah hanya menerima qty bilangan bulat.")

    tier = conn.execute(
        """
        SELECT min_qty, harga_satuan
        FROM product_tiers
        WHERE product_id = ? AND min_qty <= ?
        ORDER BY min_qty DESC
        LIMIT 1;
        """,
        (product_id, qty_val),
    ).fetchone()

    tier_min_qty: Optional[float]
    if tier is not None:
        harga_satuan = float(tier["harga_satuan"])
        is_grosir = True
        tier_min_qty = float(tier["min_qty"])
    else:
        harga_satuan = float(product["harga_jual"])
        is_grosir = False
        tier_min_qty = None

    subtotal = round(qty_val * harga_satuan, 2)

    return {
        "product_id": int(product_id),
        "qty": qty_val,
        "harga_beli": float(product["harga_beli"]),
        "harga_satuan": harga_satuan,
        "is_grosir": is_grosir,
        "tier_min_qty": tier_min_qty,
        "subtotal": subtotal,
    }
