"""Layanan perhitungan harga item (harga normal, grosir bertingkat, & barang curah)."""

import math
import sqlite3
from typing import Optional


def calculate_item_price(
    conn: sqlite3.Connection,
    product_id: int,
    qty: float,
    unit_id: Optional[int] = None,
) -> dict:
    """Menghitung harga satuan dan subtotal item berdasarkan aturan curah, grosir, & multi-satuan.

    Args:
        conn: Koneksi SQLite aktif.
        product_id: ID produk di tabel ``products``.
        qty: Jumlah pembelian pada satuan terpilih (> 0).
        unit_id: Opsional ID satuan turunan di ``product_units`` (``None`` = satuan dasar produk).

    Returns:
        Dict berisi ``product_id``, ``qty``, ``unit_id``, ``unit_name``, ``unit_conversion``,
        ``unit_qty``, ``base_qty``, ``harga_beli``, ``harga_satuan``, ``effective_base_price``,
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

    # Jika memakai satuan turunan (mis. pack/lusin/dus)
    if unit_id is not None:
        unit_row = conn.execute(
            """
            SELECT id, nama_satuan, konversi, barcode, harga_jual
            FROM product_units
            WHERE id = ? AND product_id = ?;
            """,
            (int(unit_id), int(product_id)),
        ).fetchone()
        if unit_row is None:
            raise ValueError(
                f"Satuan tambahan id={unit_id} tidak ditemukan untuk produk id={product_id}."
            )

        konversi = round(float(unit_row["konversi"]), 4)
        base_qty = round(qty_val * konversi, 4)
        harga_satuan = round(float(unit_row["harga_jual"]), 2)
        subtotal = round(qty_val * harga_satuan, 2)
        effective_base_price = round(subtotal / base_qty, 4) if base_qty > 0 else harga_satuan

        return {
            "product_id": int(product_id),
            "qty": qty_val,
            "unit_id": int(unit_row["id"]),
            "unit_name": str(unit_row["nama_satuan"]),
            "unit_conversion": konversi,
            "unit_qty": qty_val,
            "base_qty": base_qty,
            "harga_beli": float(product["harga_beli"]),
            "harga_satuan": harga_satuan,
            "effective_base_price": effective_base_price,
            "is_grosir": False,
            "tier_min_qty": None,
            "subtotal": subtotal,
        }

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
        "unit_id": None,
        "unit_name": str(product["satuan"]),
        "unit_conversion": 1.0,
        "unit_qty": qty_val,
        "base_qty": round(qty_val, 4),
        "harga_beli": float(product["harga_beli"]),
        "harga_satuan": harga_satuan,
        "effective_base_price": harga_satuan,
        "is_grosir": is_grosir,
        "tier_min_qty": tier_min_qty,
        "subtotal": subtotal,
    }
