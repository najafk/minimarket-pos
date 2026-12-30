"""Repository Promo Periode / Bundling & Evaluasi Diskon Otomatis + Poin Member (v1.5.7)."""

from contextlib import closing
from datetime import date, datetime
import math
from pathlib import Path
from typing import Optional, Sequence, Union

from src import database

DbPath = Optional[Union[str, Path]]


def _now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def list_promos(active_only: bool = False, db_path: DbPath = None) -> list[dict]:
    sql = """
        SELECT
            pr.*,
            p.nama AS produk_nama,
            c.nama_kategori AS kategori_nama
        FROM promos pr
        LEFT JOIN products p ON p.id = pr.product_id
        LEFT JOIN categories c ON c.id = pr.category_id
    """
    params: list = []
    if active_only:
        today_str = date.today().isoformat()
        sql += " WHERE pr.is_active = 1 AND pr.start_date <= ? AND pr.end_date >= ?"
        params.extend([today_str, today_str])
    sql += " ORDER BY pr.is_active DESC, pr.end_date DESC, pr.id DESC;"

    with closing(database.get_connection(db_path)) as conn:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]


def create_promo(
    nama: str,
    tipe: str,
    start_date: str,
    end_date: str,
    product_id: Optional[int] = None,
    category_id: Optional[int] = None,
    min_qty: float = 1.0,
    discount_value: float = 0.0,
    free_qty: float = 0.0,
    is_active: int = 1,
    db_path: DbPath = None,
) -> dict:
    if not isinstance(nama, str) or not nama.strip():
        raise ValueError("Nama promo wajib diisi.")
    if tipe not in ("percent", "nominal", "bundle"):
        raise ValueError("Tipe promo harus 'percent', 'nominal', atau 'bundle'.")
    if start_date > end_date:
        raise ValueError("Tanggal mulai promo tidak boleh melebihi tanggal berakhir.")

    min_q = float(min_qty)
    disc_v = float(discount_value)
    free_q = float(free_qty)
    if min_q <= 0:
        raise ValueError("Minimal qty promo harus > 0.")
    if tipe == "percent" and not (0 < disc_v <= 100):
        raise ValueError("Diskon persentase harus antara 1% hingga 100%.")
    if tipe == "nominal" and disc_v <= 0:
        raise ValueError("Diskon nominal harus lebih besar dari Rp 0.")
    if tipe == "bundle" and free_q <= 0:
        raise ValueError("Promo bundling (Beli X Gratis Y) memerlukan jumlah gratis > 0.")

    with closing(database.get_connection(db_path)) as conn:
        with conn:
            cur = conn.execute(
                """
                INSERT INTO promos (
                    nama, tipe, product_id, category_id, min_qty,
                    discount_value, free_qty, start_date, end_date, is_active, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    nama.strip(),
                    tipe,
                    int(product_id) if product_id is not None else None,
                    int(category_id) if category_id is not None else None,
                    min_q,
                    disc_v,
                    free_q,
                    start_date.strip(),
                    end_date.strip(),
                    1 if is_active else 0,
                    _now_str(),
                ),
            )
            row = conn.execute("SELECT * FROM promos WHERE id = ?;", (cur.lastrowid,)).fetchone()
            return dict(row)


def toggle_promo(promo_id: int, is_active: bool, db_path: DbPath = None) -> None:
    with closing(database.get_connection(db_path)) as conn:
        with conn:
            conn.execute(
                "UPDATE promos SET is_active = ? WHERE id = ?;",
                (1 if is_active else 0, int(promo_id)),
            )


def delete_promo(promo_id: int, db_path: DbPath = None) -> bool:
    with closing(database.get_connection(db_path)) as conn:
        with conn:
            cur = conn.execute("DELETE FROM promos WHERE id = ?;", (int(promo_id),))
            return cur.rowcount > 0


def evaluate_cart_promos(
    cart_items: Sequence[dict],
    db_path: DbPath = None,
) -> dict:
    """Mengevaluasi seluruh promo aktif pada keranjang POS & mengembalikan total potongan otomatis.

    Setiap item di ``cart_items`` idealnya memiliki ``product_id``, ``qty``, ``harga_satuan``, ``subtotal``.
    """
    if not cart_items:
        return {"total_promo_discount": 0.0, "applied_promos": []}

    active_promos = list_promos(active_only=True, db_path=db_path)
    if not active_promos:
        return {"total_promo_discount": 0.0, "applied_promos": []}

    # Ambil category_id untuk produk di keranjang dalam 1 query
    pids = sorted({int(it["product_id"]) for it in cart_items})
    cat_map: dict[int, Optional[int]] = {}
    with closing(database.get_connection(db_path)) as conn:
        placeholders = ",".join("?" for _ in pids)
        for row in conn.execute(
            f"SELECT id, category_id FROM products WHERE id IN ({placeholders});",
            pids,
        ).fetchall():
            cat_map[int(row["id"])] = row["category_id"]

    total_discount = 0.0
    applied: list[dict] = []

    for item in cart_items:
        pid = int(item["product_id"])
        qty = float(item.get("qty", 0.0))
        unit_price = float(item.get("harga_satuan", 0.0))
        subtotal = float(item.get("subtotal", round(qty * unit_price, 2)))
        cat_id = cat_map.get(pid)

        best_disc = 0.0
        best_promo: Optional[dict] = None

        for promo in active_promos:
            p_pid = promo.get("product_id")
            p_cat = promo.get("category_id")
            if p_pid is not None and int(p_pid) != pid:
                continue
            if p_cat is not None and (cat_id is None or int(p_cat) != int(cat_id)):
                continue

            min_q = float(promo["min_qty"])
            tipe = str(promo["tipe"])
            cand_disc = 0.0
            if tipe == "percent" and qty >= min_q:
                cand_disc = round(subtotal * (float(promo["discount_value"]) / 100.0), 2)
            elif tipe == "nominal" and qty >= min_q:
                # Potongan nominal per kelipatan min_qty atau flat per item
                cand_disc = round(min(subtotal, float(promo["discount_value"])), 2)
            elif tipe == "bundle":
                # Contoh: Beli 2 Gratis 1 -> min_qty = 2, free_qty = 1 -> setiap kelompok (2+1)=3 gratis 1
                free_q = float(promo["free_qty"])
                group_size = min_q + free_q
                if group_size > 0 and qty >= group_size:
                    groups = math.floor(qty / group_size)
                    cand_disc = round(min(subtotal, groups * free_q * unit_price), 2)

            if cand_disc > best_disc:
                best_disc = cand_disc
                best_promo = promo

        if best_disc > 0 and best_promo is not None:
            total_discount = round(total_discount + best_disc, 2)
            applied.append(
                {
                    "promo_id": int(best_promo["id"]),
                    "promo_nama": str(best_promo["nama"]),
                    "product_id": pid,
                    "discount": best_disc,
                }
            )

    return {
        "total_promo_discount": total_discount,
        "applied_promos": applied,
    }


def calculate_earned_points(total_harga: float, rupiah_per_poin: float = 10000.0) -> int:
    """Menghitung poin member yang didapat dari total belanja (default: 1 poin / Rp 10.000)."""
    if rupiah_per_poin <= 0 or total_harga <= 0:
        return 0
    return int(math.floor(float(total_harga) / float(rupiah_per_poin)))


def calculate_points_value(poin: int, nilai_per_poin: float = 100.0) -> float:
    """Menghitung nilai potongan Rupiah dari penukaran poin member (default: 1 poin = Rp 100)."""
    if poin <= 0 or nilai_per_poin <= 0:
        return 0.0
    return round(int(poin) * float(nilai_per_poin), 2)
