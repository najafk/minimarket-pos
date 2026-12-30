"""Repository penyimpanan sementara keranjang tertahan (Hold / Parkir Nota Kasir)."""

from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
from typing import Optional, Sequence, Union

from src import database

DbPath = Optional[Union[str, Path]]


def _generate_kode_hold(conn, now: datetime) -> str:
    date_str = now.strftime("%Y%m%d")
    prefix = f"HOLD-{date_str}-"
    row = conn.execute(
        """
        SELECT kode_hold FROM held_carts
        WHERE kode_hold LIKE ?
        ORDER BY kode_hold DESC
        LIMIT 1;
        """,
        (f"{prefix}%",),
    ).fetchone()
    next_seq = 1
    if row is not None:
        try:
            next_seq = int(str(row["kode_hold"]).rsplit("-", 1)[-1]) + 1
        except ValueError:
            next_seq = 1
    return f"{prefix}{next_seq:03d}"


def hold_cart(
    user_id: int,
    items: Sequence[dict],
    diskon: float = 0.0,
    customer_id: Optional[int] = None,
    catatan: str = "",
    db_path: DbPath = None,
) -> dict:
    """Menyimpan keranjang kasir sementara ke tabel ``held_carts`` agar antrean lain bisa dilayani."""
    if not items:
        raise ValueError("Keranjang kosong tidak dapat ditahan.")

    serialized_items: list[dict] = []
    subtotal_est = 0.0
    for item in items:
        pid = int(item["product_id"])
        qty = round(float(item["qty"]), 4)
        if qty <= 0:
            continue
        sub = round(float(item.get("subtotal", 0.0)), 2)
        subtotal_est += sub
        unit_id_raw = item.get("unit_id")
        unit_id_val = int(unit_id_raw) if unit_id_raw is not None else None
        serialized_items.append(
            {
                "product_id": pid,
                "unit_id": unit_id_val,
                "unit_name": str(item.get("unit_name") or item.get("satuan") or "pcs"),
                "unit_conversion": float(item.get("unit_conversion") or 1.0),
                "barcode": str(item.get("barcode") or "-"),
                "nama": str(item.get("nama") or ""),
                "satuan": str(item.get("satuan") or "pcs"),
                "is_curah": int(item.get("is_curah", 0)),
                "qty": qty,
                "harga_satuan": round(float(item.get("harga_satuan", 0.0)), 2),
                "subtotal": sub,
            }
        )

    if not serialized_items:
        raise ValueError("Tidak ada item valid di keranjang untuk ditahan.")

    diskon_val = max(0.0, round(float(diskon), 2))
    total_est = max(0.0, round(subtotal_est - diskon_val, 2))
    now = datetime.now()
    now_str = now.strftime("%Y-%m-%d %H:%M:%S")
    cleaned_note = catatan.strip() if isinstance(catatan, str) else ""

    with closing(database.get_connection(db_path)) as conn:
        with conn:
            kode_hold = _generate_kode_hold(conn, now)
            cursor = conn.execute(
                """
                INSERT INTO held_carts (
                    kode_hold, user_id, customer_id, catatan, diskon,
                    items_json, total_estimasi, item_count, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    kode_hold,
                    int(user_id),
                    int(customer_id) if customer_id is not None else None,
                    cleaned_note or None,
                    diskon_val,
                    json.dumps(serialized_items, ensure_ascii=False),
                    total_est,
                    len(serialized_items),
                    now_str,
                ),
            )
            hold_id = int(cursor.lastrowid)

    return get_held_cart(hold_id, db_path=db_path) or {}


def _hydrate_row(row) -> dict:
    data = dict(row)
    try:
        data["items"] = json.loads(data.get("items_json") or "[]")
    except (TypeError, ValueError):
        data["items"] = []
    return data


def list_held_carts(db_path: DbPath = None) -> list[dict]:
    """Mengambil seluruh daftar nota tertahan terbaru beserta nama kasir & pelanggan."""
    with closing(database.get_connection(db_path)) as conn:
        rows = conn.execute(
            """
            SELECT
                h.*,
                u.nama AS kasir_nama,
                c.nama AS customer_nama
            FROM held_carts h
            JOIN users u ON u.id = h.user_id
            LEFT JOIN customers c ON c.id = h.customer_id
            ORDER BY h.created_at DESC, h.id DESC;
            """
        ).fetchall()
        return [_hydrate_row(row) for row in rows]


def count_held_carts(db_path: DbPath = None) -> int:
    """Mengembalikan jumlah nota tertahan saat ini (query cepat untuk badge tombol [F5])."""
    with closing(database.get_connection(db_path)) as conn:
        row = conn.execute("SELECT COUNT(*) AS cnt FROM held_carts;").fetchone()
        return int(row["cnt"])


def get_held_cart(hold_id: int, db_path: DbPath = None) -> Optional[dict]:
    """Mengambil satu nota tertahan berdasarkan ID."""
    with closing(database.get_connection(db_path)) as conn:
        row = conn.execute(
            """
            SELECT
                h.*,
                u.nama AS kasir_nama,
                c.nama AS customer_nama
            FROM held_carts h
            JOIN users u ON u.id = h.user_id
            LEFT JOIN customers c ON c.id = h.customer_id
            WHERE h.id = ?;
            """,
            (int(hold_id),),
        ).fetchone()
        return _hydrate_row(row) if row is not None else None


def delete_held_cart(hold_id: int, db_path: DbPath = None) -> bool:
    """Menghapus nota tertahan (setelah dipanggil kembali ke keranjang atau dibatalkan)."""
    with closing(database.get_connection(db_path)) as conn:
        with conn:
            cursor = conn.execute(
                "DELETE FROM held_carts WHERE id = ?;",
                (int(hold_id),),
            )
            return cursor.rowcount > 0
