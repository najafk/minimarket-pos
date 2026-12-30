"""Repository Batch Tanggal Kedaluwarsa (Expired Date) & Stok Opname Cepat Massal (v1.5.6)."""

from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional, Sequence, Union

from src import database

DbPath = Optional[Union[str, Path]]


def _now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# =============================================================================
# 1. Pelacakan Batch & Tanggal Kedaluwarsa (Expired Date)
# =============================================================================

def add_product_batch(
    product_id: int,
    expired_date: str,
    qty: float,
    batch_code: str = "",
    catatan: str = "",
    db_path: DbPath = None,
) -> dict:
    """Mencatat batch tanggal kedaluwarsa untuk sebuah produk."""
    clean_exp = (expired_date or "").strip()
    try:
        date.fromisoformat(clean_exp)
    except ValueError as exc:
        raise ValueError("Format tanggal kedaluwarsa harus YYYY-MM-DD.") from exc

    qty_val = round(float(qty), 4)
    if qty_val <= 0:
        raise ValueError("Jumlah batch harus lebih besar dari 0.")

    with closing(database.get_connection(db_path)) as conn:
        with conn:
            prod = conn.execute(
                "SELECT id, nama FROM products WHERE id = ?;", (int(product_id),)
            ).fetchone()
            if prod is None:
                raise ValueError(f"Produk id={product_id} tidak ditemukan.")
            cur = conn.execute(
                """
                INSERT INTO product_batches (
                    product_id, batch_code, expired_date, qty, catatan, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (
                    int(product_id),
                    (batch_code or "").strip() or None,
                    clean_exp,
                    qty_val,
                    (catatan or "").strip() or None,
                    _now_str(),
                ),
            )
            row = conn.execute(
                """
                SELECT b.*, p.nama AS produk_nama, p.barcode, p.satuan, p.is_curah, p.harga_jual
                FROM product_batches b
                JOIN products p ON p.id = b.product_id
                WHERE b.id = ?;
                """,
                (cur.lastrowid,),
            ).fetchone()
            return dict(row)


def list_expiring_batches(
    within_days: Optional[int] = 30,
    include_empty: bool = False,
    db_path: DbPath = None,
) -> list[dict]:
    """Mengambil daftar batch produk yang sudah atau akan kedaluwarsa dalam N hari ke depan."""
    conditions: list[str] = ["p.is_active = 1"]
    params: list = []
    if not include_empty:
        conditions.append("b.qty > 0")
    if within_days is not None:
        cutoff = (date.today() + timedelta(days=int(within_days))).isoformat()
        conditions.append("b.expired_date <= ?")
        params.append(cutoff)

    where_sql = " WHERE " + " AND ".join(conditions)
    today = date.today()
    with closing(database.get_connection(db_path)) as conn:
        rows = conn.execute(
            f"""
            SELECT b.*, p.nama AS produk_nama, p.barcode, p.satuan, p.is_curah, p.harga_jual
            FROM product_batches b
            JOIN products p ON p.id = b.product_id
            {where_sql}
            ORDER BY b.expired_date ASC, p.nama ASC;
            """,
            params,
        ).fetchall()
        results: list[dict] = []
        for r in rows:
            item = dict(r)
            try:
                exp_dt = date.fromisoformat(str(item["expired_date"]))
                days_left = (exp_dt - today).days
            except ValueError:
                days_left = 9999
            item["days_left"] = days_left
            if days_left < 0:
                item["status_expired"] = "KEDALUWARSA"
            elif days_left <= 7:
                item["status_expired"] = "KRITIS (≤7 Hari)"
            elif days_left <= 30:
                item["status_expired"] = "SEGERA (≤30 Hari)"
            else:
                item["status_expired"] = "Aman"
            results.append(item)
        return results


def get_expiring_summary(days: int = 30, db_path: DbPath = None) -> dict:
    """Ringkasan cepat jumlah batch kedaluwarsa & kritis untuk alert dashboard."""
    today_str = date.today().isoformat()
    cutoff_7 = (date.today() + timedelta(days=7)).isoformat()
    cutoff_n = (date.today() + timedelta(days=int(days))).isoformat()
    with closing(database.get_connection(db_path)) as conn:
        row = conn.execute(
            """
            SELECT
                COALESCE(SUM(CASE WHEN b.expired_date < ? THEN 1 ELSE 0 END), 0) AS expired_count,
                COALESCE(SUM(CASE WHEN b.expired_date >= ? AND b.expired_date <= ? THEN 1 ELSE 0 END), 0) AS critical_7d,
                COALESCE(SUM(CASE WHEN b.expired_date <= ? THEN 1 ELSE 0 END), 0) AS total_alert
            FROM product_batches b
            JOIN products p ON p.id = b.product_id
            WHERE p.is_active = 1 AND b.qty > 0;
            """,
            (today_str, today_str, cutoff_7, cutoff_n),
        ).fetchone()
        return {
            "expired_count": int(row["expired_count"]),
            "critical_7d": int(row["critical_7d"]),
            "total_alert": int(row["total_alert"]),
        }


def delete_product_batch(batch_id: int, db_path: DbPath = None) -> bool:
    with closing(database.get_connection(db_path)) as conn:
        with conn:
            cur = conn.execute("DELETE FROM product_batches WHERE id = ?;", (int(batch_id),))
            return cur.rowcount > 0


# =============================================================================
# 2. Stok Opname Cepat Massal (1-Klik Atomik)
# =============================================================================

def apply_stock_opname(
    opname_items: Sequence[dict],
    user_id: int,
    catatan: str = "Stok Opname Cepat",
    db_path: DbPath = None,
) -> dict:
    """Menerapkan penyesuaian stok fisik hasil opname massal dalam 1 transaksi atomik.

    Setiap item berisi ``{"product_id": int, "stok_fisik": float}``.
    Mengembalikan ringkasan jumlah produk disesuaikan, total selisih qty, dan nilai selisih HPP (Rp).
    """
    if not opname_items:
        raise ValueError("Daftar item opname masih kosong.")

    now_str = _now_str()
    note = (catatan or "").strip() or "Stok Opname Cepat"
    adjusted_count = 0
    total_selisih_nilai = 0.0
    details: list[dict] = []

    with closing(database.get_connection(db_path)) as conn:
        with conn:
            for entry in opname_items:
                pid = int(entry["product_id"])
                fisik = round(float(entry["stok_fisik"]), 4)
                if fisik < 0:
                    raise ValueError("Stok fisik tidak boleh negatif.")
                prod = conn.execute(
                    "SELECT id, nama, is_curah, stok, harga_beli, satuan FROM products WHERE id = ?;",
                    (pid,),
                ).fetchone()
                if prod is None:
                    raise ValueError(f"Produk id={pid} tidak ditemukan.")
                if int(prod["is_curah"]) == 0 and not float(fisik).is_integer():
                    raise ValueError(
                        f"Stok fisik '{prod['nama']}' (non-curah) harus berupa bilangan bulat."
                    )

                old_stok = float(prod["stok"])
                hpp = float(prod["harga_beli"])
                diff_qty = round(fisik - old_stok, 4)
                diff_val = round(diff_qty * hpp, 2)
                total_selisih_nilai = round(total_selisih_nilai + diff_val, 2)

                if abs(diff_qty) > 1e-9:
                    conn.execute(
                        "UPDATE products SET stok = ?, updated_at = ? WHERE id = ?;",
                        (fisik, now_str, pid),
                    )
                    conn.execute(
                        """
                        INSERT INTO stock_movements (product_id, tipe, qty, keterangan, user_id, created_at)
                        VALUES (?, 'opname', ?, ?, ?, ?);
                        """,
                        (
                            pid,
                            diff_qty,
                            f"{note} (Sistem {old_stok:g} → Fisik {fisik:g})",
                            int(user_id),
                            now_str,
                        ),
                    )
                    adjusted_count += 1
                    details.append(
                        {
                            "product_id": pid,
                            "nama": str(prod["nama"]),
                            "stok_sistem": old_stok,
                            "stok_fisik": fisik,
                            "selisih_qty": diff_qty,
                            "selisih_nilai": diff_val,
                        }
                    )

    return {
        "total_checked": len(opname_items),
        "adjusted_count": adjusted_count,
        "total_selisih_nilai": total_selisih_nilai,
        "details": details,
    }
